from typing import Annotated

from fastapi import Depends

from app.core.config import settings
from app.dependencies.database import DbSession
from app.dependencies.redis import RedisDep
from app.repositories.sqlalchemy_label import SQLAlchemyLabelRepository
from app.services.label import SQLAlchemyLabelService
from app.services.task_cache import TaskCache


def get_label_service(
    session: DbSession,
    redis: RedisDep,
) -> SQLAlchemyLabelService:
    repository = SQLAlchemyLabelRepository(session)

    cache = TaskCache(
        redis,
        ttl_seconds=settings.redis_cache_ttl_seconds,
    )

    return SQLAlchemyLabelService(
        repository,
        cache=cache,
    )


LabelServiceDep = Annotated[
    SQLAlchemyLabelService,
    Depends(get_label_service),
]
