"""Read an explicitly authorized export of public Avito offer facts, without inbox access."""
import csv,datetime as dt,io,json,re,sys
from pathlib import Path
from urllib.parse import urlparse,quote
import requests
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'publish'))
from evidence import ad_id,normal,locality,CAD,ZONE,iso,point

def target(a):
    place=locality(a.get('registryAddress')) or locality(a.get('desc'))
    query=' '.join(filter(None,(a.get('region'),place,a.get('vri'))))
    return place,'https://www.avito.ru/rossiya/zemelnye_uchastki?q='+quote(query)

def parse_csv(body,today):
    # No free-form texts, seller details or private tracking links.
    values=[]
    rows=csv.DictReader(io.StringIO(body))
    required={'url','type','date','checked','lat','lng','area','price','locality','landOnly','active','cad'}
    if set(rows.fieldnames or [])!=required:raise ValueError('invalid fields')
    for i,x in enumerate(rows):
        if i>=20000:raise ValueError('too many records')
        url=x['url']
        if not ad_id(url) or x['active']!='1' or x['landOnly']!='1':continue
        if x['type'] not in ('ИЖС','СНТ','ЛПХ') or not x['locality']:continue
        if not iso(x['checked']) or not 0<=(today-iso(x['checked'])).days<=1:continue
        if not iso(x['date']) or not 0<=(today-iso(x['date'])).days<=90 or iso(x['date'])>iso(x['checked']):continue
        if x['cad'] and not re.fullmatch(CAD,x['cad']):continue
        if not all(re.fullmatch(r'\d{1,12}',x[k]) for k in ('price','area')):continue
        if not all(re.fullmatch(r'-?\d{2,3}\.\d{4,9}',x[k]) for k in ('lat','lng')):continue
        item=dict(url=url,type=x['type'],date=x['date'],locality=x['locality'],landOnly=True,
                  cad=x['cad'],lat=float(x['lat']),lng=float(x['lng']),area=int(x['area']),price=int(x['price']))
        if point(item):values.append(item)
    return values

def export_records():
    conf=json.loads(Path(__file__).with_name('public-feed.json').read_text())
    url=conf.get('url')
    if not url or conf.get('permitted') is not True:raise ValueError('no authorized feed')
    # Only public CSV documents specifically enabled by the repository owner.
    if not re.fullmatch(r'https://(?:docs\.google\.com/spreadsheets/d/e/[A-Za-z0-9_-]+/pub\?output=csv|raw\.githubusercontent\.com/[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+/main/[a-zA-Z0-9_-]+\.csv)',url):
        raise ValueError('invalid export URL')
    with requests.get(url,timeout=(8,25),stream=True) as resp:
        resp.raise_for_status()
        if urlparse(resp.url).scheme!='https':raise ValueError('unsafe redirect')
        body=bytearray()
        for block in resp.iter_content(65536):
            body.extend(block)
            if len(body)>8000000:raise ValueError('too large')
    return parse_csv(body.decode('utf-8-sig'),dt.datetime.now(ZONE).date())
