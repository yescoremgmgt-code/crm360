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


def ready_orders(db: Session, user: User, *, direct: bool = False) -> list[SalesOrder]:
    if not can_send(user):
        raise ForbiddenError("Only plate designers or the Designer In-charge send plates.")
    return list(db.scalars(
        select(SalesOrder).options(selectinload(SalesOrder.items))
        .where(SalesOrder.stage == "plate", SalesOrder.stage_status.in_((prod.READY_TO_SEND, "pending", "in_process")),
               SalesOrder.inactive_at.is_(None), SalesOrder.no_plate.is_(direct))  # v2.109: direct print separately
        .order_by(SalesOrder.updated_at.asc())))


def _spec(o: SalesOrder) -> list[str]:
    from app.services import order_items

    from app.services.order_parts import work_items

    items = work_items(o) or [order_items.from_order(o)]  # v2.108: a main order's products that went in a part are left out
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


def _second_ok(o: SalesOrder) -> bool:
    from sqlalchemy.orm import object_session

    from app.services import order_payments as pay
    from app.services.errors import ServiceError as _SE

    try:
        pay.require_verified_second(object_session(o), o)
        return True
    except _SE:
        return False


def ready_out(o: SalesOrder) -> dict:
    return {"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
            "customer_company": o.customer_company, "products": _spec(o), "pair_id": o.plate_pair_id,
            "group_id": o.print_group_id, "no_plate": bool(o.no_plate),  # v2.109
            "second_ok": _second_ok(o),  # v2.113: 2nd payment proof attached, or allowed without
            "plate_designer_id": o.plate_designer_id or o.designer_id,
            "approved_at": o.updated_at.isoformat() if o.updated_at else None}


def _check(db: Session, user: User, *, order_ids: list[int], vendor_id: int, printer_id: int, has_files,
           direct: bool = False, plates: int | None = None):
    """The checks before anything is sent (same for both ways of sending).
    v2.109 direct print: no plate vendor — the e-mail goes to the printer."""
    from app.services import order_payments as pay

    if not can_send(user):
        raise ForbiddenError("Only plate designers or the Designer In-charge send plates.")
    ids = list(dict.fromkeys(order_ids))
    if not ids:
        raise ServiceError("Tick at least one job.")
    if len(ids) > MAX_JOBS:
        raise ServiceError(f"Up to {MAX_JOBS} jobs in one e-mail.")
    if not direct:  # v2.112: one total number of plates for the whole e-mail (internal record)
        from app.services.plate_records import clean_plates

        clean_plates(plates)
    printer = db.get(Vendor, printer_id) if printer_id else None
    if printer is None or not printer.is_active or "printing" not in (printer.services or []):
        raise ServiceError("Choose the printer (a vendor marked Printing).", field="printer_id")
    if direct:
        vendor = printer
        if not (vendor.email or "").strip():
            raise ServiceError(f"{vendor.name} has no e-mail address. Add it in Vendors first.", field="printer_id")
    else:
        vendor = db.get(Vendor, vendor_id)
        if vendor is None or not vendor.is_active:
            raise ServiceError("Choose an active plate vendor.", field="vendor_id")
        if "plate" not in (vendor.services or []):
            raise ServiceError(f"{vendor.name} isn't marked as a Plate vendor.", field="vendor_id")
        if not (vendor.email or "").strip():
            raise ServiceError(f"{vendor.name} has no e-mail address. Add it in Vendors first.", field="vendor_id")
    orders = {o.id: o for o in db.scalars(select(SalesOrder).options(selectinload(SalesOrder.items))
                                          .where(SalesOrder.id.in_(ids)))}
    for oid in ids:
        o = orders.get(oid)
        if o is None or o.stage != "plate" or o.stage_status not in (prod.READY_TO_SEND, "pending", "in_process"):
            raise ServiceError(f"Order {o.order_code if o else oid} isn't ready to send any more. Refresh the list.")
        if bool(o.no_plate) != direct:
            raise ServiceError(f"{o.order_code} is a {'plate' if direct else 'direct print (no plate)'} job — "
                               f"send it from the {'Plate' if direct else 'Direct to printer'} tab.")
        grouped = o.print_group_id and any(orders.get(x) is not None and orders[x].print_group_id == o.print_group_id
                                           and has_files(x) for x in ids)  # v2.109: one file set per print group
        if not has_files(oid) and not (o.plate_pair_id in ids and has_files(o.plate_pair_id)) and not grouped:
            raise ServiceError(f"Attach the {'print' if direct else 'CDR'} file for {o.order_code}.")
        pay.require_verified_second(db, o)  # same check as marking the plate sent

    return ids, vendor, printer, orders


def deliver(db: Session, user: User, *, ids: list[int], vendor: Vendor, printer: Vendor, orders: dict,
            note: str | None, saved: dict[int, list[tuple[str, Path]]], ip: str | None, direct: bool = False,
            plates: int | None = None) -> dict:
    """Big files to Google Drive, the rest attached, one Gmail to the plate vendor, then every job marked sent."""
    from app.services.tasks import today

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
    what = "Print" if direct else "Plate"  # v2.109
    subject = f"{what} job{'s' if len(ids) > 1 else ''}: {codes} — Yes Print"
    rows_html, rows_txt = [], []
    for i in ids:
        o = orders[i]
        fl = []
        if i not in saved and o.plate_pair_id in orders:  # v2.97: same plate as its linked order
            fl.append(f"same plate file as {html.escape(orders[o.plate_pair_id].order_code)}")
        elif i not in saved and o.print_group_id:  # v2.109: same file as its print group
            src = next((orders[j] for j in ids if j in saved and orders[j].print_group_id == o.print_group_id), None)
            if src is not None:
                fl.append(f"same print file as {html.escape(src.order_code)}")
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
                                   for n, _ in saved.get(i, [])) or "same file as its linked / grouped order"))
    note_t = (note or "").strip()
    html_body = (
        f"<p>Dear {html.escape(vendor.contact_person or vendor.name)},</p>"
        + (f"<p>Please print the following job{'s' if len(ids) > 1 else ''}:</p>" if direct else
           f"<p>Please make the plate{'s' if len(ids) > 1 else ''} for the following job{'s' if len(ids) > 1 else ''}:</p>")
        + ""
        "<table style='border-collapse:collapse;font-family:Arial,sans-serif;font-size:13px'>"
        "<tr style='background:#f1f5f9'><th style='padding:6px 10px;border:1px solid #ddd'>Order</th>"
        "<th style='padding:6px 10px;border:1px solid #ddd'>Job</th><th style='padding:6px 10px;border:1px solid #ddd'>Files</th></tr>"
        + "".join(rows_html) + "</table>"
        + (f"<p><b>Note:</b> {html.escape(note_t)}</p>" if note_t else "")
        + f"<p>Thank you,<br>{html.escape(user.full_name)}<br>Yes Print</p>")
    text_body = (f"Dear {vendor.contact_person or vendor.name},\n\n"
                 + ("Please print:\n\n" if direct else "Please make the plate(s) for:\n\n")
                 + "\n".join(rows_txt) + (f"\n\nNote: {note_t}" if note_t else "")
                 + f"\n\nThank you,\n{user.full_name}\nYes Print")
    msg_id = google_api.send_mail(db, to=vendor.email.strip(), subject=subject, html=html_body, text=text_body,
                                  attachments=attach)

    on = today()
    for i in ids:
        o = orders[i]
        names = [n for n, _ in saved.get(i, [])]
        if direct:  # v2.109: no plate — straight into production with this printer
            prod.direct_print_sent(db, user, o, printer=printer, ip=ip,
                                   remarks=f"No plate — e-mailed to printer {printer.name} ({vendor.email.strip()})"
                                           + (f": {', '.join(names)}" if names else "") + (f" · {note_t}" if note_t else ""))
        else:
            prod.set_plate(db, user, o, status="sent", vendor_id=vendor.id, vendor_sent_on=on, ip=ip, via_email=True,
                           remarks=f"Emailed to {vendor.name} ({vendor.email.strip()}): {', '.join(names)}"
                                   f" · printer: {printer.name}" + (f" · {note_t}" if note_t else ""))
        pr = prod._by_key(prod.processes(db, o)).get("printing")  # v2.77: the printer is filled in for printing
        if pr is not None and pr.vendor_id is None:
            pr.vendor_id, pr.vendor_name = printer.id, printer.name
            pr.vendor_contact = " · ".join(x for x in (printer.contact_person, printer.phone) if x) or None
        base._event(db, o, user, "order.plate_emailed", ip=ip,
                    details={"vendor": vendor.name, "email": vendor.email.strip(), "printer": printer.name, "files": names,
                             "direct_print": direct,
                             "drive_links": [links[(i, n)] for n in names if (i, n) in links], "gmail_id": msg_id,
                             "with": [orders[j].order_code for j in ids if j != i],
                             **({"plates": plates} if not direct and plates else {})})
    if not direct and plates:  # v2.112: one total for the whole e-mail
        from app.services.plate_records import record

        record(db, user, vendor=vendor, vendor_name=vendor.name, plates=int(plates),
               orders=[orders[i] for i in ids], manual=False, gmail_id=msg_id)
    return {"sent": len(ids), "to": vendor.email.strip(), "printer": printer.name, "attached": len(attach),
            "drive_links": len(links)}


async def send(db: Session, user: User, *, order_ids: list[int], vendor_id: int, printer_id: int,
               note: str | None, files: dict[int, list], ip: str | None, direct: bool = False,
               plates: int | None = None) -> dict:
    """v2.77: the e-mail goes to the PLATE VENDOR; the printer (one for all jobs in the send) is only recorded
    in the CRM as each job's printing vendor - the e-mail says nothing about it. (Files in one request.)"""
    ids, vendor, printer, orders = _check(db, user, order_ids=order_ids, vendor_id=vendor_id, printer_id=printer_id,
                                          has_files=lambda oid: bool(files.get(oid)), direct=direct, plates=plates)
    tmp = Path(tempfile.mkdtemp(prefix="ct360-plate-"))
    try:
        saved: dict[int, list[tuple[str, Path]]] = {}
        for oid in ids:
            for up in files.get(oid, []):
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
        return deliver(db, user, ids=ids, vendor=vendor, printer=printer, orders=orders, note=note, saved=saved, ip=ip,
                       direct=direct, plates=plates)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # the CDR files are never kept


# ----------------------------------------------------------------------------- v2.105: big files, in pieces, sent in the background
# (Boss, 29 Dec 2026: a 45 MB CDR took too long and failed with "Something went wrong".) The browser now uploads each
# file in 4 MB pieces (each piece is its own short request, retried if it fails, with a progress bar); then "Send"
# starts the Drive upload + Gmail in the background and the page checks every 2 seconds until it is done.
import json as _json
import threading
import time as _time
import uuid as _uuid

UP_ROOT = Path(tempfile.gettempdir()) / "ct360-plate-uploads"
BIG_MAX = 500 * 1024 * 1024  # per file, uploaded in pieces


def _clean_old() -> None:
    try:
        UP_ROOT.mkdir(parents=True, exist_ok=True)
        for d in UP_ROOT.iterdir():
            if _time.time() - d.stat().st_mtime > 24 * 3600:
                shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def _meta(upload_id: str) -> tuple[Path, dict]:
    if not upload_id or not all(c in "0123456789abcdef" for c in upload_id) or len(upload_id) != 32:
        raise ServiceError("Unknown upload.")
    d = UP_ROOT / upload_id
    try:
        return d, _json.loads((d / "meta.json").read_text())
    except (OSError, ValueError) as e:
        raise ServiceError("That upload has expired. Attach the file again.") from e


def upload_start(user: User, name: str, size: int) -> dict:
    if not can_send(user):
        raise ForbiddenError("Only plate designers or the Designer In-charge send plates.")
    name = Path(name or "file.cdr").name[:180] or "file.cdr"
    if size <= 0:
        raise ServiceError(f"{name} is empty.")
    if size > BIG_MAX:
        raise ServiceError(f"{name} is over 500 MB. Share it by Drive instead.")
    _clean_old()
    uid = _uuid.uuid4().hex
    d = UP_ROOT / uid
    d.mkdir(parents=True)
    (d / "meta.json").write_text(_json.dumps({"user_id": user.id, "name": name, "size": size}))
    (d / "data").write_bytes(b"")
    return {"id": uid, "chunk": 4 * 1024 * 1024}


def upload_chunk(user: User, upload_id: str, offset: int, data: bytes) -> dict:
    d, m = _meta(upload_id)
    if m["user_id"] != user.id:
        raise ForbiddenError("Not your upload.")
    f = d / "data"
    have = f.stat().st_size
    if offset < have:  # a retried piece that already arrived
        return {"received": have}
    if offset != have:
        raise ServiceError(f"Upload out of order (server has {have} bytes).")
    if have + len(data) > m["size"]:
        raise ServiceError("More data than the file size.")
    with f.open("ab") as fh:
        fh.write(data)
    return {"received": have + len(data)}


def _job_file(job_id: str) -> Path:
    if not job_id or not all(c in "0123456789abcdef" for c in job_id) or len(job_id) != 32:
        raise ServiceError("Unknown send.")
    return UP_ROOT / f"job-{job_id}.json"


def _job_write(job_id: str, data: dict) -> None:
    f = _job_file(job_id)
    tmpf = f.with_suffix(".tmp")
    tmpf.write_text(_json.dumps(data))
    tmpf.replace(f)


def send_uploaded(db: Session, user: User, *, order_ids: list[int], vendor_id: int, printer_id: int,
                  note: str | None, files: dict[int, list[str]], ip: str | None, direct: bool = False,
                  plates: int | None = None) -> dict:
    """Checks now (errors show at once), then the Drive upload + e-mail run in the background."""
    ids, vendor, printer, orders = _check(db, user, order_ids=order_ids, vendor_id=vendor_id, printer_id=printer_id,
                                          has_files=lambda oid: bool(files.get(oid)), direct=direct, plates=plates)
    saved: dict[int, list[tuple[str, str]]] = {}
    dirs: list[str] = []
    for oid in ids:
        for up in files.get(oid, []):
            d, m = _meta(up)
            if m["user_id"] != user.id:
                raise ForbiddenError("Not your upload.")
            if (d / "data").stat().st_size != m["size"]:
                raise ServiceError(f"{m['name']} hasn't finished uploading. Try Send again.")
            # the e-mail shows the real file name: give the data file that name
            named = d / m["name"]
            if not named.exists():
                (d / "data").rename(named)
            saved.setdefault(oid, []).append((m["name"], str(named)))
            dirs.append(str(d))
    job_id = _uuid.uuid4().hex
    UP_ROOT.mkdir(parents=True, exist_ok=True)
    _job_write(job_id, {"user_id": user.id, "status": "running", "message": "Sending…", "started": _time.time()})
    t = threading.Thread(target=_run_job, name=f"plate-send-{job_id[:8]}", daemon=True,
                         args=(job_id, user.id, ids, vendor.id, printer.id, note, saved, dirs, ip, direct, plates))
    t.start()
    return {"job_id": job_id}


def _run_job(job_id: str, user_id: int, ids: list[int], vendor_id: int, printer_id: int, note: str | None,
             saved: dict[int, list[tuple[str, str]]], dirs: list[str], ip: str | None, direct: bool = False,
             plates: int | None = None) -> None:
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        ids2, vendor, printer, orders = _check(db, user, order_ids=ids, vendor_id=vendor_id, printer_id=printer_id,
                                               has_files=lambda oid: bool(saved.get(oid)), direct=direct, plates=plates)
        out = deliver(db, user, ids=ids2, vendor=vendor, printer=printer, orders=orders, note=note,
                      saved={k: [(n, Path(p)) for n, p in v] for k, v in saved.items()}, ip=ip, direct=direct,
                      plates=plates)
        db.commit()
        _job_write(job_id, {"user_id": user_id, "status": "done", "result": out})
    except ServiceError as e:
        db.rollback()
        _job_write(job_id, {"user_id": user_id, "status": "error", "message": e.message})
    except Exception as e:  # noqa: BLE001
        db.rollback()
        _job_write(job_id, {"user_id": user_id, "status": "error",
                            "message": f"Sending failed ({type(e).__name__}). Nothing was marked sent — try again."})
    finally:
        db.close()
        for d in dirs:
            shutil.rmtree(d, ignore_errors=True)  # the CDR files are never kept


def job_status(user: User, job_id: str) -> dict:
    try:
        data = _json.loads(_job_file(job_id).read_text())
    except (OSError, ValueError) as e:
        raise ServiceError("That send isn't known any more. Check the order timelines.") from e
    if data.get("user_id") != user.id:
        raise ForbiddenError("Not your send.")
    data.pop("user_id", None)
    return data
