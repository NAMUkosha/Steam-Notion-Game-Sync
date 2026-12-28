import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from steam_notion_sync.service import SteamCredentials, SteamLibrary, NotionTarget
from steam_notion_sync.web import AppState, create_app
from steam_notion_sync.settings import load_settings


class SavedConnectionsTests(unittest.TestCase):
    def test_legacy_env_reuses_credentials_without_returning_them(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.sync-settings.json'
            (path.parent / '.env').write_text('STEAM_API_KEY=steam-secret\nSTEAM_ID=76561198000000000\nNOTION_TOKEN=notion-secret\nNOTION_DATA_SOURCE_ID=source\n')
            client = TestClient(create_app(AppState(session_token='session'), settings_path=path))
            result = client.get('/api/settings', headers={'X-Session-Token': 'session'})
            self.assertTrue(result.json()['configured'])
            self.assertTrue(result.json()['has_data_source'])
            self.assertEqual(result.json()['steam_url'], 'https://steamcommunity.com/profiles/76561198000000000')
            self.assertNotIn('steam-secret', result.text)
            self.assertNotIn('notion-secret', result.text)
            # Existing JSON takes precedence over the old .env.
            path.write_text('{}')
            self.assertEqual(load_settings(path), {})

    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.resolve_steam_library')
    def test_manual_connection_does_not_require_steam(self, resolve, notion):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            path.write_text(json.dumps({'notion_token':'notion-secret','data_source_id':'source'}))
            notion.return_value.retrieve_data_source.return_value = {'parent':{'database_id':'db'},'title':[]}
            state = AppState(session_token='session')
            client = TestClient(create_app(state, settings_path=path))
            result = client.post('/api/settings/connect?steam=false', headers={'X-Session-Token':'session'})
            self.assertEqual(result.status_code, 200)
            resolve.assert_not_called()
            self.assertEqual(state.target.database_id, 'db')

    def test_save_restart_and_reconnect_without_recreating_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            state = AppState(session_token='session')
            state.steam_credentials = SteamCredentials('private-steam-key', 'https://steamcommunity.com/id/example')
            state.notion_token = 'private-notion-token'
            state.target = NotionTarget('a' * 32, 'source', 'Games')
            headers = {'X-Session-Token': 'session'}
            client = TestClient(create_app(state, settings_path=path))
            self.assertFalse(client.get('/api/settings', headers=headers).json()['configured'])
            self.assertEqual(client.post('/api/settings/save', headers=headers).status_code, 200)
            self.assertEqual(json.loads(path.read_text())['steam_key'], 'private-steam-key')
            if os.name != 'nt':
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            restarted = TestClient(create_app(AppState(session_token='session'), settings_path=path))
            settings = restarted.get('/api/settings', headers=headers)
            self.assertTrue(settings.json()['configured'])
            self.assertNotIn('private-steam-key', settings.text)
            self.assertNotIn('private-notion-token', settings.text)
            self.assertEqual(restarted.get('/api/settings').status_code, 403)
            with patch('steam_notion_sync.web.resolve_steam_library', return_value=SteamLibrary('id', [])), patch('steam_notion_sync.web.prepare_notion_target', return_value=state.target) as prepare:
                self.assertEqual(restarted.post('/api/settings/connect', headers=headers).status_code, 200)
                self.assertEqual(prepare.call_args.args[0].target_mode, 'connect')

    def test_invalid_config_is_reported_without_echoing_its_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            path.write_text('broken private-secret')
            client = TestClient(create_app(AppState(session_token='session'), settings_path=path))
            result = client.get('/api/settings', headers={'X-Session-Token': 'session'})
            self.assertEqual(result.status_code, 400)
            self.assertNotIn('private-secret', result.text)
