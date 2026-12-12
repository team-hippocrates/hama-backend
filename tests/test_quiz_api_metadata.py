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

    def test_next_sends_category_difficulty_and_type_together(self):
        self.db.rpc.return_value.execute.return_value.data = {"status": "not_found"}
        response = self.client.get(
            "/api/v1/quizzes/next?category_id=4&difficulty=hard&type=multiple_choice"
        )
        self.assertEqual(response.status_code, 404)
        self.db.rpc.assert_called_once_with("get_next_quiz_filtered", {
            "p_user_id": "test-user", "p_type": "multiple_choice",
            "p_difficulty": "hard", "p_category_id": 4,
        })

    def test_next_maps_retired_general_knowledge_category(self):
        self.db.rpc.return_value.execute.return_value.data = {"status": "not_found"}
        self.assertEqual(self.client.get("/api/v1/quizzes/next?category_id=5").status_code, 404)
        self.db.rpc.assert_called_once_with("get_next_quiz_filtered", {
            "p_user_id": "test-user", "p_type": "ox",
            "p_difficulty": None, "p_category_id": 9,
        })

    def test_next_reports_conflict_for_unfinished_quiz(self):
        self.db.rpc.return_value.execute.return_value.data = {
            "status": "selection_conflict", "active_quiz_id": 42,
            "active_quiz_type": "ox", "active_category_id": 1, "active_difficulty": "hard",
        }
        response = self.client.get("/api/v1/quizzes/next?category_id=4&difficulty=easy")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["active_quiz_id"], 42)
        self.assertEqual(response.json()["detail"]["active_category_id"], 1)

    def test_invalid_category_id_rejected_without_database_access(self):
        response = self.client.get("/api/v1/quizzes/next?category_id=0")
        self.assertEqual(response.status_code, 422)
        self.db.rpc.assert_not_called()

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

    def test_play_endpoints_shuffle_options_without_changing_answer_keys(self):
        options = [
            {"option_key": key, "content": f"보기 {key}"}
            for key in "ABCD"
        ]
        quiz = {**self.quiz, "type": "multiple_choice", "options": options}
        item = {"review_id": 1, "review_day": 3, "due_date": "2026-12-12", "quiz": quiz}
        for path, data in (
            ("/api/v1/quizzes/next", {"status": "success", "quiz": quiz}),
            ("/api/v1/quizzes/active", {"quiz": quiz}),
            ("/api/v1/reviews/due", {"total": 1, "reviews": [item]}),
        ):
            with self.subTest(path=path), patch(
                "app.services.quiz_presentation.sample", return_value=options[::-1]
            ) as randomize:
                self.db.rpc.return_value.execute.return_value.data = data
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                presented = payload["reviews"][0]["quiz"] if "reviews" in payload else payload["quiz"]
                self.assertEqual(presented["options"], options[::-1])
                self.assertEqual(quiz["options"][0]["option_key"], "A")
                randomize.assert_called_once_with(options, k=4)
