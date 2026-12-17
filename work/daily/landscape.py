"""Предварительная проверка местности, без подмены границ ЕГРН."""
import sys,math,time,json,struct,zlib,threading,os,re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import requests
import datetime as dt
from overpass import Backup
home=Path(__file__).resolve().parent
cache=home.parent/'loc'/'tiles'
cache.mkdir(exist_ok=True,parents=True)
sys.path.insert(0,str(home.parent/'loc'/'deps'))
if __name__=='__main__':
 import mapbox_vector_tile as mvt
 from shapely.geometry import shape,Point
 from shapely.affinity import affine_transform
 import numpy as np
from public_api import merge,lots,root,save
from verify import cities,dist
local=threading.local()
unavailable=threading.Event()
locks=[threading.Lock() for _ in range(91)]
def cached(key,url,byte_range=None,ttl=31*86400):
 path=cache/key
 with locks[hash(key)%len(locks)]:
  if path.exists() and time.time()-path.stat().st_mtime<ttl:return path.read_bytes()
  if url.startswith('https://tiles.openfreemap.org/') and unavailable.is_set():raise ValueError('unavailable')
  if not hasattr(local,'http'):local.http=requests.Session()
  h={'User-Agent':'Zemlemer/1.0 land comparison'}
  if byte_range:h.update(Range='bytes=%s-%s'%byte_range)
  r=local.http.get(url,headers=h,timeout=(7,16),stream=True)
  with r:
   if byte_range and (r.status_code!=206 or not r.headers.get('Content-Range','').startswith('bytes %s-%s/'%byte_range)):raise ValueError('range')
   if r.status_code in (403,429) and url.startswith('https://tiles.openfreemap.org/'):unavailable.set()
   r.raise_for_status()
   data=r.content
  if data:
   tmp=path.with_suffix('.tmp'+str(os.getpid()));tmp.write_bytes(data);tmp.replace(path)
  return data
def esa(lat,lon):
 south=3*math.floor(lat/3);west=3*math.floor(lon/3)
 name='N%02d%s%03d'%(south,'W' if west<0 else 'E',abs(west))
 url=f'https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{name}_Map.tif'
 d=cached(name+'head',url,(0,24575))
 if d[:4]!=b'II*\0':raise ValueError('tiff')
 pos=struct.unpack_from('<I',d,4)[0]
 tags={}
 for i in range(struct.unpack_from('<H',d,pos)[0]):
  key,typ,num,value=struct.unpack_from('<HHII',d,pos+2+12*i);tags[key]=value
 assert all(tags.get(k)==v for k,v in [(256,36000),(257,36000),(259,8),(322,1024),(323,1024),(317,1)])
 x=(lon-west)*12000;y=(south+3-lat)*12000
 def value(tag,n):return struct.unpack_from('<I',d,tags[tag]+4*n)[0]
 a=9.2766*math.cos(math.radians(lat));b=9.2766
 stats=[[] for _ in range(3)]
 for iy in range(int((y-28)//1024),int((y+28)//1024)+1):
  for ix in range(int((x-250/a)//1024),int((x+250/a)//1024)+1):
   if not (0<=iy<36 and 0<=ix<36):continue
   j=iy*36+ix;start=value(324,j);size=value(325,j)
   if not size:continue
   z=np.frombuffer(zlib.decompress(cached(name+'_'+str(j),url,(start,start+size-1))),dtype=np.uint8).reshape((1024,1024))
   u=ix*1024+np.arange(1024)+.5-x;v=iy*1024+np.arange(1024)+.5-y
   inside=(np.abs(u*a)<=250);across=(np.abs(v*b)<=250)
   r2=(u[inside]*a)**2+(v[across,None]*b)**2
   data=z[across][:,inside]
   for bucket,r in zip(stats,[50,100,250]):bucket.extend(data[(r2<=r*r)&(data>0)].tolist())
 if any(len(z)<.91*math.pi*r*r/a/b for z,r in zip(stats,[50,100,250])):raise ValueError('missing-pixels')
 return {label:round(100*stats[i].count(code)/len(stats[i]),1) for label,i,code in [('trees',0,10),('wet',0,90),('water',0,80),('forest',1,10),('built',2,50)]}
def vectors(lat,lon):
 if unavailable.is_set():raise ValueError("unavailable")
 url=json.loads(cached('ofm.json','https://tiles.openfreemap.org/planet',ttl=86400))['tiles'][0]
 if not url.startswith('https://tiles.openfreemap.org/planet/'):raise ValueError('tile source')
 n=2**14;u=(lon+180)/360*n;v=(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
 scale=40075016.686*math.cos(math.radians(lat))/n
 ctr=Point(0,0);distances={};houses=[];zones=[]
 for ix in range(math.floor(u-320/scale),math.floor(u+320/scale)+1):
  for iy in range(math.floor(v-320/scale),math.floor(v+320/scale)+1):
   key=f'ofm_{ix}_{iy}.pbf'
   raw=cached(key,url.format(z=14,x=ix,y=iy),ttl=14*86400)
   if not raw: raise ValueError('no data')
   data=mvt.decode(raw,default_options={'y_coord_down':True})
   for layer in ['transportation','landcover','landuse','building','water','poi','waterway']:
    d=data.get(layer)
    if not d:continue
    k=scale/d['extent'];ox=(ix-u)*scale;oy=(iy-v)*scale
    for ft in d['features']:
     p=ft['properties'];c=p.get('class');sub=p.get('subclass')
     if layer=='transportation':
      if c in ['minor','service','unclassified','residential','living_street','tertiary','secondary','primary'] and p.get('access') not in ('no','private') and not p.get('tunnel'):tag='road'
      elif c=='track':tag='track'
      elif c in ['motorway','trunk','rail','transit']:tag='noisy'
      else:continue
     elif layer=='building':tag='buildings'
     elif layer=='landcover' and c in ['wood','wetland']:tag=c
     elif layer=='landuse' and c in ['residential','industrial','cemetery','landfill','quarry']:tag=c
     elif layer=='water' or layer=='waterway' and c in ['river','canal']:tag='waterbody'
     elif layer=='poi' and c in ['shop','grocery','supermarket','bus','bus_stop','school','pharmacy','convenience','kindergarten']:tag='amenities'
     else:continue
     g=shape(ft['geometry'])
     if g.is_empty:continue
     x,y,w,h=g.bounds
     if x*k+ox>320 or w*k+ox< -320 or y*k+oy>320 or h*k+oy< -320:continue
     z=affine_transform(g,[k,0,0,k,ox,oy])
     dist=ctr.distance(z)
     if dist>320:continue
     if tag=='buildings':
      for part in getattr(z,'geoms',[z]):
       if 18<=part.area<=650 and part.centroid.distance(ctr)<=250:houses.append(part.centroid)
     if tag=='road' and p.get('surface')=='paved':distances['paved']=min(round(dist),distances.get('paved',999))
     distances[tag]=min(round(dist),distances.get(tag,999))
 h=set((round(g.x/5),round(g.y/5)) for g in houses)
 return dict(distances,structures=len(h),nearby=sum((x*x+y*y)<=20**2 for x,y in h),edition=url.split('/')[4][:8])
def locate_by_cad(rows):
 # Cross-match only identical cadastres. Never borrow prices or deadlines from another auction.
 needed={a['cad'] for a in rows if a.get('vri') and not a.get('approx')}
 found={}
 for path in sorted(root.glob('land*.api')):
  for x in json.loads(path.read_text())['items']:
   c=x.get('cadastralNumber')
   if c not in needed or not x.get('lat') or not x.get('lng'):continue
   if len(set(re.findall(r'\d{2}:\d{2}:\d{5,8}:\d+',x['description'] or '')))>1:continue
   found.setdefault(c,set()).add((x['lat'],x['lng']))
 for a in rows:
  matches=found.get(a['cad'],set())
  if not a.get('approx') and len(matches)==1:
   pt=list(next(iter(matches)));city=min(cities,key=lambda c:dist(pt,c))
   a['approx']=dict(city=city[0],km=round(dist(pt,city),1),point=pt)
   a['cadMatchOnly']=True
 return rows
def run():
 a=locate_by_cad(merge(lots())['active'])
 points={x['cad']:x['approx']['point'] for x in a if x.get('approx') and x['approx']['km']<=50}
 verified=json.loads((home/'nspd_checks.json').read_text())
 points.update({k:v['point'] for k,v in verified.items() if v.get('point') and k in {row['cad'] for row in a}})
 confirmed=set()
 for row in a:
  file=root/'nspd'/(row['id']+'.out')
  if file.exists():
   geo=json.loads(file.read_text())
   if geo.get('cad')==row['cad'] and geo.get('point'):
    points.pop(row['cad'],None)
    if geo.get('km',999)<=50:
     points[row['cad']]=geo['point']
     confirmed.add(row['cad'])
 folder=home/'landscape';folder.mkdir(exist_ok=True)
 day=dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).date()
 def worker(row):
  cad,pt=row
  file=folder/(cad.replace(':','_')+'.json')
  old=json.loads(file.read_text()) if file.exists() else {}
  try:age=(day-dt.date.fromisoformat(old.get('at',''))).days
  except (TypeError,ValueError):age=999
  if old.get('pt')!=pt or not 0<=age<=14:old={}
  if old and age<7 and old.get('osm') and old.get('esa') and not old.get('osmError') and not old.get('esaError'):return
  out={'pt':pt}
  for k,fn in [('osm',vectors),('esa',esa)]:
   try:out[k]=fn(*pt)
   except Exception as e:
    if k=='osm' and isinstance(e,requests.HTTPError) and e.response.status_code in (403,429):unavailable.set()
    out[k+'Error']=type(e).__name__
  return cad,file,out,old
 priority=sorted(points.items(),key=lambda x:(x[0] not in confirmed,x[0] not in verified))
 backup=Backup(cache)
 with ThreadPoolExecutor(max_workers=4) as ex:
  for item in ex.map(worker,priority):
   if not item:continue
   cad,file,out,old=item
   if 'osmError' in out:
    try:
     out['osm']=backup.lookup(*out['pt'])
     out.pop('osmError')
    except Exception:pass
   if 'osmError' in out or 'esaError' in out:
    # Preserve the original date and observations after a failed refresh.
    if old:
     out['at']=old['at']
     for layer in ('osm','esa'):
      if layer not in out and layer in old:out[layer]=old[layer]
   else:
    out['at']=day.isoformat()
    if out['osm'].get('source')=='VK Maps Overpass':out['at']=min(out['at'],out['osm']['edition'])
   save(file,out)
   print(cad,out.get('osm',{}).get('road'),out.get('osm',{}).get('structures'),out.get('esa',{}).get('trees'),out.get('osmError',''),out.get('esaError',''),flush=True)
if __name__=='__main__':run()
