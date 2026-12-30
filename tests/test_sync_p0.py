import io
import json
import tempfile
import threading
import time
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from steam_notion_sync.http import read_json
from steam_notion_sync.metrics import MetricReader, retail_price, achievements
from steam_notion_sync.updates import prepare_updates, apply_updates
from test_service import game, page_for


class MetricTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        cache = patch('steam_notion_sync.metrics.CACHE_PATH', Path(temporary.name) / 'metrics.json')
        self.cache_path = cache.start()
        self.addCleanup(cache.stop)

    @patch('steam_notion_sync.metrics.read_json')
    def test_retail_uses_original_cny_price_and_keeps_missing_distinct_from_free(self, read):
        read.return_value = {'10':{'success':True,'data':{'price_overview':{'currency':'CNY','initial':9900,'final':4950}}}}
        self.assertEqual(retail_price(10), {'Retail Price':99})
        self.assertIn('cc=cn',read.call_args.args[0])
        read.return_value['10']['data']['price_overview']['currency']='USD'
        self.assertIsNone(retail_price(10))
        read.return_value = {'10':{'success':True,'data':{'is_free':True}}}
        self.assertEqual(retail_price(10),{'Retail Price':0})
        read.return_value = {'10':{'success':False}}
        self.assertIsNone(retail_price(10))

    @patch('steam_notion_sync.metrics.read_json')
    def test_achievements_counts_and_privacy(self, read):
        read.return_value = {'playerstats':{'success':True,'achievements':[{'achieved':1},{'achieved':0}]}}
        self.assertEqual(achievements(10,'key','player'),{'Achievements Unlocked':1,'Total Achievements':2})
        read.return_value = {'playerstats':{'success':False}}
        self.assertIsNone(achievements(10,'key','player'))

    @patch('steam_notion_sync.metrics.time.sleep')
    @patch('steam_notion_sync.metrics.retail_price', return_value={'Retail Price':99})
    def test_cache_reuses_one_file_and_does_not_rewrite_on_cache_hits(self, price, sleep):
        reader=MetricReader();reader.get('prices',10);reader.save()
        original=self.cache_path.read_bytes()
        next_reader=MetricReader()
        with patch('steam_notion_sync.metrics.save_settings') as save:
            self.assertEqual(next_reader.get('prices',10),{'Retail Price':99})
            next_reader.save();save.assert_not_called()
        self.assertEqual(self.cache_path.read_bytes(),original)
        price.assert_called_once();sleep.assert_called_once()

    @patch('steam_notion_sync.metrics.time.sleep')
    @patch('steam_notion_sync.metrics.achievements', return_value={'Achievements Unlocked':1})
    def test_achievement_cache_is_scoped_to_player(self, read, sleep):
        first=MetricReader('key','player-a');first.get('achievements',10);first.save()
        second=MetricReader('key','player-b');second.get('achievements',10)
        self.assertEqual(read.call_count,2)

    @patch('steam_notion_sync.metrics.time.sleep')
    @patch('steam_notion_sync.metrics.retail_price', side_effect=RuntimeError('timeout'))
    def test_connection_failure_is_not_cached(self, read, sleep):
        reader=MetricReader()
        with self.assertRaises(RuntimeError):reader.get('prices',10)
        reader.save()
        self.assertFalse(self.cache_path.exists())


class RetryTests(unittest.TestCase):
    @patch('steam_notion_sync.http.time.sleep')
    @patch('steam_notion_sync.http.urlopen')
    def test_rate_limit_and_server_error_retry_then_succeed(self, open_url, sleep):
        open_url.side_effect=[HTTPError('private',429,'',{'Retry-After':'2'},None),
                              HTTPError('private',503,'',{},None),io.BytesIO(b'{"ok":true}')]
        self.assertEqual(read_json('https://example.test'),{'ok':True})
        self.assertEqual([call.args[0] for call in sleep.call_args_list],[2,2])

    @patch('steam_notion_sync.http.time.sleep')
    @patch('steam_notion_sync.http.urlopen',side_effect=TimeoutError('key=secret'))
    def test_timeouts_stop_after_four_attempts_without_exposing_url(self, open_url, sleep):
        with self.assertRaisesRegex(RuntimeError,'timed out') as caught:read_json('https://example.test?key=secret')
        self.assertNotIn('secret',str(caught.exception))
        self.assertEqual(open_url.call_count,4)

    @patch('steam_notion_sync.notion.time.sleep')
    @patch('steam_notion_sync.notion.urlopen',side_effect=TimeoutError())
    def test_ambiguous_create_is_not_replayed_automatically(self, open_url, sleep):
        from steam_notion_sync.notion import NotionClient,NotionAPIError
        with self.assertRaises(NotionAPIError):NotionClient('synthetic')._request('POST','/pages',{})
        self.assertEqual(open_url.call_count,1)


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.game=game();self.page=page_for(self.game)
        self.target=SimpleNamespace(data_source_id='source')

    @patch('steam_notion_sync.updates.MetricReader')
    def test_unavailable_metrics_never_erase_values_or_count_as_current(self, reader):
        self.page['properties']['Retail Price']={'number':99}
        reader.return_value.get.return_value=None
        plan=prepare_updates([self.game],[self.page],['prices'])
        self.assertEqual(plan['operations'],[])
        self.assertEqual(plan['overview']['unchanged'],0)
        self.assertEqual(plan['overview']['attention'],1)

    @patch('steam_notion_sync.updates.MetricReader')
    def test_multiple_metric_changes_are_one_game_and_one_patch(self, reader):
        reader.return_value.get.side_effect=[{'Retail Price':99},
            {'Achievements Unlocked':1,'Total Achievements':2}]
        plan=prepare_updates([self.game],[self.page],['prices','achievements'],api_key='key',steam_id='player')
        self.assertEqual(plan['overview']['update'],1)
        self.assertEqual(len(plan['operations']),1)
        client=Mock();client.query_pages.return_value=[self.page]
        schema={key:deepcopy(value) for key,value in self.page['properties'].items()}
        client.retrieve_data_source.side_effect=lambda source:{'properties':deepcopy(schema)}
        def update_schema(source, changes):
            schema.update(deepcopy(changes))
            return {'properties':deepcopy(schema)}
        client.update_data_source_properties.side_effect=update_schema
        events=[]
        with patch('steam_notion_sync.updates.time.sleep'):
            results=apply_updates(plan,client,self.target,progress=lambda *args:events.append(args))
        self.assertEqual(results[0]['kind'],'updated')
        client._request.assert_called_once()
        client.query_pages.assert_called_once()
        client.retrieve_page.assert_not_called()
        self.assertEqual(len(client._request.call_args.args[2]['properties']),3)
        self.assertEqual(events[-1][0:2],(1,1))

    @patch('steam_notion_sync.updates.MetricReader')
    def test_duplicate_appids_are_blocked_without_fetching(self, reader):
        duplicate=deepcopy(self.page);duplicate['id']='duplicate'
        plan=prepare_updates([self.game],[self.page,duplicate],['prices'])
        reader.return_value.get.assert_not_called()
        self.assertEqual(plan['operations'],[])
        self.assertEqual(plan['overview']['unchanged'],0)
        self.assertEqual(plan['groups'][0]['rows'][0]['kind'],'blocked')

    def test_already_applied_values_are_skipped(self):
        prop=next(k for k in self.page['properties'] if '(h)' in k)
        old=deepcopy(self.page);old['properties'][prop]['number']=0
        plan=prepare_updates([self.game],[old],['activity'])
        client=Mock();client.query_pages.return_value=[self.page]
        with patch('steam_notion_sync.updates.time.sleep'):rows=apply_updates(plan,client,self.target)
        client._request.assert_not_called()
        self.assertEqual(rows[0]['kind'],'skipped')


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from steam_notion_sync.web import AppState,create_app
        self.state=AppState(session_token='session',notion_token='synthetic',target=SimpleNamespace(data_source_id='source'))
        self.client=TestClient(create_app(self.state));self.headers={'X-Session-Token':'session'}

    def wait(self):
        for _ in range(200):
            if not self.state.manual_busy:return
            time.sleep(.005)
        self.fail('Background job did not finish')

    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.apply_updates')
    def test_failed_only_retry_reuses_reviewed_operations_and_reports_progress(self, apply, client):
        self.state.updates_preview={'operations':[{'key':'ok'},{'key':'bad'}],'groups':[],'overview':{}}
        calls=[]
        def execute(plan, client, target, progress):
            calls.append([op['key'] for op in plan['operations']])
            rows=[{'key':op['key'],'name':op['key'],'kind':'failed' if len(calls)==1 and op['key']=='bad' else 'updated'} for op in plan['operations']]
            for index,row in enumerate(rows):progress(index+1,len(rows),row,'Updating games')
            return rows
        apply.side_effect=execute
        self.assertEqual(self.client.post('/api/updates/apply?background=true',headers=self.headers).status_code,200)
        self.wait()
        status=self.client.get('/api/updates/status',headers=self.headers).json()
        self.assertTrue(status['retry_available']);self.assertEqual(status['job']['updated'],1)
        self.assertEqual(len(status['job']['failures']),1)
        self.assertEqual(self.client.post('/api/updates/apply?background=true&retry=true',headers=self.headers).status_code,200)
        self.wait()
        self.assertEqual(calls,[['ok','bad'],['bad']])
        self.assertFalse(self.client.get('/api/updates/status',headers=self.headers).json()['retry_available'])
        self.assertEqual(self.client.post('/api/updates/apply?retry=true',headers=self.headers).status_code,409)

    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.apply_updates')
    def test_running_job_blocks_another_operation_and_status_requires_auth(self, apply, client):
        started=threading.Event();release=threading.Event()
        self.addCleanup(release.set)
        def execute(*args,**kwargs):started.set();release.wait(2);return []
        apply.side_effect=execute
        self.state.updates_preview={'operations':[],'groups':[],'overview':{}}
        self.client.post('/api/updates/apply?background=true',headers=self.headers)
        self.assertTrue(started.wait(1))
        self.assertEqual(self.client.get('/api/updates/status').status_code,403)
        self.assertEqual(self.client.post('/api/updates/check',headers=self.headers,json={'categories':['tags']}).status_code,409)
        release.set();self.wait()

    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.prepare_updates')
    def test_pause_holds_the_next_query_and_resume_keeps_the_same_job(self, prepare, client):
        entered=threading.Event();release=threading.Event();next_query=threading.Event()
        self.addCleanup(release.set)
        plan={'operations':[],'groups':[],'overview':{'create':0,'update':0,'unchanged':2}}
        def check(*args,progress,**kwargs):
            progress('Checking retail prices',1,2,'First game')
            entered.set();release.wait(2)
            progress('Checking retail prices',2,2,'Second game')
            next_query.set()
            return plan
        prepare.side_effect=check
        client.return_value.retrieve_data_source.return_value={'properties':{}}
        started=self.client.post('/api/updates/check?background=true',headers=self.headers,json={'categories':['prices']})
        job_id=started.json()['job_id']
        self.assertTrue(entered.wait(1))
        paused=self.client.post('/api/updates/pause',headers=self.headers,json={'job_id':job_id,'paused':True})
        self.assertEqual(paused.status_code,200)
        self.assertTrue(paused.json()['job']['paused'])
        release.set()
        self.assertFalse(next_query.wait(.05))
        status=self.client.get('/api/updates/status',headers=self.headers).json()['job']
        self.assertEqual(status['current'],1)
        self.assertEqual(status['status'],'running')
        self.assertTrue(self.state.manual_busy)
        resumed=self.client.post('/api/updates/pause',headers=self.headers,json={'job_id':job_id,'paused':False})
        self.assertEqual(resumed.status_code,200)
        self.assertTrue(next_query.wait(1));self.wait()
        self.assertIs(self.state.updates_preview,plan)
        self.assertIsNone(self.state.query_control)
        client.return_value.query_pages.assert_called_once()
        self.assertEqual(self.state.updates_job['id'],job_id)
        self.assertFalse(self.state.updates_job['paused'])

    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.prepare_updates')
    def test_cancel_paused_check_discards_plan_and_allows_another_check(self, prepare, client):
        entered=threading.Event();release=threading.Event();advanced=threading.Event()
        self.addCleanup(release.set)
        plan={'operations':[],'groups':[],'overview':{'create':0,'update':0,'unchanged':2}}
        def build(*args,progress,**kwargs):
            progress('Checking missing tags',1,2,'First game')
            entered.set();release.wait(2)
            progress('Checking missing tags',2,2,'Second game')
            advanced.set()
            return plan
        prepare.side_effect=build
        started=self.client.post('/api/updates/check?background=true',headers=self.headers,json={'categories':['tags']})
        job_id=started.json()['job_id']
        self.assertTrue(entered.wait(1))
        self.assertEqual(self.client.post('/api/updates/pause',headers=self.headers,json={'job_id':job_id,'paused':True}).status_code,200)
        self.assertEqual(self.client.post('/api/updates/cancel',json={'job_id':job_id}).status_code,403)
        self.assertEqual(self.client.post('/api/updates/cancel',headers=self.headers,json={'job_id':'wrong'}).status_code,409)
        result=self.client.post('/api/updates/cancel',headers=self.headers,json={'job_id':job_id})
        self.assertEqual(result.json()['job']['status'],'cancelling')
        self.assertEqual(self.client.post('/api/updates/check?background=true',headers=self.headers,json={'categories':['tags']}).status_code,409)
        release.set();self.wait()
        self.assertFalse(advanced.is_set())
        self.assertIsNone(self.state.query_control)
        self.assertEqual(self.client.get('/api/updates/status',headers=self.headers).json(),{'job':None,'retry_available':False,'preview':None})
        self.assertEqual(self.client.post('/api/updates/apply',headers=self.headers).status_code,409)
        client.return_value._request.assert_not_called()
        prepare.side_effect=None;prepare.return_value=plan
        self.assertEqual(self.client.post('/api/updates/check?background=true',headers=self.headers,json={'categories':['tags']}).status_code,200)
        self.wait();self.assertEqual(self.state.updates_job['status'],'completed')

    def test_cancel_rejects_apply_job(self):
        self.state.updates_job={'id':'apply','mode':'apply','status':'running'}
        self.assertEqual(self.client.post('/api/updates/cancel',headers=self.headers,json={'job_id':'apply'}).status_code,409)

    def test_pause_requires_auth_and_rejects_wrong_finished_or_apply_jobs(self):
        from steam_notion_sync.query_control import QueryControl
        self.state.query_control=QueryControl()
        body={'job_id':'job','paused':True}
        self.assertEqual(self.client.post('/api/updates/pause',json=body).status_code,403)
        for job in (None,{'id':'other','mode':'check','status':'running'},
                    {'id':'job','mode':'check','status':'completed'}, {'id':'job','mode':'apply','status':'running'}):
            self.state.updates_job=job
            self.assertEqual(self.client.post('/api/updates/pause',headers=self.headers,json=body).status_code,409)
        self.assertTrue(self.state.query_control.ready.is_set())


    @patch('steam_notion_sync.web.NotionClient')
    @patch('steam_notion_sync.web.prepare_updates')
    def test_stage_numbers_follow_only_selected_categories(self, prepare, notion):
        seen=[]
        def run(*args,progress,**kwargs):
            self.assertEqual(kwargs['scan_mode'],'quick')
            for task in ('Checking artwork & icons','Checking missing tags'):
                progress(task,0,10,'')
                seen.append(self.state.updates_job['stage'])
            return {'operations':[],'groups':[],'overview':{}}
        prepare.side_effect=run
        response=self.client.post('/api/updates/check?background=true',headers=self.headers,
            json={'categories':['artwork','tags'],'scan_mode':'quick'})
        self.assertEqual(response.status_code,200)
        self.wait()
        self.assertEqual(seen,[2,3])
        self.assertEqual(len(self.state.updates_job['stages']),3)
        self.assertEqual(self.state.updates_job['stage'],3)
        self.assertEqual(self.client.post('/api/updates/check',headers=self.headers,
            json={'categories':['tags'],'scan_mode':'invalid'}).status_code,422)


class QueryControlTests(unittest.TestCase):
    @patch('steam_notion_sync.http.time.sleep')
    @patch('steam_notion_sync.http.urlopen')
    def test_pause_blocks_a_retry_request_until_resumed(self, open_url, sleep):
        from steam_notion_sync.query_control import QueryControl,controlled_queries
        control=QueryControl();paused=threading.Event();done=threading.Event();outcome=[]
        self.addCleanup(control.resume)
        def response(*args,**kwargs):
            if open_url.call_count==1:
                control.pause();paused.set()
                raise HTTPError('synthetic',429,'',{'Retry-After':'0'},None)
            return io.BytesIO(b'{"ok":true}')
        open_url.side_effect=response
        def worker():
            with controlled_queries(control):outcome.append(read_json('https://example.test'))
            done.set()
        thread=threading.Thread(target=worker,daemon=True);thread.start()
        self.assertTrue(paused.wait(1))
        self.assertFalse(done.wait(.05))
        self.assertEqual(open_url.call_count,1)
        control.resume();self.assertTrue(done.wait(1));thread.join(1)
        self.assertEqual(outcome,[{'ok':True}])

    @patch('steam_notion_sync.http.urlopen')
    def test_cancel_interrupts_rate_limit_backoff(self, open_url):
        from steam_notion_sync.query_control import QueryControl, QueryCancelled, controlled_queries
        control=QueryControl();entered=threading.Event();done=threading.Event();errors=[]
        def response(*args,**kwargs):
            entered.set()
            raise HTTPError('synthetic',429,'',{'Retry-After':'120'},None)
        open_url.side_effect=response
        def worker():
            try:
                with controlled_queries(control):read_json('https://example.test')
            except QueryCancelled as error:errors.append(error)
            finally:done.set()
        thread=threading.Thread(target=worker,daemon=True);thread.start()
        self.assertTrue(entered.wait(1));control.cancel()
        self.assertTrue(done.wait(1));thread.join(1)
        self.assertEqual(len(errors),1);open_url.assert_called_once()

    @patch('steam_notion_sync.artwork.urlopen')
    def test_image_worker_honors_the_query_pause(self, open_url):
        from concurrent.futures import ThreadPoolExecutor
        from steam_notion_sync.query_control import QueryControl,bind_control
        from steam_notion_sync.artwork import image_health
        control=QueryControl();control.pause()
        response=Mock();response.headers={'Content-Type':'image/png'}
        open_url.return_value.__enter__.return_value=response
        with ThreadPoolExecutor(max_workers=1,initializer=bind_control,initargs=(control,)) as pool:
            future=pool.submit(image_health,'https://example.test/image.png')
            try:
                from concurrent.futures import TimeoutError as FutureTimeout
                with self.assertRaises(FutureTimeout):future.result(timeout=.05)
                open_url.assert_not_called()
            finally:control.resume()
            self.assertEqual(future.result(timeout=1),'ok')
