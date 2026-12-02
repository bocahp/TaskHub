from typing import Annotated

from fastapi import Depends

from app.dependencies.database import DbSession
from app.repositories.sqlalchemy_comment import SQLAlchemyCommentRepository
from app.services.comment import SQLAlchemyCommentService


def get_comment_service(session: DbSession) -> SQLAlchemyCommentService:
    repository = SQLAlchemyCommentRepository(session)

    return SQLAlchemyCommentService(repository)


CommentServiceDep = Annotated[
    SQLAlchemyCommentService,
    Depends(get_comment_service),
]
