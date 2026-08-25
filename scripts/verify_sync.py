"""Read-only row-count and AppID uniqueness verification."""

from steam_notion_sync.config import NotionConfig, load_dotenv
from steam_notion_sync.notion import NotionClient


def main() -> None:
    load_dotenv()
    config = NotionConfig.from_env(require_data_source=True)
    pages = NotionClient(config.token).query_pages(config.data_source_id)
    app_ids = [
        page.get("properties", {}).get("Steam AppID", {}).get("number")
        for page in pages
    ]
    populated = [int(value) for value in app_ids if value is not None]
    print(f"Rows: {len(pages)}")
    print(f"Rows with AppID: {len(populated)}")
    print(f"Unique AppIDs: {len(set(populated))}")
    print(f"Duplicate AppIDs: {len(populated) - len(set(populated))}")


if __name__ == "__main__":
    main()
