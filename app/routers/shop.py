import logging

from fastapi import APIRouter, Depends, HTTPException, Path

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.shop import (
    StickerListResponse,
    StickerPurchaseResponse
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/shop",
    tags=["Shop"]
)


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
        user_id = str(user.id)

        # 판매 중인 스티커 목록 조회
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

        # 보유한 스티커 ID를 집합으로 저장
        owned_ids = {
            item["item_id"]
            for item in owned_response.data
        }

        stickers = []

        # 각 스티커의 보유 여부 확인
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

    try:
        # 인증된 사용자의 ID 가져오기
        user_id = str(user.id)

        # Supabase 스티커 구매 RPC 함수 호출
        response = supabase.rpc(
            "purchase_sticker",
            {
                "p_user_id": user_id,
                "p_item_id": item_id
            }
        ).execute()

        # RPC 함수 실행 결과
        result = response.data

        # 응답 데이터 검증
        if not isinstance(result, dict):
            raise HTTPException(
                status_code=500,
                detail="스티커 구매 결과를 확인할 수 없습니다."
            )

        # RPC 처리 상태 확인
        status = result.get("status")

        # 존재하지 않는 상품
        if status == "item_not_found":
            raise HTTPException(
                status_code=404,
                detail="존재하지 않는 스티커입니다."
            )

        # 판매 중지된 상품
        if status == "inactive_item":
            raise HTTPException(
                status_code=409,
                detail="현재 판매 중인 스티커가 아닙니다."
            )

        # 이미 보유한 상품
        if status == "already_owned":
            raise HTTPException(
                status_code=409,
                detail="이미 보유한 스티커입니다."
            )

        # 코인 잔액 부족
        if status == "insufficient_balance":
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "코인 잔액이 부족합니다.",
                    "balance": result["balance"],
                    "required_coins": result["required_coins"]
                }
            )

        # 예상하지 못한 처리 결과
        if status != "success":
            raise HTTPException(
                status_code=500,
                detail="스티커 구매에 실패했습니다."
            )

        # 구매 성공 응답 반환
        return {
            "item_id": result["item_id"],
            "name": result["name"],
            "spent_coins": result["spent_coins"],
            "balance": result["balance"],
            "is_owned": result["is_owned"],
            "message": result["message"]
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception("스티커 구매 실패")

        raise HTTPException(
            status_code=500,
            detail="스티커 구매 중 오류가 발생했습니다."
        )