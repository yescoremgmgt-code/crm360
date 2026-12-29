"""v2.66: one marketing report for ALL clients for chosen dates (Boss, 15 Dec 2026).

Per client (those the person may see: the Boss all, others the clients they handle):
- ad spend in the dates, split Meta / Google / other  (Funds: spend entries, by entry date)
- funds added (client payments) and agency fees in the dates
- balance now (all time)
- deliverables done in the dates: posts (carousel slides count one each), reels, blogs, shoots, SEO work
- campaigns running in the dates
JSON for the page, Excel and PDF downloads.
"""
from __future__ import annotations

import calendar
import io
from datetime import date
from decimal import Decimal
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AdClient, AdEntry, MkCampaign, MkClient, MkItem, User
from app.services import marketing as mk
from app.services.errors import ServiceError

ZERO = Decimal("0")
KIND_COLS = ("post", "reel", "blog", "shoot", "seo")


def _platform(p: str | None) -> str:
    p = (p or "").strip().lower()
    if p.startswith("meta") or p in ("facebook", "instagram", "fb", "ig"):
        return "meta"
    if p.startswith("google") or p in ("youtube", "gmb"):
        return "google"
    return "other"


def build(db: Session, user: User, start: date, end: date) -> dict:
    mk._require(user)
    if end < start:
        raise ServiceError("The 'To' date is before the 'From' date.", field="end")
    if (end - start).days > 400:
        raise ServiceError("Choose at most about 13 months.", field="end")

    clients = list(db.scalars(mk._visible(select(MkClient).where(MkClient.is_active.is_(True)), user)
                              .order_by(func.lower(MkClient.name))))
    ids = [c.id for c in clients]
    rows: dict[int, dict] = {}
    for c in clients:
        rows[c.id] = {
            "client_id": c.id, "client": c.name, "business": c.business,
            "handlers": sorted({h.user.full_name for h in c.handlers if h.user}),
            "spend_meta": ZERO, "spend_google": ZERO, "spend_other": ZERO, "spend": ZERO,
            "added": ZERO, "fees": ZERO, "service": ZERO, "balance": None,  # v2.101: service = our DM bills paid
            # v2.102: ad budget of the ads in the dates, left to spend, to collect (spent − received) for the dates;
            # "balance" now holds the total to collect till date (fee excluded — billed separately)
            "budget": ZERO, "left": ZERO, "to_collect": ZERO,
            **{k: 0 for k in KIND_COLS}, "campaigns": 0,
        }
    if not ids:
        return {"start": start.isoformat(), "end": end.isoformat(), "rows": [], "totals": _totals([])}

    # ad accounts linked to these clients
    acc = {a.id: a for a in db.scalars(select(AdClient).where(AdClient.mk_client_id.in_(ids)))}
    if acc:
        live = AdEntry.deleted_at.is_(None)
        # in the dates
        q = (select(AdEntry.client_id, AdEntry.kind, AdEntry.platform, func.sum(AdEntry.amount))
             .where(live, AdEntry.client_id.in_(list(acc)), AdEntry.entry_date >= start, AdEntry.entry_date <= end)
             .group_by(AdEntry.client_id, AdEntry.kind, AdEntry.platform))
        for aid, kind, plat, total in db.execute(q).all():
            r = rows[acc[aid].mk_client_id]
            amt = Decimal(total or 0)
            if kind == "spend":
                r[f"spend_{_platform(plat)}"] += amt
                r["spend"] += amt
            elif kind == "payment":
                r["added"] += amt
            elif kind == "fee":
                r["fees"] += amt
        # balance now (all time)
        q = (select(AdEntry.client_id, AdEntry.kind, func.sum(AdEntry.amount))
             .where(live, AdEntry.client_id.in_(list(acc))).group_by(AdEntry.client_id, AdEntry.kind))
        tot: dict[int, dict[str, Decimal]] = {}
        for aid, kind, total in db.execute(q).all():
            tot.setdefault(aid, {})[kind] = Decimal(total or 0)
        for aid, a in acc.items():
            t = tot.get(aid, {})
            owe = t.get("spend", ZERO) - t.get("payment", ZERO) - Decimal(a.opening_balance or 0)
            r = rows[a.mk_client_id]
            r["balance"] = (r["balance"] or ZERO) + owe
            r["low"] = owe > 0

    # v2.101: payments for our services (Digital Marketing orders), matched by the client's phone
    for c in clients:
        rows[c.id]["service"] = mk.service_payments(db, c.phone, start, end)["total"]

    # deliverables done in the dates
    q = (select(MkItem.client_id, MkItem.kind, func.count())
         .where(MkItem.client_id.in_(ids), MkItem.done_on >= start, MkItem.done_on <= end)
         .group_by(MkItem.client_id, MkItem.kind))
    for cid, kind, n in db.execute(q).all():
        if kind in KIND_COLS:
            rows[cid][kind] += int(n)

    # campaigns running in the dates (no dates: counted for their month)
    for k in db.scalars(select(MkCampaign).where(MkCampaign.client_id.in_(ids))):
        if k.start_date:
            s, e = k.start_date, k.end_date or end  # still running
        else:
            s = k.month
            e = k.end_date or k.month.replace(day=calendar.monthrange(k.month.year, k.month.month)[1])
        if s <= end and e >= start:
            rows[k.client_id]["campaigns"] += 1
            rows[k.client_id]["budget"] += Decimal(k.budget or 0)
            rows[k.client_id]["left"] += Decimal(k.budget or 0) - Decimal(k.spent or 0)
    for r in rows.values():
        r["to_collect"] = r["spend"] - r["added"]

    out = list(rows.values())
    return {"start": start.isoformat(), "end": end.isoformat(), "rows": [_jsonable(r) for r in out],
            "totals": _jsonable(_totals(out))}


def _totals(rows: list[dict]) -> dict:
    t = {k: ZERO for k in ("spend_meta", "spend_google", "spend_other", "spend", "added", "fees", "service",
                           "budget", "left", "to_collect")}
    t.update({k: 0 for k in KIND_COLS + ("campaigns",)})
    bal, has_bal = ZERO, False
    for r in rows:
        for k in t:
            t[k] += r[k]
        if r["balance"] is not None:
            bal += r["balance"]
            has_bal = True
    t["balance"] = bal if has_bal else None
    t["clients"] = len(rows)
    return t


def _jsonable(r: dict) -> dict:
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in r.items()}


# ----------------------------------------------------------------------------- downloads

HEAD = ["Client", "Handled by", "Ad budget", "Ad spend: Meta", "Ad spend: Google", "Ad spend: other", "Ad spend total",
        "Left to spend", "Ad funds received", "To collect (these dates)", "To collect till date", "Our fee",
        "Service payments received", "Posts", "Reels", "Blogs", "Shoots", "SEO work", "Campaigns"]


def _line(r: dict) -> list:
    def n(v):
        return None if v is None else float(Decimal(v))
    return [r.get("client", "TOTAL"), ", ".join(r.get("handlers") or []), n(r["budget"]), n(r["spend_meta"]),
            n(r["spend_google"]), n(r["spend_other"]), n(r["spend"]), n(r["left"]), n(r["added"]), n(r["to_collect"]),
            n(r["balance"]), n(r["fees"]), n(r["service"]),
            r["post"], r["reel"], r["blog"], r["shoot"], r["seo"], r["campaigns"]]


def _period(d: dict) -> str:
    f = lambda s: date.fromisoformat(s).strftime("%d %b %Y")  # noqa: E731
    return f"{f(d['start'])} to {f(d['end'])}"


def excel(db: Session, user: User, start: date, end: date) -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    d = build(db, user, start, end)
    wb = Workbook()
    ws = wb.active
    ws.title = "All clients"
    ws.append(["Marketing report - all clients"])
    ws["A1"].font = Font(bold=True, size=14, color="1E3A8A")
    ws.append([f"Period: {_period(d)}   (to collect = ad spend − ad funds received; till date = all time; our fee is billed separately; posts count each carousel slide)"])
    ws.append([])
    ws.append(HEAD)
    for c in ws[4]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A"), Alignment(wrap_text=True)
    for r in d["rows"]:
        ws.append(_line(r))
    ws.append(_line(d["totals"] | {"client": f"TOTAL ({d['totals']['clients']} clients)", "handlers": []}))
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    money_cols = range(3, 14)
    for row in ws.iter_rows(min_row=5, max_row=ws.max_row):
        for c in row:
            if c.column in money_cols and c.value is not None:
                c.number_format = "#,##0.00"
    widths = [28, 24] + [13] * 11 + [8] * 6
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C5"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"Marketing report {d['start']} to {d['end']}.xlsx"


def pdf(db: Session, user: User, start: date, end: date) -> tuple[bytes, str]:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.services.estimates import _fonts

    d = build(db, user, start, end)
    font, bold = _fonts()
    rupee = "₹" if font.startswith("CT-") else "Rs."
    brand = colors.HexColor("#1e3a8a")

    def st(size=7.5, b=False, color=colors.black, align=0):
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=size * 1.3, textColor=color,
                              alignment=align)

    def p(v, **kw):
        return Paragraph(escape("" if v is None else str(v)), st(**kw))

    def money(v):
        if v is None:
            return "—"
        x = Decimal(v)
        return f"{x:,.0f}" if x == x.to_integral() else f"{x:,.2f}"

    head = ["Client", "Handled by", "Budget", "Meta", "Google", "Spend total", "Left", "Ad funds recd.", "To collect",
            "Till date", "Fee", "Service paid",
            "Posts", "Reels", "Blogs", "Shoots", "SEO", "Camp."]
    rows = [[p(h, b=True, color=colors.white, align=TA_RIGHT if i >= 2 else 0) for i, h in enumerate(head)]]

    def line(r, total=False):
        bal_red = r.get("balance") is not None and Decimal(r["balance"]) > 0
        cells = [p(r.get("client"), b=True), p(", ".join(r.get("handlers") or []))]
        for k in ("budget", "spend_meta", "spend_google", "spend", "left", "added", "to_collect"):
            cells.append(p(money(r[k]), align=TA_RIGHT, b=total or k == "spend"))
        cells.append(p(money(r["balance"]), align=TA_RIGHT, b=True, color=colors.HexColor("#b91c1c") if bal_red else colors.black))
        for k in ("fees", "service"):
            cells.append(p(money(r[k]), align=TA_RIGHT, b=total))
        for k in KIND_COLS + ("campaigns",):
            cells.append(p(r[k], align=TA_RIGHT, b=total))
        return cells

    for r in d["rows"]:
        rows.append(line(r))
    rows.append(line(d["totals"] | {"client": f"TOTAL ({d['totals']['clients']} clients)", "handlers": []}, total=True))
    widths = [34 * mm, 24 * mm] + [15.5 * mm] * 10 + [9 * mm] * 6
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), brand), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eef2ff")),
        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=8 * mm, rightMargin=8 * mm, topMargin=10 * mm,
                            bottomMargin=10 * mm, title="Marketing report - all clients")
    doc.build([p("Marketing report — all clients", size=14, b=True, color=brand), Spacer(1, 2 * mm),
               p(f"Period: {_period(d)}  ·  Amounts in {rupee}  ·  To collect = ad spend − ad funds received · Till date = all time (red = owing) · Our fee billed separately  ·  "
                 f"Posts count each carousel slide", size=8, color=colors.HexColor("#475569")),
               Spacer(1, 4 * mm), t])
    return buf.getvalue(), f"Marketing report {d['start']} to {d['end']}.pdf"
