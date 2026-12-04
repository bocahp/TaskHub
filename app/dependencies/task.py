from typing import Annotated

from fastapi import Depends

from app.core.config import settings
from app.dependencies.database import DbSession
from app.dependencies.redis import RedisDep
from app.repositories.sqlalchemy_task import SQLAlchemyTaskRepository
from app.services.sqlalchemy_task import SQLAlchemyTaskService
from app.services.task_cache import TaskCache


def get_task_service(
    session: DbSession,
    redis: RedisDep,
) -> SQLAlchemyTaskService:
    repository = SQLAlchemyTaskRepository(session)
    cache = TaskCache(
        redis,
        ttl_seconds=settings.redis_cache_ttl_seconds,
    )

    return SQLAlchemyTaskService(
        repository,
        cache=cache,
    )


TaskServiceDep = Annotated[
    SQLAlchemyTaskService,
    Depends(get_task_service),
]
