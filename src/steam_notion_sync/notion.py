from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
import threading
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .models import SteamGame
from .http import retry_delay
from .query_control import checkpoint, query_wait


# Keep this in the same order as the current "Steam 游戏库" data source.  Notion
# preserves this schema order for page properties, although an individual view's
# visible column order may still be customized in the Notion UI.
GAME_DATABASE_PROPERTIES: dict[str, dict[str, Any]] = {
    "游戏别名": {"rich_text": {}},
    "封面": {"files": {}},
    "游戏平台": {
        "select": {"options": [{"name": "Steam", "color": "blue"}]}
    },
    "游玩状态": {
        "select": {
            "options": [
                {"name": "未开始", "color": "gray"},
                {"name": "游玩中", "color": "blue"},
                {"name": "已通关", "color": "green"},
                {"name": "搁置", "color": "yellow"},
                {"name": "弃坑", "color": "red"},
            ]
        }
    },
    "简评": {"rich_text": {}},
    "游戏时长(h)": {"number": {"format": "number"}},
    "首次同步": {"date": {}},
    "游戏标签": {"multi_select": {"options": []}},
    "最近游玩": {"date": {}},
    "Steam 链接": {"url": {}},
    "购买价格": {"number": {"format": "yuan"}},
    "评分": {"number": {"format": "number"}},
    "Steam AppID": {"number": {"format": "number"}},
    "游戏名称": {"title": {}},
}


class NotionAPIError(RuntimeError):
    """Raised when Notion cannot return a usable API response."""


class RequestPacer:
    """Space request starts across workers; let network waits overlap."""
    def __init__(self, interval=.36):
        self.interval = interval
        self.lock = threading.Lock()
        self.next_start = 0.

    def wait(self):
        with self.lock:
            delay = self.next_start - time.monotonic()
            if delay > 0:
                query_wait(delay)
            self.next_start = time.monotonic() + self.interval

    def defer(self, seconds):
        with self.lock:
            self.next_start = max(self.next_start, time.monotonic() + seconds)


@dataclass
class NotionClient:
    token: str
    timeout_seconds: int = 30
    base_url: str = "https://api.notion.com/v1"
    api_version: str = "2026-03-11"
    _pacer: RequestPacer = field(default_factory=RequestPacer, init=False, repr=False)

    def _request(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Notion-Version": self.api_version,
                "Content-Type": "application/json",
                "User-Agent": "steam-notion-game-sync/0.1",
            },
        )
        for attempt in range(4):
            checkpoint()
            self._pacer.wait()
            checkpoint()
            try:
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    return json.load(response)
            except HTTPError as error:
                if error.code in (429, 529):
                    self._pacer.defer(retry_delay(error.headers, attempt))
                if error.code in (429, 529, 500, 502, 503, 504) and attempt < 3 and (method != 'POST' or path != '/pages' or error.code in (429,529)):
                    if error.code not in (429,529):
                        query_wait(retry_delay(error.headers, attempt))
                    continue
                try:
                    details = json.loads(error.read().decode("utf-8")).get("message", "")
                except (UnicodeDecodeError, json.JSONDecodeError):
                    details = ""
                suffix = f": {details}" if details else ""
                raise NotionAPIError(
                    f"Notion API returned HTTP {error.code}{suffix}"
                ) from error
            except (URLError, TimeoutError) as error:
                if attempt < 3 and not (method == 'POST' and path == '/pages'):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise NotionAPIError(
                    f"Could not read the Notion API response: {error}"
                ) from error
            except json.JSONDecodeError as error:
                raise NotionAPIError("Notion returned invalid JSON.") from error
        raise NotionAPIError("Notion request failed after retries.")

    def search_data_sources(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            body: dict[str, Any] = {
                "filter": {"property": "object", "value": "data_source"},
                "page_size": 100,
            }
            if cursor:
                body["start_cursor"] = cursor
            payload = self._request("POST", "/search", body)
            results.extend(payload.get("results", []))
            if not payload.get("has_more"):
                return results
            cursor = payload.get("next_cursor")

    def retrieve_data_source(self, data_source_id: str) -> dict[str, Any]:
        return self._request("GET", f"/data_sources/{data_source_id}")

    def retrieve_database(self, database_id: str) -> dict[str, Any]:
        return self._request("GET", f"/databases/{database_id}")

    def retrieve_page(self, page_id: str) -> dict[str, Any]:
        return self._request("GET", f"/pages/{page_id}")

    def update_data_source_properties(
        self, data_source_id: str, properties: dict[str, Any]
    ) -> dict[str, Any]:
        return self._request(
            "PATCH", f"/data_sources/{data_source_id}", {"properties": properties}
        )

    def retrieve_block_children(self, block_id: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            suffix = f"?page_size=100&start_cursor={cursor}" if cursor else "?page_size=100"
            payload = self._request("GET", f"/blocks/{block_id}/children{suffix}")
            results.extend(payload.get("results", []))
            if not payload.get("has_more"):
                return results
            cursor = payload.get("next_cursor")

    def create_game_database(self, parent_page_id: str) -> tuple[str, str]:
        payload = self._request(
            "POST",
            "/databases",
            {
                "parent": {"type": "page_id", "page_id": parent_page_id},
                "title": [{"type": "text", "text": {"content": "Steam 游戏库"}}],
                "description": [
                    {
                        "type": "text",
                        "text": {
                            "content": "由 Steam–Notion Game Data Sync 创建；主观字段不会被自动覆盖。"
                        },
                    }
                ],
                "is_inline": True,
                "icon": {"type": "emoji", "emoji": "🎮"},
                "initial_data_source": {
                    "properties": GAME_DATABASE_PROPERTIES
                },
            },
        )
        sources = payload.get("data_sources", [])
        if not sources or not sources[0].get("id"):
            raise NotionAPIError("Notion created a database without an initial data source ID.")
        return str(payload["id"]), str(sources[0]["id"])

    def create_game_page(
        self, data_source_id: str, game: SteamGame, first_sync_iso: str
    ) -> dict[str, Any]:
        properties: dict[str, Any] = {
            "游戏名称": {
                "title": [{"type": "text", "text": {"content": game.name}}]
            },
            "Steam AppID": {"number": game.app_id},
            "游戏平台": {"select": {"name": "Steam"}},
            "游戏时长(h)": {"number": game.playtime_hours},
            "Steam 链接": {"url": game.store_url},
            "封面": {
                "files": [
                    {
                        "name": f"{game.app_id}-header.jpg",
                        "type": "external",
                        "external": {"url": game.header_image_url},
                    }
                ]
            },
            "首次同步": {"date": {"start": first_sync_iso}},
        }
        if game.last_played_at:
            properties["最近游玩"] = {
                "date": {"start": game.last_played_at.isoformat()}
            }
        body: dict[str, Any] = {
            "parent": {"type": "data_source_id", "data_source_id": data_source_id},
            "properties": properties,
            "cover": {"type": "external", "external": {"url": game.header_image_url}},
        }
        if game.icon_url:
            body["icon"] = {"type": "external", "external": {"url": game.icon_url}}
        return self._request("POST", "/pages", body)

    def query_pages(self, data_source_id: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            body: dict[str, Any] = {"page_size": 100}
            if cursor:
                body["start_cursor"] = cursor
            payload = self._request(
                "POST", f"/data_sources/{data_source_id}/query", body
            )
            results.extend(payload.get("results", []))
            if not payload.get("has_more"):
                return results
            cursor = payload.get("next_cursor")

    def update_game_page(self, page_id: str, game: SteamGame) -> dict[str, Any]:
        properties: dict[str, Any] = {
            "游戏名称": {
                "title": [{"type": "text", "text": {"content": game.name}}]
            },
            "Steam AppID": {"number": game.app_id},
            "游戏平台": {"select": {"name": "Steam"}},
            "游戏时长(h)": {"number": game.playtime_hours},
            "Steam 链接": {"url": game.store_url},
            "封面": {
                "files": [
                    {
                        "name": f"{game.app_id}-header.jpg",
                        "type": "external",
                        "external": {"url": game.header_image_url},
                    }
                ]
            },
            "最近游玩": (
                {"date": {"start": game.last_played_at.isoformat()}}
                if game.last_played_at
                else {"date": None}
            ),
        }
        body: dict[str, Any] = {
            "properties": properties,
            "cover": {"type": "external", "external": {"url": game.header_image_url}},
        }
        if game.icon_url:
            body["icon"] = {"type": "external", "external": {"url": game.icon_url}}
        return self._request("PATCH", f"/pages/{page_id}", body)

    def update_game_tags(self, page_id: str, tags: list[str]) -> dict[str, Any]:
        return self._request(
            "PATCH",
            f"/pages/{page_id}",
            {
                "properties": {
                    "游戏标签": {"multi_select": [{"name": tag} for tag in tags]}
                }
            },
        )


def plain_text(rich_text: Any) -> str:
    if not isinstance(rich_text, list):
        return ""
    return "".join(str(part.get("plain_text", "")) for part in rich_text)
