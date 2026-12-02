from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.domain.enums import ProjectStatus, UserRole, WorkspaceRole
from app.domain.pagination import PaginationParams
from app.models.comment import Comment
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.models.workspace_member import WorkspaceMember
from app.repositories.sqlalchemy_comment import SQLAlchemyCommentRepository
from app.services.comment import SQLAlchemyCommentService


def create_comment_service(
    session: AsyncSession,
) -> tuple[SQLAlchemyCommentService, SQLAlchemyCommentRepository]:
    repository = SQLAlchemyCommentRepository(session)
    service = SQLAlchemyCommentService(repository)

    return service, repository


async def create_user(
    session: AsyncSession,
) -> User:
    user = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Comment Test User",
        hashed_password="test-password-hash",
    )

    session.add(user)
    await session.flush()

    return user


async def add_workspace_member(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    role: WorkspaceRole,
) -> WorkspaceMember:
    membership = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user_id,
        role=role,
    )

    session.add(membership)
    await session.flush()

    return membership


async def create_task(
    session: AsyncSession,
    *,
    project_id: UUID,
    created_by: UUID,
    title: str = "Comment Test Task",
) -> Task:
    task = Task(
        project_id=project_id,
        created_by=created_by,
        title=title,
    )

    session.add(task)
    await session.flush()

    return task


@pytest.mark.anyio
async def test_owner_can_create_list_update_and_delete_comments(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, repository = create_comment_service(db_session)

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    comment = await service.create_comment(
        task_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        content="Original comment",
    )

    comment_id = comment.id

    assert comment.task_id == task_id
    assert comment.author_id == owner_id
    assert comment.content == "Original comment"
    assert comment.created_at is not None

    result = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert len(result.items) == 1
    assert result.total == 1
    assert result.page == 1
    assert result.limit == 20
    assert result.items[0].id == comment_id

    updated_comment = await service.update_comment(
        comment_id,
        {"content": "Updated comment"},
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert updated_comment.content == "Updated comment"

    await service.delete_comment(
        comment_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert await repository.get_by_id(comment_id) is None


@pytest.mark.anyio
async def test_editor_can_create_and_manage_own_comment(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(db_session)
    editor_id = editor.id

    await add_workspace_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=editor_id,
        role=WorkspaceRole.EDITOR,
    )

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    comment = await service.create_comment(
        task_id,
        current_user_id=editor_id,
        current_user_role=UserRole.MEMBER,
        content="Created by editor",
    )
    comment_id = comment.id

    assert comment.author_id == editor_id

    updated_comment = await service.update_comment(
        comment_id,
        {"content": "Updated by editor"},
        current_user_id=editor_id,
        current_user_role=UserRole.MEMBER,
    )

    assert updated_comment.content == "Updated by editor"

    await service.delete_comment(
        comment_id,
        current_user_id=editor_id,
        current_user_role=UserRole.MEMBER,
    )


@pytest.mark.anyio
async def test_editor_cannot_modify_another_users_comment(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(db_session)
    editor_id = editor.id

    await add_workspace_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=editor_id,
        role=WorkspaceRole.EDITOR,
    )

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )

    comment = await service.create_comment(
        task.id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        content="Created by owner",
    )
    comment_id = comment.id

    await db_session.commit()

    with pytest.raises(ForbiddenException):
        await service.update_comment(
            comment_id,
            {"content": "Unauthorized update"},
            current_user_id=editor_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(ForbiddenException):
        await service.delete_comment(
            comment_id,
            current_user_id=editor_id,
            current_user_role=UserRole.MEMBER,
        )


@pytest.mark.anyio
async def test_owner_can_modify_another_users_comment(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(db_session)
    editor_id = editor.id

    await add_workspace_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=editor_id,
        role=WorkspaceRole.EDITOR,
    )

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )

    comment = await service.create_comment(
        task.id,
        current_user_id=editor_id,
        current_user_role=UserRole.MEMBER,
        content="Created by editor",
    )
    comment_id = comment.id

    updated_comment = await service.update_comment(
        comment_id,
        {"content": "Updated by workspace owner"},
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert updated_comment.content == "Updated by workspace owner"

    await service.delete_comment(
        comment_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )


@pytest.mark.anyio
async def test_viewer_can_read_but_cannot_modify_comments(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    project = await db_session.get(Project, project_id)
    assert project is not None

    viewer = await create_user(db_session)
    viewer_id = viewer.id

    await add_workspace_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=viewer_id,
        role=WorkspaceRole.VIEWER,
    )

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    comment = await service.create_comment(
        task_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        content="Owner comment",
    )
    comment_id = comment.id

    await db_session.commit()

    result = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=viewer_id,
        current_user_role=UserRole.MEMBER,
    )

    assert len(result.items) == 1
    assert result.items[0].id == comment_id

    with pytest.raises(ForbiddenException):
        await service.create_comment(
            task_id,
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
            content="Unauthorized viewer comment",
        )

    with pytest.raises(ForbiddenException):
        await service.update_comment(
            comment_id,
            {"content": "Unauthorized update"},
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(ForbiddenException):
        await service.delete_comment(
            comment_id,
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
        )


@pytest.mark.anyio
async def test_admin_can_manage_comments_without_workspace_membership(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    admin = await create_user(db_session)
    admin_id = admin.id

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    comment = await service.create_comment(
        task_id,
        current_user_id=admin_id,
        current_user_role=UserRole.ADMIN,
        content="Created by admin",
    )
    comment_id = comment.id

    result = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=admin_id,
        current_user_role=UserRole.ADMIN,
    )

    assert len(result.items) == 1

    updated_comment = await service.update_comment(
        comment_id,
        {"content": "Updated by admin"},
        current_user_id=admin_id,
        current_user_role=UserRole.ADMIN,
    )

    assert updated_comment.content == "Updated by admin"

    await service.delete_comment(
        comment_id,
        current_user_id=admin_id,
        current_user_role=UserRole.ADMIN,
    )


@pytest.mark.anyio
async def test_non_member_cannot_access_task_comments(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    comment = await service.create_comment(
        task_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        content="Private comment",
    )
    comment_id = comment.id

    outsider = await create_user(db_session)
    outsider_id = outsider.id

    with pytest.raises(NotFoundException) as access_error:
        await service.list_comments(
            task_id,
            pagination=PaginationParams(page=1, limit=20),
            current_user_id=outsider_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(NotFoundException) as missing_task_error:
        await service.list_comments(
            uuid4(),
            pagination=PaginationParams(page=1, limit=20),
            current_user_id=outsider_id,
            current_user_role=UserRole.MEMBER,
        )

    assert access_error.value.message == missing_task_error.value.message

    with pytest.raises(NotFoundException) as comment_access_error:
        await service.update_comment(
            comment_id,
            {"content": "Unauthorized"},
            current_user_id=outsider_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(NotFoundException) as missing_comment_error:
        await service.update_comment(
            uuid4(),
            {"content": "Missing"},
            current_user_id=outsider_id,
            current_user_role=UserRole.MEMBER,
        )

    assert comment_access_error.value.message == missing_comment_error.value.message


@pytest.mark.anyio
async def test_project_archived_rejects_comment_modifications(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_comment_service(db_session)

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    comment = await service.create_comment(
        task_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        content="Comment before archive",
    )
    comment_id = comment.id

    project = await db_session.get(Project, project_id)
    assert project is not None

    project.status = ProjectStatus.ARCHIVED
    await db_session.commit()

    visible_comments = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert len(visible_comments.items) == 1
    assert visible_comments.items[0].id == comment_id

    with pytest.raises(ConflictException):
        await service.create_comment(
            task_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
            content="New comment in archived project",
        )

    with pytest.raises(ConflictException):
        await service.update_comment(
            comment_id,
            {"content": "Update in archived project"},
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(ConflictException):
        await service.delete_comment(
            comment_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
        )


@pytest.mark.anyio
async def test_list_comments_paginates_in_creation_order(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, repository = create_comment_service(db_session)

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    base_time = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    for index in range(3):
        comment = await service.create_comment(
            task_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
            content=f"Comment {index + 1}",
        )

        comment.created_at = base_time + timedelta(minutes=index)
        await repository.update(comment)
        await db_session.commit()

    first_page = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=1, limit=2),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    second_page = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=2, limit=2),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    empty_page = await service.list_comments(
        task_id,
        pagination=PaginationParams(page=3, limit=2),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert first_page.total == 3
    assert first_page.page == 1
    assert first_page.limit == 2
    assert [item.content for item in first_page.items] == [
        "Comment 1",
        "Comment 2",
    ]

    assert second_page.total == 3
    assert second_page.page == 2
    assert len(second_page.items) == 1
    assert second_page.items[0].content == "Comment 3"

    assert empty_page.items == []
    assert empty_page.total == 3


@pytest.mark.anyio
async def test_service_rolls_back_on_integrity_error(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, owner_id = task_context
    service, repository = create_comment_service(db_session)

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    async def create_with_invalid_task(
        *,
        task_id: UUID,
        author_id: UUID,
        content: str,
    ) -> Comment:
        return await repository.create(
            {
                "task_id": uuid4(),
                "author_id": author_id,
                "content": content,
            }
        )

    monkeypatch.setattr(
        repository,
        "create_comment",
        create_with_invalid_task,
    )

    with pytest.raises(ConflictException):
        await service.create_comment(
            task_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
            content="Comment with invalid foreign key",
        )

    result = await db_session.scalar(text("SELECT 1"))

    assert result == 1
