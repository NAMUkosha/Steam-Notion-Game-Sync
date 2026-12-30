from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from .http import retry_delay
from .query_control import checkpoint, query_wait


class SteamStoreError(RuntimeError):
    """Raised when a public Steam store page cannot be read."""


TAG_PATTERN = re.compile(
    r'''<a\b[^>]*\bclass=["'][^"']*\bapp_tag\b[^"']*["'][^>]*>(.*?)</a>''', re.IGNORECASE | re.DOTALL
)
SPACE_PATTERN = re.compile(r"\s+")
HTML_PATTERN = re.compile(r"<[^>]+>")


@dataclass
class SteamStoreClient:
    timeout_seconds: int = 30

    def __post_init__(self) -> None:
        self._opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self._opener.addheaders = [
            ("User-Agent", "Mozilla/5.0 Steam-Notion-Game-Sync/0.1"),
            ("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.5"),
            ("Cookie", "birthtime=568022401; lastagecheckage=1-January-1988"),
        ]

    def get_popular_tags(self, app_id: int, *, limit: int = 6) -> list[str]:
        request = Request(f"https://store.steampowered.com/app/{app_id}/?l=schinese")
        for attempt in range(3):
            checkpoint()
            try:
                with self._opener.open(request, timeout=self.timeout_seconds) as response:
                    page = response.read().decode("utf-8", errors="replace")
                break
            except HTTPError as error:
                if error.code in (403, 404):
                    return []
                if attempt == 2 or error.code not in (429, 500, 502, 503, 504):
                    raise SteamStoreError(
                        f"Steam Store returned HTTP {error.code} for app {app_id}."
                    ) from error
                query_wait(retry_delay(error.headers, attempt))
            except (URLError, TimeoutError) as error:
                if attempt == 2:
                    raise SteamStoreError(
                        f"Could not read Steam Store app {app_id}: {error}"
                    ) from error
                query_wait(attempt + 1)
        else:
            return []

        tags: list[str] = []
        for raw in TAG_PATTERN.findall(page):
            tag = SPACE_PATTERN.sub(
                " ", html.unescape(HTML_PATTERN.sub("", raw))
            ).strip()
            if tag and tag not in tags:
                tags.append(tag)
            if len(tags) == limit:
                break
        return tags
