import threading
import unittest
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch

from steam_notion_sync.notion import RequestPacer
from steam_notion_sync.updates import prepare_updates, apply_updates
from test_service import game, page_for


class WriteSpeedTests(unittest.TestCase):
    def test_pacing_overlaps_network_time_and_shares_rate_limit_cooldown(self):
        clock=[100.]
        waits=[]
        def sleep(seconds):
            waits.append(seconds);clock[0]+=seconds
        with patch('steam_notion_sync.notion.time.monotonic',side_effect=lambda:clock[0]),patch('steam_notion_sync.notion.time.sleep',side_effect=sleep):
            pacer=RequestPacer()
            pacer.wait()
            clock[0]+=1  # A slow response already used the pacing interval.
            pacer.wait()
            self.assertEqual(waits,[])
            pacer.wait()
            self.assertAlmostEqual(waits[-1],.36)
            pacer.defer(5)
            pacer.wait()
            self.assertAlmostEqual(waits[-1],5)

    def test_three_numeric_writes_overlap_and_failure_does_not_stop_others(self):
        games=[replace(game(),app_id=10+i) for i in range(3)]
        pages=[page_for(item) for item in games]
        for index,page in enumerate(pages):
            page['id']=f'page-{index}'
            prop=next(key for key in page['properties'] if '(h)' in key)
            page['properties'][prop]['number']=0
        plan=prepare_updates(games,pages,['activity'])
        client=Mock();client.query_pages.return_value=deepcopy(pages)
        barrier=threading.Barrier(3)
        def write(method,path,body):
            barrier.wait(timeout=2)
            if path.endswith('page-1'):
                raise RuntimeError('synthetic failure')
            return {}
        client._request.side_effect=write
        progress=[]
        rows=apply_updates(plan,client,SimpleNamespace(data_source_id='source'),progress=lambda *args:progress.append(args))
        self.assertEqual(sorted(row['kind'] for row in rows),['failed','updated','updated'])
        self.assertEqual(len({row['key'] for row in rows}),3)
        self.assertEqual([item[0] for item in progress if item[2] is not None],[1,2,3])
        client.query_pages.assert_called_once()
        client.retrieve_page.assert_not_called()
