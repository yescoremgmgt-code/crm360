"""v2.54: GST reports from the CRM's bills (the Boss, Satish and Lalan; agreed 9 Dec 2026).

Built from the bills (invoices) of one billing business (Yes Print, YCE Network …: each has its own GSTIN) between two
dates. Cancelled bills are left out of every total and listed separately (and counted in "Documents issued").

Reports (Excel unless noted):
- gstr1        GSTR-1 workbook: b2b, b2cl, b2cs, hsn (B2B), hsn (B2C), docs — laid out like the GST offline tool
- gstr1_json   GSTR-1 JSON (one month) for the GST portal / offline tool — check it in the offline tool before filing
- gstr3b       GSTR-3B help: 3.1(a) outward taxable supplies, 3.2 inter-state supplies to unregistered persons
- sales_register   bill-wise register (cancelled bills shown as cancelled)
- item_register    line-wise register (every line of every bill)
- b2b, b2cl, b2cs, hsn, docs   the single GSTR-1 tables
- rate_summary     totals by GST rate
- state_summary    totals by place of supply
- monthly_summary  totals month by month
- cancelled        cancelled bills

Rules used:
- B2B: the customer has a GSTIN.
- B2CL: no GSTIN, inter-state, bill value above ₹1,00,000 (from the August 2024 tax period).
- B2CS: every other bill without a GSTIN, summed by place of supply and rate.
- HSN summary (Table 12): split into B2B and B2C (from the May 2025 tax period).
"""
from __future__ import annotations

import io
import json
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import BillingProfile, Invoice, User
from app.services import orders as base
from app.services.billing import BUSINESSES, STATES
from app.services.errors import ForbiddenError, ServiceError

ZERO = Decimal("0")
CENT = Decimal("0.01")
B2CL_LIMIT = Decimal("100000")
MAX_DAYS = 400
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
REPORTS = {
    "gstr1": "GSTR-1 workbook (all tables)",
    "gstr1_json": "GSTR-1 JSON for the GST portal (one month)",
    "gstr3b": "GSTR-3B summary (3.1 and 3.2)",
    "sales_register": "Sales register (bill-wise)",
    "item_register": "Item register (line-wise)",
    "b2b": "B2B invoices (4A)",
    "b2cl": "B2C large invoices (5)",
    "b2cs": "B2C small (7)",
    "hsn": "HSN / SAC summary (12, B2B and B2C)",
    "rate_summary": "Rate-wise summary",
    "state_summary": "Place of supply summary",
    "monthly_summary": "Month-wise summary",
    "docs": "Documents issued (13)",
    "cancelled": "Cancelled bills",
}
# unit on the bill → GST unit quantity code
UQC = {"pcs": "PCS", "piece": "PCS", "pieces": "PCS", "nos": "NOS", "no": "NOS", "number": "NOS", "set": "SET",
       "sets": "SET", "box": "BOX", "boxes": "BOX", "kg": "KGS", "kgs": "KGS", "pkt": "PAC", "packet": "PAC",
       "pack": "PAC", "bundle": "BDL", "roll": "ROL", "rolls": "ROL", "book": "NOS", "books": "NOS", "pad": "NOS",
       "pads": "NOS", "sqft": "SQF", "sq ft": "SQF", "mtr": "MTR", "meter": "MTR", "ream": "NOS", "sheet": "NOS",
       "sheets": "NOS", "service": "NA"}
UQC_LABEL = {"PCS": "PCS-PIECES", "NOS": "NOS-NUMBERS", "SET": "SET-SETS", "BOX": "BOX-BOX", "KGS": "KGS-KILOGRAMS",
             "PAC": "PAC-PACKS", "BDL": "BDL-BUNDLES", "ROL": "ROL-ROLLS", "SQF": "SQF-SQUARE FEET",
             "MTR": "MTR-METERS", "OTH": "OTH-OTHERS", "NA": "NA"}


def can_use(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "management")


def _need(user: User) -> None:
    if not can_use(user):
        raise ForbiddenError("Only the Boss, Satish Sir and Lalan Sir can download GST reports.")


def m(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def f(v) -> float:
    return float(m(v))


def pos(code: str) -> str:
    return f"{code}-{STATES.get(code, '')}"


def uqc(unit: str | None, hsn: str | None) -> str:
    if hsn and str(hsn).startswith("99"):
        return "NA"  # services
    return UQC.get((unit or "").strip().lower(), "OTH")


def options(db: Session, user: User) -> dict:
    _need(user)
    profs = db.scalars(select(BillingProfile).order_by(BillingProfile.business)).all()
    return {"businesses": [{"key": p.business, "label": BUSINESSES.get(p.business, p.business), "gstin": p.gstin}
                           for p in profs],
            "reports": [{"key": k, "label": v} for k, v in REPORTS.items()]}


# ----------------------------------------------------------------------------- data

def _bills(db: Session, business: str, start: date, end: date) -> tuple[BillingProfile, list[Invoice]]:
    if business not in BUSINESSES:
        raise ServiceError("Choose the business.", field="business")
    if start > end:
        raise ServiceError("The 'from' date is after the 'to' date.", field="start")
    if (end - start).days > MAX_DAYS:
        raise ServiceError("Choose at most about a year at a time.", field="end")
    prof = db.get(BillingProfile, business)
    if prof is None:
        raise ServiceError("This business's billing details aren't set up yet.", field="business")
    rows = db.scalars(select(Invoice).options(selectinload(Invoice.items))
                      .where(Invoice.business == business, Invoice.invoice_date >= start, Invoice.invoice_date <= end)
                      .order_by(Invoice.invoice_date, Invoice.seq)).all()
    return prof, list(rows)


def kind(inv: Invoice) -> str:
    if inv.customer_gstin:
        return "b2b"
    if inv.supply_type == "inter" and m(inv.grand_total) > B2CL_LIMIT:
        return "b2cl"
    return "b2cs"


def by_rate(inv: Invoice) -> dict[Decimal, dict]:
    """The bill's taxable value and taxes per GST rate."""
    out: dict[Decimal, dict] = {}
    for it in inv.items:
        r = m(it.gst_rate)
        x = out.setdefault(r, {"taxable": ZERO, "igst": ZERO, "cgst": ZERO, "sgst": ZERO})
        x["taxable"] += m(it.taxable)
        x["igst"] += m(it.igst)
        x["cgst"] += m(it.cgst)
        x["sgst"] += m(it.sgst)
    return out


def _live(rows: list[Invoice]) -> list[Invoice]:
    return [i for i in rows if i.status == "issued"]


def summary(db: Session, user: User, business: str, start: date, end: date) -> dict:
    _need(user)
    prof, rows = _bills(db, business, start, end)
    live = _live(rows)
    tot = {k: sum((m(getattr(i, f"{k}_total")) for i in live), ZERO) for k in ("taxable", "cgst", "sgst", "igst")}
    groups = {}
    for k in ("b2b", "b2cl", "b2cs"):
        g = [i for i in live if kind(i) == k]
        groups[k] = {"count": len(g), "taxable": sum((m(i.taxable_total) for i in g), ZERO),
                     "value": sum((m(i.grand_total) for i in g), ZERO)}
    return {"business": BUSINESSES.get(business, business), "gstin": prof.gstin, "start": start, "end": end,
            "bills": len(live), "cancelled": len(rows) - len(live), **tot,
            "tax": tot["cgst"] + tot["sgst"] + tot["igst"],
            "value": sum((m(i.grand_total) for i in live), ZERO), "groups": groups,
            "no_hsn": sum(1 for i in live for it in i.items if not (it.hsn or "").strip())}


# ----------------------------------------------------------------------------- tables

def t_b2b(live):
    rows = []
    for i in live:
        if kind(i) != "b2b":
            continue
        for r, x in sorted(by_rate(i).items()):
            rows.append([i.customer_gstin, i.customer_name, i.invoice_no, i.invoice_date, f(i.grand_total),
                         pos(i.customer_state_code), "N", None, "Regular B2B", None, f(r), f(x["taxable"]), 0.0])
    return (["GSTIN/UIN of Recipient", "Receiver Name", "Invoice Number", "Invoice date", "Invoice Value",
             "Place Of Supply", "Reverse Charge", "Applicable % of Tax Rate", "Invoice Type", "E-Commerce GSTIN",
             "Rate", "Taxable Value", "Cess Amount"], rows)


def t_b2cl(live):
    rows = []
    for i in live:
        if kind(i) != "b2cl":
            continue
        for r, x in sorted(by_rate(i).items()):
            rows.append([i.invoice_no, i.invoice_date, f(i.grand_total), pos(i.customer_state_code), None, f(r),
                         f(x["taxable"]), 0.0, None])
    return (["Invoice Number", "Invoice date", "Invoice Value", "Place Of Supply", "Applicable % of Tax Rate",
             "Rate", "Taxable Value", "Cess Amount", "E-Commerce GSTIN"], rows)


def b2cs_groups(live, seller_code: str) -> dict:
    g: dict[tuple[str, Decimal], dict] = defaultdict(lambda: {"taxable": ZERO, "igst": ZERO, "cgst": ZERO, "sgst": ZERO})
    for i in live:
        if kind(i) != "b2cs":
            continue
        for r, x in by_rate(i).items():
            k = (i.customer_state_code, r)
            for a in ("taxable", "igst", "cgst", "sgst"):
                g[k][a] += x[a]
    return g


def t_b2cs(live, seller_code):
    rows = [["OE", pos(code), None, f(r), f(x["taxable"]), 0.0, None]
            for (code, r), x in sorted(b2cs_groups(live, seller_code).items())]
    return (["Type", "Place Of Supply", "Applicable % of Tax Rate", "Rate", "Taxable Value", "Cess Amount",
             "E-Commerce GSTIN"], rows)


def hsn_groups(live, which: str) -> dict:
    g: dict[tuple[str, str, Decimal], dict] = {}
    for i in live:
        b2b = kind(i) == "b2b"
        if (which == "b2b") != b2b:
            continue
        for it in i.items:
            code = (it.hsn or "").strip() or "—"
            u = uqc(it.unit, code)
            k = (code, u, m(it.gst_rate))
            x = g.setdefault(k, {"desc": it.description[:30], "qty": ZERO, "value": ZERO, "taxable": ZERO,
                                 "igst": ZERO, "cgst": ZERO, "sgst": ZERO})
            x["qty"] += ZERO if u == "NA" else Decimal(it.quantity)
            x["taxable"] += m(it.taxable)
            x["igst"] += m(it.igst)
            x["cgst"] += m(it.cgst)
            x["sgst"] += m(it.sgst)
            x["value"] += m(it.taxable) + m(it.igst) + m(it.cgst) + m(it.sgst)
    return g


HSN_HDR = ["HSN", "Description", "UQC", "Total Quantity", "Total Value", "Rate", "Taxable Value",
           "Integrated Tax Amount", "Central Tax Amount", "State/UT Tax Amount", "Cess Amount"]


def t_hsn(live, which):
    rows = [[code, x["desc"], UQC_LABEL.get(u, u), float(x["qty"]), f(x["value"]), f(r), f(x["taxable"]),
             f(x["igst"]), f(x["cgst"]), f(x["sgst"]), 0.0]
            for (code, u, r), x in sorted(hsn_groups(live, which).items())]
    return (HSN_HDR, rows)


def doc_series(rows: list[Invoice]) -> list[dict]:
    """Bill numbers issued, per financial year series (prefix/FY), with cancelled counts."""
    series: dict[str, list[Invoice]] = defaultdict(list)
    for i in rows:
        # v2.98: plain numbers are one series; bills recorded from other software are their own series
        key = i.invoice_no.rsplit("/", 1)[0] if "/" in i.invoice_no else ""
        if getattr(i, "source", "crm") == "other":
            key = "other software " + key
        series[key].append(i)
    out = []
    for _, lst in sorted(series.items()):
        lst.sort(key=lambda i: abs(i.seq))
        out.append({"from": lst[0].invoice_no, "to": lst[-1].invoice_no, "total": len(lst),
                    "cancelled": sum(1 for i in lst if i.status != "issued")})
    return out


def t_docs(rows):
    return (["Nature of Document", "Sr. No. From", "Sr. No. To", "Total Number", "Cancelled"],
            [["Invoices for outward supply", d["from"], d["to"], d["total"], d["cancelled"]] for d in doc_series(rows)])


def t_register(rows):
    out = []
    for i in rows:
        live = i.status == "issued"
        out.append([i.invoice_date, i.invoice_no, i.customer_name, i.customer_gstin, pos(i.customer_state_code),
                    {"b2b": "B2B", "b2cl": "B2C Large", "b2cs": "B2C Small"}[kind(i)],
                    "Intra-state" if i.supply_type == "intra" else "Inter-state",
                    f(i.taxable_total) if live else 0.0, f(i.cgst_total) if live else 0.0,
                    f(i.sgst_total) if live else 0.0, f(i.igst_total) if live else 0.0,
                    f(i.round_off) if live else 0.0, f(i.grand_total) if live else 0.0,
                    "Cancelled" if not live else "Issued"])
    return (["Date", "Bill no.", "Customer", "GSTIN", "Place of supply", "Type", "Supply", "Taxable value", "CGST",
             "SGST", "IGST", "Round off", "Bill value", "Status"], out)


def t_items(rows):
    out = []
    for i in rows:
        if i.status != "issued":
            continue
        for it in sorted(i.items, key=lambda x: x.position):
            out.append([i.invoice_date, i.invoice_no, i.customer_name, i.customer_gstin, it.description, it.hsn,
                        float(it.quantity), it.unit, f(it.rate), f(it.discount), f(it.taxable), f(it.gst_rate),
                        f(it.cgst), f(it.sgst), f(it.igst), f(m(it.taxable) + m(it.cgst) + m(it.sgst) + m(it.igst))])
    return (["Date", "Bill no.", "Customer", "GSTIN", "Description", "HSN/SAC", "Qty", "Unit", "Rate", "Discount",
             "Taxable value", "GST %", "CGST", "SGST", "IGST", "Line total"], out)


def _sum_by(live, keyf) -> dict:
    g: dict = defaultdict(lambda: {"bills": set(), "taxable": ZERO, "cgst": ZERO, "sgst": ZERO, "igst": ZERO})
    for i in live:
        for r, x in by_rate(i).items():
            k = keyf(i, r)
            g[k]["bills"].add(i.id)
            for a in ("taxable", "cgst", "sgst", "igst"):
                g[k][a] += x[a]
    return g


def _sum_rows(g):
    return [[*([k] if not isinstance(k, tuple) else list(k)), len(x["bills"]), f(x["taxable"]), f(x["cgst"]),
             f(x["sgst"]), f(x["igst"]), f(x["cgst"] + x["sgst"] + x["igst"]),
             f(x["taxable"] + x["cgst"] + x["sgst"] + x["igst"])] for k, x in sorted(g.items())]


TOT_HDR = ["Bills", "Taxable value", "CGST", "SGST", "IGST", "Total tax", "Total value"]


def t_rate(live):
    return (["GST rate %"] + TOT_HDR, _sum_rows(_sum_by(live, lambda i, r: f(r))))


def t_state(live):
    return (["Place of supply"] + TOT_HDR, _sum_rows(_sum_by(live, lambda i, r: pos(i.customer_state_code))))


def t_month(live):
    return (["Month"] + TOT_HDR, _sum_rows(_sum_by(live, lambda i, r: i.invoice_date.strftime("%Y-%m"))))


def t_cancelled(rows):
    out = [[i.invoice_date, i.invoice_no, i.customer_name, i.customer_gstin, f(i.grand_total),
            i.cancelled_at.date() if i.cancelled_at else None, i.cancel_reason]
           for i in rows if i.status != "issued"]
    return (["Date", "Bill no.", "Customer", "GSTIN", "Bill value", "Cancelled on", "Reason"], out)


def t_3b(live):
    tax = {k: sum((m(getattr(i, f"{k}_total")) for i in live), ZERO) for k in ("taxable", "igst", "cgst", "sgst")}
    rows = [["3.1(a) Outward taxable supplies (other than zero rated, nil rated and exempted)", f(tax["taxable"]),
             f(tax["igst"]), f(tax["cgst"]), f(tax["sgst"]), 0.0]]
    zero = [i for i in live if all(m(it.gst_rate) == 0 for it in i.items)]
    if zero:
        rows.append(["Of which bills at 0% GST (check if nil-rated / exempt)", f(sum((m(i.taxable_total) for i in zero), ZERO)),
                     0.0, 0.0, 0.0, 0.0])
    rows.append([])
    rows.append(["3.2 Inter-state supplies to unregistered persons (by place of supply)", None, None, None, None, None])
    g: dict = defaultdict(lambda: {"taxable": ZERO, "igst": ZERO})
    for i in live:
        if not i.customer_gstin and i.supply_type == "inter":
            g[pos(i.customer_state_code)]["taxable"] += m(i.taxable_total)
            g[pos(i.customer_state_code)]["igst"] += m(i.igst_total)
    for k, x in sorted(g.items()):
        rows.append([k, f(x["taxable"]), f(x["igst"]), None, None, None])
    return (["Nature of supplies", "Total taxable value", "Integrated tax", "Central tax", "State/UT tax", "Cess"], rows)


# ----------------------------------------------------------------------------- files

def _sheet(wb, title: str, table, first: bool = False):
    from openpyxl.styles import Font, PatternFill

    hdr, rows = table
    ws = wb.active if first else wb.create_sheet()
    ws.title = title[:31]
    ws.append(hdr)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A")
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, date):
                c.number_format = "DD-MMM-YYYY"
            elif isinstance(c.value, float):
                c.number_format = "#,##0.00"
    for i, h in enumerate(hdr, start=1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:300] if len(r) >= i and r[i - 1] is not None])
        ws.column_dimensions[ws.cell(1, i).column_letter].width = min(max(10, width + 2), 60)
    ws.freeze_panes = "A2"
    return ws


def _wb(sheets: list[tuple[str, tuple]]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    for n, (title, table) in enumerate(sheets):
        _sheet(wb, title, table, first=n == 0)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def gstr1_json(prof: BillingProfile, live: list[Invoice], rows: list[Invoice], start: date, end: date) -> bytes:
    if (start.year, start.month) != (end.year, end.month):
        raise ServiceError("The GSTR-1 JSON is for one month: choose dates in the same month.", field="end")
    if not prof.gstin:
        raise ServiceError("This business has no GSTIN in its billing details.", field="business")
    idt = lambda d: d.strftime("%d-%m-%Y")  # noqa: E731

    def itms(i, inter_only=False):
        out = []
        for r, x in sorted(by_rate(i).items()):
            det = {"txval": f(x["taxable"]), "rt": f(r), "iamt": f(x["igst"]), "csamt": 0.0}
            if not inter_only:
                det.update(camt=f(x["cgst"]), samt=f(x["sgst"]))
            out.append({"num": int(r * 100) + 1, "itm_det": det})
        return out

    b2b: dict[str, list] = defaultdict(list)
    for i in live:
        if kind(i) == "b2b":
            b2b[i.customer_gstin].append({"inum": i.invoice_no, "idt": idt(i.invoice_date), "val": f(i.grand_total),
                                          "pos": i.customer_state_code, "rchrg": "N", "inv_typ": "R", "itms": itms(i)})
    b2cl: dict[str, list] = defaultdict(list)
    for i in live:
        if kind(i) == "b2cl":
            b2cl[i.customer_state_code].append({"inum": i.invoice_no, "idt": idt(i.invoice_date), "val": f(i.grand_total),
                                                "itms": itms(i, inter_only=True)})
    b2cs = []
    for (code, r), x in sorted(b2cs_groups(live, prof.state_code).items()):
        intra = code == prof.state_code
        row = {"sply_ty": "INTRA" if intra else "INTER", "pos": code, "typ": "OE", "txval": f(x["taxable"]), "rt": f(r),
               "csamt": 0.0}
        row.update({"camt": f(x["cgst"]), "samt": f(x["sgst"])} if intra else {"iamt": f(x["igst"])})
        b2cs.append(row)

    def hsn_list(which):
        out = []
        for n, ((code, u, r), x) in enumerate(sorted(hsn_groups(live, which).items()), start=1):
            out.append({"num": n, "hsn_sc": code, "desc": x["desc"], "uqc": u, "qty": float(x["qty"]), "rt": f(r),
                        "txval": f(x["taxable"]), "iamt": f(x["igst"]), "camt": f(x["cgst"]), "samt": f(x["sgst"]),
                        "csamt": 0.0})
        return out

    docs = [{"num": n, "from": d["from"], "to": d["to"], "totnum": d["total"], "cancel": d["cancelled"],
             "net_issue": d["total"] - d["cancelled"]} for n, d in enumerate(doc_series(rows), start=1)]
    data = {"gstin": prof.gstin, "fp": end.strftime("%m%Y")}
    if b2b:
        data["b2b"] = [{"ctin": k, "inv": v} for k, v in sorted(b2b.items())]
    if b2cl:
        data["b2cl"] = [{"pos": k, "inv": v} for k, v in sorted(b2cl.items())]
    if b2cs:
        data["b2cs"] = b2cs
    data["hsn"] = {"hsn_b2b": hsn_list("b2b"), "hsn_b2c": hsn_list("b2c")}
    if docs:
        data["doc_issue"] = {"doc_det": [{"doc_num": 1, "doc_typ": "Invoices for outward supply", "docs": docs}]}
    return json.dumps(data, ensure_ascii=False, indent=1).encode()


def download(db: Session, user: User, business: str, start: date, end: date, report: str) -> tuple[bytes, str, str]:
    _need(user)
    if report not in REPORTS:
        raise ServiceError("Choose the report.", field="report")
    prof, rows = _bills(db, business, start, end)
    live = _live(rows)
    tag = f"{prof.invoice_prefix or business}_{start:%d%b%Y}-{end:%d%b%Y}"
    if report == "gstr1_json":
        return gstr1_json(prof, live, rows, start, end), f"GSTR1_{prof.gstin or business}_{end:%m%Y}.json", "application/json"
    tables = {
        "gstr1": [("b2b", t_b2b(live)), ("b2cl", t_b2cl(live)), ("b2cs", t_b2cs(live, prof.state_code)),
                  ("hsn(b2b)", t_hsn(live, "b2b")), ("hsn(b2c)", t_hsn(live, "b2c")), ("docs", t_docs(rows))],
        "gstr3b": [("GSTR-3B", t_3b(live))],
        "sales_register": [("Sales register", t_register(rows))],
        "item_register": [("Item register", t_items(rows))],
        "b2b": [("b2b", t_b2b(live))],
        "b2cl": [("b2cl", t_b2cl(live))],
        "b2cs": [("b2cs", t_b2cs(live, prof.state_code))],
        "hsn": [("hsn(b2b)", t_hsn(live, "b2b")), ("hsn(b2c)", t_hsn(live, "b2c"))],
        "rate_summary": [("Rate-wise", t_rate(live))],
        "state_summary": [("Place of supply", t_state(live))],
        "monthly_summary": [("Month-wise", t_month(live))],
        "docs": [("docs", t_docs(rows))],
        "cancelled": [("Cancelled", t_cancelled(rows))],
    }[report]
    name = {"gstr1": "GSTR1"}.get(report, report)
    return _wb(tables), f"{name}_{tag}.xlsx", XLSX
