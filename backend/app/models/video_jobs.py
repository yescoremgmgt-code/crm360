"""v2.31: Video Jobs for the Video Editor work role."""
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.user import User


class VideoClient(Base):
    __tablename__ = "video_clients"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(300))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VideoJob(Base):
    __tablename__ = "video_jobs"

    id: Mapped[int] = pk()
    client_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("video_clients.id", ondelete="RESTRICT"))  # old list
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text)
    editor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    giver_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="assigned")
    due_date: Mapped[date | None] = mapped_column(Date)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    return_note: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    # v2.46: graphic jobs share this table; one job = one design / video; two-level approval; posting
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="video")
    category: Mapped[str | None] = mapped_column(String(20))
    mk_client_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("mk_clients.id", ondelete="RESTRICT"))
    job_date: Mapped[date] = mapped_column(Date, nullable=False)
    internal_rejections: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    client_rejections: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    level1_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    level1_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    client_feedback: Mapped[str | None] = mapped_column(Text)
    posted_on: Mapped[date | None] = mapped_column(Date)
    posted_platform: Mapped[str | None] = mapped_column(String(30))
    posted_link: Mapped[str | None] = mapped_column(String(500))
    posted_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # v2.114: the Boss's correction of how many graphics this job counts as (None = counted from the files)
    graphics_count: Mapped[int | None] = mapped_column(Integer)
    graphics_count_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    graphics_count_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    client: Mapped[VideoClient | None] = relationship()
    mk_client: Mapped["MkClient | None"] = relationship("MkClient")
    editor: Mapped[User] = relationship(foreign_keys=[editor_id])
    giver: Mapped[User] = relationship(foreign_keys=[giver_id])


class VideoJobFile(Base):
    __tablename__ = "video_job_files"

    id: Mapped[int] = pk()
    job_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("video_jobs.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64))
    page_count: Mapped[int | None] = mapped_column(Integer)  # v2.114: pages of a PDF (each page = one graphic)
    uploaded_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    uploaded_by: Mapped[User | None] = relationship(foreign_keys=[uploaded_by_id])


class VideoJobUpload(Base):
    __tablename__ = "video_job_uploads"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    job_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("video_jobs.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    received_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class VideoJobEvent(Base):
    __tablename__ = "video_job_events"

    id: Mapped[int] = pk()
    job_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("video_jobs.id", ondelete="CASCADE"), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()

    actor: Mapped[User | None] = relationship(foreign_keys=[actor_id])
