"""Application settings, loaded from environment variables / backend/.env.

Nothing in here is ever sent to the frontend.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Yes Print CRM 360"
    environment: str = Field(default="development", description="development | production")

    database_url: str = "postgresql+psycopg://coreteam:change-me@localhost:5432/coreteam360"

    # Long random string. Used for signing CSRF tokens. Generate with:
    #   python -c "import secrets; print(secrets.token_urlsafe(48))"
    secret_key: str = Field(min_length=32)

    session_cookie_name: str = "ct360_session"
    csrf_cookie_name: str = "ct360_csrf"
    session_lifetime_hours: int = 12
    session_idle_timeout_minutes: int = 120
    # v2.17.3: stay signed in on each device until the person logs out, the Boss resets their password, or the
    # account is deactivated. When on, the two limits above are not used. Browsers keep a login cookie for at
    # most 400 days, so it is renewed every time the CRM is opened.
    stay_signed_in: bool = True
    remember_days: int = 400
    # Must be true whenever the app is served over HTTPS (anything outside localhost).
    cookie_secure: bool = False

    # Set to true when running behind a hosting provider's proxy (Render, etc.) so the
    # real visitor IP is read from X-Forwarded-For for audit logs and rate limits.
    trust_proxy_headers: bool = False

    # Extra page origins allowed to open the live-updates WebSocket (same-host pages
    # are always allowed). Covers opening the app on this PC at localhost:3000.
    ws_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Comma-separated list. Only needed if the browser talks to the API directly
    # instead of through the Next.js proxy.
    cors_origins: str = ""

    login_rate_limit_attempts: int = 5
    login_rate_limit_window_seconds: int = 300

    # Used to decide what "today" means for due dates and overdue tasks.
    timezone: str = "Asia/Kolkata"

    storage_dir: Path = PROJECT_DIR / "storage"
    # Public https address of Yes Print CRM 360 (used by the Claude connection). Example: https://yescore.dpdns.org
    public_base_url: str | None = None
    # Groq (free AI, https://console.groq.com) — tidies titles/descriptions of spoken tasks. Empty = off.
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    # v2.35: reads UTR / reference numbers from payment screenshots (a Groq model that accepts images)
    groq_vision_model: str = "qwen/qwen3.8-27b"
    # Extra OAuth redirect URIs allowed besides Claude's own (comma-separated; for testing tools only).
    mcp_extra_redirect_uris: str = ""

    # Phone push notifications (Web Push). The key file is created automatically on first use.
    push_enabled: bool = True
    vapid_key_file: Path = PROJECT_DIR / "secrets" / "vapid_private.pem"
    vapid_subject: str = Field(
        default="mailto:admin@coreteam360.local",
        description="Contact for push services: mailto:you@example.com or your https:// address",
    )
    max_upload_mb: int = 15
    # v2.117: WhatsApp Leads — MSG91 sends this value in a custom header on its inbound webhook (set it in .env only)
    msg91_webhook_secret: str = ""
    msg91_webhook_header: str = "X-Webhook-Secret"
    # v2.118: Meta reporting for WhatsApp Leads (Doctor -> Conversions API QualifiedLead, Printer -> Custom Audience).
    # Until all are set, the Meta calls wait in the queue.
    meta_access_token: str = ""
    meta_waba_id: str = ""
    meta_dataset_id: str = ""
    meta_printer_audience_id: str = ""
    meta_graph_version: str = "v25.0"

    @field_validator("environment")
    @classmethod
    def _env(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in {"development", "production", "test"}:
            raise ValueError("ENVIRONMENT must be development, production or test")
        return v

    @field_validator("database_url")
    @classmethod
    def _db_url(cls, v: str) -> str:
        # Hosting providers (Render, etc.) give URLs like postgres://... ;
        # SQLAlchemy needs the driver name.
        v = v.strip()
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def ws_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/").lower() for o in self.ws_allowed_origins.split(",") if o.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
