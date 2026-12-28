"""v2.76 (Boss, 18 Dec 2026): "Ready to send plate" — the Designer In-charge picks one or more jobs whose final
copy Lallan Sir approved, attaches their CDR files, chooses the plate vendor and the printer and presses Send.
One e-mail goes from the company Gmail to the PLATE VENDOR with the CDR files (each file over the Gmail limit goes to the company Google Drive
and its link is put in the mail instead). The CDR files are NOT kept on the CRM server: they sit in a temporary
folder only while the mail is sent, then they are deleted. On success every job is marked "plate sent" to that
plate vendor (the order moves to Production) and the printer is recorded as its printing vendor (v2.77).
"""
from __future__ import annotations

import html
import shutil
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import SalesOrder, User, Vendor
from app.services import google_api, orders as base
from app.services import order_production as prod
from app.services.errors import ForbiddenError, ServiceError

MAX_JOBS = 20
MAX_FILE = 190 * 1024 * 1024  # one send is limited to 200 MB by the web server


def can_send(user: User) -> bool:
    # v2.97: plate designers send too
    return base.is_design_incharge(user) or base.is_admin(user) or "plate_designer" in (user.work_roles or [])


def ready_orders(db: Session, user: User) -> list[SalesOrder]:
    if not can_send(user):
        raise ForbiddenError("Only plate designers or the Designer In-charge send plates.")
    return list(db.scalars(
        select(SalesOrder).options(selectinload(SalesOrder.items))
        .where(SalesOrder.stage == "plate", SalesOrder.stage_status.in_((prod.READY_TO_SEND, "pending", "in_process")),
               SalesOrder.inactive_at.is_(None))
        .order_by(SalesOrder.updated_at.asc())))


def _spec(o: SalesOrder) -> list[str]:
    from app.services import order_items

    items = list(o.items) or [order_items.from_order(o)]
    out = []
    for it in items:
        g = (lambda k: it.get(k)) if isinstance(it, dict) else (lambda k, it=it: getattr(it, k, None))
        bits = [x for x in (g("finished_size"), g("paper_type"), f"{g('gsm')} GSM" if g("gsm") else None,
                            g("paper_size"), g("printing_colours"), g("printing_sides"),
                            (f"{g('lamination')} lamination" + (f" ({g('lamination_sides')})" if g("lamination_sides") else ""))
                            if order_items.has_lamination(g("lamination")) else None) if x]
        line = f"{g('product')} × {g('quantity')} {g('unit') or ''}".strip()
        if bits:
            line += " — " + ", ".join(str(b) for b in bits)
        if g("finishing"):
            line += f" · Finishing: {g('finishing')}"
        out.append(line)
    return out


def ready_out(o: SalesOrder) -> dict:
    return {"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
            "customer_company": o.customer_company, "products": _spec(o), "pair_id": o.plate_pair_id,
            "plate_designer_id": o.plate_designer_id or o.designer_id,
            "approved_at": o.updated_at.isoformat() if o.updated_at else None}


async def send(db: Session, user: User, *, order_ids: list[int], vendor_id: int, printer_id: int,
               note: str | None, files: dict[int, list], ip: str | None) -> dict:
    """v2.77: the e-mail goes to the PLATE VENDOR; the printer (one for all jobs in the send) is only recorded
    in the CRM as each job's printing vendor - the e-mail says nothing about it."""
    from app.services import order_payments as pay
    from app.services.tasks import today

    if not can_send(user):
        raise ForbiddenError("Only plate designers or the Designer In-charge send plates.")
    ids = list(dict.fromkeys(order_ids))
    if not ids:
        raise ServiceError("Tick at least one job.")
    if len(ids) > MAX_JOBS:
        raise ServiceError(f"Up to {MAX_JOBS} jobs in one e-mail.")
    vendor = db.get(Vendor, vendor_id)
    if vendor is None or not vendor.is_active:
        raise ServiceError("Choose an active plate vendor.", field="vendor_id")
    if "plate" not in (vendor.services or []):
        raise ServiceError(f"{vendor.name} isn't marked as a Plate vendor.", field="vendor_id")
    if not (vendor.email or "").strip():
        raise ServiceError(f"{vendor.name} has no e-mail address. Add it in Vendors first.", field="vendor_id")
    printer = db.get(Vendor, printer_id) if printer_id else None
    if printer is None or not printer.is_active or "printing" not in (printer.services or []):
        raise ServiceError("Choose the printer (a vendor marked Printing).", field="printer_id")
    orders = {o.id: o for o in db.scalars(select(SalesOrder).options(selectinload(SalesOrder.items))
                                          .where(SalesOrder.id.in_(ids)))}
    for oid in ids:
        o = orders.get(oid)
        if o is None or o.stage != "plate" or o.stage_status not in (prod.READY_TO_SEND, "pending", "in_process"):
            raise ServiceError(f"Order {o.order_code if o else oid} isn't ready to send any more. Refresh the list.")
        if not files.get(oid) and not (o.plate_pair_id in ids and files.get(o.plate_pair_id)):  # v2.97: one CDR per pair
            raise ServiceError(f"Attach the CDR file for {o.order_code}.")
        pay.require_verified_second(db, o)  # same check as marking the plate sent

    tmp = Path(tempfile.mkdtemp(prefix="ct360-plate-"))
    try:
        saved: dict[int, list[tuple[str, Path]]] = {}
        for oid in ids:
            for up in files[oid]:
                name = Path(up.filename or "file.cdr").name[:180] or "file.cdr"
                dest = tmp / f"{oid}-{len(saved.get(oid, []))}-{name}"
                size = 0
                with dest.open("wb") as fh:
                    while chunk := await up.read(1024 * 1024):
                        size += len(chunk)
                        if size > MAX_FILE:
                            raise ServiceError(f"{name} is too big (one send can carry up to 200 MB). Send it on its own or share it by Drive.")
                        fh.write(chunk)
                if size == 0:
                    raise ServiceError(f"{name} is empty.")
                saved.setdefault(oid, []).append((name, dest))

        # attach as many files as fit in Gmail's limit (smallest first); the rest go to Google Drive
        all_files = sorted(((oid, n, p) for oid, lst in saved.items() for n, p in lst), key=lambda x: x[2].stat().st_size)
        attach, links, used = [], {}, 0
        for oid, n, p in all_files:
            sz = p.stat().st_size
            if used + sz <= google_api.MAX_MAIL_ATTACH:
                attach.append((n, p, "application/octet-stream"))
                used += sz
            else:
                links[(oid, n)] = google_api.drive_upload(db, p, f"{orders[oid].order_code} - {n}")

        codes = ", ".join(orders[i].order_code for i in ids)
        subject = f"Plate job{'s' if len(ids) > 1 else ''}: {codes} — Yes Print"
        rows_html, rows_txt = [], []
        for i in ids:
            o = orders[i]
            fl = []
            if i not in saved and o.plate_pair_id in orders:  # v2.97: same plate as its linked order
                fl.append(f"same plate file as {html.escape(orders[o.plate_pair_id].order_code)}")
            for n, _ in saved.get(i, []):
                link = links.get((i, n))
                fl.append(f'<a href="{html.escape(link)}">{html.escape(n)}</a> (Google Drive)' if link
                          else f"{html.escape(n)} (attached)")
            rows_html.append(
                f"<tr><td style='padding:6px 10px;border:1px solid #ddd'><b>{html.escape(o.order_code)}</b></td>"
                f"<td style='padding:6px 10px;border:1px solid #ddd'>{'<br>'.join(html.escape(x) for x in _spec(o))}</td>"
                f"<td style='padding:6px 10px;border:1px solid #ddd'>{'<br>'.join(fl)}</td></tr>")
            rows_txt.append(f"{o.order_code}: " + "; ".join(_spec(o)) + "\n   Files: " +
                            (", ".join(f"{n} ({links[(i, n)]})" if (i, n) in links else f"{n} (attached)"
                                       for n, _ in saved.get(i, [])) or "same plate file as its linked order"))
        note_t = (note or "").strip()
        html_body = (
            f"<p>Dear {html.escape(vendor.contact_person or vendor.name)},</p>"
            f"<p>Please make the plate{'s' if len(ids) > 1 else ''} for the following job{'s' if len(ids) > 1 else ''}:</p>"
            "<table style='border-collapse:collapse;font-family:Arial,sans-serif;font-size:13px'>"
            "<tr style='background:#f1f5f9'><th style='padding:6px 10px;border:1px solid #ddd'>Order</th>"
            "<th style='padding:6px 10px;border:1px solid #ddd'>Job</th><th style='padding:6px 10px;border:1px solid #ddd'>Files</th></tr>"
            + "".join(rows_html) + "</table>"
            + (f"<p><b>Note:</b> {html.escape(note_t)}</p>" if note_t else "")
            + f"<p>Thank you,<br>{html.escape(user.full_name)}<br>Yes Print</p>")
        text_body = (f"Dear {vendor.contact_person or vendor.name},\n\nPlease make the plate(s) for:\n\n"
                     + "\n".join(rows_txt) + (f"\n\nNote: {note_t}" if note_t else "")
                     + f"\n\nThank you,\n{user.full_name}\nYes Print")
        msg_id = google_api.send_mail(db, to=vendor.email.strip(), subject=subject, html=html_body, text=text_body,
                                      attachments=attach)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # the CDR files are never kept

    on = today()
    for i in ids:
        o = orders[i]
        names = [n for n, _ in saved.get(i, [])]
        prod.set_plate(db, user, o, status="sent", vendor_id=vendor.id, vendor_sent_on=on, ip=ip, via_email=True,
                       remarks=f"Emailed to {vendor.name} ({vendor.email.strip()}): {', '.join(names)}"
                               f" · printer: {printer.name}" + (f" · {note_t}" if note_t else ""))
        pr = prod._by_key(prod.processes(db, o)).get("printing")  # v2.77: the printer is filled in for printing
        if pr is not None and pr.vendor_id is None:
            pr.vendor_id, pr.vendor_name = printer.id, printer.name
            pr.vendor_contact = " · ".join(x for x in (printer.contact_person, printer.phone) if x) or None
        base._event(db, o, user, "order.plate_emailed", ip=ip,
                    details={"vendor": vendor.name, "email": vendor.email.strip(), "printer": printer.name, "files": names,
                             "drive_links": [links[(i, n)] for n in names if (i, n) in links], "gmail_id": msg_id,
                             "with": [orders[j].order_code for j in ids if j != i]})
    return {"sent": len(ids), "to": vendor.email.strip(), "printer": printer.name, "attached": len(attach),
            "drive_links": len(links)}
