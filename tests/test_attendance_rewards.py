import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Client, MockTransport, Response
from postgrest import SyncPostgrestClient

from app.routers import quizzes
from app.schemas.coin import CoinTransactionResponse
from app.services import attendance_service


class AttendanceRewardsTest(unittest.TestCase):
    def setUp(self):
        self.status = "in_progress"
        self.rpc_result = {"quiz_reward": 1, "attendance_reward": 2, "streak_reward": 5}
        self.rpc_calls = []
        self.user_id = "00000000-0000-0000-0000-000000000001"
        transport = MockTransport(self.handle_database_request)
        client = Client(base_url="https://test.invalid", transport=transport)
        self.addCleanup(client.close)
        db = SyncPostgrestClient("https://test.invalid", http_client=client)

        for module in (quizzes, attendance_service):
            active = patch.object(module, "supabase", db)
            active.start()
            self.addCleanup(active.stop)

        app = FastAPI()
        app.include_router(quizzes.router)
        app.dependency_overrides[quizzes.get_current_user] = lambda: SimpleNamespace(id=self.user_id)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def handle_database_request(self, request):
        if request.url.path == "/quizzes":
            return Response(200, json=[{
                "id": 42, "type": "ox", "correct_answer": "O",
                "explanation": "설명", "retry_hint": "힌트"
            }])
        if request.url.path == "/user_quiz_progress":
            return Response(200, json=[{"status": self.status}])
        self.assertEqual(request.url.path, "/rpc/record_quiz_attempt")
        self.rpc_calls.append(json.loads(request.content))
        return Response(200, content=json.dumps(self.rpc_result))

    def submit(self, answer):
        return self.client.post("/api/v1/quizzes/42/submit", json={"answer": answer})

    def test_correct_answer_returns_reward_breakdown(self):
        response = self.submit(" o ")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "quiz_id": 42, "is_correct": True, "status": "completed",
            "correct_answer": "O", "explanation": "설명", "earned_coins": 8,
            **self.rpc_result, "message": "정답입니다!"
        })
        self.assertEqual(self.rpc_calls, [{
            "p_user_id": self.user_id, "p_quiz_id": 42, "p_answer": "O", "p_is_correct": True
        }])

    def test_wrong_answer_is_recorded_without_revealing_correct_answer(self):
        self.rpc_result = {}
        response = self.submit("X")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["is_correct"])
        self.assertEqual(response.json()["status"], "in_progress")
        self.assertNotIn("correct_answer", response.json())
        self.assertEqual(self.rpc_calls, [{
            "p_user_id": self.user_id, "p_quiz_id": 42, "p_answer": "X", "p_is_correct": False
        }])

    def test_completed_quiz_returns_409(self):
        self.status = "completed"
        self.assertEqual(self.submit("O").status_code, 409)
        self.assertEqual(self.rpc_calls, [])

    def test_conflict_detected_during_completion_returns_409(self):
        self.rpc_result = None
        self.assertEqual(self.submit("O").status_code, 409)
        self.assertEqual(len(self.rpc_calls), 1)

    def test_coin_history_accepts_streak_reasons(self):
        for days, amount in ((7, 5), (30, 10)):
            reason = f"attendance_{days}_days"
            with self.subTest(reason=reason):
                transaction = CoinTransactionResponse(
                    id=1, amount=amount, reason=reason,
                    reference_id="2026-12-05", created_at="2026-12-05T00:00:00Z"
                )
                self.assertEqual(transaction.reason, reason)
