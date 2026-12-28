from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Callable, Literal
from urllib.parse import urlparse

from .models import SteamGame
from .notion import GAME_DATABASE_PROPERTIES, NotionClient, plain_text
from .steam import SteamClient


class SyncError(RuntimeError):
    """A safe, user-facing synchronization error."""


@dataclass(frozen=True)
class SteamCredentials:
    api_key: str
    profile_url: str


@dataclass(frozen=True)
class NotionCredentials:
    token: str
    target_url: str
    target_mode: Literal["create", "connect"]


@dataclass(frozen=True)
class SteamLibrary:
    steam_id: str
    games: list[SteamGame]

    @property
    def total_hours(self) -> float:
        return round(sum(game.playtime_minutes for game in self.games) / 60, 1)


@dataclass(frozen=True)
class NotionTarget:
    database_id: str
    data_source_id: str
    title: str


@dataclass(frozen=True)
class SyncAction:
    kind: Literal["create", "update", "unchanged"]
    game: SteamGame
    page_id: str | None = None
    changes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class SyncPreview:
    actions: list[SyncAction]

    def count(self, kind: str) -> int:
        return sum(action.kind == kind for action in self.actions)

    def as_counts(self) -> dict[str, int]:
        return {kind: self.count(kind) for kind in ("create", "update", "unchanged")}


@dataclass
class SyncResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    failures: list[dict[str, Any]] = field(default_factory=list)


def parse_steam_profile_url(value: str) -> tuple[str, str]:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in {
        "steamcommunity.com", "www.steamcommunity.com"
    }:
        raise SyncError("Enter a valid Steam Community profile URL.")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2 or parts[0] not in ("profiles", "id"):
        raise SyncError("Use a Steam profile URL with /profiles/SteamID64 or /id/your-name.")
    if parts[0] == "profiles" and (not parts[1].isdigit() or len(parts[1]) != 17):
        raise SyncError("SteamID64 must contain 17 digits.")
    return parts[0], parts[1]


def parse_notion_id(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in {
        "notion.so", "www.notion.so", "app.notion.com"
    }:
        raise SyncError("Enter a valid Notion page or database URL.")
    final_segment = parsed.path.rstrip("/").split("/")[-1].replace("-", "")
    match = re.search(r"(?i)([0-9a-f]{32})$", final_segment)
    if not match:
        raise SyncError("Could not find a page or database ID in that Notion URL.")
    raw = match.group(1).lower()
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def validate_schema(details: dict[str, Any]) -> list[str]:
    actual = details.get("properties", {})
    problems: list[str] = []
    for name, definition in GAME_DATABASE_PROPERTIES.items():
        expected = next(iter(definition))
        prop = actual.get(name)
        if prop is None:
            problems.append(f"Missing property: {name} (expected {expected})")
        elif prop.get("type") != expected:
            problems.append(
                f"Wrong property type: {name} is {prop.get('type', 'unknown')}; expected {expected}"
            )
    return problems


def resolve_steam_library(credentials: SteamCredentials) -> SteamLibrary:
    kind, identifier = parse_steam_profile_url(credentials.profile_url)
    client = SteamClient(credentials.api_key.strip())
    steam_id = identifier if kind == "profiles" else client.resolve_vanity_url(identifier)
    games = client.get_owned_games(steam_id)
    return SteamLibrary(steam_id=steam_id, games=games)


def prepare_notion_target(credentials: NotionCredentials) -> NotionTarget:
    object_id = parse_notion_id(credentials.target_url)
    client = NotionClient(credentials.token.strip())
    if credentials.target_mode == "create":
        client.retrieve_page(object_id)
        database_id, data_source_id = client.create_game_database(object_id)
        return NotionTarget(database_id, data_source_id, "Steam 游戏库")
    database = client.retrieve_database(object_id)
    sources = database.get("data_sources", [])
    if not sources:
        raise SyncError("This Notion database has no available data source.")
    data_source_id = str(sources[0].get("id", ""))
    details = client.retrieve_data_source(data_source_id)
    problems = validate_schema(details)
    if problems:
        raise SyncError("Incompatible database properties:\n" + "\n".join(problems))
    title = plain_text(database.get("title")) or "Steam 游戏库"
    return NotionTarget(str(database.get("id", object_id)), data_source_id, title)


def _date_value(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def game_changes(page: dict[str, Any], game: SteamGame) -> list[dict[str, Any]]:
    props = page.get("properties", {})
    title = plain_text(props.get("游戏名称", {}).get("title"))
    app_id = props.get("Steam AppID", {}).get("number")
    platform = (props.get("游戏平台", {}).get("select") or {}).get("name")
    hours = props.get("游戏时长(h)", {}).get("number")
    store_url = props.get("Steam 链接", {}).get("url")
    files = props.get("封面", {}).get("files") or []
    cover_url = ""
    if files:
        cover_url = (files[0].get("external") or files[0].get("file") or {}).get("url", "")
    current_last = (props.get("最近游玩", {}).get("date") or {}).get("start")
    expected_last = game.last_played_at
    parsed_last = _date_value(current_last)
    # Notion returns date properties at minute precision.
    dates_match = (
        current_last is None and expected_last is None
    ) or (
        expected_last is not None
        and parsed_last is not None
        and parsed_last.replace(second=0, microsecond=0)
        == expected_last.astimezone(timezone.utc).replace(second=0, microsecond=0)
    )
    values = [
        ("name", "Game name", title, game.name),
        ("app_id", "Steam AppID", app_id, game.app_id),
        ("platform", "Platform", platform, "Steam"),
        ("playtime", "Playtime", hours, game.playtime_hours),
        ("store_url", "Store link", store_url, game.store_url),
        ("artwork", "Artwork property", cover_url, game.header_image_url),
    ]
    changes = [{"field": key, "label": label, "before": before, "after": after}
               for key, label, before, after in values if before != after]
    if not dates_match:
        changes.append({"field": "last_played", "label": "Last played", "before": current_last,
                        "after": expected_last.isoformat() if expected_last else None})
    # The Files property and the page banner are separate in Notion. A populated
    # Files property must not hide a missing banner from incremental sync.
    if not page.get("cover"):
        changes.append({"field": "cover", "label": "Page cover", "before": None,
                        "after": game.header_image_url})
    if not page.get('icon') and game.icon_url:
        changes.append({'field':'icon', 'label':'Page icon', 'before':None, 'after':game.icon_url})
    return changes


def page_matches_game(page: dict[str, Any], game: SteamGame) -> bool:
    return not game_changes(page, game)


def build_preview(games: list[SteamGame], pages: list[dict[str, Any]]) -> SyncPreview:
    existing = {
        int(value): page
        for page in pages
        if (value := page.get("properties", {}).get("Steam AppID", {}).get("number"))
        is not None
    }
    actions: list[SyncAction] = []
    for game in games:
        page = existing.get(game.app_id)
        if page is None:
            actions.append(SyncAction("create", game))
        elif page_matches_game(page, game):
            actions.append(SyncAction("unchanged", game, page.get("id")))
        else:
            changes = game_changes(page, game)
            # The existing update also writes page artwork. Include those side
            # effects without changing which pages trigger a synchronization.
            for key, label, expected in (("cover", "Page cover", game.header_image_url),
                                          ("icon", "Page icon", game.icon_url)):
                if not expected or any(change["field"] == key for change in changes):
                    continue
                asset = page.get(key) or {}
                before = (asset.get("external") or asset.get("file") or {}).get("url") or asset.get("emoji")
                if before != expected:
                    changes.append({"field": key, "label": label, "before": before, "after": expected})
            actions.append(SyncAction("update", game, page.get("id"), changes))
    return SyncPreview(actions)


def preview_sync(library: SteamLibrary, token: str, target: NotionTarget) -> SyncPreview:
    pages = NotionClient(token).query_pages(target.data_source_id)
    return build_preview(library.games, pages)


def execute_sync(
    preview: SyncPreview,
    token: str,
    target: NotionTarget,
    progress: Callable[[int, int, SyncResult], None] | None = None,
    *,
    delay_seconds: float = 0.36,
) -> SyncResult:
    client = NotionClient(token)
    result = SyncResult()
    actionable = [action for action in preview.actions if action.kind != "unchanged"]
    result.unchanged = preview.count("unchanged")
    first_sync = date.today().isoformat()
    for index, action in enumerate(actionable, 1):
        try:
            if action.kind == "create":
                client.create_game_page(target.data_source_id, action.game, first_sync)
                result.created += 1
            else:
                if not action.page_id:
                    raise SyncError("A Notion page ID is missing for this update.")
                client.update_game_page(action.page_id, action.game)
                result.updated += 1
        except Exception as error:  # continue remaining rows; never include credentials
            result.failures.append(
                {"name": action.game.name, "app_id": action.game.app_id, "error": str(error)}
            )
        if progress:
            progress(index, len(actionable), result)
        if delay_seconds and index < len(actionable):
            time.sleep(delay_seconds)
    return result
