"""Gmail OAuth and send-only API integration.

The app never reads the inbox. Tokens are stored outside Git with owner-only permissions.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import secrets
import threading
import time
import webbrowser
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

from .config import Settings
from .http import HttpError, decode_json_body, http_request


GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class GmailError(RuntimeError):
    """Raised for OAuth, token, or Gmail API errors."""


def outgoing_body(lead: dict[str, Any]) -> str:
    """Include the reviewed sample transparently in the approved email body."""

    body = str(lead.get("draft_body", "")).strip()
    sample = str(lead.get("sample", "")).strip()
    if not sample:
        return body
    return body + "\n\n---\nResearch sample (not client work):\n" + sample


def build_raw_message(lead: dict[str, Any]) -> str:
    """Build a Gmail API raw message, rejecting header injection and unapproved leads."""

    if lead.get("status") != "approved":
        raise GmailError("Refusing to send: the owner has not approved this draft")
    recipient = str(lead.get("email", "")).strip()
    subject = str(lead.get("draft_subject", "")).strip()
    draft_body = str(lead.get("draft_body", "")).strip()
    body = outgoing_body(lead)
    if not EMAIL_PATTERN.fullmatch(recipient):
        raise GmailError("The lead does not have a valid explicit email address")
    if not subject or not draft_body:
        raise GmailError("The approved draft is empty")
    if any(character in recipient + subject for character in "\r\n"):
        raise GmailError("Email headers cannot contain newlines")
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body, subtype="plain", charset="utf-8")
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")


class GmailService:
    def __init__(self, settings: Settings):
        self.settings = settings

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GmailError(f"Could not read credential file {path}") from exc
        if not isinstance(value, dict):
            raise GmailError(f"Credential file {path} has an invalid format")
        return value

    @staticmethod
    def _write_json(path: Path, value: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # os.open with mode 0600 prevents tokens becoming world-readable.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False)
        os.chmod(path, 0o600)

    def _require_oauth_client(self) -> None:
        if not self.settings.gmail_client_id or not self.settings.gmail_client_secret:
            raise GmailError("GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET must be configured")

    def authorization_url(self) -> str:
        self._require_oauth_client()
        state = secrets.token_urlsafe(32)
        self._write_json(
            self.settings.oauth_state_path,
            {"state": state, "created_at": time.time()},
        )
        query = urlencode(
            {
                "client_id": self.settings.gmail_client_id,
                "redirect_uri": self.settings.gmail_redirect_uri,
                "response_type": "code",
                "scope": GMAIL_SEND_SCOPE,
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
            }
        )
        return f"{GOOGLE_AUTH_URL}?{query}"

    def exchange_code(self, code: str, state: str | None = None) -> dict[str, Any]:
        self._require_oauth_client()
        if not code.strip():
            raise GmailError("No authorization code was supplied")
        state_record = self._read_json(self.settings.oauth_state_path)
        saved_state = str(state_record.get("state", ""))
        created_at = float(state_record.get("created_at", 0) or 0)
        if not saved_state or time.time() - created_at > 600:
            raise GmailError("OAuth state is missing or expired; start gmail-auth again")
        # Manual flow permits a pasted code without the callback URL by using the
        # locally saved, single-use state. A supplied state must always match.
        if state is not None and not hmac.compare_digest(state, saved_state):
            raise GmailError("OAuth state mismatch; start gmail-auth again")
        payload = {
            "code": code.strip(),
            "client_id": self.settings.gmail_client_id,
            "client_secret": self.settings.gmail_client_secret,
            "redirect_uri": self.settings.gmail_redirect_uri,
            "grant_type": "authorization_code",
        }
        try:
            status, _, body = http_request(
                "POST",
                GOOGLE_TOKEN_URL,
                headers={"Accept": "application/json"},
                payload=payload,
                timeout=self.settings.request_timeout_seconds,
                label="Google OAuth token exchange",
            )
        except HttpError as exc:
            raise GmailError(str(exc)) from exc
        if status < 200 or status >= 300:
            raise GmailError(f"Google OAuth returned HTTP {status}")
        token_response = decode_json_body(body, "Google OAuth token exchange")
        if not isinstance(token_response, dict) or not token_response.get("access_token"):
            raise GmailError("Google OAuth did not return an access token")
        previous = self._read_json(self.settings.gmail_token_path)
        expires_in = int(token_response.get("expires_in", 3600) or 3600)
        tokens = {
            "access_token": token_response["access_token"],
            "refresh_token": token_response.get("refresh_token") or previous.get("refresh_token", ""),
            "expires_at": time.time() + expires_in,
            "scope": token_response.get("scope", GMAIL_SEND_SCOPE),
        }
        self._write_json(self.settings.gmail_token_path, tokens)
        try:
            self.settings.oauth_state_path.unlink()
        except FileNotFoundError:
            pass
        return {"authenticated": True, "has_refresh_token": bool(tokens["refresh_token"])}

    def authenticate_manual(self) -> dict[str, Any]:
        """Headless flow: open the printed URL, then paste its full callback URL."""

        url = self.authorization_url()
        print("Open this URL in your browser and approve Gmail send access:")
        print(url)
        response = input("Paste the full callback URL (or just the authorization code): ").strip()
        parsed = urlparse(response)
        params = parse_qs(parsed.query)
        if params.get("error"):
            raise GmailError(f"Google authorization failed: {params['error'][0]}")
        code = params.get("code", [None])[0]
        state = params.get("state", [None])[0]
        if not code and not parsed.scheme:
            code = response
        if not code:
            raise GmailError("Could not find a code in the pasted response")
        return self.exchange_code(code, state)

    def authenticate_interactive(self) -> dict[str, Any]:
        """Run a loopback OAuth callback server; useful with an SSH tunnel."""

        redirect = urlparse(self.settings.gmail_redirect_uri)
        if redirect.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise GmailError("Interactive auth requires a loopback redirect URI; use --manual")
        port = redirect.port or 80
        url = self.authorization_url()
        result: dict[str, Any] = {}
        service = self

        class CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
                parsed = urlparse(self.path)
                params = parse_qs(parsed.query)
                try:
                    if params.get("error"):
                        raise GmailError(f"Google authorization failed: {params['error'][0]}")
                    code = params.get("code", [None])[0]
                    state = params.get("state", [None])[0]
                    if not code:
                        raise GmailError("The callback did not contain a code")
                    result.update(service.exchange_code(code, state))
                    message = "Gmail authorization completed. You can close this window."
                    status = 200
                except Exception as exc:  # return a useful browser error, then stop
                    result["error"] = str(exc)
                    message = f"Authorization failed: {exc}"
                    status = 400
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(message.encode("utf-8"))
                threading.Thread(target=server.shutdown, daemon=True).start()

            def log_message(self, format: str, *args: Any) -> None:
                return

        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), CallbackHandler)
        except OSError as exc:
            raise GmailError(f"Could not listen on loopback port {port}: {exc}") from exc
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print("Open this URL in your browser and approve Gmail send access:")
        print(url)
        print(f"If this is a remote VM, forward port {port} with an SSH tunnel first.")
        try:
            webbrowser.open(url)
            thread.join()
        except KeyboardInterrupt:
            server.shutdown()
            thread.join()
            raise GmailError("Authorization cancelled")
        finally:
            server.server_close()
        if result.get("error"):
            raise GmailError(result["error"])
        if not result.get("authenticated"):
            raise GmailError("Authorization did not complete")
        return result

    def status(self) -> dict[str, Any]:
        tokens = self._read_json(self.settings.gmail_token_path)
        return {
            "authenticated": bool(tokens.get("access_token") or tokens.get("refresh_token")),
            "has_refresh_token": bool(tokens.get("refresh_token")),
            "expires_at": tokens.get("expires_at"),
        }

    def _ensure_access_token(self) -> str:
        tokens = self._read_json(self.settings.gmail_token_path)
        access_token = str(tokens.get("access_token", ""))
        refresh_token = str(tokens.get("refresh_token", ""))
        expires_at = float(tokens.get("expires_at", 0) or 0)
        if access_token and expires_at > time.time() + 60:
            return access_token
        if not refresh_token:
            raise GmailError("Gmail token is missing or expired; run gmail-auth again")
        self._require_oauth_client()
        payload = {
            "client_id": self.settings.gmail_client_id,
            "client_secret": self.settings.gmail_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        try:
            status, _, body = http_request(
                "POST",
                GOOGLE_TOKEN_URL,
                headers={"Accept": "application/json"},
                payload=payload,
                timeout=self.settings.request_timeout_seconds,
                label="Google OAuth token refresh",
            )
        except HttpError as exc:
            raise GmailError(str(exc)) from exc
        if status < 200 or status >= 300:
            raise GmailError(f"Google token refresh returned HTTP {status}")
        response = decode_json_body(body, "Google OAuth token refresh")
        if not isinstance(response, dict) or not response.get("access_token"):
            raise GmailError("Google token refresh did not return an access token")
        tokens.update(
            {
                "access_token": response["access_token"],
                "expires_at": time.time() + int(response.get("expires_in", 3600) or 3600),
            }
        )
        self._write_json(self.settings.gmail_token_path, tokens)
        return str(tokens["access_token"])

    def send_lead(self, lead: dict[str, Any]) -> str:
        raw = build_raw_message(lead)
        access_token = self._ensure_access_token()
        try:
            status, _, body = http_request(
                "POST",
                GMAIL_SEND_URL,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                payload={"raw": raw},
                timeout=self.settings.request_timeout_seconds,
                label="Gmail send",
            )
        except HttpError as exc:
            raise GmailError(str(exc)) from exc
        if status < 200 or status >= 300:
            raise GmailError(f"Gmail send returned HTTP {status}")
        response = decode_json_body(body, "Gmail send")
        if not isinstance(response, dict) or not response.get("id"):
            raise GmailError("Gmail send did not return a message ID")
        return str(response["id"])
