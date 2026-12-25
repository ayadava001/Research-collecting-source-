import os
import unittest
from unittest.mock import patch

from research_agent.config import ConfigError, DEFAULT_MODEL, Settings


class ConfigTests(unittest.TestCase):
    def test_exact_requested_model_is_default(self):
        self.assertEqual(DEFAULT_MODEL, "moonshotai/kimi-k3.1-pro")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(Settings.from_env().nvidia_model, DEFAULT_MODEL)

    def test_owner_ids_and_boolean_are_parsed(self):
        with patch.dict(
            os.environ,
            {"TELEGRAM_ALLOWED_CHAT_IDS": "123, -456", "AUTO_SCAN": "yes"},
            clear=True,
        ):
            settings = Settings.from_env()
        self.assertEqual(settings.allowed_chat_ids, (123, -456))
        self.assertTrue(settings.auto_scan)

    def test_invalid_owner_id_is_rejected(self):
        with patch.dict(os.environ, {"TELEGRAM_ALLOWED_CHAT_IDS": "not-a-number"}, clear=True):
            with self.assertRaises(ConfigError):
                Settings.from_env()

    def test_custom_sources_must_be_json_objects(self):
        with patch.dict(os.environ, {"SEARCH_SOURCES": "not-json"}, clear=True):
            with self.assertRaises(ConfigError):
                Settings.from_env()


if __name__ == "__main__":
    unittest.main()
