from typing import overload


@overload
def normalize_email(value: str) -> str: ...


@overload
def normalize_email(value: object) -> object: ...


def normalize_email(value: object) -> object:
    if isinstance(value, str):
        return value.strip().lower()

    return value
