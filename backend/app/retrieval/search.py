"""Exact-code plus semantic retrieval, always filtered by an authorized machine."""

import re

from backend.app.ingestion.chunks import CONFIG_ID
from backend.app.retrieval.router import DOCUMENT_TYPES

ALARM = re.compile(r"\bE\d{3}\b", re.I)


class RetrievalIsolationError(RuntimeError):
    pass


class Retriever:
    def __init__(self, index, embedder):
        self.index, self.embedder = index, embedder

    def retrieve(self, machine_id: str, question: str, document_types=None) -> list[dict]:
        # Authorization is performed by the route before this method is called.
        # Independently enforce known IDs and machine metadata at this boundary.
        if machine_id not in {"MX-101", "PR-202", "PK-303"}:
            raise RetrievalIsolationError("A known, authorized machine is required.")
        categories = tuple(document_types) if document_types is not None else DOCUMENT_TYPES
        if not categories or not set(categories).issubset(DOCUMENT_TYPES):
            raise RetrievalIsolationError("Unrecognized source categories.")
        collection = self.index.collection()
        # Model output is only a validated label list, never an executable filter.
        scope = {"$and": [{"machine_id": machine_id}, {"document_type": {"$in": list(categories)}}]}
        codes = set(ALARM.findall(question.upper()))
        candidates = []
        if codes:
            # There are only 20 sections per machine. Fetch that filtered subset
            # and match complete code tokens; E101 must not match E1010.
            rows = collection.get(where=scope, include=["documents", "metadatas"])
            for chunk_id, text, metadata in zip(rows["ids"], rows["documents"], rows["metadatas"]):
                if codes.intersection(ALARM.findall(text.upper())):
                    candidates.append((chunk_id, text, metadata, "exact_code"))
            # Generic safety discussions mention all codes. Keep actual machine
            # alarm guidance ahead of those mentions; semantic search still
            # searches every eligible category within the machine boundary.
            category_order = {"maintenance": 0, "quality": 1, "safety": 2}
            candidates.sort(key=lambda row: (category_order[row[2]["document_type"]], row[2]["filename"],
                                              row[2]["pdf_page_number"], row[2]["section_heading"]))
        query = self.embedder.embed([question])[0]
        result = collection.query(query_embeddings=[query], where=scope, n_results=4,
                                  include=["documents", "metadatas"])
        candidates.extend((chunk_id, text, metadata, "semantic") for chunk_id, text, metadata
                          in zip(result["ids"][0], result["documents"][0], result["metadatas"][0]))
        evidence, seen = [], set()
        for chunk_id, text, metadata, method in candidates:
            if (metadata["machine_id"] != machine_id or metadata["index_config_id"] != CONFIG_ID
                    or metadata["document_type"] not in categories):
                raise RetrievalIsolationError("Retrieved source metadata failed isolation validation.")
            if chunk_id not in seen and len(evidence) < 4:
                seen.add(chunk_id)
                evidence.append({"chunk_id": chunk_id, "passage": text,
                                 "metadata": metadata, "retrieval_method": method})
        return evidence
