"""v2.35: read the UTR / UPI reference / cheque number from a payment proof (agreed with the Boss, 1 Dec 2026).

The salesperson uploads the screenshot (or cheque photo / PDF); Groq's free vision AI reads it. The number is filled in
for them and they can correct it. When the screenshot has no UTR / reference number, the payment is saved as
"without proof" and only the Boss or Accounts can verify it.

Results are remembered per file (by its SHA-256) for a while, so the save step knows exactly what the AI read even if
the salesperson changed the number.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import date

from app.core.config import get_settings

log = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "qwen/qwen3.8-27b"
# Groq retires models now and then: if the chosen one is gone, try these in turn (v2.35.1)
FALLBACK_MODELS = ("qwen/qwen3.8-27b", "meta-llama/llama-4-scout-17b-16e-instruct",
                   "meta-llama/llama-4-maverick-17b-128e-instruct")
TIMEOUT_SECONDS = 25
MAX_SIDE = 1600  # resize big phone screenshots: faster and well inside Groq's image limits
CACHE_SECONDS = 6 * 3600

_cache: dict[str, tuple[float, dict]] = {}

PROMPT = """You read Indian payment proofs: UPI app screenshots (Google Pay, PhonePe, Paytm, BHIM, bank apps),
bank transfer (NEFT / RTGS / IMPS) confirmations, and cheque photos.

Reply with JSON only:
{"kind": "upi" | "bank" | "cheque" | "other", "reference": string | null, "amount": number | null,
 "date": "YYYY-MM-DD" | null, "payee": string | null}

Rules:
- reference: the transaction's own unique number, copied EXACTLY (digits and letters, no spaces):
  UPI: the "UPI transaction ID" / "UPI Ref No." / "UTR" (usually 12 digits). If both a UPI Ref/UTR and an app's
  own "Transaction ID" (like T2412...) are shown, give the UPI Ref / UTR.
  Bank transfer: the UTR / reference number. Cheque: the 6-digit cheque number (bottom-left MICR line).
- If no such number is visible or readable, reference must be null. NEVER guess or invent a number, and do not use a
  phone number, account number, UPI ID, IFSC or amount as the reference.
- amount: the amount paid in rupees as a number (no commas, no ₹), or null.
- date: the payment / cheque date, or null.
- payee: who was paid (name shown), or null."""


class ReadError(Exception):
    pass


def configured() -> bool:
    return bool(get_settings().groq_api_key.strip())


def _image_bytes(data: bytes, content_type: str) -> bytes:
    """A JPEG of the proof, at most MAX_SIDE pixels on its longer side. PDFs: the first page."""
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover
        return data
    if content_type == "application/pdf":
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not pdf.pages:
                raise ReadError("The PDF has no pages.")
            img = pdf.pages[0].to_image(resolution=150).original
    else:
        img = Image.open(io.BytesIO(data))
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85)
    return out.getvalue()


def _post(body: dict) -> dict:
    s = get_settings()
    req = urllib.request.Request(
        GROQ_URL, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {s.groq_api_key.strip()}", "Content-Type": "application/json",
                 "User-Agent": "CoreTeam360/2.35"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 (fixed https URL)
        return json.loads(resp.read().decode("utf-8"))


class GroqError(Exception):
    def __init__(self, code: int, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail
        try:
            self.short = json.loads(detail).get("error", {}).get("message", "")[:120]
        except (ValueError, AttributeError):
            self.short = detail[:120]


def _models() -> list[str]:
    first = (getattr(get_settings(), "groq_vision_model", "") or "").strip() or DEFAULT_MODEL
    return list(dict.fromkeys([first, *FALLBACK_MODELS]))


def _ask(b64: str) -> dict:
    """Send the picture to Groq. Tries the next model if one is retired / unknown, and drops optional settings a
    model doesn't accept."""
    last: GroqError | None = None
    for model in _models():
        extras = [{"response_format": {"type": "json_object"}, "reasoning_effort": "none"},
                  {"response_format": {"type": "json_object"}}, {}]
        for extra in extras:
            body = {
                "model": model,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                ]}],
                "temperature": 0,
                "max_completion_tokens": 600,
                **extra,
            }
            try:
                return _post(body)
            except urllib.error.HTTPError as e:
                last = GroqError(e.code, e.read().decode("utf-8", "replace")[:500])
                low = last.detail.lower()
                if e.code in (401, 429):
                    raise last from e
                about_setting = any(w in low for w in ("reasoning", "response_format", "json"))
                if e.code == 400 and about_setting:
                    continue  # try again without the optional settings
                if e.code in (400, 404) and "model" in low:
                    break  # retired / unknown model, or one that can't take pictures: try the next one
                if e.code == 400:
                    continue
                raise last from e
    raise last or GroqError(0, "no vision model available")


def _content(res: dict) -> str:
    msg = res["choices"][0]["message"]
    text = msg.get("content") or ""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S)  # some models show their thinking first


def clean_ref(v) -> str | None:
    s = re.sub(r"[^A-Za-z0-9]", "", str(v or "")).upper()
    return s[:40] if len(s) >= 6 else None


def _parse(content: str) -> dict:
    try:
        raw = json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content or "", re.S)
        raw = json.loads(m.group(0)) if m else {}
    ref = clean_ref(raw.get("reference"))
    amount = raw.get("amount")
    try:
        amount = round(float(str(amount).replace(",", "")), 2) if amount not in (None, "") else None
    except ValueError:
        amount = None
    d = None
    if raw.get("date"):
        try:
            d = date.fromisoformat(str(raw["date"])[:10])
        except ValueError:
            d = None
    kind = raw.get("kind") if raw.get("kind") in ("upi", "bank", "cheque", "other") else "other"
    return {"kind": kind, "reference": ref, "amount": amount, "date": d.isoformat() if d else None,
            "payee": (str(raw.get("payee") or "").strip()[:120] or None)}


def read(data: bytes, content_type: str, sha: str) -> dict:
    """{"status": "found" | "none" | "failed", "reference", "amount", "date", "kind", "payee", "message"}."""
    now = time.time()
    hit = _cache.get(sha)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    if not configured():
        return {"status": "failed", "reference": None, "message": "Reading screenshots needs the Groq key in backend\\.env."}
    try:
        img = _image_bytes(data, content_type)
        res = _ask(base64.b64encode(img).decode())
        out = _parse(_content(res))
    except ReadError as e:
        return {"status": "failed", "reference": None, "message": str(e)}
    except GroqError as e:
        log.warning("Groq vision error %s: %s", e.code, e.detail)
        msg = ("The free AI limit is used up for now — type the number." if e.code == 429
               else "The Groq key in backend\\.env isn't valid." if e.code == 401
               else f"The AI couldn't read it ({e.code}: {e.short}) — type the number.")
        return {"status": "failed", "reference": None, "message": msg}
    except Exception as e:  # noqa: BLE001 — never block a payment because the reader failed
        log.warning("Proof reading failed: %s", e)
        return {"status": "failed", "reference": None, "message": "The screenshot couldn't be read — type the number."}
    out["status"] = "found" if out["reference"] else "none"
    out["message"] = ("Read from the proof — check it." if out["reference"]
                      else "No UTR / reference number found in this proof.")
    _cache[sha] = (now, out)
    if len(_cache) > 500:
        for k, (t, _) in list(_cache.items()):
            if now - t > CACHE_SECONDS:
                _cache.pop(k, None)
    return out
