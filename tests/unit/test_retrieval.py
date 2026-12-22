"""Real local Chroma tests with fake vectors; no paid requests in unit tests."""

from pathlib import Path
import tempfile
import unittest

from backend.app.ingestion.chunks import CONFIG_ID, DIMENSIONS, LEGACY_CONFIG_ID, make_chunks
from backend.app.ingestion.extract import MANUALS_DIR
from backend.app.persistence.database import Database
from backend.app.retrieval.index import ManualIndex
from backend.app.retrieval.search import Retriever, RetrievalIsolationError


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        # Deliberately constant vectors: these tests check exact-code behavior,
        # metadata filters and publication, not semantic relevance quality.
        return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        path = Path(self.temp.name)
        self.index = ManualIndex(path / "chroma", Database(path / "app.sqlite3"), MANUALS_DIR)
        self.embedder = FakeEmbedder()

    def test_chunk_ids_are_stable_and_provenance_survives(self):
        first, second = make_chunks(), make_chunks()
        self.assertEqual([c.id for c in first], [c.id for c in second])
        self.assertEqual(len(set(c.id for c in first)), 60)
        self.assertTrue(all(c.metadata["index_config_id"] == CONFIG_ID for c in first))
        self.assertTrue(all(c.metadata["pdf_page_number"] in (1, 2) for c in first))

    def test_same_error_is_retrieved_only_for_selected_machine(self):
        self.index.ingest(self.embedder)
        retriever = Retriever(self.index, self.embedder)
        expected = {"MX-101": "Lid interlock not proved", "PR-202": "Lubrication pressure low",
                    "PK-303": "Seal jaw temperature low"}
        for machine, meaning in expected.items():
            sources = retriever.retrieve(machine, "What does E101 mean?")
            self.assertLessEqual(len(sources), 4)
            self.assertTrue(all(s["metadata"]["machine_id"] == machine for s in sources))
            self.assertIn(meaning, sources[0]["passage"])
            self.assertEqual(sources[0]["retrieval_method"], "exact_code")

    def test_duplicate_ingestion_does_not_embed_again(self):
        self.assertEqual(self.index.ingest(self.embedder), ("indexed", 60))
        before = self.index.active()
        self.assertEqual(self.index.ingest(self.embedder), ("unchanged", 60))
        self.assertEqual(self.embedder.calls, 1)
        self.assertEqual(self.index.active(), before)

    def test_failed_embedding_never_publishes_an_index(self):
        class FailedEmbedder:
            def embed(self, texts):
                raise RuntimeError("simulated provider failure")
        with self.assertRaisesRegex(RuntimeError, "provider failure"):
            self.index.ingest(FailedEmbedder())
        self.assertIsNone(self.index.active())

    def test_partial_chroma_write_is_not_activated(self):
        class BadDimensions:
            def embed(self, texts):
                return [[1.0] if index else [] for index, _ in enumerate(texts)]
        with self.assertRaises(Exception):
            self.index.ingest(BadDimensions())
        self.assertIsNone(self.index.active())

    def test_unknown_machine_is_rejected_before_query(self):
        with self.assertRaises(RetrievalIsolationError):
            Retriever(self.index, self.embedder).retrieve("unknown", "E101")
        self.assertEqual(self.embedder.calls, 0)

    def test_failed_safety_upgrade_keeps_previous_index_pointer(self):
        self.index.active()  # Initialize the pointer table without publishing.
        with self.index.database.transaction() as connection:
            connection.execute("INSERT INTO manual_index VALUES (1, ?, ?, ?, ?)",
                               ("previous_collection", "previous_fingerprint", LEGACY_CONFIG_ID, 45))
        before = self.index.active()
        class FailedEmbedder:
            def embed(self, texts):
                raise RuntimeError("simulated provider failure")
        with self.assertRaisesRegex(RuntimeError, "provider failure"):
            self.index.ingest(FailedEmbedder(), include_safety_upgrade=True)
        self.assertEqual(self.index.active(), before)

    def test_safety_sources_exist_only_inside_each_machine_filter(self):
        self.index.ingest(self.embedder)
        collection = self.index.collection()
        for machine in ("MX-101", "PR-202", "PK-303"):
            rows = collection.get(where={"$and": [{"machine_id": machine}, {"document_type": "safety"}]},
                                  include=["documents", "metadatas"])
            self.assertEqual(len(rows["ids"]), 5)
            self.assertTrue(all(m["document_id"] == "SAF-001" for m in rows["metadatas"]))
            for passage in rows["documents"]:
                for other in {"MX-101", "PR-202", "PK-303"} - {machine}:
                    self.assertNotIn(other, passage)

    def test_category_filter_combines_with_machine_filter(self):
        self.index.ingest(self.embedder)
        retriever = Retriever(self.index, self.embedder)
        for category in ("safety", "maintenance", "quality"):
            sources = retriever.retrieve("MX-101", "What should I check?", document_types=[category])
            self.assertTrue(sources)
            self.assertLessEqual(len(sources), 4)
            self.assertTrue(all(s["metadata"]["document_type"] == category for s in sources))
            self.assertTrue(all(s["metadata"]["machine_id"] == "MX-101" for s in sources))

    def test_arbitrary_router_filters_are_rejected(self):
        with self.assertRaises(RetrievalIsolationError):
            Retriever(self.index, self.embedder).retrieve("MX-101", "E101", document_types=["all-machines"])
