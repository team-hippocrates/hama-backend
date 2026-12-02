import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.item import UserItemListResponse


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/users",
    tags=["Users"]
)


# 사용자 보유 아이템 조회 API
@router.get(
    "/me/items",
    response_model=UserItemListResponse,
    summary="사용자 보유 아이템 조회",
    description=(
        "사용자가 보유한 아이템 목록을 조회합니다.\n\n"
        "- 사용자 인증이 필요합니다.\n"
        "- 로그인한 사용자의 보유 아이템만 조회합니다.\n"
        "- 아이템 이름, 이미지 URL, 구매 일시를 반환합니다.\n"
        "- 최근 구매한 아이템부터 조회합니다.\n"
        "- 판매가 중지된 아이템도 보유 중이라면 조회합니다.\n"
        "- 보유한 아이템이 없으면 빈 목록을 반환합니다."
    ),
    responses={
        401: {"description": "사용자 인증 실패"},
        500: {"description": "서버 내부 오류"}
    }
)
def get_user_items(user=Depends(get_current_user)):

    try:
        # 인증된 사용자 ID 가져오기
        user_id = str(user.id)

        # 사용자 보유 아이템과 상품 정보 조회
        response = (
            supabase.table("user_items")
            .select(
                "item_id, purchased_at, "
                "shop_items(name, image_url)",
                count="exact"
            )
            .eq("user_id", user_id)
            .order("purchased_at", desc=True)
            .order("item_id", desc=True)
            .execute()
        )

        items = []

        # 응답 형식에 맞게 데이터 정리
        for item in response.data or []:

            shop_item = item["shop_items"]

            items.append({
                "item_id": item["item_id"],
                "name": shop_item["name"],
                "image_url": shop_item["image_url"],
                "purchased_at": item["purchased_at"]
            })

        # 보유 아이템 목록 반환
        return {
            "total": response.count or 0,
            "items": items
        }

    except Exception:
        logger.exception("사용자 보유 아이템 조회 실패")

        raise HTTPException(
            status_code=500,
            detail="보유 아이템을 조회하지 못했습니다."
        )