"""Read CN retail prices and player achievement counts, with bounded local caches."""
import json
import time
from pathlib import Path
from urllib.parse import urlencode

from .http import read_json
from .settings import save_settings
from .query_control import checkpoint

CACHE_PATH = Path(__file__).resolve().parents[2] / '.metrics-cache.json'
PROPERTIES = {
    'Retail Price': {'number': {'format': 'yuan'}},
    'Achievements Unlocked': {'number': {'format': 'number'}},
    'Total Achievements': {'number': {'format': 'number'}},
}
ALIASES = {
    'Retail Price': ('Retail Price', 'Retail price (CNY)'),
    'Achievements Unlocked': ('Achievements Unlocked', 'Achievements unlocked'),
    'Total Achievements': ('Total Achievements', 'Achievements total'),
    'Achievement Progress': ('Achievement Progress', 'Achievement completion'),
    'Retail Price per Hour': ('Retail Price per Hour',),
    'Value Score': ('Value Score',),
}


def normalize_values(category, values):
    if values is None:
        return None
    keys = ('Retail Price',) if category == 'prices' else ('Achievements Unlocked', 'Total Achievements')
    return {key:next(values[alias] for alias in ALIASES[key] if alias in values)
            for key in keys if any(alias in values for alias in ALIASES[key])}


def retail_price(app_id):
    payload = read_json('https://store.steampowered.com/api/appdetails?' + urlencode(
        {'appids': app_id, 'cc': 'cn', 'l': 'english'}))
    entry = (payload or {}).get(str(app_id), {})
    if not entry.get('success'):
        return None
    data = entry.get('data', {})
    if data.get('is_free') is True:
        return {'Retail Price': 0}
    price = data.get('price_overview', {})
    amount = price.get('initial')
    if price.get('currency') != 'CNY' or not isinstance(amount, (int, float)) or amount < 0:
        return None
    return {'Retail Price': amount / 100}


def achievements(app_id, api_key, steam_id):
    payload = read_json('https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/?' + urlencode(
        {'appid': app_id, 'key': api_key, 'steamid': steam_id, 'l': 'english'}), unavailable=(400, 403, 404))
    stats = (payload or {}).get('playerstats', {})
    items = stats.get('achievements')
    if not stats.get('success') or not isinstance(items, list):
        return None
    total = len(items)
    unlocked = sum(item.get('achieved') == 1 for item in items)
    return {'Achievements Unlocked': unlocked, 'Total Achievements': total}


class MetricReader:
    def __init__(self, api_key='', steam_id=''):
        self.api_key, self.steam_id = api_key, steam_id
        try:
            self.cache = json.loads(CACHE_PATH.read_text(encoding='utf-8'))
            if not isinstance(self.cache, dict):
                self.cache = {}
        except (OSError, ValueError):
            self.cache = {}
        self.dirty = False

    def get(self, category, app_id, *, activity=None, force=False):
        checkpoint()
        key = f'{category}:{self.steam_id if category == "achievements" else "cn"}:{app_id}'
        cached = self.cache.get(key, {})
        if not isinstance(cached, dict):
            cached = {}
        ttl = 300 if category == 'achievements' else 86400
        same_activity = activity is not None and cached.get('activity') == activity
        changed_activity = activity is not None and cached.get('activity') != activity
        if category == 'achievements' and same_activity and cached.get('value') is not None:
            ttl = 86400
        if not force and isinstance(cached, dict) and not (category == 'achievements' and changed_activity) and time.time() - cached.get('at', 0) < ttl:
            return normalize_values(category, cached.get('value'))
        try:
            value = retail_price(app_id) if category == 'prices' else achievements(app_id, self.api_key, self.steam_id)
            # Cache successful and definitive unavailable responses, never connection failures.
            self.cache[key] = {'at': time.time(), 'value': value, 'activity': activity}
            self.dirty = True
            return value
        finally:
            # Stay below storefront limits, including failed requests.
            time.sleep(1.6 if category == 'prices' else .36)

    def save(self):
        if self.dirty:
            cutoff = time.time() - 7 * 86400
            self.cache = {k: v for k, v in self.cache.items() if isinstance(v, dict) and v.get('at', 0) > cutoff}
            try:
                save_settings(CACHE_PATH, self.cache)
            except OSError:
                pass
