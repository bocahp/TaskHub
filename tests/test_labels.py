from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.auth import get_current_user
from app.domain.enums import ProjectStatus, UserRole, WorkspaceRole
from app.main import app
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.models.workspace_member import WorkspaceMember


def authenticate_as(
    user_id: UUID,
    role: UserRole = UserRole.MEMBER,
) -> None:
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=user_id,
        role=role,
    )


async def create_user(
    session: AsyncSession,
    *,
    full_name: str,
) -> User:
    user = User(
        email=f"{uuid4().hex}@example.test",
        full_name=full_name,
        hashed_password="test-password-hash",
        is_active=True,
    )

    session.add(user)
    await session.flush()

    return user


async def add_member(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    role: WorkspaceRole,
) -> None:
    membership = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user_id,
        role=role,
    )

    session.add(membership)
    await session.flush()


async def create_task(
    session: AsyncSession,
    *,
    project_id: UUID,
    created_by: UUID,
    title: str,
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
@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        (
            "GET",
            f"/api/v1/projects/{uuid4()}/labels",
            None,
        ),
        (
            "POST",
            f"/api/v1/projects/{uuid4()}/labels",
            {"name": "Bug", "color": "#FF0000"},
        ),
        (
            "PATCH",
            f"/api/v1/labels/{uuid4()}",
            {"name": "Updated"},
        ),
        (
            "DELETE",
            f"/api/v1/labels/{uuid4()}",
            None,
        ),
        (
            "GET",
            f"/api/v1/tasks/{uuid4()}/labels",
            None,
        ),
        (
            "POST",
            f"/api/v1/tasks/{uuid4()}/labels/{uuid4()}",
            None,
        ),
        (
            "DELETE",
            f"/api/v1/tasks/{uuid4()}/labels/{uuid4()}",
            None,
        ),
    ],
)
async def test_label_endpoints_require_authentication(
    task_client: AsyncClient,
    method: str,
    path: str,
    payload: dict[str, str] | None,
) -> None:
    response = await task_client.request(
        method,
        path,
        json=payload,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_owner_can_manage_labels_and_task_assignments(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Label API Task",
    )
    task_id = task.id

    authenticate_as(owner_id)

    create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Bug",
            "color": "#FF0000",
        },
    )

    assert create_response.status_code == 201

    label_data = create_response.json()
    label_id = label_data["id"]

    assert label_data["project_id"] == str(project_id)
    assert label_data["name"] == "Bug"
    assert label_data["color"] == "#FF0000"

    list_response = await task_client.get(
        f"/api/v1/projects/{project_id}/labels",
    )

    assert list_response.status_code == 200

    list_data = list_response.json()

    assert len(list_data["items"]) == 1
    assert list_data["total"] == 1
    assert list_data["page"] == 1
    assert list_data["limit"] == 20
    assert list_data["items"][0]["id"] == label_id

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert assign_response.status_code == 201
    assert assign_response.json()["task_id"] == str(task_id)
    assert assign_response.json()["label_id"] == label_id

    task_labels_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/labels",
    )

    assert task_labels_response.status_code == 200
    assert len(task_labels_response.json()) == 1
    assert task_labels_response.json()[0]["id"] == label_id

    update_response = await task_client.patch(
        f"/api/v1/labels/{label_id}",
        json={
            "name": "Feature",
            "color": "#00FF00",
        },
    )

    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Feature"
    assert update_response.json()["color"] == "#00FF00"

    unassign_response = await task_client.delete(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert unassign_response.status_code == 204

    empty_task_labels_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/labels",
    )

    assert empty_task_labels_response.status_code == 200
    assert empty_task_labels_response.json() == []

    delete_response = await task_client.delete(
        f"/api/v1/labels/{label_id}",
    )

    assert delete_response.status_code == 204

    empty_labels_response = await task_client.get(
        f"/api/v1/projects/{project_id}/labels",
    )

    assert empty_labels_response.status_code == 200
    assert empty_labels_response.json()["items"] == []
    assert empty_labels_response.json()["total"] == 0


@pytest.mark.anyio
async def test_editor_can_manage_labels_and_viewer_can_only_read(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(
        db_session,
        full_name="Label Editor",
    )

    viewer = await create_user(
        db_session,
        full_name="Label Viewer",
    )

    await add_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=editor.id,
        role=WorkspaceRole.EDITOR,
    )

    await add_member(
        db_session,
        workspace_id=project.workspace_id,
        user_id=viewer.id,
        role=WorkspaceRole.VIEWER,
    )

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="RBAC Label Task",
    )

    task_id = task.id
    editor_id = editor.id
    viewer_id = viewer.id

    await db_session.commit()

    authenticate_as(owner_id)

    owner_label_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Owner Label",
            "color": "#FF0000",
        },
    )

    assert owner_label_response.status_code == 201
    owner_label_id = owner_label_response.json()["id"]

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{owner_label_id}",
    )

    assert assign_response.status_code == 201

    authenticate_as(editor_id)

    editor_label_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Editor Label",
            "color": "#00FF00",
        },
    )

    assert editor_label_response.status_code == 201
    editor_label_id = editor_label_response.json()["id"]

    editor_update_response = await task_client.patch(
        f"/api/v1/labels/{editor_label_id}",
        json={"name": "Updated by Editor"},
    )

    assert editor_update_response.status_code == 200
    assert editor_update_response.json()["name"] == "Updated by Editor"

    editor_delete_response = await task_client.delete(
        f"/api/v1/labels/{editor_label_id}",
    )

    assert editor_delete_response.status_code == 204

    authenticate_as(viewer_id)

    viewer_list_response = await task_client.get(
        f"/api/v1/projects/{project_id}/labels",
    )

    viewer_task_labels_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/labels",
    )

    assert viewer_list_response.status_code == 200
    assert viewer_task_labels_response.status_code == 200
    assert len(viewer_list_response.json()["items"]) == 1
    assert len(viewer_task_labels_response.json()) == 1

    viewer_create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Unauthorized Label",
            "color": "#123456",
        },
    )

    viewer_update_response = await task_client.patch(
        f"/api/v1/labels/{owner_label_id}",
        json={"name": "Unauthorized Update"},
    )

    viewer_delete_response = await task_client.delete(
        f"/api/v1/labels/{owner_label_id}",
    )

    viewer_assign_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{owner_label_id}",
    )

    viewer_unassign_response = await task_client.delete(
        f"/api/v1/tasks/{task_id}/labels/{owner_label_id}",
    )

    assert viewer_create_response.status_code == 403
    assert viewer_update_response.status_code == 403
    assert viewer_delete_response.status_code == 403
    assert viewer_assign_response.status_code == 403
    assert viewer_unassign_response.status_code == 403


@pytest.mark.anyio
async def test_non_member_cannot_access_project_labels(
    task_client: AsyncClient,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    authenticate_as(owner_id)

    create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Private Label",
            "color": "#123456",
        },
    )

    assert create_response.status_code == 201
    label_id = create_response.json()["id"]

    outsider = uuid4()
    authenticate_as(outsider)

    list_response = await task_client.get(
        f"/api/v1/projects/{project_id}/labels",
    )

    update_response = await task_client.patch(
        f"/api/v1/labels/{label_id}",
        json={"name": "Unauthorized"},
    )

    assert list_response.status_code == 404
    assert update_response.status_code == 404

    missing_response = await task_client.get(
        "/api/v1/projects/00000000-0000-0000-0000-000000000000/labels",
    )

    assert missing_response.status_code == 404
    assert list_response.json() == missing_response.json()


@pytest.mark.anyio
async def test_admin_can_manage_labels_without_workspace_membership(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    admin = await create_user(
        db_session,
        full_name="Label System Admin",
    )

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Admin Label Task",
    )

    task_id = task.id

    await db_session.commit()

    authenticate_as(admin.id, UserRole.ADMIN)

    create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Admin Label",
            "color": "#123456",
        },
    )

    assert create_response.status_code == 201
    label_id = create_response.json()["id"]

    list_response = await task_client.get(
        f"/api/v1/projects/{project_id}/labels",
    )

    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 1

    update_response = await task_client.patch(
        f"/api/v1/labels/{label_id}",
        json={"name": "Updated Admin Label"},
    )

    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Updated Admin Label"

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert assign_response.status_code == 201

    unassign_response = await task_client.delete(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert unassign_response.status_code == 204

    delete_response = await task_client.delete(
        f"/api/v1/labels/{label_id}",
    )

    assert delete_response.status_code == 204


@pytest.mark.anyio
async def test_label_from_another_project_cannot_be_assigned(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    project = await db_session.get(Project, project_id)
    assert project is not None

    other_project = Project(
        workspace_id=project.workspace_id,
        name="Other Label API Project",
    )

    db_session.add(other_project)
    await db_session.flush()

    other_project_id = other_project.id

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Original Project Task",
    )

    task_id = task.id

    authenticate_as(owner_id)

    label_response = await task_client.post(
        f"/api/v1/projects/{other_project_id}/labels",
        json={
            "name": "Other Project Label",
            "color": "#654321",
        },
    )

    assert label_response.status_code == 201
    label_id = label_response.json()["id"]

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert assign_response.status_code == 422


@pytest.mark.anyio
async def test_archived_project_rejects_label_modifications(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Archived Project Task",
    )

    task_id = task.id

    authenticate_as(owner_id)

    label_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Archived Label",
            "color": "#123456",
        },
    )

    assert label_response.status_code == 201
    label_id = label_response.json()["id"]

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert assign_response.status_code == 201

    project = await db_session.get(Project, project_id)
    assert project is not None

    project.status = ProjectStatus.ARCHIVED
    await db_session.commit()

    list_response = await task_client.get(
        f"/api/v1/projects/{project_id}/labels",
    )

    assert list_response.status_code == 200

    create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "New Archived Label",
            "color": "#FF0000",
        },
    )

    update_response = await task_client.patch(
        f"/api/v1/labels/{label_id}",
        json={"name": "Updated Archived Label"},
    )

    delete_response = await task_client.delete(
        f"/api/v1/labels/{label_id}",
    )

    assign_again_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    unassign_response = await task_client.delete(
        f"/api/v1/tasks/{task_id}/labels/{label_id}",
    )

    assert create_response.status_code == 409
    assert update_response.status_code == 409
    assert delete_response.status_code == 409
    assert assign_again_response.status_code == 409
    assert unassign_response.status_code == 409


@pytest.mark.anyio
async def test_label_api_rejects_invalid_payloads(
    task_client: AsyncClient,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    authenticate_as(owner_id)

    invalid_create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Bug",
            "color": "red",
        },
    )

    assert invalid_create_response.status_code == 422

    valid_create_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={
            "name": "Bug",
            "color": "#FF0000",
        },
    )

    assert valid_create_response.status_code == 201
    label_id = valid_create_response.json()["id"]

    empty_update_response = await task_client.patch(
        f"/api/v1/labels/{label_id}",
        json={},
    )

    null_update_response = await task_client.patch(
        f"/api/v1/labels/{label_id}",
        json={"name": None},
    )

    assert empty_update_response.status_code == 422
    assert null_update_response.status_code == 422
