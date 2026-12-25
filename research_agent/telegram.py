"""Minimal Telegram Bot API client using long polling."""

from __future__ import annotations

from typing import Any

from .http import HttpError, decode_json_body, http_request


class TelegramError(RuntimeError):
    """Raised for Telegram API errors without leaking the bot token."""


class TelegramClient:
    def __init__(self, token: str, timeout: float = 35):
        if not token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not configured")
        self._base_url = f"https://api.telegram.org/bot{token}"
        self.timeout = timeout

    def call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        try:
            status, _, body = http_request(
                "POST",
                f"{self._base_url}/{method}",
                payload=payload or {},
                timeout=self.timeout,
                max_bytes=2_000_000,
                label=f"Telegram {method}",
            )
        except HttpError as exc:
            raise TelegramError(str(exc)) from exc
        try:
            response = decode_json_body(body, f"Telegram {method}")
        except HttpError as exc:
            raise TelegramError(str(exc)) from exc
        if status < 200 or status >= 300 or not isinstance(response, dict) or not response.get("ok"):
            description = response.get("description", "unknown error") if isinstance(response, dict) else "invalid response"
            raise TelegramError(f"Telegram {method} failed: {description}")
        return response.get("result")

    def get_updates(self, offset: int | None = None) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": 25,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            payload["offset"] = offset
        result = self.call("getUpdates", payload)
        if not isinstance(result, list):
            raise TelegramError("Telegram getUpdates returned an invalid result")
        return result

    def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        self.call("sendMessage", payload)

    def answer_callback_query(self, callback_query_id: str) -> None:
        self.call("answerCallbackQuery", {"callback_query_id": callback_query_id})


def chunk_text(text: str, limit: int = 4000) -> list[str]:
    """Split plain text into Telegram's safe message-size batches."""

    if limit < 100:
        raise ValueError("chunk limit must be at least 100")
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at < limit // 2:
            split_at = limit
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip("\n")
    if remaining or not chunks:
        chunks.append(remaining)
    return chunks
