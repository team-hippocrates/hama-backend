from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import users


class NotificationSettingsTest(unittest.TestCase):
    route = "/api/v1/users/me/notifications"

    def setUp(self):
        app = FastAPI()
        app.include_router(users.router)
        app.dependency_overrides[users.get_current_user] = lambda: SimpleNamespace(id="test-user")
        self.db = Mock()
        replacement = patch.object(users, "supabase", self.db)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_empty_settings_use_defaults_without_a_write(self):
        query = self.db.table.return_value.select.return_value
        query.eq.return_value.limit.return_value.execute.return_value.data = []
        response = self.client.get(self.route)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "push_enabled": True,
            "daily_quiz_enabled": True,
            "daily_quiz_time": "20:00",
            "review_enabled": True,
            "attendance_enabled": True,
            "coin_enabled": True,
            "event_enabled": False,
            "quiet_hours_enabled": True,
            "quiet_hours_start": "22:00",
            "quiet_hours_end": "08:00",
        })
        query.eq.assert_called_once_with("user_id", "test-user")
        self.db.rpc.assert_not_called()

    def test_saved_settings_override_new_defaults(self):
        self.db.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
            {"settings": {"push_enabled": False, "daily_quiz_time": "09:00"}}
        ]
        response = self.client.get(self.route)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["push_enabled"])
        self.assertEqual(response.json()["daily_quiz_time"], "09:00")
        self.assertTrue(response.json()["daily_quiz_enabled"])

    def test_patch_sends_only_requested_settings(self):
        changes = {"review_enabled": True, "quiet_hours_end": "06:30"}
        result = self.db.rpc.return_value.execute.return_value
        result.data = {"push_enabled": True, **changes}
        response = self.client.patch(self.route, json=changes)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["push_enabled"])
        self.assertEqual(response.json()["quiet_hours_end"], "06:30")
        self.db.rpc.assert_called_once_with(
            "update_notification_settings", {"p_user_id": "test-user", "p_changes": changes}
        )

    def test_invalid_settings_are_rejected(self):
        for payload in ({}, {"push_enabled": "true"}, {"daily_quiz_time": "24:00"},
                        {"quiet_hours_end": None}, {"user_id": "other"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.patch(self.route, json=payload).status_code, 422)
        self.db.rpc.assert_not_called()
