"""Historical Rosreestr observations at cadastral-block level, never asking prices.

Pinned conversion of the 2025 Q1 – 2026 Q2 public releases. The source does
not identify exact parcels or improvements. No resale valuation or bids here.
"""
from collections import defaultdict
import datetime as dt
import hashlib
from pathlib import Path
import re
from statistics import median
import tempfile
import time
import requests

REVISION = '8413250f5b76d60f5eb34c8a490b0bdfff33cc5d'
SOURCE = 'https://github.com/g-turkin/rosreestr-deals/tree/' + REVISION
FILE_URL = ('https://raw.githubusercontent.com/g-turkin/rosreestr-deals/'
            + REVISION + '/docs/data/deals_00.parquet')
SHA256 = '7beac4522ee79b2ae736b1996801db7c210f53ccdd40af05534074d4a1d57b63'
SIZE = 44720851
# Order ЕД-7-21/784@, appendix 3. The garden category includes vegetable plots.
CODES = {'СНТ': '141004000000', 'ЛПХ': '141003000000', 'ИЖС': '142001010000'}


def download(path):
    started = time.monotonic()
    digest = hashlib.sha256()
    with requests.get(FILE_URL, stream=True, timeout=(9, 20), allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError('archive unavailable')
        with path.open('wb') as out:
            for chunk in response.iter_content(128*1024):
                if out.tell()+len(chunk) > SIZE or time.monotonic()-started > 90:
                    raise ValueError('archive transfer limit')
                digest.update(chunk)
                out.write(chunk)
    if path.stat().st_size != SIZE or digest.hexdigest() != SHA256:
        raise ValueError('archive failed integrity check')


def end_of_quarter(day):
    return (day + dt.timedelta(days=95)).replace(day=1) - dt.timedelta(days=1)


def apply_archive(rows, today, path):
    import duckdb
    candidates = []
    for row in rows:
        number = row['cad']
        code = CODES.get(row.get('kind'))
        area = row.get('area')
        if (not code or type(area) not in (int, float) or not 0 < area < 10**9
                or not re.fullmatch(r'[0-9]{2}:[0-9]{2}:[0-9]{5,8}:[0-9]{1,10}', number)
                or not int(number.split(':')[2])):
            continue
        candidates.append((row, number.rsplit(':', 1)[0], code, area))
    blocks = sorted({block for _, block, _, _ in candidates})
    # One row may describe multiple transactions. Exclude these and collapse exact
    # period/block/code/area/price repeats before calculating the historical range.
    with duckdb.connect(config={'threads': 2, 'memory_limit': '512MB'}) as db:
        count, first, last = db.execute(
            'SELECT count(*), min(period_start_date), max(period_start_date) FROM read_parquet(?)',
            [str(path)]).fetchone()
        matches = db.execute("""
            SELECT DISTINCT quarter_cad_number, purpose_code, period_start_date, area, deal_price
            FROM read_parquet(?)
            WHERE quarter_cad_number IN (SELECT unnest(?::VARCHAR[]))
              AND purpose_code IN (SELECT unnest(?::VARCHAR[]))
              AND realestate_type_code='002001001000' AND doc_type='ДКП' AND currency='рубль'
              AND number=1 AND area BETWEEN 1 AND 1000000000
              AND deal_price > 0 AND deal_price < 1e12
              AND period_start_date >= ? - INTERVAL 24 MONTHS
              AND period_start_date + INTERVAL 3 MONTHS <= ?
        """, [str(path), blocks, list(CODES.values()), today, today]).fetchall()
    index = defaultdict(list)
    for block, code, day, area, price in matches:
        index[block, code].append((day, area, price))
    covered = 0
    for row, block, code, size in candidates:
        similar = [item for item in index[block, code] if .65*size <= item[1] <= 1.35*size]
        if not similar:
            continue
        dates, areas, prices = zip(*similar)
        units = [100*p/a for _, a, p in similar]
        row['localDeals'] = {
            'count': len(similar), 'from': min(dates).isoformat(),
            'until': end_of_quarter(max(dates)).isoformat(),
            'areaMin': min(areas), 'areaMax': max(areas), 'minPrice': min(prices),
            'maxPrice': max(prices), 'p50': round(median(units), 2), 'comparable': True,
            'wideSpread': max(units) > 2*min(units),
        }
        covered += 1
    return {'fileRows': count, 'covered': covered, 'from': first.isoformat(),
            'until': end_of_quarter(last).isoformat(), 'source': SOURCE, 'checked': today.isoformat()}


def enrich(rows, today: dt.date):
    for row in rows:
        row.pop('localDeals', None)
    try:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'deals.parquet'
            download(path)
            return apply_archive(rows, today, path)
    except Exception as exc:
        # Keep the auctions available if this optional archive is unavailable.
        for row in rows:
            row.pop('localDeals', None)
        return {'source': SOURCE, 'checked': today.isoformat(), 'covered': 0,
                'error': type(exc).__name__}
