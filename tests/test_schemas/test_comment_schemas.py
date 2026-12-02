from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.constants.database import COMMENT_CONTENT_MAX_LENGTH
from app.schemas.comment import CommentCreate, CommentUpdate


def test_comment_create_accepts_valid_content() -> None:
    payload = CommentCreate(content="This is a comment")

    assert payload.content == "This is a comment"


def test_comment_create_strips_content_whitespace() -> None:
    payload = CommentCreate(content="  Review this task  ")

    assert payload.content == "Review this task"


@pytest.mark.parametrize(
    "content",
    [
        "",
        " ",
        "   ",
    ],
)
def test_comment_create_rejects_empty_content(content: str) -> None:
    with pytest.raises(ValidationError):
        CommentCreate(content=content)


def test_comment_create_accepts_maximum_content_length() -> None:
    content = "A" * COMMENT_CONTENT_MAX_LENGTH

    payload = CommentCreate(content=content)

    assert len(payload.content) == COMMENT_CONTENT_MAX_LENGTH


def test_comment_create_rejects_content_exceeding_maximum_length() -> None:
    content = "A" * (COMMENT_CONTENT_MAX_LENGTH + 1)

    with pytest.raises(ValidationError):
        CommentCreate(content=content)


def test_comment_create_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        CommentCreate.model_validate(
            {
                "content": "Valid comment",
                "author_id": str(uuid4()),
            }
        )


def test_comment_update_accepts_valid_content() -> None:
    payload = CommentUpdate(content="Updated comment")

    assert payload.content == "Updated comment"


def test_comment_update_strips_content_whitespace() -> None:
    payload = CommentUpdate(content="  Updated comment  ")

    assert payload.content == "Updated comment"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"content": None},
        {"content": ""},
        {"content": " "},
        {"content": "A" * (COMMENT_CONTENT_MAX_LENGTH + 1)},
    ],
)
def test_comment_update_rejects_invalid_data(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        CommentUpdate.model_validate(payload)


def test_comment_response_validates_data() -> None:
    from app.schemas.comment import CommentResponse

    comment_id = uuid4()
    task_id = uuid4()
    author_id = uuid4()
    created_at = datetime.now(UTC)

    response = CommentResponse(
        id=comment_id,
        task_id=task_id,
        author_id=author_id,
        content="Response comment",
        created_at=created_at,
    )

    assert response.id == comment_id
    assert response.task_id == task_id
    assert response.author_id == author_id
    assert response.content == "Response comment"
    assert response.created_at == created_at
