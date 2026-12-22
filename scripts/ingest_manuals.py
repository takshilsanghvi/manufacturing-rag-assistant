"""Index all seven approved documents, including machine-scoped shared safety."""

import argparse

from backend.app.core.config import load_openai_settings, load_settings
from backend.app.generation.embeddings import OpenAIEmbedder
from backend.app.persistence.database import Database
from backend.app.retrieval.index import ManualIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-safety", action="store_true", help="Upgrade the original six-document index once.")
    args = parser.parse_args()
    settings = load_settings()
    try:
        embedder = OpenAIEmbedder(load_openai_settings())
        try:
            index = ManualIndex(settings.chroma_path, Database(settings.sqlite_path), settings.manuals_dir)
            status, count = index.ingest(embedder, include_safety_upgrade=args.include_safety)
        finally:
            embedder.close()
    except (OSError, ValueError, RuntimeError) as exc:
        # ProviderError contains sanitized messages; raw provider errors stay out
        # of output. No PDF is modified or partially published on provider errors.
        raise SystemExit(f"Ingestion failed: {exc}") from None
    print(f"Manual index {status}: {count} machine-scoped chunks from 7 documents.")


if __name__ == "__main__":
    main()
