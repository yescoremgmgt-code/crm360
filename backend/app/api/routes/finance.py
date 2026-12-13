"""v2.38: the Boss's private Expenses section. Every route is Boss-only (AdminUser)."""
from datetime import date

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.api.deps import AdminUser, DbDep, client_ip
from app.services import finance as svc

router = APIRouter(tags=["expenses"])


class AccountIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    kind: str | None = Field(default=None, pattern="^(cash|bank|other)$")
    opening_balance: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)
    is_active: bool | None = None


class CategoryIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    kind: str | None = Field(default=None, pattern="^(expense|income|both)$")
    is_active: bool | None = None


class PartyIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)
    opening_balance: str | None = Field(default=None, max_length=20)
    is_active: bool | None = None


@router.get("/expenses/setup")
def setup(admin: AdminUser, db: DbDep) -> dict:
    return jsonable_encoder(svc.setup(db, admin))


@router.post("/expenses/accounts", status_code=201)
def add_account(payload: AccountIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    a = svc.save_account(db, admin, None, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.account_out(a))


@router.patch("/expenses/accounts/{account_id}")
def edit_account(account_id: int, payload: AccountIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    a = svc.save_account(db, admin, account_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.account_out(a))


@router.post("/expenses/categories", status_code=201)
def add_category(payload: CategoryIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    c = svc.save_category(db, admin, None, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return svc.category_out(c)


@router.patch("/expenses/categories/{cat_id}")
def edit_category(cat_id: int, payload: CategoryIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    c = svc.save_category(db, admin, cat_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return svc.category_out(c)


@router.post("/expenses/parties", status_code=201)
def add_party(payload: PartyIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    p = svc.save_party(db, admin, None, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.party_out(p))


@router.patch("/expenses/parties/{party_id}")
def edit_party(party_id: int, payload: PartyIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    p = svc.save_party(db, admin, party_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.party_out(p))


@router.get("/expenses/parties/{party_id}/ledger")
def ledger(party_id: int, admin: AdminUser, db: DbDep) -> dict:
    return jsonable_encoder(svc.party_ledger(db, admin, party_id))


def _f(start, end, kind, account_id, category_id, party_id, q) -> dict:
    return {"start": start, "end": end, "kind": kind, "account_id": account_id, "category_id": category_id,
            "party_id": party_id, "q": q}


@router.get("/expenses/entries")
def list_entries(admin: AdminUser, db: DbDep, start: date | None = None, end: date | None = None,
                 kind: str | None = Query(default=None, pattern="^(expense|income|transfer|bill|charge)$"),
                 account_id: int | None = None, category_id: int | None = None, party_id: int | None = None,
                 q: str | None = Query(default=None, max_length=60)) -> dict:
    return jsonable_encoder(svc.entries(db, admin, _f(start, end, kind, account_id, category_id, party_id, q)))


@router.get("/expenses/entries.csv")
def export_entries(admin: AdminUser, db: DbDep, start: date | None = None, end: date | None = None,
                   kind: str | None = Query(default=None, pattern="^(expense|income|transfer|bill|charge)$"),
                   account_id: int | None = None, category_id: int | None = None, party_id: int | None = None,
                   q: str | None = Query(default=None, max_length=60)):
    data = svc.csv_export(db, admin, _f(start, end, kind, account_id, category_id, party_id, q))
    return Response("﻿" + data, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="expenses.csv"', "Cache-Control": "no-store"})


def _form(kind, entry_date, amount, account_id, to_account_id, category_id, party_id, note) -> dict:
    v = {"kind": kind, "entry_date": entry_date, "amount": amount, "account_id": account_id,
         "to_account_id": to_account_id, "category_id": category_id, "party_id": party_id, "note": note}
    return {k: x for k, x in v.items() if x is not None}


@router.post("/expenses/entries", status_code=201)
async def add_entry(request: Request, admin: AdminUser, db: DbDep,
                    kind: str = Form(...), entry_date: date | None = Form(default=None), amount: str = Form(...),
                    account_id: int | None = Form(default=None), to_account_id: int | None = Form(default=None),
                    category_id: int | None = Form(default=None), party_id: int | None = Form(default=None),
                    note: str | None = Form(default=None, max_length=500), file: UploadFile | None = File(default=None)) -> dict:
    e = await svc.add_entry(db, admin, _form(kind, entry_date, amount, account_id, to_account_id, category_id, party_id,
                                             note), file, ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return jsonable_encoder(svc.entry_out(e))


@router.post("/expenses/entries/{entry_id}")
async def edit_entry(entry_id: int, request: Request, admin: AdminUser, db: DbDep,
                     kind: str | None = Form(default=None), entry_date: date | None = Form(default=None),
                     amount: str | None = Form(default=None), account_id: int | None = Form(default=None),
                     to_account_id: int | None = Form(default=None), category_id: int | None = Form(default=None),
                     party_id: int | None = Form(default=None), note: str | None = Form(default=None, max_length=500),
                     file: UploadFile | None = File(default=None)) -> dict:
    v = _form(kind, entry_date, amount, account_id, to_account_id, category_id, party_id, note)
    v.setdefault("category_id", category_id)  # "no category" / "no party" can be chosen on edit
    v.setdefault("party_id", party_id)
    v.setdefault("note", note)
    e = await svc.edit_entry(db, admin, entry_id, v, file, ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return jsonable_encoder(svc.entry_out(e))


@router.delete("/expenses/entries/{entry_id}")
def delete_entry(entry_id: int, request: Request, admin: AdminUser, db: DbDep) -> dict:
    svc.delete_entry(db, admin, entry_id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/expenses/entries/{entry_id}/file")
def entry_file(entry_id: int, admin: AdminUser, db: DbDep, download: bool = False):
    path, e = svc.entry_file(db, admin, entry_id)
    show = not download and ((e.file_type or "").startswith("image/") or e.file_type == "application/pdf")
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    return FileResponse(path, media_type=e.file_type if show else "application/octet-stream", filename=e.file_name,
                        content_disposition_type="inline" if show else "attachment", headers=headers)
