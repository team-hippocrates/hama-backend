import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.shop import StickerListResponse

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/shop",
    tags=["Shop"]
)


@router.get(
    "/stickers",
    response_model=StickerListResponse,
    summary="스티커 목록 조회",
    description=(
        "상점에서 판매 중인 스티커 목록을 조회합니다.\n\n"
        "- 로그인한 사용자만 조회할 수 있습니다.\n"
        "- 판매 중인 스티커만 반환합니다.\n"
        "- 스티커 이름, 가격, 이미지 URL을 반환합니다.\n"
        "- is_owned를 통해 사용자의 스티커 보유 여부를 반환합니다."
    )
)
def get_stickers(user=Depends(get_current_user)):
    try:
        user_id = str(user.id)

        # 판매 중인 스티커 조회
        sticker_response = (
            supabase.table("shop_items")
            .select("id, name, price, image_url")
            .eq("is_active", True)
            .order("id")
            .execute()
        )

        # 사용자가 보유한 스티커 조회
        owned_response = (
            supabase.table("user_items")
            .select("item_id")
            .eq("user_id", user_id)
            .execute()
        )

        owned_ids = {
            item["item_id"]
            for item in owned_response.data
        }

        stickers = []

        for item in sticker_response.data:
            stickers.append({
                "id": item["id"],
                "name": item["name"],
                "price": item["price"],
                "image_url": item["image_url"],
                "is_owned": item["id"] in owned_ids
            })

        return {
            "total": len(stickers),
            "stickers": stickers
        }

    except Exception:
        logger.exception("스티커 목록 조회 중 오류 발생")

        raise HTTPException(
            status_code=500,
            detail="스티커 목록 조회에 실패했습니다."
        )