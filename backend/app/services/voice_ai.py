"""AI tidy-up for "Speak a task" (v2.4), using Groq's free API.

Only the job that needs language skill goes to the AI: a clean title, a short description and neat
milestone wording. Who, when and priority stay with the exact built-in understanding on the phone.
The AI is told never to invent or change names, numbers, dates, amounts or client names, and its reply
is checked here before it reaches anyone. Anything wrong, slow or switched off → the phone keeps the
built-in draft, so voice tasks always work.

Privacy: only the spoken sentence is sent (no names list, no other CRM data). The key stays in backend/.env.
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date

from app.core.config import get_settings

log = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TIMEOUT_SECONDS = 15
DAILY_LIMIT_PER_USER = 60  # keeps the team well inside Groq's free limits

_usage: dict[tuple[int, date], int] = defaultdict(int)


class AIUnavailable(Exception):
    """The AI can't help right now; the caller falls back to the built-in draft."""


def configured() -> bool:
    return bool(get_settings().groq_api_key.strip())


def _prompt(language: str) -> str:
    lang_rule = (
        "Write the title, description and milestones in clear, simple English (translate Hindi/Hinglish)."
        if language == "english"
        else "Write in the same language and script the person used (Hindi, Hinglish or English)."
    )
    return f"""You turn a spoken work instruction from an Indian printing and digital-marketing company into a task.
The text came from voice typing, so it may contain Hinglish, Hindi script, spelling mistakes or missing punctuation.

Reply with JSON only: {{"title": string, "description": string, "milestones": [string]}}

Rules:
- title: the action to be done, starting with a verb, at most 70 characters, no ending full stop.
  Do NOT put the assignee's name, the deadline or the priority in the title (they are stored separately).
- description: 1–3 short sentences saying what must be done and any detail that was said (client, product,
  quantities, colours, purpose). Do not repeat the deadline or who it is for unless it adds meaning.
- milestones: ONLY if the person described separate steps (e.g. "pehle … phir …", "first … then …"),
  one short action per step, in order. Otherwise an empty list.
- {lang_rule}
- Keep every name, client name, company name, number, quantity, amount, size and date EXACTLY as said.
  Never invent details that were not said. If something is unclear, leave it out rather than guess.
- Ignore filler like "task banao", "please", "karna hai", and ignore commands addressed to the app."""


def _post(body: dict, key: str) -> dict:
    req = urllib.request.Request(
        GROQ_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "CoreTeam360/2.4"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 (fixed https URL)
        return json.loads(resp.read().decode("utf-8"))


def _call(text: str, language: str) -> dict:
    s = get_settings()
    body = {
        "model": s.groq_model or "openai/gpt-oss-20b",
        "messages": [{"role": "system", "content": _prompt(language)}, {"role": "user", "content": text}],
        "temperature": 0.2,
        "max_completion_tokens": 700,
        "response_format": {"type": "json_object"},
        "reasoning_effort": "low",
    }
    try:
        return _post(body, s.groq_api_key.strip())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        if e.code == 400 and "reasoning" in detail:  # model without reasoning settings: try once without
            body.pop("reasoning_effort", None)
            try:
                return _post(body, s.groq_api_key.strip())
            except urllib.error.HTTPError as e2:
                detail = e2.read().decode("utf-8", "replace")[:300]
                e = e2
        if e.code == 401:
            raise AIUnavailable("The Groq key in backend/.env is not valid.") from e
        if e.code == 429:
            raise AIUnavailable("The free AI limit is used up for now. Try again in a little while.") from e
        log.warning("Groq error %s: %s", e.code, detail)
        raise AIUnavailable(f"The AI service answered with an error ({e.code}).") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise AIUnavailable("The AI service could not be reached (internet or Groq is down).") from e


_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "hundred": 100, "thousand": 1000,
    "ek": 1, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "pandrah": 15, "bees": 20, "sau": 100, "hazaar": 1000, "hazar": 1000,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "पंद्रह": 15, "बीस": 20, "सौ": 100, "हज़ार": 1000, "हजार": 1000,
}


def _clean(v, limit: int) -> str:
    s = re.sub(r"\s+", " ", str(v or "")).strip().strip('"').strip()
    return s[:limit].rstrip()


def _check(raw: dict, spoken: str) -> dict:
    """Accept the AI reply only if it is well-formed and didn't invent numbers."""
    try:
        content = raw["choices"][0]["message"]["content"]
        data = json.loads(content)
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise AIUnavailable("The AI reply could not be read.") from e
    title = _clean(data.get("title"), 120).rstrip(".")
    desc = str(data.get("description") or "").strip()[:2000]
    ms = data.get("milestones") or []
    if not isinstance(ms, list):
        ms = []
    milestones = [m for m in (_clean(x, 200).rstrip(".") for x in ms[:12]) if len(m) >= 3]
    if len(title) < 3:
        raise AIUnavailable("The AI reply had no usable title.")
    # Every number the AI wrote must have been said (quantities, sizes, amounts…).
    said = set(_NUM.findall(spoken))
    low = spoken.lower()
    for w, n in _WORDS.items():  # "three options" / "teen din" / "तीन" said as words
        if re.search(rf"(?<![\w]){re.escape(w)}(?![\w])", low):
            said.add(str(n))
    for part in [title, desc, *milestones]:
        for n in _NUM.findall(part):
            if n not in said:
                raise AIUnavailable("The AI added a number that wasn't said, so its version was not used.")
    return {"title": title, "description": desc, "milestones": milestones}


def tidy(user_id: int, spoken: str, language: str = "english") -> dict:
    """Returns {"title", "description", "milestones", "ms"} or raises AIUnavailable."""
    if not configured():
        raise AIUnavailable("No AI key is set up.")
    spoken = re.sub(r"\s+", " ", spoken).strip()[:1500]
    if len(spoken) < 4:
        raise AIUnavailable("Nothing to tidy.")
    key = (user_id, date.today())
    if _usage[key] >= DAILY_LIMIT_PER_USER:
        raise AIUnavailable("You've used today's AI limit. The built-in version is used instead.")
    _usage[key] += 1
    started = time.monotonic()
    out = _check(_call(spoken, language), spoken)
    out["ms"] = int((time.monotonic() - started) * 1000)
    return out
