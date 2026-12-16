"""One public read per adapter. No raw responses or personal data in logs."""
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError
import json
sources={
 'Probankrot':('https://www.probankrot.ru/search?'+urlencode({'cat[38994]':38994,'field_lot_vid_torgov[108]':108,'status_torgov[112]':112,'status_torgov[113]':113}),'lot_card'),
 'TorgiOpen':('https://torgiopen.ru/api/lots?category=land&channel=bankruptcy&form=public_offer&pageSize=100&page=1','"items"'),
 'CDT':('https://torgi.cdtrf.ru/trades/389106','02:31:150601:1566'),
 'METS':('https://m-ets.ru/250836-1','50:38:0040292:188'),
 'NSPD':('https://nspd.gov.ru/api/geoportal/v2/search/geoportal?thematicSearchId=1&query=02%3A31%3A150601%3A1566','features'),
 'Avito':('https://www.avito.ru/rossiya/zemelnye_uchastki','data-marker="item"'),
 'OpenFreeMap':('https://tiles.openfreemap.org/planet','tiles'),
}
def check(name):
    url,marker=sources[name]
    try:
        with urlopen(url,timeout=22) as resp:
            body=resp.read(8000000).decode('utf-8','replace')
            print(name,resp.status,'ok' if marker in body else 'unexpected response',flush=True)
    except HTTPError as e: print(name,e.code,flush=True)
    except Exception as e: print(name,type(e).__name__,type(getattr(e,'reason',None)).__name__,flush=True)
with ThreadPoolExecutor(max_workers=5) as pool:list(pool.map(check,sources))
