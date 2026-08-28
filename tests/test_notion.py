import unittest

from steam_notion_sync.notion import GAME_DATABASE_PROPERTIES


class NotionSchemaTests(unittest.TestCase):
    def test_schema_matches_current_notion_property_order(self) -> None:
        self.assertEqual(
            list(GAME_DATABASE_PROPERTIES),
            [
                "游戏别名",
                "封面",
                "游戏平台",
                "游玩状态",
                "简评",
                "游戏时长(h)",
                "首次同步",
                "游戏标签",
                "最近游玩",
                "Steam 链接",
                "购买价格",
                "评分",
                "Steam AppID",
                "游戏名称",
            ],
        )

    def test_personal_alias_is_rich_text(self) -> None:
        self.assertEqual(GAME_DATABASE_PROPERTIES["游戏别名"], {"rich_text": {}})


if __name__ == "__main__":
    unittest.main()
