"""Admin metrics, historical gaps and usage accounting without paid API calls."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.core.config import Settings
from backend.app.core.telemetry import ProviderTelemetry
from backend.app.generation.answers import CitationError
from backend.app.main import create_app
from backend.app.persistence.observability import latency_stats, saved_evaluations
from backend.app.retrieval.router import DOCUMENT_TYPES, RouteDecision
from backend.app.schemas.chat import ABSTENTION, Answer


def meter(input_tokens, output_tokens):
    result = ProviderTelemetry()
    result.attempt()
    result.record(SimpleNamespace(usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                                                       total_tokens=input_tokens + output_tokens)))
    return result


class UsageTests(unittest.TestCase):
    def test_missing_usage_is_unknown_and_embedding_reports_accumulate(self):
        usage = ProviderTelemetry()
        usage.attempt()
        self.assertIsNone(usage.summary()["total_tokens"])
        for value in (5, 7):
            usage.attempt()
            usage.record(SimpleNamespace(usage=SimpleNamespace(prompt_tokens=value, total_tokens=value)), embedding=True)
        summary = usage.summary()
        self.assertEqual(summary["api_calls"], 3)
        self.assertEqual(summary["reported_calls"], 2)
        self.assertEqual(summary["total_tokens"], 12)
        self.assertEqual(summary["output_tokens"], 0)

    def test_latency_empty_and_nearest_rank_p95(self):
        self.assertIsNone(latency_stats([])["average_ms"])
        self.assertIsNone(latency_stats([])["p95_ms"])
        self.assertEqual(latency_stats(list(range(1, 21)))["p95_ms"], 19)

    def test_unavailable_evaluations_are_not_reported_as_zero_accuracy(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = saved_evaluations(Path(directory))
            self.assertTrue(all(row["total"] is None and row["passed"] is None for row in rows))
            (Path(directory) / "routing_results.json").write_text(json.dumps([{"passed": True}, {"passed": False}]))
            row = saved_evaluations(Path(directory))[0]
            self.assertEqual((row["passed"], row["total"]), (1, 2))


class ObservabilityApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.client = TestClient(create_app(Settings(root / "test.sqlite3", "http://127.0.0.1:8000")))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.app = self.client.app
        self.app.state.evaluation_dir = root / "evaluations"
        accounts = self.app.state.accounts
        accounts.create("admin", hash_password("test-admin-password"), bootstrap=True)
        worker = accounts.create("worker", hash_password("test-worker-password"), machine_ids=["MX-101", "PR-202"])
        self.admin = ("admin", "test-admin-password")
        self.worker = ("worker", "test-worker-password")
        self.conversation = self.app.state.conversations.create(worker["id"], "MX-101")
        self.path = f'/conversations/{self.conversation["id"]}/questions'
        self.app.state.source_router = Mock(model="gpt-6-luna", telemetry=meter(10, 2))
        self.app.state.source_router.route.return_value = RouteDecision(DOCUMENT_TYPES, "uncertain")
        self.app.state.retriever = Mock()
        self.app.state.retriever.retrieve.return_value = []
        self.app.state.retriever.embedder.telemetry = meter(8, 0)
        self.app.state.answer_generator = Mock(telemetry=meter(20, 3))
        self.app.state.answer_generator.generate.return_value = Answer(status="abstained", message=ABSTENTION,
                                                                      claims=[], sources=[], missing_information=[])

    def ask(self):
        response = self.client.post(self.path, auth=self.worker, json={"question": "Unsupported specification?"})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def summary(self, query=""):
        response = self.client.get("/admin/observability" + query, auth=self.admin)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_admin_only_summary_and_trace(self):
        for path in ("/admin/observability", "/admin/observability/traces/1"):
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertEqual(self.client.get(path, auth=self.worker).status_code, 403)

    def test_empty_dashboard_and_invalid_filters(self):
        data = self.summary()
        self.assertEqual(data["total_requests"], 0)
        self.assertIsNone(data["latency"]["total_ms"]["average_ms"])
        self.assertEqual(data["routing_observed"], 0)
        for query in ("?days=366", "?machine_id=unknown"):
            self.assertEqual(self.client.get("/admin/observability" + query, auth=self.admin).status_code, 422)

    def test_new_request_has_timings_reported_usage_and_trace(self):
        turn = self.ask()
        data = self.summary()
        self.assertEqual(data["total_requests"], 1)
        self.assertEqual(data["outcomes"]["abstained"], 1)
        self.assertEqual(data["fallback_requests"], 1)
        self.assertEqual(data["routing_observed"], 1)
        self.assertEqual(data["latency"]["total_ms"]["samples"], 1)
        for stage in ("routing_ms", "retrieval_ms", "generation_ms"):
            self.assertGreaterEqual(data["latency"][stage]["average_ms"], 0)
        self.assertEqual(data["usage"]["router"]["total_tokens"], 12)
        self.assertEqual(data["usage"]["embedding"]["total_tokens"], 8)
        self.assertEqual(data["usage"]["generation"]["total_tokens"], 23)
        self.assertEqual(data["recent_traces"][0]["reported_tokens"], 43)
        trace = self.client.get(f'/admin/observability/traces/{turn["id"]}', auth=self.admin)
        self.assertEqual(trace.status_code, 200)
        self.assertNotIn("test-worker-password", trace.text)
        self.assertEqual(self.client.get("/admin/observability/traces/99999", auth=self.admin).status_code, 404)

    def test_historical_rows_are_not_backfilled_with_fake_latency(self):
        store = self.app.state.conversations
        row_id = store.reserve_turn(self.conversation["id"], "Earlier question", {})
        store.finish_turn(row_id, store.error_answer("Historical error"), [], {})
        self.ask()
        data = self.summary()
        self.assertEqual(data["completed_requests"], 2)
        self.assertEqual(data["telemetry_requests"], 1)
        self.assertEqual(data["latency"]["total_ms"]["samples"], 1)
        old = next(row for row in data["recent_traces"] if row["id"] == row_id)
        self.assertIsNone(old["total_ms"])
        self.assertIsNone(old["reported_tokens"])

    def test_error_turn_still_records_usage_and_failure_stage(self):
        self.app.state.answer_generator.generate.side_effect = CitationError("private provider diagnostic")
        self.ask()
        data = self.summary()
        self.assertEqual(data["error_kinds"], {"citation_validation": 1})
        self.assertEqual(data["outcomes"]["error"], 1)
        self.assertEqual(data["usage"]["generation"]["total_tokens"], 23)
        self.assertNotIn("private provider diagnostic", json.dumps(data))

    def test_machine_and_time_filters_apply_to_live_metrics(self):
        self.ask()
        self.assertEqual(self.summary("?machine_id=PR-202")["total_requests"], 0)
        old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        with self.app.state.accounts.database.transaction() as connection:
            connection.execute("UPDATE turns SET created_at=?", (old,))
        self.assertEqual(self.summary("?days=7")["total_requests"], 0)
        self.assertEqual(self.summary("?days=0")["total_requests"], 1)
