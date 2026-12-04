from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.auth import get_current_user
from app.domain.enums import TaskPriority, TaskStatus, UserRole
from app.main import app
from app.models.label import Label
from app.models.task import Task
from app.models.task_label import TaskLabel
from app.models.user import User
from app.repositories.sqlalchemy_task import SQLAlchemyTaskRepository
from app.schemas.task_query import TaskListQuery
from app.services.task_cache import TaskCache


def authenticate_as(user_id: UUID) -> None:
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=user_id,
        role=UserRole.MEMBER,
    )


async def create_task_record(
    session: AsyncSession,
    *,
    project_id: UUID,
    created_by: UUID,
    title: str,
    description: str | None = None,
    priority: TaskPriority = TaskPriority.MEDIUM,
    due_date: datetime | None = None,
) -> Task:
    task = Task(
        project_id=project_id,
        created_by=created_by,
        title=title,
        description=description,
        status=TaskStatus.TODO,
        priority=priority,
        due_date=due_date,
    )

    session.add(task)
    await session.flush()

    return task


@pytest.mark.anyio
async def test_task_search_title_description_and_normalization(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="FastAPI Search Title",
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Description Search",
        description="FASTAPI appears in this description",
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Unrelated Task",
        description="No matching keyword",
    )

    response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"search": "  fAsTaPi  "},
    )

    assert response.status_code == 200

    data = response.json()
    titles = {item["title"] for item in data["items"]}

    assert data["total"] == 2
    assert titles == {
        "FastAPI Search Title",
        "Description Search",
    }

    # Whitespace-only search behaves like no search filter.
    all_tasks_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"search": "   "},
    )

    assert all_tasks_response.status_code == 200
    assert all_tasks_response.json()["total"] == 3


@pytest.mark.anyio
async def test_task_search_escapes_sql_wildcards(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Coverage 100% Complete",
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Coverage 100x Complete",
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Token part_name",
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Token partXname",
    )

    percent_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"search": "100%"},
    )

    assert percent_response.status_code == 200
    assert percent_response.json()["total"] == 1
    assert percent_response.json()["items"][0]["title"] == "Coverage 100% Complete"

    underscore_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"search": "part_name"},
    )

    assert underscore_response.status_code == 200
    assert underscore_response.json()["total"] == 1
    assert underscore_response.json()["items"][0]["title"] == "Token part_name"


@pytest.mark.anyio
async def test_task_list_filters_by_due_date_and_label(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    now = datetime.now(UTC)

    due_before = now + timedelta(days=1)
    due_start = now + timedelta(days=2)
    due_middle = now + timedelta(days=3)
    due_end = now + timedelta(days=4)
    due_after = now + timedelta(days=5)

    label = Label(
        project_id=project_id,
        name="Day 7 Filter",
        color="#123456",
    )

    db_session.add(label)
    await db_session.flush()

    before_task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Before date range",
        priority=TaskPriority.HIGH,
        due_date=due_before,
    )

    start_task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="At start boundary",
        priority=TaskPriority.HIGH,
        due_date=due_start,
    )

    end_task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="At end boundary",
        priority=TaskPriority.HIGH,
        due_date=due_end,
    )

    after_task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="After date range",
        priority=TaskPriority.HIGH,
        due_date=due_after,
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Without target label",
        priority=TaskPriority.HIGH,
        due_date=due_middle,
    )

    wrong_priority_task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Wrong priority",
        priority=TaskPriority.LOW,
        due_date=due_middle,
    )

    for task in (
        before_task,
        start_task,
        end_task,
        after_task,
        wrong_priority_task,
    ):
        db_session.add(
            TaskLabel(
                task_id=task.id,
                label_id=label.id,
            )
        )

    await db_session.flush()

    response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "due_date_from": due_start.isoformat(),
            "due_date_to": due_end.isoformat(),
            "label_id": str(label.id),
            "priority": "HIGH",
        },
    )

    assert response.status_code == 200

    data = response.json()
    titles = {item["title"] for item in data["items"]}

    assert data["total"] == 2
    assert titles == {
        "At start boundary",
        "At end boundary",
    }


@pytest.mark.anyio
async def test_task_sorting_by_priority_and_title(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    tasks = [
        ("Delta", TaskPriority.HIGH),
        ("Bravo", TaskPriority.LOW),
        ("Charlie", TaskPriority.URGENT),
        ("Alpha", TaskPriority.MEDIUM),
    ]

    for title, priority in tasks:
        await create_task_record(
            db_session,
            project_id=project_id,
            created_by=owner_id,
            title=title,
            priority=priority,
        )

    priority_asc = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "priority",
            "sort_order": "asc",
        },
    )

    assert priority_asc.status_code == 200
    assert [item["priority"] for item in priority_asc.json()["items"]] == [
        "LOW",
        "MEDIUM",
        "HIGH",
        "URGENT",
    ]

    priority_desc = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "priority",
            "sort_order": "desc",
        },
    )

    assert priority_desc.status_code == 200
    assert [item["priority"] for item in priority_desc.json()["items"]] == [
        "URGENT",
        "HIGH",
        "MEDIUM",
        "LOW",
    ]

    title_asc = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "title",
            "sort_order": "asc",
        },
    )

    assert title_asc.status_code == 200
    assert [item["title"] for item in title_asc.json()["items"]] == [
        "Alpha",
        "Bravo",
        "Charlie",
        "Delta",
    ]

    title_desc = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "title",
            "sort_order": "desc",
        },
    )

    assert title_desc.status_code == 200
    assert [item["title"] for item in title_desc.json()["items"]] == [
        "Delta",
        "Charlie",
        "Bravo",
        "Alpha",
    ]


@pytest.mark.anyio
async def test_task_sorting_by_due_date_nulls_last(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    now = datetime.now(UTC)

    later_date = now + timedelta(days=5)
    sooner_date = now + timedelta(days=2)

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="No due date",
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Later task",
        due_date=later_date,
    )

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Sooner task",
        due_date=sooner_date,
    )

    asc_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "due_date",
            "sort_order": "asc",
        },
    )

    assert asc_response.status_code == 200
    assert [item["title"] for item in asc_response.json()["items"]] == [
        "Sooner task",
        "Later task",
        "No due date",
    ]

    desc_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "due_date",
            "sort_order": "desc",
        },
    )

    assert desc_response.status_code == 200
    assert [item["title"] for item in desc_response.json()["items"]] == [
        "Later task",
        "Sooner task",
        "No due date",
    ]


@pytest.mark.anyio
async def test_task_sorting_by_created_at(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    base_time = datetime(2026, 1, 1, 8, 0, tzinfo=UTC)

    newest = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Newest task",
    )

    oldest = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Oldest task",
    )

    middle = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Middle task",
    )

    newest.created_at = base_time + timedelta(days=3)
    oldest.created_at = base_time
    middle.created_at = base_time + timedelta(days=2)

    await db_session.flush()

    asc_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "created_at",
            "sort_order": "asc",
        },
    )

    assert asc_response.status_code == 200
    assert [item["title"] for item in asc_response.json()["items"]] == [
        "Oldest task",
        "Middle task",
        "Newest task",
    ]

    desc_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={
            "sort_by": "created_at",
            "sort_order": "desc",
        },
    )

    assert desc_response.status_code == 200
    assert [item["title"] for item in desc_response.json()["items"]] == [
        "Newest task",
        "Middle task",
        "Oldest task",
    ]


@pytest.mark.anyio
async def test_task_list_uses_redis_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Redis Cached Task",
    )

    # First request: PostgreSQL query and Redis cache write.
    first_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    assert first_response.status_code == 200
    assert first_response.json()["total"] == 1

    # Make PostgreSQL repository fail if called again.
    async def fail_database_query(*args: object, **kwargs: object) -> None:
        raise AssertionError("PostgreSQL should not be queried on cache hit")

    monkeypatch.setattr(
        SQLAlchemyTaskRepository,
        "paginate_by_project",
        fail_database_query,
    )

    # Second request: should return the cached result.
    second_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    assert second_response.status_code == 200
    assert second_response.json() == first_response.json()


@pytest.mark.anyio
async def test_task_update_invalidates_redis_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Original Cached Task",
    )

    # Warm the cache.
    first_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    assert first_response.status_code == 200
    assert first_response.json()["items"][0]["title"] == "Original Cached Task"

    # Update the task.
    update_response = await task_client.patch(
        f"/api/v1/tasks/{task.id}",
        json={"title": "Updated Cached Task"},
    )

    assert update_response.status_code == 200

    # The next request must retrieve the updated data.
    second_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    assert second_response.status_code == 200
    assert second_response.json()["items"][0]["title"] == "Updated Cached Task"


@pytest.mark.anyio
async def test_assign_label_invalidates_task_list_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Task for label assignment",
    )

    label_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={"name": "Cache Assign", "color": "#123456"},
    )

    assert label_response.status_code == 201
    label_id = label_response.json()["id"]

    # Warm cache: task does not have this label.
    first_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"label_id": label_id},
    )

    assert first_response.status_code == 200
    assert first_response.json()["total"] == 0

    # Assign label.
    assign_response = await task_client.post(
        f"/api/v1/tasks/{task.id}/labels/{label_id}",
    )

    assert assign_response.status_code == 201

    # Cache must reflect the new assignment.
    second_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"label_id": label_id},
    )

    assert second_response.status_code == 200
    assert second_response.json()["total"] == 1
    assert second_response.json()["items"][0]["id"] == str(task.id)


@pytest.mark.anyio
async def test_unassign_label_invalidates_task_list_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Task for label removal",
    )

    label_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={"name": "Cache Unassign", "color": "#654321"},
    )

    assert label_response.status_code == 201
    label_id = label_response.json()["id"]

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task.id}/labels/{label_id}",
    )

    assert assign_response.status_code == 201

    # Warm cache: task has this label.
    first_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"label_id": label_id},
    )

    assert first_response.status_code == 200
    assert first_response.json()["total"] == 1

    # Remove label.
    unassign_response = await task_client.delete(
        f"/api/v1/tasks/{task.id}/labels/{label_id}",
    )

    assert unassign_response.status_code == 204

    # Cache must reflect the removal.
    second_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"label_id": label_id},
    )

    assert second_response.status_code == 200
    assert second_response.json()["total"] == 0


@pytest.mark.anyio
async def test_delete_label_invalidates_task_list_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Task for label deletion",
    )

    label_response = await task_client.post(
        f"/api/v1/projects/{project_id}/labels",
        json={"name": "Cache Delete", "color": "#ABCDEF"},
    )

    assert label_response.status_code == 201
    label_id = label_response.json()["id"]

    assign_response = await task_client.post(
        f"/api/v1/tasks/{task.id}/labels/{label_id}",
    )

    assert assign_response.status_code == 201

    # Warm cache.
    first_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"label_id": label_id},
    )

    assert first_response.status_code == 200
    assert first_response.json()["total"] == 1

    # Delete label and its task associations.
    delete_response = await task_client.delete(
        f"/api/v1/labels/{label_id}",
    )

    assert delete_response.status_code == 204

    # Cache must no longer return the deleted association.
    second_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
        params={"label_id": label_id},
    )

    assert second_response.status_code == 200
    assert second_response.json()["total"] == 0


@pytest.mark.anyio
async def test_task_list_falls_back_to_database_when_redis_unavailable(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Task Available Without Redis",
    )

    async def unavailable_get(
        *args: object,
        **kwargs: object,
    ) -> str | bytes | None:
        raise RedisConnectionError("Simulated Redis connection failure")

    # Simulate Redis unavailable.
    monkeypatch.setattr(Redis, "get", unavailable_get)

    response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1
    assert data["items"][0]["title"] == "Task Available Without Redis"


@pytest.mark.anyio
async def test_failed_task_update_does_not_invalidate_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
) -> None:
    project_id, owner_id = task_context
    authenticate_as(owner_id)

    task = await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Original Task Before Rollback",
    )

    # Warm Redis cache.
    first_response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    assert first_response.status_code == 200
    assert first_response.json()["total"] == 1

    version_key = TaskCache._version_key(project_id)
    version_before = await app.state.redis.get(version_key)

    # Use an assignee UUID that does not exist.
    invalid_assignee_id = uuid4()

    update_response = await task_client.patch(
        f"/api/v1/tasks/{task.id}",
        json={"assignee_id": str(invalid_assignee_id)},
    )

    assert update_response.status_code == 404

    # A failed transaction must not invalidate the cache.
    version_after = await app.state.redis.get(version_key)

    assert version_after == version_before

    # Read the existing cache directly.
    # The failed request may have rolled back the shared test transaction,
    # so do not query PostgreSQL again in this test.
    cache = TaskCache(app.state.redis)

    cache_identity = {
        "user_id": str(owner_id),
        "user_role": "MEMBER",
        "query": TaskListQuery().model_dump(mode="json"),
        "page": 1,
        "limit": 20,
    }

    cached_payload, cached_generation = await cache.get(
        project_id,
        cache_identity,
    )

    expected_generation = (
        version_before.decode("utf-8")
        if isinstance(version_before, bytes)
        else version_before or "0"
    )

    assert cached_generation == expected_generation
    assert cached_payload is not None
    assert cached_payload["total"] == 1
    assert cached_payload["items"][0]["title"] == "Original Task Before Rollback"


@pytest.mark.anyio
async def test_non_member_cannot_access_task_cache(
    task_client: AsyncClient,
    db_session: AsyncSession,
    task_context: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_id, owner_id = task_context

    # Create a task that belongs to the owner's project.
    await create_task_record(
        db_session,
        project_id=project_id,
        created_by=owner_id,
        title="Private Workspace Task",
    )

    # Create a user who is not a workspace member.
    outsider = User(
        email=f"{uuid4().hex}@example.test",
        full_name="Unauthorized User",
        hashed_password="test-password-hash",
        is_active=True,
    )

    db_session.add(outsider)
    await db_session.flush()

    # Any attempt to read Redis must fail this test.
    async def fail_redis_read(
        *args: object,
        **kwargs: object,
    ) -> str | bytes | None:
        raise AssertionError("Unauthorized users must not access Redis cache")

    monkeypatch.setattr(Redis, "get", fail_redis_read)

    authenticate_as(outsider.id)

    response = await task_client.get(
        f"/api/v1/projects/{project_id}/tasks",
    )

    # Project existence and cached data must not be disclosed.
    assert response.status_code == 404
