from typing import Literal
from app.db.supabase import supabase


def grant_coins(
    user_id: str,
    reason: Literal[
        "quiz_correct",
        "attendance",
        "review_correct"
    ],
    reference_id: str
) -> int:

    response = supabase.rpc(
        "grant_coins",
        {
            "p_user_id": user_id,
            "p_reason": reason,
            "p_reference_id": str(reference_id)
        }
    ).execute()

    return int(response.data)