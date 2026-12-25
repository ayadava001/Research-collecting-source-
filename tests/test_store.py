import tempfile
import unittest
from pathlib import Path

from research_agent.store import StateError, Store, make_lead_id


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tempdir.name) / "agent.db")
        self.lead = {
            "source": "Test",
            "source_url": "https://example.com/feed",
            "title": "Research role",
            "description": "A public listing",
            "url": "https://example.com/jobs/1",
            "email": "jobs@example.org",
            "tags": ["research"],
            "raw": {"title": "Research role"},
        }

    def tearDown(self):
        self.tempdir.cleanup()

    def test_upsert_deduplicates_without_resetting_status(self):
        first, inserted = self.store.upsert_lead(self.lead)
        self.assertTrue(inserted)
        self.store.update_lead(first["id"], draft_subject="Subject", draft_body="Body")
        self.store.approve(first["id"])
        second, inserted_again = self.store.upsert_lead(self.lead)
        self.assertFalse(inserted_again)
        self.assertEqual(second["status"], "approved")
        self.assertEqual(second["draft_subject"], "Subject")

    def test_approval_requires_a_draft(self):
        lead, _ = self.store.upsert_lead(self.lead)
        with self.assertRaises(StateError):
            self.store.approve(lead["id"])

    def test_send_requires_approval_and_explicit_email(self):
        lead, _ = self.store.upsert_lead(self.lead)
        with self.assertRaises(StateError):
            self.store.mark_sent(lead["id"], "message")
        self.store.update_lead(
            lead["id"], draft_subject="Subject", draft_body="Body", status="draft_ready"
        )
        self.store.approve(lead["id"])
        sent = self.store.mark_sent(lead["id"], "message")
        self.assertEqual(sent["status"], "sent")
        self.assertEqual(sent["gmail_message_id"], "message")

    def test_missing_email_cannot_be_sent(self):
        lead, _ = self.store.upsert_lead({**self.lead, "email": ""})
        self.store.update_lead(
            lead["id"], draft_subject="Subject", draft_body="Body", status="draft_ready"
        )
        self.store.approve(lead["id"])
        with self.assertRaises(StateError):
            self.store.mark_sent(lead["id"], "message")

    def test_settings_and_counts(self):
        self.store.upsert_lead(self.lead)
        self.store.set_setting("auto_scan", "true")
        self.assertEqual(self.store.get_setting("auto_scan"), "true")
        self.assertEqual(self.store.counts(), {"new": 1})

    def test_later_scan_cannot_change_approved_recipient(self):
        lead, _ = self.store.upsert_lead({**self.lead, "email": ""})
        self.store.update_lead(
            lead["id"], draft_subject="Subject", draft_body="Body", status="draft_ready"
        )
        self.store.approve(lead["id"])
        updated, inserted = self.store.upsert_lead({**self.lead, "email": "new@acme.test"})
        self.assertFalse(inserted)
        self.assertEqual(updated["email"], "")
        self.assertEqual(updated["status"], "approved")

    def test_sent_lead_cannot_be_rejected(self):
        lead, _ = self.store.upsert_lead(self.lead)
        self.store.update_lead(
            lead["id"], draft_subject="Subject", draft_body="Body", status="draft_ready"
        )
        self.store.approve(lead["id"])
        self.store.mark_sent(lead["id"], "message")
        with self.assertRaises(StateError):
            self.store.reject(lead["id"])

    def test_id_is_stable(self):
        self.assertEqual(
            make_lead_id("Test", "https://example.com/feed", "Research role"),
            make_lead_id("test", "https://example.com/feed", "research role"),
        )


if __name__ == "__main__":
    unittest.main()
