from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import quizzes, users


class QuizHistoryStatisticsTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(quizzes.router)
        app.include_router(users.router)
        app.dependency_overrides[quizzes.get_current_user] = lambda: SimpleNamespace(id="test-user")
        self.db = Mock()
        for module in (quizzes, users):
            replacement = patch.object(module, "supabase", self.db)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_incorrect_quizzes_are_requested_for_the_authenticated_user(self):
        payload = {"total": 1, "items": []}
        self.db.rpc.return_value.execute.return_value.data = payload
        response = self.client.get("/api/v1/quizzes/incorrect?limit=1&offset=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)
        self.db.rpc.assert_called_once_with(
            "get_incorrect_quizzes", {"p_user_id": "test-user", "p_limit": 1, "p_offset": 1}
        )

    def test_statistics_return_all_three_periods(self):
        period = {
            "attempt_count": 3, "correct_attempt_count": 1, "solved_quiz_count": 1,
            "correct_quiz_count": 1, "accuracy_percent": 33.33
        }
        payload = {key: period for key in ("today", "this_week", "total")}
        self.db.rpc.return_value.execute.return_value.data = payload
        response = self.client.get("/api/v1/users/me/statistics")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), payload)
        self.db.rpc.assert_called_once_with("get_quiz_statistics", {"p_user_id": "test-user"})
