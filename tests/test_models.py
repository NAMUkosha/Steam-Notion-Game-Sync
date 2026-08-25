import unittest

from steam_notion_sync.models import SteamGame


class SteamGameTests(unittest.TestCase):
    def test_game_is_built_from_steam_response(self) -> None:
        game = SteamGame.from_api(
            {
                "appid": 1086940,
                "name": "Baldur's Gate 3",
                "playtime_forever": 10518,
                "rtime_last_played": 1698566400,
                "img_icon_url": "abc123",
            }
        )

        self.assertEqual(game.app_id, 1086940)
        self.assertEqual(game.playtime_hours, 175.3)
        self.assertIsNotNone(game.last_played_at)
        self.assertTrue(game.store_url.endswith("/1086940/"))
        self.assertIsNotNone(game.icon_url)
        self.assertIn("abc123.jpg", game.icon_url or "")
