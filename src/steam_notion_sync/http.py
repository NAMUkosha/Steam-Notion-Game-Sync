"""Bounded retries for read-only Steam requests; never expose URLs with API keys."""
import json
import time
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from .query_control import checkpoint, query_wait


def retry_delay(headers, attempt):
    value = (headers or {}).get('Retry-After', '')
    try:
        return min(120, max(0, float(value)))
    except (TypeError, ValueError):
        try:
            return min(120, max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return min(15, 2 ** attempt)


def read_json(url, *, timeout=20, unavailable=()):
    for attempt in range(4):
        checkpoint()
        try:
            with urlopen(url, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code in unavailable:
                return None
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise RuntimeError(f'Steam returned HTTP {error.code}. Try again later.') from None
            query_wait(retry_delay(error.headers, attempt))
        except (URLError, TimeoutError, ConnectionError, OSError):
            if attempt == 3:
                raise RuntimeError('Steam request timed out or could not connect. Try again later.') from None
            query_wait(2 ** attempt)
        except (ValueError, UnicodeError):
            raise RuntimeError('Steam returned an invalid response. Try again later.') from None
