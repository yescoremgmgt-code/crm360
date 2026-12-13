from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.phase3 import AttachmentOut
from app.schemas.task import UserBrief


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    parent_id: int | None = None
    attachment_ids: list[int] = Field(default_factory=list, max_length=10)
    drive_file_ids: list[int] = Field(default_factory=list, max_length=10)  # v2.21

    @field_validator("body", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class MessageEdit(BaseModel):
    body: str = Field(min_length=1, max_length=10000)

    @field_validator("body", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class ReadIn(BaseModel):
    last_read_comment_id: int


class ParentRef(BaseModel):
    id: int
    author_name: str
    snippet: str | None  # None when the quoted message was deleted


class DriveShareOut(BaseModel):
    """v2.21: a My Drive file shared in a message."""
    id: int
    name: str
    content_type: str
    size_bytes: int
    available: bool  # False once the owner trashed or deleted it
    playable: bool  # can be shown / played in the browser
    shared_by: str | None = None


class MessageOut(BaseModel):
    id: int
    task_id: int
    author: UserBrief
    parent: ParentRef | None
    body: str | None  # None when deleted
    created_at: datetime
    edited_at: datetime | None
    deleted_at: datetime | None
    attachments: list[AttachmentOut]
    drive_files: list[DriveShareOut] = []


class ReadState(BaseModel):
    user: UserBrief
    last_read_comment_id: int | None
    read_at: datetime


class ThreadOut(BaseModel):
    items: list[MessageOut]  # oldest first
    has_more: bool  # older messages exist
    reads: list[ReadState]


class SearchHit(BaseModel):
    id: int
    author: UserBrief
    snippet: str
    created_at: datetime


class RevisionOut(BaseModel):
    action: str
    previous_body: str
    changed_by: UserBrief
    changed_at: datetime


class ConversationSummary(BaseModel):
    task_id: int
    task_code: str
    title: str
    status: str
    last_message_id: int
    last_message_at: datetime
    last_author: UserBrief
    last_snippet: str | None
    message_count: int
    unread: int
    awaiting_admin_reply: bool
    assignees: list[str]


class RecentMessage(BaseModel):
    id: int
    task_id: int
    task_code: str
    title: str
    author: UserBrief
    snippet: str | None
    created_at: datetime
