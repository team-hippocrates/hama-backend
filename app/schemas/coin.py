from pydantic import BaseModel


class CoinBalanceResponse(BaseModel):
    balance: int