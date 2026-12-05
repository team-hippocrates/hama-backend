from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import reviews


class ReviewSubmissionTest(unittest.TestCase):
    def test_submission_responses(self):
        app = FastAPI()
        app.include_router(reviews.router)
        app.dependency_overrides[reviews.get_current_user] = lambda: SimpleNamespace(id="test-user")
        database = Mock()
        schedule = database.table.return_value.select.return_value
        schedule.eq.return_value.eq.return_value.execute.return_value.data = [
            {"quiz_id": 42, "due_date": "2000-01-01", "completed_at": None}
        ]
        schedule.eq.return_value.execute.return_value.data = [{
            "type": "ox", "correct_answer": "O", "explanation": "설명", "retry_hint": "힌트"
        }]

        with patch.object(reviews, "supabase", database), TestClient(app) as client:
            for answer, rpc_status, reward, http_status in (
                ("X", "recorded", 0, 200),
                ("O", "recorded", 1, 200),
                ("O", "recorded", 0, 200),
                ("O", "not_due", 0, 409),
                ("O", "completed", 0, 409),
            ):
                with self.subTest(answer=answer, status=rpc_status, reward=reward):
                    database.rpc.return_value.execute.return_value.data = {
                        "status": rpc_status, "earned_coins": reward
                    }
                    response = client.post("/api/v1/reviews/11/submit", json={"answer": answer})
                    self.assertEqual(response.status_code, http_status)
                    database.rpc.assert_called_with("record_review_attempt", {
                        "p_user_id": "test-user", "p_review_id": 11,
                        "p_answer": answer, "p_is_correct": answer == "O",
                    })
                    if http_status == 200:
                        result = response.json()
                        self.assertEqual(result["earned_coins"], reward)
                        self.assertEqual(result["is_correct"], answer == "O")
                        self.assertEqual("correct_answer" in result, answer == "O")
