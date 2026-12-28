import unittest
from unittest.mock import Mock

from steam_notion_sync.notion import GAME_DATABASE_PROPERTIES, NotionClient
from steam_notion_sync.models import SteamGame
from steam_notion_sync.service import validate_schema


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

    def test_extra_formula_column_is_allowed_and_never_written(self):
        schema={name:{'type':next(iter(definition))} for name,definition in GAME_DATABASE_PROPERTIES.items()}
        schema['简评预览']={'type':'formula','formula':{'expression':'your existing formula'}}
        self.assertEqual(validate_schema({'properties':schema}),[])
        client=NotionClient('test-token')
        client._request=Mock(return_value={})
        client.update_game_page('page',SteamGame(10,'Game',60))
        client.update_game_tags('page',['Action'])
        for call in client._request.call_args_list:
            body=call.args[2]
            self.assertNotIn('简评预览',body['properties'])
            self.assertNotIn('简评',body['properties'])
            self.assertNotIn('评分',body['properties'])
        self.assertEqual(set(client._request.call_args_list[-1].args[2]['properties']),{'游戏标签'})


if __name__ == "__main__":
    unittest.main()
