from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import ApprovalDecision, TaskPriority
from app.schemas.task import UserBrief


def _blank(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


class SubmitIn(BaseModel):
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("note", mode="before")
    @classmethod
    def _n(cls, v):
        return _blank(v)


class ReviewIn(BaseModel):
    decision: Literal["approved", "revision_requested", "rejected"]
    note: str | None = Field(default=None, max_length=5000)

    @field_validator("note", mode="before")
    @classmethod
    def _n(cls, v):
        return _blank(v)

    @model_validator(mode="after")
    def _note_required(self):
        if self.decision != "approved" and not self.note:
            raise ValueError("Please explain what needs to change.")
        return self


class ApprovalOut(BaseModel):
    id: int
    submitted_by: UserBrief
    submitted_at: datetime
    submission_note: str | None
    decision: ApprovalDecision
    reviewer: UserBrief | None
    review_note: str | None
    reviewed_at: datetime | None
    review_stage: Literal["assigner", "boss"] = "boss"
    assigner: UserBrief | None = None
    assigner_approved_at: datetime | None = None
    assigner_note: str | None = None
    boss_override: bool = False


class PendingApproval(BaseModel):
    approval_id: int
    task_id: int
    task_code: str
    title: str
    priority: TaskPriority
    due_date: date | None
    is_overdue: bool
    progress: int
    milestones_total: int
    milestones_completed: int
    has_result: bool
    attachments: int
    submitted_by: UserBrief
    submitted_at: datetime
    submission_note: str | None
    previous_submissions: int
    review_stage: Literal["assigner", "boss"] = "boss"
    assigner: UserBrief | None = None
    assigner_approved_at: datetime | None = None
    assigner_note: str | None = None
