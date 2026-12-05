from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# 코인 잔액 조회 응답
class CoinBalanceResponse(BaseModel):
    balance: int = Field(
        description="현재 사용자가 보유한 코인 잔액"
    )


# 개별 코인 거래 내역
class CoinTransactionResponse(BaseModel):
    id: int = Field(
        description="코인 거래 내역의 고유 ID"
    )

    amount: int = Field(
        description="코인 변화량 (양수: 지급, 음수: 사용)"
    )

    reason: Literal[
        "quiz_correct",
        "attendance",
        "attendance_7_days",
        "attendance_30_days",
        "review_correct",
        "shop_purchase"
    ] = Field(
        description="코인 지급 또는 사용 사유"
    )

    reference_id: str = Field(
        description="거래와 관련된 데이터의 식별값"
    )

    created_at: datetime = Field(
        description="코인 거래 발생 시간"
    )


# 전체 코인 거래 내역 조회 응답
class CoinTransactionListResponse(BaseModel):
    total: int = Field(
        description="사용자의 전체 코인 거래 내역 개수"
    )

    transactions: list[CoinTransactionResponse] = Field(
        description="조회된 코인 거래 내역 목록"
    )