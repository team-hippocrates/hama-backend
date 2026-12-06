from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from supabase_auth.errors import AuthApiError

from app.routers import users


class AccountDeletionTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(users.router)
        self.overrides = app.dependency_overrides
        user = SimpleNamespace(id="own-user")
        self.overrides[users.get_current_user] = lambda: user
        self.admin = Mock()
        client = SimpleNamespace(auth=SimpleNamespace(admin=self.admin))
        replacement = patch.object(users, "supabase", client)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_deletes_only_authenticated_account(self):
        response = self.client.request("DELETE", "/api/v1/users/me", json={"user_id": "other-user"})
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.admin.delete_user.assert_called_once_with("own-user", should_soft_delete=False)

    def test_unauthenticated_request_is_rejected(self):
        self.overrides.clear()
        self.assertEqual(self.client.delete("/api/v1/users/me").status_code, 401)
        self.admin.delete_user.assert_not_called()

    def test_account_already_deleted_during_request_returns_204(self):
        self.admin.delete_user.side_effect = AuthApiError("Account absent", 404, "user_not_found")
        self.assertEqual(self.client.delete("/api/v1/users/me").status_code, 204)

    def test_backend_failure_does_not_claim_deletion(self):
        self.admin.delete_user.side_effect = AuthApiError("Failed", 500, "unexpected_failure")
        with self.assertLogs("app.routers.users", level="ERROR"):
            self.assertEqual(self.client.delete("/api/v1/users/me").status_code, 500)
