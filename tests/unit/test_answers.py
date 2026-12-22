"""Citation checks are deterministic; model compliance is evaluated separately."""

import unittest

from backend.app.generation.answers import CitationError, validate_draft
from backend.app.ingestion.chunks import make_chunks
from backend.app.schemas.chat import ABSTENTION, AnswerDraft, ClaimDraft


class CitationTests(unittest.TestCase):
    def setUp(self):
        chunk = next(c for c in make_chunks() if c.metadata["document_id"] == "MNT-MX101"
                     and c.metadata["section_heading"].startswith("2."))
        self.evidence = [{"chunk_id": chunk.id, "passage": chunk.text, "metadata": chunk.metadata,
                          "retrieval_method": "exact_code"}]

    def draft(self, sources):
        return AnswerDraft(status="answered", claims=[ClaimDraft(text="Lid interlock not proved.", source_ids=sources)],
                           missing_information=[], clarifying_question=None)

    def test_valid_citation_resolves_to_actual_passage(self):
        answer = validate_draft(self.draft(["S1"]), self.evidence, "MX-101")
        self.assertEqual(answer.sources[0].chunk_id, self.evidence[0]["chunk_id"])
        self.assertEqual(answer.sources[0].metadata.pdf_page_number, 1)

    def test_unknown_and_missing_citations_are_rejected(self):
        for sources in (["S999"], []):
            with self.assertRaises(CitationError):
                validate_draft(self.draft(sources), self.evidence, "MX-101")

    def test_other_machine_evidence_is_rejected(self):
        with self.assertRaises(CitationError):
            validate_draft(self.draft(["S1"]), self.evidence, "PR-202")

    def test_abstention_uses_exact_required_message(self):
        draft = AnswerDraft(status="abstained", claims=[], missing_information=[], clarifying_question=None)
        self.assertEqual(validate_draft(draft, self.evidence, "MX-101").message, ABSTENTION)

    def test_partial_answer_separates_supported_and_missing_information(self):
        draft = self.draft(["S1"])
        draft.status = "partial"
        with self.assertRaises(CitationError):
            validate_draft(draft, self.evidence, "MX-101")
        draft.missing_information = ["The requested bolt torque was not established."]
        self.assertEqual(validate_draft(draft, self.evidence, "MX-101").status, "partial")
