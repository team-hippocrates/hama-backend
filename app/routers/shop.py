import logging

from fastapi import APIRouter, Depends, HTTPException, Path

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.shop import (
    CustomizationItemListResponse,
    ItemPurchaseResponse,
    StickerListResponse,
    StickerPurchaseResponse
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/shop",
    tags=["Shop"]
)


def _list_items(user_id: str, item_type: str) -> list[dict]:
    items = (
        supabase.table("shop_items")
        .select("id, name, price, image_url, equip_slot")
        .eq("is_active", True)
        .eq("item_type", item_type)
        .order("id")
        .execute().data
    )
    owned = (
        supabase.table("user_items")
        .select("item_id")
        .eq("user_id", user_id)
        .execute().data
    )
    owned_ids = {item["item_id"] for item in owned}
    return [{**item, "is_owned": item["id"] in owned_ids} for item in items]


@router.get("/items", response_model=CustomizationItemListResponse, summary="하마 꾸미기 상품 조회")
def get_customization_items(user=Depends(get_current_user)):
    try:
        items = _list_items(str(user.id), "customization")
        return {"total": len(items), "items": items}
    except Exception:
        logger.exception("꾸미기 상품 목록 조회 실패")
        raise HTTPException(status_code=500, detail="꾸미기 상품 목록을 조회하지 못했습니다.")


# 스티커 목록 조회 API
@router.get(
    "/stickers",
    response_model=StickerListResponse,
    summary="스티커 목록 조회",
    description=(
        "현재 판매 중인 스티커 목록을 조회합니다.\n\n"
        "- 사용자 인증이 필요합니다.\n"
        "- 판매 중인 상품만 조회합니다.\n"
        "- 스티커 이름, 가격, 이미지 URL을 반환합니다.\n"
        "- 사용자의 스티커 보유 여부를 함께 반환합니다."
    )
)
def get_stickers(user=Depends(get_current_user)):

    try:
        stickers = _list_items(str(user.id), "sticker")
        return {"total": len(stickers), "stickers": stickers}

    except Exception:
        logger.exception("스티커 목록 조회 실패")

        raise HTTPException(
            status_code=500,
            detail="스티커 목록을 조회하지 못했습니다."
        )


# 스티커 구매 API
@router.post(
    "/stickers/{item_id}/purchase",
    response_model=StickerPurchaseResponse,
    summary="스티커 구매",
    description=(
        "보유한 코인을 사용하여 스티커를 구매합니다.\n\n"
        "- 사용자 인증이 필요합니다.\n"
        "- 판매 중인 스티커만 구매할 수 있습니다.\n"
        "- 이미 보유한 스티커는 구매할 수 없습니다.\n"
        "- 코인 잔액이 부족하면 구매할 수 없습니다.\n"
        "- 코인 차감, 거래 내역 저장, 스티커 지급을 "
        "하나의 트랜잭션으로 처리합니다.\n"
        "- 구매 성공 시 남은 코인 잔액을 반환합니다."
    ),
    responses={
        401: {"description": "사용자 인증 실패"},
        404: {"description": "존재하지 않는 상품"},
        409: {
            "description": "판매 중지, 중복 구매 또는 코인 잔액 부족"
        },
        500: {"description": "서버 내부 오류"}
    }
)
def purchase_sticker(
    item_id: int = Path(
        ...,
        ge=1,
        le=9223372036854775807,
        description="구매할 스티커의 고유 ID"
    ),
    user=Depends(get_current_user)
):

    return _purchase_item(str(user.id), item_id, sticker=True)


@router.post(
    "/items/{item_id}/purchase",
    response_model=ItemPurchaseResponse,
    summary="하마 꾸미기 상품 구매",
    responses={404: {"description": "상품 없음"}, 409: {"description": "판매 중지, 이미 보유 또는 잔액 부족"}}
)
def purchase_customization_item(
    item_id: int = Path(..., ge=1, le=9223372036854775807),
    user=Depends(get_current_user)
):
    return _purchase_item(str(user.id), item_id, sticker=False)


def _purchase_item(user_id: str, item_id: int, *, sticker: bool):
    label = "스티커" if sticker else "꾸미기 상품"
    params = {"p_user_id": user_id, "p_item_id": item_id}
    if not sticker:
        params["p_item_type"] = "customization"

    try:
        rpc = "purchase_sticker" if sticker else "purchase_shop_item"
        result = supabase.rpc(rpc, params).execute().data
    except Exception:
        logger.exception("%s 구매 실패", label)
        raise HTTPException(status_code=500, detail=f"{label} 구매 중 오류가 발생했습니다.")

    if not isinstance(result, dict):
        raise HTTPException(status_code=500, detail=f"{label} 구매 결과를 확인할 수 없습니다.")

    status = result.get("status")
    if status == "item_not_found":
        raise HTTPException(status_code=404, detail=f"존재하지 않는 {label}입니다.")
    if status == "inactive_item":
        raise HTTPException(status_code=409, detail=f"현재 판매 중인 {label}{'가' if sticker else '이'} 아닙니다.")
    if status == "already_owned":
        raise HTTPException(status_code=409, detail=f"이미 보유한 {label}입니다.")
    if status == "insufficient_balance":
        raise HTTPException(
            status_code=409,
            detail={
                "message": "코인 잔액이 부족합니다.",
                "balance": result["balance"],
                "required_coins": result["required_coins"]
            }
        )
    if status != "success":
        raise HTTPException(status_code=500, detail=f"{label} 구매에 실패했습니다.")

    return result
