from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ConfigurationError(ValueError):
    """Raised when required application configuration is missing or invalid."""


def load_dotenv(path: Path = Path(".env")) -> None:
    """Load a small, dependency-free subset of dotenv syntax.

    Existing environment variables always win. Values may be unquoted or wrapped
    in matching single/double quotes.
    """
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


@dataclass(frozen=True)
class SteamConfig:
    api_key: str
    steam_id: str

    @classmethod
    def from_env(cls) -> "SteamConfig":
        api_key = os.getenv("STEAM_API_KEY", "").strip()
        steam_id = os.getenv("STEAM_ID", "").strip()

        missing = [
            name
            for name, value in (("STEAM_API_KEY", api_key), ("STEAM_ID", steam_id))
            if not value
        ]
        if missing:
            raise ConfigurationError(
                f"Missing required setting(s): {', '.join(missing)}. "
                "Copy .env.example to .env and fill them in."
            )
        if not steam_id.isdigit() or len(steam_id) != 17:
            raise ConfigurationError("STEAM_ID must be a 17-digit SteamID64 value.")
        if api_key == "replace_with_your_key":
            raise ConfigurationError("Replace the placeholder STEAM_API_KEY in .env.")
        return cls(api_key=api_key, steam_id=steam_id)


@dataclass(frozen=True)
class NotionConfig:
    token: str
    data_source_id: str = ""
    parent_page_id: str = ""

    @classmethod
    def from_env(cls, *, require_data_source: bool = False) -> "NotionConfig":
        token = os.getenv("NOTION_TOKEN", "").strip()
        data_source_id = os.getenv("NOTION_DATA_SOURCE_ID", "").strip()
        parent_page_id = os.getenv("NOTION_PARENT_PAGE_ID", "").strip()
        if not token:
            raise ConfigurationError("Missing NOTION_TOKEN in .env.")
        if require_data_source and not data_source_id:
            raise ConfigurationError("Missing NOTION_DATA_SOURCE_ID in .env.")
        return cls(
            token=token,
            data_source_id=data_source_id,
            parent_page_id=parent_page_id,
        )
