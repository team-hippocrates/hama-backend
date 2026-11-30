from pydantic import BaseModel


class StickerResponse(BaseModel):
    id: int
    name: str
    price: int
    image_url: str
    is_owned: bool


class StickerListResponse(BaseModel):
    total: int
    stickers: list[StickerResponse]