"""Small live source-recall check; separate from deterministic application tests.

This sends questions for embedding, not for answer generation. It verifies
machine isolation and expected source recall, not factual answer grounding.
"""

import json

from backend.app.core.config import PROJECT_ROOT, load_openai_settings, load_settings
from backend.app.generation.embeddings import OpenAIEmbedder
from backend.app.persistence.database import Database
from backend.app.retrieval.index import ManualIndex
from backend.app.retrieval.search import Retriever


def main():
    settings = load_settings()
    cases = json.loads((PROJECT_ROOT / "tests/evaluation/retrieval_cases.json").read_text())
    provider = OpenAIEmbedder(load_openai_settings())
    results = []
    try:
        index = ManualIndex(settings.chroma_path, Database(settings.sqlite_path), settings.manuals_dir)
        retriever = Retriever(index, provider)
        for case in cases:
            passages = retriever.retrieve(case["machine_id"], case["question"])
            isolated = bool(passages) and all(p["metadata"]["machine_id"] == case["machine_id"] for p in passages)
            recalled = any(p["metadata"]["document_id"] == case["document_id"]
                           and p["metadata"]["section_heading"] == case["section_heading"]
                           and case["expected_text"] in p["passage"] for p in passages)
            results.append({"id": case["id"], "isolated": isolated, "source_recalled": recalled,
                            "chunk_ids": [p["chunk_id"] for p in passages]})
            print(f'{case["id"]}: isolation={isolated}, expected source={recalled}')
    finally:
        provider.close()
    destination = PROJECT_ROOT / "runtime" / "evaluation"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "retrieval_results.json").write_text(json.dumps(results, indent=2))
    if not all(row["isolated"] and row["source_recalled"] for row in results):
        raise SystemExit("Some retrieval checks failed; inspect runtime/evaluation/retrieval_results.json.")
    print(f"Passed {len(results)} source-recall checks. This is not a grounding guarantee.")


if __name__ == "__main__":
    main()
