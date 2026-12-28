import json
import unittest
from urllib.parse import unquote
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from steam_notion_sync.family import parse_export, build_family_preview, apply_family, public_preview, export_bookmarklet
from steam_notion_sync.service import SteamLibrary, NotionTarget
from steam_notion_sync.web import AppState, create_app

STEAM_ID = '76561198000000000'


def varint(value):
    data = bytearray()
    while value > 127:
        data.append((value & 127) | 128)
        value >>= 7
    data.append(value)
    return bytes(data)


def numeric(field, value):
    return varint(field << 3) + varint(value)


def binary_export(minutes=120):
    name = b'ELDEN RING'
    app = numeric(1, 1245620) + numeric(13, minutes) + numeric(12, 1700000000) + numeric(14, 1)
    app += varint((6 << 3) | 2) + varint(len(name)) + name
    return b'\x0a' + varint(len(app)) + app + b'\x11' + int(STEAM_ID).to_bytes(8, 'little')


def json_export(**app):
    game = {'appid':1245620, 'name':'ELDEN RING'} | app
    return json.dumps({'response':{'owner_steamid':STEAM_ID, 'apps':[game]}}).encode()


def notion_page(hours=1, last='2023-01-01T00:00:00Z'):
    return {'id':'page', 'properties':{
        '游戏名称':{'title':[{'plain_text':'艾尔登法环'}]},
        'Steam AppID':{'number':1245620},
        '游戏时长(h)':{'number':hours},
        '最近游玩':{'date':{'start':last} if last else None},
        '简评预览':{'formula':{'string':'User formula preview'}},
        '简评':{'rich_text':[{'plain_text':'User review'}]},
    }}


class FamilyParserTests(unittest.TestCase):
    def test_bookmarklet_contains_only_the_bundled_exporter(self):
        url = export_bookmarklet()
        self.assertTrue(url.startswith('javascript:'))
        source = unquote(url[len('javascript:'):])
        self.assertIn("location.origin !== 'https://store.steampowered.com'", source)
        self.assertIn("save.download = 'family-library.json'", source)
        self.assertNotIn('document.cookie', source)
        self.assertNotIn('127.0.0.1', source)

    def test_binary_keeps_minutes_and_reads_last_played(self):
        games = parse_export(binary_export(), STEAM_ID)
        self.assertEqual(games[0]['minutes'], 120)
        self.assertEqual(games[0]['app_id'], 1245620)
        self.assertEqual(games[0]['last_played'], '2023-11-14T22:13:20+00:00')

    def test_account_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'account'):
            parse_export(binary_export(), '76561198000000001')

    def test_zero_or_absent_metrics_are_unavailable(self):
        game = parse_export(json_export(rt_playtime=0, rt_last_played=0), STEAM_ID)[0]
        self.assertIsNone(game['minutes'])
        self.assertIsNone(game['last_played'])

    def test_normalized_json_and_bom_are_supported(self):
        data = {'steamid':STEAM_ID,'games':[{'appid':10,'name':'Game','playtime_minutes':60,'last_played':'2024-01-01'}]}
        game = parse_export(b'\xef\xbb\xbf' + json.dumps(data).encode(), STEAM_ID)[0]
        self.assertEqual(game['minutes'],60)
        self.assertEqual(game['last_played'],'2024-01-01')

    def test_truncation_html_empty_and_duplicate_ids_are_rejected(self):
        duplicate = json.dumps({'steamid':STEAM_ID,'games':[{'appid':10,'name':'A'},{'appid':10,'name':'B'}]}).encode()
        for data in [b'', b'<html>Sign in</html>', b'\x0a\xff', duplicate]:
            with self.subTest(data=data[:20]), self.assertRaises(ValueError):
                parse_export(data, STEAM_ID)


class FamilyPreviewTests(unittest.TestCase):
    def test_existing_localized_name_is_kept_and_only_times_change(self):
        games = parse_export(binary_export(), STEAM_ID)
        result = build_family_preview(games,[notion_page()])
        self.assertEqual(result['rows'][0]['name'],'艾尔登法环')
        self.assertEqual(result['rows'][0]['kind'],'update')
        self.assertEqual({c['field'] for c in result['rows'][0]['changes']},{'playtime','last_played'})
        self.assertNotIn('game', public_preview(result)['rows'][0])

    def test_older_or_missing_data_does_not_replace_history(self):
        for data in [json_export(), binary_export()]:
            result=build_family_preview(parse_export(data,STEAM_ID),[notion_page(999,'2025-01-01T00:00:00Z')])
            self.assertEqual(result['rows'][0]['kind'],'unchanged')
            self.assertEqual(result['rows'][0]['changes'],[])

    def test_unplayed_new_games_are_excluded(self):
        result=build_family_preview(parse_export(json_export(),STEAM_ID),[])
        self.assertEqual(result['rows'],[])
        self.assertEqual(result['skipped_unplayed'],1)

    def test_duplicate_database_ids_block_import(self):
        result=build_family_preview(parse_export(binary_export(),STEAM_ID),[notion_page(),notion_page()])
        self.assertEqual(result['rows'][0]['kind'],'blocked')

    @patch('steam_notion_sync.family.time.sleep')
    def test_apply_only_writes_times_and_preserves_formula(self, sleep):
        game=parse_export(binary_export(),STEAM_ID)
        page=notion_page()
        preview=build_family_preview(game,[page])
        client=Mock()
        client.query_pages.return_value=[page]
        client.retrieve_page.return_value=page
        result=apply_family(preview,client,NotionTarget('db','source','Test'))
        self.assertEqual(result[0]['kind'],'updated')
        props=client._request.call_args.args[2]['properties']
        self.assertEqual(set(props),{'游戏时长(h)','最近游玩'})

    @patch('steam_notion_sync.family.time.sleep')
    def test_retry_rechecks_created_page_instead_of_creating_again(self, sleep):
        games=parse_export(binary_export(),STEAM_ID)
        preview=build_family_preview(games,[])
        client=Mock()
        client.query_pages.return_value=[notion_page()]
        client.retrieve_page.return_value=notion_page()
        result=apply_family(preview,client,NotionTarget('db','source','Test'))
        self.assertEqual(result[0]['kind'],'updated')
        self.assertEqual(client._request.call_args.args[0],'PATCH')

    @patch('steam_notion_sync.family.time.sleep')
    def test_new_date_only_game_does_not_invent_zero_playtime(self, sleep):
        games=parse_export(json_export(rt_last_played=1700000000),STEAM_ID)
        preview=build_family_preview(games,[])
        client=Mock()
        client.query_pages.return_value=[]
        client._request.return_value={'id':'new-page'}
        apply_family(preview,client,NotionTarget('db','source','Test'))
        self.assertNotIn('游戏时长(h)',client._request.call_args.args[2]['properties'])


class FamilyAPITests(unittest.TestCase):
    def setUp(self):
        self.state=AppState(session_token='test-session',library=SteamLibrary(STEAM_ID,[]),
                            target=NotionTarget('db','source','Test'),notion_token='dummy-token')
        self.client=TestClient(create_app(self.state))
        self.headers={'X-Session-Token':'test-session','Content-Type':'application/octet-stream'}

    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.apply_family',return_value=[])
    def test_preview_is_read_only_and_confirmation_can_only_run_once(self, apply, notion):
        notion.return_value.query_pages.return_value=[notion_page()]
        response=self.client.post('/api/family/preview',headers=self.headers,content=binary_export())
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['counts']['update'],1)
        apply.assert_not_called()
        self.assertEqual(self.client.post('/api/family/apply',headers=self.headers).status_code,200)
        self.assertEqual(self.client.post('/api/family/apply',headers=self.headers).status_code,409)
        apply.assert_called_once()

    @patch('steam_notion_sync.web.NotionClient')
    def test_wrong_account_file_never_reaches_notion(self, notion):
        self.state.library=SteamLibrary('76561198000000001',[])
        response=self.client.post('/api/family/preview',headers=self.headers,content=binary_export())
        self.assertEqual(response.status_code,400)
        notion.assert_not_called()
        self.assertIsNone(self.state.family_preview)
        self.assertFalse(self.state.manual_busy)

    @patch('steam_notion_sync.web.MAX_BYTES',16)
    def test_oversized_file_and_missing_session_are_rejected(self):
        self.assertEqual(self.client.post('/api/family/preview',content=b'x'*17).status_code,403)
        self.assertEqual(self.client.post('/api/family/preview',headers=self.headers,content=b'x'*17).status_code,413)
        self.assertFalse(self.state.manual_busy)
