from app.db.supabase import supabase


def record_quiz_attempt(
    user_id: str, quiz_id: int, answer: str, is_correct: bool
) -> dict[str, int] | None:
    response = supabase.rpc(
        "record_quiz_attempt",
        {
            "p_user_id": user_id,
            "p_quiz_id": quiz_id,
            "p_answer": answer,
            "p_is_correct": is_correct
        }
    ).execute()
    return response.data
