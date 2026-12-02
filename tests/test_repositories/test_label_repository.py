from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import WorkspaceRole
from app.domain.pagination import PaginationParams
from app.models.label import Label
from app.models.project import Project
from app.models.task import Task
from app.models.task_label import TaskLabel
from app.repositories.sqlalchemy_label import SQLAlchemyLabelRepository


@pytest.mark.anyio
async def test_create_get_update_and_delete_label(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, _ = task_context
    repository = SQLAlchemyLabelRepository(db_session)

    label = await repository.create_label(
        project_id=project_id,
        name="Bug",
        color="#FF0000",
    )

    assert label.id is not None
    assert label.project_id == project_id
    assert label.name == "Bug"
    assert label.color == "#FF0000"

    saved_label = await repository.get_by_id(label.id)

    assert saved_label is not None
    assert saved_label.id == label.id

    found_label = await repository.get_by_project_and_name(
        project_id,
        "Bug",
    )

    assert found_label is not None
    assert found_label.id == label.id

    missing_label = await repository.get_by_project_and_name(
        project_id,
        "Missing",
    )

    assert missing_label is None

    label.color = "#00FF00"

    updated_label = await repository.update(label)

    assert updated_label.color == "#00FF00"

    label_id = label.id

    await repository.delete(updated_label)

    deleted_label = await repository.get_by_id(label_id)

    assert deleted_label is None


@pytest.mark.anyio
async def test_paginate_labels_by_project(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, _ = task_context
    repository = SQLAlchemyLabelRepository(db_session)

    project = await db_session.get(Project, project_id)

    assert project is not None

    other_project = Project(
        workspace_id=project.workspace_id,
        name="Another Project",
    )

    db_session.add(other_project)
    await db_session.flush()

    for name in ["Gamma", "Alpha", "Beta"]:
        await repository.create_label(
            project_id=project_id,
            name=name,
            color="#123456",
        )

    await repository.create_label(
        project_id=other_project.id,
        name="Other Label",
        color="#654321",
    )

    first_page = await repository.paginate_by_project(
        project_id,
        pagination=PaginationParams(page=1, limit=2),
    )

    second_page = await repository.paginate_by_project(
        project_id,
        pagination=PaginationParams(page=2, limit=2),
    )

    empty_page = await repository.paginate_by_project(
        project_id,
        pagination=PaginationParams(page=3, limit=2),
    )

    assert first_page.total == 3
    assert first_page.page == 1
    assert first_page.limit == 2
    assert len(first_page.items) == 2

    assert [label.name for label in first_page.items] == [
        "Alpha",
        "Beta",
    ]

    assert second_page.total == 3
    assert len(second_page.items) == 1
    assert second_page.items[0].name == "Gamma"

    assert empty_page.items == []
    assert empty_page.total == 3

    all_ids = [label.id for label in first_page.items + second_page.items]

    assert len(all_ids) == len(set(all_ids))


@pytest.mark.anyio
async def test_get_project_access_context(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyLabelRepository(db_session)

    result = await repository.get_project_access_context(
        project_id,
        owner_id,
    )

    assert result is not None

    project, membership = result

    assert project.id == project_id
    assert membership is not None
    assert membership.user_id == owner_id
    assert membership.role == WorkspaceRole.OWNER

    outsider_result = await repository.get_project_access_context(
        project_id,
        UUID(int=0),
    )

    assert outsider_result is not None

    outsider_project, outsider_membership = outsider_result

    assert outsider_project.id == project_id
    assert outsider_membership is None

    missing_result = await repository.get_project_access_context(
        UUID(int=0),
        owner_id,
    )

    assert missing_result is None


@pytest.mark.anyio
async def test_get_label_access_context(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyLabelRepository(db_session)

    label = await repository.create_label(
        project_id=project_id,
        name="Access Label",
        color="#123456",
    )

    result = await repository.get_label_access_context(
        label.id,
        owner_id,
    )

    assert result is not None

    loaded_label, project, membership = result

    assert loaded_label.id == label.id
    assert project.id == project_id
    assert membership is not None
    assert membership.user_id == owner_id
    assert membership.role == WorkspaceRole.OWNER

    outsider_result = await repository.get_label_access_context(
        label.id,
        UUID(int=0),
    )

    assert outsider_result is not None

    outsider_label, outsider_project, outsider_membership = outsider_result

    assert outsider_label.id == label.id
    assert outsider_project.id == project_id
    assert outsider_membership is None

    missing_result = await repository.get_label_access_context(
        UUID(int=0),
        owner_id,
    )

    assert missing_result is None


@pytest.mark.anyio
async def test_get_task_access_context(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyLabelRepository(db_session)

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Task for Label Repository",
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
        UUID(int=0),
    )

    assert outsider_result is not None

    outsider_task, outsider_project, outsider_membership = outsider_result

    assert outsider_task.id == task.id
    assert outsider_project.id == project_id
    assert outsider_membership is None

    missing_result = await repository.get_task_access_context(
        UUID(int=0),
        owner_id,
    )

    assert missing_result is None


@pytest.mark.anyio
async def test_task_label_operations(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyLabelRepository(db_session)

    task = Task(
        project_id=project_id,
        created_by=owner_id,
        title="Task with Labels",
    )

    db_session.add(task)
    await db_session.flush()

    first_label = await repository.create_label(
        project_id=project_id,
        name="Zebra",
        color="#FF0000",
    )

    second_label = await repository.create_label(
        project_id=project_id,
        name="Alpha",
        color="#00FF00",
    )

    assert (
        await repository.get_task_label(
            task.id,
            first_label.id,
        )
        is None
    )

    assert await repository.list_by_task(task.id) == []

    first_task_label = await repository.create_task_label(
        task.id,
        first_label.id,
    )

    await repository.create_task_label(
        task.id,
        second_label.id,
    )

    assert isinstance(first_task_label, TaskLabel)
    assert first_task_label.task_id == task.id
    assert first_task_label.label_id == first_label.id

    saved_task_label = await repository.get_task_label(
        task.id,
        first_label.id,
    )

    assert saved_task_label is not None
    assert saved_task_label.task_id == task.id
    assert saved_task_label.label_id == first_label.id

    labels = await repository.list_by_task(task.id)

    assert len(labels) == 2
    assert all(isinstance(label, Label) for label in labels)
    assert [label.name for label in labels] == [
        "Alpha",
        "Zebra",
    ]

    await repository.delete_task_label(first_task_label)

    deleted_task_label = await repository.get_task_label(
        task.id,
        first_label.id,
    )

    assert deleted_task_label is None

    remaining_labels = await repository.list_by_task(task.id)

    assert len(remaining_labels) == 1
    assert remaining_labels[0].id == second_label.id
