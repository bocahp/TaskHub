import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query, Response, status

from app.dependencies.auth import CurrentUser
from app.dependencies.ids import ProjectId, TaskId
from app.dependencies.pagination import PaginationDep
from app.dependencies.task import TaskServiceDep
from app.domain.pagination import PaginatedResult
from app.models.task import Task
from app.schemas.task import TaskCreate, TaskListResponse, TaskResponse, TaskUpdate
from app.schemas.task_query import TaskListQuery
from app.services.notification import send_task_assignment_email

logger = logging.getLogger(__name__)

router = APIRouter(
    tags=["Tasks"],
)


async def _schedule_assignment_notification(
    background_tasks: BackgroundTasks,
    service: TaskServiceDep,
    task: Task,
) -> None:
    assignee_id = task.assignee_id

    if assignee_id is None:
        return

    try:
        recipient = await service.get_assignee_notification_details(assignee_id)
    except Exception:
        logger.exception(
            "Could not prepare task-assignment notification for task_id=%s",
            task.id,
        )
        return

    if recipient is None:
        return

    recipient_email, recipient_name = recipient

    background_tasks.add_task(
        send_task_assignment_email,
        recipient_email=recipient_email,
        recipient_name=recipient_name,
        task_title=task.title,
        task_id=str(task.id),
        project_id=str(task.project_id),
    )


@router.post(
    "/api/v1/projects/{project_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_task(
    project_id: ProjectId,
    payload: TaskCreate,
    current_user: CurrentUser,
    service: TaskServiceDep,
    background_tasks: BackgroundTasks,
) -> Task:
    task = await service.create_task(
        project_id=project_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
        title=payload.title,
        description=payload.description,
        priority=payload.priority,
        assignee_id=payload.assignee_id,
        due_date=payload.due_date,
    )

    await _schedule_assignment_notification(
        background_tasks,
        service,
        task,
    )

    return task


@router.get(
    "/api/v1/projects/{project_id}/tasks",
    response_model=TaskListResponse,
)
async def list_tasks(
    project_id: ProjectId,
    current_user: CurrentUser,
    service: TaskServiceDep,
    pagination: PaginationDep,
    task_query: Annotated[TaskListQuery, Query()],
) -> PaginatedResult[Task]:
    return await service.list_tasks(
        project_id,
        pagination=pagination,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
        task_query=task_query,
    )


@router.get(
    "/api/v1/tasks/{task_id}",
    response_model=TaskResponse,
)
async def get_task(
    task_id: TaskId,
    current_user: CurrentUser,
    service: TaskServiceDep,
) -> Task:
    return await service.get_task(
        task_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.patch(
    "/api/v1/tasks/{task_id}",
    response_model=TaskResponse,
)
async def update_task(
    task_id: TaskId,
    payload: TaskUpdate,
    current_user: CurrentUser,
    service: TaskServiceDep,
    background_tasks: BackgroundTasks,
) -> Task:
    changes = payload.model_dump(exclude_unset=True)

    task, previous_assignee_id = await service.update_task_with_assignee_change(
        task_id,
        changes,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )

    if task.assignee_id is not None and task.assignee_id != previous_assignee_id:
        await _schedule_assignment_notification(
            background_tasks,
            service,
            task,
        )

    return task


@router.delete(
    "/api/v1/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_task(
    task_id: TaskId,
    current_user: CurrentUser,
    service: TaskServiceDep,
) -> Response:
    await service.delete_task(
        task_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
