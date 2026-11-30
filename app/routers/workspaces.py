from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.constants.database import (
    DEFAULT_PAGE,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
)
from app.dependencies.auth import CurrentUser
from app.dependencies.workspace import WorkspaceServiceDep
from app.models.user import User
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.pagination import PaginatedResponse
from app.schemas.workspace import (
    WorkspaceCreate,
    WorkspaceMemberCreate,
    WorkspaceMemberResponse,
    WorkspaceMemberRoleUpdate,
    WorkspaceResponse,
    WorkspaceUpdate,
)

router = APIRouter(
    prefix="/api/v1/workspaces",
    tags=["Workspaces"],
)


def _to_workspace_member_response(
    membership: WorkspaceMember,
    user: User,
) -> WorkspaceMemberResponse:
    return WorkspaceMemberResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
    )


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a workspace",
    responses={
        401: {"description": "Authentication required"},
        409: {"description": "Database conflict"},
    },
)
async def create_workspace(
    payload: WorkspaceCreate,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> Workspace:
    return await service.create_workspace(
        name=payload.name,
        owner_id=current_user.id,
    )


@router.get(
    "",
    response_model=PaginatedResponse[WorkspaceResponse],
    summary="List the current user's workspaces",
    responses={
        401: {"description": "Authentication required"},
    },
)
async def list_workspaces(
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
    page: Annotated[int, Query(ge=1)] = DEFAULT_PAGE,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> PaginatedResponse[WorkspaceResponse]:
    result = await service.list_workspaces(
        current_user.id,
        page=page,
        limit=limit,
    )

    return PaginatedResponse[WorkspaceResponse](
        items=[
            WorkspaceResponse.model_validate(workspace) for workspace in result.items
        ],
        total=result.total,
        page=result.page,
        limit=result.limit,
    )


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Get workspace details",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Workspace not found or access denied"},
    },
)
async def get_workspace(
    workspace_id: UUID,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> Workspace:
    return await service.get_workspace(
        workspace_id,
        current_user.id,
    )


@router.patch(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    summary="Update workspace details",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the workspace owner can update it"},
        404: {"description": "Workspace not found or access denied"},
        409: {"description": "Database conflict"},
    },
)
async def update_workspace(
    workspace_id: UUID,
    payload: WorkspaceUpdate,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> Workspace:
    return await service.update_workspace(
        workspace_id,
        current_user.id,
        name=payload.name,
    )


@router.delete(
    "/{workspace_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a workspace",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the workspace owner can delete it"},
        404: {"description": "Workspace not found or access denied"},
        409: {"description": "Database conflict"},
    },
)
async def delete_workspace(
    workspace_id: UUID,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> Response:
    await service.delete_workspace(
        workspace_id,
        current_user.id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{workspace_id}/members",
    response_model=PaginatedResponse[WorkspaceMemberResponse],
    summary="List workspace members",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Workspace not found or access denied"},
    },
)
async def list_workspace_members(
    workspace_id: UUID,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
    page: Annotated[int, Query(ge=1)] = DEFAULT_PAGE,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> PaginatedResponse[WorkspaceMemberResponse]:
    result = await service.list_members(
        workspace_id,
        current_user.id,
        page=page,
        limit=limit,
    )

    return PaginatedResponse[WorkspaceMemberResponse](
        items=[
            _to_workspace_member_response(membership, user)
            for membership, user in result.items
        ],
        total=result.total,
        page=result.page,
        limit=result.limit,
    )


@router.post(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a member to the workspace",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the workspace owner can add members"},
        404: {"description": "Workspace or user not found"},
        409: {"description": "User is already a member or database conflict"},
    },
)
async def add_workspace_member(
    workspace_id: UUID,
    payload: WorkspaceMemberCreate,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> WorkspaceMemberResponse:
    membership, user = await service.add_member(
        workspace_id,
        current_user.id,
        email=str(payload.email),
        role=payload.role,
    )

    return _to_workspace_member_response(membership, user)


@router.patch(
    "/{workspace_id}/members/{user_id}",
    response_model=WorkspaceMemberResponse,
    summary="Update a workspace member's role",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the workspace owner can update member roles"},
        404: {"description": "Workspace or member not found"},
        409: {"description": "Workspace owner is protected or database conflict"},
    },
)
async def update_workspace_member_role(
    workspace_id: UUID,
    user_id: UUID,
    payload: WorkspaceMemberRoleUpdate,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> WorkspaceMemberResponse:
    membership, user = await service.update_member_role(
        workspace_id,
        current_user.id,
        user_id,
        role=payload.role,
    )

    return _to_workspace_member_response(membership, user)


@router.delete(
    "/{workspace_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a member from the workspace",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Only the workspace owner can remove members"},
        404: {"description": "Workspace or member not found"},
        409: {"description": "Workspace owner is protected or database conflict"},
    },
)
async def remove_workspace_member(
    workspace_id: UUID,
    user_id: UUID,
    current_user: CurrentUser,
    service: WorkspaceServiceDep,
) -> Response:
    await service.remove_member(
        workspace_id,
        current_user.id,
        user_id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)
