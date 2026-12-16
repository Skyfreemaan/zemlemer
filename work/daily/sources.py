from verify import *
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
def href(x):
 if not isinstance(x,str):return ''
 u=urlsplit(x)
 return x if u.scheme=='https' and u.hostname and not u.username else ''
def reason(e):
 if isinstance(e,requests.HTTPError):return 'HTTP '+str(e.response.status_code)
 if isinstance(e,requests.Timeout):return 'истекло время ожидания'
 if isinstance(e,requests.ConnectionError):return 'нет соединения'
 return 'не подтверждён формат ответа'
def rows(data):
 if isinstance(data,list):return data
 if isinstance(data,dict):
  for key in ('items','data','lots','results','torgi','Torgi','Torg','Rows','Trades','result'):
   if key in data:
    v=rows(data[key])
    if v is not None:return v
  if 'TorgiName' in data:return [data]
 return None
def normalized(item,service):
 if not isinstance(item,dict):return
 ident=item.get('id') or item.get('Number') or item.get('lotId')
 title=item.get('title') or item.get('TorgiName') or item.get('name')
 if ident is None or not title:return
 text=' '.join(str(item.get(k) or '') for k in ('cadastralNumber','cadNumber','cad_number','cadastral_number','title','TorgiName','name','description','address'))
 nums=set(re.findall(r'\d{2}:\d{2}:\d{5,8}:\d{1,10}',text))
 if service=='TenderGuru' and 'земел' not in text.lower():return
 links=[href(item.get(k)) for k in ('sourceUrl','source_url','url','TorgiLink','TorgInnerLink','lotUrl')]
 if service=='Торги.Открыто':links.append('https://torgiopen.ru/api/lots/'+quote(str(ident),safe=''))
 return {'source':service,'id':str(ident),'cad':next(iter(nums)) if len(nums)==1 else '', 'title':str(title)[:180],'url':next((l for l in links if l),''),'etp':str(item.get('ETP') or item.get('platform') or '')[:65]}
def fetchFeed(service):
 label='open' if service=='Торги.Открыто' else 'guru'
 file=root/(label+'.feed')
 if file.exists() and json.loads(file.read_text()).get('complete'):return
 out={'source':service,'pages':0,'records':[],'complete':False}
 try:
  url='https://torgiopen.ru/api/lots' if label=='open' else 'https://www.tenderguru.ru/api2.3/export/torgi'
  params={'category':'land','channel':'bankruptcy','form':'public_offer','pageSize':100} if label=='open' else {'kwords':'земельный участок','actual':1,'dtype':'json'}
  seen=set()
  with requests.Session() as http:
   page=0
   while True:
    page+=1
    resp=http.get(url,params={**params,'page':page},timeout=(9,32))
    resp.raise_for_status()
    data=resp.json()
    if isinstance(data,dict) and (data.get('error') or data.get('success')==False):raise ValueError('error')
    batch=rows(data)
    if batch is None:raise ValueError()
    if not batch:out['complete']=True;break
    before=len(seen)
    for item in batch:
     ident=item.get('id') or item.get('Number') or item.get('lotId') or item.get('TorgInnerLink')
     if ident is None:raise ValueError()
     if str(ident) in seen:continue
     seen.add(str(ident));v=normalized(item,service)
     if v:out['records'].append(v)
    if len(seen)==before:out['error']='повтор страницы';break
    out['pages']=page
    if isinstance(data,dict) and str(data.get('total','')).isdigit() and len(seen)>=int(data['total']):out['complete']=True;break
    save(file,out);time.sleep(1.3)
 except Exception as e:out['error']=reason(e)
 save(file,out)
 print(service,out['pages'],len(out['records']),out.get('error',''),flush=True)
if __name__=='__main__':fetchFeed('TenderGuru')
