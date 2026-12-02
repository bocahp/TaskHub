from typing import Annotated

from fastapi import Depends

from app.dependencies.database import DbSession
from app.repositories.sqlalchemy_label import SQLAlchemyLabelRepository
from app.services.label import SQLAlchemyLabelService


def get_label_service(session: DbSession) -> SQLAlchemyLabelService:
    repository = SQLAlchemyLabelRepository(session)

    return SQLAlchemyLabelService(repository)


LabelServiceDep = Annotated[
    SQLAlchemyLabelService,
    Depends(get_label_service),
]
