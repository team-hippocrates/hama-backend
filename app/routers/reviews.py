import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path

from app.core.security import get_current_user
from app.db.supabase import supabase
from app.schemas.review import (
    ReviewDueResponse,
    ReviewSubmitRequest,
    ReviewSubmitResponse
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/reviews",
    tags=["Reviews"]
)


@router.get(
    "/due",
    response_model=ReviewDueResponse,
    summary="복습 대상 퀴즈 조회",
    description=(
        "현재 로그인한 사용자가 복습해야 하는 퀴즈 목록을 조회합니다.\n\n"
        "- 로그인한 사용자만 조회할 수 있습니다.\n"
        "- 한국 시간(Asia/Seoul)을 기준으로 복습 일정을 확인합니다.\n"
        "- 최초 정답일 기준 0일, 3일, 7일, 14일, 30일에 복습합니다.\n"
        "- 오늘 복습해야 하는 문제와 이전에 완료하지 못한 문제를 반환합니다.\n"
        "- 이미 복습을 완료한 일정은 제외합니다.\n"
        "- 객관식 문제는 선택지를 함께 반환합니다.\n"
        "- 정답과 해설은 반환하지 않습니다.\n"
        "- 복습할 문제가 없다면 빈 목록을 반환합니다."
    )
)
def get_due_reviews(user=Depends(get_current_user)):
    user_id = str(user.id)

    today = datetime.now(
        ZoneInfo("Asia/Seoul")
    ).date().isoformat()

    try:
        # 1. 오늘까지 예정된 미완료 복습 일정 조회
        response = (
            supabase.table("review_schedules")
            .select("id, quiz_id, review_day, due_date")
            .eq("user_id", user_id)
            .lte("due_date", today)
            .is_("completed_at", "null")
            .order("due_date")
            .order("id")
            .execute()
        )

        schedules = response.data or []
        reviews = []

        # 2. 복습 일정에 해당하는 퀴즈 조회
        for schedule in schedules:
            quiz_response = (
                supabase.table("quizzes")
                .select("id, category_id, type, question")
                .eq("id", schedule["quiz_id"])
                .execute()
            )

            quizzes = quiz_response.data or []

            if not quizzes:
                continue

            quiz = quizzes[0]
            quiz["options"] = []

            # 3. 객관식 퀴즈라면 보기 조회
            if quiz["type"] == "multiple_choice":
                options_response = (
                    supabase.table("quiz_options")
                    .select("option_key, content")
                    .eq("quiz_id", quiz["id"])
                    .order("option_key")
                    .execute()
                )

                quiz["options"] = options_response.data or []

            # 4. 복습 목록에 추가
            reviews.append({
                "review_id": schedule["id"],
                "review_day": schedule["review_day"],
                "due_date": schedule["due_date"],
                "quiz": quiz
            })

        # 5. 복습 목록 반환
        return {
            "total": len(reviews),
            "reviews": reviews
        }

    except Exception:
        logger.exception("복습 대상 조회 중 오류 발생")

        raise HTTPException(
            status_code=500,
            detail="복습 대상 조회 중 오류가 발생했습니다."
        )

    
@router.post(
    "/{review_id}/submit",
    response_model=ReviewSubmitResponse,
    response_model_exclude_none=True,
    summary="복습 답안 제출 및 채점",
    description=(
        "사용자가 제출한 복습 퀴즈 답안을 채점하고 결과를 반환합니다.\n\n"
        "- 로그인한 사용자만 답안을 제출할 수 있습니다.\n"
        "- 자신의 복습 일정에 대해서만 답안을 제출할 수 있습니다.\n"
        "- OX 퀴즈는 O 또는 X를 제출합니다.\n"
        "- 객관식 퀴즈는 A, B, C, D 중 하나를 제출합니다.\n"
        "- 제출한 답안과 정오답 여부를 복습 기록에 저장합니다.\n"
        "- 오답일 경우 정답을 공개하지 않고 힌트를 제공합니다.\n"
        "- 오답일 경우 동일한 문제에 다시 도전해야 합니다.\n"
        "- 정답일 경우 정답과 해설을 반환합니다.\n"
        "- 정답일 경우 해당 복습 일정을 완료 처리합니다.\n"
        "- 복습 정답 보상은 같은 복습 단계에 1코인씩 한 번만 지급합니다.\n"
        "- 오답 후 정답을 맞히면 한국 시간 기준으로 복습 일정을 초기화합니다.\n"
        "- 초기화를 시작한 정답으로 0일차 복습을 완료합니다.\n"
        "- 이미 완료한 복습 일정은 다시 제출할 수 없습니다."
    )
)

def submit_review(
    request: ReviewSubmitRequest,
    review_id: int = Path(
        ...,
        description="답안을 제출할 복습 일정의 고유 ID"
    ),
    user=Depends(get_current_user)
):
    user_id = str(user.id)
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()

    try:
        # 1. 사용자의 복습 일정 조회
        schedule_response = (
            supabase.table("review_schedules")
            .select("quiz_id, due_date, completed_at")
            .eq("id", review_id)
            .eq("user_id", user_id)
            .execute()
        )

        schedules = schedule_response.data or []

        if not schedules:
            raise HTTPException(
                status_code=404,
                detail="복습 일정을 찾을 수 없습니다."
            )

        schedule = schedules[0]
        quiz_id = schedule["quiz_id"]

        if schedule["completed_at"] is not None:
            raise HTTPException(status_code=409, detail="이미 완료한 복습입니다.")
        if schedule["due_date"] > today:
            raise HTTPException(status_code=409, detail="아직 복습 예정일이 아닙니다.")

        # 2. 퀴즈 정보 조회
        quiz_response = (
            supabase.table("quizzes")
            .select(
                "id, type, correct_answer, "
                "explanation, retry_hint"
            )
            .eq("id", quiz_id)
            .execute()
        )

        quizzes = quiz_response.data or []

        if not quizzes:
            raise HTTPException(
                status_code=404,
                detail="퀴즈를 찾을 수 없습니다."
            )

        quiz = quizzes[0]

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

        # 4. 정답 여부 확인
        correct_answer = quiz["correct_answer"].strip().upper()
        is_correct = answer == correct_answer

        # 5. 제출 기록, 일정 갱신 및 보상을 한 트랜잭션에서 처리
        result = supabase.rpc(
            "record_review_attempt",
            {
                "p_user_id": user_id,
                "p_review_id": review_id,
                "p_answer": answer,
                "p_is_correct": is_correct,
            }
        ).execute().data

        status = result["status"]
        if status == "not_found":
            raise HTTPException(status_code=404, detail="복습 일정을 찾을 수 없습니다.")
        if status == "completed":
            raise HTTPException(status_code=409, detail="이미 완료한 복습입니다.")
        if status == "not_due":
            raise HTTPException(status_code=409, detail="아직 복습 예정일이 아닙니다.")
        if status != "recorded":
            raise RuntimeError(f"Unexpected review attempt status: {status}")

        # 6. 오답이면 재도전 힌트 반환
        if not is_correct:
            return {
                "review_id": review_id,
                "quiz_id": quiz_id,
                "is_correct": False,
                "status": "in_progress",
                "explanation": quiz["retry_hint"],
                "message": "해설을 확인하고 다시 풀어보세요."
            }

        # 7. 정답 결과 반환
        return {
            "review_id": review_id,
            "quiz_id": quiz_id,
            "is_correct": True,
            "status": "completed",
            "correct_answer": correct_answer,
            "explanation": quiz["explanation"],
            "earned_coins": result["earned_coins"],
            "message": "복습을 완료했습니다!"
        }

    

    except HTTPException:
        raise

    except Exception:
        logger.exception("복습 답안 제출 중 오류 발생")

        raise HTTPException(
            status_code=500,
            detail="복습 답안 제출 중 오류가 발생했습니다."
        )
