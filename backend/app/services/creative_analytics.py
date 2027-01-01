"""v2.46: Design Analytics — graphic and video jobs, counted live from each job (Boss, 5 Dec 2026).

- Who sees what: the Boss sees all jobs; everyone else sees the jobs they made (designer / editor), gave or created.
- Each video job counts 1. A graphic job counts its graphics (v2.114, Boss 1 Jan 2027): each finished image = 1, each
  finished PDF = its number of pages (so a carousel of 8 slides = 8, as in v2.57), or the Boss's correction. All counts
  below are these; "designs" is the number of jobs. Status groups:
    approved = client approved; pending = still in progress (incl. with the assignee or the client);
    with client = waiting for the client's answer; rejected = sent back at least once (by the assignee or the client);
    posted / left to post = client-approved and marked posted or not.
- Filters: date range on the job date, type (graphic / video), client, category, status, person.
- Reports: Excel (summary, clients, categories, people, months, every job) and PDF.
"""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date
from html import escape

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import User, VideoJob
from app.services import video_jobs as vj
from app.services.errors import ForbiddenError, ServiceError

STATUS_FILTERS = {"approved": "Client approved", "pending": "Pending", "with_client": "With client",
                  "rejected": "Rejected at least once", "posted": "Posted", "not_posted": "Approved, not posted",
                  "cancelled": "Cancelled"}


def can_open(db: Session, user: User) -> bool:
    if vj.is_boss(user) or vj.is_giver(user) or vj.is_editor(user, "graphic") or vj.is_editor(user, "video"):
        return True
    return bool(db.scalar(select(VideoJob.id).where(or_(VideoJob.editor_id == user.id, VideoJob.giver_id == user.id)).limit(1)))


def _pct(a: int, b: int) -> int | None:
    return round(a * 100 / b) if b else None


def _jobs(db: Session, user: User, f: dict) -> list[VideoJob]:
    if not can_open(db, user):
        raise ForbiddenError("Design Analytics is for designers, video editors, the people who give them jobs and the Boss.")
    stmt = select(VideoJob).options(selectinload(VideoJob.mk_client), selectinload(VideoJob.editor),
                                    selectinload(VideoJob.giver))
    if not vj.is_boss(user):
        stmt = stmt.where(or_(VideoJob.editor_id == user.id, VideoJob.giver_id == user.id,
                              VideoJob.created_by_id == user.id))
    if f.get("kind") in ("graphic", "video"):
        stmt = stmt.where(VideoJob.kind == f["kind"])
    if f.get("start"):
        stmt = stmt.where(VideoJob.job_date >= f["start"])
    if f.get("end"):
        stmt = stmt.where(VideoJob.job_date <= f["end"])
    if f.get("client_id"):
        stmt = stmt.where(VideoJob.mk_client_id == f["client_id"])
    if f.get("category"):
        stmt = stmt.where(VideoJob.category == f["category"])
    if f.get("person_id"):
        stmt = stmt.where(VideoJob.editor_id == f["person_id"])
    st = f.get("status")
    if st == "cancelled":
        stmt = stmt.where(VideoJob.status == "cancelled")
    else:
        stmt = stmt.where(VideoJob.status != "cancelled")
        if st == "approved":
            stmt = stmt.where(VideoJob.status == "verified")
        elif st == "pending":
            stmt = stmt.where(VideoJob.status.in_(vj.OPEN))
        elif st == "with_client":
            stmt = stmt.where(VideoJob.status == "client_review")
        elif st == "rejected":
            stmt = stmt.where((VideoJob.internal_rejections + VideoJob.client_rejections) > 0)
        elif st == "posted":
            stmt = stmt.where(VideoJob.status == "verified", VideoJob.posted_on.is_not(None))
        elif st == "not_posted":
            stmt = stmt.where(VideoJob.status == "verified", VideoJob.posted_on.is_(None))
    rows = list(db.scalars(stmt.order_by(VideoJob.job_date.desc(), VideoJob.id.desc()).limit(20000)))
    # v2.114 (Boss, 1 Jan 2027): a designer's work counts every graphic — each finished image = 1, each PDF = its pages
    # (this also covers v2.57's carousel slides); the Boss can correct a job. Videos count 1 each.
    counts = vj.graphics_counts(db, [j.id for j in rows if j.kind == "graphic" and j.graphics_count is None])
    for j in rows:
        j._posts = vj.graphics_of(j, counts)
    return rows


def _w(j: VideoJob) -> int:
    return getattr(j, "_posts", 1)


def _tally(rows: list[VideoJob]) -> dict:
    """Counts are posts (a carousel = one per slide); rejection counts are the number of send-backs per job."""
    live = [j for j in rows if j.status != "cancelled"]
    total = sum(_w(j) for j in live)
    approved = [j for j in rows if j.status == "verified"]
    appr = sum(_w(j) for j in approved)
    rej_jobs = [j for j in rows if (j.internal_rejections or 0) + (j.client_rejections or 0) > 0]
    return {
        "total": total, "designs": len(live), "approved": appr,
        "pending": sum(_w(j) for j in rows if j.status in vj.OPEN),
        "with_client": sum(_w(j) for j in rows if j.status == "client_review"),
        "rejected": sum(_w(j) for j in rej_jobs),
        "internal_rejections": sum(j.internal_rejections or 0 for j in rows),
        "client_rejections": sum(j.client_rejections or 0 for j in rows),
        "posted": sum(_w(j) for j in approved if j.posted_on), "left_to_post": sum(_w(j) for j in approved if not j.posted_on),
        "approval_pct": _pct(appr, total),
        "first_time_pct": _pct(sum(_w(j) for j in approved if not (j.internal_rejections or j.client_rejections)), appr),
    }


def parse_filters(v: dict) -> dict:
    out = {}
    for k in ("start", "end"):
        x = v.get(k)
        if x:
            try:
                out[k] = x if isinstance(x, date) else date.fromisoformat(str(x))
            except ValueError:
                raise ServiceError("That date isn't valid.", field=k) from None
    if out.get("start") and out.get("end") and out["end"] < out["start"]:
        raise ServiceError("The end date is before the start date.", field="end")
    for k in ("client_id", "person_id"):
        if v.get(k):
            out[k] = int(v[k])
    if v.get("kind") in ("graphic", "video"):
        out["kind"] = v["kind"]
    if v.get("category") in vj.CATEGORIES:
        out["category"] = v["category"]
    if v.get("status") in STATUS_FILTERS:
        out["status"] = v["status"]
    return out


def dashboard(db: Session, user: User, f: dict) -> dict:
    rows = _jobs(db, user, f)
    by_client: dict[int, list[VideoJob]] = defaultdict(list)
    by_cat: dict[str, list[VideoJob]] = defaultdict(list)
    by_person: dict[int, list[VideoJob]] = defaultdict(list)
    by_month: dict[str, list[VideoJob]] = defaultdict(list)
    for j in rows:
        by_client[j.mk_client_id or 0].append(j)
        by_cat[j.category or "other"].append(j)
        by_person[j.editor_id].append(j)
        by_month[j.job_date.strftime("%Y-%m")].append(j)
    clients = []
    for cid, js in by_client.items():
        cats = defaultdict(list)
        for j in js:
            cats[j.category or "other"].append(j)
        clients.append({"client_id": cid or None, "client": js[0].mk_client.name if js[0].mk_client else "—",
                        **_tally(js),
                        "categories": [{"category": c, "label": vj.CATEGORIES.get(c, c), **_tally(x)}
                                       for c, x in sorted(cats.items(), key=lambda kv: -len(kv[1]))]})
    clients.sort(key=lambda r: (-r["total"], r["client"].lower()))
    people = [{"person_id": pid, "person": js[0].editor.full_name if js[0].editor else "—",
               "kinds": sorted({j.kind for j in js}), **_tally(js)} for pid, js in by_person.items()]
    people.sort(key=lambda r: (-r["total"], r["person"].lower()))
    months = [{"month": m, "label": date(int(m[:4]), int(m[5:]), 1).strftime("%b %Y"), **_tally(js)}
              for m, js in sorted(by_month.items())]
    cats = [{"category": c, "label": vj.CATEGORIES.get(c, c), **_tally(js)}
            for c, js in sorted(by_cat.items(), key=lambda kv: -len(kv[1]))]
    # filter options (from the jobs the user can see, without the filters)
    base = _jobs(db, user, {"status": None})
    client_opts = sorted({(j.mk_client_id, j.mk_client.name) for j in base if j.mk_client}, key=lambda x: x[1].lower())
    person_opts = sorted({(j.editor_id, j.editor.full_name) for j in base if j.editor}, key=lambda x: x[1].lower())
    return {
        "filters": {k: (v.isoformat() if isinstance(v, date) else v) for k, v in f.items()},
        "cards": _tally(rows), "clients": clients, "categories": cats, "people": people, "months": months,
        "jobs": [_job_row(j) for j in rows[:1000]], "jobs_total": len(rows),
        "options": {"clients": [{"id": i, "name": n} for i, n in client_opts],
                    "people": [{"id": i, "name": n} for i, n in person_opts],
                    "categories": vj.CATEGORIES, "statuses": STATUS_FILTERS},
        "is_boss": vj.is_boss(user),
    }


def _job_row(j: VideoJob) -> dict:
    return {"id": j.id, "code": f"{'GJ' if j.kind == 'graphic' else 'VJ'}-{j.id:04d}", "kind": j.kind, "posts": _w(j),
            "title": j.title, "client": j.mk_client.name if j.mk_client else "—",
            "category": vj.CATEGORIES.get(j.category or "", ""), "job_date": j.job_date.isoformat(),
            "status": j.status, "status_label": vj.STATUS[j.status],
            "person": j.editor.full_name if j.editor else "—", "assignee": j.giver.full_name if j.giver else "—",
            "internal_rejections": j.internal_rejections or 0, "client_rejections": j.client_rejections or 0,
            "posted_on": j.posted_on.isoformat() if j.posted_on else None, "posted_platform": j.posted_platform}


def _period(f: dict) -> str:
    s, e = f.get("start"), f.get("end")
    if s and e:
        return f"{s.strftime('%d %b %Y')} – {e.strftime('%d %b %Y')}"
    if s:
        return f"From {s.strftime('%d %b %Y')}"
    if e:
        return f"Up to {e.strftime('%d %b %Y')}"
    return "All dates"


# ----------------------------------------------------------------------------- Excel

def excel(db: Session, user: User, f: dict) -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    d = dashboard(db, user, f)
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1E3A8A")

    def sheet(ws, header: list[str], rows: list[list]) -> None:
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill, c.alignment = head, fill, Alignment(vertical="center")
        for r in rows:
            ws.append(r)
        for i, h in enumerate(header, 1):
            width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows if i - 1 < len(r) and r[i - 1] is not None] + [8])
            ws.column_dimensions[get_column_letter(i)].width = min(width + 2, 50)
        ws.freeze_panes = "A2"

    cols = ["Total posts", "Designs (jobs)", "Approved", "Pending", "With client", "Rejected", "Sent back by assignee",
            "Rejected by client", "Posted", "Left to post", "Approval %", "First-time approval %"]

    def nums(t: dict) -> list:
        return [t["total"], t["designs"], t["approved"], t["pending"], t["with_client"], t["rejected"], t["internal_rejections"],
                t["client_rejections"], t["posted"], t["left_to_post"], t["approval_pct"], t["first_time_pct"]]

    ws = wb.active
    ws.title = "Summary"
    ws.append(["Design Analytics"])
    ws["A1"].font = Font(bold=True, size=14, color="1E3A8A")
    ws.append([f"Period: {_period(f)}"])
    ws.append(["Counts are posts: each slide of a carousel counts as one post."])
    ws.append([])
    for k, v in zip(cols, nums(d["cards"])):
        ws.append([k, v])
    ws.column_dimensions["A"].width = 26
    sheet(wb.create_sheet("Clients"), ["Client"] + cols, [[r["client"]] + nums(r) for r in d["clients"]])
    sheet(wb.create_sheet("Client x category"), ["Client", "Category"] + cols,
          [[r["client"], c["label"]] + nums(c) for r in d["clients"] for c in r["categories"]])
    sheet(wb.create_sheet("Categories"), ["Category"] + cols, [[r["label"]] + nums(r) for r in d["categories"]])
    sheet(wb.create_sheet("People"), ["Designer / editor"] + cols, [[r["person"]] + nums(r) for r in d["people"]])
    sheet(wb.create_sheet("Months"), ["Month"] + cols, [[r["label"]] + nums(r) for r in d["months"]])
    rows = _jobs(db, user, f)
    sheet(wb.create_sheet("All jobs"),
          ["Code", "Type", "Date", "Client", "Category", "Posts", "Title", "Status", "Designer / editor", "Assignee",
           "Sent back by assignee", "Rejected by client", "Posted on", "Platform"],
          [[r["code"], r["kind"].title(), r["job_date"], r["client"], r["category"], r["posts"], r["title"], r["status_label"],
            r["person"], r["assignee"], r["internal_rejections"], r["client_rejections"], r["posted_on"] or "",
            r["posted_platform"] or ""] for r in (_job_row(j) for j in rows)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"Design analytics {date.today().isoformat()}.xlsx"


# ----------------------------------------------------------------------------- PDF

def pdf(db: Session, user: User, f: dict) -> tuple[bytes, str]:
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.models import BillingProfile
    from app.services.estimates import _fonts
    from app.services.order_pdf import PRINT_INK, PRINT_LINES, PRINT_MUTED

    d = dashboard(db, user, f)
    font, bold = _fonts()
    prof = db.get(BillingProfile, "yce_network")
    seller = (prof.trade_name or prof.legal_name) if prof else "YCE Network"
    ink, muted, line = colors.HexColor(PRINT_INK), colors.HexColor(PRINT_MUTED), colors.HexColor(PRINT_LINES)
    brand = colors.HexColor("#1e3a8a")

    def st(size=9, b=False, color=ink, align=0):
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=size * 1.35, textColor=color,
                              alignment=align)

    def p(txt, **kw):
        return Paragraph(escape(str("" if txt is None else txt)), st(**kw))

    def table(header, rows, widths):
        data = [[p(h, size=8, b=True, color=colors.white, align=TA_RIGHT if i else 0) for i, h in enumerate(header)]]
        data += [[p(c, size=8, align=TA_RIGHT if i else 0) for i, c in enumerate(r)] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), brand), ("LINEBELOW", (0, 0), (-1, -1), 0.4, line),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return t

    pct = lambda v: "—" if v is None else f"{v}%"  # noqa: E731
    page = landscape(A4)
    W = page[0] - 24 * mm
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm,
                            bottomMargin=10 * mm, title="Design Analytics", author=seller)
    s = [p(seller, size=14, b=True, color=brand), p(f"Design Analytics · {_period(f)}", size=11, b=True),
         p("Filters: " + (", ".join(f"{k}: {v}" for k, v in d["filters"].items() if v and k not in ("start", "end")) or "none"),
           size=8, color=muted), Spacer(1, 3 * mm)]
    c = d["cards"]
    cards = [("Total", c["total"]), ("Approved", c["approved"]), ("Pending", c["pending"]), ("With client", c["with_client"]),
             ("Rejected", c["rejected"]), ("Posted", c["posted"]), ("Left to post", c["left_to_post"]),
             ("Approval", pct(c["approval_pct"])), ("First-time", pct(c["first_time_pct"]))]
    ct = Table([[p(k, size=7.5, color=muted) for k, _ in cards], [p(v, size=13, b=True) for _, v in cards]],
               colWidths=[W / len(cards)] * len(cards))
    ct.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, line), ("INNERGRID", (0, 0), (-1, -1), 0.3, line)]))
    s += [ct, Spacer(1, 4 * mm)]
    if d["months"]:
        dr = Drawing(W, 130)
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 30, 20, W - 60, 90
        bc.data = [[m["total"] for m in d["months"]], [m["approved"] for m in d["months"]], [m["rejected"] for m in d["months"]]]
        bc.categoryAxis.categoryNames = [m["label"] for m in d["months"]]
        bc.categoryAxis.labels.fontName = font
        bc.categoryAxis.labels.fontSize = 7
        bc.valueAxis.labels.fontName = font
        bc.valueAxis.labels.fontSize = 7
        bc.valueAxis.valueMin = 0
        for i, col in enumerate(("#94a3b8", "#047857", "#b91c1c")):
            bc.bars[i].fillColor = colors.HexColor(col)
            bc.bars[i].strokeColor = None
        dr.add(bc)
        dr.add(String(30, 118, "Month by month — grey: total, green: approved, red: rejected", fontName=font, fontSize=8,
                      fillColor=muted))
        s += [dr, Spacer(1, 2 * mm)]
    hdr = ["Total", "Approved", "Pending", "Rejected", "Posted", "Left", "Approval %"]

    def r(t):
        return [t["total"], t["approved"], t["pending"], t["rejected"], t["posted"], t["left_to_post"], pct(t["approval_pct"])]

    nw = 22 * mm
    s += [p("Client-wise", size=10.5, b=True, color=brand), Spacer(1, 1 * mm),
          table(["Client"] + hdr, [[x["client"]] + r(x) for x in d["clients"]] or [["No jobs"] + [""] * 7],
                [W - 7 * nw] + [nw] * 7), Spacer(1, 4 * mm)]
    s += [p("Category-wise", size=10.5, b=True, color=brand), Spacer(1, 1 * mm),
          table(["Category"] + hdr, [[x["label"]] + r(x) for x in d["categories"]] or [["No jobs"] + [""] * 7],
                [W - 7 * nw] + [nw] * 7), Spacer(1, 4 * mm)]
    s += [p("Designers / editors", size=10.5, b=True, color=brand), Spacer(1, 1 * mm),
          table(["Person"] + hdr + ["First-time %"], [[x["person"]] + r(x) + [pct(x["first_time_pct"])] for x in d["people"]]
                or [["No jobs"] + [""] * 8], [W - 8 * nw] + [nw] * 8)]
    doc.build(s)
    return buf.getvalue(), f"Design analytics {date.today().isoformat()}.pdf"
