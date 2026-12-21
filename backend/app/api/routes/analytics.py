"""v2.25: the Boss's order analytics dashboard."""
from datetime import date

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder

from app.api.deps import CurrentUser, DbDep
from app.services import order_analytics as svc

router = APIRouter(tags=["analytics"])


@router.get("/analytics/orders")
def orders_dashboard(admin: CurrentUser, db: DbDep, month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
                     include_old: bool = False, start: date | None = None, end: date | None = None) -> dict:
    """v2.81: `start` / `end` (YYYY-MM-DD) pick any period; without them, `month` (default this month)."""
    return jsonable_encoder(svc.dashboard(db, admin, month=month, include_old=include_old, start=start, end=end))
