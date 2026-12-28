"""Private, local-only connection settings. Never include this file in Git."""
import json
import os
from pathlib import Path
import tempfile


DEFAULT_PATH = Path(__file__).resolve().parents[2] / ".sync-settings.json"


def load_settings(path: Path) -> dict:
    if not path.exists():
        # Reuse legacy CLI configuration without exposing secrets to the browser.
        legacy = path.parent / ".env"
        if not legacy.exists():
            return {}
        values = {}
        for line in legacy.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
        steam_id = values.get("STEAM_ID", "")
        return {
            "steam_key": values.get("STEAM_API_KEY", ""),
            "steam_url": f"https://steamcommunity.com/profiles/{steam_id}" if steam_id else "",
            "notion_token": values.get("NOTION_TOKEN", ""),
            "data_source_id": values.get("NOTION_DATA_SOURCE_ID", ""),
            "notion_url": values.get("NOTION_DATABASE_URL", ""),
        }
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (ValueError, OSError):
        raise RuntimeError("Could not read local settings. Check .sync-settings.json.") from None


def save_settings(path: Path, value: dict) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".sync-settings-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
