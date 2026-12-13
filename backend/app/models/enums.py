from enum import Enum


class StrEnum(str, Enum):
    """str-valued Enum (works on Python 3.10; enum.StrEnum needs 3.11)."""

    def __str__(self) -> str:
        return str(self.value)


class UserRole(StrEnum):
    ADMIN = "admin"
    EMPLOYEE = "employee"


class TaskStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    ON_HOLD = "on_hold"
    UNDER_REVIEW = "under_review"
    REVISION_REQUIRED = "revision_required"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TaskPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ProgressMode(StrEnum):
    AUTO = "auto"
    MANUAL = "manual"


class AssigneeAccess(StrEnum):
    ASSIGNEE = "assignee"
    COLLABORATOR = "collaborator"
    VIEWER = "viewer"


class MilestoneStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class ApprovalDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REVISION_REQUESTED = "revision_requested"
    REJECTED = "rejected"


class AttachmentCategory(StrEnum):
    GENERAL = "general"
    RESULT = "result"
    MESSAGE = "message"


class CommentRevisionAction(StrEnum):
    EDIT = "edit"
    DELETE = "delete"


def sql_in(enum_cls: type[StrEnum]) -> str:
    """Render "'a', 'b', 'c'" for CHECK constraints."""
    return ", ".join(f"'{m.value}'" for m in enum_cls)
