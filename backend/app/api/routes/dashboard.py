from fastapi import APIRouter

from app.api.deps import AdminUser, CurrentUser, DbDep
from app.schemas.conversations import RecentMessage
from app.schemas.task import AdminDashboardOut, EmployeeDashboardOut
from app.services import conversations as conv
from app.services import tasks as svc

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class MyDashboardOut(EmployeeDashboardOut):
    recent_messages: list[RecentMessage]


@router.get("/admin", response_model=AdminDashboardOut)
def admin_dashboard(_: AdminUser, db: DbDep):
    return svc.admin_dashboard(db)


@router.get("/me", response_model=MyDashboardOut)
def my_dashboard(user: CurrentUser, db: DbDep):
    return {**svc.employee_dashboard(db, user), "recent_messages": conv.recent_messages_for(db, user)}
