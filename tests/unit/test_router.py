"""Offline source routing checks, including provider failures and uncertainty."""

import unittest
from unittest.mock import Mock

from backend.app.retrieval.router import DOCUMENT_TYPES, RouteDraft, SourceRouter, validated_route


class RouterTests(unittest.TestCase):
    def test_single_and_multiple_categories_are_preserved(self):
        for categories in (["safety"], ["maintenance", "quality"]):
            decision = validated_route(RouteDraft(document_types=categories, uncertain=False))
            self.assertEqual(set(decision.document_types), set(categories))
            self.assertIsNone(decision.fallback_reason)

    def test_uncertainty_searches_all_three_even_if_model_suggests_one(self):
        for categories in (["quality"], []):
            decision = validated_route(RouteDraft(document_types=categories, uncertain=True))
            self.assertEqual(decision.document_types, DOCUMENT_TYPES)
            self.assertEqual(decision.fallback_reason, "uncertain")

    def test_empty_or_missing_result_falls_back(self):
        for draft in (None, RouteDraft(document_types=[], uncertain=False)):
            self.assertEqual(validated_route(draft).document_types, DOCUMENT_TYPES)

    def fake_router(self):
        router = SourceRouter.__new__(SourceRouter)
        router.model = "gpt-6-luna"
        router.client = Mock()
        return router

    def test_regular_luna_structured_output_is_used(self):
        router = self.fake_router()
        router.client.responses.parse.return_value = Mock(status="completed", output_parsed=RouteDraft(document_types=["quality"], uncertain=False))
        result = router.route("Can this lot ship?", [])
        self.assertEqual(result.document_types, ("quality",))
        call = router.client.responses.parse.call_args.kwargs
        self.assertEqual(call["model"], "gpt-6-luna")
        self.assertIs(call["text_format"], RouteDraft)
        self.assertFalse(call["store"])

    def test_provider_error_or_incomplete_output_falls_back_safely(self):
        router = self.fake_router()
        router.client.responses.parse.side_effect = RuntimeError("private diagnostic")
        decision = router.route("question", [])
        self.assertEqual(decision.document_types, DOCUMENT_TYPES)
        self.assertEqual(decision.fallback_reason, "router_unavailable")
        router.client.responses.parse.side_effect = None
        router.client.responses.parse.return_value = Mock(status="incomplete")
        self.assertEqual(router.route("question", []).document_types, DOCUMENT_TYPES)
