import logging
from fastapi import FastAPI, HTTPException, Depends
from app.db.supabase import supabase
from app.core.security import get_current_user
from app.routers.quizzes import router as quizzes_router
from app.routers.attendance import router as attendance_router
from app.routers import (
    reviews,
    coins,
    shop,
    users
)
from fastapi.middleware.cors import CORSMiddleware

logger = logging.getLogger(__name__)

app = FastAPI(
    title="똑똑하마 API",
    swagger_ui_parameters={
        "persistAuthorization": True
    }
)

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "https://smart-hama.vercel.app"
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(quizzes_router)
app.include_router(attendance_router)
app.include_router(reviews.router)
app.include_router(coins.router)
app.include_router(shop.router)
app.include_router(users.router)


@app.get("/")
def root():
    return {"message": "똑똑하마 API 서버 실행 성공!"}


@app.get("/api/v1/db-test")
def db_test():
    try:
        response = (
            supabase.table("quiz_categories")
            .select("id, name")
            .limit(1)
            .execute()
        )

        return {
            "status": "success",
            "message": "Supabase 연결 성공!",
            "data": response.data
        }

    except Exception:
        logger.exception("Supabase DB 조회 중 오류 발생")

        raise HTTPException(
            status_code=503,
            detail="Supabase 연결 실패"
        )

@app.get("/api/v1/users/me")    
def get_my_profile(user=Depends(get_current_user)):
    response = (
        supabase.table("profiles")
        .select("id, name, nickname, birth_date, created_at")
        .eq("id", str(user.id))
        .single()
        .execute()
    )

    return {
        "id": str(user.id),
        "email": user.email,
        "profile": response.data
    }
