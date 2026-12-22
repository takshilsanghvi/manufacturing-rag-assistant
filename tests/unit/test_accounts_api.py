"""Authorization tests use real password verification and disposable SQLite files."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.persistence.accounts import AccountConflict


class AccountApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        settings = Settings(Path(self.temp.name) / "test.sqlite3", "http://127.0.0.1:8000")
        self.client = TestClient(create_app(settings))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.accounts = self.client.app.state.accounts
        self.accounts.create("admin", hash_password("test-only-admin-password"), bootstrap=True)
        self.admin = ("admin", "test-only-admin-password")
        response = self.client.post("/admin/workers", auth=self.admin,
                                    json={"username": "worker", "password": "test-only-worker-password", "machine_ids": ["MX-101"]})
        self.assertEqual(response.status_code, 201)
        self.created = response.json()
        self.worker = ("worker", "test-only-worker-password")

    def test_login_rejects_missing_wrong_and_unknown_credentials(self):
        for credentials in [None, ("admin", "wrong"), ("unknown", "wrong")]:
            response = self.client.get("/auth/me", auth=credentials)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["www-authenticate"], "Basic")

    def test_login_and_lists_never_expose_hashes_or_saved_passwords(self):
        response = self.client.get("/auth/me", auth=self.worker)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"id", "username", "role"})
        stored = self.accounts.find_user("worker")
        self.assertTrue(stored["password_hash"].startswith("$argon2id$"))
        self.assertNotIn(self.worker[1], str(stored))
        listing = self.client.get("/admin/workers", auth=self.admin)
        self.assertNotIn("password", listing.text)
        self.assertEqual(listing.headers["cache-control"], "no-store")

    def test_worker_cannot_create_accounts_or_manage_grants(self):
        for method, path, body in [
            ("get", "/admin/workers", None),
            ("post", "/admin/workers", {"username": "intruder", "password": "test-password"}),
            ("put", f'/admin/workers/{self.created["user"]["id"]}/machines', {"machine_ids": ["PR-202"]}),
        ]:
            self.assertEqual(self.client.request(method, path, auth=self.worker, json=body).status_code, 403)

    def test_worker_sees_only_granted_machine_and_direct_access_is_checked(self):
        listed = self.client.get("/machines", auth=self.worker).json()
        self.assertEqual([m["id"] for m in listed], ["MX-101"])
        self.assertEqual(self.client.get("/machines/MX-101", auth=self.worker).status_code, 200)
        self.assertEqual(self.client.get("/machines/PR-202", auth=self.worker).status_code, 403)
        self.assertEqual(self.client.get("/machines/PK-303", auth=self.worker).status_code, 403)

    def test_grant_changes_take_effect_on_next_request(self):
        path = f'/admin/workers/{self.created["user"]["id"]}/machines'
        self.assertEqual(self.client.put(path, auth=self.admin, json={"machine_ids": ["PR-202"]}).status_code, 200)
        self.assertEqual(self.client.get(path, auth=self.admin).json(), {"machine_ids": ["PR-202"]})
        self.assertEqual(self.client.get("/machines/MX-101", auth=self.worker).status_code, 403)
        self.assertEqual(self.client.get("/machines/PR-202", auth=self.worker).status_code, 200)
        self.client.put(path, auth=self.admin, json={"machine_ids": []})
        self.assertEqual(self.client.get("/machines", auth=self.worker).json(), [])

    def test_role_spoofing_and_invalid_machine_are_rejected(self):
        for body in [{"username": "hacker", "password": "test-password", "role": "admin"},
                     {"username": "hacker", "password": "test-password", "machine_ids": ["FAKE"]}]:
            self.assertEqual(self.client.post("/admin/workers", auth=self.admin, json=body).status_code, 422)

    def test_duplicate_username_and_repeat_bootstrap_are_rejected(self):
        self.assertEqual(self.client.post("/admin/workers", auth=self.admin,
                                          json={"username": "WORKER", "password": "test-password"}).status_code, 409)
        with self.assertRaises(AccountConflict):
            self.accounts.create("another-admin", hash_password("test-only-password"), bootstrap=True)

    def test_sql_like_username_cannot_bypass_login(self):
        response = self.client.get("/auth/me", auth=("' OR 1=1 --", "wrong"))
        self.assertEqual(response.status_code, 401)

    def test_admin_chooses_password_and_it_is_never_returned(self):
        self.assertEqual(set(self.created), {"user"})
        self.assertNotIn(self.worker[1], str(self.created))
        self.assertEqual(self.client.get("/auth/me", auth=self.worker).status_code, 200)

    def test_password_is_required_and_validation_does_not_echo_it(self):
        for body in [{"username": "new-worker"}, {"username": "new-worker", "password": "sensitive-é"}]:
            response = self.client.post("/admin/workers", auth=self.admin, json=body)
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("sensitive", response.text)

    def test_evidence_authorization_happens_before_retrieval(self):
        service = Mock()
        service.retrieve.return_value = []
        self.client.app.state.retriever = service
        response = self.client.post("/machines/PR-202/evidence", auth=self.worker,
                                    json={"question": "E101"})
        self.assertEqual(response.status_code, 403)
        service.retrieve.assert_not_called()
        response = self.client.post("/machines/MX-101/evidence", auth=self.worker,
                                    json={"question": "E101"})
        self.assertEqual(response.status_code, 200)
        service.retrieve.assert_called_once_with("MX-101", "E101")

    def test_evidence_requires_machine_selection_and_nonblank_question(self):
        self.client.app.state.retriever = Mock()
        for path in ["/evidence", "/machines/evidence"]:
            self.assertIn(self.client.post(path, auth=self.worker,
                                          json={"question": "E101"}).status_code, (404, 405))
        self.assertEqual(self.client.post("/machines/MX-101/evidence", auth=self.worker,
                                          json={"question": "   "}).status_code, 422)
        self.assertEqual(self.client.post("/machines/MX-101/evidence", auth=self.worker,
                                          json={"question": "E101", "machine_id": "PR-202"}).status_code, 422)
        self.client.app.state.retriever.retrieve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
