from fastapi import APIRouter, Response, status

from app.dependencies.auth import CurrentUser
from app.dependencies.ids import LabelId, ProjectId, TaskId
from app.dependencies.label import LabelServiceDep
from app.dependencies.pagination import PaginationDep
from app.domain.pagination import PaginatedResult
from app.models.label import Label
from app.models.task_label import TaskLabel
from app.schemas.label import (
    LabelCreate,
    LabelListResponse,
    LabelResponse,
    LabelUpdate,
    TaskLabelResponse,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["Labels"],
)


@router.post(
    "/projects/{project_id}/labels",
    response_model=LabelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project label",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient workspace permissions"},
        404: {"description": "Project not found or access denied"},
        409: {"description": "Label already exists or database conflict"},
    },
)
async def create_label(
    project_id: ProjectId,
    payload: LabelCreate,
    current_user: CurrentUser,
    service: LabelServiceDep,
) -> Label:
    return await service.create_label(
        project_id=project_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
        name=payload.name,
        color=payload.color,
    )


@router.get(
    "/projects/{project_id}/labels",
    response_model=LabelListResponse,
    summary="List labels in a project",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Project not found or access denied"},
    },
)
async def list_labels(
    project_id: ProjectId,
    current_user: CurrentUser,
    service: LabelServiceDep,
    pagination: PaginationDep,
) -> PaginatedResult[Label]:
    return await service.list_labels(
        project_id,
        pagination=pagination,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.patch(
    "/labels/{label_id}",
    response_model=LabelResponse,
    summary="Update a label",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient workspace permissions"},
        404: {"description": "Label not found or access denied"},
        409: {"description": "Label already exists or database conflict"},
    },
)
async def update_label(
    label_id: LabelId,
    payload: LabelUpdate,
    current_user: CurrentUser,
    service: LabelServiceDep,
) -> Label:
    changes = payload.model_dump(exclude_unset=True)

    return await service.update_label(
        label_id,
        changes,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.delete(
    "/labels/{label_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a label",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient workspace permissions"},
        404: {"description": "Label not found or access denied"},
        409: {"description": "Database conflict"},
    },
)
async def delete_label(
    label_id: LabelId,
    current_user: CurrentUser,
    service: LabelServiceDep,
) -> Response:
    await service.delete_label(
        label_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/tasks/{task_id}/labels",
    response_model=list[LabelResponse],
    summary="List labels assigned to a task",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Task not found or access denied"},
    },
)
async def list_task_labels(
    task_id: TaskId,
    current_user: CurrentUser,
    service: LabelServiceDep,
) -> list[Label]:
    return await service.list_task_labels(
        task_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.post(
    "/tasks/{task_id}/labels/{label_id}",
    response_model=TaskLabelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a label to a task",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient workspace permissions"},
        404: {"description": "Task or label not found"},
        409: {"description": "Label is already assigned"},
        422: {"description": "Task and label belong to different projects"},
    },
)
async def assign_label(
    task_id: TaskId,
    label_id: LabelId,
    current_user: CurrentUser,
    service: LabelServiceDep,
) -> TaskLabel:
    return await service.assign_label(
        task_id,
        label_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.delete(
    "/tasks/{task_id}/labels/{label_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a label from a task",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient workspace permissions"},
        404: {"description": "Task, label, or assignment not found"},
        409: {"description": "Project is archived"},
        422: {"description": "Task and label belong to different projects"},
    },
)
async def unassign_label(
    task_id: TaskId,
    label_id: LabelId,
    current_user: CurrentUser,
    service: LabelServiceDep,
) -> Response:
    await service.unassign_label(
        task_id,
        label_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
