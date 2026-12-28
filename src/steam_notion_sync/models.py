from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class SteamGame:
    app_id: int
    name: str
    playtime_minutes: int
    playtime_windows_minutes: int = 0
    playtime_mac_minutes: int = 0
    playtime_linux_minutes: int = 0
    last_played_at: datetime | None = None
    icon_hash: str = ""
    artwork_url: str = ""

    @classmethod
    def from_api(cls, payload: dict[str, Any]) -> "SteamGame":
        timestamp = int(payload.get("rtime_last_played", 0) or 0)
        last_played = (
            datetime.fromtimestamp(timestamp, tz=timezone.utc) if timestamp else None
        )
        return cls(
            app_id=int(payload["appid"]),
            name=str(payload.get("name") or f"Steam app {payload['appid']}"),
            playtime_minutes=int(payload.get("playtime_forever", 0) or 0),
            playtime_windows_minutes=int(payload.get("playtime_windows_forever", 0) or 0),
            playtime_mac_minutes=int(payload.get("playtime_mac_forever", 0) or 0),
            playtime_linux_minutes=int(payload.get("playtime_linux_forever", 0) or 0),
            last_played_at=last_played,
            icon_hash=str(payload.get("img_icon_url", "")),
        )

    @property
    def playtime_hours(self) -> float:
        return round(self.playtime_minutes / 60, 1)

    @property
    def store_url(self) -> str:
        return f"https://store.steampowered.com/app/{self.app_id}/"

    @property
    def header_image_url(self) -> str:
        if self.artwork_url:
            return self.artwork_url
        return (
            f"https://cdn.cloudflare.steamstatic.com/steam/apps/"
            f"{self.app_id}/header.jpg"
        )

    @property
    def icon_url(self) -> str | None:
        if not self.icon_hash:
            return None
        return (
            "https://media.steampowered.com/steamcommunity/public/images/apps/"
            f"{self.app_id}/{self.icon_hash}.jpg"
        )

