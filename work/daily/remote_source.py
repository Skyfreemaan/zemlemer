"""Read only today's verified parcel fields from an explicitly configured project."""
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
from urllib.request import urlopen
from geo_source import CAD, ZONE, km
import math

CONFIG = Path(__file__).with_name('remote-source.json')


def location(cfg):
    name = cfg['project']
    branch = cfg['branch']
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,60}/[a-zA-Z0-9_-]{1,80}',name) or not re.fullmatch('[a-zA-Z0-9_-]{1,40}',branch):
        raise ValueError('invalid project')
    if cfg['provider']=='gitverse':
        return 'https://gitverse.ru/api/repos/'+name+'/raw/branch/'+branch+'/nspd.json'
    if cfg['provider']=='sourcecraft':
        ref='refs/heads/'+branch
        output=subprocess.check_output(['git','-c','credential.helper=','ls-remote','--exit-code',
            'https://git.sourcecraft.dev/'+name+'.git',ref],timeout=20,text=True)
        sha, returned = output.strip().split()
        if not re.fullmatch('[0-9a-f]{40}',sha) or returned!=ref:raise ValueError('bad revision')
        return 'https://raw.sourcecraft.tech/raw/'+name+'/'+sha+'/nspd.json'
    raise ValueError('unknown provider')


def validate(payload, allowed, cities, today):
    if payload['day']!=today or len(payload['items'])>50 or not 0<=len(payload['items'])<=payload['attempted']<=50:
        raise ValueError('invalid batch')
    clean={}
    for cad,item in payload['items'].items():
        if cad not in allowed or not re.fullmatch(CAD,cad) or item['cad']!=cad or item['day']!=today:continue
        point=item['point']
        if not isinstance(point,list) or len(point)!=2 or not all(type(v) in (float,int) for v in point):continue
        if not 38<point[0]<85 or not 15<=abs(point[1])<=180:continue
        city=min(cities,key=lambda c:km(point,c[1:]))
        kind=item.get('kind')
        area=item.get('area')
        if type(area) not in (float,int) or not math.isfinite(area) or not 0<=area<10**11:continue
        if kind not in (None,'ИЖС','СНТ','ЛПХ'):continue
        clean[cad]=dict(cad=cad,day=today,point=point,km=round(km(point,city[1:]),1),
                        city=city[0],area=area,kind=kind,boundary=item.get('boundary') is True and area>0)
    return clean


def load(allowed, cities, status=None):
    cfg=json.loads(CONFIG.read_text())
    if not cfg.get('provider'):return {}
    url=location(cfg)
    with urlopen(url,timeout=18) as response:
        if response.geturl()!=url:raise ValueError('unexpected redirect')
        raw=response.read(70001)
        if len(raw)>70000:raise ValueError('large batch')
    payload=json.loads(raw)
    day=dt.datetime.now(ZONE).date().isoformat()
    result=validate(payload,allowed,cities,day)
    if status is not None:
        error=payload.get('error')
        code=error if type(error) is str and re.fullmatch('HTTP_[1-5][0-9]{2}|TIMEOUT|TLS|NETWORK|INVALID_RESPONSE|',error) else 'UNKNOWN'
        status.update(day=day,attempted=int(payload['attempted']),error=code,found=len(result),
                      contours=sum(1 for r in result.values() if r['boundary']))
    return result
