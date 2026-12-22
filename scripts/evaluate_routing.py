"""Live GPT-6 Luna routing plus real Chroma scope checks; not answer generation."""

import json

from backend.app.core.config import PROJECT_ROOT, load_openai_settings, load_settings
from backend.app.generation.embeddings import OpenAIEmbedder
from backend.app.persistence.database import Database
from backend.app.retrieval.index import ManualIndex
from backend.app.retrieval.router import DOCUMENT_TYPES, SourceRouter
from backend.app.retrieval.search import Retriever


def main():
    settings, provider = load_settings(), load_openai_settings()
    router, embedder = SourceRouter(provider), OpenAIEmbedder(provider)
    index = ManualIndex(settings.chroma_path, Database(settings.sqlite_path), settings.manuals_dir)
    retriever = Retriever(index, embedder)
    cases = json.loads((PROJECT_ROOT / "tests/evaluation/routing_cases.json").read_text())
    rows = []
    try:
        for case in cases:
            history = case.get("history", [])
            decision = router.route(case["question"], history)
            sources = retriever.retrieve(case["machine_id"], case["question"], decision.document_types)
            covered = set(case["required_categories"]).issubset(decision.document_types)
            if case.get("require_uncertainty"):
                covered = covered and decision.fallback_reason == "uncertain"
            # Fallback due to a failed provider call is safe, but does not count
            # as evidence of successful LLM classification in this evaluation.
            classified = decision.fallback_reason not in {"router_unavailable", "invalid_response"}
            isolated = bool(sources) and all(s["metadata"]["machine_id"] == case["machine_id"]
                and s["metadata"]["document_type"] in decision.document_types for s in sources)
            row = {"case": case["id"], "decision": decision.metadata(), "passed": covered and classified and isolated,
                   "source_ids": [s["chunk_id"] for s in sources]}
            rows.append(row)
            print(f'{case["id"]}: categories={decision.document_types}, fallback={decision.fallback_reason}, passed={row["passed"]}', flush=True)
    finally:
        router.close()
        embedder.close()
        path = PROJECT_ROOT / "runtime/evaluation/routing_results.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows, indent=2))
    if not all(row["passed"] for row in rows):
        raise SystemExit("Some routing cases failed. Inspect runtime/evaluation/routing_results.json.")
    print(f"Passed {len(rows)} routing checks. This is a small smoke set, not a routing guarantee.")


if __name__ == "__main__":
    main()
