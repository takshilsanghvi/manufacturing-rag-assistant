"""Conversation/history authorization and error handling without provider calls."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.core.config import Settings
from backend.app.generation.answers import CitationError
from backend.app.main import create_app
from backend.app.schemas.chat import Answer
from backend.app.persistence.conversations import ConversationBusy
from backend.app.retrieval.router import DOCUMENT_TYPES, RouteDecision


class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.client = TestClient(create_app(Settings(Path(self.temp.name) / "test.sqlite3", "http://127.0.0.1:8000")))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        accounts = self.client.app.state.accounts
        accounts.create("admin", hash_password("admin-test-only"), bootstrap=True)
        accounts.create("worker-one", hash_password("worker-test-only"), machine_ids=["MX-101"])
        accounts.create("worker-two", hash_password("worker-test-only"), machine_ids=["MX-101"])
        self.worker = ("worker-one", "worker-test-only")
        self.other = ("worker-two", "worker-test-only")
        self.admin = ("admin", "admin-test-only")
        self.conversation = self.client.post("/conversations", auth=self.worker,
                                             json={"machine_id": "MX-101"}).json()
        self.path = f'/conversations/{self.conversation["id"]}'
        self.retriever = Mock()
        self.retriever.retrieve.return_value = []
        self.generator = Mock()
        self.generator.generate.return_value = Answer(status="abstained", message="No evidence", claims=[], sources=[], missing_information=[])
        self.client.app.state.retriever = self.retriever
        self.client.app.state.answer_generator = self.generator
        self.client.app.state.source_router = Mock()
        self.client.app.state.source_router.model = "gpt-6-luna"
        self.client.app.state.source_router.route.return_value = RouteDecision(DOCUMENT_TYPES, "uncertain")

    def test_owner_only_history_and_administrator_review(self):
        self.assertEqual(self.client.get(self.path, auth=self.other).status_code, 404)
        self.assertEqual(self.client.get(self.path, auth=self.admin).status_code, 200)
        self.assertEqual(self.client.get("/admin/activity", auth=self.worker).status_code, 403)
        self.assertEqual(self.client.post(self.path + "/questions", auth=self.other, json={"question": "E101"}).status_code, 404)

    def test_conversation_cannot_be_created_without_authorized_machine(self):
        for body, status in [({}, 422), ({"machine_id": "PR-202"}, 403)]:
            self.assertEqual(self.client.post("/conversations", auth=self.worker, json=body).status_code, status)

    def test_followup_uses_same_machine_and_persisted_history(self):
        for question in ["What is E101?", "What should I check first?"]:
            self.assertEqual(self.client.post(self.path + "/questions", auth=self.worker, json={"question": question}).status_code, 200)
        self.assertIn("What is E101?", self.retriever.retrieve.call_args.args[1])
        self.assertEqual(self.retriever.retrieve.call_args.args[0], "MX-101")
        self.assertEqual(len(self.generator.generate.call_args.args[2]), 1)
        self.assertEqual(len(self.client.get(self.path, auth=self.worker).json()["turns"]), 2)

    def test_conflicting_machine_asks_clarification_without_retrieval(self):
        result = self.client.post(self.path + "/questions", auth=self.worker,
                                  json={"question": "PR-202 on Floor 2 has E101"}).json()
        self.assertEqual(result["answer"]["status"], "clarification")
        self.retriever.retrieve.assert_not_called()

    def test_invalid_cited_answer_is_discarded_but_error_is_saved(self):
        self.generator.generate.side_effect = CitationError("untrusted model text")
        result = self.client.post(self.path + "/questions", auth=self.worker, json={"question": "E101"}).json()
        self.assertEqual(result["answer"]["status"], "error")
        self.assertEqual(result["answer"]["claims"], [])
        self.assertNotIn("untrusted model text", str(result))
        activity = self.client.get("/admin/activity", auth=self.admin).json()
        self.assertEqual(activity[0]["question"], "E101")
        self.assertEqual(activity[0]["answer"]["status"], "error")

    def test_pdf_access_is_scoped_and_cross_machine_document_is_rejected(self):
        self.assertEqual(self.client.get("/machines/MX-101/manuals/MNT-MX101", auth=self.worker).status_code, 200)
        self.assertEqual(self.client.get("/machines/PR-202/manuals/MNT-PR202", auth=self.worker).status_code, 403)
        self.assertEqual(self.client.get("/machines/MX-101/manuals/MNT-PR202", auth=self.worker).status_code, 404)
        self.assertEqual(self.client.get("/machines/MX-101/manuals/SAF-001", auth=self.worker).status_code, 404)

    def test_removing_a_grant_blocks_existing_history_and_questions(self):
        account = self.client.app.state.accounts.find_user(self.worker[0])
        self.client.app.state.accounts.replace_grants(account["id"], [])
        self.assertEqual(self.client.get(self.path, auth=self.worker).status_code, 403)
        self.assertEqual(self.client.post(self.path + "/questions", auth=self.worker,
                                          json={"question": "E101"}).status_code, 403)
        self.retriever.retrieve.assert_not_called()

    def test_concurrent_question_is_rejected_until_first_turn_finishes(self):
        store = self.client.app.state.conversations
        first = store.reserve_turn(self.conversation["id"], "E101", {})
        with self.assertRaises(ConversationBusy):
            store.reserve_turn(self.conversation["id"], "followup", {})
        store.finish_turn(first, store.error_answer("test interruption"), [], {})
        second = store.reserve_turn(self.conversation["id"], "retry", {})
        self.assertGreater(second, first)

    def test_selected_categories_reach_retrieval_and_empty_results_broaden(self):
        self.client.app.state.source_router.route.return_value = RouteDecision(("quality",))
        response = self.client.post(self.path + "/questions", auth=self.worker, json={"question": "Can the lot ship?"})
        self.assertEqual(response.status_code, 200)
        calls = self.retriever.retrieve.call_args_list
        self.assertEqual(calls[0].kwargs["document_types"], ("quality",))
        self.assertEqual(calls[1].kwargs["document_types"], DOCUMENT_TYPES)
        activity = self.client.get("/admin/activity", auth=self.admin).json()[0]
        self.assertEqual(activity["configuration"]["routing"]["fallback_reason"], "empty_results")
