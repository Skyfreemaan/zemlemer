from crawl import *
from urllib.parse import quote,urljoin,urlparse
import math, html
here=Path(__file__).resolve().parent
today=dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))
cities=[(r.split()[0].replace('_',' '),*map(float,r.split()[1:])) for r in (here.parent/'src/cities.js').read_text().split(chr(96))[1].splitlines()]
def dist(pt,city):
 a,b,c,d=map(math.radians,(*pt,*city[1:]))
 return 12742*math.asin(math.sqrt(math.sin((a-c)/2)**2+math.cos(a)*math.cos(c)*math.sin((b-d)/2)**2))
def kind(v):
 return next((k for k,exp in [('ИЖС','ижс|индивидуальн[а-я]+ жилищн'),('ЛПХ','лпх|личн[а-я]+ подсобн'),('СНТ','снт|садовод')] if re.search(exp,v,re.I)),None)
def t(s):
 try:return dt.datetime.strptime(s,'%d.%m.%Y %H:%M').replace(tzinfo=today.tzinfo)
 except (ValueError,TypeError):return None
def parseCad(raw,cad):
 from cadastre import parse
 return parse(raw,cad,cities,dist,kind)
def plan(raw):
 doc=soup(raw,'html.parser')
 dates=[text(el) for el in doc.select('.pp_data')]
 amounts=[float(text(el).replace(' ','').replace(',','.')) for el in doc.select('.pp_cena')]
 if not dates or len(dates)!=len(amounts) or not all(t(v+' 00:00') for v in dates):return []
 if any(a>b or p<q for a,b,p,q in zip([t(d+' 00:00') for d in dates],[t(d+' 00:00') for d in dates[1:]],amounts,amounts[1:])):return []
 return list(zip(dates,amounts))
def lots():
 fs=sorted((f for f in root.glob('*.json') if f.stem.isdigit()),key=lambda f:int(f.stem));rows={};counts={};total=0
 for file in fs:
  d=json.loads(file.read_text());total=max(total,d['total'])
  for a in d['rows']:rows[a['id']]=a
 active=[]
 for a in rows.values():
  r=a.get('skip')
  if not r and t(a.get('end')) and t(a['end'])<=today:r='срок истёк'
  if r:counts[r]=counts.get(r,0)+1;continue
  active.append(a)
 active.sort(key=lambda a:(not a['vri'],not (a['area'] and 300<=a['area']<=3000),t(a['end']) or today+dt.timedelta(days=365),a['floor'] or 10**8))
 return dict(day=day,pages=len(fs),total=total,read=len(rows),excluded=counts,active=active)
from ads import target as marketUrl,export_records,normal
def verify():
 from public_api import merge
 info=merge(lots())
 if not info['active']:return
 addresses={}
 for path in root.glob('land*.api'):
  for x in json.loads(path.read_text())['items']:
   if x.get('address') and x.get('cadastralNumber'):addresses.setdefault(x['cadastralNumber'],set()).add(x['address'])
 priority=set(json.loads((here/'nspd_checks.json').read_text()))
 for a in info['active']:
  refs=addresses.get(a['cad'],set())
  if len(refs)==1:a['registryAddress']=next(iter(refs))
 info['active'].sort(key=lambda a:(not bool(a.get('vri')),a['cad'] not in priority,not bool(a.get('apiid'))))
 routes={'НСПД':'nspd','Авито':'avito','График':'plan'}
 for source,key in routes.items():
  if len(sys.argv)>1 and sys.argv[1]!=key:continue
  directory=root/key;directory.mkdir(exist_ok=True)
  block=directory/'error.info'
  if block.exists():continue
  seen={}
  if key=='nspd':
   from geo_source import get_parcel,error_code
   import remote_source
   remote={}
   try:seen=remote_source.load({a['cad'] for a in info['active']},cities,remote)
   except Exception:
    seen={}
    remote={'day':day,'error':'UNAVAILABLE'}
   save(directory/'remote.info',remote)
   # Persist all fresh results before trying the direct route, which may be offline.
   for row in info['active']:
    if row['cad'] in seen and re.fullmatch(r'[0-9a-f-]{1,36}',row['id']):
     save(directory/(row['id']+'.out'),seen[row['cad']])
  if key=='avito':
   try:
    for ad in export_records():seen.setdefault((normal(ad['locality']),ad['type']),[]).append(ad)
   except Exception:
    save(block,{'why':'нет доступной разрешённой выгрузки'})
    continue
  for a in info['active']:
   if not re.fullmatch(r'[0-9a-f-]{1,36}',a['id']):continue
   dest=directory/(a['id']+'.out')
   if dest.exists():continue
   place,url=marketUrl(a)
   if key=='avito' and (not place or not a['vri']):continue
   if key=='avito':
    save(dest,seen.get((normal(place),a['vri']),[]));continue
   if key=='nspd' and a['cad'] in seen:
    save(dest,seen[a['cad']]);continue
   if key=='plan' and a.get('apiid'):continue
   if key=='plan' and not a['vri'] and not (root/'nspd'/dest.name).exists():continue
   try:
    if key=='nspd':
     result=parseCad(get_parcel(a['cad']),a['cad']);seen[a['cad']]=result
    else:
     res=s.get(a['url'],timeout=(8,22));res.raise_for_status()
     result=plan(res.content.decode())
    save(dest,result)
    time.sleep(1.2)
   except Exception as e:
    why='HTTP '+str(e.response.status_code) if isinstance(e,requests.HTTPError) else ('истекло время ожидания' if isinstance(e,requests.Timeout) else type(e).__name__)
    if key=='nspd':why=error_code(e)
    save(block,{'source':source,'why':why,'at':dt.datetime.now().isoformat(timespec='minutes')})
    print(source,why,flush=True);break
if __name__=='__main__':verify()

