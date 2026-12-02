from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import WorkspaceRole
from app.domain.pagination import PaginationParams
from app.models.project import Project
from app.models.user import User
from app.repositories.sqlalchemy_workspace import (
    SQLAlchemyWorkspaceRepository,
)


@pytest.mark.anyio
async def test_create_workspace_and_owner_membership(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    _, user_id = task_context
    repository = SQLAlchemyWorkspaceRepository(db_session)

    workspace = await repository.create_workspace(
        name="New Workspace",
        owner_id=user_id,
    )

    membership = await repository.create_membership(
        workspace_id=workspace.id,
        user_id=user_id,
        role=WorkspaceRole.OWNER,
    )

    assert workspace.id is not None
    assert workspace.name == "New Workspace"
    assert workspace.owner_id == user_id

    assert membership.workspace_id == workspace.id
    assert membership.user_id == user_id
    assert membership.role == WorkspaceRole.OWNER


@pytest.mark.anyio
async def test_list_workspaces_for_user(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, user_id = task_context
    repository = SQLAlchemyWorkspaceRepository(db_session)

    project = await db_session.get(Project, project_id)

    assert project is not None

    pagination = PaginationParams(page=1, limit=20)

    workspaces = await repository.paginate_for_user(
        user_id,
        pagination=pagination,
    )

    assert len(workspaces.items) == 1
    assert workspaces.items[0].id == project.workspace_id
    assert workspaces.total == 1
    assert workspaces.page == 1
    assert workspaces.limit == 20

    unrelated_workspaces = await repository.paginate_for_user(
        uuid4(),
        pagination=pagination,
    )
    assert unrelated_workspaces.items == []
    assert unrelated_workspaces.total == 0


@pytest.mark.anyio
async def test_get_workspace_and_list_members(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, user_id = task_context
    repository = SQLAlchemyWorkspaceRepository(db_session)

    project = await db_session.get(Project, project_id)

    assert project is not None

    workspace = await repository.get_by_id_for_update(
        project.workspace_id,
    )

    assert workspace is not None
    assert workspace.owner_id == user_id

    membership = await repository.get_membership(
        workspace.id,
        user_id,
    )

    assert membership is not None
    assert membership.role == WorkspaceRole.OWNER

    members = await repository.paginate_members(
        workspace.id,
        pagination=PaginationParams(page=1, limit=20),
    )

    assert len(members.items) == 1
    assert members.total == 1
    assert members.page == 1
    assert members.limit == 20

    member, member_user = members.items[0]

    assert member.user_id == user_id
    assert member_user.id == user_id
    assert member_user.full_name == "Test User"


@pytest.mark.anyio
async def test_update_and_delete_membership(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    repository = SQLAlchemyWorkspaceRepository(db_session)

    project = await db_session.get(Project, project_id)

    assert project is not None

    second_user = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Second User",
        hashed_password="test-password-hash",
    )

    db_session.add(second_user)
    await db_session.flush()

    membership = await repository.create_membership(
        workspace_id=project.workspace_id,
        user_id=second_user.id,
        role=WorkspaceRole.VIEWER,
    )

    assert membership.role == WorkspaceRole.VIEWER

    updated_membership = await repository.update_membership_role(
        membership,
        WorkspaceRole.EDITOR,
    )

    assert updated_membership.role == WorkspaceRole.EDITOR

    await repository.delete_membership(updated_membership)

    deleted_membership = await repository.get_membership(
        project.workspace_id,
        second_user.id,
    )

    owner_membership = await repository.get_membership(
        project.workspace_id,
        owner_id,
    )

    assert deleted_membership is None
    assert owner_membership is not None
    assert owner_membership.role == WorkspaceRole.OWNER


@pytest.mark.anyio
async def test_paginate_workspaces_for_user(
    db_session: AsyncSession,
) -> None:
    repository = SQLAlchemyWorkspaceRepository(db_session)

    owner = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Workspace Owner",
        hashed_password="test-password-hash",
    )

    other_user = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Other User",
        hashed_password="test-password-hash",
    )

    db_session.add_all([owner, other_user])
    await db_session.flush()

    created_workspace_ids = []

    for name in ["Workspace A", "Workspace B", "Workspace C"]:
        workspace = await repository.create_workspace(
            name=name,
            owner_id=owner.id,
        )

        await repository.create_membership(
            workspace_id=workspace.id,
            user_id=owner.id,
            role=WorkspaceRole.OWNER,
        )

        created_workspace_ids.append(workspace.id)

    unrelated_workspace = await repository.create_workspace(
        name="Unrelated Workspace",
        owner_id=other_user.id,
    )

    await repository.create_membership(
        workspace_id=unrelated_workspace.id,
        user_id=other_user.id,
        role=WorkspaceRole.OWNER,
    )

    first_page = await repository.paginate_for_user(
        owner.id,
        pagination=PaginationParams(page=1, limit=2),
    )

    second_page = await repository.paginate_for_user(
        owner.id,
        pagination=PaginationParams(page=2, limit=2),
    )

    empty_page = await repository.paginate_for_user(
        owner.id,
        pagination=PaginationParams(page=3, limit=2),
    )

    all_workspaces = await repository.paginate_for_user(
        owner.id,
        pagination=PaginationParams(page=1, limit=10),
    )

    assert first_page.total == 3
    assert first_page.page == 1
    assert first_page.limit == 2
    assert len(first_page.items) == 2

    assert second_page.total == 3
    assert second_page.page == 2
    assert len(second_page.items) == 1

    assert empty_page.items == []
    assert empty_page.total == 3

    paginated_ids = [workspace.id for workspace in first_page.items + second_page.items]

    all_ids = [workspace.id for workspace in all_workspaces.items]

    assert len(paginated_ids) == len(set(paginated_ids))
    assert paginated_ids == all_ids
    assert set(all_ids) == set(created_workspace_ids)


@pytest.mark.anyio
async def test_paginate_workspace_members(
    db_session: AsyncSession,
) -> None:
    repository = SQLAlchemyWorkspaceRepository(db_session)

    owner = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Workspace Owner",
        hashed_password="test-password-hash",
    )

    first_member = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Alice",
        hashed_password="test-password-hash",
    )

    second_member = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Bob",
        hashed_password="test-password-hash",
    )

    db_session.add_all([owner, first_member, second_member])
    await db_session.flush()

    workspace = await repository.create_workspace(
        name="Member Pagination",
        owner_id=owner.id,
    )

    for user_id, role in [
        (owner.id, WorkspaceRole.OWNER),
        (first_member.id, WorkspaceRole.EDITOR),
        (second_member.id, WorkspaceRole.VIEWER),
    ]:
        await repository.create_membership(
            workspace_id=workspace.id,
            user_id=user_id,
            role=role,
        )

    first_page = await repository.paginate_members(
        workspace.id,
        pagination=PaginationParams(page=1, limit=2),
    )

    second_page = await repository.paginate_members(
        workspace.id,
        pagination=PaginationParams(page=2, limit=2),
    )

    empty_page = await repository.paginate_members(
        workspace.id,
        pagination=PaginationParams(page=3, limit=2),
    )

    all_members = await repository.paginate_members(
        workspace.id,
        pagination=PaginationParams(page=1, limit=10),
    )

    assert first_page.total == 3
    assert first_page.page == 1
    assert first_page.limit == 2
    assert len(first_page.items) == 2

    assert second_page.total == 3
    assert second_page.page == 2
    assert len(second_page.items) == 1

    assert empty_page.items == []
    assert empty_page.total == 3

    paginated_ids = [
        membership.user_id for membership, _ in first_page.items + second_page.items
    ]

    all_ids = [membership.user_id for membership, _ in all_members.items]

    assert len(paginated_ids) == len(set(paginated_ids))
    assert paginated_ids == all_ids
    assert set(all_ids) == {
        owner.id,
        first_member.id,
        second_member.id,
    }

    assert {user.full_name for _, user in all_members.items} == {
        "Workspace Owner",
        "Alice",
        "Bob",
    }


@pytest.mark.anyio
async def test_get_membership_with_user(
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, user_id = task_context
    repository = SQLAlchemyWorkspaceRepository(db_session)

    project = await db_session.get(Project, project_id)

    assert project is not None

    result = await repository.get_membership_with_user(
        project.workspace_id,
        user_id,
    )

    assert result is not None

    membership, user = result

    assert membership.workspace_id == project.workspace_id
    assert membership.user_id == user_id
    assert membership.role == WorkspaceRole.OWNER
    assert user.id == user_id
    assert user.full_name == "Test User"

    missing_result = await repository.get_membership_with_user(
        project.workspace_id,
        uuid4(),
    )

    assert missing_result is None
