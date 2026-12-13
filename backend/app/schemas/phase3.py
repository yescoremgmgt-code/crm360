"""Schemas for milestones, results, attachments, calendar and the global activity log."""
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.models.enums import AttachmentCategory, MilestoneStatus, TaskPriority, TaskStatus
from app.schemas.task import MilestoneCreate, UserBrief  # noqa: F401  (re-exported)

TEXT = 10000


def _blank(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


# ----------------------------------------------------------------------------- milestones


class MilestoneUpdate(BaseModel):
    """Admin may change everything; assigned employees may change status and remarks only."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=TEXT)
    assignee_id: int | None = None
    target_date: date | None = None
    status: MilestoneStatus | None = None
    remarks: str | None = Field(default=None, max_length=TEXT)

    @field_validator("title", mode="before")
    @classmethod
    def _t(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("description", "remarks", mode="before")
    @classmethod
    def _d(cls, v):
        return _blank(v)


class MilestoneReorder(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)


class MilestoneOut(BaseModel):
    id: int
    position: int
    title: str
    description: str | None
    assignee: UserBrief | None
    status: MilestoneStatus
    target_date: date | None
    completed_at: datetime | None
    remarks: str | None
    updated_at: datetime


# ----------------------------------------------------------------------------- result achieved


class ResultIn(BaseModel):
    actual_result: str | None = Field(default=None, max_length=TEXT)
    quantitative_result: str | None = Field(default=None, max_length=255)
    achievement_summary: str | None = Field(default=None, max_length=TEXT)
    challenges_faced: str | None = Field(default=None, max_length=TEXT)
    final_remarks: str | None = Field(default=None, max_length=TEXT)

    @field_validator("*", mode="before")
    @classmethod
    def _b(cls, v):
        return _blank(v)


class ResultOut(ResultIn):
    updated_at: datetime | None = None
    updated_by: UserBrief | None = None


# ----------------------------------------------------------------------------- attachments


class AttachmentOut(BaseModel):
    id: int
    task_id: int
    category: AttachmentCategory
    original_filename: str
    content_type: str
    size_bytes: int
    uploaded_by: UserBrief
    created_at: datetime
    download_url: str


# ----------------------------------------------------------------------------- calendar


class CalendarItem(BaseModel):
    id: int
    task_code: str
    title: str
    status: TaskStatus
    priority: TaskPriority
    start_date: date | None
    due_date: date | None
    is_overdue: bool
    assignees: list[str]


# ----------------------------------------------------------------------------- activity log


class TaskRef(BaseModel):
    id: int
    task_code: str
    title: str


class ActivityFeedItem(BaseModel):
    id: int
    action: str
    entity_type: str
    entity_id: int | None
    details: dict
    created_at: datetime
    ip_address: str | None
    actor: UserBrief | None
    task: TaskRef | None


class ActivityFeedOut(BaseModel):
    items: list[ActivityFeedItem]
    total: int
    page: int
    page_size: int
