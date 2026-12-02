from datetime import datetime
from uuid import UUID

from pydantic import ConfigDict, Field

from app.constants.database import COMMENT_CONTENT_MAX_LENGTH
from app.schemas.base import BaseSchema


class CommentCreate(BaseSchema):
    content: str = Field(
        min_length=1,
        max_length=COMMENT_CONTENT_MAX_LENGTH,
    )


class CommentUpdate(BaseSchema):
    content: str = Field(
        min_length=1,
        max_length=COMMENT_CONTENT_MAX_LENGTH,
    )


class CommentResponse(BaseSchema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    author_id: UUID
    content: str
    created_at: datetime


class CommentListResponse(BaseSchema):
    model_config = ConfigDict(from_attributes=True)

    items: list[CommentResponse]
    total: int
    page: int
    limit: int
