import unittest
from datetime import datetime, timezone

from steam_notion_sync.models import SteamGame
from steam_notion_sync.service import (
    SyncError,
    build_preview,
    page_matches_game,
    parse_notion_id,
    parse_steam_profile_url,
    validate_schema,
)
from steam_notion_sync.notion import GAME_DATABASE_PROPERTIES


def game(last_played=True) -> SteamGame:
    return SteamGame(
        app_id=10,
        name="Example Game",
        playtime_minutes=90,
        last_played_at=(
            datetime(2024, 1, 2, 3, 4, tzinfo=timezone.utc) if last_played else None
        ),
    )


def page_for(item: SteamGame, **personal):
    date_value = (
        {"start": item.last_played_at.isoformat(), "end": None}
        if item.last_played_at
        else None
    )
    properties = {
        "游戏名称": {"type": "title", "title": [{"plain_text": item.name}]},
        "Steam AppID": {"type": "number", "number": item.app_id},
        "游戏平台": {"type": "select", "select": {"name": "Steam"}},
        "游戏时长(h)": {"type": "number", "number": item.playtime_hours},
        "Steam 链接": {"type": "url", "url": item.store_url},
        "封面": {
            "type": "files",
            "files": [{"external": {"url": item.header_image_url}}],
        },
        "最近游玩": {"type": "date", "date": date_value},
        "游戏别名": {"type": "rich_text", "rich_text": personal.get("alias", [])},
        "评分": {"type": "number", "number": personal.get("rating")},
    }
    return {"id": "page-10", "properties": properties}


class URLParsingTests(unittest.TestCase):
    def test_parses_numeric_and_vanity_steam_urls(self) -> None:
        self.assertEqual(
            parse_steam_profile_url(
                "https://steamcommunity.com/profiles/76561198000000000/"
            ),
            ("profiles", "76561198000000000"),
        )
        self.assertEqual(
            parse_steam_profile_url("https://steamcommunity.com/id/example/?x=1"),
            ("id", "example"),
        )

    def test_rejects_non_steam_url(self) -> None:
        with self.assertRaises(SyncError):
            parse_steam_profile_url("https://example.com/id/example")

    def test_parses_notion_urls_with_query_parameters(self) -> None:
        expected = "e927777f-0c23-4804-ba4f-f42be5b89ad0"
        self.assertEqual(
            parse_notion_id(
                "https://app.notion.com/p/e927777f0c234804ba4ff42be5b89ad0?v=abc"
            ),
            expected,
        )
        self.assertEqual(
            parse_notion_id(
                "https://www.notion.so/My-DB-e927777f0c234804ba4ff42be5b89ad0"
            ),
            expected,
        )


class SchemaAndPreviewTests(unittest.TestCase):
    def test_schema_validation_reports_missing_and_wrong_types(self) -> None:
        actual = {
            name: {"type": next(iter(definition))}
            for name, definition in GAME_DATABASE_PROPERTIES.items()
        }
        self.assertEqual(validate_schema({"properties": actual}), [])
        del actual["游戏别名"]
        actual["评分"] = {"type": "rich_text"}
        problems = validate_schema({"properties": actual})
        self.assertTrue(any("游戏别名" in problem for problem in problems))
        self.assertTrue(any("评分" in problem for problem in problems))

    def test_preview_classifies_create_update_and_unchanged(self) -> None:
        same = game()
        changed = SteamGame(app_id=11, name="Changed", playtime_minutes=120)
        changed_page = page_for(changed)
        changed_page["properties"]["游戏时长(h)"]["number"] = 0
        new = SteamGame(app_id=12, name="New", playtime_minutes=0)
        preview = build_preview([same, changed, new], [page_for(same), changed_page])
        self.assertEqual(preview.as_counts(), {"create": 1, "update": 1, "unchanged": 1})

    def test_personal_properties_do_not_affect_comparison(self) -> None:
        item = game()
        page = page_for(item, alias=[{"plain_text": "我的别名"}], rating=9.5)
        self.assertTrue(page_matches_game(page, item))

    def test_empty_last_played_date_matches(self) -> None:
        item = game(last_played=False)
        self.assertTrue(page_matches_game(page_for(item), item))


if __name__ == "__main__":
    unittest.main()
