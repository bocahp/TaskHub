from collections.abc import Awaitable, Mapping
from typing import cast
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.constants.messages import (
    DATABASE_CONFLICT,
    LABEL_ALREADY_ASSIGNED,
    LABEL_ALREADY_EXISTS,
    LABEL_MODIFICATION_FORBIDDEN,
    LABEL_NOT_FOUND,
    PROJECT_ARCHIVED,
    PROJECT_NOT_FOUND,
    TASK_LABEL_NOT_FOUND,
    TASK_LABEL_PROJECT_MISMATCH,
    TASK_NOT_FOUND,
)
from app.core.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnprocessableEntityException,
)
from app.domain.enums import ProjectStatus, UserRole, WorkspaceRole
from app.domain.pagination import PaginatedResult, PaginationParams
from app.models.label import Label
from app.models.project import Project
from app.models.task import Task
from app.models.task_label import TaskLabel
from app.models.workspace_member import WorkspaceMember
from app.repositories.sqlalchemy_label import SQLAlchemyLabelRepository
from app.services.task_cache import TaskCache


class SQLAlchemyLabelService:
    def __init__(
        self,
        repository: SQLAlchemyLabelRepository,
        cache: TaskCache | None = None,
    ) -> None:
        self.repository = repository
        self.cache = cache

    async def _invalidate_task_cache(self, project_id: UUID) -> None:
        if self.cache is not None:
            await self.cache.invalidate_project(project_id)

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

    async def _get_project_access_context(
        self,
        project_id: UUID,
        user_id: UUID,
    ) -> tuple[Project, WorkspaceMember | None]:
        context = await self.repository.get_project_access_context(
            project_id,
            user_id,
        )

        if context is None:
            raise NotFoundException(PROJECT_NOT_FOUND)

        return context

    async def _get_label_access_context(
        self,
        label_id: UUID,
        user_id: UUID,
    ) -> tuple[Label, Project, WorkspaceMember | None]:
        context = await self.repository.get_label_access_context(
            label_id,
            user_id,
        )

        if context is None:
            raise NotFoundException(LABEL_NOT_FOUND)

        return context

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
                raise ForbiddenException(LABEL_MODIFICATION_FORBIDDEN)

        if write and project.status != ProjectStatus.ACTIVE:
            raise ConflictException(PROJECT_ARCHIVED)

    async def create_label(
        self,
        *,
        project_id: UUID,
        current_user_id: UUID,
        current_user_role: UserRole,
        name: str,
        color: str,
    ) -> Label:
        async def operation() -> Label:
            project, membership = await self._get_project_access_context(
                project_id,
                current_user_id,
            )

            self._authorize_project_access(
                project,
                membership,
                current_user_role,
                write=True,
            )

            existing_label = await self.repository.get_by_project_and_name(
                project_id,
                name,
            )

            if existing_label is not None:
                raise ConflictException(LABEL_ALREADY_EXISTS)

            return await self.repository.create_label(
                project_id=project_id,
                name=name,
                color=color,
            )

        return await self._write(operation())

    async def list_labels(
        self,
        project_id: UUID,
        *,
        pagination: PaginationParams,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> PaginatedResult[Label]:
        project, membership = await self._get_project_access_context(
            project_id,
            current_user_id,
        )

        self._authorize_project_access(
            project,
            membership,
            current_user_role,
        )

        return await self.repository.paginate_by_project(
            project_id,
            pagination=pagination,
        )

    async def update_label(
        self,
        label_id: UUID,
        changes: Mapping[str, object],
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> Label:
        async def operation() -> Label:
            label, project, membership = await self._get_label_access_context(
                label_id,
                current_user_id,
            )

            self._authorize_project_access(
                project,
                membership,
                current_user_role,
                write=True,
                not_found_message=LABEL_NOT_FOUND,
            )

            if "name" in changes:
                name = cast(str, changes["name"])

                existing_label = await self.repository.get_by_project_and_name(
                    label.project_id,
                    name,
                )

                if existing_label is not None and existing_label.id != label.id:
                    raise ConflictException(LABEL_ALREADY_EXISTS)

                label.name = name

            if "color" in changes:
                label.color = cast(str, changes["color"])

            return await self.repository.update(label)

        return await self._write(operation())

    async def delete_label(
        self,
        label_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> None:
        async def operation() -> UUID:
            label, project, membership = await self._get_label_access_context(
                label_id,
                current_user_id,
            )

            self._authorize_project_access(
                project,
                membership,
                current_user_role,
                write=True,
                not_found_message=LABEL_NOT_FOUND,
            )

            project_id = label.project_id

            await self.repository.delete(label)

            return project_id

        project_id = await self._write(operation())

        await self._invalidate_task_cache(project_id)

    async def list_task_labels(
        self,
        task_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> list[Label]:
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

        return await self.repository.list_by_task(task.id)

    async def assign_label(
        self,
        task_id: UUID,
        label_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> TaskLabel:
        async def operation() -> tuple[TaskLabel, UUID]:
            task, task_project, task_membership = await self._get_task_access_context(
                task_id,
                current_user_id,
            )

            self._authorize_project_access(
                task_project,
                task_membership,
                current_user_role,
                write=True,
                not_found_message=TASK_NOT_FOUND,
            )

            (
                label,
                label_project,
                label_membership,
            ) = await self._get_label_access_context(
                label_id,
                current_user_id,
            )

            self._authorize_project_access(
                label_project,
                label_membership,
                current_user_role,
                write=True,
                not_found_message=LABEL_NOT_FOUND,
            )

            if task.project_id != label.project_id:
                raise UnprocessableEntityException(
                    TASK_LABEL_PROJECT_MISMATCH,
                )

            existing_task_label = await self.repository.get_task_label(
                task.id,
                label.id,
            )

            if existing_task_label is not None:
                raise ConflictException(LABEL_ALREADY_ASSIGNED)

            task_label = await self.repository.create_task_label(
                task.id,
                label.id,
            )

            return task_label, task.project_id

        task_label, project_id = await self._write(operation())

        await self._invalidate_task_cache(project_id)

        return task_label

    async def unassign_label(
        self,
        task_id: UUID,
        label_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> None:
        async def operation() -> UUID:
            task, task_project, task_membership = await self._get_task_access_context(
                task_id,
                current_user_id,
            )

            self._authorize_project_access(
                task_project,
                task_membership,
                current_user_role,
                write=True,
                not_found_message=TASK_NOT_FOUND,
            )

            (
                label,
                label_project,
                label_membership,
            ) = await self._get_label_access_context(
                label_id,
                current_user_id,
            )

            self._authorize_project_access(
                label_project,
                label_membership,
                current_user_role,
                write=True,
                not_found_message=LABEL_NOT_FOUND,
            )

            if task.project_id != label.project_id:
                raise UnprocessableEntityException(
                    TASK_LABEL_PROJECT_MISMATCH,
                )

            task_label = await self.repository.get_task_label(
                task.id,
                label.id,
            )

            if task_label is None:
                raise NotFoundException(TASK_LABEL_NOT_FOUND)

            await self.repository.delete_task_label(task_label)

            return task.project_id

        project_id = await self._write(operation())

        await self._invalidate_task_cache(project_id)
