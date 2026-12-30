"""Preview and fill missing tags without replacing user-edited tags."""
import json
import time
from pathlib import Path

from .notion import plain_text
from .query_control import QueryCancelled
from .settings import save_settings
from .store import SteamStoreClient

CACHE_PATH = Path(__file__).resolve().parents[2] / '.tag-cache.json'


def preview_tags(pages, games, progress=None):
    try:
        cache = json.loads(CACHE_PATH.read_text())
        if not isinstance(cache, dict):
            cache = {}
    except (OSError, ValueError):
        cache = {}
    names = {}
    for game in games:
        names.setdefault(game.name.strip().casefold(), []).append(game.app_id)
    store = SteamStoreClient(timeout_seconds=10)
    rows = []
    dirty = False
    for index, page in enumerate(pages):
        if progress:
            progress('Checking missing tags', index, len(pages), 'Reading tags')
        props = page.get('properties', {})
        if props.get('游戏标签', {}).get('multi_select'):
            continue
        name = plain_text(props.get('游戏名称', {}).get('title'))
        app_id = props.get('Steam AppID', {}).get('number')
        exact = names.get(name.strip().casefold(), [])
        if app_id is None and len(exact) == 1:
            app_id = exact[0]
        row = {'page_id': page['id'], 'name': name, 'kind': 'unavailable', 'tags': [], 'message': ''}
        if app_id is None:
            row['message'] = 'Missing AppID and no unique Steam name match. Add the correct AppID first.'
        else:
            try:
                key = str(int(app_id))
                tags = cache.get(key)
                # Empty cached results are retried; store restrictions may be temporary.
                if not isinstance(tags, list) or not tags or not all(isinstance(t, str) and t for t in tags):
                    tags = store.get_popular_tags(int(app_id), limit=6)
                    if tags:
                        cache[key] = tags
                        dirty = True
                    time.sleep(.45)
                if tags:
                    row.update(kind='fill', tags=tags[:6])
                else:
                    row['message'] = 'Steam returned no tags. The game may be unavailable or region-restricted. Retry later.'
            except QueryCancelled:
                raise
            except Exception:
                row['message'] = 'Could not read Steam tags. No change is planned; retry later.'
        rows.append(row)
    try:
        if dirty:
            save_settings(CACHE_PATH, cache)
    except OSError:
        pass
    return rows


def apply_tags(rows, client):
    results = []
    for row in rows:
        if row['kind'] != 'fill':
            continue
        result = {'name': row['name'], 'tags': row['tags'], 'kind': 'failed'}
        try:
            # Preserve tags added in Notion after this preview was generated.
            page = client.retrieve_page(row['page_id'])
            if page.get('properties', {}).get('游戏标签', {}).get('multi_select'):
                result.update(kind='skipped', message='Tags already exist; kept unchanged.')
            else:
                client.update_game_tags(row['page_id'], row['tags'])
                result['kind'] = 'filled'
                time.sleep(.36)
        except QueryCancelled:
            raise
        except Exception:
            result['message'] = 'Could not update tags. Preview again before retrying.'
        results.append(result)
    return results
