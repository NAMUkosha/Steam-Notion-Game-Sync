import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from steam_notion_sync.artwork import preview_artwork, apply_artwork, image_health
from steam_notion_sync.models import SteamGame


class ArtworkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        cache = patch('steam_notion_sync.artwork.CACHE_PATH', Path(temporary.name) / '.artwork-cache.json')
        cache.start()
        self.addCleanup(cache.stop)

    @patch('steam_notion_sync.artwork.image_health', return_value='ok')
    @patch('steam_notion_sync.artwork.resolve_artwork')
    def test_missing_icon_uses_real_steam_icon_without_replacing_cover(self, resolve, health):
        page={'id':'page','cover':{'type':'file','file':{'url':'uploaded-cover'}},'icon':None,
              'properties':{'游戏名称':{'title':[{'plain_text':'Game'}]},'Steam AppID':{'number':10},
                            '封面':{'files':[{'type':'file','file':{'url':'uploaded-art'}}]}}}
        game=SteamGame(10,'Game',0,icon_hash='real-icon-hash')
        rows=preview_artwork([page],[game])
        self.assertEqual(rows[0]['fields'],['icon'])
        self.assertEqual(rows[0]['icon_url'],game.icon_url)
        self.assertEqual(rows[0]['kind'],'repair')
        resolve.assert_not_called()

    @patch('steam_notion_sync.artwork.time.sleep')
    @patch('steam_notion_sync.artwork.remember_artwork')
    def test_icon_only_repair_does_not_write_other_fields(self, remember, sleep):
        client=Mock()
        apply_artwork([{'page_id':'page','name':'Game','kind':'repair','app_id':10,
                       'icon_url':'https://example.com/icon.jpg','fields':['icon']}],client)
        self.assertEqual(set(client._request.call_args.args[2]),{'icon'})
        remember.assert_not_called()

    @patch('steam_notion_sync.artwork.image_health',return_value='ok')
    def test_healthy_custom_icon_is_preserved(self, health):
        page={'id':'page','cover':{'type':'file','file':{'url':'uploaded-cover'}},'icon':{'type':'emoji','emoji':'🎮'},
              'properties':{'游戏名称':{'title':[{'plain_text':'Game'}]},'Steam AppID':{'number':10},
                            '封面':{'files':[{'type':'file','file':{'url':'uploaded-art'}}]}}}
        self.assertEqual(preview_artwork([page],[SteamGame(10,'Game',0,icon_hash='hash')]),[])

    @patch('steam_notion_sync.artwork.resolve_artwork', return_value='https://example.com/verified.jpg')
    def test_missing_cover_can_match_manual_row_without_changing_appid(self, resolve):
        page = {'id':'manual', 'cover':None, 'properties':{
            '游戏名称':{'title':[{'plain_text':'Elden Ring'}]},
            '封面':{'files':[{'type':'file', 'file':{'url':'private-upload'}}]},
        }}
        rows = preview_artwork([page], [SteamGame(1245620,'ELDEN RING',0)])
        self.assertEqual(rows[0]['kind'], 'repair')
        self.assertEqual(rows[0]['fields'], ['cover'])
        self.assertIn('AppID and personal fields will not be changed', rows[0]['message'])

    @patch('steam_notion_sync.artwork.urlopen', side_effect=TimeoutError)
    def test_timeout_is_not_proof_of_broken_image(self, request):
        self.assertEqual(image_health('https://example.com/image.jpg'), 'unknown')

    def test_unmatched_manual_record_is_not_guessed(self):
        page = {'id':'manual','properties':{'游戏名称':{'title':[{'plain_text':'Unknown'}]}}}
        rows=preview_artwork([page], [])
        self.assertEqual(rows[0]['kind'],'unverified')
        self.assertNotIn('url',rows[0])

    @patch('steam_notion_sync.artwork.time.sleep')
    @patch('steam_notion_sync.artwork.remember_artwork')
    def test_confirmed_repair_changes_only_requested_artwork(self, remember, sleep):
        client=Mock()
        rows=[{'page_id':'page','name':'Game','kind':'repair','app_id':10,'url':'https://example.com/header.jpg','fields':['cover']}]
        result=apply_artwork(rows,client)
        self.assertEqual(result[0]['kind'],'repaired')
        body=client._request.call_args.args[2]
        self.assertEqual(set(body),{'cover'})
        self.assertNotIn('properties',body)
        remember.assert_called_once_with(10,'https://example.com/header.jpg')
