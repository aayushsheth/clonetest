from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional
    pass


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, "").split(",") if x.strip()]


@dataclass
class Settings:
    name: str = field(default_factory=lambda: os.getenv("TWIN_NAME", "me"))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "data")))
    model: str = field(default_factory=lambda: os.getenv("TWIN_MODEL", "claude-opus-5-5"))
    effort: str = field(default_factory=lambda: os.getenv("TWIN_EFFORT", "low"))
    timezone: str = field(default_factory=lambda: os.getenv("TWIN_TIMEZONE", "America/Los_Angeles"))

    # Linq
    linq_api_key: str = field(default_factory=lambda: os.getenv("LINQ_API_KEY", ""))
    linq_webhook_secret: str = field(default_factory=lambda: os.getenv("LINQ_WEBHOOK_SECRET", ""))
    linq_base_url: str = field(
        default_factory=lambda: os.getenv("LINQ_BASE_URL", "https://api.linqapp.com/api/partner/v3")
    )

    # Who the twin talks to
    allowed_handles: list[str] = field(default_factory=lambda: _list("ALLOWED_HANDLES"))
    respond_in_groups: bool = field(default_factory=lambda: _bool("RESPOND_IN_GROUPS", False))

    # Human-like pacing (seconds)
    debounce_s: float = field(default_factory=lambda: float(os.getenv("DEBOUNCE_SECONDS", "6")))
    min_reply_delay_s: float = field(default_factory=lambda: float(os.getenv("MIN_REPLY_DELAY", "2")))
    max_reply_delay_s: float = field(default_factory=lambda: float(os.getenv("MAX_REPLY_DELAY", "15")))
    chars_per_second: float = field(default_factory=lambda: float(os.getenv("TYPING_CHARS_PER_SEC", "7")))

    @property
    def exchanges_path(self) -> Path:
        return self.data_dir / "exchanges.jsonl"

    @property
    def persona_path(self) -> Path:
        return self.data_dir / "persona.md"

    @property
    def about_path(self) -> Path:
        return self.data_dir / "about_me.md"

    @property
    def stats_path(self) -> Path:
        return self.data_dir / "stats.json"

    @property
    def contacts_path(self) -> Path:
        return self.data_dir / "contacts.json"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "twin.sqlite3"
