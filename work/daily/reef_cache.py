"""Optional daily Avito market cache through ReefAPI.

The API key is read only from the GitHub Actions environment. The output contains
public listing fields and never contains the key or request headers.
"""
import concurrent.futures
import datetime as dt
import json
import os
import re
from pathlib import Path

import requests

ENDPOINT = 'https://api.reefapi.com/avito/v1/real_estate/search'
MAX_QUERIES = 150
MAX_LISTINGS = 120
QUERY_RE = re.compile(r'^[^@<>\[\]{}\\/]{4,144}$')


def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def query_for(row):
    place = row.get('locality') or row.get('city') or (row.get('place') or {}).get('city')
    region = row.get('region')
    kind = row.get('vri') or row.get('kind')
    value = clean(' '.join(x for x in (region, place) if x))
    if not value or not kind:
        return None
    if not QUERY_RE.fullmatch(value) or re.search(r'[0-9]{6,}', value):
        return None
    return clean(f'{value} {kind}')


def trim_listing(item):
    if not isinstance(item, dict):
        return None
    keys = ('url', 'ad_id', 'title', 'subtitle', 'description', 'currency',
            'price', 'price_is_from', 'is_free', 'price_not_published',
            'price_min', 'price_max', 'price_period', 'published_at',
            'status', 'is_promoted', 'coordinates_withheld')
    out = {k: item[k] for k in keys if k in item}
    for key in ('location', 'real_estate', 'coordinates'):
        if key in item and isinstance(item[key], (dict, list)):
            out[key] = item[key]
    return out


def fetch(query, key):
    payload = {
        'transaction': 'sale', 'property_type': 'land', 'query': query,
        'sort': 'newest', 'include_sponsored': False, 'include_pii': False,
        'page': 1,
    }
    response = requests.post(ENDPOINT, json=payload, headers={'x-api-key': key}, timeout=(8, 24))
    response.raise_for_status()
    body = response.json()
    if body.get('ok') is not True or not isinstance(body.get('data', {}).get('listings'), list):
        raise ValueError('ReefAPI response')
    return [x for x in (trim_listing(v) for v in body['data']['listings'][:MAX_LISTINGS]) if x]


def refresh(rows, output):
    now = dt.datetime.now(dt.timezone.utc)
    checked = int(now.timestamp() * 1000)
    key = os.getenv('REEF_API_KEY', '').strip()
    candidates = [r for r in rows if query_for(r)]
    grouped = {}
    for row in candidates:
        grouped.setdefault(query_for(row), []).append(row.get('cad'))
    queries = sorted(grouped)[:MAX_QUERIES]
    result = {'version': 1, 'checkedAt': checked, 'status': 'noAccess' if not key else 'partial', 'queries': {}}
    if not key:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
        return {'status': 'noAccess', 'queries': 0, 'candidates': len(candidates)}

    def one(query):
        try:
            return query, fetch(query, key), None
        except Exception as exc:
            return query, [], type(exc).__name__

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for query, listings, error in pool.map(one, queries):
            result['queries'][query] = {'checkedAt': checked, 'listings': listings}
            if error:
                result['queries'][query]['error'] = error
    result['status'] = 'ok' if result['queries'] and any(x['listings'] for x in result['queries'].values()) else 'error'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    return {'status': result['status'], 'queries': len(result['queries']), 'candidates': len(candidates), 'nonempty': sum(bool(x['listings']) for x in result['queries'].values())}
