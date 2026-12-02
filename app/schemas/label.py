from typing import Self
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator, model_validator

from app.constants.database import LABEL_COLOR_MAX_LENGTH, LABEL_NAME_MAX_LENGTH
from app.schemas.base import BaseSchema

LABEL_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class LabelCreate(BaseSchema):
    name: str = Field(
        min_length=1,
        max_length=LABEL_NAME_MAX_LENGTH,
    )
    color: str = Field(
        min_length=LABEL_COLOR_MAX_LENGTH,
        max_length=LABEL_COLOR_MAX_LENGTH,
        pattern=LABEL_COLOR_PATTERN,
    )


class LabelUpdate(BaseSchema):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=LABEL_NAME_MAX_LENGTH,
    )
    color: str | None = Field(
        default=None,
        min_length=LABEL_COLOR_MAX_LENGTH,
        max_length=LABEL_COLOR_MAX_LENGTH,
        pattern=LABEL_COLOR_PATTERN,
    )

    @field_validator("name", "color", mode="before")
    @classmethod
    def reject_null_for_required_fields(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be null")

        return value

    @model_validator(mode="after")
    def validate_not_empty(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")

        return self


class LabelResponse(BaseSchema):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    color: str


class LabelListResponse(BaseSchema):
    model_config = ConfigDict(from_attributes=True)

    items: list[LabelResponse]
    total: int
    page: int
    limit: int


class TaskLabelResponse(BaseSchema):
    model_config = ConfigDict(from_attributes=True)

    task_id: UUID
    label_id: UUID
