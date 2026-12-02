from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.pagination import PaginatedResult, PaginationParams
from app.models.comment import Comment
from app.models.project import Project
from app.models.task import Task
from app.models.workspace_member import WorkspaceMember
from app.repositories.base import BaseRepository


class SQLAlchemyCommentRepository(BaseRepository[Comment]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Comment)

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

    async def get_comment_access_context(
        self,
        comment_id: UUID,
        user_id: UUID,
    ) -> (
        tuple[
            Comment,
            Task,
            Project,
            WorkspaceMember | None,
        ]
        | None
    ):
        statement = (
            select(Comment, Task, Project, WorkspaceMember)
            .join(Task, Task.id == Comment.task_id)
            .join(Project, Project.id == Task.project_id)
            .outerjoin(
                WorkspaceMember,
                (WorkspaceMember.workspace_id == Project.workspace_id)
                & (WorkspaceMember.user_id == user_id),
            )
            .where(Comment.id == comment_id)
        )

        result = await self.session.execute(statement)
        row = result.one_or_none()

        if row is None:
            return None

        comment, task, project, membership = row

        return comment, task, project, membership

    async def create_comment(
        self,
        *,
        task_id: UUID,
        author_id: UUID,
        content: str,
    ) -> Comment:
        return await self.create(
            {
                "task_id": task_id,
                "author_id": author_id,
                "content": content,
            }
        )

    async def paginate_by_task(
        self,
        task_id: UUID,
        *,
        pagination: PaginationParams,
    ) -> PaginatedResult[Comment]:
        return await self.paginate(
            pagination=pagination,
            order_by=(
                Comment.created_at.asc(),
                Comment.id.asc(),
            ),
            filters=(Comment.task_id == task_id,),
        )
