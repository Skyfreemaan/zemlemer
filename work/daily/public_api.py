from verify import *
def linked_lots():
 # Keep only verified procedure links across days. Status and counters expire.
 data=json.loads((here/'etp_links.json').read_text())
 if (root/'review.json').exists():
  for ident,v in json.loads((root/'review.json').read_text()).items():
   if v.get('cad') and v.get('etp'):data[ident]=v
 return data

def etp_targets(rows):
 return rows+[dict(cad=v['cad'],origin=v['etp']) for v in linked_lots().values()]

def download():
 meta={}
 for i in range(1,1000):
  f=root/('land%d.api'%i)
  if f.exists():meta=readmeta=json.loads(f.read_text())['meta']
  else:
   for attempt in range(2):
    try:
     r=s.get('https://torgiopen.ru/api/lots',params=dict(category='land',channel='bankruptcy',form='public_offer',pageSize=100,page=i),timeout=(12,35));r.raise_for_status()
     break
    except (requests.ConnectionError,requests.Timeout):
     if attempt:raise
     time.sleep(5)
   data=r.json();meta=data['meta'];assert meta['page']==i
   items=[]
   for a in data['items']:
    if a['channel']!='bankruptcy' or a['auctionForm']!='public_offer':continue
    b={k:a.get(k) for k in 'id region title description cadastralNumber lat lng cadastralAreaSqm cadastralValue cadastralStatus areaSqm priceSchedule status currentPrice minPrice deposit depositPct biddingEnd biddingStart primarySourceUrl encumbrances address'.split()}
    b['description']=re.split('Ознакомлен|Порядок ознакомления|По вопросам|ознакомиться|[Тт]елефон',b['description'] or '')[0][:650]
    b['refs']={x['source']:x.get('sourceUrl') for x in a['sources']}
    items.append(b)
   save(f,dict(meta=meta,items=items));print(i,flush=True)
   time.sleep(1.15)
  if i>=meta['totalPages']:break
if __name__=='__main__':download()
def ts(a):
 if not a:return None
 return dt.datetime.fromisoformat(a.replace('Z','+00:00')).astimezone(today.tzinfo)
def merge(info):
 seen={a['cad']:a for a in info['active']};ids=set();total=0
 for f in root.glob('land*.api'):
  data=json.loads(f.read_text());total=data['meta']['total']
  for x in data['items']:
   if x['id'] in ids:continue
   ids.add(x['id'])
   cad=x.get('cadastralNumber')
   if not cad or not re.fullmatch(r'\d{2}:\d{2}:\d{5,8}:\d+',cad):continue
   desc=x['description'] or x['title'];v=kind(desc)
   area=x.get('cadastralAreaSqm') or x.get('areaSqm')
   if not v or not area or x['status'] not in ['accepting_bids','announced','in_progress']:continue
   if re.search(r'залог|ипотек|долевая|долевой|доли|доля|\d+/\d+ дол|аренд|жилой дом|жилым дом|садовый дом|помещени[ея]|здани[ея]|запрещен|запрет|квартир|совместн|гараж|размер доли: 0',desc,re.I) or x['encumbrances'] not in (None,'','Без обременения'):continue
   if len(set(re.findall(r'\d{2}:\d{2}:\d{5,8}:\d+',desc)))>1:continue
   sch=sorted((ts(z.get('startsAt')),ts(z.get('endsAt')),z['price']) for z in x['priceSchedule'] or [] if z.get('startsAt') and z.get('endsAt') and (z.get('price') or 0)>0)
   live=[z for z in sch if z[1]>today]
   first=next((z for z in live if z[2]<=150000),None)
   if not first or not x['lat'] or not x['lng']:continue
   pt=[x['lat'],x['lng']];city=min(cities,key=lambda c:dist(pt,c));km=dist(pt,city)
   if km>50:continue
   ident=x['id'];fmt='%d.%m.%Y %H:%M'
   if cad in seen:
    obj=seen[cad]
    if obj.get('apiid') or not t(obj['end']) or abs((t(obj['end'])-live[-1][1]).total_seconds())>7200:continue
   else:
    obj=dict(id=ident,cad=cad,region=x['region']['name'],desc=desc[:320],area=area,vri=v,current=next((z[2] for z in live if z[0]<=today),None),floor=min(z[2] for z in live),start=sch[0][0].strftime(fmt),end=live[-1][1].strftime(fmt),url='https://torgiopen.ru/api/lots/'+ident)
    info['active'].append(obj);seen[cad]=obj
   obj.update(apiid=ident,approx={'point':pt,'km':round(km,1),'city':city[0]},apiSteps=[[a.strftime('%d.%m.%Y'),p] for a,b,p in sch],apiNote='Торги.Открыто · по координатам агрегатора '+city[0]+' в '+str(round(km,1))+' км. В пределах бюджета с '+first[0].strftime(fmt)+' до '+first[1].strftime(fmt)+' МСК за '+str(first[2])+' ₽. Проверить статус на ЭТП.',apiLinks=x['refs'],origin=x['primarySourceUrl'])
 info['rawApi']=len(ids);info['apiTotal']=total
 return info
