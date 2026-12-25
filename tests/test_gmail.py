import base64
import tempfile
import unittest
from email import message_from_bytes
from pathlib import Path

from research_agent.config import Settings
from research_agent.gmail import GmailError, GmailService, build_raw_message


class GmailTests(unittest.TestCase):
    def approved_lead(self):
        return {
            "status": "approved",
            "email": "person@example.org",
            "draft_subject": "Research opportunity",
            "draft_body": "Hello, I would like to discuss this research role.",
            "sample": "Original sample",
        }

    def test_raw_message_contains_recipient_and_subject(self):
        raw = build_raw_message(self.approved_lead())
        message = message_from_bytes(base64.urlsafe_b64decode(raw))
        self.assertEqual(message["To"], "person@example.org")
        self.assertEqual(message["Subject"], "Research opportunity")
        body = message.get_payload(decode=True).decode("utf-8")
        self.assertIn("discuss this research role", body)
        self.assertIn("Research sample (not client work):", body)
        self.assertIn("Original sample", body)

    def test_unapproved_message_is_refused(self):
        lead = self.approved_lead()
        lead["status"] = "draft_ready"
        with self.assertRaises(GmailError):
            build_raw_message(lead)

    def test_header_injection_is_refused(self):
        lead = self.approved_lead()
        lead["draft_subject"] = "Hello\nBcc: someone@example.org"
        with self.assertRaises(GmailError):
            build_raw_message(lead)

    def test_token_files_are_owner_only(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                gmail_token_path=Path(directory) / "tokens.json",
                oauth_state_path=Path(directory) / "state.json",
            )
            service = GmailService(settings)
            service._write_json(settings.gmail_token_path, {"access_token": "secret"})
            self.assertEqual(settings.gmail_token_path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
