from datetime import datetime

from pydantic import BaseModel, Field


# 사용자 보유 아이템 정보
class UserItemResponse(BaseModel):
    item_id: int = Field(
        description="보유 아이템의 고유 ID"
    )
    name: str = Field(
        description="아이템 이름"
    )
    image_url: str = Field(
        description="아이템 이미지 URL"
    )
    purchased_at: datetime = Field(
        description="아이템 구매 일시"
    )


# 사용자 보유 아이템 목록 응답
class UserItemListResponse(BaseModel):
    total: int = Field(
        description="사용자가 보유한 전체 아이템 개수"
    )
    items: list[UserItemResponse] = Field(
        description="사용자가 보유한 아이템 목록"
    )