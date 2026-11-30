from typing import Annotated

from pydantic import BeforeValidator, EmailStr

from app.core.normalization import normalize_email

NormalizedEmail = Annotated[
    EmailStr,
    BeforeValidator(normalize_email),
]
