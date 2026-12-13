"""v2.25: the Boss's order analytics dashboard."""
from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder

from app.api.deps import AdminUser, DbDep
from app.services import order_analytics as svc

router = APIRouter(tags=["analytics"])


@router.get("/analytics/orders")
def orders_dashboard(admin: AdminUser, db: DbDep, month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
                     include_old: bool = False) -> dict:
    return jsonable_encoder(svc.dashboard(db, admin, month=month, include_old=include_old))
