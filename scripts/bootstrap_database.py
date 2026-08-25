"""Create a reusable Steam game database below a configured Notion page."""

from steam_notion_sync.config import NotionConfig, load_dotenv
from steam_notion_sync.notion import NotionClient


def main() -> None:
    load_dotenv()
    config = NotionConfig.from_env()
    if not config.parent_page_id:
        raise RuntimeError("Set NOTION_PARENT_PAGE_ID before creating a database.")

    notion = NotionClient(config.token)
    database_id, data_source_id = notion.create_game_database(config.parent_page_id)
    print(f"Database created: {database_id}")
    print(f"Data source created: {data_source_id}")
    print("Add this value to .env:")
    print(f"NOTION_DATA_SOURCE_ID={data_source_id}")


if __name__ == "__main__":
    main()
