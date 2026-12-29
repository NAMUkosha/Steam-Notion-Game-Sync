import json
import re
import tempfile
import threading
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from steam_notion_sync.metric_schema import PLAYTIME, plan_schema, apply_schema
from steam_notion_sync.metrics import MetricReader
from steam_notion_sync.updates import prepare_updates, public_updates, apply_updates
from test_service import game, page_for


class SchemaClient:
    """A schema response contract that rejects formulas referencing missing inputs."""
    def __init__(self, schema):
        self.schema = deepcopy(schema)
        self.changes = []

    def retrieve_data_source(self, source):
        return {'properties':deepcopy(self.schema)}

    def update_data_source_properties(self, source, changes):
        self.changes.append(deepcopy(changes))
        for name, definition in changes.items():
            if 'formula' in definition:
                refs = re.findall(r'prop\(("(?:[^"\\]|\\.)*")\)', definition['formula']['expression'])
                if any(json.loads(ref) not in self.schema for ref in refs):
                    raise ValueError('Formula refers to an unknown property')
            self.schema[name] = {**deepcopy(definition),'type':next(iter(definition)),
                                 'id':self.schema.get(name, {}).get('id', 'id-'+name)}
        return {'properties':deepcopy(self.schema)}


class MetricSchemaTests(unittest.TestCase):
    def setUp(self):
        self.schema={PLAYTIME:{'id':'hours','type':'number','number':{'format':'number'}}}
        self.target=SimpleNamespace(data_source_id='source')

    def test_current_dock_names_and_edited_formulas_are_preserved(self):
        achievement = 'if(and(prop("Total Achievements") > 0, format(prop("Achievements Unlocked")) != ""), prop("Achievements Unlocked") / prop("Total Achievements"), toNumber(""))'
        score = f'if(and(prop("Retail Price") > 0, prop("{PLAYTIME}") > 0), round(prop("{PLAYTIME}") / prop("Retail Price") * 1000) / 10, toNumber(""))'
        schema={**self.schema,
            'Retail Price':{'type':'number'},'Achievements Unlocked':{'type':'number'},'Total Achievements':{'type':'number'},
            'Achievement Progress':{'type':'formula','formula':{'expression':achievement}},
            'Value Score':{'type':'formula','formula':{'expression':score}}}
        plan=plan_schema(schema,{'prices','achievements'})
        self.assertEqual(plan['changes'],[])
        self.assertNotIn('Retail Price per Hour',plan['required'])
        client=SchemaClient(schema)
        self.assertEqual(apply_schema(plan,client,self.target),0)
        self.assertEqual(client.schema,schema)
        fresh=plan_schema(self.schema,{'prices','achievements'})
        self.assertEqual(fresh['required']['Value Score']['formula']['expression'],score)
        self.assertEqual(fresh['required']['Achievement Progress']['formula']['expression'],achievement)

    def test_value_score_can_be_omitted_without_recreating_retired_hourly_column(self):
        plan=plan_schema({}, {'prices'}, include_value_score=False)
        self.assertEqual(set(plan['required']),{'Retail Price'})

    def test_first_setup_has_exactly_three_source_columns_and_two_formulas(self):
        plan=plan_schema(self.schema,{'prices','achievements'})
        self.assertEqual({c['name']:c['type'] for c in plan['changes']},{
            'Retail Price':'number','Achievements Unlocked':'number','Total Achievements':'number',
            'Achievement Progress':'formula','Value Score':'formula'})
        client=SchemaClient(self.schema)
        self.assertEqual(apply_schema(plan,client,self.target),5)
        self.assertEqual(len(client.changes),2)
        self.assertTrue(all('number' in value for value in client.changes[0].values()))
        self.assertTrue(all('formula' in value for value in client.changes[1].values()))
        progress=client.schema['Achievement Progress']['formula']['expression']
        hourly=client.schema['Value Score']['formula']['expression']
        self.assertIn('prop("Total Achievements") > 0',progress)
        self.assertIn('format(prop("Achievements Unlocked")) != ""',progress)
        self.assertIn('prop("Retail Price") > 0',hourly)
        self.assertIn('/ prop("Retail Price") * 1000) / 10',hourly)
        self.assertIn('> 0',hourly)
        self.assertTrue(progress.endswith(', toNumber(""))'))
        self.assertTrue(hourly.endswith(', toNumber(""))'))
        # An ambiguous previous response is safe to retry without duplicate columns.
        self.assertEqual(apply_schema(plan,client,self.target),0)
        self.assertEqual(len(client.changes),2)

    def test_legacy_columns_are_reused_and_only_derived_numeric_completion_is_converted(self):
        schema={**self.schema,'Retail price (CNY)':{'id':'price','type':'number'},
                'Achievements unlocked':{'id':'unlocked','type':'number'},
                'Achievements total':{'id':'total','type':'number'},
                'Achievement completion':{'id':'progress','type':'number'}}
        plan=plan_schema(schema,{'prices','achievements'})
        client=SchemaClient(schema)
        self.assertEqual(apply_schema(plan,client,self.target),2)
        self.assertNotIn('Retail Price',client.schema)
        self.assertNotIn('Achievements Unlocked',client.schema)
        self.assertNotIn('Total Achievements',client.schema)
        self.assertNotIn('Achievement Progress',client.schema)
        self.assertEqual(client.schema['Achievement completion']['type'],'formula')
        self.assertEqual(client.schema['Achievement completion']['id'],'progress')
        expression=client.schema['Achievement completion']['formula']['expression']
        self.assertIn('prop("Achievements total")',expression)
        self.assertIn('prop("Achievements unlocked")',expression)

    def test_existing_custom_formulas_and_personal_price_remain_untouched(self):
        personal={'id':'paid','type':'number','number':{'format':'yuan'}}
        schema={**self.schema, 'Price paid':personal,
                'Retail Price':{'id':'retail','type':'number'},
                'Value Score':{'id':'custom','type':'formula','formula':{'expression':'42'}}}
        plan=plan_schema(schema,{'prices'})
        client=SchemaClient(schema)
        self.assertEqual(apply_schema(plan,client,self.target),0)
        self.assertEqual(client.schema['Value Score']['formula']['expression'],'42')
        self.assertEqual(client.schema['Price paid'],personal)
        self.assertEqual(client.changes,[])

    def test_formula_added_or_edited_after_preview_is_preserved(self):
        plan=plan_schema(self.schema,{'prices'})
        client=SchemaClient({**self.schema,'Value Score':{'id':'custom','type':'formula','formula':{'expression':'99'}}})
        self.assertEqual(apply_schema(plan,client,self.target),1)
        self.assertEqual(client.schema['Value Score']['formula']['expression'],'99')
        self.assertNotIn('Value Score',client.changes[0])

    def test_wrong_types_and_deleted_or_replaced_columns_are_not_overwritten(self):
        with self.assertRaises(ValueError):
            plan_schema({**self.schema,'Retail Price':{'type':'rich_text'}},{'prices'})
        schema={**self.schema,'Retail Price':{'id':'original','type':'number'}}
        plan=plan_schema(schema,{'prices'})
        for value in (None,{'id':'different','type':'number'},{'id':'original','type':'rich_text'}):
            current=deepcopy(schema)
            if value is None:current.pop('Retail Price')
            else:current['Retail Price']=value
            client=SchemaClient(current)
            with self.assertRaises(ValueError):apply_schema(plan,client,self.target)
            self.assertEqual(client.changes,[])

    def test_alias_appearing_after_check_does_not_create_duplicate_column(self):
        plan=plan_schema(self.schema,{'prices'})
        client=SchemaClient({**self.schema,'Retail price (CNY)':{'type':'number'}})
        with self.assertRaises(ValueError):apply_schema(plan,client,self.target)
        self.assertEqual(client.changes,[])

    def test_schema_only_changes_can_be_previewed_and_applied_without_game_writes(self):
        plan=prepare_updates([],[],['prices'],schema=self.schema)
        self.assertEqual(plan['operations'],[])
        public=public_updates(plan)
        self.assertTrue(public['has_changes'])
        self.assertEqual(len(public['schema_changes']),2)
        client=SchemaClient(self.schema)
        client.query_pages=Mock(return_value=[])
        client._request=Mock()
        events=[]
        self.assertEqual(apply_updates(plan,client,self.target,progress=lambda *args:events.append(args)),[])
        client._request.assert_not_called()
        self.assertEqual(events[-1][2],{'kind':'schema_updated','count':2})

    @patch('steam_notion_sync.updates.MetricReader')
    def test_formulas_are_never_written_as_page_values_and_zero_counts_are_real_data(self, reader):
        reader.return_value.get.return_value={'Achievements Unlocked':0,'Total Achievements':0}
        item=game();page=page_for(item)
        plan=prepare_updates([item],[page],['achievements'],api_key='key',steam_id='player',schema=self.schema)
        props=plan['operations'][0]['body']['properties']
        self.assertEqual(props,{'Achievements Unlocked':{'number':0},'Total Achievements':{'number':0}})
        self.assertNotIn('Achievement Progress',props)
        self.assertEqual(public_updates(plan)['groups'][0]['attention'],0)

    @patch('steam_notion_sync.updates.MetricReader')
    def test_legacy_cached_values_use_existing_column_names(self, reader):
        reader.return_value.get.return_value={'Achievements unlocked':1,'Achievements total':2,'Achievement completion':.5}
        item=game();page=page_for(item)
        page['properties'].update({'Achievements unlocked':{'number':0},'Achievements total':{'number':2}})
        schema={**self.schema,'Achievements unlocked':{'type':'number'},'Achievements total':{'type':'number'}}
        plan=prepare_updates([item],[page],['achievements'],api_key='key',steam_id='player',schema=schema)
        self.assertEqual(plan['operations'][0]['body']['properties'],{'Achievements unlocked':{'number':1}})


class IncrementalMetricTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        cache=patch('steam_notion_sync.metrics.CACHE_PATH',Path(temporary.name)/'metrics.json')
        cache.start();self.addCleanup(cache.stop)

    @patch('steam_notion_sync.updates.MetricReader')
    def test_quick_preserves_existing_free_price_but_full_refreshes_it(self, reader):
        item=game();page=page_for(item)
        page['properties']['Retail Price']={'number':0}
        quick=prepare_updates([item],[page],['prices'],scan_mode='quick')
        reader.return_value.get.assert_not_called()
        self.assertEqual(quick['operations'],[])
        reader.return_value.get.return_value={'Retail Price':0}
        full=prepare_updates([item],[page],['prices'],scan_mode='full')
        self.assertTrue(reader.return_value.get.call_args.kwargs['force'])
        self.assertEqual(full['operations'],[])

    @patch('steam_notion_sync.updates.MetricReader')
    def test_quick_fills_missing_price(self, reader):
        item=game();page=page_for(item)
        reader.return_value.get.return_value={'Retail Price':99}
        plan=prepare_updates([item],[page],['prices'],scan_mode='quick')
        self.assertEqual(plan['operations'][0]['body']['properties'],{'Retail Price':{'number':99}})

    @patch('steam_notion_sync.metrics.time.sleep')
    @patch('steam_notion_sync.metrics.retail_price',return_value={'Retail Price':99})
    def test_full_refresh_bypasses_fresh_cache(self, price, sleep):
        reader=MetricReader()
        reader.get('prices',10)
        reader.get('prices',10)
        self.assertEqual(price.call_count,1)
        reader.get('prices',10,force=True)
        self.assertEqual(price.call_count,2)

    @patch('steam_notion_sync.metrics.time.sleep')
    @patch('steam_notion_sync.metrics.time.time',return_value=100000)
    @patch('steam_notion_sync.metrics.achievements',return_value={'Achievements Unlocked':1,'Total Achievements':2})
    def test_unchanged_activity_reuses_cache_but_new_activity_fetches_immediately(self, read, clock, sleep):
        reader=MetricReader('key','player')
        reader.get('achievements',10,activity=[60,None])
        clock.return_value+=600
        reader.get('achievements',10,activity=[60,None]);read.assert_called_once()
        reader.get('achievements',10,activity=[61,None]);self.assertEqual(read.call_count,2)
        reader.save()
        other=MetricReader('key','player')
        other.get('achievements',10,activity=[61,None]);self.assertEqual(read.call_count,2)
        clock.return_value+=86401
        other.get('achievements',10,activity=[61,None]);self.assertEqual(read.call_count,3)

    @patch('steam_notion_sync.metrics.time.sleep')
    @patch('steam_notion_sync.metrics.time.time',return_value=100000)
    @patch('steam_notion_sync.metrics.achievements',return_value=None)
    def test_private_or_unavailable_results_do_not_get_a_day_long_activity_cache(self, read, clock, sleep):
        reader=MetricReader('key','player')
        reader.get('achievements',10,activity=[0,None])
        clock.return_value+=301
        reader.get('achievements',10,activity=[0,None])
        self.assertEqual(read.call_count,2)


class MetricRouteIntegrationTests(unittest.TestCase):
    @patch('steam_notion_sync.updates.time.sleep')
    @patch('steam_notion_sync.updates.MetricReader')
    @patch('steam_notion_sync.web.NotionClient')
    def test_check_is_read_only_apply_prepares_schema_and_second_check_is_incremental(self, notion, reader, sleep):
        from fastapi.testclient import TestClient
        from steam_notion_sync.service import SteamLibrary,SteamCredentials
        from steam_notion_sync.web import AppState,create_app
        item=game();page=page_for(item)
        client=SchemaClient({key:deepcopy(value) for key,value in page['properties'].items()})
        client.query_pages=Mock(side_effect=lambda source:[deepcopy(page)])
        def patch_page(method,path,body):
            self.assertEqual(method,'PATCH')
            self.assertTrue(all('number' in value for value in body['properties'].values()))
            page['properties'].update(deepcopy(body['properties']))
            return deepcopy(page)
        client._request=Mock(side_effect=patch_page)
        notion.return_value=client
        reader.return_value.get.side_effect=lambda category,app_id,**kwargs: (
            {'Retail Price':0} if category=='prices' else {'Achievements Unlocked':0,'Total Achievements':0})
        state=AppState(session_token='session',notion_token='synthetic',target=SimpleNamespace(data_source_id='source'),
            library=SteamLibrary('player',[item]),steam_credentials=SteamCredentials('key','synthetic-profile'))
        api=TestClient(create_app(state));headers={'X-Session-Token':'session'}
        preview=api.post('/api/updates/check',headers=headers,json={'categories':['prices','achievements']})
        self.assertEqual(preview.status_code,200)
        self.assertEqual(len(preview.json()['schema_changes']),5)
        self.assertEqual(client.changes,[])
        client._request.assert_not_called()
        self.assertEqual(api.post('/api/updates/apply?background=true',headers=headers).status_code,200)
        for _ in range(200):
            if not state.manual_busy:break
            threading.Event().wait(.005)
        self.assertFalse(state.manual_busy)
        job=api.get('/api/updates/status',headers=headers).json()['job']
        self.assertEqual(job['status'],'completed')
        self.assertEqual(job['schema_updated'],5)
        self.assertEqual(job['updated'],1)
        self.assertEqual(client._request.call_count,1)
        self.assertEqual(len(client.changes),2)
        second=api.post('/api/updates/check',headers=headers,json={'categories':['prices','achievements']})
        self.assertEqual(second.status_code,200)
        self.assertFalse(second.json()['has_changes'])
        self.assertEqual(second.json()['schema_changes'],[])

    @patch('steam_notion_sync.web.apply_updates')
    @patch('steam_notion_sync.web.NotionClient')
    def test_schema_only_failure_can_be_retried(self, notion, apply):
        from fastapi.testclient import TestClient
        from steam_notion_sync.web import AppState,create_app
        plan={'operations':[],'groups':[],'overview':{},'schema':{
            'changes':[{'name':'Value Score','type':'formula','action':'add'}]}}
        state=AppState(session_token='session',notion_token='synthetic',target=SimpleNamespace(data_source_id='source'),updates_preview=plan)
        api=TestClient(create_app(state));headers={'X-Session-Token':'session'}
        apply.side_effect=ValueError('Could not prepare formula')
        self.assertEqual(api.post('/api/updates/apply',headers=headers).status_code,400)
        self.assertTrue(api.get('/api/updates/status',headers=headers).json()['retry_available'])
        apply.side_effect=None;apply.return_value=[]
        self.assertEqual(api.post('/api/updates/apply?retry=true',headers=headers).status_code,200)
        self.assertFalse(api.get('/api/updates/status',headers=headers).json()['retry_available'])
