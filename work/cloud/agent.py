"""Generate and validate the public report. Never publish raw crawler files."""
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen

repo=Path(__file__).resolve().parents[2]
daily=repo/'work/daily'
sys.path[:0]=[str(repo/'work/publish'),str(daily)]
import build
day=build.today()
cache=build.CACHE/day
mode=os.getenv('MODE','auto')
out=build.OUT
def read(file):
    return json.loads(file.read_text())
def snapshot(folder):
    meta=read(folder/'revision.json')
    body=(folder/'index.html').read_bytes()
    if meta['sha256']!=hashlib.sha256(body).hexdigest():
        raise ValueError('Несовпадение контрольной суммы')
    data=json.loads(body.decode().split('type="application/json">',1)[1].split('</script>',1)[0])
    if not data['rows'] or meta['lots']!=len(data['rows']) or data['ts']!=meta['ts']:
        raise ValueError('Сводка повреждена')
    if set(meta.get('files',{}))!=set(build.EXTRA):raise ValueError('Нет файлов подписки')
    for name in build.EXTRA:
        if hashlib.sha256((folder/name).read_bytes()).hexdigest()!=meta['files'][name]:
            raise ValueError('Файл выпуска повреждён '+name)
    return data,meta
def note(message):
    print(message,flush=True)
    file=os.getenv('GITHUB_STEP_SUMMARY')
    if file:
        with open(file,'a') as f:f.write(message+'\n\n')
def plan():
    if mode!='auto':return mode
    data,meta=snapshot(repo)
    old=dt.datetime.fromtimestamp(data['ts'],build.TYUMEN).date().isoformat()
    if old!=day or data.get('missing'):return 'scan'
    try:
        with urlopen('https://skyfreemaan.github.io/zemlemer/revision.json?run='+os.getenv('GITHUB_RUN_ID','test'),timeout=15) as resp:
            if json.load(resp)==meta:return 'skip'
    except Exception:pass
    return 'publish'
def publish():
    snapshot(repo)
    out.mkdir(parents=True,exist_ok=True)
    for name in build.FILES:
        target=out/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(repo/name,target)
    lot_src=repo/'lot'
    if lot_src.is_dir():shutil.copytree(lot_src,out/'lot',dirs_exist_ok=True)
    validate()
def validate():
    data,meta=snapshot(out)
    allowed=set(build.FILES)|({'lot'} if (out/'lot').is_dir() else set())
    if {x.name for x in out.iterdir()}!=allowed or any(x.is_symlink() for x in out.iterdir()):
        raise ValueError('Посторонние файлы')
    if meta['ts']<read(repo/'revision.json')['ts']:raise ValueError('Данные устарели')
    note('Сводка за '+meta['at']+' по Тюмени. Лотов — '+str(meta['lots'])+'. Версия '+meta['revision']+'.')
    note('Probankrot — '+str(data['read'])+' записей. Торги.Открыто — '+str(data['api'])+'.')
    rows=data['rows']
    note('Кадастровые сведения — '+str(sum('registry' in a for a in rows))+
         '. Контуры НСПД — '+str(sum(bool(a.get('nspd',{}).get('boundary')) for a in rows))+
         '. Цены Авито для расчёта — '+str(sum('asking' in a for a in rows))+'.')
    note(f"Районные ориентиры — {sum('deals' in a for a in rows)}. Сделки по кварталу — {sum(bool(a.get('localDeals') or a.get('rrDeals')) for a in rows)}. Отбор — {len(data['shortlist'])}. Календарь — {data['alerts']['events']}.")
    if data.get('remote'):note('Облако НСПД · '+str(data['remote']))
    if data.get('unavailable'):note('Ограничения автоматической проверки — '+', '.join(data['unavailable'])+'.')
    if data.get('missing'):note('Недоступные площадки — '+', '.join(data['missing'])+'.')
def task(label,file,limit,*args):
    print('Начало · '+label,flush=True)
    try:
        ret=subprocess.run([sys.executable,str(daily/file),*args],cwd=daily,timeout=limit,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        ok=ret.returncode==0
    except subprocess.TimeoutExpired:ok=False
    print(label+' · '+('завершено' if ok else 'сбой или тайм-аут'),flush=True)
    return ok

def scan():
    previous,meta=snapshot(repo)
    cache.mkdir(parents=True,exist_ok=True)
    prevday=dt.datetime.fromtimestamp(meta['ts'],build.TYUMEN).date().isoformat()
    if prevday>day:raise RuntimeError('Неверная дата сервера')
    if prevday<day:
        dest=build.CACHE/prevday/'index.snapshot'
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps({row['id']:row.get('price') for row in previous['rows']}))
    def pool(tasks):
        with cf.ThreadPoolExecutor(max_workers=len(tasks)) as ex:
            futures={row[0]:ex.submit(task,*row) for row in tasks}
            return {k:v.result() for k,v in futures.items()}
    # Fetch each catalogue independently. Failure of an auxiliary does not erase the last snapshot.
    statuses=pool([('Probankrot','crawl.py',3650),('Торги.Открыто','public_api.py',700),('TenderGuru','sources.py',160)])
    if (cache/'recovered.info').is_file():
        note('Probankrot · повторно загружены страницы '+', '.join(map(str,read(cache/'recovered.info')['pages'])))
    from public_api import merge,lots
    info=merge(lots())
    missing=[]
    for name,k,t in [('Probankrot','read','total'),('Торги.Открыто','rawApi','apiTotal')]:
        note(f"{name} · {info[k]} / {info[t]}")
        if not statuses[name] or info[k]!=info[t] or not info[t] or (k=='read' and (cache/'error.info').exists()):
            missing.append(name)
            fail=cache/'error.info'
            if k=='read' and fail.is_file():
                error=read(fail)
                note('Probankrot · страница '+str(error.get('page'))+' · '+str(error.get('error'))[:55])
            # Never include partial pages from a failed catalogue in the public results.
            bad=cache/'incomplete'
            bad.mkdir(exist_ok=True)
            files=cache.glob('[0-9]*.json') if k=='read' else cache.glob('land*.api')
            for f in files:f.rename(bad/f.name)
    if len(missing)==2:
        raise ValueError('Оба каталога недоступны. На сайте сохранена предыдущая версия.')
    (cache/'open.feed').write_text(json.dumps({'source':'Торги.Открыто','complete':True,'records':[]}))
    if not statuses['TenderGuru'] or not (cache/'guru.feed').exists():
        (cache/'guru.feed').write_text(json.dumps({'source':'TenderGuru','error':'нет ответа'}))
    # Restore only public, dated facts. No counters or current prices are copied from another day.
    folder=daily/'landscape'
    folder.mkdir(exist_ok=True)
    for cad,row in read(daily/'map-baseline.json').items():
        age=(dt.date.fromisoformat(day)-dt.date.fromisoformat(row['at'])).days
        if 0<=age<=14:(folder/(cad.replace(':','_')+'.json')).write_text(json.dumps(row))
    jobs=pool([('МЭТС','mets.py',240),('ЦДТ','cdt.py',300),('НСПД','verify.py',1650,'nspd'),
               ('Авито','verify.py',500,'avito'),('Этапы','verify.py',1300,'plan'),('Прямые продажи','direct.py',210)])
    jobs['Местность']=task('Местность','landscape.py',650)
    for name,part in [('НСПД','nspd'),('Авито','avito'),('Этапы','plan')]:
        path=cache/part
        path.mkdir(exist_ok=True)
        if not jobs[name]:(path/'error.info').write_text('{"why":"timeout"}')
    if not task('Отбор','report.py',145):raise ValueError('Не сформирован отчёт')
    d=read(cache/'result.data')
    try:
        from reef_cache import refresh as refresh_reef_cache
        market_note=refresh_reef_cache(d['active'], repo/'lot'/'market-cache.json')
        note('ReefAPI · '+json.dumps(market_note, ensure_ascii=False))
    except Exception as exc:
        note('ReefAPI · кэш не обновлён · '+type(exc).__name__)
    if not jobs['Прямые продажи'] or not (cache/'direct.feed').is_file():
        d['adapters'].append({'source':'прямые продажи','error':'нет полной выгрузки'})
    for label,local in [('ЦДТ','cdt'),('МЭТС','mets')]:
        if not jobs[label] or (cache/local/'error.info').exists() or not list((cache/local).glob('*.out')):
            d['adapters'].append({'source':label,'error':'неполная проверка'})
    if not jobs['Местность'] or any('osmError' in read(f) or 'esaError' in read(f) for f in folder.glob('*.json')):
        d['adapters'].append({'source':'карты окружения','error':'неполная проверка'})
    old={x['id']:x for x in previous['rows']}
    for row in d['active']:
        if row.get('vri') and not row.get('place',{}).get('asof') and row.get('place',{}).get('km',999)<=50:
            d['adapters'].append({'source':'карты окружения','error':'неполная проверка'})
            break
    if prevday==day:
        for a in d['active']:
            orig=old.get(a['id'])
            if orig and orig['cad']==a['cad']:
                before=orig.get('price')
                if before==a.get('current'):a['changed']=orig.get('change','')
                elif before and a.get('current'):a['changed']='цена снизилась' if before>a['current'] else 'цена выросла'
            else:a['changed']='новый'
    if missing:
        d['missing']=missing
        fresh={a['cad'] for a in d['active']}
        archived={}
        for a in previous.get('archive',[])+previous['rows']:
            source='Probankrot' if a['id'].isdigit() else 'Торги.Открыто'
            if source not in missing or a['cad'] in fresh:continue
            archived[a['id']]={k:a[k] for k in ('id','region','cad','kind','city','area','floor','price','end','km','point','fed','etp','platform') if k in a}
            archived[a['id']].update(archiveAt=a.get('archiveAt',meta['at']),rank=6,state='Проверить',count=0)
        d['archive']=list(archived.values())
        note('Карточки из прошлого выпуска в архиве — '+str(len(archived))+'.')
    if not d['active'] or (not missing and len(d['active'])<len(old)*0.45):
        raise ValueError('Резкое сокращение выдачи. Требуется проверка.')
    # A different catalogue may assign a different ID to the same plot.
    seen={a['cad'] for a in previous.get('archive',[])+previous['rows']}
    for a in d['active']:
        if a['changed']=='новый' and a['cad'] in seen and a['id'] not in old:a['changed']=''
    (cache/'result.data').write_text(json.dumps(d,ensure_ascii=False))
    build.build()
    lot_src=repo/'lot'
    if lot_src.is_dir():
        shutil.copytree(lot_src,out/'lot',dirs_exist_ok=True)
    validate()

if __name__=='__main__':
    {'plan':lambda:print(plan()),'scan':scan,'publish':publish}[sys.argv[1]]()
