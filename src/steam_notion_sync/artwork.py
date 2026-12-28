"""Locally remember verified Steam store artwork URLs instead of guessing paths."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .settings import save_settings
from .notion import plain_text

CACHE_PATH = Path(__file__).resolve().parents[2] / ".artwork-cache.json"


def load_artwork():
    try:
        value = json.loads(CACHE_PATH.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def resolve_artwork_info(app_id):
    with urlopen(f"https://store.steampowered.com/api/appdetails?appids={int(app_id)}&l=english", timeout=20) as response:
        entry = json.load(response).get(str(app_id), {})
    if not entry.get("success") or not entry["data"].get("header_image"):
        raise ValueError("Steam did not return artwork for this game.")
    url = entry["data"]["header_image"]
    with urlopen(Request(url, method="HEAD"), timeout=15) as response:
        if not response.headers.get("Content-Type", "").startswith("image/"):
            raise ValueError("Steam artwork did not return an image.")
    return {"name": entry["data"]["name"], "url": url}


def resolve_artwork(app_id):
    return resolve_artwork_info(app_id)["url"]


def remember_artwork(app_id, url):
    cache = load_artwork()
    cache[str(app_id)] = url
    save_settings(CACHE_PATH, cache)


def _external_url(asset):
    return (asset or {}).get('external', {}).get('url', '')


def image_health(url):
    """Only definitive failures count as broken; timeouts are not proof."""
    try:
        with urlopen(Request(url, method='HEAD'), timeout=6) as response:
            return 'ok' if response.headers.get('Content-Type', '').startswith('image/') else 'broken'
    except HTTPError as error:
        return 'broken' if error.code in (404, 410) else 'unknown'
    except Exception:
        return 'unknown'


def preview_artwork(pages, games):
    names = {}
    games_by_id = {game.app_id: game for game in games}
    for game in games:
        names.setdefault(game.name.strip().casefold(), []).append(game.app_id)
    urls = set()
    for page in pages:
        files = page.get('properties', {}).get('封面', {}).get('files') or []
        for asset in [page.get('cover'), files[0] if files else None, page.get('icon')]:
            url = _external_url(asset)
            if url:
                urls.add(url)
    with ThreadPoolExecutor(max_workers=8) as pool:
        health = dict(zip(urls, pool.map(image_health, urls)))
    rows = []
    resolved = {}
    for page in pages:
        props = page.get('properties', {})
        name = plain_text(props.get('游戏名称', {}).get('title'))
        files = props.get('封面', {}).get('files') or []
        fields, uncertain = [], False
        for field, asset in [('cover', page.get('cover')), ('artwork', files[0] if files else None), ('icon', page.get('icon'))]:
            url = _external_url(asset)
            if not asset or (url and health[url] == 'broken'):
                fields.append(field)
            elif url and health[url] == 'unknown':
                uncertain = True
        if not fields and not uncertain:
            continue
        row = {'page_id': page['id'], 'name': name, 'fields': fields, 'kind': 'unverified', 'message': ''}
        app_id = props.get('Steam AppID', {}).get('number')
        exact = names.get(name.strip().casefold(), [])
        if app_id is None and len(exact) == 1:
            app_id = exact[0]
            row['message'] = 'Matched by exact Steam name. AppID and personal fields will not be changed.'
        if app_id is None:
            row['message'] = 'Missing AppID and no unique Steam name match. Add the correct AppID to repair this row.'
        elif not fields:
            row['message'] = 'Image could not be checked. No replacement is planned; try again later.'
        else:
            app_id = int(app_id)
            row['app_id'] = app_id
            if 'icon' in fields:
                game = games_by_id.get(app_id)
                icon_url = game.icon_url if game else None
                status = health.get(icon_url) if icon_url else None
                if icon_url and (status or image_health(icon_url)) == 'ok':
                    row['icon_url'] = icon_url
                else:
                    fields.remove('icon')
                    row['message'] += ' A verified Steam icon is unavailable; the icon will stay unchanged.'
            if any(field in fields for field in ('cover', 'artwork')):
                try:
                    if app_id not in resolved:
                        resolved[app_id] = resolve_artwork(app_id)
                    row['url'] = resolved[app_id]
                except Exception:
                    fields[:] = [field for field in fields if field == 'icon']
                    row['message'] += ' Steam cover artwork could not be verified; it will stay unchanged.'
            if fields:
                row['kind'] = 'repair'
        rows.append(row)
    return rows


def apply_artwork(rows, client):
    results = []
    for row in rows:
        if row['kind'] != 'repair':
            continue
        result = {'name': row['name'], 'kind': 'failed'}
        try:
            url = row.get('url')
            body = {}
            if 'cover' in row['fields']:
                body['cover'] = {'type':'external', 'external':{'url':url}}
            if 'artwork' in row['fields']:
                body['properties'] = {'封面':{'files':[{'name':f"{row['app_id']}-header.jpg", 'type':'external', 'external':{'url':url}}]}}
            if 'icon' in row['fields']:
                body['icon'] = {'type':'external', 'external':{'url':row['icon_url']}}
            client._request('PATCH', f"/pages/{row['page_id']}", body)
            time.sleep(.36)
            result['kind'] = 'repaired'
            try:
                if url:
                    remember_artwork(row['app_id'], url)
            except OSError:
                result['message'] = 'Repaired, but the local artwork cache could not be saved.'
        except Exception:
            result['message'] = 'Repair failed. Check the connection and preview again.'
        results.append(result)
    return results
