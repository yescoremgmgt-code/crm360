from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import TaskPriority, TaskStatus

LONG_TEXT = 20000


class UserBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    slug: str
    designation: str | None
    avatar_color: str | None
    role: str


class DepartmentBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class AssigneeOut(BaseModel):
    user: UserBrief
    access_role: str
    assigned_at: datetime


class TaskOut(BaseModel):
    id: int
    task_code: str
    title: str
    description: str | None
    department: DepartmentBrief | None
    priority: TaskPriority
    status: TaskStatus
    start_date: date | None
    due_date: date | None
    expected_result: str | None
    instructions: str | None
    additional_notes: str | None
    progress: int
    progress_mode: str
    is_overdue: bool
    assignees: list[AssigneeOut]
    created_by: UserBrief
    assigner: UserBrief | None = None
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    completed_at: datetime | None
    # v2.68: part of a recurring task
    series_id: int | None = None
    series_label: str | None = None
    # v2.75: an employee asked the Boss to cancel this task
    cancel_requested_at: datetime | None = None
    cancel_requested_by: str | None = None
    cancel_reason: str | None = None
    series_status: str | None = None
    occurrence_no: int | None = None
    archived_at: datetime | None
    milestones_total: int
    milestones_completed: int


class TaskListOut(BaseModel):
    items: list[TaskOut]
    total: int
    page: int
    page_size: int
    # v2.19: my labels and stars for these tasks; team_labels = other people's labels (Boss only)
    labels: dict[int, list[dict]] = {}
    starred: list[int] = []
    team_labels: dict[int, list[dict]] = {}


def _blank(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _unique_ids(v: list[int] | None) -> list[int] | None:
    if v is None:
        return v
    seen: list[int] = []
    for i in v:
        if i not in seen:
            seen.append(i)
    return seen


class MilestoneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    assignee_id: int | None = None
    target_date: date | None = None

    @field_validator("title", mode="before")
    @classmethod
    def _t(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("description", mode="before")
    @classmethod
    def _d(cls, v):
        return _blank(v)



class TaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    assignee_ids: list[int] = Field(min_length=1, max_length=10)
    department_id: int | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    start_date: date | None = None
    due_date: date | None = None
    expected_result: str | None = Field(default=None, max_length=LONG_TEXT)
    instructions: str | None = Field(default=None, max_length=LONG_TEXT)
    additional_notes: str | None = Field(default=None, max_length=LONG_TEXT)
    milestones: list[MilestoneCreate] = Field(default_factory=list, max_length=30)
    # "voice" when the task was spoken with "Speak a task" (recorded in the Activity Logs).
    source: Literal["voice"] | None = None

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("description", "expected_result", "instructions", "additional_notes", mode="before")
    @classmethod
    def _texts(cls, v):
        return _blank(v)

    @field_validator("assignee_ids")
    @classmethod
    def _ids(cls, v):
        return _unique_ids(v)

    @model_validator(mode="after")
    def _dates(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError("Due date cannot be before the start date")
        return self


class TaskUpdate(BaseModel):
    """Admin edit. Only the fields that are sent are changed."""

    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    assignee_ids: list[int] | None = Field(default=None, min_length=1, max_length=10)
    department_id: int | None = None
    priority: TaskPriority | None = None
    start_date: date | None = None
    due_date: date | None = None
    expected_result: str | None = Field(default=None, max_length=LONG_TEXT)
    instructions: str | None = Field(default=None, max_length=LONG_TEXT)
    additional_notes: str | None = Field(default=None, max_length=LONG_TEXT)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("description", "expected_result", "instructions", "additional_notes", mode="before")
    @classmethod
    def _texts(cls, v):
        return _blank(v)

    @field_validator("assignee_ids")
    @classmethod
    def _ids(cls, v):
        return _unique_ids(v)


class StatusChange(BaseModel):
    status: TaskStatus
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v):
        return _blank(v)


class ProgressUpdate(BaseModel):
    progress: int = Field(ge=0, le=100)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v):
        return _blank(v)


class TaskActivityOut(BaseModel):
    id: int
    action: str
    details: dict
    created_at: datetime
    actor: UserBrief | None


SortField = Literal[
    "task_number", "title", "priority", "status", "start_date", "due_date", "updated_at", "created_at"
]


# ----------------------------------------------------------------------------- dashboards


class TaskCounts(BaseModel):
    total: int = 0
    pending: int = 0
    in_progress: int = 0
    completed: int = 0
    overdue: int = 0
    under_review: int = 0
    on_hold: int = 0
    revision_required: int = 0
    not_started: int = 0
    cancelled: int = 0


class EmployeeStats(BaseModel):
    user: UserBrief
    is_active: bool
    last_activity_at: datetime | None
    counts: TaskCounts
    completion_percent: int


class AdminDashboardOut(BaseModel):
    total_employees: int
    counts: TaskCounts
    # Needs task conversations (Phase 5). None means "not available yet", never a fake 0.
    awaiting_boss_response: int | None
    team: list[EmployeeStats]


class TaskSummary(BaseModel):
    id: int
    task_code: str
    title: str
    priority: TaskPriority
    status: TaskStatus
    due_date: date | None
    is_overdue: bool


class EmployeeDashboardOut(BaseModel):
    counts: TaskCounts
    due_today: int
    due_this_week: int
    upcoming: list[TaskSummary]
    overdue: list[TaskSummary]
    today: date
