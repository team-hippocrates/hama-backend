import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from httpx import Client, MockTransport, Response
from postgrest import SyncPostgrestClient

from app.main import app
from app.routers import users


class ProfileUpdateTest(unittest.TestCase):
    def setUp(self):
        self.user_id = "00000000-0000-0000-0000-000000000001"
        self.profile = {
            "id": self.user_id, "name": None, "nickname": "하마",
            "birth_date": "2000-01-01", "created_at": "2026-12-06T00:00:00Z"
        }
        self.calls = []
        self.exists = True
        self.email = "profile-test@example.com"
        transport = MockTransport(self.handle_database_request)
        db_client = Client(base_url="https://test.invalid", transport=transport)
        self.addCleanup(db_client.close)
        database = SyncPostgrestClient("https://test.invalid", http_client=db_client)
        patched = patch.object(users, "supabase", database)
        patched.start()
        self.addCleanup(patched.stop)
        with_auth = patch.dict(app.dependency_overrides, {
            users.get_current_user: lambda: SimpleNamespace(id=self.user_id, email=self.email)
        })
        with_auth.start()
        self.addCleanup(with_auth.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def handle_database_request(self, request):
        self.assertEqual(request.method, "PATCH")
        self.assertEqual(request.url.path, "/profiles")
        self.assertEqual(request.url.params["id"], f"eq.{self.user_id}")
        self.assertIn("return=representation", request.headers["prefer"])
        changes = json.loads(request.content)
        self.calls.append(changes)
        if not self.exists:
            return Response(200, json=[])
        self.profile.update(changes)
        return Response(200, json=[self.profile])

    def update(self, data):
        return self.client.patch("/api/v1/users/me/profile", json=data)

    def test_partial_update_trims_input_and_returns_current_profile(self):
        response = self.update({"nickname": "  똑똑하마  "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.calls, [{"nickname": "똑똑하마"}])
        self.assertEqual(response.json(), {
            "id": self.user_id, "email": self.email, "profile": self.profile
        })

    def test_updates_both_fields_in_one_request(self):
        response = self.update({"name": " 홍길동 ", "nickname": "하" * 30})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.calls, [{"name": "홍길동", "nickname": "하" * 30}])

    def test_invalid_or_empty_patch_rejected_before_database_access(self):
        for payload in ({}, {"name": None}, {"nickname": " "}, {"nickname": "하" * 31},
                        {"name": "유효", "birth_date": "2026-12-06"}, {"name": "a\x00b"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.update(payload).status_code, 422)
        self.assertEqual(self.calls, [])

    def test_name_only_update_when_profile_is_missing_returns_not_found(self):
        self.exists = False
        self.assertEqual(self.update({"name": "홍길동"}).status_code, 404)
        self.assertEqual(self.calls, [{"name": "홍길동"}])

    def test_unauthenticated_patch_is_rejected(self):
        with patch.dict(app.dependency_overrides, clear=True):
            self.assertEqual(self.update({"name": "홍길동"}).status_code, 401)
        self.assertEqual(self.calls, [])
