from collections.abc import Awaitable, Mapping
from typing import cast
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.constants.messages import (
    COMMENT_MODIFICATION_FORBIDDEN,
    COMMENT_NOT_FOUND,
    COMMENT_PROJECT_ARCHIVED,
    DATABASE_CONFLICT,
    PROJECT_NOT_FOUND,
    TASK_NOT_FOUND,
)
from app.core.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.domain.enums import ProjectStatus, UserRole, WorkspaceRole
from app.domain.pagination import PaginatedResult, PaginationParams
from app.models.comment import Comment
from app.models.project import Project
from app.models.task import Task
from app.models.workspace_member import WorkspaceMember
from app.repositories.sqlalchemy_comment import SQLAlchemyCommentRepository


class SQLAlchemyCommentService:
    def __init__(self, repository: SQLAlchemyCommentRepository) -> None:
        self.repository = repository

    async def _write[ResultT](
        self,
        operation: Awaitable[ResultT],
    ) -> ResultT:
        try:
            result = await operation
            await self.repository.session.commit()
            return result
        except IntegrityError as exc:
            await self.repository.session.rollback()
            raise ConflictException(DATABASE_CONFLICT) from exc
        except Exception:
            await self.repository.session.rollback()
            raise

    async def _get_task_access_context(
        self,
        task_id: UUID,
        user_id: UUID,
    ) -> tuple[Task, Project, WorkspaceMember | None]:
        context = await self.repository.get_task_access_context(
            task_id,
            user_id,
        )

        if context is None:
            raise NotFoundException(TASK_NOT_FOUND)

        return context

    async def _get_comment_access_context(
        self,
        comment_id: UUID,
        user_id: UUID,
    ) -> tuple[Comment, Task, Project, WorkspaceMember | None]:
        context = await self.repository.get_comment_access_context(
            comment_id,
            user_id,
        )

        if context is None:
            raise NotFoundException(COMMENT_NOT_FOUND)

        return context

    @staticmethod
    def _authorize_project_access(
        project: Project,
        membership: WorkspaceMember | None,
        current_user_role: UserRole,
        *,
        write: bool = False,
        not_found_message: str = PROJECT_NOT_FOUND,
    ) -> None:
        if current_user_role != UserRole.ADMIN:
            if membership is None:
                raise NotFoundException(not_found_message)

            if write and membership.role not in (
                WorkspaceRole.OWNER,
                WorkspaceRole.EDITOR,
            ):
                raise ForbiddenException(COMMENT_MODIFICATION_FORBIDDEN)

        if write and project.status != ProjectStatus.ACTIVE:
            raise ConflictException(COMMENT_PROJECT_ARCHIVED)

    @staticmethod
    def _authorize_comment_modification(
        comment: Comment,
        membership: WorkspaceMember | None,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> None:
        if current_user_role == UserRole.ADMIN:
            return

        if membership is not None and membership.role == WorkspaceRole.OWNER:
            return

        if comment.author_id != current_user_id:
            raise ForbiddenException(COMMENT_MODIFICATION_FORBIDDEN)

    async def create_comment(
        self,
        task_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
        content: str,
    ) -> Comment:
        async def operation() -> Comment:
            task, project, membership = await self._get_task_access_context(
                task_id,
                current_user_id,
            )

            self._authorize_project_access(
                project,
                membership,
                current_user_role,
                write=True,
                not_found_message=TASK_NOT_FOUND,
            )

            return await self.repository.create_comment(
                task_id=task.id,
                author_id=current_user_id,
                content=content,
            )

        return await self._write(operation())

    async def list_comments(
        self,
        task_id: UUID,
        *,
        pagination: PaginationParams,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> PaginatedResult[Comment]:
        task, project, membership = await self._get_task_access_context(
            task_id,
            current_user_id,
        )

        self._authorize_project_access(
            project,
            membership,
            current_user_role,
            not_found_message=TASK_NOT_FOUND,
        )

        return await self.repository.paginate_by_task(
            task.id,
            pagination=pagination,
        )

    async def update_comment(
        self,
        comment_id: UUID,
        changes: Mapping[str, object],
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> Comment:
        async def operation() -> Comment:
            (
                comment,
                _,
                project,
                membership,
            ) = await self._get_comment_access_context(
                comment_id,
                current_user_id,
            )

            self._authorize_project_access(
                project,
                membership,
                current_user_role,
                write=True,
                not_found_message=COMMENT_NOT_FOUND,
            )

            self._authorize_comment_modification(
                comment,
                membership,
                current_user_id,
                current_user_role,
            )

            if "content" in changes:
                comment.content = cast(str, changes["content"])

            return await self.repository.update(comment)

        return await self._write(operation())

    async def delete_comment(
        self,
        comment_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> None:
        async def operation() -> None:
            (
                comment,
                _,
                project,
                membership,
            ) = await self._get_comment_access_context(
                comment_id,
                current_user_id,
            )

            self._authorize_project_access(
                project,
                membership,
                current_user_role,
                write=True,
                not_found_message=COMMENT_NOT_FOUND,
            )

            self._authorize_comment_modification(
                comment,
                membership,
                current_user_id,
                current_user_role,
            )

            await self.repository.delete(comment)

        await self._write(operation())
