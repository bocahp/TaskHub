from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.constants.task import (
    TASK_DUE_DATE_RANGE_INVALID,
    TASK_DUE_DATE_TIMEZONE_REQUIRED,
    TASK_SEARCH_MAX_LENGTH,
)
from app.domain.enums import SortOrder, TaskPriority, TaskSortField, TaskStatus


class TaskListQuery(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        populate_by_name=True,
    )

    search: str | None = Field(
        default=None,
        max_length=TASK_SEARCH_MAX_LENGTH,
    )

    statuses: list[TaskStatus] | None = Field(
        default=None,
        alias="status",
    )

    priorities: list[TaskPriority] | None = Field(
        default=None,
        alias="priority",
    )

    assignee_ids: list[UUID] | None = Field(
        default=None,
        alias="assignee_id",
    )

    due_date_from: datetime | None = None
    due_date_to: datetime | None = None

    label_id: UUID | None = None

    sort_by: TaskSortField = TaskSortField.CREATED_AT
    sort_order: SortOrder = SortOrder.DESC

    @field_validator("search")
    @classmethod
    def normalize_search(cls, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = value.strip()

        return normalized or None

    @field_validator("due_date_from", "due_date_to")
    @classmethod
    def validate_datetime_timezone(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError(TASK_DUE_DATE_TIMEZONE_REQUIRED)

        return value

    @model_validator(mode="after")
    def validate_due_date_range(self) -> TaskListQuery:
        if (
            self.due_date_from is not None
            and self.due_date_to is not None
            and self.due_date_from > self.due_date_to
        ):
            raise ValueError(TASK_DUE_DATE_RANGE_INVALID)

        return self
