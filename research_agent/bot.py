"""Telegram operator interface and optional discovery scheduler."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable

from .ai import AIError, NIMClient
from .config import ConfigError, Settings
from .discovery import ScanResult, scan_sources
from .gmail import EMAIL_PATTERN, GmailError, GmailService
from .store import StateError, Store, StoreError
from .telegram import TelegramClient, TelegramError, chunk_text


HELP_TEXT = """Research Source Agent

/scan - discover matching public job/feed listings
/leads - list saved leads
/prepare LEAD_ID - create an AI email, sample, and optional terms
/draft LEAD_ID - review the generated email
/sample LEAD_ID - review the research sample
/terms LEAD_ID - show or generate negotiation options
/approve LEAD_ID - approve the draft (does not send)
/send LEAD_ID - send only an approved draft through Gmail
/reject LEAD_ID - reject a lead
/setemail LEAD_ID EMAIL - save an email you verified yourself
/schedule on|off|status - control automatic discovery only
/status - non-secret configuration and pipeline status
/help - show this message

Safety: no email is sent without your explicit approval. Automatic scans do not send email."""


class AgentBot:
    def __init__(
        self,
        settings: Settings,
        *,
        store: Store | None = None,
        telegram_client: TelegramClient | None = None,
        ai_client: NIMClient | None = None,
        gmail_service: GmailService | None = None,
        scanner: Callable[[Settings], ScanResult] | None = None,
    ):
        self.settings = settings
        self.store = store or Store(settings.database_path)
        self.telegram = telegram_client or (
            TelegramClient(settings.telegram_bot_token, timeout=max(35, settings.request_timeout_seconds + 10))
            if settings.telegram_bot_token
            else None
        )
        self.ai = ai_client or NIMClient(settings)
        self.gmail = gmail_service or GmailService(settings)
        self.scanner = scanner or scan_sources
        self.stop_event = threading.Event()
        self._scan_lock = threading.Lock()
        self._next_scan = 0.0
        self._scheduler_thread = threading.Thread(
            target=self._scheduler_loop, name="discovery-scheduler", daemon=True
        )

    def run(self) -> None:
        if self.telegram is None:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not configured")
        if not self.settings.allowed_chat_ids:
            raise ConfigError("Set TELEGRAM_ALLOWED_CHAT_IDS to your Telegram chat ID")
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        self._scheduler_thread.start()
        offset: int | None = None
        logging.info("Agent bot started with %d authorized chat(s)", len(self.settings.allowed_chat_ids))
        try:
            while not self.stop_event.is_set():
                try:
                    updates = self.telegram.get_updates(offset)
                except Exception as exc:
                    # Keep the long-poll process alive through transient network and
                    # malformed-update errors; systemd remains the final supervisor.
                    logging.error("Telegram polling error: %s", exc)
                    self.stop_event.wait(5)
                    continue
                if updates:
                    offset = max(int(update.get("update_id", 0)) for update in updates) + 1
                for update in updates:
                    try:
                        self.handle_update(update)
                    except Exception as exc:  # keep the long-poll process alive
                        logging.exception("Update handling failed")
                        chat_id = self._update_chat_id(update)
                        if chat_id in self.settings.allowed_chat_ids:
                            self._reply(chat_id, f"Error: {exc}")
        except KeyboardInterrupt:
            logging.info("Stopping agent bot")
        finally:
            self.stop_event.set()
            self._scheduler_thread.join(timeout=5)

    def stop(self) -> None:
        self.stop_event.set()

    @staticmethod
    def _update_chat_id(update: dict[str, Any]) -> int | None:
        message = update.get("message") or (update.get("callback_query") or {}).get("message") or {}
        chat = message.get("chat") or {}
        value = chat.get("id")
        return int(value) if value is not None else None

    def _authorized(self, chat_id: int | None) -> bool:
        return chat_id is not None and chat_id in self.settings.allowed_chat_ids

    def handle_update(self, update: dict[str, Any]) -> None:
        callback = update.get("callback_query")
        if callback:
            chat_id = self._update_chat_id(update)
            if not self._authorized(chat_id):
                return
            callback_id = str(callback.get("id", ""))
            if callback_id and self.telegram:
                self.telegram.answer_callback_query(callback_id)
            data = str(callback.get("data", ""))
            self._handle_callback(int(chat_id), data)
            return
        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat_id = self._update_chat_id(update)
        if not self._authorized(chat_id):
            return
        text = str(message.get("text", "")).strip()
        if text.startswith("/"):
            self._handle_command(int(chat_id), text)

    def _handle_command(self, chat_id: int, text: str) -> None:
        try:
            parts = text.split()
            command = parts[0].split("@", 1)[0].lower()
            argument = parts[1] if len(parts) > 1 else ""
            if command in {"/start", "/help"}:
                self._reply(chat_id, HELP_TEXT)
            elif command == "/status":
                self._status(chat_id)
            elif command == "/scan":
                result = self.scan()
                error_note = f"\nFeed warnings: {len(result['errors'])}" if result["errors"] else ""
                self._reply(
                    chat_id,
                    f"Scan complete: {result['found']} matching listing(s), {result['new']} new lead(s).{error_note}",
                )
            elif command in {"/leads", "/pipeline"}:
                self._leads(chat_id, argument or None)
            elif command == "/prepare":
                self._prepare(chat_id, self._required_argument(argument, "LEAD_ID"))
            elif command == "/draft":
                self._draft(chat_id, self._required_argument(argument, "LEAD_ID"))
            elif command == "/sample":
                self._sample(chat_id, self._required_argument(argument, "LEAD_ID"))
            elif command == "/terms":
                self._terms(chat_id, self._required_argument(argument, "LEAD_ID"))
            elif command == "/approve":
                lead = self.store.approve(self._required_argument(argument, "LEAD_ID"))
                self.store.record_event(lead["id"], "operator_approved", "Telegram approval")
                self._reply(chat_id, f"Approved {lead['id']}. Use /send {lead['id']} when you are ready.")
            elif command == "/reject":
                lead = self.store.reject(self._required_argument(argument, "LEAD_ID"))
                self._reply(chat_id, f"Rejected {lead['id']}.")
            elif command == "/setemail":
                if len(parts) < 3:
                    raise ValueError("Usage: /setemail LEAD_ID EMAIL")
                self._setemail(chat_id, parts[1], " ".join(parts[2:]))
            elif command == "/send":
                self._send(chat_id, self._required_argument(argument, "LEAD_ID"))
            elif command == "/schedule":
                self._schedule(chat_id, argument or "status")
            else:
                self._reply(chat_id, "Unknown command. Use /help.")
        except (AIError, GmailError, StateError, StoreError, TelegramError, ConfigError, ValueError) as exc:
            self._reply(chat_id, f"Error: {exc}")

    @staticmethod
    def _required_argument(value: str, name: str) -> str:
        if not value:
            raise ValueError(f"Usage requires {name}")
        return value

    def _reply(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        if self.telegram is None:
            return
        chunks = chunk_text(text or " ")
        for index, chunk in enumerate(chunks):
            self.telegram.send_message(
                chat_id,
                chunk,
                reply_markup=reply_markup if index == len(chunks) - 1 else None,
            )

    def _status(self, chat_id: int) -> None:
        status = self.settings.as_doctor_dict()
        counts = self.store.counts()
        count_text = ", ".join(f"{key}: {value}" for key, value in sorted(counts.items())) or "no leads"
        self._reply(
            chat_id,
            "\n".join(
                (
                    "Agent status",
                    f"NVIDIA key: {'configured' if status['nvidia_configured'] else 'missing'}",
                    f"Model: {status['nvidia_model']}",
                    f"Telegram: {'configured' if status['telegram_configured'] else 'missing'}",
                    f"Gmail OAuth: {'configured' if status['gmail_oauth_configured'] else 'missing'}",
                    f"Gmail token file: {'present' if status['gmail_token_exists'] else 'missing'}",
                    f"Profile: {'present' if status['profile_exists'] else 'missing'}",
                    f"Automatic discovery: {'on' if self.store.get_setting('auto_scan', str(self.settings.auto_scan).lower()) == 'true' else 'off'}",
                    f"Pipeline: {count_text}",
                )
            ),
        )

    def scan(self) -> dict[str, Any]:
        with self._scan_lock:
            result = self.scanner(self.settings)
            new_count = 0
            for listing in result.listings:
                _, inserted = self.store.upsert_lead(listing)
                new_count += int(inserted)
            self.store.record_event(None, "scan", f"found={len(result.listings)} new={new_count}")
            return {"found": len(result.listings), "new": new_count, "errors": result.errors}

    def _leads(self, chat_id: int, status: str | None) -> None:
        leads = self.store.list_leads(status=status, limit=12)
        if not leads:
            self._reply(chat_id, "No leads found. Use /scan first.")
            return
        lines = [
            f"Lead {lead['id']} | {lead['status']}\n{lead['title']}\n{lead['source']} | {lead['url']}"
            for lead in leads
        ]
        self._reply(chat_id, "\n\n".join(lines))

    def _prepare(self, chat_id: int, lead_id: str) -> None:
        lead = self.store.require_lead(lead_id)
        if lead["status"] == "sent":
            raise StateError("This lead has already been sent")
        profile = self.settings.read_profile()
        prepared = self.ai.prepare_lead(lead, profile)
        updated = self.store.update_lead(
            lead_id,
            draft_subject=prepared["subject"],
            draft_body=prepared["body"],
            sample=prepared["sample"],
            terms=json.dumps(prepared["terms"], ensure_ascii=False),
            status="draft_ready",
            last_error="",
        )
        self.store.record_event(lead_id, "draft_prepared", "AI draft requires owner approval")
        self._draft(chat_id, lead_id, updated=updated, show_keyboard=True)

    def _draft(
        self,
        chat_id: int,
        lead_id: str,
        *,
        updated: dict[str, Any] | None = None,
        show_keyboard: bool = False,
    ) -> None:
        lead = updated or self.store.require_lead(lead_id)
        if not lead["draft_subject"] or not lead["draft_body"]:
            raise StateError("No draft yet; use /prepare LEAD_ID first")
        keyboard = None
        if show_keyboard:
            keyboard = {
                "inline_keyboard": [
                    [{"text": "Approve draft", "callback_data": f"lead:{lead_id}:approve"}],
                    [
                        {"text": "View sample", "callback_data": f"lead:{lead_id}:sample"},
                        {"text": "Send email", "callback_data": f"lead:{lead_id}:send"},
                    ],
                ]
            }
        text = (
            f"Lead {lead_id} | {lead['status']}\n"
            f"Source: {lead['source']} | {lead['url']}\n"
            f"Subject: {lead['draft_subject']}\n\n{lead['draft_body']}"
        )
        if lead["sample"]:
            text += "\n\nThe approved email will also include this clearly labeled sample (not client work):\n" + lead["sample"]
        self._reply(chat_id, text, keyboard)

    def _sample(self, chat_id: int, lead_id: str) -> None:
        lead = self.store.require_lead(lead_id)
        if not lead["sample"]:
            raise StateError("No sample yet; use /prepare LEAD_ID first")
        self._reply(chat_id, f"Research sample for {lead_id} (sample, not client work):\n\n{lead['sample']}")

    @staticmethod
    def _parse_terms(lead: dict[str, Any]) -> list[dict[str, str]]:
        try:
            value = json.loads(lead.get("terms") or "[]")
        except json.JSONDecodeError:
            return []
        return value if isinstance(value, list) else []

    def _terms(self, chat_id: int, lead_id: str) -> None:
        lead = self.store.require_lead(lead_id)
        terms = self._parse_terms(lead)
        if not terms:
            profile = self.settings.read_profile()
            terms = self.ai.generate_terms(lead, profile)
            lead = self.store.update_lead(lead_id, terms=json.dumps(terms, ensure_ascii=False))
        if not terms:
            raise StateError("No negotiation options are available")
        lines = [f"Optional terms for {lead_id} (not commitments):"]
        lines.extend(f"{index}. {term.get('label', 'Option')}: {term.get('offer', '')}" for index, term in enumerate(terms, 1))
        self._reply(chat_id, "\n".join(lines))

    def _setemail(self, chat_id: int, lead_id: str, email: str) -> None:
        email = email.strip()
        if not EMAIL_PATTERN.fullmatch(email) or any(character in email for character in "\r\n"):
            raise ValueError("Enter a valid email address")
        lead = self.store.require_lead(lead_id)
        if lead["status"] in {"approved", "sent"}:
            raise StateError("Cannot change the recipient after approval; prepare a new draft first")
        self.store.update_lead(lead_id, email=email)
        self.store.record_event(lead_id, "email_verified_by_owner", email)
        self._reply(chat_id, f"Saved the owner-verified email for {lead_id}. Review the draft again before sending.")

    def _send(self, chat_id: int, lead_id: str) -> None:
        lead = self.store.require_lead(lead_id)
        if lead["status"] != "approved":
            raise StateError("Approve the draft with /approve LEAD_ID before sending")
        message_id = self.gmail.send_lead(lead)
        self.store.mark_sent(lead_id, message_id)
        self._reply(chat_id, f"Sent {lead_id} through Gmail. Message ID: {message_id}")

    def _schedule(self, chat_id: int, action: str) -> None:
        action = action.lower()
        if action == "status":
            enabled = self.store.get_setting("auto_scan", str(self.settings.auto_scan).lower()) == "true"
            self._reply(chat_id, f"Automatic discovery is {'on' if enabled else 'off'}. It never sends email.")
            return
        if action not in {"on", "off"}:
            raise ValueError("Usage: /schedule on, /schedule off, or /schedule status")
        enabled = action == "on"
        self.store.set_setting("auto_scan", str(enabled).lower())
        if enabled:
            self._next_scan = 0.0
        self._reply(chat_id, f"Automatic discovery {'enabled' if enabled else 'disabled'}. Sending still requires approval.")

    def _handle_callback(self, chat_id: int, data: str) -> None:
        try:
            parts = data.split(":", 2)
            if len(parts) != 3 or parts[0] != "lead":
                raise ValueError("Invalid action")
            _, lead_id, action = parts
            if action == "approve":
                lead = self.store.approve(lead_id)
                self._reply(chat_id, f"Approved {lead_id}. Use /send {lead_id} when ready.")
            elif action == "sample":
                self._sample(chat_id, lead_id)
            elif action == "send":
                self._send(chat_id, lead_id)
            elif action == "terms":
                self._terms(chat_id, lead_id)
            elif action == "reject":
                self.store.reject(lead_id)
                self._reply(chat_id, f"Rejected {lead_id}.")
            else:
                raise ValueError("Unknown action")
        except (AIError, GmailError, StateError, StoreError, TelegramError, ValueError) as exc:
            self._reply(chat_id, f"Error: {exc}")

    def _scheduler_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                enabled = self.store.get_setting("auto_scan", str(self.settings.auto_scan).lower()) == "true"
                if enabled and time.monotonic() >= self._next_scan:
                    result = self.scan()
                    logging.info(
                        "Scheduled scan found=%s new=%s warnings=%s",
                        result["found"],
                        result["new"],
                        len(result["errors"]),
                    )
                    self._next_scan = time.monotonic() + self.settings.scan_interval_minutes * 60
                elif not enabled:
                    self._next_scan = 0.0
            except Exception:
                logging.exception("Scheduled discovery failed")
            self.stop_event.wait(15)
