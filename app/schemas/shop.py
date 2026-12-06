from pydantic import BaseModel, Field

from app.schemas.item import EquipSlot


class StickerResponse(BaseModel):
    id: int
    name: str
    price: int
    image_url: str
    is_owned: bool


class StickerListResponse(BaseModel):
    total: int
    stickers: list[StickerResponse]

# 스티커 구매 응답
class ItemPurchaseResponse(BaseModel):
    item_id: int = Field(description="구매한 상품의 고유 ID")
    name: str = Field(description="구매한 상품의 이름")
    spent_coins: int = Field(description="구매에 사용한 코인 개수")
    balance: int = Field(description="구매 후 남은 코인 잔액")
    is_owned: bool = Field(description="상품 보유 여부")
    message: str = Field(description="구매 결과 메시지")


class StickerPurchaseResponse(ItemPurchaseResponse):
    pass


class CustomizationItemResponse(StickerResponse):
    equip_slot: EquipSlot


class CustomizationItemListResponse(BaseModel):
    total: int
    items: list[CustomizationItemResponse]
