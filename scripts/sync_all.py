"""Idempotently create/update all Steam games in the configured Notion source."""

import time
from datetime import datetime
from zoneinfo import ZoneInfo

from steam_notion_sync.config import NotionConfig, SteamConfig, load_dotenv
from steam_notion_sync.notion import NotionClient
from steam_notion_sync.steam import SteamClient


def app_id_from_page(page: dict) -> int | None:
    value = page.get("properties", {}).get("Steam AppID", {}).get("number")
    return int(value) if value is not None else None


def main() -> None:
    load_dotenv()
    steam_config = SteamConfig.from_env()
    notion_config = NotionConfig.from_env(require_data_source=True)
    notion = NotionClient(notion_config.token)

    games = SteamClient(steam_config.api_key).get_owned_games(steam_config.steam_id)
    pages = notion.query_pages(notion_config.data_source_id)
    existing = {
        app_id: page
        for page in pages
        if (app_id := app_id_from_page(page)) is not None
    }
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    created = updated = 0

    print(f"Syncing {len(games)} Steam games; {len(existing)} existing Notion rows.")
    for index, game in enumerate(games, start=1):
        page = existing.get(game.app_id)
        if page:
            notion.update_game_page(page["id"], game)
            updated += 1
        else:
            notion.create_game_page(notion_config.data_source_id, game, today)
            created += 1
        if index % 25 == 0 or index == len(games):
            print(f"Progress: {index}/{len(games)} (created {created}, updated {updated})")
        time.sleep(0.36)

    print(f"Sync complete: created {created}, updated {updated}, total {len(games)}.")


if __name__ == "__main__":
    main()
