import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.coin import (
    CoinBalanceResponse,
    CoinTransactionListResponse
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/coins",
    tags=["Coins"]
)


# 코인 잔액 조회
@router.get(
    "/balance",
    response_model=CoinBalanceResponse,
    summary="사용자 보유 코인 조회",
    description=(
        "현재 로그인한 사용자의 코인 잔액을 조회합니다.\n\n"
        "- 로그인한 사용자만 조회할 수 있습니다.\n"
        "- 현재 사용자의 코인 잔액을 반환합니다.\n"
        "- 코인 지갑이 생성되지 않은 경우 0을 반환합니다.\n"
        "- 일반 퀴즈 정답 시 1코인이 지급됩니다.\n"
        "- 하루 최초 출석 시 2코인이 추가 지급됩니다.\n"
        "- 7일 연속 출석 시 5코인, 30일 연속 출석 시 10코인이 추가 지급됩니다.\n"
        "- 복습 퀴즈 정답 시 1코인이 지급됩니다."
    )
)
def get_coin_balance(user=Depends(get_current_user)):
    user_id = str(user.id)

    try:
        # 사용자의 코인 지갑 조회
        response = (
            supabase.table("coin_wallets")
            .select("balance")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )

        wallets = response.data or []

        # 코인 지갑이 없다면 0 반환
        return {
            "balance": wallets[0]["balance"] if wallets else 0
        }

    except Exception:
        logger.exception("보유 코인 조회 중 오류 발생")

        raise HTTPException(
            status_code=500,
            detail="보유 코인 조회 중 오류가 발생했습니다."
        )


# 코인 거래 내역 조회
@router.get(
    "/transactions",
    response_model=CoinTransactionListResponse,
    summary="사용자 코인 거래 내역 조회",
    description=(
        "현재 로그인한 사용자의 코인 거래 내역을 조회합니다.\n\n"
        "- 로그인한 사용자만 조회할 수 있습니다.\n"
        "- 사용자 본인의 거래 내역만 반환합니다.\n"
        "- 코인 지급 및 사용 내역을 조회합니다.\n"
        "- 양수는 코인 지급, 음수는 코인 사용을 의미합니다.\n"
        "- 최신 거래 내역부터 반환합니다.\n"
        "- limit과 offset을 통해 페이지네이션을 지원합니다.\n"
        "- 전체 거래 내역 개수를 함께 반환합니다.\n"
        "- 거래 내역이 없다면 빈 목록을 반환합니다."
    )
)
def get_coin_transactions(
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="한 번에 조회할 거래 내역 개수"
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="건너뛸 거래 내역 개수"
    ),
    user=Depends(get_current_user)
):
    user_id = str(user.id)

    try:
        # 사용자의 코인 거래 내역 조회
        response = (
            supabase.table("coin_transactions")
            .select(
                "id, amount, reason, reference_id, created_at",
                count="exact"
            )
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .order("id", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )

        # 거래 내역 목록
        transactions = response.data or []

        # 전체 거래 내역 개수 및 조회 결과 반환
        return {
            "total": response.count or 0,
            "transactions": transactions
        }

    except Exception:
        logger.exception("코인 거래 내역 조회 중 오류 발생")

        raise HTTPException(
            status_code=500,
            detail="코인 거래 내역 조회 중 오류가 발생했습니다."
        )