"""Sales orders Phase O5: pipeline board, order reports, exports and stage targets.

Registered before the orders router so /orders/pipeline isn't read as an order id.
"""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.services import order_reports as rep

router = APIRouter(tags=["order-reports"])

Section = Literal["stage_times", "calls", "design", "vendors", "salespeople", "delayed"]


@router.get("/orders/pipeline")
def pipeline(user: CurrentUser, db: DbDep) -> dict:
    return rep.pipeline(db, user)


@router.get("/orders/reports")
def order_report(start: date, end: date, user: CurrentUser, db: DbDep) -> dict:
    return rep.report(db, user, start, end)


@router.get("/orders/reports/export")
def export_order_report(start: date, end: date, user: CurrentUser, db: DbDep,
                        format: Literal["xlsx", "csv"] = "xlsx", section: Section = "stage_times"):
    data = rep.report(db, user, start, end)
    stamp = f"{start:%Y%m%d}-{end:%Y%m%d}"
    if format == "csv":
        body, name, media = rep.to_csv(data, section), f"sales-orders-{section}-{stamp}.csv", "text/csv; charset=utf-8"
    else:
        body, name = rep.to_xlsx(data), f"sales-orders-report-{stamp}.xlsx"
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


class TargetsIn(BaseModel):
    hours: dict[str, int]


@router.get("/settings/order-targets")
def get_targets(_: AdminUser, db: DbDep) -> dict:
    from app.services.orders import STAGES

    return {"hours": rep.get_targets(db), "defaults": rep.DEFAULT_TARGETS,
            "labels": {k: STAGES[k] for k in rep.DEFAULT_TARGETS}}


@router.put("/settings/order-targets")
def put_targets(payload: TargetsIn, admin: AdminUser, db: DbDep) -> dict:
    hours = rep.set_targets(db, admin, payload.hours)
    db.commit()
    return {"hours": hours}


# v2.32: Boss switch to pause order warnings
class WarningsIn(BaseModel):
    paused: bool


@router.get("/settings/order-warnings")
def get_warnings(_: CurrentUser, db: DbDep) -> dict:
    """Anyone may read it (the pipeline and Vendors Board show a "paused" banner); only the Boss changes it."""
    from app.services.order_warnings import state

    return state(db)


@router.put("/settings/order-warnings")
def put_warnings(payload: WarningsIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    from app.services.order_warnings import set_paused

    out = set_paused(db, admin, payload.paused, ip=client_ip(request))
    db.commit()
    return out
