"""Small HTTP helper using only the Python standard library."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_MAX_BYTES = 3_000_000
USER_AGENT = "ResearchSourceAgent/0.1 (+approval-first research outreach)"


class HttpError(RuntimeError):
    """An HTTP request failed without exposing credentials in the message."""


def http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: float = 30,
    max_bytes: int = DEFAULT_MAX_BYTES,
    label: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """Return status, headers, and a bounded response body.

    ``label`` is used instead of the URL in errors because Telegram URLs contain
    the bot token and OAuth URLs can contain authorization codes.
    """

    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    request = Request(url, data=body, headers=request_headers, method=method.upper())
    safe_label = label or url.split("?", 1)[0]
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - URLs are configured by the owner
            data = response.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise HttpError(f"{method.upper()} {safe_label} response exceeded {max_bytes} bytes")
            response_headers = {key.lower(): value for key, value in response.headers.items()}
            return response.status, response_headers, data
    except HTTPError as exc:
        detail = exc.read(min(max_bytes, 2000)).decode("utf-8", errors="replace").strip()
        if len(detail) > 500:
            detail = detail[:500] + "..."
        suffix = f": {detail}" if detail else ""
        raise HttpError(f"{method.upper()} {safe_label} returned HTTP {exc.code}{suffix}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise HttpError(f"{method.upper()} {safe_label} failed: {reason}") from exc


def decode_json_body(body: bytes, label: str) -> Any:
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HttpError(f"{label} returned non-UTF-8 data") from exc
    if not text.strip():
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise HttpError(f"{label} returned invalid JSON") from exc
