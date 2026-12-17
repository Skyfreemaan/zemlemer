"""District-level sale prices, separate from nearby listings and bid estimates.

K. A. Murashev, Yavanna, DigitalPM. Original data from Rosreestr.
https://doi.org/10.5281/zenodo.24043727 · CC BY 4.0
https://creativecommons.org/licenses/by/4.0/
The site must cite the exact DOI and version returned by enrich(). Prices
are converted from RUB per square metre to RUB per 100 square metres.
"""
import argparse
import csv
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import json
import math
from pathlib import Path
import re
import tempfile

import requests

BASE = 'https://zenodo.org/api/records/'
CONCEPT = '24043727'
FILE = 'cells_district.csv'
SEGMENTS = {'land_garden': 'СНТ', 'land_izhs': 'ИЖС', 'land_lph': 'ЛПХ'}
CAD = re.compile(r'([0-9]{2}:[0-9]{2}):[0-9]{5,8}:[0-9]{1,10}')
CACHE = Path(__file__).with_name('districts.json')
LICENSE = 'https://creativecommons.org/licenses/by/4.0/'
ATTRIBUTION = ('К. А. Мурашев. Yavanna, DigitalPM. Источник сведений — Росреестр. '
               'CC BY 4.0. Отобраны ИЖС, ЛПХ и садовые участки. '
               'Цены пересчитаны из ₽/м² в ₽ за сотку и округлены.')
POOL = re.compile(r'\bпул\s+(20\d\d)Q([1-4])\s*[–−—-]\s*(20\d\d)Q([1-4])\b')


def _read(session, path, limit):
    with session.get(BASE + path, stream=True, timeout=(8, 24),
                     allow_redirects=False) as response:
        if path == CONCEPT and response.status_code in (301, 302, 307, 308):
            target = re.fullmatch(r'(?:https://zenodo\.org)?/api/records/([0-9]{5,12})',
                                  response.headers.get('Location', ''))
            if target and target[1] != CONCEPT:
                response.close()
                return _read(session, target[1], limit)
        if response.status_code != 200:
            raise ValueError(f'Zenodo HTTP {response.status_code}')
        data = bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError('Zenodo file too large')
    return data


def _period(text, today):
    # The published pool can end before the latest quarter in the dataset.
    # Never infer dates from the download date or from the filename.
    m = POOL.search(text)
    if not m:
        raise ValueError('No published district period')
    first, a, last, b = map(int, m.groups())
    end = dt.date(last + (b == 4), b * 3 % 12 + 1, 1) - dt.timedelta(days=1)
    if 4 * (last - first) + b - a != 3 or not 0 <= (today - end).days <= 365:
        raise ValueError('Expected four recent closed quarters')
    roman = ('', 'I', 'II', 'III', 'IV')
    return f'{roman[a]} кв. {first} – {roman[b]} кв. {last}'


def _load(today):
    with requests.Session() as session:
        # A concept DOI follows new releases. Strictly check licensing and schema.
        info = json.loads(_read(session, CONCEPT, 512000))
        record = str(info['id'])
        doi = '10.5281/zenodo.' + record
        if (str(info['conceptrecid']) != CONCEPT or not re.fullmatch('[0-9]{5,12}', record)
                or info['doi'] != doi or info['metadata']['license']['id'] != 'cc-by-4.0'):
            raise ValueError('Unexpected Yavanna release or licence')
        prefix = record + '/files/'
        package = json.loads(_read(session, prefix + 'datapackage.json/content', 512000))
        version = package['yavanna']['coreVersion']
        if (package['id'] != 'https://doi.org/' + doi or package['version'] != version
                or not re.fullmatch(r'v[0-9]{8}\.m[0-9]{1,4}', version)
                or not any(x['name'] == 'CC-BY-4.0' for x in package['licenses'])):
            raise ValueError('Unexpected Yavanna metadata')
        resource, = [r for r in package['resources'] if r['path'] == FILE]
        fields = {r['name']: r['description'] for r in resource['schema']['fields']}
        if not all('₽/м²' in fields[k] for k in ('q1', 'median', 'q3')):
            raise ValueError('Unknown price units')
        period = _period(fields['period'], today)
        body = _read(session, prefix + FILE + '/content', 32 * 1024 * 1024)
        if (len(body) != resource['bytes']
                or 'sha256:' + hashlib.sha256(body).hexdigest() != resource['hash']):
            raise ValueError('Incomplete Yavanna data')
    return (dict(doi=doi, version=version, period=period, checked=today.isoformat(),
                 pool=POOL.search(fields['period'])[0], sourceSha256=resource['hash'][7:]),
            _index(body, version, resource['rows']))


def _index(body, version, expected):
    result = {}
    count = 0
    for r in csv.DictReader(io.StringIO(body.decode('utf-8-sig'))):
        count += 1
        if r['coreVersion'] != version:
            raise ValueError('Mixed Yavanna releases')
        kind = SEGMENTS.get(r['segment'])
        if not kind or r['period'] != 'pool':
            continue
        district = r['cadr']
        if (not re.fullmatch(r'[0-9]{2}:[0-9]{2}', district)
                or district[:2] != r['regionCode'] or district.endswith(':00')):
            continue
        key = district, kind
        if key in result:
            raise ValueError('Ambiguous district segment')
        n = int(r['n'])
        area = float(r['areaMedian'])
        prices = [Decimal(r[k]) for k in ('q1', 'median', 'q3')]
        if (n < 30 or not math.isfinite(area) or area <= 0
                or not all(p.is_finite() for p in prices)
                or not 0 < prices[0] <= prices[1] <= prices[2] < 10**9
                or r['highDispersion'] not in ('true', 'false')):
            continue
        low, med, high = (int((p * 100).to_integral_value(rounding=ROUND_HALF_UP))
                          for p in prices)
        if not low:
            continue
        result[key] = dict(district=district, n=n, q1=low, median=med, q3=high,
                           areaMedian=area, highDispersion=r['highDispersion'] == 'true')
    if count != expected or not result:
        raise ValueError('Incomplete district statistics')
    return result


def _digest(obj):
    encoded = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _cached(today, path):
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.pop('sha256') != _digest(data):
        raise ValueError('District snapshot checksum mismatch')
    meta = data['source']
    checked = dt.date.fromisoformat(meta['checked'])
    if (checked > today or data['license'] != LICENSE or data['attribution'] != ATTRIBUTION
            or not re.fullmatch(r'10\.5281/zenodo\.[0-9]{5,12}', meta['doi'])
            or not re.fullmatch(r'v[0-9]{8}\.m[0-9]{1,4}', meta['version'])
            or not re.fullmatch('[a-f0-9]{64}', meta['sourceSha256'])
            or not POOL.fullmatch(meta['pool'])
            or meta['period'] != _period(meta['pool'], today)
            or meta['period'] != _period(meta['pool'], checked)):
        raise ValueError('Invalid district snapshot metadata')
    index = {}
    for district, kind, n, low, med, high, area, spread in data['cells']:
        key = district, kind
        if (key in index or not re.fullmatch('[0-9]{2}:[0-9]{2}', district)
                or district.endswith(':00') or kind not in SEGMENTS.values()
                or any(type(v) is not int for v in (n, low, med, high))
                or n < 30 or not 0 < low <= med <= high <= 10**11
                or type(area) not in (int, float) or not math.isfinite(area) or area <= 0
                or type(spread) is not bool):
            raise ValueError('Invalid district snapshot cell')
        index[key] = dict(district=district, n=n, q1=low, median=med, q3=high,
                          areaMedian=area, highDispersion=spread)
    if not index:
        raise ValueError('Empty district snapshot')
    return dict(meta, cached=True), index


def refresh(today, path):
    """Only overwrite the compact fallback after a live, verified, lossless fetch."""
    meta, index = _load(today)
    data = dict(attribution=ATTRIBUTION, license=LICENSE, source=meta,
                columns=['district', 'kind', 'n', 'q1', 'median', 'q3', 'areaMedian', 'highDispersion'],
                cells=[[district, kind, r['n'], r['q1'], r['median'], r['q3'],
                        r['areaMedian'], r['highDispersion']]
                       for (district, kind), r in sorted(index.items())])
    data['sha256'] = _digest(data)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        candidate = Path(tmp) / path.name
        candidate.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n',
                             encoding='utf-8')
        if _cached(today, candidate)[1] != index:
            raise ValueError('Incomplete district snapshot')
        candidate.replace(path)
    return dict(meta, cells=len(index), districts=len({d for d, _ in index}),
                regions=len({d[:2] for d, _ in index}), sha256=data['sha256'])


def enrich(rows, today):
    """Try the latest release first. A fallback retains its original check date."""
    try:
        meta, index = _load(today)
    except (requests.RequestException, OSError, ValueError, KeyError, TypeError, csv.Error,
            ArithmeticError, AttributeError):
        meta, index = _cached(today, CACHE)
    matched = 0
    for row in rows:
        row.pop('deals', None)
        m = CAD.fullmatch(row.get('cad') or '')
        if not m:
            continue
        item = index.get((m[1], row.get('kind')))
        if item:
            row['deals'] = item.copy()
            matched += 1
    return dict(meta, matched=matched)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh-cache', action='store_true',
                        help='Обновить districts.json из проверенной выгрузки Zenodo')
    args = parser.parse_args()
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).date()
    if args.refresh_cache:
        print('Yavanna', refresh(today, CACHE))
    else:
        page = (Path(__file__).resolve().parents[2] / 'index.html').read_text()
        rows = json.loads(page.split('type="application/json">')[1].split('</script>')[0])['rows']
        print('Yavanna', enrich(rows, today), 'из', len(rows))
