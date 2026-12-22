"""One live telemetry smoke check using disposable accounts and history.

Reads the existing Chroma index, but writes no users or chat turns to the real
application database. Makes one routed question's billable provider requests.
"""

import json
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from backend.app.auth.passwords import hash_password
from backend.app.core.config import PROJECT_ROOT, Settings, load_settings
from backend.app.main import create_app
from backend.app.persistence.database import Database
from backend.app.retrieval.index import ManualIndex


def main():
    settings = load_settings()
    active = ManualIndex(settings.chroma_path, Database(settings.sqlite_path), settings.manuals_dir).active()
    if active is None:
        raise SystemExit("Index the manuals before checking live telemetry.")
    with tempfile.TemporaryDirectory() as directory:
        isolated = Settings(Path(directory) / "test.sqlite3", settings.api_base_url,
                            settings.chroma_path, settings.manuals_dir)
        app = create_app(isolated)
        with TestClient(app) as client:
            accounts = app.state.accounts
            accounts.create("check-admin", hash_password("disposable-admin"), bootstrap=True)
            accounts.create("check-worker", hash_password("disposable-worker"), machine_ids=["MX-101"])
            # Point the disposable store at the existing, immutable collection.
            index = ManualIndex(settings.chroma_path, accounts.database, settings.manuals_dir)
            index.active()
            with accounts.database.transaction() as connection:
                connection.execute("INSERT INTO manual_index VALUES (1, ?, ?, ?, ?)",
                                   (active["collection_name"], active["fingerprint"], active["config_id"], active["chunk_count"]))
            worker = ("check-worker", "disposable-worker")
            conversation = client.post("/conversations", auth=worker, json={"machine_id": "MX-101"})
            conversation.raise_for_status()
            response = client.post(f'/conversations/{conversation.json()["id"]}/questions', auth=worker,
                                   json={"question": "What does E101 mean?"})
            response.raise_for_status()
            if response.json()["answer"]["status"] not in {"answered", "partial"}:
                raise SystemExit("Live request did not return an answer; inspect provider configuration/quota.")
            result = client.get("/admin/observability", auth=("check-admin", "disposable-admin"))
            result.raise_for_status()
            data = result.json()
            assert data["telemetry_requests"] == 1
            assert data["latency"]["total_ms"]["samples"] == 1
            for stage in ("router", "embedding", "generation"):
                assert data["usage"][stage]["reported_calls"] >= 1, stage
                assert data["usage"][stage]["total_tokens"] > 0, stage
            report = {"passed": True, "latency": data["latency"], "reported_usage": data["usage"],
                      "outcome": response.json()["answer"]["status"],
                      "production_accounts_and_history_modified": False}
            destination = PROJECT_ROOT / "runtime/evaluation/observability_smoke.json"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(report, indent=2))
            print("Live telemetry passed: router, embedding and answer usage captured; stage timings recorded.")
            print("Disposable accounts/history removed; production accounts/history were not modified.")


if __name__ == "__main__":
    main()
