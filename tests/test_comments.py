from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants.database import COMMENT_CONTENT_MAX_LENGTH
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
    title: str = "Comment API Task",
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
            "POST",
            f"/api/v1/tasks/{uuid4()}/comments",
            {"content": "Unauthenticated comment"},
        ),
        (
            "GET",
            f"/api/v1/tasks/{uuid4()}/comments",
            None,
        ),
        (
            "PATCH",
            f"/api/v1/comments/{uuid4()}",
            {"content": "Updated comment"},
        ),
        (
            "DELETE",
            f"/api/v1/comments/{uuid4()}",
            None,
        ),
    ],
)
async def test_comment_endpoints_require_authentication(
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
async def test_owner_can_create_list_update_and_delete_comments(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    authenticate_as(owner_id)

    create_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Original comment"},
    )

    assert create_response.status_code == 201

    comment_data = create_response.json()
    comment_id = comment_data["id"]

    assert comment_data["task_id"] == str(task_id)
    assert comment_data["author_id"] == str(owner_id)
    assert comment_data["content"] == "Original comment"
    assert comment_data["created_at"] is not None

    list_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
    )

    assert list_response.status_code == 200

    list_data = list_response.json()

    assert len(list_data["items"]) == 1
    assert list_data["total"] == 1
    assert list_data["page"] == 1
    assert list_data["limit"] == 20
    assert list_data["items"][0]["id"] == comment_id

    update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "Updated comment"},
    )

    assert update_response.status_code == 200
    assert update_response.json()["content"] == "Updated comment"
    assert update_response.json()["author_id"] == str(owner_id)

    delete_response = await task_client.delete(
        f"/api/v1/comments/{comment_id}",
    )

    assert delete_response.status_code == 204

    empty_list_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
    )

    assert empty_list_response.status_code == 200
    assert empty_list_response.json()["items"] == []
    assert empty_list_response.json()["total"] == 0


@pytest.mark.anyio
async def test_comment_list_paginates(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    authenticate_as(owner_id)

    created_ids: list[str] = []

    for index in range(3):
        response = await task_client.post(
            f"/api/v1/tasks/{task_id}/comments",
            json={"content": f"Comment {index + 1}"},
        )

        assert response.status_code == 201
        created_ids.append(response.json()["id"])

    first_page_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
        params={"page": 1, "limit": 2},
    )

    second_page_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
        params={"page": 2, "limit": 2},
    )

    empty_page_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
        params={"page": 3, "limit": 2},
    )

    assert first_page_response.status_code == 200
    assert second_page_response.status_code == 200
    assert empty_page_response.status_code == 200

    first_page = first_page_response.json()
    second_page = second_page_response.json()
    empty_page = empty_page_response.json()

    assert len(first_page["items"]) == 2
    assert first_page["total"] == 3
    assert first_page["page"] == 1
    assert first_page["limit"] == 2

    assert len(second_page["items"]) == 1
    assert second_page["total"] == 3
    assert second_page["page"] == 2

    assert empty_page["items"] == []
    assert empty_page["total"] == 3

    paginated_ids = [item["id"] for item in first_page["items"] + second_page["items"]]

    assert len(paginated_ids) == len(set(paginated_ids))
    assert set(paginated_ids) == set(created_ids)


@pytest.mark.anyio
async def test_editor_can_manage_own_comment_but_not_others(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(
        db_session,
        full_name="Comment Editor",
    )
    editor_id = editor.id

    await add_member(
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

    await db_session.commit()

    authenticate_as(owner_id)

    owner_comment_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Comment created by owner"},
    )

    assert owner_comment_response.status_code == 201
    owner_comment_id = owner_comment_response.json()["id"]

    authenticate_as(editor_id)

    editor_comment_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Comment created by editor"},
    )

    assert editor_comment_response.status_code == 201

    editor_comment_id = editor_comment_response.json()["id"]

    update_own_response = await task_client.patch(
        f"/api/v1/comments/{editor_comment_id}",
        json={"content": "Editor updated own comment"},
    )

    assert update_own_response.status_code == 200
    assert update_own_response.json()["content"] == "Editor updated own comment"

    delete_own_response = await task_client.delete(
        f"/api/v1/comments/{editor_comment_id}",
    )

    assert delete_own_response.status_code == 204

    update_other_response = await task_client.patch(
        f"/api/v1/comments/{owner_comment_id}",
        json={"content": "Unauthorized editor update"},
    )

    delete_other_response = await task_client.delete(
        f"/api/v1/comments/{owner_comment_id}",
    )

    assert update_other_response.status_code == 403
    assert delete_other_response.status_code == 403


@pytest.mark.anyio
async def test_workspace_owner_can_manage_another_members_comment(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    project = await db_session.get(Project, project_id)
    assert project is not None

    editor = await create_user(
        db_session,
        full_name="Comment Author",
    )

    editor_id = editor.id

    await add_member(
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

    await db_session.commit()

    authenticate_as(editor_id)

    create_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Created by editor"},
    )

    assert create_response.status_code == 201
    comment_id = create_response.json()["id"]

    authenticate_as(owner_id)

    update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "Updated by workspace owner"},
    )

    assert update_response.status_code == 200
    assert update_response.json()["content"] == "Updated by workspace owner"

    delete_response = await task_client.delete(
        f"/api/v1/comments/{comment_id}",
    )

    assert delete_response.status_code == 204


@pytest.mark.anyio
async def test_viewer_can_read_but_cannot_modify_comments(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    project = await db_session.get(Project, project_id)
    assert project is not None

    viewer = await create_user(
        db_session,
        full_name="Comment Viewer",
    )
    viewer_id = viewer.id

    await add_member(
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

    await db_session.commit()

    authenticate_as(owner_id)

    comment_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Owner comment"},
    )

    assert comment_response.status_code == 201
    comment_id = comment_response.json()["id"]

    authenticate_as(viewer_id)

    list_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
    )

    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 1

    create_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Unauthorized viewer comment"},
    )

    assert create_response.status_code == 403

    update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "Unauthorized update"},
    )

    delete_response = await task_client.delete(
        f"/api/v1/comments/{comment_id}",
    )

    assert update_response.status_code == 403
    assert delete_response.status_code == 403


@pytest.mark.anyio
async def test_admin_can_manage_comments_without_workspace_membership(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    admin = await create_user(
        db_session,
        full_name="Comment System Admin",
    )
    admin_id = admin.id

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    await db_session.commit()

    authenticate_as(admin_id, UserRole.ADMIN)

    create_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Created by admin"},
    )

    assert create_response.status_code == 201
    comment_id = create_response.json()["id"]

    list_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
    )

    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 1

    update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "Updated by admin"},
    )

    assert update_response.status_code == 200
    assert update_response.json()["content"] == "Updated by admin"

    delete_response = await task_client.delete(
        f"/api/v1/comments/{comment_id}",
    )

    assert delete_response.status_code == 204


@pytest.mark.anyio
async def test_non_member_cannot_access_task_comments(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    authenticate_as(owner_id)

    create_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Private comment"},
    )

    assert create_response.status_code == 201
    comment_id = create_response.json()["id"]

    outsider_id = uuid4()
    authenticate_as(outsider_id)

    list_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
    )

    update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "Unauthorized update"},
    )

    assert list_response.status_code == 404
    assert update_response.status_code == 404

    missing_task_response = await task_client.get(
        "/api/v1/tasks/00000000-0000-0000-0000-000000000000/comments",
    )

    missing_comment_response = await task_client.patch(
        "/api/v1/comments/00000000-0000-0000-0000-000000000000",
        json={"content": "Missing comment"},
    )

    assert missing_task_response.status_code == 404
    assert missing_comment_response.status_code == 404
    assert list_response.json() == missing_task_response.json()
    assert update_response.json() == missing_comment_response.json()


@pytest.mark.anyio
async def test_archived_project_rejects_comment_modifications(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    task = await create_task(
        db_session,
        project_id=project_id,
        created_by=owner_id,
    )
    task_id = task.id

    authenticate_as(owner_id)

    create_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "Comment before archive"},
    )

    assert create_response.status_code == 201
    comment_id = create_response.json()["id"]

    project = await db_session.get(Project, project_id)
    assert project is not None

    project.status = ProjectStatus.ARCHIVED
    await db_session.commit()

    list_response = await task_client.get(
        f"/api/v1/tasks/{task_id}/comments",
    )

    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 1

    create_archived_response = await task_client.post(
        f"/api/v1/tasks/{task_id}/comments",
        json={"content": "New comment in archived project"},
    )

    update_archived_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "Updated archived comment"},
    )

    delete_archived_response = await task_client.delete(
        f"/api/v1/comments/{comment_id}",
    )

    assert create_archived_response.status_code == 409
    assert update_archived_response.status_code == 409
    assert delete_archived_response.status_code == 409


@pytest.mark.anyio
async def test_comment_api_rejects_invalid_payloads(
    task_client: AsyncClient,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context

    authenticate_as(owner_id)

    create_response = await task_client.post(
        f"/api/v1/tasks/{uuid4()}/comments",
        json={"content": ""},
    )

    assert create_response.status_code == 422

    create_response = await task_client.post(
        f"/api/v1/tasks/{uuid4()}/comments",
        json={"content": "A" * (COMMENT_CONTENT_MAX_LENGTH + 1)},
    )

    assert create_response.status_code == 422

    task_id = task_context[0]

    task_response = await task_client.post(
        f"/api/v1/projects/{task_id}/tasks",
        json={"title": "Comment Validation Task"},
    )

    assert task_response.status_code == 201
    created_task_id = task_response.json()["id"]

    valid_response = await task_client.post(
        f"/api/v1/tasks/{created_task_id}/comments",
        json={"content": "Valid comment"},
    )

    assert valid_response.status_code == 201
    comment_id = valid_response.json()["id"]

    empty_update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={},
    )

    null_update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": None},
    )

    long_update_response = await task_client.patch(
        f"/api/v1/comments/{comment_id}",
        json={"content": "A" * (COMMENT_CONTENT_MAX_LENGTH + 1)},
    )

    assert empty_update_response.status_code == 422
    assert null_update_response.status_code == 422
    assert long_update_response.status_code == 422
