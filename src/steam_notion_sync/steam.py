from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .models import SteamGame
from .artwork import load_artwork
from .http import read_json


class SteamAPIError(RuntimeError):
    """Raised when Steam cannot return a usable owned-games response."""


@dataclass
class SteamClient:
    api_key: str
    timeout_seconds: int = 30
    endpoint: str = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
    vanity_endpoint: str = "https://api.steampowered.com/ISteamUser/ResolveVanityURL/v1/"

    def resolve_vanity_url(self, vanity_name: str) -> str:
        query = urlencode({"key": self.api_key, "vanityurl": vanity_name})
        request = Request(
            f"{self.vanity_endpoint}?{query}",
            headers={"User-Agent": "steam-notion-game-sync/0.1"},
        )
        try:
            payload: dict[str, Any] = read_json(request, timeout=self.timeout_seconds)
        except RuntimeError as error:
            raise SteamAPIError(str(error)) from None
        except HTTPError as error:
            if error.code in (401, 403):
                raise SteamAPIError("Steam rejected the API key.") from error
            raise SteamAPIError(f"Steam API returned HTTP {error.code}.") from error
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            raise SteamAPIError("Could not resolve the Steam profile URL.") from error
        result = payload.get("response", {})
        steam_id = str(result.get("steamid", ""))
        if result.get("success") != 1 or not steam_id:
            raise SteamAPIError("Steam could not find that custom profile URL.")
        return steam_id

    def get_owned_games(
        self, steam_id: str, *, include_played_free_games: bool = True
    ) -> list[SteamGame]:
        query = urlencode(
            {
                "key": self.api_key,
                "steamid": steam_id,
                "include_appinfo": "true",
                "include_played_free_games": str(include_played_free_games).lower(),
                "format": "json",
            }
        )
        request = Request(
            f"{self.endpoint}?{query}",
            headers={"User-Agent": "steam-notion-game-sync/0.1"},
        )
        try:
            payload: dict[str, Any] = read_json(request, timeout=self.timeout_seconds)
        except RuntimeError as error:
            raise SteamAPIError(str(error)) from None
        except HTTPError as error:
            if error.code in (401, 403):
                raise SteamAPIError(
                    "Steam rejected the API key or access to this profile."
                ) from error
            raise SteamAPIError(f"Steam API returned HTTP {error.code}.") from error
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            raise SteamAPIError(f"Could not read the Steam API response: {error}") from error

        response_data = payload.get("response")
        if not isinstance(response_data, dict):
            raise SteamAPIError("Steam returned an unexpected response format.")
        raw_games = response_data.get("games", [])
        if not isinstance(raw_games, list):
            raise SteamAPIError("Steam returned an invalid games list.")

        games = [SteamGame.from_api(item) for item in raw_games]
        artwork = load_artwork()
        games = [replace(game, artwork_url=artwork.get(str(game.app_id), "")) for game in games]
        return sorted(games, key=lambda game: game.name.casefold())
