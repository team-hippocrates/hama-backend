
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.quiz import QuizDifficulty
from pydantic import BaseModel, Field
from app.services.attendance_service import record_quiz_attempt
from app.services.quiz_presentation import shuffle_quiz_options

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/quizzes",
    tags=["Quizzes"]
)


@router.get(
    "/next",
    summary="다음 퀴즈 문제 조회",
    description=(
        "사용자가 풀 다음 퀴즈 문제를 조회합니다.\n\n"
        "- 로그인한 사용자만 조회할 수 있습니다.\n"
        "- ox 또는 multiple_choice 유형을 선택할 수 있습니다.\n"
        "- 문제 유형의 기본값은 ox입니다.\n"
        "- 검증이 완료된 문제만 새롭게 제공합니다.\n"
        "- 이미 완료한 문제는 출제하지 않습니다.\n"
        "- 새 문제는 유형, 난이도(easy, medium, hard), 분야 ID 조건을 모두 적용해 고릅니다.\n"
        "- 진행 중인 문제가 있다면 해당 문제를 반환합니다.\n"
        "- 진행 중인 문제와 유형이 다르거나, 분야를 지정한 요청의 조건과 일치하지 않으면 409 오류를 반환합니다.\n"
        "- 객관식 문제는 선택지를 함께 반환합니다.\n"
        "- 정답과 해설은 반환하지 않습니다."
    )
)
def get_next_quiz(
    type: Literal["ox", "multiple_choice"] = Query(
        default="ox",
        description="조회할 퀴즈 유형 (ox: OX 퀴즈, multiple_choice: 객관식 퀴즈)"
    ),
    difficulty: QuizDifficulty | None = Query(default=None, description="새 문제의 난이도"),
    category_id: int | None = Query(default=None, ge=1, le=9223372036854775807, description="새 문제의 분야 ID"),
    user=Depends(get_current_user)
):
    user_id = str(user.id)

    try:
        # 1. DB에서 퀴즈 한 개 조회
        params = {
            "p_user_id": user_id,
            "p_type": type,
            "p_difficulty": difficulty,
        }
        if category_id is not None:
            # Older clients may still have the retired general-knowledge ID.
            params["p_category_id"] = 9 if category_id == 5 else category_id
        response = supabase.rpc("get_next_quiz_filtered", params).execute()

        result = response.data
        status = result["status"]

        # 2. 잘못된 퀴즈 유형 또는 난이도
        if status == "invalid_difficulty":
            raise HTTPException(status_code=422, detail="지원하지 않는 난이도입니다.")

        if status == "invalid_type":
            raise HTTPException(
                status_code=422,
                detail="지원하지 않는 퀴즈 유형입니다."
            )

        # 3. 진행 중인 퀴즈 정보가 없는 경우
        if status == "active_not_found":
            raise HTTPException(
                status_code=409,
                detail="진행 중인 퀴즈 정보를 찾을 수 없습니다."
            )

        # 4. 진행 중인 퀴즈와 요청 유형이 다른 경우
        if status == "type_conflict":
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "진행 중인 퀴즈를 먼저 완료해 주세요.",
                    "active_quiz_id": result["active_quiz_id"],
                    "active_quiz_type": result["active_quiz_type"]
                }
            )

        if status == "selection_conflict":
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "진행 중인 퀴즈를 먼저 완료해 주세요.",
                    "active_quiz_id": result["active_quiz_id"],
                    "active_quiz_type": result["active_quiz_type"],
                    "active_category_id": result["active_category_id"],
                    "active_difficulty": result["active_difficulty"],
                },
            )

        # 5. 풀 수 있는 퀴즈가 없는 경우
        if status == "not_found":
            raise HTTPException(
                status_code=404,
                detail="풀 수 있는 퀴즈가 없습니다."
            )

        # 6. 예상하지 못한 RPC 응답
        if status != "success":
            raise HTTPException(
                status_code=500,
                detail="퀴즈 조회 중 오류가 발생했습니다."
            )

        # 7. 기존 응답 형식 유지
        return {
            "quiz": shuffle_quiz_options(result["quiz"])
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception("퀴즈 조회 중 오류 발생")
        raise HTTPException(
            status_code=500,
            detail="퀴즈 조회 중 오류가 발생했습니다."
        )


@router.get("/categories", summary="퀴즈 분야 목록 조회")
def get_quiz_categories():
    try:
        categories = supabase.table("quiz_categories").select("id, name").order("id").execute()
        return {"categories": categories.data}
    except Exception:
        logger.exception("퀴즈 분야 조회 중 오류 발생")
        raise HTTPException(status_code=500, detail="퀴즈 분야 조회에 실패했습니다.")


@router.get(
    "/active",
    summary="진행 중인 퀴즈 조회",
    description="현재 사용자의 진행 중인 문제를 반환합니다. 진행 중인 문제가 없으면 quiz는 null입니다."
)
def get_active_quiz(user=Depends(get_current_user)):
    try:
        result = supabase.rpc("get_active_quiz", {"p_user_id": str(user.id)}).execute().data
        return {**result, "quiz": shuffle_quiz_options(result["quiz"])}
    except Exception:
        logger.exception("진행 중인 퀴즈 조회 중 오류 발생")
        raise HTTPException(status_code=500, detail="진행 중인 퀴즈 조회에 실패했습니다.")


@router.get(
    "/incorrect",
    summary="오답 노트 조회",
    description=(
        "문제마다 가장 최근 오답을 반환합니다. 이후 정답을 맞힌 문제도 포함합니다. "
        "다음 미완료 복습 일정이 없으면 review_day와 next_review_date는 null입니다."
    )
)
def get_incorrect_quizzes(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user=Depends(get_current_user)
):
    try:
        return supabase.rpc(
            "get_incorrect_quizzes",
            {"p_user_id": str(user.id), "p_limit": limit, "p_offset": offset}
        ).execute().data
    except Exception:
        logger.exception("오답 노트 조회 중 오류 발생")
        raise HTTPException(status_code=500, detail="오답 노트를 조회하지 못했습니다.")


# 정답 제출 요청 데이터
class QuizSubmitRequest(BaseModel):
    answer: str = Field(
        description="사용자가 선택한 답안 (O, X 또는 A, B, C, D)"
    )

@router.post(
    "/{quiz_id}/submit",
    summary="퀴즈 답안 제출 및 채점",
    description=(
        "사용자가 제출한 퀴즈 답안을 채점하고 결과를 반환합니다.\n\n"
        "- 로그인한 사용자만 답안을 제출할 수 있습니다.\n"
        "- OX 퀴즈는 O 또는 X를 제출합니다.\n"
        "- 객관식 퀴즈는 A, B, C, D 중 하나를 제출합니다.\n"
        "- 오답일 경우 정답을 공개하지 않고 힌트를 제공합니다.\n"
        "- 오답일 경우 동일한 문제에 다시 도전해야 합니다.\n"
        "- 정답일 경우 정답과 해설을 반환합니다.\n"
        "- 정답일 경우 퀴즈 상태를 completed로 변경합니다.\n"
        "- 정답 시 1코인을 지급합니다.\n"
        "- 하루 최초 일반 퀴즈 정답 시 출석 처리 및 2코인을 추가 지급합니다.\n"
        "- 7일 연속 출석 달성 시 5코인을 추가 지급합니다.\n"
        "- 30일 연속 출석 달성 시 10코인을 추가 지급합니다.\n"
        "- 동일한 출석 보상은 중복 지급하지 않습니다.\n"
        "- 최초 정답일을 기준으로 복습 일정을 생성합니다.\n"
        "- 이미 완료한 문제는 다시 제출할 수 없습니다."
    )
)
def submit_quiz(
    quiz_id: int,
    request: QuizSubmitRequest,
    user=Depends(get_current_user)
):
    user_id = str(user.id)

    try:
        # 1. 퀴즈 조회
        quiz_response = (
            supabase.table("quizzes")
            .select("id, type, correct_answer, explanation, retry_hint")
            .eq("id", quiz_id)
            .execute()
        )

        quizzes = quiz_response.data or []

        if not quizzes:
            raise HTTPException(
                status_code=404,
                detail="존재하지 않는 퀴즈입니다."
            )

        quiz = quizzes[0]

        # 2. 현재 사용자의 해당 퀴즈 진행 기록 조회
        progress_response = (
            supabase.table("user_quiz_progress")
            .select("status")
            .eq("user_id", user_id)
            .eq("quiz_id", quiz_id)
            .execute()
        )

        progress_list = progress_response.data or []

        if not progress_list:
            raise HTTPException(
                status_code=409,
                detail="먼저 퀴즈를 조회해 주세요."
            )

        if progress_list[0]["status"] == "completed":
            raise HTTPException(
                status_code=409,
                detail="이미 완료한 퀴즈입니다."
            )

        if progress_list[0]["status"] != "in_progress":
            raise HTTPException(
                status_code=409,
                detail="진행 중인 퀴즈가 아닙니다."
            )

        # 3. 답안 형식 검증
        answer = request.answer.strip().upper()

        if quiz["type"] == "ox":
            allowed_answers = {"O", "X"}
        elif quiz["type"] == "multiple_choice":
            allowed_answers = {"A", "B", "C", "D"}
        else:
            raise HTTPException(
                status_code=400,
                detail="지원하지 않는 퀴즈 유형입니다."
            )

        if answer not in allowed_answers:
            raise HTTPException(
                status_code=422,
                detail="올바른 답안을 입력해 주세요."
            )

        # 4. 정답 확인
        correct_answer = quiz["correct_answer"].strip().upper()
        is_correct = answer == correct_answer


        # 5. 답안을 기록하고 정답이면 완료 처리와 보상을 함께 저장
        rewards = record_quiz_attempt(user_id, quiz_id, answer, is_correct)
        if rewards is None:
            raise HTTPException(
                status_code=409,
                detail="퀴즈 진행 상태가 변경되었습니다."
            )

        if not is_correct:
            return {
                "quiz_id": quiz_id,
                "is_correct": False,
                "status": "in_progress",
                "explanation": quiz["retry_hint"],
                "message": "해설을 확인하고 다시 풀어보세요."
            }

        earned_coins = (
            rewards["quiz_reward"]
            + rewards["attendance_reward"]
            + rewards["streak_reward"]
        )

        return {
            "quiz_id": quiz_id,
            "is_correct": True,
            "status": "completed",
            "correct_answer": correct_answer,
            "explanation": quiz["explanation"],
            "earned_coins": earned_coins,
            **rewards,
            "message": "정답입니다!"
        }


    except HTTPException:
        raise

    except Exception:
        logger.exception("퀴즈 정답 제출 중 오류 발생")
        raise HTTPException(
            status_code=500,
            detail="퀴즈 정답 제출 중 오류가 발생했습니다."
        )



# 퀴즈 유형 조회
@router.get(
    "/types",
    summary="지원하는 문제 유형 목록 조회",
    description=(
        "서비스에서 지원하는 퀴즈 문제 유형 목록을 조회합니다.\n\n"
        "- 로그인하지 않아도 조회할 수 있습니다.\n"
        "- ox: OX 퀴즈\n"
        "- multiple_choice: 객관식 퀴즈\n"
        "- 각 문제 유형의 식별값과 이름을 반환합니다."
    )
)
def get_quiz_types():
    return {
        "types": [
            {
                "type": "ox",
                "name": "OX 퀴즈"
            },
            {
                "type": "multiple_choice",
                "name": "객관식 퀴즈"
            }
        ]
    }