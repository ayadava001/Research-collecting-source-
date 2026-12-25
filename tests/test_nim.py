import json
import unittest
from unittest.mock import patch

from research_agent.ai import AIError, NIMClient
from research_agent.config import Settings


class NIMClientTests(unittest.TestCase):
    def test_exact_model_and_hosted_endpoint_are_used(self):
        settings = Settings(nvidia_api_key="test-key")
        captured = {}

        def fake_request(method, url, **kwargs):
            captured["method"] = method
            captured["url"] = url
            captured["payload"] = kwargs["payload"]
            captured["headers"] = kwargs["headers"]
            return 200, {}, json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()

        with patch("research_agent.ai.http_request", fake_request):
            result = NIMClient(settings).chat([{"role": "user", "content": "Hello"}])
        self.assertEqual(result, "ok")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["url"], "https://integrate.api.nvidia.com/v1/chat/completions")
        self.assertEqual(captured["payload"]["model"], "moonshotai/kimi-k3.1-pro")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer test-key")

    def test_missing_key_fails_before_network(self):
        with patch("research_agent.ai.http_request") as request:
            with self.assertRaises(AIError):
                NIMClient(Settings(nvidia_api_key="")).chat([])
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
