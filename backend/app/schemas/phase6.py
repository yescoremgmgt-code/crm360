from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.task import UserBrief


class NotificationOut(BaseModel):
    id: int
    type: str
    title: str
    body: str | None
    task_id: int | None
    link: str | None
    actor: UserBrief | None
    is_read: bool
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int
    page: int
    page_size: int


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    is_pinned: bool = False
    expires_at: datetime | None = None
    notify_team: bool = True

    @field_validator("title", "body", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class AnnouncementUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=10000)
    is_pinned: bool | None = None
    expires_at: datetime | None = None

    @field_validator("title", "body", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class AnnouncementOut(BaseModel):
    id: int
    title: str
    body: str
    is_pinned: bool
    published_at: datetime
    expires_at: datetime | None
    created_by: UserBrief
    is_active: bool
