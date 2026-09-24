import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from steam_notion_sync.models import SteamGame
from steam_notion_sync.service import (
    NotionTarget,
    SteamLibrary,
    SyncAction,
    SyncPreview,
    SyncResult,
)
from steam_notion_sync.web import AppState, create_app


class WebAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = AppState(session_token="test-session")
        self.client = TestClient(create_app(self.state))
        self.headers = {"X-Session-Token": "test-session"}
        self.game = SteamGame(app_id=10, name="Example", playtime_minutes=60)

    def test_rejects_missing_session_token(self) -> None:
        response = self.client.post(
            "/api/steam/validate", json={"api_key": "secret", "profile_url": "x"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("secret", response.text)

    def test_index_renders_local_app(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Steam → Notion", response.text)
        self.assertIn("获取 Steam API Key", response.text)
        self.assertIn("创建 Notion Integration", response.text)
        self.assertIn("应该复制哪个链接？", response.text)

    @patch("steam_notion_sync.web.preview_sync")
    @patch("steam_notion_sync.web.prepare_notion_target")
    @patch("steam_notion_sync.web.resolve_steam_library")
    def test_guided_flow_previews_before_sync(
        self, resolve_library, prepare_target, make_preview
    ) -> None:
        resolve_library.return_value = SteamLibrary("76561198000000000", [self.game])
        prepare_target.return_value = NotionTarget("db", "source", "Steam 游戏库")
        make_preview.return_value = SyncPreview([SyncAction("create", self.game)])

        steam = self.client.post(
            "/api/steam/validate",
            headers=self.headers,
            json={
                "api_key": "steam-secret",
                "profile_url": "https://steamcommunity.com/profiles/76561198000000000",
            },
        )
        notion = self.client.post(
            "/api/notion/prepare",
            headers=self.headers,
            json={
                "token": "notion-secret",
                "target_url": "https://notion.so/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "target_mode": "connect",
            },
        )
        preview = self.client.post("/api/preview", headers=self.headers)

        self.assertEqual(steam.status_code, 200)
        self.assertEqual(notion.status_code, 200)
        self.assertEqual(preview.json()["create"], 1)
        make_preview.assert_called_once()

    def test_sync_requires_preview(self) -> None:
        response = self.client.post("/api/sync", headers=self.headers)
        self.assertEqual(response.status_code, 409)

    @patch("steam_notion_sync.web.execute_sync")
    def test_confirmed_sync_runs_background_job(self, execute) -> None:
        self.state.target = NotionTarget("db", "source", "Steam 游戏库")
        self.state.notion_token = "notion-secret"
        self.state.preview = SyncPreview([SyncAction("create", self.game)])

        def finish(preview, token, target, progress):
            result = SyncResult(created=1)
            progress(1, 1, result)
            return result

        execute.side_effect = finish
        response = self.client.post("/api/sync", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        job_id = response.json()["job_id"]
        for _ in range(20):
            status = self.client.get(f"/api/jobs/{job_id}", headers=self.headers)
            if status.json()["status"] != "running":
                break
            time.sleep(0.01)
        self.assertEqual(status.json()["status"], "completed")
        self.assertEqual(status.json()["created"], 1)
        execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
