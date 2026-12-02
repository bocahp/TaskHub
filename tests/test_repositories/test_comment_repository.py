from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import WorkspaceRole
from app.domain.pagination import PaginationParams
from app.models.task import Task
from app.repositories.sqlalchemy_comment import SQLAlchemyCommentRepository


@pytest.mark.anyio
async def test_create_get_update_and_delete_comment(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyCommentRepository(db_session)

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Comment Repository Task",
    )

    db_session.add(task)
    await db_session.flush()

    comment = await repository.create_comment(
        task_id=task.id,
        author_id=owner_id,
        content="Original comment",
    )

    assert comment.id is not None
    assert comment.task_id == task.id
    assert comment.author_id == owner_id
    assert comment.content == "Original comment"
    assert comment.created_at is not None

    saved_comment = await repository.get_by_id(comment.id)

    assert saved_comment is not None
    assert saved_comment.id == comment.id
    assert saved_comment.content == "Original comment"

    comment.content = "Updated comment"

    updated_comment = await repository.update(comment)

    assert updated_comment.content == "Updated comment"

    comment_id = comment.id

    await repository.delete(updated_comment)

    deleted_comment = await repository.get_by_id(comment_id)

    assert deleted_comment is None


@pytest.mark.anyio
async def test_get_task_access_context(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyCommentRepository(db_session)

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Task Access Context",
    )

    db_session.add(task)
    await db_session.flush()

    result = await repository.get_task_access_context(
        task.id,
        owner_id,
    )

    assert result is not None

    loaded_task, project, membership = result

    assert loaded_task.id == task.id
    assert project.id == project_id
    assert membership is not None
    assert membership.user_id == owner_id
    assert membership.role == WorkspaceRole.OWNER

    outsider_result = await repository.get_task_access_context(
        task.id,
        uuid4(),
    )

    assert outsider_result is not None

    outsider_task, outsider_project, outsider_membership = outsider_result

    assert outsider_task.id == task.id
    assert outsider_project.id == project_id
    assert outsider_membership is None

    missing_result = await repository.get_task_access_context(
        uuid4(),
        owner_id,
    )

    assert missing_result is None


@pytest.mark.anyio
async def test_get_comment_access_context(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyCommentRepository(db_session)

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Comment Access Context",
    )

    db_session.add(task)
    await db_session.flush()

    comment = await repository.create_comment(
        task_id=task.id,
        author_id=owner_id,
        content="Access context comment",
    )

    result = await repository.get_comment_access_context(
        comment.id,
        owner_id,
    )

    assert result is not None

    loaded_comment, loaded_task, project, membership = result

    assert loaded_comment.id == comment.id
    assert loaded_task.id == task.id
    assert project.id == project_id
    assert membership is not None
    assert membership.user_id == owner_id
    assert membership.role == WorkspaceRole.OWNER

    outsider_result = await repository.get_comment_access_context(
        comment.id,
        uuid4(),
    )

    assert outsider_result is not None

    (
        outsider_comment,
        outsider_task,
        outsider_project,
        outsider_membership,
    ) = outsider_result

    assert outsider_comment.id == comment.id
    assert outsider_task.id == task.id
    assert outsider_project.id == project_id
    assert outsider_membership is None

    missing_result = await repository.get_comment_access_context(
        uuid4(),
        owner_id,
    )

    assert missing_result is None


@pytest.mark.anyio
async def test_paginate_comments_by_task(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyCommentRepository(db_session)

    first_task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="First Comment Task",
    )

    second_task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Second Comment Task",
    )

    db_session.add_all([first_task, second_task])
    await db_session.flush()

    base_time = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    for index in range(3):
        comment = await repository.create_comment(
            task_id=first_task.id,
            author_id=owner_id,
            content=f"Comment {index + 1}",
        )

        comment.created_at = base_time + timedelta(minutes=index)
        await repository.update(comment)

    other_comment = await repository.create_comment(
        task_id=second_task.id,
        author_id=owner_id,
        content="Comment from another task",
    )

    assert other_comment.task_id == second_task.id

    first_page = await repository.paginate_by_task(
        first_task.id,
        pagination=PaginationParams(page=1, limit=2),
    )

    second_page = await repository.paginate_by_task(
        first_task.id,
        pagination=PaginationParams(page=2, limit=2),
    )

    empty_page = await repository.paginate_by_task(
        first_task.id,
        pagination=PaginationParams(page=3, limit=2),
    )

    assert len(first_page.items) == 2
    assert first_page.total == 3
    assert first_page.page == 1
    assert first_page.limit == 2

    assert [comment.content for comment in first_page.items] == [
        "Comment 1",
        "Comment 2",
    ]

    assert len(second_page.items) == 1
    assert second_page.total == 3
    assert second_page.page == 2
    assert second_page.items[0].content == "Comment 3"

    assert empty_page.items == []
    assert empty_page.total == 3

    all_ids = [comment.id for comment in first_page.items + second_page.items]

    assert len(all_ids) == len(set(all_ids))
    assert all(comment.task_id == first_task.id for comment in first_page.items)
    assert all(comment.task_id == first_task.id for comment in second_page.items)


@pytest.mark.anyio
async def test_comments_are_isolated_by_task(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyCommentRepository(db_session)

    first_task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="First Task",
    )

    second_task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Second Task",
    )

    db_session.add_all([first_task, second_task])
    await db_session.flush()

    await repository.create_comment(
        task_id=first_task.id,
        author_id=owner_id,
        content="First task comment",
    )

    await repository.create_comment(
        task_id=second_task.id,
        author_id=owner_id,
        content="Second task comment",
    )

    first_result = await repository.paginate_by_task(
        first_task.id,
        pagination=PaginationParams(page=1, limit=20),
    )

    second_result = await repository.paginate_by_task(
        second_task.id,
        pagination=PaginationParams(page=1, limit=20),
    )

    assert first_result.total == 1
    assert first_result.items[0].content == "First task comment"

    assert second_result.total == 1
    assert second_result.items[0].content == "Second task comment"
