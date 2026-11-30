
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from app.core.security import get_current_user
from app.db.supabase import supabase
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from app.services.review_service import create_review_schedules
import traceback
from app.services.coin_service import grant_coins

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/quizzes",
    tags=["Quizzes"]
)
def record_attendance(user_id: str):
    # 한국 시간 기준 오늘 날짜
    today = datetime.now(
        ZoneInfo("Asia/Seoul")
    ).date().isoformat()

    # 출석 기록 저장
    supabase.table("attendance").upsert(
        {
            "user_id": user_id,
            "attendance_date": today
        },
        on_conflict="user_id,attendance_date",
        ignore_duplicates=True
    ).execute()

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
        "- 진행 중인 문제가 있다면 해당 문제를 반환합니다.\n"
        "- 진행 중인 문제와 다른 유형을 요청하면 409 오류를 반환합니다.\n"
        "- 객관식 문제는 선택지를 함께 반환합니다.\n"
        "- 정답과 해설은 반환하지 않습니다."
    )
)
def get_next_quiz(
    type: Literal["ox", "multiple_choice"] = Query(
        default="ox",
        description="조회할 퀴즈 유형 (ox: OX 퀴즈, multiple_choice: 객관식 퀴즈)"
    ),
    user=Depends(get_current_user)
):
    user_id = str(user.id)

    try:
        # 1. DB에서 퀴즈 한 개 조회
        response = supabase.rpc(
            "get_next_quiz",
            {
                "p_user_id": user_id,
                "p_type": type
            }
        ).execute()

        result = response.data
        status = result["status"]

        # 2. 잘못된 퀴즈 유형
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
            "quiz": result["quiz"]
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception("퀴즈 조회 중 오류 발생")
        raise HTTPException(
            status_code=500,
            detail="퀴즈 조회 중 오류가 발생했습니다."
        )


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
        "- 하루 최초 일반 퀴즈 정답 시 출석 처리 및 5코인을 추가 지급합니다.\n"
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

        
        # 5. 오답이면 진행 상태 유지
        if not is_correct:
            return {
                "quiz_id": quiz_id,
                "is_correct": False,
                "status": "in_progress",
                "explanation": quiz["retry_hint"],
                "message": "해설을 확인하고 다시 풀어보세요."
            }

        # 6. 최초 정답 시간 저장
        first_correct_at = datetime.now(timezone.utc)

        # 7. 정답이면 완료 상태로 변경
        update_response = (
            supabase.table("user_quiz_progress")
            .update({
                "status": "completed",
                "first_correct_at": first_correct_at.isoformat()
            })
            .eq("user_id", user_id)
            .eq("quiz_id", quiz_id)
            .eq("status", "in_progress")
            .execute()
        )

        if not update_response.data:
            raise HTTPException(
                status_code=409,
                detail="퀴즈 진행 상태가 변경되었습니다."
            )

        # 8. 당일 출석 기록
        record_attendance(user_id)

        # 9. 복습 일정 생성
        create_review_schedules(
            user_id=user_id,
            quiz_id=quiz_id,
            first_correct_at=first_correct_at
        )

        # 10. 퀴즈 정답 보상
        quiz_reward = grant_coins(
            user_id=user_id,
            reason="quiz_correct",
            reference_id=str(quiz_id)
        )

        # 11. 출석 보상
        attendance_date = first_correct_at.astimezone(
            ZoneInfo("Asia/Seoul")
        ).date().isoformat()

        attendance_reward = grant_coins(
            user_id=user_id,
            reason="attendance",
            reference_id=attendance_date
        )

       # 12. 정답 결과 반환
        return {
            "quiz_id": quiz_id,
            "is_correct": True,
            "status": "completed",
            "correct_answer": correct_answer,
            "explanation": quiz["explanation"],
            "earned_coins": quiz_reward + attendance_reward,
            "quiz_reward": quiz_reward,
            "attendance_reward": attendance_reward,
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