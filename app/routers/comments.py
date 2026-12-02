from fastapi import APIRouter, Response, status

from app.dependencies.auth import CurrentUser
from app.dependencies.comment import CommentServiceDep
from app.dependencies.ids import CommentId, TaskId
from app.dependencies.pagination import PaginationDep
from app.domain.pagination import PaginatedResult
from app.models.comment import Comment
from app.schemas.comment import (
    CommentCreate,
    CommentListResponse,
    CommentResponse,
    CommentUpdate,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["Comments"],
)


@router.post(
    "/tasks/{task_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a comment on a task",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient workspace permissions"},
        404: {"description": "Task not found or access denied"},
        409: {"description": "Project is archived or database conflict"},
    },
)
async def create_comment(
    task_id: TaskId,
    payload: CommentCreate,
    current_user: CurrentUser,
    service: CommentServiceDep,
) -> Comment:
    return await service.create_comment(
        task_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
        content=payload.content,
    )


@router.get(
    "/tasks/{task_id}/comments",
    response_model=CommentListResponse,
    summary="List comments on a task",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Task not found or access denied"},
    },
)
async def list_comments(
    task_id: TaskId,
    current_user: CurrentUser,
    service: CommentServiceDep,
    pagination: PaginationDep,
) -> PaginatedResult[Comment]:
    return await service.list_comments(
        task_id,
        pagination=pagination,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.patch(
    "/comments/{comment_id}",
    response_model=CommentResponse,
    summary="Update a comment",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the author, workspace owner, or admin can update"},
        404: {"description": "Comment not found or access denied"},
        409: {"description": "Project is archived or database conflict"},
    },
)
async def update_comment(
    comment_id: CommentId,
    payload: CommentUpdate,
    current_user: CurrentUser,
    service: CommentServiceDep,
) -> Comment:
    return await service.update_comment(
        comment_id,
        payload.model_dump(),
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )


@router.delete(
    "/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a comment",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the author, workspace owner, or admin can delete"},
        404: {"description": "Comment not found or access denied"},
        409: {"description": "Project is archived or database conflict"},
    },
)
async def delete_comment(
    comment_id: CommentId,
    current_user: CurrentUser,
    service: CommentServiceDep,
) -> Response:
    await service.delete_comment(
        comment_id,
        current_user_id=current_user.id,
        current_user_role=current_user.role,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
