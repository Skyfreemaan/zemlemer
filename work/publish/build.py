"""Public, allowlisted snapshot. Never copy a working directory into Pages."""
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import evidence

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT / 'work/daily/cache'
OUT = ROOT / 'outputs/github-pages'
FILES = ('index.html', 'revision.json', '.nojekyll')
TYUMEN = dt.timezone(dt.timedelta(hours=5))
REGIONS = set((HERE/'regions.txt').read_text().splitlines())
CITIES = {s.split()[0].replace('_', ' ') for s in (ROOT/'work/src/cities.js').read_text().split(chr(96))[1].splitlines() if s.strip()}
UUID = r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
ETP = {
    'ЦДТ': r'https://torgi\.cdtrf\.ru/trades/[0-9]+',
    'МЭТС': r'https://m-ets\.ru/[0-9]+-[0-9]+',
    'СистемаТорг': r'https://sistematorg\.com/trade_view\.php\?trade_nid=[0-9]+',
}
FED = r'https://(?:fedresurs\.ru/biddings/'+UUID+r'|old\.bankrot\.fedresurs\.ru/MessageWindow\.aspx\?ID=[0-9a-fA-F]{32})'
REASONS = {
    'Автодорога не отмечена': 'На карте нет автодороги в радиусе 150 м',
    'В 250 м отмечено мало': 'Мало строений в пределах 250 м',
    'ВРИ отличается': 'Назначение расходится с объявлением',
    'Вблизи крупная': 'Рядом крупная дорога или железнодорожная линия',
    'Вне радиуса': 'Дальше 50 км от города',
    'Вода ближе': 'Водоём ближе 40 м, проверьте подтопление',
    'Вода или заболоченность': 'Вода или заболоченность в радиусе 50 м',
    'До дороги': 'До дороги больше 60 м',
    'Заметная доля': 'Много деревьев, нужен свежий снимок',
    'Мало признаков': 'Мало признаков освоения',
    'На спутниковом снимке Яндекс Карт у метки видны крыши': 'На снимке видны крыши, проверьте права на постройки',
    'На спутниковом снимке Яндекс Карт у метки заросшая': 'Участок зарос, подъезд на снимке не виден',
    'Недостаточно данных': 'Не хватает сведений о лоте',
    'Нет координат': 'Местоположение не подтверждено',
    'Нетипичный размер': 'Площадь вне диапазона 3–30 соток',
    'Плотный древесный': 'Плотный древесный покров в радиусе 50 м',
    'Площадь по НСПД': 'Площадь расходится с данными НСПД',
    'Приём заявок': 'Приём заявок не подтверждён',
    'Проверить ограничения': 'Проверьте ограничения по лоту',
    'Проверить точку': 'Сверьте координаты с НСПД',
    'Рядом промзона': 'Проверьте близость промзоны, карьера, свалки или кладбища',
    'Слои карты': 'Слои карты неполные',
    'Точка в лесном': 'Точка в лесном контуре OpenStreetMap',
    'Уточнённая площадь': 'Нет подтверждения площади',
    'Участок в лесу': 'Лесной участок, исключён из отбора',
    'Обновить сверку': 'Требуется повторная проверка в НСПД',
}
def today():
    return dt.datetime.now(TYUMEN).date().isoformat()

def match(pattern, value):
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else ''

def number(value):
    if type(value) in (float, int) and math.isfinite(value) and 0 <= value < 10**13:
        return value

def date(value):
    return match(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}(?: [0-9]{2}:[0-9]{2})?', value)

def step(value):
    if value and date(value[0]) and number(value[1]):
        return [value[0],value[1]]

def lot(a):
    p = a['place']
    cad = match(r'[0-9]{2}:[0-9]{2}:[0-9]{5,8}:[0-9]{1,10}', a['cad'])
    ident = match(r'[0-9]{1,12}|'+UUID, a['id'])
    if not cad or not ident:
        raise ValueError('Ошибка в номере участка или лота')
    status = a['state'] if a['state'] in ('К рассмотрению','Уточнить ВРИ','Риск','Проверить') else 'Проверить'
    rank = p.get('rank')
    if rank not in (0,1,2,3,5,6):
        rank = 6
    if cad == '72:19:0000000:455':
        status,rank = 'Риск',5
    region = a.get('region') if a.get('region') in REGIONS else 'Регион '+cad[:2]
    result = dict(id=ident, cad=cad, region=region, state=status, rank=rank,
        area=number(a['area']), price=number(a['current']), floor=number(a['floor']),
        kind=a.get('vri') if a.get('vri') in ('ИЖС','СНТ','ЛПХ') else '',
        change=a.get('changed') if a.get('changed') in ('новый','цена снизилась','цена выросла','данные о цене уточнены') else '',
        end=date(a.get('end')), city=p.get('city') if p.get('city') in CITIES else '',
        checked=match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',(p.get('checked') or {}).get('date')),
        asof=match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',p.get('asof')), verified=p.get('verified') is True, count=len(a.get('comps') or []),
        fit=step(a.get('stageFit')), stages=[s for v in a.get('stage',[]) if (s:=step(v))],
        warnings=list(dict.fromkeys(next((text for key,text in REASONS.items() if reason.startswith(key)),'Требуется дополнительная проверка') for reason in p.get('reasons',[]))))
    geo=a.get('geo') or {}
    if geo.get('cad')==cad and geo.get('point') and evidence.iso(geo.get('day')):
        result['nspd']={'day':geo['day'],'area':number(geo.get('area')),'boundary':geo.get('boundary') is True,
             'kind':geo.get('kind') if geo.get('kind') in ('СНТ','ИЖС','ЛПХ') else ''}
    where=evidence.locality(a.get('desc'))
    if where:result['locality']=where
    for key in ('km','road','trees','buildings'):
        result[key] = number(p.get(key))
    pt=p.get('pt')
    if pt and len(pt)==2 and all(type(v) in (float,int) for v in pt) and 35<pt[0]<86 and 10<abs(pt[1])<=180:
        result['point'] = [round(v,6) for v in pt]
    for link in (a.get('origin'), a.get('proofEtp'), a.get('fed')):
        if match(FED,link):
            result['fed']=link
        for name,pattern in ETP.items():
            if match(pattern,link):
                result.update(etp=link,platform=name)
    direct=a.get('cdt') or a.get('mets') or a.get('otherEtp') or {}
    if (result.get('etp') and direct.get('url')==result['etp'] and direct.get('cad',cad)==cad
            and date(direct.get('stamp')) and len(direct['stamp'])==16):
        result['stamp']=direct['stamp']
        result['status']=direct.get('status') if direct.get('status') in ('приём заявок','объявлено','завершено') else 'статус уточнить'
        if match(r'[0-9]{1,7}',str(direct.get('count'))):
            result['bids']=int(direct['count'])
    if result['count']>=3 and number(a.get('market')):
        result['market']=number(a['market'])
        result['cap']=number(a.get('caps',{}).get('2'))
    terms=a.get('terms') or {}
    if terms and result.get('etp') and result.get('fed'):
        result['terms']={k:date(terms.get(k)) for k in ('from','until','depositDue')}
        result['terms'].update({k:number(terms.get(k)) for k in ('price','deposit')})
    return {k:v for k,v in result.items() if v is not None and v!='' and v!=[]}

def export(d, expected_day):
    at=dt.datetime.strptime(d['at'],'%d.%m.%Y %H:%M').replace(tzinfo=TYUMEN)
    if d['day']!=expected_day or at.date().isoformat()!=expected_day:
        raise ValueError('Сводка не за день запуска')
    missing=d.get('missing',[])
    main_ok=d['read']==d['total']>0 and not d.get('error')
    api_ok=d['rawApi']==d['apiTotal']>0
    if not (d['active'] and (main_ok or api_ok) and
            (main_ok or ('Probankrot' in missing and d['read']==d['total']==0)) and
            (api_ok or ('Торги.Открыто' in missing and d['rawApi']==d['apiTotal']==0))):
        raise ValueError('Неполный обход Probankrot или Торги.Открыто. Обновление отменено.')
    rows=[lot(row) for row in d['active']]
    if len(set(r['id'] for r in rows))!=len(rows):
        raise ValueError('Лоты повторяются')
    unavailable=[name for name in ('TenderGuru','НСПД','Авито','Графики Probankrot','МЭТС','ЦДТ','карты окружения','прямые продажи')
                 if any(f.get('source')==name and f.get('error') for f in d.get('adapters',[]))]
    return dict(at=at.strftime('%d.%m.%Y %H:%M'),ts=int(at.timestamp()),read=int(d['read']),
                api=int(d['rawApi']),unavailable=unavailable,missing=missing,archive=d.get('archive',[]),rows=rows)

def build(out=OUT):
    day=today()
    cache=CACHE/day
    d=json.loads((cache/'result.data').read_text())
    data=export(d,day)
    items=[x for f in cache.glob('land*.api') for x in json.loads(f.read_text())['items']]
    sales=json.loads((cache/'direct.feed').read_text()) if (cache/'direct.feed').exists() else []
    offers={a['id']:a.get('offers',[]) for a in d['active']}
    evidence.enrich(data,items,sales,day,offers)
    return render(data,out)

def render(data,out=OUT):
    # A prior result is binding only for the same cadastral number AND procedure.
    known=json.loads((HERE.parent/'cloud/verified.json').read_text())
    for bucket in ['rows','archive']:
        visible=[]
        for row in data.get(bucket,[]):
            if known['closed'].get(row.get('etp',''))==row['cad'] and row.get('status')!='приём заявок':
                continue
            if bucket=='rows' and not row.get('etp') and row['cad'] in known['closed'].values():
                row.update(state='Риск',rank=5)
                warning='По этому участку уже завершались торги. Сверьте номер новой процедуры на ЭТП.'
                if warning not in row.setdefault('warnings',[]):row['warnings'].append(warning)
            if bucket=='rows' and known['review'].get(row['id'])==row['cad'] and row['state']!='К рассмотрению':
                row['state']='Риск'
                row['rank']=5
                msg='Проверить ограничения и актуальность процедуры'
                if msg not in row.setdefault('warnings',[]):row['warnings'].append(msg)
            if bucket=='rows':
                row['decision']=evidence.assess(row,dt.datetime.fromtimestamp(data['ts'],TYUMEN))
            visible.append(row)
        data[bucket]=visible
    if not data['rows']:raise ValueError('Нет актуальных записей')
    def dumps(value):
        return json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    rows=data.pop('rows')
    payload=dumps(data)[:-1]+',"rows":[\n'+',\n'.join(map(dumps,rows))+'\n]}'
    page=(HERE/'site.html').read_text()
    for name in ('style.css','site.js'):
        page=page.replace('/*'+name+'*/',(HERE/name).read_text())
    page=page.replace('/*SNAPSHOT*/', payload)
    rev=hashlib.sha256(page.encode()).hexdigest()[:20]
    page=page.replace('REVISION_ID',rev)
    meta=dict(revision=rev,ts=data['ts'],at=data['at'],lots=len(rows),sha256=hashlib.sha256(page.encode()).hexdigest())
    out.mkdir(exist_ok=True,parents=True)
    if (out/'revision.json').exists() and json.loads((out/'revision.json').read_text())['ts']>meta['ts']:
        raise ValueError('Нельзя заменить более свежий выпуск')
    for name,text in (('.nojekyll',''),('index.html',page),('revision.json',dumps(meta)+'\n')):
        temp=out/(name+'.tmp')
        temp.write_text(text)
        temp.replace(out/name)
    return meta

if __name__=='__main__':
    print(build())
