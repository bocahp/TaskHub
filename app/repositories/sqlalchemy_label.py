from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.pagination import PaginatedResult, PaginationParams
from app.models.label import Label
from app.models.project import Project
from app.models.task import Task
from app.models.task_label import TaskLabel
from app.models.workspace_member import WorkspaceMember
from app.repositories.base import BaseRepository


class SQLAlchemyLabelRepository(BaseRepository[Label]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Label)

    async def get_project_access_context(
        self,
        project_id: UUID,
        user_id: UUID,
    ) -> tuple[Project, WorkspaceMember | None] | None:
        statement = (
            select(Project, WorkspaceMember)
            .outerjoin(
                WorkspaceMember,
                (WorkspaceMember.workspace_id == Project.workspace_id)
                & (WorkspaceMember.user_id == user_id),
            )
            .where(Project.id == project_id)
        )

        result = await self.session.execute(statement)
        row = result.one_or_none()

        if row is None:
            return None

        project, membership = row

        return project, membership

    async def get_label_access_context(
        self,
        label_id: UUID,
        user_id: UUID,
    ) -> tuple[Label, Project, WorkspaceMember | None] | None:
        statement = (
            select(Label, Project, WorkspaceMember)
            .join(Project, Project.id == Label.project_id)
            .outerjoin(
                WorkspaceMember,
                (WorkspaceMember.workspace_id == Project.workspace_id)
                & (WorkspaceMember.user_id == user_id),
            )
            .where(Label.id == label_id)
        )

        result = await self.session.execute(statement)
        row = result.one_or_none()

        if row is None:
            return None

        label, project, membership = row

        return label, project, membership

    async def get_task_access_context(
        self,
        task_id: UUID,
        user_id: UUID,
    ) -> tuple[Task, Project, WorkspaceMember | None] | None:
        statement = (
            select(Task, Project, WorkspaceMember)
            .join(Project, Project.id == Task.project_id)
            .outerjoin(
                WorkspaceMember,
                (WorkspaceMember.workspace_id == Project.workspace_id)
                & (WorkspaceMember.user_id == user_id),
            )
            .where(Task.id == task_id)
        )

        result = await self.session.execute(statement)
        row = result.one_or_none()

        if row is None:
            return None

        task, project, membership = row

        return task, project, membership

    async def get_by_project_and_name(
        self,
        project_id: UUID,
        name: str,
    ) -> Label | None:
        statement = select(Label).where(
            Label.project_id == project_id,
            Label.name == name,
        )

        result = await self.session.scalars(statement)

        return result.one_or_none()

    async def paginate_by_project(
        self,
        project_id: UUID,
        *,
        pagination: PaginationParams,
    ) -> PaginatedResult[Label]:
        return await self.paginate(
            pagination=pagination,
            order_by=(Label.name.asc(), Label.id.asc()),
            filters=(Label.project_id == project_id,),
        )

    async def create_label(
        self,
        *,
        project_id: UUID,
        name: str,
        color: str,
    ) -> Label:
        return await self.create(
            {
                "project_id": project_id,
                "name": name,
                "color": color,
            }
        )

    async def get_task_label(
        self,
        task_id: UUID,
        label_id: UUID,
    ) -> TaskLabel | None:
        return await self.session.get(
            TaskLabel,
            {
                "task_id": task_id,
                "label_id": label_id,
            },
        )

    async def list_by_task(self, task_id: UUID) -> list[Label]:
        statement = (
            select(Label)
            .join(TaskLabel, TaskLabel.label_id == Label.id)
            .where(TaskLabel.task_id == task_id)
            .order_by(Label.name.asc(), Label.id.asc())
        )

        result = await self.session.scalars(statement)

        return list(result.all())

    async def create_task_label(
        self,
        task_id: UUID,
        label_id: UUID,
    ) -> TaskLabel:
        task_label = TaskLabel(
            task_id=task_id,
            label_id=label_id,
        )

        self.session.add(task_label)
        await self.session.flush()

        return task_label

    async def delete_task_label(
        self,
        task_label: TaskLabel,
    ) -> None:
        await self.session.delete(task_label)
        await self.session.flush()
