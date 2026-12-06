import logging

from fastapi import APIRouter, Depends, HTTPException
from supabase_auth.errors import AuthApiError

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.item import (
    EquipItemRequest, EquipSlot, EquippedItemListResponse, EquippedItemResponse, UserItemListResponse
)
from app.schemas.notification import NotificationSettings, NotificationSettingsPatch
from app.schemas.profile import ProfileResponse, ProfileUpdateRequest


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/users",
    tags=["Users"]
)


@router.delete(
    "/me",
    status_code=204,
    summary="내 계정 탈퇴",
    description=(
        "로그인한 사용자의 계정과 개인별 학습, 출석, 코인, 보유·장착 아이템, "
        "알림 설정을 즉시 삭제합니다. 공용 퀴즈와 상점 상품은 유지됩니다. "
        "성공하면 클라이언트에서 저장된 로그인 세션을 지워야 합니다."
    )
)
def delete_my_account(user=Depends(get_current_user)):
    try:
        supabase.auth.admin.delete_user(str(user.id), should_soft_delete=False)
    except AuthApiError as error:
        if error.code != "user_not_found":
            logger.exception("회원 탈퇴 실패")
            raise HTTPException(status_code=500, detail="계정을 삭제하지 못했습니다.")
    except Exception:
        logger.exception("회원 탈퇴 실패")
        raise HTTPException(status_code=500, detail="계정을 삭제하지 못했습니다.")


@router.get(
    "/me/notifications",
    response_model=NotificationSettings,
    summary="내 알림 설정 조회",
    description="알림 설정을 반환합니다. 저장하지 않은 항목은 기본값을 반환하며 시간은 한국 시간입니다."
)
def get_notification_settings(user=Depends(get_current_user)):
    try:
        rows = (
            supabase.table("user_notification_settings").select("settings")
            .eq("user_id", str(user.id)).limit(1).execute().data
        )
        return rows[0]["settings"] if rows else {}
    except Exception:
        logger.exception("알림 설정 조회 실패")
        raise HTTPException(status_code=500, detail="알림 설정을 조회하지 못했습니다.")


@router.patch(
    "/me/notifications",
    response_model=NotificationSettings,
    summary="내 알림 설정 수정",
    description="보낸 항목만 저장합니다. 시간은 KST 기준 HH:MM 형식입니다."
)
def patch_notification_settings(request: NotificationSettingsPatch, user=Depends(get_current_user)):
    try:
        return supabase.rpc(
            "update_notification_settings",
            {"p_user_id": str(user.id), "p_changes": request.model_dump(exclude_unset=True)}
        ).execute().data
    except Exception:
        logger.exception("알림 설정 수정 실패")
        raise HTTPException(status_code=500, detail="알림 설정을 수정하지 못했습니다.")


@router.get(
    "/me/statistics",
    summary="내 퀴즈 학습 통계 조회",
    description=(
        "KST 기준 오늘, 월요일에 시작하는 이번 주, 누적 통계를 반환합니다. "
        "정답률은 재도전을 포함한 일반 퀴즈 제출 중 정답 제출 비율(%)입니다. "
        "문제 수는 같은 문제의 재도전을 한 문제로 계산합니다. "
        "제출 기록 저장을 시작한 시점부터 집계합니다."
    )
)
def get_my_statistics(user=Depends(get_current_user)):
    try:
        return supabase.rpc("get_quiz_statistics", {"p_user_id": str(user.id)}).execute().data
    except Exception:
        logger.exception("학습 통계 조회 실패")
        raise HTTPException(status_code=500, detail="학습 통계를 조회하지 못했습니다.")


@router.patch(
    "/me/profile",
    response_model=ProfileResponse,
    summary="내 프로필 수정",
    description="로그인한 사용자의 이름과 닉네임 중 요청에 포함된 항목을 수정합니다.",
    responses={404: {"description": "사용자 프로필을 찾을 수 없음"}}
)
def update_my_profile(request: ProfileUpdateRequest, user=Depends(get_current_user)):
    user_id = str(user.id)

    try:
        response = (
            supabase.table("profiles")
            .update(request.model_dump(exclude_unset=True))
            .eq("id", user_id)
            .select("id, name, nickname, birth_date, created_at")
            .execute()
        )
    except Exception:
        logger.exception("사용자 프로필 수정 실패")
        raise HTTPException(status_code=500, detail="프로필을 수정하지 못했습니다.")

    if not response.data:
        raise HTTPException(status_code=404, detail="사용자 프로필을 찾을 수 없습니다.")

    return {"id": user_id, "email": user.email, "profile": response.data[0]}


@router.get("/me/equipped-items", response_model=EquippedItemListResponse, summary="장착 아이템 조회")
def get_equipped_items(user=Depends(get_current_user)):
    try:
        rows = (
            supabase.table("user_equipped_items")
            .select("slot, item_id, shop_items(name, image_url)")
            .eq("user_id", str(user.id))
            .order("slot")
            .execute().data
        )
        items = [
            {"slot": row["slot"], "item_id": row["item_id"], **row["shop_items"]}
            for row in rows
        ]
        return {"total": len(items), "items": items}
    except Exception:
        logger.exception("장착 아이템 조회 실패")
        raise HTTPException(status_code=500, detail="장착 아이템을 조회하지 못했습니다.")


@router.put(
    "/me/equipped-items/{slot}", response_model=EquippedItemResponse, summary="아이템 장착",
    description="본인 보유 상품을 슬롯에 장착합니다. 이미 장착된 상품이 있으면 교체합니다."
)
def equip_item(slot: EquipSlot, request: EquipItemRequest, user=Depends(get_current_user)):
    try:
        result = supabase.rpc(
            "equip_shop_item",
            {"p_user_id": str(user.id), "p_slot": slot, "p_item_id": request.item_id}
        ).execute().data
    except Exception:
        logger.exception("장착 처리 실패")
        raise HTTPException(status_code=500, detail="아이템을 장착하지 못했습니다.")

    if result["status"] == "not_owned":
        raise HTTPException(status_code=404, detail="보유한 아이템을 찾을 수 없습니다.")
    if result["status"] == "slot_mismatch":
        raise HTTPException(status_code=409, detail="해당 슬롯에 장착할 수 없는 아이템입니다.")
    if result["status"] != "success":
        raise HTTPException(status_code=500, detail="아이템을 장착하지 못했습니다.")
    return result


@router.delete(
    "/me/equipped-items/{slot}", status_code=204, summary="아이템 장착 해제",
    description="슬롯을 비웁니다. 이미 비어 있는 슬롯도 204를 반환합니다."
)
def unequip_item(slot: EquipSlot, user=Depends(get_current_user)):
    try:
        (
            supabase.table("user_equipped_items").delete()
            .eq("user_id", str(user.id)).eq("slot", slot).execute()
        )
    except Exception:
        logger.exception("장착 해제 실패")
        raise HTTPException(status_code=500, detail="아이템 장착을 해제하지 못했습니다.")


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
                "shop_items(name, image_url, item_type, equip_slot)",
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
                "item_type": shop_item["item_type"],
                "equip_slot": shop_item["equip_slot"],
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
