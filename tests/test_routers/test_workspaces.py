from collections.abc import AsyncIterator
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.main import app
from app.models.user import User


@pytest.fixture
async def workspace_client(
    db_session: AsyncSession,
) -> AsyncIterator[AsyncClient]:
    previous_overrides = app.dependency_overrides.copy()

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)

    try:
        async with AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)


def authenticate_as(user_id: UUID) -> None:
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=user_id,
    )


async def create_user(
    db_session: AsyncSession,
    *,
    full_name: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=f"{uuid4().hex}@example.com",
        full_name=full_name,
        hashed_password="test-password-hash",
        is_active=is_active,
    )

    db_session.add(user)
    await db_session.flush()

    return user


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", "/api/v1/workspaces", None),
        ("POST", "/api/v1/workspaces", {"name": "New Workspace"}),
        ("GET", f"/api/v1/workspaces/{uuid4()}", None),
        (
            "PATCH",
            f"/api/v1/workspaces/{uuid4()}",
            {"name": "Updated Workspace"},
        ),
        ("DELETE", f"/api/v1/workspaces/{uuid4()}", None),
        ("GET", f"/api/v1/workspaces/{uuid4()}/members", None),
        (
            "POST",
            f"/api/v1/workspaces/{uuid4()}/members",
            {"email": "member@example.com"},
        ),
        (
            "PATCH",
            f"/api/v1/workspaces/{uuid4()}/members/{uuid4()}",
            {"role": "EDITOR"},
        ),
        (
            "DELETE",
            f"/api/v1/workspaces/{uuid4()}/members/{uuid4()}",
            None,
        ),
    ],
)
async def test_workspace_endpoints_require_authentication(
    workspace_client: AsyncClient,
    method: str,
    path: str,
    payload: dict[str, str] | None,
) -> None:
    response = await workspace_client.request(
        method,
        path,
        json=payload,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_workspace_api_lifecycle_and_member_management(
    workspace_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner = await create_user(
        db_session,
        full_name="Workspace Owner",
    )
    member = await create_user(
        db_session,
        full_name="Workspace Member",
    )

    owner_id = owner.id
    member_id = member.id
    member_email = member.email

    authenticate_as(owner_id)

    create_response = await workspace_client.post(
        "/api/v1/workspaces",
        json={"name": "My Workspace"},
    )

    assert create_response.status_code == 201

    workspace_data = create_response.json()
    workspace_id = workspace_data["id"]
    second_workspace_response = await workspace_client.post(
        "/api/v1/workspaces",
        json={"name": "Second Workspace"},
    )

    assert second_workspace_response.status_code == 201
    second_workspace_id = second_workspace_response.json()["id"]

    assert workspace_data["name"] == "My Workspace"
    assert workspace_data["owner_id"] == str(owner_id)

    get_response = await workspace_client.get(f"/api/v1/workspaces/{workspace_id}")

    assert get_response.status_code == 200
    assert get_response.json()["name"] == "My Workspace"

    list_response = await workspace_client.get(
        "/api/v1/workspaces",
        params={"page": 1, "limit": 1},
    )

    assert list_response.status_code == 200

    workspace_page_1 = list_response.json()

    assert len(workspace_page_1["items"]) == 1
    assert workspace_page_1["total"] == 2
    assert workspace_page_1["page"] == 1
    assert workspace_page_1["limit"] == 1

    second_page_response = await workspace_client.get(
        "/api/v1/workspaces",
        params={"page": 2, "limit": 1},
    )

    assert second_page_response.status_code == 200

    workspace_page_2 = second_page_response.json()

    assert len(workspace_page_2["items"]) == 1
    assert workspace_page_2["total"] == 2
    assert workspace_page_2["page"] == 2
    assert workspace_page_2["limit"] == 1

    assert workspace_page_1["items"][0]["id"] != workspace_page_2["items"][0]["id"]

    assert {
        workspace_page_1["items"][0]["id"],
        workspace_page_2["items"][0]["id"],
    } == {
        workspace_id,
        second_workspace_id,
    }

    update_response = await workspace_client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"name": "Updated Workspace"},
    )

    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Updated Workspace"

    add_member_response = await workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={
            "email": member_email,
            "role": "EDITOR",
        },
    )

    assert add_member_response.status_code == 201, add_member_response.json()
    assert add_member_response.json()["user_id"] == str(member_id)
    assert add_member_response.json()["role"] == "EDITOR"

    members_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
        params={"page": 1, "limit": 1},
    )

    assert members_response.status_code == 200

    members_page_1 = members_response.json()

    assert len(members_page_1["items"]) == 1
    assert members_page_1["total"] == 2
    assert members_page_1["page"] == 1
    assert members_page_1["limit"] == 1

    second_members_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
        params={"page": 2, "limit": 1},
    )

    assert second_members_response.status_code == 200

    members_page_2 = second_members_response.json()

    assert len(members_page_2["items"]) == 1
    assert members_page_2["total"] == 2
    assert members_page_2["page"] == 2
    assert members_page_2["limit"] == 1

    assert (
        members_page_1["items"][0]["user_id"] != members_page_2["items"][0]["user_id"]
    )

    update_member_response = await workspace_client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{member_id}",
        json={"role": "VIEWER"},
    )

    assert update_member_response.status_code == 200
    assert update_member_response.json()["role"] == "VIEWER"

    remove_member_response = await workspace_client.delete(
        f"/api/v1/workspaces/{workspace_id}/members/{member_id}",
    )

    assert remove_member_response.status_code == 204

    members_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
    )

    assert members_response.status_code == 200
    assert len(members_response.json()["items"]) == 1
    assert members_response.json()["total"] == 1
    assert members_response.json()["page"] == 1
    assert members_response.json()["limit"] == 20

    delete_response = await workspace_client.delete(
        f"/api/v1/workspaces/{workspace_id}",
    )

    assert delete_response.status_code == 204

    get_deleted_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}",
    )

    assert get_deleted_response.status_code == 404


@pytest.mark.anyio
async def test_workspace_viewer_cannot_manage_workspace(
    workspace_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner = await create_user(
        db_session,
        full_name="Workspace Owner",
    )
    viewer = await create_user(
        db_session,
        full_name="Workspace Viewer",
    )

    owner_id = owner.id
    viewer_id = viewer.id

    authenticate_as(owner_id)

    create_response = await workspace_client.post(
        "/api/v1/workspaces",
        json={"name": "Permission Test Workspace"},
    )

    assert create_response.status_code == 201

    workspace_id = create_response.json()["id"]

    add_member_response = await workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": viewer.email},
    )

    assert add_member_response.status_code == 201
    assert add_member_response.json()["role"] == "VIEWER"

    authenticate_as(viewer_id)

    get_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}",
    )

    members_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
    )

    assert get_response.status_code == 200
    assert members_response.status_code == 200

    update_workspace_response = await workspace_client.patch(
        f"/api/v1/workspaces/{workspace_id}",
        json={"name": "Unauthorized Update"},
    )

    delete_workspace_response = await workspace_client.delete(
        f"/api/v1/workspaces/{workspace_id}",
    )

    add_member_forbidden_response = await workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "another@example.com"},
    )

    update_member_forbidden_response = await workspace_client.patch(
        f"/api/v1/workspaces/{workspace_id}/members/{viewer_id}",
        json={"role": "EDITOR"},
    )

    remove_member_forbidden_response = await workspace_client.delete(
        f"/api/v1/workspaces/{workspace_id}/members/{viewer_id}",
    )

    assert update_workspace_response.status_code == 403
    assert delete_workspace_response.status_code == 403
    assert add_member_forbidden_response.status_code == 403
    assert update_member_forbidden_response.status_code == 403
    assert remove_member_forbidden_response.status_code == 403


@pytest.mark.anyio
async def test_workspace_non_member_receives_same_not_found_response(
    workspace_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner = await create_user(
        db_session,
        full_name="Workspace Owner",
    )
    outsider = await create_user(
        db_session,
        full_name="Workspace Outsider",
    )

    authenticate_as(owner.id)

    create_response = await workspace_client.post(
        "/api/v1/workspaces",
        json={"name": "Private Workspace"},
    )

    assert create_response.status_code == 201

    workspace_id = create_response.json()["id"]

    authenticate_as(outsider.id)

    existing_workspace_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}",
    )

    existing_members_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}/members",
    )

    missing_workspace_response = await workspace_client.get(
        f"/api/v1/workspaces/{uuid4()}",
    )

    assert existing_workspace_response.status_code == 404
    assert existing_members_response.status_code == 404
    assert missing_workspace_response.status_code == 404

    assert existing_workspace_response.json() == missing_workspace_response.json()

    assert existing_members_response.json() == missing_workspace_response.json()


@pytest.mark.anyio
async def test_add_member_does_not_disclose_account_status(
    workspace_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner = await create_user(
        db_session,
        full_name="Workspace Owner",
    )

    inactive_user = await create_user(
        db_session,
        full_name="Inactive User",
        is_active=False,
    )

    inactive_user_email = inactive_user.email

    authenticate_as(owner.id)

    create_response = await workspace_client.post(
        "/api/v1/workspaces",
        json={"name": "Account Privacy Workspace"},
    )

    assert create_response.status_code == 201

    workspace_id = create_response.json()["id"]

    missing_user_response = await workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "missing@example.com"},
    )

    inactive_user_response = await workspace_client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": inactive_user_email},
    )

    assert missing_user_response.status_code == 404
    assert inactive_user_response.status_code == 404

    assert missing_user_response.json() == inactive_user_response.json()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "query",
    [
        "?page=0",
        "?limit=0",
        "?limit=101",
    ],
)
async def test_workspace_pagination_rejects_invalid_parameters(
    workspace_client: AsyncClient,
    query: str,
    db_session: AsyncSession,
) -> None:
    owner = await create_user(
        db_session,
        full_name="Pagination Owner",
    )

    authenticate_as(owner.id)

    workspace_response = await workspace_client.get(
        f"/api/v1/workspaces{query}",
    )

    assert workspace_response.status_code == 422

    create_response = await workspace_client.post(
        "/api/v1/workspaces",
        json={"name": "Pagination Workspace"},
    )

    assert create_response.status_code == 201

    workspace_id = create_response.json()["id"]

    members_response = await workspace_client.get(
        f"/api/v1/workspaces/{workspace_id}/members{query}",
    )

    assert members_response.status_code == 422
