from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import quizzes, reviews


class QuizMetadataTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(quizzes.router)
        app.include_router(reviews.router)
        app.dependency_overrides[quizzes.get_current_user] = lambda: SimpleNamespace(id="test-user")
        self.db = Mock()
        for module in (quizzes, reviews):
            replacement = patch.object(module, "supabase", self.db)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.quiz = {
            "id": 42, "category_id": 1, "category_name": "과학",
            "difficulty": "hard", "type": "ox", "question": "문제"
        }

    def test_next_keeps_active_quiz_with_different_requested_difficulty(self):
        self.db.rpc.return_value.execute.return_value.data = {"status": "success", "quiz": self.quiz}
        response = self.client.get("/api/v1/quizzes/next?difficulty=easy")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"quiz": self.quiz})
        self.db.rpc.assert_called_once_with("get_next_quiz_filtered", {
            "p_user_id": "test-user", "p_type": "ox", "p_difficulty": "easy"
        })

    def test_active_and_categories(self):
        self.db.rpc.return_value.execute.return_value.data = {"quiz": None}
        self.assertEqual(self.client.get("/api/v1/quizzes/active").json(), {"quiz": None})
        self.db.rpc.assert_called_once_with("get_active_quiz", {"p_user_id": "test-user"})
        self.db.table.return_value.select.return_value.order.return_value.execute.return_value.data = [
            {"id": 1, "name": "과학"}
        ]
        self.assertEqual(
            self.client.get("/api/v1/quizzes/categories").json(),
            {"categories": [{"id": 1, "name": "과학"}]}
        )

    def test_due_keeps_ox_options_and_includes_metadata(self):
        item = {"review_id": 1, "review_day": 0, "due_date": "2026-12-06", "quiz": self.quiz}
        self.db.rpc.return_value.execute.return_value.data = {"total": 1, "reviews": [item]}
        response = self.client.get("/api/v1/reviews/due?difficulty=hard")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reviews"][0]["quiz"], {**self.quiz, "options": []})
        self.db.rpc.assert_called_once_with("get_due_reviews", {
            "p_user_id": "test-user", "p_difficulty": "hard"
        })

    def test_invalid_difficulty_rejected_without_database_access(self):
        for route in ("/api/v1/quizzes/next", "/api/v1/reviews/due"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route + "?difficulty=invalid").status_code, 422)
        self.db.rpc.assert_not_called()
