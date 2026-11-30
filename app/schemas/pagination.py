from pydantic import Field

from app.schemas.base import BaseSchema


class PaginatedResponse[ItemT](BaseSchema):
    items: list[ItemT]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    limit: int = Field(ge=1)
