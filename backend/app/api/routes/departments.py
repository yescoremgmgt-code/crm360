from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep
from app.models import Department
from app.schemas.user import DepartmentOut

router = APIRouter(prefix="/departments", tags=["departments"])


@router.get("", response_model=list[DepartmentOut])
def list_departments(_: CurrentUser, db: DbDep):
    return db.scalars(
        select(Department).where(Department.deleted_at.is_(None)).order_by(Department.name)
    ).all()
