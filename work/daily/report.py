from sources import *
from public_api import merge, linked_lots
from liquidity import context, observations
from landscape import locate_by_cad
from statistics import median
from collections import defaultdict
import os
import subprocess
import sys
def read(path,default):
 return json.loads(path.read_text()) if path.exists() else default
def report():
 d=merge(lots())
 checks=[read(f,{}) for f in (root/'mets').glob('*.out')]
 mets={r['url']:r for r in checks if r.get('stamp')}
 cdt={r["url"]:r for f in (root/'cdt').glob('*.out') for r in [read(f,{})]}
 bindings=linked_lots()
 for a in d['active']:
  verified_url=bindings.get(a['id'],{})
  if a['cad']==verified_url.get('cad') and href(verified_url.get('etp')):
   a['proofEtp']=verified_url['etp']
 sold={x['cad']:x for x in checks if x.get('status') in ['продано','завершено']}
 d['active']=[a for a in d['active'] if a['cad'] not in sold or a.get('origin') and a.get('origin')!=sold[a['cad']]['url']]
 d['excluded']['завершено на МЭТС']=len(sold)
 ended={u for u,c in cdt.items() if c['status']=='завершено'}
 d['active']=[a for a in d['active'] if not any(url in ended and cdt[url]['cad']==a['cad'] for url in (a.get('origin'),a.get('proofEtp')))]
 d['excluded']['завершено на ЦДТ']=len(ended)
 locate_by_cad(d['active'])
 flags=read(here/'flags.json',{})
 verified=read(root/'review.json',{})
 d.update(at=dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).strftime('%d.%m.%Y %H:%M'),error=read(root/'error.info',{}),adapters=[],newApi=[])
 cross=defaultdict(list)
 for source,name in [('open','Торги.Открыто'),('guru','TenderGuru')]:
  feed=read(root/(source+'.feed'),{'source':name,'error':'нет результата'})
  records=feed.pop('records',[])
  feed['n']=len(records);d['adapters'].append(feed)
  for r in records:
   if r['cad'] in sold or any(cdt[url]['cad']==r['cad'] for url in ended):continue
   if r['cad']:cross[r['cad']].append(r)
   else:d['newApi'].append(r)
 for route,name in [('nspd','НСПД'),('avito','Авито'),('plan','Графики Probankrot')]:
  path=root/route
  d['adapters'].append({'source':name,'n':sum(bool(read(f,None)) for f in path.glob('*.out')),'error':read(path/'error.info',{}).get('why','')})
 prev=sorted(x for x in root.parent.glob('*/index.snapshot') if x.parent.name<day)
 old=read(prev[-1],{}) if prev else {}
 idx={};num=0;marked=set()
 for a in d['active']:
  ident=a['id'];cad=a['cad'];v=verified.get(ident,{})
  if v.get('cad')!=cad:v={}
  a.update(flags.get(cad,{}));a['links']=cross.get(cad,[]);marked.add(cad)
  if v.get('risk'):a['risk']=v['risk']
  if href(v.get('etp')):a['proofEtp']=v['etp']
  if href(v.get('fed')):a['fed']=v['fed']
  a['links']+=[dict(source=name,url=url) for name,url in v.get('sources',{}).items() if href(url)]
  a['marketUrl']=marketUrl(a)[1]
  a['offers']=read(root/'avito'/(ident+'.out'),[])
  a['stage']=a.get('apiSteps') or read(root/'plan'/(ident+'.out'),[])
  a['geo']=g=read(root/'nspd'/(ident+'.out'),{}) or v.get('geo',{})
  a['vri']=a['vri'] or g.get('kind')
  a['note']=a.get('apiNote','')+' '+v.get('note','')
  if v.get('conflict'):
   a.update(note=v.get('note',''),stage=[],floor=None,current=None)
  if a.get('apiid'):
   a['links']=[{'url':href(u),'source':k} for k,u in a['apiLinks'].items() if href(u)]+[{'url':href(a['origin']),'source':'Первоисточник'}]+a['links']
  other=v.get('counter',{})
  if a.get('proofEtp') and other.get('url')==a['proofEtp'] and t(other.get('stamp')) and t(other['stamp']).date()==today.date() and str(other.get('count','')).isdigit():
   a['otherEtp']=other
  source=a.get('proofEtp') or a.get('origin')
  direct=cdt.get(source) or mets.get(source)
  steps=[]
  if direct and direct['cad']==cad:
   key='cdt' if source in cdt else 'mets'
   a[key]=direct
   if direct.get('risk') and not a.get('risk'):a['risk']=direct['risk']
   periods=direct.get('periods') or []
   if periods and direct['status'] in ['приём заявок','объявлено']:
    steps=[(p[0][:16],p[1][:16],float(str(p[2]).replace(' ','').replace(',','.'))) for p in periods]
    if all(t(start) and t(end) and t(start)<t(end) for start,end,price in steps):
     a['stage']=[[start[:10],price] for start,end,price in steps]
     a['end']=steps[-1][1]
     a['floor']=min(price for start,end,price in steps)
     a['current']=next((price for start,end,price in steps if t(start)<=today<t(end)),None)
     a['note']=v.get('note','')
  a['changed']=''
  if old and ident not in old:a['changed']='новый'
  elif old and old[ident]!=a['current']:
   if None in (old[ident],a['current']) or abs(old[ident]-a['current'])<1:a['changed']='данные о цене уточнены'
   else:a['changed']='цена снизилась' if old[ident]>a['current'] else 'цена выросла'
  idx[ident]=a['current']
  blockers=[]
  if not a.get('risk') and re.search(r'ипотек|запрещени|запрет |ограничени[яе] прав|обременен|обременён|долев|доля|аренд',a['desc'],re.I):a['risk']='Проверить сведения о правах и ограничениях'
  if a.get('risk'):blockers.append(a['risk'])
  if not g or not g.get('boundary') or not g.get('point'):blockers.append('нет подтверждённых границ')
  manual=observations.get(cad,{})
  if manual and not 0<=(today.date()-dt.date.fromisoformat(manual['date'])).days<=30:manual={}
  kind=g.get('kind') or manual.get('type')
  area=g.get('area') or manual.get('area')
  if not kind or a['vri']!=kind:blockers.append('ВРИ не сверен')
  if not a['area'] or not area or abs(area/a['area']-1)>.02:blockers.append('площадь не подтверждена одновременно по торгам и кадастру')
  if g.get('km',0)>50:blockers.append('далее 50 км')
  city=g.get('city')
  if not city and manual.get('point'):
   nearest=min(cities,key=lambda c:dist(manual['point'],c))
   if nearest[0]==v.get('city') and dist(manual['point'],nearest)<=50:city=nearest[0]
  if not city or not v.get('population',0)>200000 or not href(v.get('populationUrl')):blockers.append('город не подтверждён')
  if not (v.get('rights') and v.get('access') and href(v.get('rightsUrl'))):blockers.append('проверить права, зоны и проезд')
  comps=[];seen=set()
  for c in v.get('comps',[]):
   k=href(c.get('url')).split('?')[0].rstrip('/')
   try:age=(today.date()-dt.date.fromisoformat(c['date'])).days
   except Exception:continue
   if k and k not in seen and c.get('comparable') and a['area'] and .65<=c.get('area',0)/a['area']<=1.35 and c.get('price',0)>0 and 0<=age<=90:
    seen.add(k);comps.append(c)
  a['comps']=comps
  if len(comps)<3:blockers.append('меньше трёх проверенных аналогов')
  else:
   market=round(median([c['price']/c['area'] for c in comps])*a['area'])
   a['market']=market;a['exit']=int(.85*market);a['caps']={str(m):max(0,min(150000,int(a['exit']/m-20000))) for m in (1.5,2,3)}
  cap=a.get('caps',{}).get('2',150000)
  confirmed=t(v.get('checked'))
  etp=v.get('steps',[])
  usable=[st for st in etp if t(st.get('from')) and t(st.get('until')) and t(st.get('from'))<t(st.get('until')) and t(st['until'])>today and 0<st.get('price',0)<=cap]
  usable.sort(key=lambda x:t(x['from']))
  if not(confirmed and 0<=(today-confirmed).total_seconds()<=3600 and href(v.get('etp')) and href(v.get('fed')) and v.get('open') and usable and usable[0].get('deposit') is not None and usable[0].get('depositDue')):blockers.append('нет свежей сверки ЭТП, ЕФРСБ и задатка')
  else:
   a['terms']=usable[0];a['proofEtp']=v['etp'];a['fed']=v['fed']
  a['stageFit']=next(([date,val] for i,(date,val) in enumerate(a['stage']) if 0<val<=cap and (i+1==len(a['stage']) or t(a['stage'][i+1][0]+' 00:00')>today)),None)
  if steps and all(t(start) and t(end) and t(start)<t(end) for start,end,price in steps):
   a['stageFit']=next(([start,price] for start,end,price in steps if t(end) and t(end)>today and 0<price<=cap),None)
  place=a['place']=context(a)
  if place['rank']>=2:blockers.append('Локация не прошла отбор')
  if place['group']=='Отсев':a['risk']=a.get('risk') or place['reasons'][0]
  a['blocks']=blockers
  a['state']='Риск' if a.get('risk') or g.get('km',0)>50 else 'Уточнить ВРИ' if not a['vri'] else 'Проверить' if blockers else 'К рассмотрению'
  if not blockers:num+=1
 for cad,links in cross.items():
  if cad not in marked and cad not in sold:d['newApi'].extend(links)
 d['ready']=num;d['active'].sort(key=lambda a:(a.get('cdt',{}).get('status')!='приём заявок',not bool(a.get('apiid')),t(a['end']) or today+dt.timedelta(days=3650)))
 d['active'].sort(key=lambda a:['К рассмотрению','Проверить','Риск','Уточнить ВРИ'].index(a['state']))
 d['active'].sort(key=lambda a:(a['state']!='К рассмотрению',a['place']['rank'],t(a['end']) or today+dt.timedelta(days=3650)))
 if idx:save(root/'index.snapshot',idx)
 save(root/'result.data',d)
 return d
if __name__=='__main__':report()
