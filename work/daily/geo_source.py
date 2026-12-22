"""Small daily NSPD batch. No system trust changes or raw responses on disk."""
import argparse
import datetime as dt
import hashlib
import http.client
import json
import re
import ssl
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode

WORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORK / 'publish'))
from evidence import CAD, kind, km

HOST = 'nspd.gov.ru'
SEARCH = '/api/geoportal/v2/search/geoportal'
ZONE = dt.timezone(dt.timedelta(hours=5))
# Russian Trusted Root CA distributed via https://www.gosuslugi.ru/crt.
ROOT_SHA256 = 'd26d2d0231b7c39f92cc738512ba54103519e4405d68b5bd703e9788ca8ecf31'
_nspd_context = None


def _read(host, path, context=None, limit=4_000_000):
    """Fixed HTTPS endpoints only. No redirects, retries or cookie handling."""
    conn = http.client.HTTPSConnection(host, timeout=12, context=context)
    try:
        conn.request('GET', path, headers={'User-Agent': 'Mozilla/5.0 (Zemlemer/1.1)', 'Accept': 'application/json, text/plain, */*', 'Referer': 'https://nspd.gov.ru/map/', 'Sec-Fetch-Site': 'same-origin', 'Sec-Fetch-Mode': 'cors'})
        response = conn.getresponse()
        if response.status != 200:
            raise HTTPError('https://' + host + path, response.status, 'HTTP', {}, None)
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError('oversized response')
        return body
    finally:
        conn.close()


def _russian_root():
    # Fetch with default TLS validation. Load only the single pinned certificate.
    pem = _read('gu-st.ru', '/content/lending/russian_trusted_root_ca_pem.crt', limit=8192)
    der = ssl.PEM_cert_to_DER_cert(pem.decode('ascii'))
    if hashlib.sha256(der).hexdigest() != ROOT_SHA256:
        raise ssl.SSLError('unexpected root certificate')
    return ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(der))


def get_parcel(cad):
    """Return original NSPD JSON. TLS fallback only for missing trust anchors."""
    global _nspd_context
    if not isinstance(cad, str) or not re.fullmatch(CAD, cad):
        raise ValueError('invalid cadastral number')
    path = SEARCH + '?' + urlencode({'thematicSearchId': 1, 'query': cad})
    try:
        raw = _read(HOST, path, _nspd_context)
    except ssl.SSLCertVerificationError as exc:
        if _nspd_context is not None or getattr(exc, 'verify_code', None) not in (19, 20, 21):
            raise
        _nspd_context = _russian_root()
        raw = _read(HOST, path, _nspd_context)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError('invalid response')
    nested = data.get('data') or {}
    if not isinstance(nested, dict) or not isinstance(nested.get('features', data.get('features')), list):
        raise ValueError('missing feature list')
    return data


def error_code(exc):
    if isinstance(exc, HTTPError):
        return 'HTTP_' + str(exc.code)
    if isinstance(exc, TimeoutError):
        return 'TIMEOUT'
    if isinstance(exc, ssl.SSLError):
        return 'TLS'
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return 'NETWORK'
    return 'INVALID_RESPONSE'


def run_batch(cads, target, limit=50):
    """Check up to 50 distinct numbers in order. Never republish stale facts."""
    from cadastre import parse

    if not isinstance(cads, list) or type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError('expected a JSON list and a limit between 1 and 50')
    if any(not isinstance(cad, str) or not re.fullmatch(CAD, cad) for cad in cads):
        raise ValueError('invalid cadastral number')
    cities = []
    for row in (WORK / 'src/cities.js').read_text(encoding='utf-8').split(chr(96))[1].splitlines():
        name, lat, lng = row.split()
        cities.append((name.replace('_', ' '), float(lat), float(lng)))
    output = {'day': dt.datetime.now(ZONE).date().isoformat(), 'items': {}, 'error': '', 'attempted': 0}
    for cad in list(dict.fromkeys(cads))[:limit]:
        if output['attempted']:
            time.sleep(1.5)
        output['attempted'] += 1
        try:
            raw = get_parcel(cad)
            info = parse(raw, cad, cities, lambda p, city: km(p, city[1:]), kind)
        except (OSError, http.client.HTTPException, ValueError, TypeError, AttributeError, RecursionError) as exc:
            output['error'] = error_code(exc)
            break
        if info and info['day'] == output['day']:
            output['items'][cad] = info
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.tmp')
    pending.write_text(json.dumps(output, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    pending.replace(path)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Проверить список участков по НСПД')
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = run_batch(json.loads(args.input.read_text(encoding='utf-8')), args.output)
    print('НСПД · запросов', result['attempted'], '· найдено', len(result['items']),
          '· контуров', sum(item['boundary'] for item in result['items'].values()),
          '· статус', result['error'] or 'OK')
