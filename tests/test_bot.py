import tempfile
import unittest
from pathlib import Path

from research_agent.bot import AgentBot
from research_agent.config import Settings
from research_agent.store import StateError, Store


class FakeTelegram:
    def __init__(self):
        self.messages = []
        self.callbacks = []

    def send_message(self, chat_id, text, reply_markup=None):
        self.messages.append((chat_id, text, reply_markup))

    def answer_callback_query(self, callback_query_id):
        self.callbacks.append(callback_query_id)


class FakeGmail:
    def __init__(self):
        self.calls = []

    def send_lead(self, lead):
        self.calls.append(lead["id"])
        return "gmail-message"


class BotSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.settings = Settings(
            database_path=root / "agent.db",
            allowed_chat_ids=(123,),
            profile_path=root / "profile.txt",
        )
        self.store = Store(self.settings.database_path)
        self.telegram = FakeTelegram()
        self.gmail = FakeGmail()
        self.bot = AgentBot(
            self.settings,
            store=self.store,
            telegram_client=self.telegram,
            ai_client=object(),
            gmail_service=self.gmail,
            scanner=lambda settings: None,
        )
        lead, _ = self.store.upsert_lead(
            {
                "source": "Test",
                "source_url": "https://example.com/feed",
                "title": "Research role",
                "url": "https://example.com/jobs/1",
                "email": "person@acme.test",
            }
        )
        self.lead_id = lead["id"]
        self.store.update_lead(
            self.lead_id,
            draft_subject="Subject",
            draft_body="Body",
            sample="Original sample",
            status="draft_ready",
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def test_unauthorized_chat_cannot_send(self):
        self.bot.handle_update(
            {"update_id": 1, "message": {"chat": {"id": 999}, "text": f"/send {self.lead_id}"}}
        )
        self.assertEqual(self.gmail.calls, [])

    def test_unapproved_lead_cannot_send(self):
        with self.assertRaises(StateError):
            self.bot._send(123, self.lead_id)
        self.assertEqual(self.gmail.calls, [])

    def test_approved_lead_sends_and_is_marked_sent(self):
        self.store.approve(self.lead_id)
        self.bot._send(123, self.lead_id)
        self.assertEqual(self.gmail.calls, [self.lead_id])
        self.assertEqual(self.store.require_lead(self.lead_id)["status"], "sent")

    def test_owner_can_supply_missing_email_before_approval(self):
        self.store.update_lead(self.lead_id, email="")
        self.bot._setemail(123, self.lead_id, "verified@acme.test")
        self.assertEqual(self.store.require_lead(self.lead_id)["email"], "verified@acme.test")


if __name__ == "__main__":
    unittest.main()
