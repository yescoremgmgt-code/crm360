from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.enums import (
    AssigneeAccess,
    MilestoneStatus,
    ProgressMode,
    TaskPriority,
    TaskStatus,
    sql_in,
)
from app.models.user import Department, User

task_number_seq = Sequence("task_number_seq", start=1)

TASK_CODE_SQL = (
    "'TASK-' || CASE WHEN task_number < 10000 "
    "THEN lpad(task_number::text, 4, '0') ELSE task_number::text END"
)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("task_number", name="uq_tasks_task_number"),
        CheckConstraint(f"priority IN ({sql_in(TaskPriority)})", name="ck_tasks_priority"),
        CheckConstraint(f"status IN ({sql_in(TaskStatus)})", name="ck_tasks_status"),
        CheckConstraint(f"progress_mode IN ({sql_in(ProgressMode)})", name="ck_tasks_progress_mode"),
        CheckConstraint(
            "manual_progress IS NULL OR manual_progress BETWEEN 0 AND 100",
            name="ck_tasks_manual_progress",
        ),
        CheckConstraint(
            "start_date IS NULL OR due_date IS NULL OR due_date >= start_date", name="ck_tasks_dates"
        ),
        CheckConstraint(
            "status <> 'completed' OR completed_at IS NOT NULL", name="ck_tasks_completed_at"
        ),
        Index("uq_tasks_task_code", "task_code", unique=True),
        Index("ix_tasks_status", "status", postgresql_where=text("archived_at IS NULL")),
        Index("ix_tasks_due_date", "due_date", postgresql_where=text("archived_at IS NULL")),
        Index("ix_tasks_department_id", "department_id"),
        Index("ix_tasks_priority", "priority"),
        Index("ix_tasks_updated_at", text("updated_at DESC")),
    )

    id: Mapped[int] = pk()
    task_number: Mapped[int] = mapped_column(
        Integer, task_number_seq, nullable=False, server_default=task_number_seq.next_value()
    )
    task_code: Mapped[str] = mapped_column(String(20), Computed(TASK_CODE_SQL, persisted=True))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("departments.id", ondelete="SET NULL")
    )
    priority: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=TaskPriority.MEDIUM.value
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=TaskStatus.NOT_STARTED.value
    )
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    expected_result: Mapped[str | None] = mapped_column(Text)
    instructions: Mapped[str | None] = mapped_column(Text)
    additional_notes: Mapped[str | None] = mapped_column(Text)
    progress_mode: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default=ProgressMode.AUTO.value
    )
    manual_progress: Mapped[int | None] = mapped_column(SmallInteger)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    overdue_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # The employee who assigned this task to someone else (NULL for Boss tasks and self-added tasks).
    assigner_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    # v2.68: created automatically by a recurring task series
    series_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("task_series.id", ondelete="SET NULL"))
    occurrence_no: Mapped[int | None] = mapped_column(Integer)

    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    series: Mapped["TaskSeries | None"] = relationship("TaskSeries", foreign_keys=[series_id])  # noqa: F821
    # v2.75: an employee asked the Boss to cancel this task (only the Boss can approve)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    cancel_requested_by: Mapped["User | None"] = relationship(foreign_keys=[cancel_requested_by_id])  # noqa: F821
    assigner: Mapped[User | None] = relationship(foreign_keys=[assigner_id])
    department: Mapped[Department | None] = relationship()
    assignees: Mapped[list["TaskAssignee"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    milestones: Mapped[list["TaskMilestone"]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="TaskMilestone.position",
    )


class TaskAssignee(Base):
    __tablename__ = "task_assignees"
    __table_args__ = (
        UniqueConstraint("task_id", "user_id", name="uq_task_assignees_task_user"),
        CheckConstraint(
            f"access_role IN ({sql_in(AssigneeAccess)})", name="ck_task_assignees_access_role"
        ),
        Index(
            "ix_task_assignees_user_active", "user_id", postgresql_where=text("removed_at IS NULL")
        ),
    )

    id: Mapped[int] = pk()
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    access_role: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=AssigneeAccess.ASSIGNEE.value
    )
    assigned_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    assigned_at: Mapped[datetime] = created_at_col()
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task: Mapped[Task] = relationship(back_populates="assignees")
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class TaskMilestone(Base):
    __tablename__ = "task_milestones"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({sql_in(MilestoneStatus)})", name="ck_task_milestones_status"
        ),
        Index("ix_task_milestones_task_position", "task_id", "position"),
    )

    id: Mapped[int] = pk()
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    assignee_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=MilestoneStatus.PENDING.value
    )
    target_date: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task: Mapped[Task] = relationship(back_populates="milestones")
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])


class TaskResult(Base):
    __tablename__ = "task_results"

    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    actual_result: Mapped[str | None] = mapped_column(Text)
    quantitative_result: Mapped[str | None] = mapped_column(String(255))
    achievement_summary: Mapped[str | None] = mapped_column(Text)
    challenges_faced: Mapped[str | None] = mapped_column(Text)
    final_remarks: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
