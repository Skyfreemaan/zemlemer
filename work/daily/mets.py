from public_api import *
from urllib.parse import urlparse
out=root/'mets'
out.mkdir(exist_ok=True)
def parse_lot(raw,url,cad):
 # One procedure page can contain unrelated lots with separate counters and schedules.
 trade,number=url.rstrip('/').split('/')[-1].split('-')
 doc=soup(raw,'html.parser')
 cards=doc.select('.generalview-container[data-lotnumber="'+number+'"]')
 if len(cards)!=1:return None
 card=cards[0]
 header=' '.join(text(card.select_one('.lot-container')).split())
 if not re.search(r'(?<!\d)'+trade+'-МЭТС-'+number+r'(?!\d)',header):return None
 if {text(n) for n in card.select('.kn_span, .kadNumBold') if text(n)}!={cad}:return None
 counter=card.select('.lot-bid-couner')
 match=re.fullmatch(r'Количество заявок:\s*(\d+)',text(counter[0])) if len(counter)==1 else None
 status='проверить'
 if 'Продано!' in header:status='продано'
 elif 'Торги завершены' in header:status='завершено'
 elif 'Торги в стадии приема заявок' in header:status='приём заявок'
 elif 'Объявленные торги' in header:status='объявлено'
 item=dict(cad=cad,url=url,status=status,count=match[1] if match else None,stamp=dt.datetime.now(today.tzinfo).strftime('%d.%m.%Y %H:%M'))
 if re.search('Запрещение регистрации|арест на имущество',text(card),re.I):
  item['risk']='В карточке МЭТС упомянут запрет регистрации или арест. Нужна проверка снятия по ЕГРН.'
 periods=[]
 def amount(s):return float(''.join(s.split()).replace(',','.'))
 for row in card.select('tr.price__tables'):
  cells=[text(n) for n in row.select('td')]
  if len(cells)!=5 or cells[0]!=str(len(periods)+1):return item
  start,end=cells[1][:16],cells[2][:16]
  if not t(start) or not t(end) or t(end)<=t(start) or periods and t(start)<t(periods[-1][1]):return item
  try:price,deposit=map(amount,cells[3:5])
  except ValueError:return item
  if not (0<price<math.inf and 0<=deposit<=price):return item
  periods.append([start,end,price,deposit])
 if periods and status=='объявлено' and today<t(periods[0][0]) and 'Начало приема заявок: '+periods[0][0] in header:
  item['periods']=periods
 if periods and status=='приём заявок':
  active=[p for p in periods if t(p[0])<=today<t(p[1])]
  if len(active)==1 and 'Окончание приема заявок на периоде: '+active[0][1] in header:
   item['periods']=periods
 return item
def check():
 b=merge(lots())['active'];b.sort(key=lambda a:t(a.get('end')) or today)
 b=etp_targets(b)
 b.insert(0,dict(cad='74:19:1501005:1296',origin='https://m-ets.ru/249916-1'))
 seen=set()
 for a in b:
  url=a.get('origin') or ''
  if not re.fullmatch('https://m-ets.ru/[0-9]+-[0-9]+/?',url):continue
  url=url.rstrip('/')
  if (url,a['cad']) in seen:continue
  seen.add((url,a['cad']))
  f=out/(url.split('/')[-1]+'.out')
  if f.exists() and json.loads(f.read_text()).get('stamp') and time.time()-f.stat().st_mtime<3600:continue
  try:
   res=s.get(url,timeout=(8,15));res.raise_for_status()
   item=parse_lot(res.content,url,a['cad'])
   if item:
    save(f,item);print(url,item['status'],item['count'],flush=True)
   time.sleep(.8)
  except Exception as e:save(out/'error.info',dict(why=type(e).__name__));break
if __name__=='__main__':check()
