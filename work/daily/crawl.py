import requests, json, re, time, sys, os, datetime as dt
from pathlib import Path
from bs4 import BeautifulSoup as soup
from urllib.parse import urlencode
from math import ceil
os.chdir(Path(__file__).parent)
base='https://www.probankrot.ru/search?'+urlencode({'cat[38994]':38994,'field_lot_vid_torgov[108]':108,'status_torgov[112]':112,'status_torgov[113]':113})
day=dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).date().isoformat()
root=Path('cache')/day
root.mkdir(exist_ok=True,parents=True)
s=requests.Session()
def text(el):
 return ' '.join(el.stripped_strings) if el else ''
def price(el):
 m=re.search(r'([\d\s\u00a0]+(?:,\d+)?)\s*руб',text(el))
 return float(''.join(m[1].split()).replace(',','.')) if m else None
def page(html):
 doc=soup(html,'html.parser')
 m=re.search(r'Показаны с\s+(\d+)\s+по\s+(\d+)\s+\(Всего:\s*(\d+)',text(doc))
 if not m: raise ValueError('Карточки недоступны или формат изменился')
 rows=[]
 for c in doc.select('.lot_card'):
  if 'Публичное предложение' not in text(c.select_one('.s_vid_lota')): raise ValueError('Фильтр торгов не подтверждён')
  desc=' '.join(text(c.select_one('.nomer_lota').parent.select_one('p')).split())
  desc=re.split(r'С имуществом можно|[Тт]елефон|[Дд]ля ознакомления|[Оо]знакомление|[Пп]орядок ознакомления|[Кк]онтактн|[Пп]о вопросам',desc)[0]
  desc=re.sub(r'(?<!\d)(?:\+?7|8)[\s(-]*\d{3}[\s)-]*\d{3}[- ]?\d\d[- ]?\d\d|\S+@\S+','',desc)
  cad=list(dict.fromkeys(re.findall(r'\d{2}:\d{2}:\d{5,8}:\d{1,10}',desc)))
  area=re.search(r'(\d[\d ]*(?:[.,]\d+)?)\s*(?:(?:\+-?/?-?|±|/-)\s*[\d .,]+\s*)?(?:кв[.,]?\s*м|м²|м2)',desc,re.I)
  vri=next((t for t,r in [('ЛПХ','личн[а-я]+ подсобн|лпх'),('ИЖС','индивидуальн[а-я]+ жилищн|ижс'),('СНТ',r'садовод|снт|сдт|с/т|коллективный сад|садово-дачн')] if re.search(r,desc,re.I)),None)
  id=re.search(r'/node/(\d+)',c.select_one('.nomer_lota a')['href'])[1]
  floor=price(c.select_one('.s_min_price .s_prices_value'));current=price(c.select_one('.s_now_price .s_prices_value'))
  reason=next((why for why,test in [('цена',floor!=None and floor>150000),('без кадастра',not cad),('составной',len(cad)>1),('риск',re.search(r'аренд|долевая|доли|доля|долей|долевой|совместн|гараж|залог|квартир|ограничен[ио] в обороте|помещени[ея]|(?:жил[оы][йм]|садовы[йм]|дачны[йм]) дом|постройк|нежилое здание',desc,re.I)),('не участок',not re.search('земельн|участ[ок]|ижс|снт|лпх',desc,re.I))] if test),None)
  rows.append(dict(id=id,skip=reason) if reason else dict(id=id,cad=cad[0],desc=desc[:390],region=text(c.select_one('.s_debtor')).replace('Регион:','').strip(),area=float(area[1].replace(' ','').replace(',','.')) if area else None,vri=vri,floor=floor,current=current,start=text(c.select_one('.date-display-start')),end=text(c.select_one('.date-display-end')),url='https://www.probankrot.ru/node/'+id))
 if len(rows)!=int(m[2])-int(m[1])+1:raise ValueError('Неполные данные')
 return dict(first=int(m[1]),total=int(m[3]),rows=rows)
def save(f,v):
 t=f.with_suffix('.tmp');t.write_text(json.dumps(v,ensure_ascii=False));t.replace(f)
from concurrent.futures import ThreadPoolExecutor
import threading
pool=threading.local()
gate=threading.Lock()
def fetch(i,abort,deferred=None):
 f=root/(str(i)+'.json')
 if f.exists() and time.time()-f.stat().st_mtime<20*3600:return json.loads(f.read_text())
 if not hasattr(pool,'s'):pool.s=requests.Session()
 # The first page is needed to size the queue. Other missing pages can wait.
 delays=(6,20,45) if i==0 else (6,)
 for attempt in range(len(delays)+1):
  try:
   with gate:
    if abort.is_set():return
    time.sleep(.95)
   res=pool.s.get(base+('&page='+str(i) if i else ''),timeout=(18,55))
   res.raise_for_status()
   d=page(res.content.decode())
   if d['first']!=20*i+1:raise ValueError('Повтор страницы')
   save(f,d);return d
  except Exception as e:
   status=e.response.status_code if isinstance(e,requests.HTTPError) and e.response is not None else 0
   transient=(isinstance(e,(requests.ConnectionError,requests.Timeout,requests.exceptions.ChunkedEncodingError))
              and not isinstance(e,requests.exceptions.SSLError)) or status in (500,502,503,504)
   reason='HTTP '+str(status) if status else type(e).__name__
   if transient and attempt<len(delays):
    if abort.wait(delays[attempt]):return
    continue
   with gate:
    if not abort.is_set():
     if transient and deferred is not None and len(deferred)<6:
      deferred.append(i)
      return
     save(root/'error.info',dict(page=i+1,error=reason))
     abort.set()
   return
def crawl():
 abort=threading.Event()
 deferred=[]
 first=fetch(0,abort)
 if not first:return False
 with ThreadPoolExecutor(max_workers=3) as ex:
  for result in ex.map(lambda i:fetch(i,abort,deferred),range(1,ceil(first['total']/20))):
   if abort.is_set():return False
 # Never retry access denials, rate limits, certificate or parsing errors.
 if deferred:
  time.sleep(20)
  for i in sorted(deferred):
   if not fetch(i,abort):return False
  save(root/'recovered.info',dict(pages=sorted(i+1 for i in deferred)))
 (root/'error.info').unlink(missing_ok=True)
 return True
if __name__=='__main__':sys.exit(0 if crawl() else 1)
