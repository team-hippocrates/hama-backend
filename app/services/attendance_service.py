from app.db.supabase import supabase


def complete_quiz(user_id: str, quiz_id: int) -> dict[str, int] | None:
    response = supabase.rpc(
        "complete_quiz",
        {"p_user_id": user_id, "p_quiz_id": quiz_id}
    ).execute()
    return response.data
