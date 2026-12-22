"""Static-corpus Chroma index with atomic activation recorded in SQLite.

A draft collection is never queried. Failed initial builds can be retried;
completed, identical builds are skipped. V1 does not accept changed documents.
"""

from pathlib import Path
from uuid import uuid4

import chromadb
from chromadb.config import Settings as ChromaSettings

from backend.app.ingestion.chunks import CONFIG_ID, LEGACY_CONFIG_ID, corpus_fingerprint, make_chunks
from backend.app.persistence.database import Database


class IndexNotReady(RuntimeError):
    pass


class ManualIndex:
    def __init__(self, path: Path, database: Database, manuals_dir: Path):
        self.path, self.database, self.manuals_dir = path, database, manuals_dir

    def client(self):
        return chromadb.PersistentClient(path=str(self.path), settings=ChromaSettings(anonymized_telemetry=False))

    def active(self) -> dict | None:
        with self.database.transaction() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS manual_index (
                slot INTEGER PRIMARY KEY CHECK (slot = 1), collection_name TEXT NOT NULL,
                fingerprint TEXT NOT NULL, config_id TEXT NOT NULL, chunk_count INTEGER NOT NULL
            )""")
            row = connection.execute("SELECT * FROM manual_index WHERE slot = 1").fetchone()
            return dict(row) if row else None

    def collection(self):
        active = self.active()
        if active is None:
            raise IndexNotReady("Manual index is not ready. Run python -m scripts.ingest_manuals first.")
        # Recheck source hashes and the configuration before using old vectors.
        chunks = make_chunks(self.manuals_dir)
        if active["config_id"] != CONFIG_ID or active["fingerprint"] != corpus_fingerprint(chunks):
            raise IndexNotReady("Sources or embedding configuration changed. V1 requires the reviewed static manuals.")
        collection = self.client().get_collection(active["collection_name"], embedding_function=None)
        if collection.count() != active["chunk_count"]:
            raise IndexNotReady("Manual index is incomplete; review local index state before querying.")
        return collection

    def ingest(self, embedder, *, include_safety_upgrade: bool = False) -> tuple[str, int]:
        chunks = make_chunks(self.manuals_dir)  # Validate every source before any API call.
        fingerprint = corpus_fingerprint(chunks)
        active = self.active()
        if active:
            if active["fingerprint"] != fingerprint or active["config_id"] != CONFIG_ID:
                if not (include_safety_upgrade and active["config_id"] == LEGACY_CONFIG_ID):
                    raise ValueError("Index configuration changed; use the reviewed --include-safety upgrade for the original index.")
            else:
                self.collection()  # Do not silently skip a damaged local index.
                return "unchanged", len(chunks)
        vectors = embedder.embed([chunk.text for chunk in chunks])
        if len(vectors) != len(chunks):
            raise ValueError("Embedding count does not match the source sections.")
        name = "manuals_" + uuid4().hex
        client = self.client()
        collection = client.create_collection(name, embedding_function=None,
                                              configuration={"hnsw": {"space": "cosine"}},
                                              metadata={"config_id": CONFIG_ID, "fingerprint": fingerprint})
        try:
            collection.add(ids=[c.id for c in chunks], documents=[c.text for c in chunks],
                           metadatas=[c.metadata for c in chunks], embeddings=vectors)
            if collection.count() != len(chunks):
                raise ValueError("Chroma did not store every section.")
            with self.database.transaction() as connection:
                if active:
                    # Compare-and-swap the known previous snapshot only after
                    # every new record succeeds. Failed upgrades preserve it.
                    cursor = connection.execute(
                        "UPDATE manual_index SET collection_name=?, fingerprint=?, config_id=?, chunk_count=? "
                        "WHERE slot=1 AND collection_name=? AND config_id=?",
                        (name, fingerprint, CONFIG_ID, len(chunks), active["collection_name"], LEGACY_CONFIG_ID))
                    if cursor.rowcount != 1:
                        raise ValueError("Active index changed during the upgrade; retry after review.")
                else:
                    connection.execute("INSERT OR IGNORE INTO manual_index VALUES (1, ?, ?, ?, ?)",
                                       (name, fingerprint, CONFIG_ID, len(chunks)))
        except BaseException:
            # Leave the active pointer untouched on failure. If cleanup itself
            # fails, the orphan remains inactive and is never served.
            try:
                client.delete_collection(name)
            except Exception:
                pass
            raise
        return "indexed", len(chunks)
