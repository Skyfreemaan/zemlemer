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
 for f in raw.get('data',{}).get('features',[]):
  p=f.get('properties') or {};o=p.get('options') or {};g=f.get('geometry') or {}
  if cad not in [o.get('cad_num'),p.get('label'),p.get('descr')]:continue
  def points(a):
   if not a:return
   if type(a[0]) in (int,float):yield a[:2]
   else:
    for b in a:yield from points(b)
  pts=list(points(g.get('coordinates')))
  if not pts:continue
  def center(arr):return (max(arr)+min(arr))/2
  x,y=map(center,zip(*pts))
  if abs(y)>90:x=x*180/20037508.342789244;y=math.degrees(math.atan(math.sinh(y/6378137)))
  if not(40<y<85 and 15<=abs(x)<=180):continue
  city=min(cities,key=lambda c:dist((y,x),c))
  vri=str(o.get('permitted_use_established_by_document') or o.get('permitted_use') or '')
  return {'point':[round(y,6),round(x,6)],'boundary':g.get('type') in ['Polygon','MultiPolygon'] and len(pts)>=4,'city':city[0],'km':round(dist((y,x),city),1),'vri':vri,'kind':kind(vri),'address':o.get('readable_address') or '', 'area':float(o.get('specified_area') or o.get('land_area') or o.get('declared_area') or 0)}
 return {}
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
def marketUrl(a):
 x=a['desc']
 m=re.search(r'(?:снт|сдт|с/т|днт)\s*[«"„]?\s*([а-яa-zё0-9-]+(?: [а-яё-]*\d+)?)',x,re.I)
 place='СНТ '+m[1] if m else ''
 if not place:
  m=re.search(r'(?:^|[\s,])(?:пос[.]?|поселок|посёлок|п|с|г|деревня|дер|д|село|город)\.?\s+([А-ЯЁа-яё][-А-Яа-яЁё]+)',x)
  if m:place=m[1]
 return place,'https://www.avito.ru/rossiya/zemelnye_uchastki?q='+quote((a['region']+' '+place+' '+(a['vri'] or '')).strip())
def avito(raw,place):
 doc=soup(raw,'html.parser')
 records=[]
 for el in doc.select('[data-marker="item"]'):
  link=el.select_one('a[href*="/zemelnye_uchastki/"]')
  if not link:continue
  href=urljoin('https://www.avito.ru/',link['href']).split('?')[0]
  if urlparse(href).hostname not in ('www.avito.ru','avito.ru'):continue
  m=re.search(r'([\d.,]+)\s*сот',text(link),re.I)
  n=el.select_one('[itemprop="price"]');price=n.get('content','') if n else ''
  if not (m and price.isdigit() and place.casefold() in text(el).casefold()):continue
  records.append({'url':href,'price':int(price),'area':round(100*float(m[1].replace(',','.'))),'title':text(link)[:92]})
 return records
def verify():
 from public_api import merge
 info=merge(lots())
 if not info['active']:return
 routes={'НСПД':'nspd','Авито':'avito','График':'plan'}
 for source,key in routes.items():
  if len(sys.argv)>1 and sys.argv[1]!=key:continue
  directory=root/key;directory.mkdir(exist_ok=True)
  block=directory/'error.info'
  if block.exists():continue
  seen=set()
  for a in info['active']:
   dest=directory/(a['id']+'.out')
   if dest.exists():continue
   place,url=marketUrl(a)
   if key=='avito' and (not place or not a['vri'] or url in seen):continue
   if key=='plan' and a.get('apiid'):continue
   if key=='plan' and not a['vri'] and not (root/'nspd'/dest.name).exists():continue
   try:
    if key=='nspd':url='https://nspd.gov.ru/api/geoportal/v2/search/geoportal?thematicSearchId=1&query='+quote(a['cad'])
    if key=='plan':url=a['url']
    res=s.get(url,timeout=(8,22));res.raise_for_status()
    if key=='nspd':result=parseCad(res.json(),a['cad'])
    elif key=='plan':result=plan(res.content.decode())
    else:
     raw=res.content.decode()
     if re.search(r'Доступ ограничен|подтвердите, что вы не робот|captcha-form',raw,re.I):raise ValueError('Ограничение доступа')
     result=avito(raw,place);seen.add(url)
    save(dest,result)
    time.sleep(1.2)
   except Exception as e:
    why='HTTP '+str(e.response.status_code) if isinstance(e,requests.HTTPError) else ('истекло время ожидания' if isinstance(e,requests.Timeout) else type(e).__name__)
    save(block,{'source':source,'why':why,'at':dt.datetime.now().isoformat(timespec='minutes')})
    print(source,why,flush=True);break
if __name__=='__main__':verify()

