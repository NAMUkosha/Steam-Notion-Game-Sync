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
        raise SyncError("请输入有效的 Steam 社区个人主页链接。")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2 or parts[0] not in ("profiles", "id"):
        raise SyncError("Steam 链接必须是 /profiles/SteamID64 或 /id/自定义名称。")
    if parts[0] == "profiles" and (not parts[1].isdigit() or len(parts[1]) != 17):
        raise SyncError("SteamID64 必须是 17 位数字。")
    return parts[0], parts[1]


def parse_notion_id(value: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in {
        "notion.so", "www.notion.so", "app.notion.com"
    }:
        raise SyncError("请输入有效的 Notion 页面或数据库链接。")
    final_segment = parsed.path.rstrip("/").split("/")[-1].replace("-", "")
    match = re.search(r"(?i)([0-9a-f]{32})$", final_segment)
    if not match:
        raise SyncError("无法从 Notion 链接中识别页面或数据库 ID。")
    raw = match.group(1).lower()
    return f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"


def validate_schema(details: dict[str, Any]) -> list[str]:
    actual = details.get("properties", {})
    problems: list[str] = []
    for name, definition in GAME_DATABASE_PROPERTIES.items():
        expected = next(iter(definition))
        prop = actual.get(name)
        if prop is None:
            problems.append(f"缺少属性：{name}（应为 {expected}）")
        elif prop.get("type") != expected:
            problems.append(
                f"属性类型错误：{name} 是 {prop.get('type', 'unknown')}，应为 {expected}"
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
        raise SyncError("该 Notion 数据库没有可连接的数据源。")
    data_source_id = str(sources[0].get("id", ""))
    details = client.retrieve_data_source(data_source_id)
    problems = validate_schema(details)
    if problems:
        raise SyncError("数据库字段不兼容：\n" + "\n".join(problems))
    title = plain_text(database.get("title")) or "Steam 游戏库"
    return NotionTarget(str(database.get("id", object_id)), data_source_id, title)


def _date_value(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def page_matches_game(page: dict[str, Any], game: SteamGame) -> bool:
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
    dates_match = (
        current_last is None and expected_last is None
    ) or (
        expected_last is not None
        and _date_value(current_last) == expected_last.astimezone(timezone.utc)
    )
    return all(
        (
            title == game.name,
            app_id == game.app_id,
            platform == "Steam",
            hours == game.playtime_hours,
            store_url == game.store_url,
            cover_url == game.header_image_url,
            dates_match,
        )
    )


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
            actions.append(SyncAction("update", game, page.get("id")))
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
                    raise SyncError("更新条目缺少 Notion page ID。")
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
