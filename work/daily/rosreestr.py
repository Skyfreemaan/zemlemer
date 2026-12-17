"""Single-sale rows in one cadastral block from Rosreestr's quarterly v2 CSV.

The public file does not identify a particular parcel or disclose improvements.
Do not combine these observations with v1, asking prices or bid ceilings.
"""
import csv
import datetime as dt
import io
from pathlib import Path
import re
import ssl
from statistics import median, quantiles
from urllib.parse import unquote
import zipfile

from local_sales import CODES

HOST = 'rosreestr.gov.ru'
ROOT = '/data-sets/'
SOURCE = 'https://' + HOST + ROOT
MAX_SIZE = 90_000_000
FIELDS = ('deals_number okato region_code district city quarter_cad_number street '
          'realestate_type_code wall_material_code year_build floor purpose_code '
          'area period_start_date deal_price currency doc_type').split()


def _links(page):
    # Only follow single directory entries on the fixed official HTTPS host.
    for path in re.findall(rb'href="([a-zA-Z0-9._%\-]+/?)"', page):
        path = path.decode('ascii')
        yield path, unquote(path, encoding='cp1251')


def _latest(today):
    from geo_source import _read, _russian_root
    context = None
    try:
        page = _read(HOST, ROOT)
    except ssl.SSLCertVerificationError as exc:
        if getattr(exc, 'verify_code', None) not in (19, 20, 21):
            raise
        context = _russian_root()
        page = _read(HOST, ROOT, context)
    releases = []
    for path, name in _links(page):
        m = re.fullmatch(r'([1-4]) квартал (20\d\d)г[., ]*(?:версия 2)?/', name)
        if not m:
            continue
        q, y = map(int, m.groups())
        if (2026, 3) <= (y, q) and dt.date(y + (q == 4), q * 3 % 12 + 1, 1) <= today:
            releases.append((y, q, path))
    y, q, folder = max(releases)
    page = _read(HOST, ROOT + folder, context)
    expected = f'dataset_СДЕЛКИ_r-r_01-92_y_{y}_q_{q}_v2.csv.zip'
    name, = [path for path, label in _links(page) if label == expected]
    return _read(HOST, ROOT + folder + name, context, limit=MAX_SIZE)


def _scan(data, keys, today):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry, = archive.infolist()
        m = re.fullmatch(r'dataset_СДЕЛКИ_r-r_01-92_y_(20\d\d)_q_([1-4])_v2\.csv', entry.filename)
        if not m or not 1 <= entry.file_size <= 500_000_000:
            raise ValueError('Unknown Rosreestr archive')
        y, q = map(int, m.groups())
        begin = dt.date(y, q * 3 - 2, 1)
        after = dt.date(y + (q == 4), q * 3 % 12 + 1, 1)
        if (y, q) < (2026, 3) or not 0 <= (today - after).days < 366:
            raise ValueError('Unexpected quarter')
        index = {k: set() for k in keys}
        regions = set()
        total = 0
        with archive.open(entry) as binary, io.TextIOWrapper(binary, encoding='utf-8-sig', newline='') as f:
            records = csv.reader(f, delimiter='~')
            if next(records) != FIELDS:
                raise ValueError('Unexpected CSV columns')
            for record in records:
                total += 1
                if len(record) != len(FIELDS) or record[7] != '002001001000':
                    continue
                key = record[5], record[11]
                if (record[0] != '1' or record[15] != 'руб' or record[16] != 'ДКП'
                        or record[13] != begin.isoformat() or record[11] not in CODES.values()
                        or record[2].zfill(2) != record[5][:2]):
                    continue
                regions.add(record[5][:2])
                if key not in index:
                    continue
                try:
                    area, price = float(record[12]), float(record[14])
                except ValueError:
                    continue
                if 1 <= area < 1e9 and 0 < price < 1e12:
                    index[key].add((area, price))
        if not regions:
            raise ValueError('No matching land segment')
    numeral = ('', 'I', 'II', 'III', 'IV')[q]
    return index, dict(period=f'{numeral} кв. {y}', url=SOURCE, checked=today.isoformat(),
                       fileRows=total, regions=len(regions))


def enrich(rows, today, path=None):
    targets = []
    for row in rows:
        row.pop('rrDeals', None)
        code = CODES.get(row.get('kind'))
        area = row.get('area')
        m = re.fullmatch(r'([0-9]{2}:[0-9]{2}:([0-9]{5,8})):[0-9]{1,10}', row.get('cad') or '')
        if (code and m and int(m[2]) and type(area) in (float, int) and 1 <= area < 1e9):
            targets.append((row, (m[1], code), area))
    if path is not None and Path(path).stat().st_size > MAX_SIZE:
        raise ValueError('Oversized archive')
    data = _latest(today) if path is None else Path(path).read_bytes()
    index, meta = _scan(data, {t[1] for t in targets}, today)
    matched = 0
    for row, key, size in targets:
        prices = [100 * p / area for area, p in index[key] if .65 * size <= area <= 1.35 * size]
        if not prices:
            continue
        output = dict(n=len(prices), block=key[0])
        if len(prices) >= 3:
            q1, _, q3 = quantiles(prices, n=4, method='inclusive')
            output.update(median=round(median(prices)), q1=round(q1), q3=round(q3),
                          highDispersion=max(prices) > 2 * min(prices))
        row['rrDeals'] = output
        matched += 1
    return dict(meta, matched=matched)


def fallback(rows, today):
    """Fixed quarter, block, use and exact target size. No inference for other plots."""
    import hashlib, json
    raw=Path(__file__).with_name('quarter.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!='d9addcf8faf138f2b8bd689e69ffe4709019d1fd29f154b1f0a6bc458a296ade':
        raise ValueError('Invalid fixed aggregate checksum')
    source=json.loads(raw)
    meta=source['source']
    if not dt.date.fromisoformat(meta['checked'])<=today<=dt.date(2027,9,30):
        raise ValueError('Obsolete fixed quarter')
    index={(block,kind,size):values for block,kind,size,values in source['aggregates']}
    matched=0
    for row in rows:
        row.pop('rrDeals',None)
        key=(row['cad'].rsplit(':',1)[0],row.get('kind'),row.get('area'))
        if key in index:
            row['rrDeals']=index[key].copy()
            matched+=1
    return dict(meta,cached=True,matched=matched)
