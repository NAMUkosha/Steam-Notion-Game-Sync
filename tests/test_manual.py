import unittest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from steam_notion_sync.manual import parse_ids, missing_body, preview_manual, execute_manual
from steam_notion_sync.service import NotionTarget
from steam_notion_sync.web import AppState, create_app

INFO = {"name": "Example", "image": "https://example.com/image.jpg", "url": "https://store.steampowered.com/app/10/", "tags": ["策略"], "warnings": []}
TARGET = NotionTarget("db", "source", "Games")

class ManualTests(unittest.TestCase):
    def test_parse_and_limit(self):
        self.assertEqual(parse_ids("10, 20\n10，30"), ["10", "20", "30"])
        for text in ("", " ".join(str(i) for i in range(51))):
            with self.assertRaises(ValueError): parse_ids(text)

    def test_only_missing_fields(self):
        page = {"cover": {"type": "external"}, "icon": {"type": "emoji"}, "properties": {
            "封面": {"files": [{"name": "mine"}]}, "Steam 链接": {"url": "custom"},
            "游戏标签": {"multi_select": [{"name": "mine"}]}, "游戏别名": {"rich_text": []}}}
        self.assertEqual(missing_body(page, INFO), {})
        body = missing_body({}, INFO)
        self.assertEqual(set(body["properties"]), {"封面", "Steam 链接", "游戏标签"})

    @patch("steam_notion_sync.manual.metadata", return_value=INFO)
    @patch("steam_notion_sync.manual.NotionClient")
    def test_preview_mixed_and_no_writes(self, client, metadata):
        client.return_value.query_pages.return_value = [{"id": "p", "properties": {"Steam AppID": {"number": 20}}}]
        rows = preview_manual("10,20,bad", "token", TARGET)
        self.assertEqual([r["kind"] for r in rows], ["create", "update", "failed"])
        client.return_value._request.assert_not_called()

    @patch("steam_notion_sync.manual.NotionClient")
    def test_create_omits_playtime_and_personal_fields(self, client):
        client.return_value.query_pages.return_value = []
        rows = [{"app_id": "10", "name": "Example", "kind": "create", "info": INFO}]
        self.assertEqual(execute_manual(rows, "token", TARGET)[0]["kind"], "created")
        props = client.return_value._request.call_args.args[2]["properties"]
        for key in ["游戏时长(h)", "最近游玩", "游戏别名", "评分", "简评", "游玩状态", "购买价格"]:
            self.assertNotIn(key, props)

    @patch("steam_notion_sync.manual.NotionClient")
    def test_rechecks_newly_existing_page(self, client):
        page = {"id": "p", "properties": {"Steam AppID": {"number": 10}, "Steam 链接": {"url": "keep"}}}
        client.return_value.query_pages.return_value = [page]
        client.return_value.retrieve_page.return_value = page
        rows = [{"app_id": "10", "name": "Example", "kind": "create", "info": INFO}]
        self.assertEqual(execute_manual(rows, "token", TARGET)[0]["kind"], "updated")
        args = client.return_value._request.call_args.args
        self.assertEqual(args[0], "PATCH")
        self.assertNotIn("Steam 链接", args[2]["properties"])

    @patch("steam_notion_sync.web.prepare_notion_target", return_value=TARGET)
    def test_manual_connection_needs_no_steam(self, prepare):
        state = AppState()
        client = TestClient(create_app(state))
        headers = {"X-Session-Token": state.session_token}
        self.assertEqual(client.post("/api/notion/prepare", headers=headers, json={"token": "test", "target_url": "url", "target_mode": "connect"}).status_code, 200)
        self.assertEqual(client.post("/api/manual/apply", headers=headers).status_code, 409)
        self.assertEqual(client.post("/api/manual/preview", json={"app_ids": "10"}).status_code, 403)
        state.manual_busy = True
        self.assertEqual(client.post("/api/manual/preview", headers=headers, json={"app_ids": "10"}).status_code, 409)
