import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from steam_notion_sync.tags import preview_tags, apply_tags
from steam_notion_sync.store import TAG_PATTERN


def page(tags=None):
    return {'id':'page', 'properties':{
        '游戏名称':{'title':[{'plain_text':'Game'}]},
        'Steam AppID':{'number':10},
        '游戏标签':{'multi_select':tags or []},
        '简评预览':{'type':'formula','formula':{'type':'string','string':'Preview…'}},
    }}


class TagTests(unittest.TestCase):
    @patch('steam_notion_sync.tags.time.sleep')
    @patch('steam_notion_sync.tags.SteamStoreClient')
    def test_empty_cache_is_retried_and_existing_tags_are_skipped(self, store, sleep):
        store.return_value.get_popular_tags.return_value=['动作','冒险']
        with tempfile.TemporaryDirectory() as directory:
            cache=Path(directory)/'tags.json'
            cache.write_text(json.dumps({'10':[]}))
            with patch('steam_notion_sync.tags.CACHE_PATH',cache):
                rows=preview_tags([page(),page([{'name':'My tag'}])],[])
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['kind'],'fill')
            self.assertEqual(rows[0]['tags'],['动作','冒险'])
            store.return_value.get_popular_tags.assert_called_once_with(10,limit=6)

    @patch('steam_notion_sync.tags.time.sleep')
    def test_tags_added_after_preview_are_not_overwritten(self, sleep):
        client=Mock()
        client.retrieve_page.return_value=page([{'name':'New user tag'}])
        results=apply_tags([{'page_id':'page','name':'Game','kind':'fill','tags':['动作']}],client)
        self.assertEqual(results[0]['kind'],'skipped')
        client.update_game_tags.assert_not_called()

    def test_tag_parser_accepts_additional_css_classes(self):
        html='''<a href="x" class="app_tag extra">Action</a><a class='selected app_tag'>Puzzle</a><a class="app_tag_count">Wrong</a>'''
        self.assertEqual(TAG_PATTERN.findall(html),['Action','Puzzle'])
