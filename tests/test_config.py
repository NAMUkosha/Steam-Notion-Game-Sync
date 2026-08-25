import os
import unittest
from unittest.mock import patch

from steam_notion_sync.config import ConfigurationError, SteamConfig


class SteamConfigTests(unittest.TestCase):
    def test_config_accepts_valid_values(self) -> None:
        with patch.dict(
            os.environ,
            {"STEAM_API_KEY": "test-key", "STEAM_ID": "76561198000000000"},
            clear=True,
        ):
            self.assertEqual(
                SteamConfig.from_env(), SteamConfig("test-key", "76561198000000000")
            )

    def test_config_rejects_missing_key(self) -> None:
        with patch.dict(os.environ, {"STEAM_ID": "76561198000000000"}, clear=True):
            with self.assertRaisesRegex(ConfigurationError, "STEAM_API_KEY"):
                SteamConfig.from_env()
