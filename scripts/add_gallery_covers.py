"""Add a gallery-selectable cover property and populate every game row."""

import time

from steam_notion_sync.config import NotionConfig, SteamConfig, load_dotenv
from steam_notion_sync.notion import NotionClient
from steam_notion_sync.steam import SteamClient


def main() -> None:
    load_dotenv()
    steam_config = SteamConfig.from_env()
    notion_config = NotionConfig.from_env(require_data_source=True)
    notion = NotionClient(notion_config.token)

    schema = notion.retrieve_data_source(notion_config.data_source_id)
    if "封面" not in schema.get("properties", {}):
        notion.update_data_source_properties(
            notion_config.data_source_id, {"封面": {"files": {}}}
        )
        print("Added Files property: 封面", flush=True)

    games = SteamClient(steam_config.api_key).get_owned_games(steam_config.steam_id)
    pages = notion.query_pages(notion_config.data_source_id)
    page_by_app_id = {
        int(value): page
        for page in pages
        if (value := page.get("properties", {}).get("Steam AppID", {}).get("number"))
        is not None
    }
    updated = 0
    for index, game in enumerate(games, start=1):
        page = page_by_app_id.get(game.app_id)
        if not page:
            continue
        notion.update_game_page(page["id"], game)
        updated += 1
        if index % 25 == 0 or index == len(games):
            print(f"Progress: {index}/{len(games)}", flush=True)
        time.sleep(0.36)
    print(f"Gallery covers updated: {updated}", flush=True)


if __name__ == "__main__":
    main()
