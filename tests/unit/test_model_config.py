"""Model settings and metadata failures are tested without a real API key."""

import os
import unittest
from unittest.mock import patch

import httpx

from backend.app.core.config import OpenAISettings, load_openai_settings
from scripts.check_models import check_model_access


class ModelConfigTests(unittest.TestCase):
    @patch("backend.app.core.config.load_dotenv")
    def test_missing_key_has_clear_error_without_affecting_login(self, dotenv):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=True):
            with self.assertRaisesRegex(ValueError, "Add OPENAI_API_KEY"):
                load_openai_settings()

    def test_key_is_not_in_settings_representation(self):
        self.assertNotIn("test-secret", repr(OpenAISettings("test-secret")))

    def test_only_the_exact_chosen_models_are_checked(self):
        requests = []
        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={"id": request.url.path.split("/")[-1]})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            models = check_model_access(OpenAISettings("test-secret"), client)
        self.assertEqual(models, ["text-embedding-3-small", "gpt-6.1-sol", "gpt-6-luna"])
        self.assertTrue(all(request.method == "GET" and not request.content for request in requests))
        self.assertTrue(all(request.url.host == "api.openai.com" for request in requests))

    def test_provider_errors_do_not_expose_key_or_response_body(self):
        for status in (401, 403, 404, 429, 500):
            with self.subTest(status=status):
                transport = httpx.MockTransport(lambda request: httpx.Response(status, text="sensitive-body"))
                with httpx.Client(transport=transport) as client:
                    with self.assertRaises(ValueError) as error:
                        check_model_access(OpenAISettings("test-secret"), client)
                self.assertNotIn("test-secret", str(error.exception))
                self.assertNotIn("sensitive-body", str(error.exception))

    def test_network_failure_has_clear_error(self):
        def offline(request):
            raise httpx.ConnectError("internal diagnostic", request=request)
        with httpx.Client(transport=httpx.MockTransport(offline)) as client:
            with self.assertRaisesRegex(ValueError, "Cannot reach OpenAI"):
                check_model_access(OpenAISettings("test-secret"), client)


if __name__ == "__main__":
    unittest.main()
