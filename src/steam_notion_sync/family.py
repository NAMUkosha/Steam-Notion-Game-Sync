"""Read a user-exported Steam family library locally; never handle login tokens.

Binary fields follow Steam's GetSharedLibraryApps response. rt_playtime is in
minutes; rt_last_played is Unix seconds. Zero/absent metrics are treated as
unavailable, so importing a snapshot cannot erase newer personal history.
"""
from datetime import date, datetime, timezone
import json
import re
import time
from pathlib import Path
from urllib.parse import quote

from .models import SteamGame
from .notion import plain_text

MAX_BYTES = 10 * 1024 * 1024
MAX_GAMES = 20000


def export_bookmarklet():
    source = Path(__file__).with_name('web_assets') / 'static' / 'family-export.js'
    return 'javascript:' + quote(source.read_text(encoding='utf-8'), safe='')


def _varint(data, position):
    value = 0
    for shift in range(0, 70, 7):
        if position >= len(data):
            raise ValueError('Truncated Steam export.')
        byte = data[position]
        position += 1
        value |= (byte & 127) << shift
        if byte < 128:
            if value > (1 << 64) - 1:
                break
            return value, position
    raise ValueError('Invalid Steam export integer.')


def _fields(data):
    position = 0
    while position < len(data):
        tag, position = _varint(data, position)
        number, wire = tag >> 3, tag & 7
        if not number:
            raise ValueError('Not a Steam family export. Download the library file, not a web page.')
        if wire == 0:
            value, position = _varint(data, position)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            if position + size > len(data):
                raise ValueError('Truncated Steam export.')
            value = int.from_bytes(data[position:position+size], 'little')
            position += size
        elif wire == 2:
            size, position = _varint(data, position)
            if position + size > len(data):
                raise ValueError('Truncated Steam export.')
            value = data[position:position+size]
            position += size
        else:
            raise ValueError('Unsupported Steam export format. Download a fresh copy.')
        yield number, wire, value


def _binary(data):
    owner, apps = None, []
    for number, wire, value in _fields(data):
        if number == 2 and wire == 1:
            owner = str(value)
        elif number == 1 and wire == 2:
            app = {}
            for field, kind, entry in _fields(value):
                numeric = {1:'appid', 12:'rt_last_played', 13:'rt_playtime', 14:'app_type'}
                strings = {6:'name', 9:'img_icon_hash'}
                if field in numeric and kind == 0:
                    app[numeric[field]] = entry
                elif field in strings and kind == 2:
                    app[strings[field]] = entry.decode('utf-8')
            apps.append(app)
            if len(apps) > MAX_GAMES:
                raise ValueError('The export contains too many games.')
    return owner, apps


def _positive(value):
    if value in (None, '', 0, '0'):
        return None
    if isinstance(value, bool) or not str(value).isdigit():
        raise ValueError('Invalid number in the Steam export.')
    number = int(value)
    if not 0 < number <= 4294967295:
        raise ValueError('Invalid number in the Steam export.')
    return number


def _last_played(value):
    if value in (None, '', 0, '0'):
        return None
    day_only = isinstance(value, str) and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', value))
    if isinstance(value, str) and not value.isdigit():
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        # Date-only exports retain their available day, not an inferred local time.
        value = parsed.replace(tzinfo=parsed.tzinfo or timezone.utc).timestamp()
    else:
        value = _positive(value)
    if value > datetime.now(timezone.utc).timestamp() + 86400:
        raise ValueError('The export contains a future last-played timestamp.')
    parsed = datetime.fromtimestamp(value, timezone.utc)
    return parsed.date().isoformat() if day_only else parsed.isoformat()


def parse_export(data, expected_steam_id):
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Choose a non-empty Steam family export smaller than 10 MB.')
    try:
        data = data.removeprefix(b'\xef\xbb\xbf')
        if data.lstrip().startswith(b'{'):
            payload = json.loads(data.decode('utf-8-sig'))
            response = payload.get('response', payload)
            owner = payload.get('steamid') or response.get('owner_steamid')
            apps = response.get('apps', payload.get('games'))
        else:
            owner, apps = _binary(data)
        if not owner or str(owner) != str(expected_steam_id):
            raise ValueError('The export account could not be matched to your connected Steam account. Sign in with that account and download again.')
        if not isinstance(apps, list) or not apps or len(apps) > MAX_GAMES:
            raise ValueError('No game library was found. Sign in to Steam and download the family library again.')
        result, seen = [], set()
        for app in apps:
            if not isinstance(app, dict):
                raise ValueError('Invalid game entry in the Steam export.')
            app_id = _positive(app.get('appid'))
            if app_id is None or app_id in seen:
                raise ValueError('The export contains missing or duplicate AppIDs.')
            seen.add(app_id)
            if app.get('app_type', 1) != 1:
                continue
            name = app.get('name')
            if not isinstance(name, str) or not name.strip():
                raise ValueError('A game name is missing in the Steam export.')
            result.append({
                'app_id': app_id, 'name':name.strip()[:500],
                'minutes': _positive(app.get('rt_playtime', app.get('playtime_minutes'))),
                'last_played': _last_played(app.get('rt_last_played', app.get('last_played'))),
                'icon_hash': app.get('img_icon_hash', '') if re.fullmatch(r'[0-9a-fA-F]{40}', str(app.get('img_icon_hash', ''))) else '',
            })
        return result
    except (KeyError, TypeError, AttributeError, UnicodeError, json.JSONDecodeError, OverflowError, RecursionError):
        raise ValueError('Could not read the Steam family export. Choose the original download, not a sign-in page.') from None


def _index(pages):
    indexed = {}
    for page in pages:
        app_id = page.get('properties', {}).get('Steam AppID', {}).get('number')
        if app_id is not None:
            indexed.setdefault(int(app_id), []).append(page)
    return indexed


def _date(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc, second=0, microsecond=0).astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        return None


def _changes(game, page):
    props = page.get('properties', {})
    changes = []
    hours = props.get('游戏时长(h)', {}).get('number')
    if game['minutes'] is not None:
        after = round(game['minutes']/60, 1)
        if hours is None or after > hours:
            changes.append({'field':'playtime', 'label':'Playtime', 'before':hours, 'after':after})
    before_date = (props.get('最近游玩', {}).get('date') or {}).get('start')
    after_date = game['last_played']
    if after_date and (_date(before_date) is None or _date(after_date) > _date(before_date)):
        changes.append({'field':'last_played', 'label':'Last played', 'before':before_date, 'after':after_date})
    return changes


def build_family_preview(games, pages):
    indexed = _index(pages)
    # A manual row with a matching name should not silently get a duplicate.
    unkeyed_names = {plain_text(p.get('properties', {}).get('游戏名称', {}).get('title')).strip().casefold()
                     for p in pages if p.get('properties', {}).get('Steam AppID', {}).get('number') is None}
    rows, skipped = [], 0
    for game in games:
        existing = indexed.get(game['app_id'], [])
        played = game['minutes'] is not None or game['last_played'] is not None
        if not existing and not played:
            skipped += 1
            continue
        row = {'game':game, 'app_id':game['app_id'], 'name':game['name'], 'kind':'unchanged', 'changes':[], 'message':''}
        if len(existing) > 1:
            row.update(kind='blocked', message='Duplicate AppIDs in Notion. Keep one record before importing this game.')
        elif not existing and game['name'].casefold() in unkeyed_names:
            row.update(kind='blocked', message='A matching manual row has no AppID. Add its AppID in Notion, then preview again.')
        elif existing:
            row['name'] = plain_text(existing[0].get('properties', {}).get('游戏名称', {}).get('title')) or game['name']
            row['changes'] = _changes(game, existing[0])
            row['kind'] = 'update' if row['changes'] else 'unchanged'
            if not played:
                row['message'] = 'This file has no personal playtime or date for this game; existing values are kept.'
        else:
            row.update(kind='create', changes=_changes(game, {}))
        rows.append(row)
    return {'rows':rows, 'skipped_unplayed':skipped}


def public_preview(preview):
    counts = {kind:sum(row['kind']==kind for row in preview['rows']) for kind in ('create','update','unchanged','blocked')}
    return {'counts':counts, 'skipped_unplayed':preview['skipped_unplayed'], 'rows':[
        {key:value for key,value in row.items() if key!='game'} for row in preview['rows']
    ]}


def apply_family(preview, client, target):
    # Requery before applying, so retrying a failed create cannot blindly duplicate it.
    pages = client.query_pages(target.data_source_id)
    indexed = _index(pages)
    unkeyed_names = {plain_text(p.get('properties', {}).get('游戏名称', {}).get('title')).strip().casefold()
                     for p in pages if p.get('properties', {}).get('Steam AppID', {}).get('number') is None}
    results = []
    for row in preview['rows']:
        if row['kind'] not in ('create','update'):
            continue
        game = row['game']
        result = {'name':row['name'], 'kind':'failed', 'message':''}
        try:
            matches = indexed.get(game['app_id'], [])
            if len(matches)>1:
                raise ValueError('Duplicate AppIDs in Notion; no change made.')
            if not matches and game['name'].casefold() in unkeyed_names:
                raise ValueError('A matching manual row was added. Add its AppID and preview again.')
            page = client.retrieve_page(matches[0]['id']) if matches else {}
            changes = _changes(game, page)
            props = {}
            for change in changes:
                if change['field']=='playtime':
                    props['游戏时长(h)']={'number':change['after']}
                else:
                    props['最近游玩']={'date':{'start':change['after']}}
            if matches:
                if props:
                    client._request('PATCH', f"/pages/{page['id']}", {'properties':props})
                    result['kind']='updated'
                else:
                    result['kind']='unchanged'
            else:
                props.update({
                    '游戏名称':{'title':[{'text':{'content':game['name']}}]},
                    'Steam AppID':{'number':game['app_id']}, '游戏平台':{'select':{'name':'Steam'}},
                    'Steam 链接':{'url':f"https://store.steampowered.com/app/{game['app_id']}/"},
                    '首次同步':{'date':{'start':date.today().isoformat()}},
                })
                model = SteamGame(game['app_id'], game['name'], game['minutes'] or 0, icon_hash=game['icon_hash'])
                body = {'parent':{'type':'data_source_id','data_source_id':target.data_source_id}, 'properties':props,
                        'cover':{'type':'external','external':{'url':model.header_image_url}}}
                props['封面']={'files':[{'name':'Steam artwork','type':'external','external':{'url':model.header_image_url}}]}
                if model.icon_url:
                    body['icon']={'type':'external','external':{'url':model.icon_url}}
                created = client._request('POST','/pages',body)
                indexed[game['app_id']]=[created]
                result['kind']='created'
            time.sleep(.36)
        except Exception:
            result['message']='Could not update this game. Preview again before retrying.'
        results.append(result)
    return results
