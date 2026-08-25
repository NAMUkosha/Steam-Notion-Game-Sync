"""Fetch six localized popular Steam tags and write only 游戏标签."""

import json
import time
from pathlib import Path

from steam_notion_sync.config import NotionConfig, SteamConfig, load_dotenv
from steam_notion_sync.notion import NotionClient
from steam_notion_sync.steam import SteamClient
from steam_notion_sync.store import SteamStoreClient, SteamStoreError


CACHE_PATH = Path(".tag-cache.json")


def load_cache() -> dict[str, list[str]]:
    if not CACHE_PATH.exists():
        return {}
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def save_cache(cache: dict[str, list[str]]) -> None:
    CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    load_dotenv()
    steam_config = SteamConfig.from_env()
    notion_config = NotionConfig.from_env(require_data_source=True)
    notion = NotionClient(notion_config.token)
    store = SteamStoreClient()

    games = SteamClient(steam_config.api_key).get_owned_games(steam_config.steam_id)
    pages = notion.query_pages(notion_config.data_source_id)
    page_by_app_id = {
        int(value): page
        for page in pages
        if (value := page.get("properties", {}).get("Steam AppID", {}).get("number"))
        is not None
    }
    cache = load_cache()
    tagged = empty = failed = 0

    for index, game in enumerate(games, start=1):
        page = page_by_app_id.get(game.app_id)
        if not page:
            continue
        key = str(game.app_id)
        if key in cache:
            tags = cache[key]
        else:
            try:
                tags = store.get_popular_tags(game.app_id, limit=6)
            except SteamStoreError as error:
                print(f"Warning: {error}", flush=True)
                failed += 1
                continue
            cache[key] = tags
            save_cache(cache)
            time.sleep(0.45)

        if tags:
            notion.update_game_tags(page["id"], tags)
            tagged += 1
        else:
            empty += 1
        if index % 20 == 0 or index == len(games):
            print(
                f"Progress: {index}/{len(games)} "
                f"(tagged {tagged}, empty {empty}, failed {failed})",
                flush=True,
            )
        time.sleep(0.36)

    print(
        f"Tag sync complete: tagged {tagged}, empty {empty}, failed {failed}.",
        flush=True,
    )


if __name__ == "__main__":
    main()
