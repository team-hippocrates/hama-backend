from datetime import date, datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None
    nickname: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)
    ] | None = None

    @model_validator(mode="after")
    def validate_updates(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("이름 또는 닉네임을 입력해 주세요.")

        for field in self.model_fields_set:
            value = getattr(self, field)
            if value is None or "\x00" in value:
                raise ValueError("이름과 닉네임은 유효한 문자열이어야 합니다.")

        return self


class ProfileDetails(BaseModel):
    id: str
    name: str | None
    nickname: str
    birth_date: date | None
    created_at: datetime


class ProfileResponse(BaseModel):
    id: str
    email: str | None
    profile: ProfileDetails
