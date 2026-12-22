"""Exercise the actual Streamlit login UI against an isolated FastAPI test app."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import Mock
from urllib.parse import urlparse

from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from backend.app.auth.passwords import hash_password
from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.generation.answers import validate_draft
from backend.app.ingestion.chunks import make_chunks
from backend.app.schemas.chat import AnswerDraft, ClaimDraft
from backend.app.retrieval.router import DOCUMENT_TYPES, RouteDecision


class LoginUiTests(unittest.TestCase):
    def test_worker_chat_displays_a_saved_cited_answer(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Settings(Path(directory) / "test.sqlite3", "http://127.0.0.1:8000"))
            with TestClient(app) as client:
                app.state.accounts.create("worker", hash_password("ui-test-password"), machine_ids=["MX-101"])
                chunk = next(c for c in make_chunks() if c.metadata["document_id"] == "MNT-MX101"
                             and c.metadata["section_heading"].startswith("2."))
                evidence = [{"chunk_id": chunk.id, "passage": chunk.text, "metadata": chunk.metadata,
                             "retrieval_method": "exact_code"}]
                app.state.retriever = Mock()
                app.state.retriever.retrieve.return_value = evidence
                app.state.answer_generator = Mock()
                draft = AnswerDraft(status="answered", claims=[ClaimDraft(text="Lid interlock not proved.", source_ids=["S1"])],
                                    missing_information=[], clarifying_question=None)
                app.state.answer_generator.generate.return_value = validate_draft(draft, evidence, "MX-101")
                app.state.source_router = Mock()
                app.state.source_router.model = "gpt-6-luna"
                app.state.source_router.route.return_value = RouteDecision(DOCUMENT_TYPES, "uncertain")

                def local_request(method, url, **kwargs):
                    return client.request(method, urlparse(url).path + ("?" + urlparse(url).query if urlparse(url).query else ""),
                                          auth=kwargs.get("auth"), json=kwargs.get("json"))

                with patch("httpx.request", side_effect=local_request):
                    script = Path(__file__).resolve().parents[2] / "frontend/app.py"
                    ui = AppTest.from_file(str(script), default_timeout=15)
                    ui.session_state["credentials"] = ("worker", "ui-test-password")
                    ui.run()
                    ui.selectbox[0].select("MX-101").run()
                    next(b for b in ui.button if b.label == "New conversation").click().run()
                    self.assertEqual(len(ui.exception), 0)
                    ui.chat_input[0].set_value("What does E101 mean?").run()
                    self.assertEqual(len(ui.exception), 0)
                    self.assertEqual(len(ui.chat_message), 2)
                    self.assertTrue(any("PDF page 1" in expander.label for expander in ui.expander))
                    self.assertTrue(any("Lid interlock" in text.value for text in ui.markdown))
                    self.assertEqual(len(ui.sidebar.radio), 1)

    def test_admin_login_worker_creation_and_logout(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Settings(Path(directory) / "test.sqlite3", "http://127.0.0.1:8000"))
            with TestClient(app) as client:
                app.state.accounts.create("admin", hash_password("ui-test-password"), bootstrap=True)

                def local_request(method, url, **kwargs):
                    # No sockets, real credentials or production state in this test.
                    return client.request(method, urlparse(url).path,
                                          auth=kwargs.get("auth"), json=kwargs.get("json"))

                with patch("httpx.request", side_effect=local_request):
                    script = Path(__file__).resolve().parents[2] / "frontend" / "app.py"
                    ui = AppTest.from_file(str(script), default_timeout=15).run()
                    self.assertEqual(len(ui.exception), 0)
                    ui.text_input[0].set_value("admin")
                    ui.text_input[1].set_value("ui-test-password")
                    ui.button[0].click().run()
                    self.assertEqual(len(ui.exception), 0)
                    self.assertTrue(any(title.value == "Worker accounts" for title in ui.header))
                    ui.text_input[0].set_value("ui-worker")
                    ui.text_input[1].set_value("chosen-worker-password")
                    ui.text_input[2].set_value("chosen-worker-password")
                    next(b for b in ui.button if b.label == "Create worker").click().run()
                    self.assertEqual(len(ui.exception), 0)
                    self.assertEqual(len(ui.code), 0)  # No plaintext password is returned/displayed.
                    self.assertIsNotNone(app.state.accounts.find_user("ui-worker"))
                    ui.sidebar.radio[0].set_value("Observability").run()
                    self.assertEqual(len(ui.exception), 0)
                    self.assertTrue(any(title.value == "Observability" for title in ui.header))
                    self.assertTrue(any(metric.label == "Questions" for metric in ui.metric))
                    next(b for b in ui.button if b.label == "Sign out").click().run()
                    self.assertEqual(len(ui.exception), 0)
                    self.assertEqual(len(ui.code), 0)
                    self.assertTrue(any(b.label == "Sign in" for b in ui.button))


if __name__ == "__main__":
    unittest.main()
