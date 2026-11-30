from typing import Annotated

from pydantic import BeforeValidator, EmailStr


def normalize_email(value: object) -> object:
    if isinstance(value, str):
        return value.strip().lower()

    return value


NormalizedEmail = Annotated[
    EmailStr,
    BeforeValidator(normalize_email),
]
