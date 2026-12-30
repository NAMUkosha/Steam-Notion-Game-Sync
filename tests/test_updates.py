import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from steam_notion_sync.updates import prepare_updates, public_updates, apply_updates
from test_service import game, page_for


class UnifiedUpdateTests(unittest.TestCase):
    def setUp(self):
        self.game = game()
        self.page = page_for(self.game)
        self.page['properties']['游戏时长(h)']['number'] = 0
        self.target = SimpleNamespace(data_source_id='source')

    def apply(self, plan, page=None):
        client = Mock()
        client.query_pages.return_value = [page or self.page]
        client.retrieve_page.return_value = page or self.page
        client._request.return_value = {'id':'created'}
        with patch('steam_notion_sync.updates.time.sleep'), patch('steam_notion_sync.updates.remember_artwork'):
            rows = apply_updates(plan, client, self.target)
        return client, rows

    @patch('steam_notion_sync.updates.preview_tags')
    @patch('steam_notion_sync.updates.preview_artwork')
    def test_activity_only_does_not_call_other_checks_or_write_personal_fields(self, artwork, tags):
        self.page['properties']['简评预览'] = {'formula':{'string':'personal'}}
        plan = prepare_updates([self.game], [self.page], ['activity'])
        artwork.assert_not_called(); tags.assert_not_called()
        client, rows = self.apply(plan)
        body = client._request.call_args.args[2]
        self.assertEqual(set(body), {'properties'})
        self.assertEqual(set(body['properties']), {'游戏时长(h)'})
        self.assertEqual(rows[0]['kind'], 'updated')
        self.assertEqual(public_updates(plan)['groups'][0]['count'], 1)
        self.assertNotIn('operations', public_updates(plan))

    def test_activity_skips_games_absent_from_owned_library(self):
        self.page['properties']['游戏时长(h)']['number'] = 42
        plan = prepare_updates([], [self.page], ['activity'])
        preview = public_updates(plan)
        self.assertFalse(preview['has_changes'])
        self.assertEqual(preview['overview']['attention'], 0)
        self.assertEqual(preview['groups'][0]['rows'], [])
        self.assertEqual(plan['operations'], [])

    def test_unchecked_games_does_not_create_new_games(self):
        plan = prepare_updates([self.game], [], ['activity'])
        self.assertEqual(plan['operations'], [])

    def test_new_game_includes_only_selected_basic_fields(self):
        plan = prepare_updates([self.game], [], ['games'])
        props = plan['operations'][0]['body']['properties']
        self.assertEqual(set(props), {'游戏名称','Steam AppID','游戏平台','Steam 链接','首次同步'})
        client, rows = self.apply(plan)
        # A matching record appearing after checking needs neither a duplicate nor a no-op PATCH.
        client._request.assert_not_called()
        self.assertEqual(rows[0]['kind'],'skipped')

    @patch('steam_notion_sync.updates.preview_tags')
    def test_tags_added_after_check_are_preserved(self, tags):
        tags.return_value = [{'page_id':self.page['id'],'name':self.game.name,'kind':'fill','tags':['Action']}]
        plan = prepare_updates([], [self.page], ['tags'])
        current = deepcopy(self.page)
        current['properties']['游戏标签']={'multi_select':[{'name':'Personal'}]}
        client, rows = self.apply(plan, current)
        client._request.assert_not_called()
        self.assertEqual(rows[0]['kind'],'skipped')

    @patch('steam_notion_sync.updates.preview_artwork')
    def test_artwork_changed_after_check_is_preserved(self, artwork):
        self.page.pop('cover')
        artwork.return_value = [{'page_id':self.page['id'],'app_id':10,'name':self.game.name,
                                'kind':'repair','fields':['cover'],'url':'https://example.com/image'}]
        plan = prepare_updates([], [self.page], ['artwork'])
        current = deepcopy(self.page)
        current['cover']={'external':{'url':'https://example.com/personal'}}
        client, rows = self.apply(plan, current)
        client._request.assert_not_called()
        self.assertEqual(rows[0]['kind'],'skipped')

    @patch('steam_notion_sync.updates.preview_tags')
    def test_multiple_categories_merge_into_one_update(self, tags):
        tags.return_value = [{'page_id':self.page['id'],'name':self.game.name,'kind':'fill','tags':['Action']}]
        plan = prepare_updates([self.game], [self.page], ['activity','tags'])
        self.assertEqual(len(plan['operations']),1)
        self.assertEqual(plan['overview']['update'],1)
        client, _ = self.apply(plan)
        self.assertEqual(set(client._request.call_args.args[2]['properties']),{'游戏时长(h)','游戏标签'})

    @patch('steam_notion_sync.updates.preview_tags')
    def test_failed_category_cannot_apply_partial_unreviewed_changes(self, tags):
        tags.return_value = [{'page_id':self.page['id'],'name':self.game.name,'kind':'fill','tags':['Action']},
                             {'page_id':'invalid','name':'Bad','kind':'fill','tags':['Bad']}]
        plan = prepare_updates([self.game], [self.page], ['activity','tags'])
        self.assertEqual(plan['groups'][1]['status'],'error')
        self.assertEqual(set(plan['operations'][0]['body']['properties']),{'游戏时长(h)'})

    def test_unsupported_selection_rejected(self):
        for selected in ([], ['unknown']):
            with self.assertRaises(ValueError): prepare_updates([],[],selected)

class UnifiedRouteTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from steam_notion_sync.web import AppState, create_app
        self.state = AppState(session_token='test-session')
        self.state.notion_token = 'synthetic-token'
        self.state.target = SimpleNamespace(data_source_id='source')
        self.client = TestClient(create_app(self.state))
        self.headers = {'X-Session-Token':'test-session'}

    def test_checks_require_auth_and_supported_selection(self):
        self.assertEqual(self.client.post('/api/updates/check',json={'categories':['tags']}).status_code,403)
        for selected in ([], ['unknown']):
            self.assertEqual(self.client.post('/api/updates/check',headers=self.headers,json={'categories':selected}).status_code,400)
        self.assertEqual(self.client.post('/api/updates/check',headers=self.headers,json={'categories':['activity']}).status_code,409)

    @patch('steam_notion_sync.web.apply_updates')
    @patch('steam_notion_sync.web.prepare_updates')
    @patch('steam_notion_sync.web.NotionClient')
    def test_check_is_read_only_and_confirmation_consumes_plan_once(self, notion, prepare, apply):
        prepare.return_value = {'operations':[{'synthetic':True}],'overview':{'create':0,'update':1,'unchanged':0},'groups':[]}
        apply.return_value = [{'name':'Example','kind':'updated'}]
        response = self.client.post('/api/updates/check',headers=self.headers,json={'categories':['tags']})
        self.assertEqual(response.status_code,200)
        apply.assert_not_called()
        notion.return_value._request.assert_not_called()
        self.assertEqual(prepare.call_args.args[2],['tags'])
        self.assertNotIn('operations',response.json())
        self.assertEqual(self.client.post('/api/updates/apply',headers=self.headers).status_code,200)
        self.assertEqual(self.client.post('/api/updates/apply',headers=self.headers).status_code,409)
        apply.assert_called_once()

    @patch('steam_notion_sync.web.prepare_updates',side_effect=RuntimeError('private context'))
    @patch('steam_notion_sync.web.NotionClient')
    def test_failed_check_clears_previous_plan(self, notion, prepare):
        self.state.updates_preview = {'operations':[{}]}
        response = self.client.post('/api/updates/check',headers=self.headers,json={'categories':['tags']})
        self.assertEqual(response.status_code,400)
        self.assertNotIn('private context',response.text)
        self.assertIsNone(self.state.updates_preview)
        self.assertFalse(self.state.manual_busy)
