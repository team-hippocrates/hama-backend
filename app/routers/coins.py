import logging

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.coin import CoinBalanceResponse


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/coins",
    tags=["Coins"]
)


@router.get("/balance", response_model=CoinBalanceResponse)
def get_coin_balance(user=Depends(get_current_user)):
    user_id = str(user.id)

    try:
        response = (
            supabase.table("coin_wallets")
            .select("balance")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )

        wallets = response.data or []

        return {
            "balance": wallets[0]["balance"] if wallets else 0
        }

    except Exception:
        logger.exception("보유 코인 조회 중 오류 발생")

        raise HTTPException(
            status_code=500,
            detail="보유 코인 조회 중 오류가 발생했습니다."
        )