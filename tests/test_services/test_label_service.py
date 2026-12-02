from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnprocessableEntityException,
)
from app.domain.enums import ProjectStatus, UserRole, WorkspaceRole
from app.domain.pagination import PaginationParams
from app.models.label import Label
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.models.workspace_member import WorkspaceMember
from app.repositories.sqlalchemy_label import SQLAlchemyLabelRepository
from app.services.label import SQLAlchemyLabelService


def create_label_service(
    session: AsyncSession,
) -> tuple[SQLAlchemyLabelService, SQLAlchemyLabelRepository]:
    repository = SQLAlchemyLabelRepository(session)
    service = SQLAlchemyLabelService(repository)

    return service, repository


async def create_user(
    session: AsyncSession,
) -> User:
    user = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Label Test User",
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


@pytest.mark.anyio
async def test_owner_can_manage_labels(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, repository = create_label_service(db_session)

    label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Bug",
        color="#FF0000",
    )

    assert label.project_id == project_id
    assert label.name == "Bug"
    assert label.color == "#FF0000"

    result = await service.list_labels(
        project_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert len(result.items) == 1
    assert result.total == 1
    assert result.items[0].id == label.id

    updated_label = await service.update_label(
        label.id,
        {
            "name": "Bug Fixed",
            "color": "#00FF00",
        },
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert updated_label.name == "Bug Fixed"
    assert updated_label.color == "#00FF00"

    await service.delete_label(
        label.id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert await repository.get_by_id(label.id) is None


@pytest.mark.anyio
async def test_editor_can_manage_labels(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, _ = task_context
    service, _ = create_label_service(db_session)

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(db_session)

    await add_workspace_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=editor.id,
        role=WorkspaceRole.EDITOR,
    )

    label = await service.create_label(
        project_id=project_id,
        current_user_id=editor.id,
        current_user_role=UserRole.MEMBER,
        name="Editor Label",
        color="#123456",
    )

    updated_label = await service.update_label(
        label.id,
        {"name": "Updated Editor Label"},
        current_user_id=editor.id,
        current_user_role=UserRole.MEMBER,
    )

    assert updated_label.name == "Updated Editor Label"

    await service.delete_label(
        label.id,
        current_user_id=editor.id,
        current_user_role=UserRole.MEMBER,
    )


@pytest.mark.anyio
async def test_viewer_can_read_but_cannot_modify_labels(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_label_service(db_session)

    label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Viewer Label",
        color="#123456",
    )
    label_id = label.id

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Viewer Test Task",
    )

    db_session.add(task)
    await db_session.flush()
    task_id = task.id

    await service.assign_label(
        task_id,
        label_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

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
    await db_session.commit()

    visible_labels = await service.list_labels(
        project_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=viewer_id,
        current_user_role=UserRole.MEMBER,
    )

    visible_task_labels = await service.list_task_labels(
        task_id,
        current_user_id=viewer_id,
        current_user_role=UserRole.MEMBER,
    )

    assert len(visible_labels.items) == 1
    assert len(visible_task_labels) == 1

    with pytest.raises(ForbiddenException):
        await service.create_label(
            project_id=project_id,
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
            name="Unauthorized Label",
            color="#FF0000",
        )

    with pytest.raises(ForbiddenException):
        await service.update_label(
            label_id,
            {"name": "Unauthorized Update"},
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(ForbiddenException):
        await service.delete_label(
            label_id,
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(ForbiddenException):
        await service.assign_label(
            task_id,
            label_id,
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(ForbiddenException):
        await service.unassign_label(
            task_id,
            label_id,
            current_user_id=viewer_id,
            current_user_role=UserRole.MEMBER,
        )


@pytest.mark.anyio
async def test_admin_can_manage_labels_without_workspace_membership(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, _ = task_context
    service, _ = create_label_service(db_session)

    admin = await create_user(db_session)

    label = await service.create_label(
        project_id=project_id,
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
        name="Admin Label",
        color="#123456",
    )

    result = await service.list_labels(
        project_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
    )

    assert len(result.items) == 1

    updated_label = await service.update_label(
        label.id,
        {"name": "Updated Admin Label"},
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
    )

    assert updated_label.name == "Updated Admin Label"

    task = Task(
        project_id=project_id,
        created_by=admin.id,
        title="Admin Task",
    )

    db_session.add(task)
    await db_session.flush()

    await service.assign_label(
        task.id,
        label.id,
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
    )

    task_labels = await service.list_task_labels(
        task.id,
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
    )

    assert len(task_labels) == 1
    assert task_labels[0].id == label.id

    await service.unassign_label(
        task.id,
        label.id,
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
    )

    await service.delete_label(
        label.id,
        current_user_id=admin.id,
        current_user_role=UserRole.ADMIN,
    )


@pytest.mark.anyio
async def test_non_member_cannot_access_project_labels(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_label_service(db_session)

    label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Private Label",
        color="#123456",
    )

    outsider = await create_user(db_session)

    with pytest.raises(NotFoundException) as access_error:
        await service.list_labels(
            project_id,
            pagination=PaginationParams(page=1, limit=20),
            current_user_id=outsider.id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(NotFoundException) as missing_project_error:
        await service.list_labels(
            UUID(int=0),
            pagination=PaginationParams(page=1, limit=20),
            current_user_id=outsider.id,
            current_user_role=UserRole.MEMBER,
        )

    assert access_error.value.message == missing_project_error.value.message

    with pytest.raises(NotFoundException) as label_access_error:
        await service.update_label(
            label.id,
            {"name": "Unauthorized"},
            current_user_id=outsider.id,
            current_user_role=UserRole.MEMBER,
        )

    with pytest.raises(NotFoundException) as missing_label_error:
        await service.update_label(
            UUID(int=0),
            {"name": "Missing"},
            current_user_id=outsider.id,
            current_user_role=UserRole.MEMBER,
        )

    assert label_access_error.value.message == missing_label_error.value.message


@pytest.mark.anyio
async def test_duplicate_label_name_is_rejected(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_label_service(db_session)

    first_label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Bug",
        color="#FF0000",
    )
    first_label_name = first_label.name

    second_label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Feature",
        color="#00FF00",
    )
    second_label_id = second_label.id

    with pytest.raises(ConflictException):
        await service.create_label(
            project_id=project_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
            name="Bug",
            color="#0000FF",
        )

    with pytest.raises(ConflictException):
        await service.update_label(
            second_label_id,
            {"name": first_label_name},
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
        )


@pytest.mark.anyio
async def test_task_label_assignment_and_removal(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, repository = create_label_service(db_session)

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Task Label Lifecycle",
    )

    db_session.add(task)
    await db_session.flush()
    task_id = task.id

    first_label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Zebra",
        color="#FF0000",
    )
    first_label_id = first_label.id

    second_label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Alpha",
        color="#00FF00",
    )
    second_label_id = second_label.id

    await service.assign_label(
        task_id,
        first_label_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    await service.assign_label(
        task_id,
        second_label_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    with pytest.raises(ConflictException):
        await service.assign_label(
            task_id,
            first_label_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
        )

    labels = await service.list_task_labels(
        task_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert [label.name for label in labels] == ["Alpha", "Zebra"]

    await service.unassign_label(
        task_id,
        first_label_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    with pytest.raises(NotFoundException):
        await service.unassign_label(
            task_id,
            first_label_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
        )

    remaining_labels = await repository.list_by_task(task_id)

    assert len(remaining_labels) == 1
    assert remaining_labels[0].id == second_label.id


@pytest.mark.anyio
async def test_label_from_another_project_cannot_be_assigned(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    service, _ = create_label_service(db_session)

    project = await db_session.get(Project, project_id)
    assert project is not None

    other_project = Project(
        workspace_id=project.workspace_id,
        name="Another Label Project",
    )

    db_session.add(other_project)
    await db_session.flush()

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Original Project Task",
    )

    db_session.add(task)
    await db_session.flush()

    label = await service.create_label(
        project_id=other_project.id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Other Project Label",
        color="#123456",
    )

    with pytest.raises(UnprocessableEntityException):
        await service.assign_label(
            task.id,
            label.id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
        )


@pytest.mark.parametrize(
    "operation",
    ["create", "update", "delete", "assign", "unassign"],
)
@pytest.mark.anyio
async def test_archived_project_rejects_label_modifications(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
    operation: str,
) -> None:
    project_id, owner_id = task_context
    service, _ = create_label_service(db_session)

    label = await service.create_label(
        project_id=project_id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
        name="Archived Project Label",
        color="#123456",
    )

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Archived Project Task",
    )

    db_session.add(task)
    await db_session.flush()

    await service.assign_label(
        task.id,
        label.id,
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    project = await db_session.get(Project, project_id)
    assert project is not None

    project.status = ProjectStatus.ARCHIVED
    await db_session.flush()

    visible_labels = await service.list_labels(
        project_id,
        pagination=PaginationParams(page=1, limit=20),
        current_user_id=owner_id,
        current_user_role=UserRole.MEMBER,
    )

    assert len(visible_labels.items) == 1

    with pytest.raises(ConflictException):
        if operation == "create":
            await service.create_label(
                project_id=project_id,
                current_user_id=owner_id,
                current_user_role=UserRole.MEMBER,
                name="New Archived Label",
                color="#FF0000",
            )
        elif operation == "update":
            await service.update_label(
                label.id,
                {"name": "Updated Archived Label"},
                current_user_id=owner_id,
                current_user_role=UserRole.MEMBER,
            )
        elif operation == "delete":
            await service.delete_label(
                label.id,
                current_user_id=owner_id,
                current_user_role=UserRole.MEMBER,
            )
        elif operation == "assign":
            await service.assign_label(
                task.id,
                label.id,
                current_user_id=owner_id,
                current_user_role=UserRole.MEMBER,
            )
        else:
            await service.unassign_label(
                task.id,
                label.id,
                current_user_id=owner_id,
                current_user_role=UserRole.MEMBER,
            )


@pytest.mark.anyio
async def test_service_rolls_back_on_integrity_error(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, owner_id = task_context
    service, repository = create_label_service(db_session)

    async def create_with_invalid_project(
        *,
        project_id: UUID,
        name: str,
        color: str,
    ) -> Label:
        return await repository.create(
            {
                "project_id": uuid4(),
                "name": name,
                "color": color,
            }
        )

    monkeypatch.setattr(
        repository,
        "create_label",
        create_with_invalid_project,
    )

    with pytest.raises(ConflictException):
        await service.create_label(
            project_id=project_id,
            current_user_id=owner_id,
            current_user_role=UserRole.MEMBER,
            name="Invalid Foreign Key Label",
            color="#123456",
        )

    result = await db_session.scalar(text("SELECT 1"))

    assert result == 1
