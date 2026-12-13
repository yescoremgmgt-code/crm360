import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,50}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    code: str
    description: str | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    slug: str
    email: str | None
    phone: str | None
    role: str
    designation: str | None
    department: DepartmentOut | None
    is_active: bool
    must_change_password: bool
    avatar_color: str | None
    work_roles: list[str] = []
    drive_enabled: bool = False  # v2.17
    vault_enabled: bool = False
    drive_quota_mb: int = 2048
    ads_enabled: bool = False  # v2.18
    marketing_enabled: bool = False  # v2.39
    assign_scope: str = "none"
    last_login_at: datetime | None
    last_activity_at: datetime | None
    created_at: datetime


def _clean_username(v: str) -> str:
    v = v.strip().lower()
    if not USERNAME_RE.fullmatch(v):
        raise ValueError(
            "3-50 characters: lowercase letters, numbers, dot, dash or underscore only"
        )
    return v


def _blank_to_none(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class EmployeeCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    username: str
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)
    department_id: int | None = None
    avatar_color: str | None = None
    work_roles: list[str] = Field(default_factory=list, max_length=20)
    # Optional: if omitted, a strong temporary password is generated and returned once.
    temporary_password: str | None = Field(default=None, max_length=128)

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        return _clean_username(v)

    @field_validator("full_name")
    @classmethod
    def _n(cls, v: str) -> str:
        return v.strip()

    @field_validator("phone", "designation", "temporary_password", mode="before")
    @classmethod
    def _blank(cls, v):
        return _blank_to_none(v) if isinstance(v, str) else v

    @field_validator("email", mode="before")
    @classmethod
    def _email_blank(cls, v):
        return _blank_to_none(v) if isinstance(v, str) else v

    @field_validator("avatar_color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v is not None and not COLOR_RE.fullmatch(v):
            raise ValueError("must be a hex colour like #1E3A8A")
        return v


class EmployeeUpdate(BaseModel):
    """All fields optional; only the ones sent are changed."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    username: str | None = None
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)
    department_id: int | None = None
    avatar_color: str | None = None
    work_roles: list[str] | None = Field(default=None, max_length=20)

    @field_validator("username")
    @classmethod
    def _u(cls, v: str | None) -> str | None:
        return None if v is None else _clean_username(v)

    @field_validator("email", mode="before")
    @classmethod
    def _email_blank(cls, v):
        return _blank_to_none(v) if isinstance(v, str) else v

    @field_validator("phone", "designation", mode="before")
    @classmethod
    def _blank(cls, v):
        return _blank_to_none(v) if isinstance(v, str) else v

    @field_validator("avatar_color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v is not None and not COLOR_RE.fullmatch(v):
            raise ValueError("must be a hex colour like #1E3A8A")
        return v


class EmployeeCreated(BaseModel):
    user: UserOut
    temporary_password: str


class PasswordReset(BaseModel):
    user: UserOut
    temporary_password: str


class ActiveToggle(BaseModel):
    is_active: bool


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int | None
    actor_id: int | None
    action: str
    entity_type: str
    entity_id: int | None
    details: dict
    created_at: datetime
