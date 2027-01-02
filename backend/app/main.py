import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import (
    activity,
    bills as bills_routes,
    approvals,
    auth,
    conversations,
    dashboard,
    departments,
    ad_accounts as ad_accounts_routes,
    analytics as analytics_routes,
    chat_groups as chat_groups_routes,
    video_jobs as video_jobs_routes,
    paper_stock as paper_stock_routes,
    finance as finance_routes,
    marketing as marketing_routes,
    product_list as product_list_routes,
    ledger as ledger_routes,
    menu_prefs as menu_prefs_routes,
    responsibilities as responsibilities_routes,
    desktop as desktop_routes,
    google as google_routes,
    creative_analytics as creative_analytics_routes,
    designer_attendance as designer_attendance_routes,
    task_labels as task_labels_routes,
    drive_vault as drive_vault_routes,
    estimates as estimates_routes,
    rates as rates_routes,
    health,
    mcp as mcp_routes,
    notifications,
    lead_reports as lead_reports_routes,
    wa_leads as wa_leads_routes,
    pulse as pulse_routes,
    perf as perf_routes,
    oauth as oauth_routes,
    order_reports as order_reports_routes,
    orders as orders_routes,
    push as push_routes,
    reports,
    settings as settings_routes,
    task_parts,
    tasks,
    users,
    ws,
)
from app.core.config import get_settings
from app.services.errors import ServiceError

logger = logging.getLogger("coreteam360")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: "FastAPI"):
    from app.services.reminders import order_watch_loop, reminder_loop

    jobs = [] if settings.environment == "test" else [
        asyncio.create_task(reminder_loop()),
        asyncio.create_task(order_watch_loop()),
    ]
    if settings.environment != "test":
        from app.services.desktop_alerts import ensure_app_built

        ensure_app_built()  # v2.103: builds CRM360.exe in the background if it is missing or out of date
    yield
    for job in jobs:
        job.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await job


app = FastAPI(
    title="Yes Print CRM 360 API",
    description="Company Management & Task Accountability System",
    version="2.120.0",
    # Interactive API docs only in development.
    docs_url=None if settings.is_production else "/api/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/api/openapi.json",
    lifespan=lifespan,
)

if settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if not isinstance(detail, dict):
        detail = {"code": "error", "message": str(detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": detail}, headers=exc.headers)


@app.exception_handler(ServiceError)
async def service_error(_: Request, exc: ServiceError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "field": exc.field}},
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    fields = []
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path")]
        fields.append({"field": ".".join(loc), "message": err.get("msg", "Invalid value")})
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Some fields are invalid.",
                "fields": fields,
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    # Log full details on the server, never send them to the browser.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "server_error", "message": "Something went wrong."}},
    )


API_PREFIX = "/api"
app.include_router(health.router, prefix=API_PREFIX)
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(users.router, prefix=API_PREFIX)
app.include_router(departments.router, prefix=API_PREFIX)
app.include_router(task_labels_routes.router, prefix=API_PREFIX)  # v2.19 (before tasks)
app.include_router(tasks.router, prefix=API_PREFIX)
app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(task_parts.router, prefix=API_PREFIX)
app.include_router(activity.router, prefix=API_PREFIX)
app.include_router(approvals.router, prefix=API_PREFIX)
app.include_router(conversations.router, prefix=API_PREFIX)
app.include_router(ws.router, prefix=API_PREFIX)
app.include_router(notifications.router, prefix=API_PREFIX)
app.include_router(reports.router, prefix=API_PREFIX)
app.include_router(settings_routes.router, prefix=API_PREFIX)
app.include_router(push_routes.router, prefix=API_PREFIX)
app.include_router(lead_reports_routes.router, prefix=API_PREFIX)
app.include_router(wa_leads_routes.router, prefix=API_PREFIX)  # v2.117: WhatsApp Leads
app.include_router(pulse_routes.router, prefix=API_PREFIX)  # v2.119: one combined background check
app.include_router(perf_routes.router, prefix=API_PREFIX)  # v2.119: Speed report
app.include_router(order_reports_routes.router, prefix=API_PREFIX)
app.include_router(orders_routes.router, prefix=API_PREFIX)
app.include_router(bills_routes.router, prefix=API_PREFIX)
app.include_router(estimates_routes.router, prefix=API_PREFIX)
app.include_router(rates_routes.router, prefix=API_PREFIX)
app.include_router(drive_vault_routes.router, prefix=API_PREFIX)
app.include_router(ad_accounts_routes.router, prefix=API_PREFIX)
app.include_router(analytics_routes.router, prefix=API_PREFIX)  # v2.25
app.include_router(designer_attendance_routes.router, prefix=API_PREFIX)  # v2.29
app.include_router(chat_groups_routes.router, prefix=API_PREFIX)  # v2.30
app.include_router(video_jobs_routes.router, prefix=API_PREFIX)  # v2.31
app.include_router(paper_stock_routes.router, prefix=API_PREFIX)  # v2.33
app.include_router(finance_routes.router, prefix=API_PREFIX)  # v2.38
app.include_router(marketing_routes.router, prefix=API_PREFIX)  # v2.39
app.include_router(product_list_routes.router, prefix=API_PREFIX)  # v2.42
app.include_router(ledger_routes.router, prefix=API_PREFIX)  # v2.54: client ledger + GST reports
app.include_router(menu_prefs_routes.router, prefix=API_PREFIX)  # v2.59: each user's side menu
app.include_router(responsibilities_routes.router, prefix=API_PREFIX)  # v2.68
app.include_router(desktop_routes.router, prefix=API_PREFIX)  # v2.72: Windows desktop alerts
app.include_router(google_routes.router, prefix=API_PREFIX)  # v2.76: company Gmail + Drive
app.include_router(creative_analytics_routes.router, prefix=API_PREFIX)  # v2.46
# Claude connection: served at the site root (/mcp, /oauth/*, /.well-known/*), boss-only.
app.include_router(oauth_routes.router)
app.include_router(mcp_routes.router)
