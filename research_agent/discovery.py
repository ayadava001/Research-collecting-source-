"""Public JSON/RSS job-feed discovery with conservative contact extraction."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.parse import unquote, urlparse

from .config import Settings
from .http import HttpError, http_request
from .store import make_lead_id


class DiscoveryError(RuntimeError):
    """Raised when a public feed cannot be parsed safely."""


@dataclass
class ScanResult:
    listings: list[dict[str, Any]]
    errors: list[str]


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.emails: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._skip_depth += 1
        if tag.lower() == "a":
            for key, value in attrs:
                if key.lower() == "href" and value and value.lower().startswith("mailto:"):
                    self.emails.append(unquote(value[7:].split("?", 1)[0]))

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    text = str(value)
    if "<" in text and ">" in text:
        parser = _HTMLTextExtractor()
        try:
            parser.feed(text)
            parser.close()
            text = " ".join(parser.parts) + " " + " ".join(parser.emails)
        except Exception:
            # The raw text is still useful if a feed contains malformed HTML.
            pass
    return re.sub(r"\s+", " ", text).strip()


def extract_email(value: Any) -> str:
    """Extract only an email explicitly present in feed data; never guess one."""

    text = clean_text(value)
    candidates = re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, flags=re.I)
    for candidate in candidates:
        normalized = candidate.strip(" .,;:!?()[]{}<>").lower()
        if normalized.endswith(("@example.com", "@example.org", "@example.net", ".invalid")):
            continue
        local_part = normalized.split("@", 1)[0]
        if local_part in {"noreply", "no-reply", "donotreply", "do-not-reply"}:
            continue
        return normalized
    return ""


def _safe_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    candidate = value.strip()
    parsed = urlparse(candidate)
    if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
        return candidate
    return ""


def _first_string(item: dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)):
            return str(value)
    return ""


def _company_name(value: Any) -> str:
    if isinstance(value, dict):
        return clean_text(value.get("name") or value.get("title") or "")
    return clean_text(value)


def _tags(value: Any) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,;|]", value)
    if not isinstance(value, (list, tuple)):
        return []
    return [clean_text(tag) for tag in value if clean_text(tag)][:20]


def matches_keywords(listing: dict[str, Any], keywords: tuple[str, ...]) -> bool:
    haystack = " ".join(
        (
            listing.get("title", ""),
            listing.get("description", ""),
            listing.get("company", ""),
            " ".join(listing.get("tags", [])),
        )
    ).lower()
    for keyword in keywords:
        keyword = keyword.strip().lower()
        if not keyword:
            continue
        if keyword in {"seo", "ai", "hr"}:
            if re.search(rf"\b{re.escape(keyword)}\b", haystack):
                return True
        elif keyword in haystack:
            return True
    return False


def _normalise_item(item: Any, source: dict[str, str]) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    title = clean_text(_first_string(item, ("title", "position", "job_title", "name")))[:300]
    if not title:
        return None
    description = clean_text(
        _first_string(item, ("description", "summary", "content", "text", "details"))
    )[:6000]
    source_url = _safe_url(source.get("url")) or source.get("url", "")
    url = _safe_url(
        _first_string(item, ("url", "job_url", "link", "apply_url", "application_url"))
    ) or source_url
    company = _company_name(
        item.get("company_name") or item.get("company") or item.get("employer") or item.get("organization")
    )[:200]
    explicit_email = _first_string(item, ("email", "contact_email", "application_email"))
    email = extract_email(explicit_email) or extract_email(description)
    tags = _tags(item.get("tags") or item.get("categories") or item.get("skills"))
    return {
        "source": source.get("name", source_url),
        "source_url": source_url,
        "title": title,
        "description": description,
        "url": url,
        "company": company,
        "email": email,
        "tags": tags,
        "raw": item,
    }


def _payload_items(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for key in ("data", "jobs", "results", "items", "job_listings", "listings"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
    # A single job object is also accepted for custom feeds.
    if any(key in payload for key in ("title", "position", "job_title")):
        return [payload]
    return []


def parse_json_listings(payload: Any, source: dict[str, str]) -> list[dict[str, Any]]:
    listings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in _payload_items(payload):
        listing = _normalise_item(item, source)
        if listing is None:
            continue
        identity = (listing["url"], listing["title"].lower())
        if identity in seen:
            continue
        seen.add(identity)
        listing["id"] = make_lead_id(listing["source"], listing["source_url"], listing["title"])
        listings.append(listing)
    return listings


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_rss_listings(text: str, source: dict[str, str]) -> list[dict[str, Any]]:
    # Avoid entity expansion from untrusted feeds; normal RSS/Atom does not need it.
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise DiscoveryError("RSS/Atom feeds with DTD or entity declarations are not accepted")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise DiscoveryError(f"Invalid RSS/Atom XML: {exc}") from exc
    items: list[dict[str, Any]] = []
    for element in root.iter():
        if _local_name(element.tag) not in {"item", "entry"}:
            continue
        values: dict[str, Any] = {}
        for child in list(element):
            name = _local_name(child.tag)
            if name == "link":
                href = child.attrib.get("href")
                if href:
                    values["link"] = href
                elif child.text and child.text.strip():
                    values["link"] = child.text.strip()
            elif name in {"description", "summary", "content"}:
                # Preserve embedded HTML so explicit mailto: links are not lost.
                values[name] = ET.tostring(child, encoding="unicode")
            elif name in {"title", "id", "guid"}:
                values[name] = child.text or ""
            elif name == "author":
                for author_child in list(child):
                    if _local_name(author_child.tag) == "name":
                        values["company"] = author_child.text or ""
        if not values.get("link") and values.get("id"):
            values["url"] = values["id"]
        item = _normalise_item(values, source)
        if item is not None:
            items.append(item)
    # Reuse JSON normalisation for IDs and de-duplication.
    return parse_json_listings(
        [
            {
                "title": item["title"],
                "description": item["description"],
                "url": item["url"],
                "company": item["company"],
                "email": item["email"],
                "tags": item["tags"],
                "raw": item["raw"],
            }
            for item in items
        ],
        source,
    )


def parse_source_text(text: str, source: dict[str, str]) -> list[dict[str, Any]]:
    source_format = source.get("format", "auto").lower()
    stripped = text.lstrip("\ufeff \t\r\n")
    if source_format == "json" or stripped.startswith(("{", "[")):
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            if source_format == "json":
                raise DiscoveryError(f"Invalid JSON feed: {exc}") from exc
        else:
            return parse_json_listings(payload, source)
    if source_format in {"rss", "auto"} or stripped.startswith("<"):
        return parse_rss_listings(stripped, source)
    raise DiscoveryError("Feed is neither supported JSON nor RSS/Atom")


def scan_sources(settings: Settings) -> ScanResult:
    """Fetch configured public feeds; one broken source does not stop the others."""

    listings: list[dict[str, Any]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for source in settings.sources:
        name = source.get("name", source.get("url", "source"))
        try:
            status, _, body = http_request(
                "GET",
                source["url"],
                headers={"Accept": "application/json, application/rss+xml, application/atom+xml, text/xml, */*"},
                timeout=settings.request_timeout_seconds,
                max_bytes=20_000_000,
                label=f"{name} public feed",
            )
            if status < 200 or status >= 300:
                raise DiscoveryError(f"{name} returned HTTP {status}")
            text = body.decode("utf-8-sig", errors="replace")
            source_listings = parse_source_text(text, source)
            for listing in source_listings:
                if not matches_keywords(listing, settings.keywords):
                    continue
                if listing["id"] in seen:
                    continue
                seen.add(listing["id"])
                listings.append(listing)
                if len(listings) >= settings.max_leads_per_scan:
                    return ScanResult(listings, errors)
        except (HttpError, DiscoveryError, ValueError, UnicodeError) as exc:
            errors.append(str(exc))
    return ScanResult(listings, errors)
