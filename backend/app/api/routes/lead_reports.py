"""Daily lead report (v2.5). Fixed paths come before /lead-reports/{report_date}."""
from datetime import date, timedelta

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.services import lead_adsets as ads
from app.services import lead_reports as svc
from app.services.errors import NotFoundError

router = APIRouter(tags=["lead-reports"])


class RowIn(BaseModel):
    business: str = Field(pattern="^(yes_print|yce_network|yes_to_pharma|other)$")
    platform: str = Field(pattern="^(meta|google|website)$")
    leads: int = Field(ge=0, le=1_000_000)
    spend: float = Field(ge=0, le=100_000_000)
    note: str | None = Field(default=None, max_length=200)
    ad_set_id: int | None = None  # v2.106


class FundIn(BaseModel):
    """v2.56: ad funds of one Business + Platform (Meta / Google)."""
    business: str = Field(pattern="^(yes_print|yce_network|yes_to_pharma|other)$")
    platform: str = Field(pattern="^(meta|google)$")
    available: float = Field(ge=0, le=100_000_000)
    added: float = Field(default=0, ge=0, le=100_000_000)
    opening: float | None = Field(default=None, ge=0, le=100_000_000)


class ReportIn(BaseModel):
    rows: list[RowIn] = Field(default_factory=list, max_length=svc.MAX_ROWS)
    remarks: str | None = Field(default=None, max_length=2000)
    funds: list[FundIn] = Field(default_factory=list, max_length=20)  # v2.56


class SettingsIn(BaseModel):
    due_time: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    cutoff_time: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    enabled: bool | None = None
    tracking_start: date | None = None


class ImportDay(BaseModel):
    report_date: date
    rows: list[RowIn] = Field(min_length=1, max_length=svc.MAX_ROWS)


class ImportIn(BaseModel):
    days: list[ImportDay] = Field(min_length=1, max_length=svc.IMPORT_MAX_DAYS_BACK + 1)


@router.get("/lead-reports/config")
def config(user: CurrentUser, db: DbDep) -> dict:
    cfg = svc.get_config(db)
    return {
        "can_view": svc.can_view(user), "is_boss": svc.is_boss(user), "is_reporter": svc.is_reporter(user),
        "is_ad_manager": svc.is_ad_manager(user), "is_quality": ads.is_quality(user),  # v2.106
        "quality_due_time": ads.q_config(db)["due_time"],
        "due_time": cfg["due_time"], "cutoff_time": cfg["cutoff_time"], "enabled": cfg["enabled"], "today": svc.today(),
        "latest_complete": svc.latest_complete(db),
        "tracking_start": cfg["tracking_start"],
        "businesses": [{"key": k, "label": v} for k, v in svc.BUSINESSES.items()],
        "platforms": [{"key": k, "label": v} for k, v in svc.PLATFORMS.items()],
        "reporters": [u.full_name for u in svc.reporters(db)] if ads.can_see_quality(user) else [],
    }


@router.get("/lead-reports/funds/history")
def funds_history(user: CurrentUser, db: DbDep, business: str, platform: str, start: date | None = None,
                  end: date | None = None) -> dict:
    """v2.56: one Business + Platform's funds: previous, added, available, used, leads and cost per lead per report."""
    end = end or svc.latest_complete(db)
    start = start or end - timedelta(days=29)
    return svc.funds_history(db, user, business, platform, start, end)


@router.get("/lead-reports/funds/pairs")
def funds_pairs(user: CurrentUser, db: DbDep) -> list[dict]:
    svc._require_view(user)
    return svc.fund_pairs(db, svc.latest_complete(db) + timedelta(days=1))


@router.get("/lead-reports/funds/export")
def funds_export(user: CurrentUser, db: DbDep, start: date, end: date):
    body = svc.funds_xlsx(db, user, start, end)
    name = f"ad-funds-{start:%Y%m%d}-{end:%Y%m%d}.xlsx"
    return Response(content=body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/lead-reports/overview")
def overview(user: CurrentUser, db: DbDep) -> dict:
    return svc.overview(db, user)


@router.get("/lead-reports/history")
def history(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    end = end or svc.latest_complete(db)
    start = start or end - timedelta(days=29)
    return svc.history(db, user, start, end)


@router.get("/lead-reports/export")
def export(user: CurrentUser, db: DbDep, start: date, end: date):
    body = svc.to_xlsx(db, user, start, end)
    name = f"lead-report-{start:%Y%m%d}-{end:%Y%m%d}.xlsx"
    return Response(content=body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


def _settings_out(db) -> dict:
    cfg = svc.get_config(db)
    return {"due_time": cfg["due_time"], "cutoff_time": cfg["cutoff_time"], "enabled": cfg["enabled"],
            "tracking_start": cfg["tracking_start"],
            "reporters": [u.full_name for u in svc.reporters(db)]}


@router.get("/settings/lead-reports")
def get_settings_(_: AdminUser, db: DbDep) -> dict:
    return _settings_out(db)


@router.put("/settings/lead-reports")
def put_settings(payload: SettingsIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    svc.set_config(db, admin, due_time=payload.due_time, enabled=payload.enabled, ip=client_ip(request),
                   tracking_start=payload.tracking_start, cutoff_time=payload.cutoff_time)
    db.commit()
    return _settings_out(db)


@router.get("/lead-reports/import/template")
def import_template(user: CurrentUser, db: DbDep) -> Response:
    svc._require_view(user)
    return Response(content=svc.template_xlsx(db),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="lead-records-template.xlsx"', "Cache-Control": "no-store"})


@router.post("/lead-reports/import/preview")
async def import_preview(user: CurrentUser, db: DbDep, file: UploadFile = File(...)) -> dict:
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        from app.services.errors import ServiceError

        raise ServiceError("The file is too big (max 5 MB).")
    return svc.import_preview(db, user, content, file.filename or "")


@router.post("/lead-reports/import")
def import_commit(payload: ImportIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    out = svc.import_commit(db, user, [{"report_date": d.report_date, "rows": [r.model_dump() for r in d.rows]} for d in payload.days],
                            ip=client_ip(request))
    db.commit()
    return out


# ----------------------------------------------------------------------------- v2.106: ad sets and lead quality

class AdSetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    business: str = Field(pattern="^(yes_print|yce_network|yes_to_pharma|other)$")
    platform: str = Field(pattern="^(meta|google)$")
    daily_budget: float = Field(ge=0, le=10_000_000)
    targeting: str | None = Field(default=None, max_length=5000)
    reel_links: list[str] = Field(default_factory=list, max_length=20)
    whatsapp_number: str = Field(min_length=1, max_length=20)  # v2.106.1
    whatsapp_holder: str = Field(min_length=1, max_length=120)
    status: str = Field(default="running", pattern="^(running|paused|stopped)$")


class QualityRowIn(BaseModel):
    ad_set_id: int
    analysed: int | None = Field(default=None, ge=0, le=100_000)
    quality: str | None = Field(default=None, pattern="^(excellent|good|average|below_average|bad)$")
    observation: str | None = Field(default=None, max_length=3000)


class QualityIn(BaseModel):
    rows: list[QualityRowIn] = Field(min_length=1, max_length=200)


class QualitySettingsIn(BaseModel):
    due_time: str | None = Field(default=None, pattern=r"^\d{1,2}:\d{2}$")
    enabled: bool | None = None


@router.get("/lead-reports/ad-sets")
def ad_sets(user: CurrentUser, db: DbDep) -> list[dict]:
    return ads.list_ad_sets(db, user)


@router.post("/lead-reports/ad-sets")
def create_ad_set(payload: AdSetIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    a = ads.create_ad_set(db, user, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return ads.ad_set_out(a)


@router.get("/lead-reports/ad-sets/report")
def ad_set_report(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    end = end or svc.latest_complete(db)
    start = start or end - timedelta(days=29)
    return ads.ad_set_report(db, user, start, end)


@router.put("/lead-reports/ad-sets/{ad_set_id}")
def update_ad_set(ad_set_id: int, payload: AdSetIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    a = ads.update_ad_set(db, user, ad_set_id, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return ads.ad_set_out(a)


@router.get("/lead-reports/ad-sets/{ad_set_id}/changes")
def ad_set_changes(ad_set_id: int, user: CurrentUser, db: DbDep) -> list[dict]:
    return ads.ad_set_changes(db, user, ad_set_id)


@router.get("/lead-quality/history")
def quality_history(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    end = end or svc.latest_complete(db)
    start = start or end - timedelta(days=29)
    return ads.q_history(db, user, start, end)


@router.get("/lead-quality/{report_date}")
def quality_day(report_date: date, user: CurrentUser, db: DbDep) -> dict:
    return ads.q_detail(db, user, report_date)


@router.put("/lead-quality/{report_date}")
def save_quality(report_date: date, payload: QualityIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    ads.q_save(db, user, report_date, [r.model_dump() for r in payload.rows], ip=client_ip(request))
    db.commit()
    return ads.q_detail(db, user, report_date)


@router.get("/settings/lead-quality")
def get_quality_settings(_: AdminUser, db: DbDep) -> dict:
    c = ads.q_config(db)
    return {"due_time": c["due_time"], "enabled": c["enabled"], "people": [u.full_name for u in ads.quality_people(db)]}


@router.put("/settings/lead-quality")
def put_quality_settings(payload: QualitySettingsIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    ads.q_set_config(db, admin, due_time=payload.due_time, enabled=payload.enabled, ip=client_ip(request))
    db.commit()
    return get_quality_settings(admin, db)


@router.get("/lead-reports/{report_date}")
def get_report(report_date: date, user: CurrentUser, db: DbDep) -> dict:
    return svc.detail(db, user, report_date)


@router.put("/lead-reports/{report_date}")
def save_report(report_date: date, payload: ReportIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.save(db, user, report_date, [r.model_dump() for r in payload.rows], payload.remarks, ip=client_ip(request),
             funds=[f.model_dump() for f in payload.funds])
    db.commit()
    return svc.detail(db, user, report_date)


@router.post("/lead-reports/{report_date}/unlock")
def unlock(report_date: date, request: Request, admin: AdminUser, db: DbDep) -> dict:
    svc.unlock(db, admin, report_date, ip=client_ip(request))
    db.commit()
    return svc.detail(db, admin, report_date)


class MoveIn(BaseModel):
    new_date: date
    reason: str = Field(min_length=3, max_length=500)


@router.post("/lead-reports/{report_date}/move")
def move_date(report_date: date, payload: MoveIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    """Boss: a report saved under the wrong day is moved to the right day."""
    svc.move_date(db, admin, report_date, payload.new_date, payload.reason, ip=client_ip(request))
    db.commit()
    return svc.detail(db, admin, payload.new_date)


@router.post("/lead-reports/{report_date}/screenshot")
async def upload_screenshot(report_date: date, request: Request, user: CurrentUser, db: DbDep, file: UploadFile = File(...)) -> dict:
    await svc.attach_screenshot(db, user, report_date, file, ip=client_ip(request))
    db.commit()
    return svc.detail(db, user, report_date)


@router.get("/lead-reports/{report_date}/screenshot")
def download_screenshot(report_date: date, user: CurrentUser, db: DbDep):
    svc._require_view(user)
    rep = svc._load(db, report_date)
    if rep is None or not rep.screenshot_stored:
        raise NotFoundError("No screenshot for this day.")
    path = svc.screenshot_dir() / rep.screenshot_stored
    if not path.is_file():
        raise NotFoundError("The screenshot file is missing.")
    return FileResponse(path, media_type=rep.screenshot_type or "application/octet-stream", filename=rep.screenshot_name,
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
                        content_disposition_type="inline" if (rep.screenshot_type or "").startswith("image/") else "attachment")
