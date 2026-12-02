from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.label import (
    LabelCreate,
    LabelUpdate,
)


def test_label_create_accepts_valid_data() -> None:
    payload = LabelCreate(
        name="Bug",
        color="#FF0000",
    )

    assert payload.name == "Bug"
    assert payload.color == "#FF0000"


def test_label_create_strips_name_whitespace() -> None:
    payload = LabelCreate(
        name="  Bug  ",
        color="#FF0000",
    )

    assert payload.name == "Bug"


@pytest.mark.parametrize(
    "name",
    [
        "",
        " ",
        "A" * 51,
    ],
)
def test_label_create_rejects_invalid_name(name: str) -> None:
    with pytest.raises(ValidationError):
        LabelCreate(
            name=name,
            color="#FF0000",
        )


@pytest.mark.parametrize(
    "color",
    [
        "red",
        "#123",
        "#1234567",
        "123456",
        "#GGGGGG",
    ],
)
def test_label_create_rejects_invalid_color(color: str) -> None:
    with pytest.raises(ValidationError):
        LabelCreate(
            name="Bug",
            color=color,
        )


def test_label_update_accepts_name_only() -> None:
    payload = LabelUpdate(name="Feature")

    assert payload.name == "Feature"
    assert payload.model_fields_set == {"name"}


def test_label_update_accepts_color_only() -> None:
    payload = LabelUpdate(color="#00FF00")

    assert payload.color == "#00FF00"
    assert payload.model_fields_set == {"color"}


def test_label_update_rejects_empty_payload() -> None:
    with pytest.raises(ValidationError):
        LabelUpdate()


@pytest.mark.parametrize(
    "payload",
    [
        {"name": None},
        {"color": None},
        {"name": ""},
        {"color": "red"},
        {"name": "A" * 51},
    ],
)
def test_label_update_rejects_invalid_data(
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        LabelUpdate.model_validate(payload)


def test_label_response_fields_are_defined() -> None:
    from app.schemas.label import LabelResponse

    response = LabelResponse(
        id=uuid4(),
        project_id=uuid4(),
        name="Bug",
        color="#FF0000",
    )

    assert response.name == "Bug"
    assert response.color == "#FF0000"
