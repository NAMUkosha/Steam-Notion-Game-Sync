from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from .config import ConfigurationError, SteamConfig, load_dotenv
from .steam import SteamAPIError, SteamClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="steam-notion-sync",
        description="Import and synchronize a Steam library with Notion.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    check = subparsers.add_parser(
        "steam-check", help="Read Steam only and preview games from .env."
    )
    check.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Number of games to print (default: 20; use 0 for all).",
    )
    check.add_argument(
        "--exclude-free",
        action="store_true",
        help="Exclude played free games from the Steam response.",
    )
    web = subparsers.add_parser("web", help="Start the private local web app.")
    web.add_argument("--port", type=int, default=8765, help="Local port (default: 8765).")
    web.add_argument("--no-browser", action="store_true", help="Do not open a browser automatically.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "web":
        try:
            from .web import run_web

            run_web(port=args.port, open_browser=not args.no_browser)
        except (RuntimeError, OSError) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
        return 0

    load_dotenv()
    try:
        config = SteamConfig.from_env()
        games = SteamClient(config.api_key).get_owned_games(
            config.steam_id,
            include_played_free_games=not args.exclude_free,
        )
    except (ConfigurationError, SteamAPIError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    total_hours = round(sum(game.playtime_minutes for game in games) / 60, 1)
    print(f"Steam connection OK: {len(games)} games, {total_hours} total hours")
    print("Read-only check: no data was written to Notion.\n")

    selected = games if args.limit == 0 else games[: max(args.limit, 0)]
    for game in selected:
        last_played = (
            game.last_played_at.date().isoformat() if game.last_played_at else "never"
        )
        print(
            f"{game.app_id:>8}  {game.playtime_hours:>7.1f} h  "
            f"{last_played:<10}  {game.name}"
        )
    if len(selected) < len(games):
        print(f"\n… {len(games) - len(selected)} more games (use --limit 0 to show all)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
