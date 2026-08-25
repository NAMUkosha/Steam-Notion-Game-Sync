"""Read-only Notion schema inspection. Never prints the integration token."""

from steam_notion_sync.config import NotionConfig, load_dotenv
from steam_notion_sync.notion import NotionClient, plain_text


def main() -> None:
    load_dotenv()
    config = NotionConfig.from_env()
    client = NotionClient(config.token)
    sources = client.search_data_sources()
    print(f"Notion connection OK: {len(sources)} accessible data source(s)\n")
    if not sources:
        visible = client._request("POST", "/search", {"page_size": 100})
        print("Other accessible objects:")
        for item in visible.get("results", []):
            title = plain_text(item.get("title"))
            if not title and item.get("properties"):
                for prop in item["properties"].values():
                    if prop.get("type") == "title":
                        title = plain_text(prop.get("title"))
                        break
            print(f"  - {item.get('object')}: {title or '(untitled)'} [{item.get('id')}]")
            if item.get("object") == "page":
                children = client.retrieve_block_children(item["id"])
                print("    Child blocks:")
                for child in children:
                    child_type = child.get("type", "unknown")
                    child_title = ""
                    if isinstance(child.get(child_type), dict):
                        child_title = plain_text(child[child_type].get("rich_text"))
                        child_title = child_title or child[child_type].get("title", "")
                    print(
                        f"      - {child_type}: {child_title or '(untitled)'} "
                        f"[{child.get('id')}]"
                    )
        return
    for source in sources:
        source_id = source["id"]
        details = client.retrieve_data_source(source_id)
        title = plain_text(details.get("title")) or "(untitled)"
        print(f"DATA SOURCE: {title}")
        print(f"ID: {source_id}")
        for name, prop in details.get("properties", {}).items():
            prop_type = prop.get("type", "unknown")
            relation_target = ""
            if prop_type == "relation":
                relation_target = f" -> {prop.get('relation', {}).get('data_source_id', '?')}"
            print(f"  - {name}: {prop_type}{relation_target}")
        print()


if __name__ == "__main__":
    main()
