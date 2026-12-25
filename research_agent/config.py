"""Configuration loading. Credentials are read from the environment, never hard-coded."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "moonshotai/kimi-k3.1-pro"
DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_GMAIL_REDIRECT_URI = "http://127.0.0.1:8765/callback"
DEFAULT_KEYWORDS = (
    "research",
    "researcher",
    "content writer",
    "copywriter",
    "editor",
    "proofreader",
    "fact checker",
    "fact-checker",
    "data analyst",
    "seo",
)
DEFAULT_SOURCES = (
    {
        "name": "Arbeitnow",
        "url": "https://www.arbeitnow.com/api/job-board-api",
        "format": "json",
    },
    {
        "name": "RemoteOK",
        "url": "https://www.remoteok.com/api",
        "format": "json",
    },
)


class ConfigError(ValueError):
    """Raised when configuration is invalid."""


def _parse_bool(value: str, name: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{name} must be true or false, got {value!r}")


def _parse_int(value: str, name: str, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    if not minimum <= parsed <= maximum:
        raise ConfigError(f"{name} must be between {minimum} and {maximum}")
    return parsed


def _path(value: str) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else BASE_DIR / path


def load_dotenv(path: Path | None = None) -> None:
    """Load a small, dependency-free .env file without overriding real env vars."""

    env_path = path or _path(os.getenv("AGENT_ENV_FILE", ".env"))
    if not env_path.exists():
        return
    for line_number, original in enumerate(
        env_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = original.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ConfigError(f"{env_path}:{line_number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not key.replace("_", "").isalnum():
            raise ConfigError(f"{env_path}:{line_number}: invalid variable name")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _parse_sources(value: str) -> list[dict[str, str]]:
    if not value.strip():
        return copy.deepcopy(list(DEFAULT_SOURCES))
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ConfigError("SEARCH_SOURCES must be a JSON array") from exc
    if not isinstance(parsed, list) or not parsed:
        raise ConfigError("SEARCH_SOURCES must be a non-empty JSON array")
    sources: list[dict[str, str]] = []
    for index, item in enumerate(parsed):
        if not isinstance(item, dict):
            raise ConfigError(f"SEARCH_SOURCES[{index}] must be an object")
        url = str(item.get("url", "")).strip()
        if not url.startswith(("https://", "http://")):
            raise ConfigError(f"SEARCH_SOURCES[{index}].url must use HTTP(S)")
        source_format = str(item.get("format", "auto")).strip().lower()
        if source_format not in {"auto", "json", "rss"}:
            raise ConfigError(f"SEARCH_SOURCES[{index}].format must be auto, json, or rss")
        sources.append(
            {
                "name": str(item.get("name", url)).strip() or url,
                "url": url,
                "format": source_format,
            }
        )
    return sources


@dataclass
class Settings:
    database_path: Path = BASE_DIR / "data" / "agent.db"
    nvidia_api_key: str = ""
    nvidia_base_url: str = DEFAULT_NVIDIA_BASE_URL
    nvidia_model: str = DEFAULT_MODEL
    ai_timeout_seconds: int = 180
    telegram_bot_token: str = ""
    allowed_chat_ids: tuple[int, ...] = ()
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_redirect_uri: str = DEFAULT_GMAIL_REDIRECT_URI
    gmail_token_path: Path = BASE_DIR / "data" / "gmail_tokens.json"
    oauth_state_path: Path = BASE_DIR / "data" / "oauth_state.json"
    sources: list[dict[str, str]] = field(
        default_factory=lambda: copy.deepcopy(list(DEFAULT_SOURCES))
    )
    keywords: tuple[str, ...] = DEFAULT_KEYWORDS
    scan_interval_minutes: int = 60
    auto_scan: bool = False
    max_leads_per_scan: int = 10
    profile_path: Path = BASE_DIR / "profile.txt"
    request_timeout_seconds: int = 30

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        raw_ids = env.get("TELEGRAM_ALLOWED_CHAT_IDS", "").replace(",", " ")
        try:
            allowed_ids = tuple(int(item) for item in raw_ids.split())
        except ValueError as exc:
            raise ConfigError("TELEGRAM_ALLOWED_CHAT_IDS must contain integer chat IDs") from exc
        raw_keywords = env.get("SEARCH_KEYWORDS", "")
        keywords = tuple(
            item.strip().lower()
            for item in (raw_keywords.split(",") if raw_keywords else DEFAULT_KEYWORDS)
            if item.strip()
        )
        if not keywords:
            raise ConfigError("SEARCH_KEYWORDS cannot be empty")
        model = env.get("NVIDIA_MODEL", DEFAULT_MODEL).strip()
        base_url = env.get("NVIDIA_API_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip().rstrip("/")
        if not model:
            raise ConfigError("NVIDIA_MODEL cannot be empty")
        if not base_url.startswith(("https://", "http://")):
            raise ConfigError("NVIDIA_API_BASE_URL must use HTTP(S)")
        return cls(
            database_path=_path(env.get("DATABASE_PATH", "data/agent.db")),
            nvidia_api_key=env.get("NVIDIA_API_KEY", "").strip(),
            nvidia_base_url=base_url,
            nvidia_model=model,
            ai_timeout_seconds=_parse_int(
                env.get("AI_TIMEOUT_SECONDS", "180"), "AI_TIMEOUT_SECONDS", 10, 600
            ),
            telegram_bot_token=env.get("TELEGRAM_BOT_TOKEN", "").strip(),
            allowed_chat_ids=allowed_ids,
            gmail_client_id=env.get("GMAIL_CLIENT_ID", "").strip(),
            gmail_client_secret=env.get("GMAIL_CLIENT_SECRET", "").strip(),
            gmail_redirect_uri=env.get(
                "GMAIL_REDIRECT_URI", DEFAULT_GMAIL_REDIRECT_URI
            ).strip(),
            gmail_token_path=_path(env.get("GMAIL_TOKEN_PATH", "data/gmail_tokens.json")),
            oauth_state_path=_path(env.get("OAUTH_STATE_PATH", "data/oauth_state.json")),
            sources=_parse_sources(env.get("SEARCH_SOURCES", "")),
            keywords=keywords,
            scan_interval_minutes=_parse_int(
                env.get("SCAN_INTERVAL_MINUTES", "60"),
                "SCAN_INTERVAL_MINUTES",
                5,
                10080,
            ),
            auto_scan=_parse_bool(env.get("AUTO_SCAN", "false"), "AUTO_SCAN"),
            max_leads_per_scan=_parse_int(
                env.get("MAX_LEADS_PER_SCAN", "10"), "MAX_LEADS_PER_SCAN", 1, 100
            ),
            profile_path=_path(env.get("PROFILE_FILE", "profile.txt")),
            request_timeout_seconds=_parse_int(
                env.get("REQUEST_TIMEOUT_SECONDS", "30"),
                "REQUEST_TIMEOUT_SECONDS",
                5,
                120,
            ),
        )

    def read_profile(self) -> str:
        if not self.profile_path.exists():
            return ""
        return self.profile_path.read_text(encoding="utf-8").strip()

    def as_doctor_dict(self) -> dict[str, Any]:
        """Return non-secret status information for diagnostics."""

        return {
            "database": str(self.database_path),
            "nvidia_configured": bool(self.nvidia_api_key),
            "nvidia_model": self.nvidia_model,
            "nvidia_base_url": self.nvidia_base_url,
            "telegram_configured": bool(self.telegram_bot_token),
            "telegram_owner_configured": bool(self.allowed_chat_ids),
            "gmail_oauth_configured": bool(
                self.gmail_client_id and self.gmail_client_secret
            ),
            "gmail_token_exists": self.gmail_token_path.exists(),
            "profile_exists": bool(self.read_profile()),
            "sources": len(self.sources),
            "auto_scan": self.auto_scan,
        }
