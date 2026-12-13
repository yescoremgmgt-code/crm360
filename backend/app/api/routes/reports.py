from datetime import date
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response

from app.api.deps import AdminUser, DbDep
from app.services import analytics, business_reports, exports

router = APIRouter(tags=["reports"])

Section = Literal["employees", "departments", "status", "overdue", "trend", "expected_vs_achieved", "workload"]


@router.get("/dashboard/command-center")
def command_center(_: AdminUser, db: DbDep):
    return analytics.command_center(db)


def _filters(start: date, end: date, employee_id: int | None, department_id: int | None) -> analytics.ReportFilters:
    return analytics.ReportFilters(start=start, end=end, employee_id=employee_id, department_id=department_id)


@router.get("/reports")
def get_report(
    _: AdminUser,
    db: DbDep,
    start: date,
    end: date,
    employee_id: int | None = None,
    department_id: int | None = None,
):
    return analytics.report(db, _filters(start, end, employee_id, department_id))


@router.get("/reports/export")
def export_report(
    _: AdminUser,
    db: DbDep,
    start: date,
    end: date,
    format: Literal["xlsx", "csv"] = "xlsx",
    section: Section = Query(default="employees"),
    employee_id: int | None = None,
    department_id: int | None = None,
):
    data = analytics.report(db, _filters(start, end, employee_id, department_id))
    stamp = f"{start:%Y%m%d}-{end:%Y%m%d}"
    if format == "csv":
        body = exports.to_csv(data, section)
        name, media = f"coreteam360-{section}-{stamp}.csv", "text/csv; charset=utf-8"
    else:
        body = exports.to_xlsx(data)
        name = f"coreteam360-report-{stamp}.xlsx"
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )



# ----------------------------------------------------------------------------- v2.11: Sales + Payments + Tasks together

REPORT_TYPES = ("sales", "payments", "estimates", "tasks")


def _types(types: str) -> list[str]:
    chosen = [t for t in (x.strip() for x in types.split(",")) if t in REPORT_TYPES]
    if not chosen:
        from app.services.errors import ServiceError

        raise ServiceError("Choose at least one report.")
    return chosen


def _build(db, chosen: list[str], start: date, end: date) -> dict:  # noqa: ANN001
    out: dict = {}
    if "sales" in chosen:
        out["sales"] = business_reports.sales(db, start, end)
    if "payments" in chosen:
        out["payments"] = business_reports.payments(db, start, end)
    if "estimates" in chosen:  # v2.12
        from app.services import estimates

        out["estimates"] = estimates.report(db, start, end)
    if "tasks" in chosen:
        out["tasks"] = analytics.report(db, _filters(start, end, None, None))
    return out


@router.get("/reports/combined")
def combined(_: AdminUser, db: DbDep, start: date, end: date, types: str = "sales,payments,tasks"):
    """Boss only: the chosen reports for one period."""
    return jsonable_encoder({"start": start, "end": end, **_build(db, _types(types), start, end)})


@router.get("/reports/combined/export")
def combined_export(_: AdminUser, db: DbDep, start: date, end: date, types: str = "sales,payments,tasks"):
    body = business_reports.to_xlsx(start, end, _build(db, _types(types), start, end))
    name = f"yesprint-reports-{start:%Y%m%d}-{end:%Y%m%d}.xlsx"
    return Response(content=body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
