from collections.abc import Awaitable, Mapping
from datetime import datetime
from typing import cast
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.constants.messages import (
    ACCOUNT_INACTIVE,
    DATABASE_CONFLICT,
    PROJECT_ARCHIVED,
    PROJECT_NOT_FOUND,
    TASK_ASSIGNEE_NOT_MEMBER,
    TASK_MODIFICATION_FORBIDDEN,
    TASK_NOT_FOUND,
    USER_NOT_FOUND,
)
from app.core.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    UnprocessableEntityException,
)
from app.domain.enums import (
    ProjectStatus,
    TaskPriority,
    TaskStatus,
    UserRole,
    WorkspaceRole,
)
from app.domain.pagination import PaginatedResult, PaginationParams
from app.models.project import Project
from app.models.task import Task
from app.models.workspace_member import WorkspaceMember
from app.repositories.sqlalchemy_task import SQLAlchemyTaskRepository
from app.schemas.task import TaskListResponse, TaskResponse
from app.schemas.task_query import TaskListQuery
from app.services.task_cache import TaskCache


class SQLAlchemyTaskService:
    def __init__(
        self,
        repository: SQLAlchemyTaskRepository,
        cache: TaskCache | None = None,
    ) -> None:
        self.repository = repository
        self.cache = cache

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

    async def _invalidate_task_cache(self, project_id: UUID) -> None:
        if self.cache is not None:
            await self.cache.invalidate_project(project_id)

    async def _require_active_user(self, user_id: UUID) -> None:
        user = await self.repository.get_user(user_id)

        if user is None:
            raise NotFoundException(USER_NOT_FOUND)

        if not user.is_active:
            raise ConflictException(ACCOUNT_INACTIVE)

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
                raise ForbiddenException(TASK_MODIFICATION_FORBIDDEN)

        if write and project.status != ProjectStatus.ACTIVE:
            raise ConflictException(PROJECT_ARCHIVED)

    async def _validate_assignee(
        self,
        project_id: UUID,
        assignee_id: UUID,
    ) -> None:
        await self._require_active_user(assignee_id)

        membership = await self.repository.get_workspace_membership(
            project_id,
            assignee_id,
        )

        if membership is None:
            raise UnprocessableEntityException(TASK_ASSIGNEE_NOT_MEMBER)

    async def create_task(
        self,
        *,
        project_id: UUID,
        current_user_id: UUID,
        current_user_role: UserRole,
        title: str,
        description: str | None = None,
        priority: TaskPriority = TaskPriority.MEDIUM,
        assignee_id: UUID | None = None,
        due_date: datetime | None = None,
    ) -> Task:
        async def operation() -> Task:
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

            if assignee_id is not None:
                await self._validate_assignee(project_id, assignee_id)

            return await self.repository.create_task(
                project_id=project_id,
                created_by=current_user_id,
                title=title,
                description=description,
                status=TaskStatus.TODO,
                priority=priority,
                assignee_id=assignee_id,
                due_date=due_date,
            )

        task = await self._write(operation())

        await self._invalidate_task_cache(project_id)

        return task

    async def get_task(
        self,
        task_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> Task:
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

        return task

    async def get_assignee_notification_details(
        self,
        user_id: UUID,
    ) -> tuple[str, str] | None:
        user = await self.repository.get_user(user_id)

        if user is None or not user.is_active:
            return None

        return user.email, user.full_name

    async def list_tasks(
        self,
        project_id: UUID,
        *,
        pagination: PaginationParams,
        current_user_id: UUID,
        current_user_role: UserRole,
        task_query: TaskListQuery | None = None,
    ) -> PaginatedResult[Task]:
        # Always authorize before accessing Redis.
        project, membership = await self._get_project_access_context(
            project_id,
            current_user_id,
        )

        self._authorize_project_access(
            project,
            membership,
            current_user_role,
        )

        filters = task_query or TaskListQuery()

        # Every parameter affecting the result must be part of the cache identity.
        cache_identity = {
            "user_id": str(current_user_id),
            "user_role": current_user_role.value,
            "query": filters.model_dump(mode="json"),
            "page": pagination.page,
            "limit": pagination.limit,
        }

        generation: str | None = None

        # Try Redis cache first.
        if self.cache is not None:
            cached_payload, generation = await self.cache.get(
                project_id,
                cache_identity,
            )

            if cached_payload is not None:
                try:
                    cached_result = TaskListResponse.model_validate(
                        cached_payload,
                    )

                    return PaginatedResult(
                        items=[
                            Task(**item.model_dump()) for item in cached_result.items
                        ],
                        total=cached_result.total,
                        page=cached_result.page,
                        limit=cached_result.limit,
                    )

                except ValidationError, TypeError, ValueError:
                    # Invalid cache data must not break API requests.
                    pass

        # Cache miss or Redis unavailable: query PostgreSQL.
        result = await self.repository.paginate_by_project(
            project_id,
            pagination=pagination,
            statuses=filters.statuses,
            priorities=filters.priorities,
            assignee_ids=filters.assignee_ids,
            search=filters.search,
            due_date_from=filters.due_date_from,
            due_date_to=filters.due_date_to,
            label_id=filters.label_id,
            sort_by=filters.sort_by,
            sort_order=filters.sort_order,
        )

        # Cache the serialized response.
        if self.cache is not None:
            cache_payload = TaskListResponse(
                items=[TaskResponse.model_validate(task) for task in result.items],
                total=result.total,
                page=result.page,
                limit=result.limit,
            ).model_dump(mode="json")

            await self.cache.set(
                project_id,
                cache_identity,
                generation,
                cache_payload,
            )

        return result

    async def update_task(
        self,
        task_id: UUID,
        changes: Mapping[str, object],
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> Task:
        task, _ = await self.update_task_with_assignee_change(
            task_id,
            changes,
            current_user_id=current_user_id,
            current_user_role=current_user_role,
        )
        return task

    async def update_task_with_assignee_change(
        self,
        task_id: UUID,
        changes: Mapping[str, object],
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> tuple[Task, UUID | None]:
        async def operation() -> tuple[Task, UUID | None]:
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

            previous_assignee_id = task.assignee_id

            if "assignee_id" in changes:
                assignee_id = cast(UUID | None, changes["assignee_id"])

                if assignee_id is not None:
                    await self._validate_assignee(
                        task.project_id,
                        assignee_id,
                    )

                task.assignee_id = assignee_id

            if "title" in changes:
                task.title = cast(str, changes["title"])

            if "description" in changes:
                task.description = cast(
                    str | None,
                    changes["description"],
                )

            if "status" in changes:
                task.status = cast(TaskStatus, changes["status"])

            if "priority" in changes:
                task.priority = cast(TaskPriority, changes["priority"])

            if "due_date" in changes:
                task.due_date = cast(
                    datetime | None,
                    changes["due_date"],
                )

            updated_task = await self.repository.update(task)

            return updated_task, previous_assignee_id

        task, previous_assignee_id = await self._write(operation())

        await self._invalidate_task_cache(task.project_id)

        return task, previous_assignee_id

    async def delete_task(
        self,
        task_id: UUID,
        *,
        current_user_id: UUID,
        current_user_role: UserRole,
    ) -> None:
        async def operation() -> UUID:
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

            project_id = task.project_id

            await self.repository.delete(task)

            return project_id

        project_id = await self._write(operation())

        await self._invalidate_task_cache(project_id)
