from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints, model_validator


LocalTime = Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]


class NotificationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    push_enabled: StrictBool = False
    daily_quiz_enabled: StrictBool = False
    daily_quiz_time: LocalTime = "09:00"
    review_enabled: StrictBool = False
    attendance_enabled: StrictBool = False
    coin_enabled: StrictBool = False
    event_enabled: StrictBool = False
    quiet_hours_enabled: StrictBool = False
    quiet_hours_start: LocalTime = "22:00"
    quiet_hours_end: LocalTime = "08:00"


class NotificationSettingsPatch(NotificationSettings):
    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("수정할 알림 설정이 필요합니다.")
        return self
