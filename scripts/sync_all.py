"""Idempotently create/update changed Steam games in the configured Notion source."""

from steam_notion_sync.config import NotionConfig, SteamConfig, load_dotenv
from steam_notion_sync.service import NotionTarget, SteamLibrary, execute_sync, preview_sync
from steam_notion_sync.steam import SteamClient


def main() -> None:
    load_dotenv()
    steam_config = SteamConfig.from_env()
    notion_config = NotionConfig.from_env(require_data_source=True)
    games = SteamClient(steam_config.api_key).get_owned_games(steam_config.steam_id)
    target = NotionTarget("", notion_config.data_source_id, "Steam 游戏库")
    library = SteamLibrary(steam_config.steam_id, games)
    preview = preview_sync(library, notion_config.token, target)
    counts = preview.as_counts()
    print(
        f"Preview: {counts['create']} new, {counts['update']} changed, "
        f"{counts['unchanged']} unchanged."
    )

    def progress(current, total, result) -> None:
        if current % 25 == 0 or current == total:
            print(f"Progress: {current}/{total}")

    result = execute_sync(preview, notion_config.token, target, progress)
    print(
        f"Sync complete: created {result.created}, updated {result.updated}, "
        f"unchanged {result.unchanged}, failed {len(result.failures)}."
    )
    if result.failures:
        raise RuntimeError("Some games could not be synchronized; review the output above.")


if __name__ == "__main__":
    main()
