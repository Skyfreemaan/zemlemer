"""Small public facts only. Separate coordinates, registry facts, and asking prices."""
import datetime as dt
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

CAD=r'[0-9]{2}:[0-9]{2}:[0-9]{5,8}:[0-9]{1,10}'
UUID=r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
STATUS={'Учтенный','Ранее учтенный','Учтённый','Ранее учтённый','Не найден в НСПД','Снят с учета','Снят с учёта','Аннулированный'}
ZONE=dt.timezone(dt.timedelta(hours=3))
def valid_num(n):
    return type(n) in (float,int) and math.isfinite(n) and 0<n<10**13
def iso(s):
    try:return dt.date.fromisoformat(s)
    except (ValueError,TypeError):return None
def normal(s):
    return ' '.join(re.findall('[а-яёa-z0-9]+',str(s).lower().replace('ё','е')))
def locality(s):
    # Only a short locality, never a person's name, house, contact or free text.
    s=re.sub(r'\s+',' ',s or '').strip()
    for prefix,pattern in [
        ('СНТ',r'(?i:\b(?:снт|снтсн|с/т|сдт|днт|садоводческое некоммерческое товарищество))'),
        ('д.',r'(?i:\b(?:деревня|дер\.|д\.))'),
        ('с.',r'(?i:\b(?:село|с\.))'),
        ('п.',r'(?i:\b(?:пос[её]лок|пос\.|п\.))'),
        ('ст.',r'(?i:\b(?:станица|ст-ца))')]:
        m=re.search(pattern+r'\s*[«"“]?([А-ЯЁ][а-яёА-ЯЁ]{2,28}(?:-[а-яёА-ЯЁ0-9]{1,14})?(?:\s+\d{1,3})?)(?=\s*[,»".;)]|\s+(?:ул\.|уч\.|улица |земельный )|$)',s)
        if m and normal(m[1]) not in ('россия','снт','ижс','земли','земельный','участок','область','район','российская','товарищество','город','село','улица','дом','деревня','садоводство','номер'):
            return prefix+' '+m[1]
    return ''
def kind(s):
    matches=[key for key,pattern in [('СНТ',r'\bснт\b|\bс/т\b|садоводств|садоводческ'),('ИЖС',r'\бижс\b|индивидуальн\w* жилищн'),('ЛПХ',r'\bлпх\b|личн\w* подсобн')] if re.search(pattern,s or '',re.I)]
    return matches[0] if len(matches)==1 else None
def point(x):
    lat,lon=x.get('lat'),x.get('lng')
    if type(lat) in (float,int) and type(lon) in (float,int) and 38<=lat<=85 and 15<=abs(lon)<=180:return [lat,lon]
def km(p,q):
    lat1,lon1,lat2,lon2=map(math.radians,(*p,*q))
    chord=math.sin((lat1-lat2)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon1-lon2)/2)**2
    return 12742*math.asin(math.sqrt(min(1,chord)))
def registry_index(items):
    result=defaultdict(list)
    for x in items:
        cad=x.get('cadastralNumber') or ''
        if not re.fullmatch(CAD,cad) or not re.fullmatch(UUID,x.get('id') or ''):continue
        if len(set(re.findall(CAD,x.get('description') or x.get('desc') or ''))|{cad})!=1:continue
        if not valid_num(x.get('cadastralAreaSqm')) and not x.get('cadastralStatus') and not valid_num(x.get('cadastralValue')):continue
        result[cad].append(x)
    return result
def demote(row,warning):
    row.update(state='Риск',rank=5)
    for key in ('cap','terms'):row.pop(key,None)
    if warning not in row.setdefault('warnings',[]):row['warnings'].append(warning)
def add_registry(row,index,checked):
    items=index.get(row['cad'],[])
    if not items:return
    ref={'day':checked,'id':items[0]['id']}
    for source,dest in [('cadastralAreaSqm','area'),('cadastralValue','value'),('cadastralStatus','status')]:
        values={x[source] for x in items if (x.get(source) in STATUS if dest=='status' else valid_num(x.get(source)))}
        if len(values)>1:ref['conflict']=True
        elif values:ref[dest]=values.pop()
    locations={locality(x.get('address')) for x in items}-{''}
    if len(locations)==1:ref['locality']=locations.pop()
    if not any(k in ref for k in ('area','status','value','conflict')):return
    if ref.get('area') and row.get('area') and abs(ref['area']/row['area']-1)>.02:
        ref['conflict']=True
    if ref.get('conflict'):demote(row,'Расхождение сведений по кадастровому номеру')
    status=ref.get('status','')
    if status in ('Не найден в НСПД','Снят с учета','Снят с учёта','Аннулированный'):
        demote(row,'Кадастровый статус требует повторной проверки')
    if row.get('verified') and row.get('point'):
        offsets=[km(row['point'],point(x)) for x in items if point(x)]
        if offsets and max(offsets)>.1:ref['offset']=round(max(offsets),2)
    row['registry']=ref

def ad_id(url):
    try:u=urlsplit(url)
    except (ValueError,TypeError):return ''
    if u.scheme!='https' or u.netloc not in ('avito.ru','www.avito.ru') or u.query or u.fragment:return ''
    m=re.fullmatch(r'/[a-z0-9_\-]+/zemelnye_uchastki/[a-zA-Z0-9_\-]{2,165}_([0-9]{6,13})/?',u.path)
    return m[1] if m else ''
def market(row,offers,checked):
    # A card from a search result alone cannot certify road access, title or boundaries.
    place=(row.get('registry') or {}).get('locality') or row.get('locality')
    if not place or not valid_num(row.get('area')) or not row.get('kind') or not row.get('verified') or not row.get('point'):return
    by_id={};seen=set();today=iso(checked)
    for ad in offers:
        link=ad.get('url') or ''
        ident=ad_id(link)
        if not ident or not today or not iso(ad.get('date')) or not 0<=(today-iso(ad['date'])).days<=90:continue
        if ad.get('type')!=row['kind'] or normal(ad.get('locality',''))!=normal(place):continue
        if not valid_num(ad.get('price')) or not valid_num(ad.get('area')) or not .65<=ad['area']/row['area']<=1.35:continue
        if not ad.get('landOnly') or ad.get('cad')==row['cad'] or not point(ad):continue
        if ad.get('cad') and not re.fullmatch(CAD,ad['cad']):continue
        dist=km(row['point'],point(ad))
        if not .035<dist<=3:continue
        keys={('id',ident),('pt',round(ad['lat'],4),round(ad['lng'],4)),('ask',ad['price'],ad['area'])}
        if ad.get('cad'):keys.add(('cad',ad['cad']))
        if seen.intersection(keys):continue
        seen.update(keys)
        by_id[ident]=dict(url=link,price=ad['price'],area=ad['area'],date=ad['date'],km=round(dist,2))
    if not by_id:return
    matches=sorted(by_id.values(),key=lambda x:x['km'])[:9]
    row['avito']=matches
    if len(matches)<3:return
    rates=[a['price']/a['area'] for a in matches]
    if max(rates)>2*min(rates):
        row['wideSpread']=True
        return
    median_ask=round(median(rates)*row['area'])
    row['asking']={'median':median_ask,'exit':math.floor(median_ask*.85),'checked':checked}

def comparable_sales(items):
    sales=[]
    for x in items:
        area=x.get('cadastralAreaSqm') or x.get('areaSqm')
        desc=x.get('description') or x.get('desc') or ''
        purpose=kind(desc)
        cad=x.get('cadastralNumber') or ''
        if (x.get('auctionForm')!='direct_sale' or x.get('status') not in ('announced','accepting_bids')
            or x.get('transactionType')=='rent' or x.get('encumbrances') not in (None,'','Без обременения') or not purpose or not point(x)
            or not re.fullmatch(CAD,cad) or not re.fullmatch(UUID,x.get('id') or '') or not valid_num(x.get('currentPrice'))
            or not valid_num(area) or len(set(re.findall(CAD,desc))|{cad})!=1):continue
        if re.search(r'аренд|дол[ияе]|жилой дом|с домом|строени[яеи]|постройк|\d+ земельн\w* участк|с торгов|банкротств',desc,re.I):continue
        sales.append((cad,x['id'],area,point(x),purpose,x['currentPrice']))
    return sales
def add_sales(row,sales):
    if not row.get('point') or not row.get('kind') or not valid_num(row.get('area')):return
    matches={}
    for cad,ident,area,pt,purpose,price in sales:
        if cad==row['cad'] or ident==row['id'] or purpose!=row['kind'] or not .65<=area/row['area']<=1.35:continue
        distance=km(row['point'],pt)
        if .035<distance<=3:matches[cad]={'id':ident,'area':area,'km':round(distance,2),'price':price}
    if matches:row['otherSales']=sorted(matches.values(),key=lambda x:x['km'])[:5]

def enrich(data,items,sales,checked,offers=None):
    idx=registry_index(items)
    actual=comparable_sales(sales)
    for row in data['rows']:
        add_registry(row,idx,checked)
        add_sales(row,actual)
        market(row,(offers or {}).get(row['id'],[]),checked)
    data['evidence']={'day':checked,'registry':sum(bool(a.get('registry')) for a in data['rows']),
       'directSales':len(sales),'priced':sum(bool(a.get('asking')) for a in data['rows'])}
    return data

def assess(row,at):
    """Produce a single conclusion. Analytic selection and legal clearance stay distinct."""
    result={'gaps':[]}
    gaps=result['gaps']
    local_day=at.astimezone(dt.timezone(dt.timedelta(hours=5))).date()
    def instant(text):
        try:return dt.datetime.strptime(text,'%d.%m.%Y %H:%M').replace(tzinfo=ZONE)
        except (ValueError,TypeError):return None
    def recent(day,n):
        return bool(iso(day) and 0<=(local_day-iso(day)).days<=n)
    geo=row.get('nspd') or {}
    exp=instant(row.get('end'))
    end=bool(exp and exp<=at)
    if row.get('rank')==5 or row['state']=='Риск' or end or row['cad']=='72:19:0000000:455':
        return {'result':'skip','gaps':['ended' if end else 'risk']}
    if row.get('registry',{}).get('offset',0)>.1:gaps.append('offset')
    if not (geo.get('boundary') and recent(geo.get('day'),7) and row.get('verified') and row.get('point')):
        gaps.append('border')
    if not (row.get('kind') and geo.get('kind')==row['kind'] and valid_num(row.get('area')) and
            valid_num(geo.get('area')) and abs(geo['area']/row['area']-1)<=.02):
        gaps.append('typeArea')
    if (row['rank']>=2 or row.get('km',999)>50 or row.get('road',999)>60 or row.get('buildings',0)<8 or
        row.get('trees',100)>=40 or not recent(row.get('asof'),14)):
        gaps.append('location')
    offers=row.get('avito') or []
    ask=row.get('asking') or {}
    if not (len(offers)>=3 and valid_num(ask.get('exit')) and recent(ask.get('checked'),1)):
        gaps.append('variance' if row.get('wideSpread') else 'prices')
    stamp=instant(row.get('stamp'))
    if not (exp and exp>at and row.get('etp') and row.get('status')=='приём заявок' and stamp and
            0<=(at-stamp).total_seconds()<=3600):
        gaps.append('auction')
    fit=row.get('fit')
    price=fit[1] if fit and len(fit)==2 else row.get('price')
    if not gaps:
        limit=max(0,min(150000,math.floor(ask['exit']/2-20000)))
        if not fit or not valid_num(price) or price>limit:
            for start,amount in row.get('stages',[]):
                begin=instant(start+' 00:00' if len(start)==10 else start)
                if begin and at<begin<exp and valid_num(amount) and amount<=limit:
                    fit=[start,amount]
                    price=amount
                    result['later']=fit
                    break
    if valid_num(price) and price<=150000:
        result['price']=price
        result['target']=math.ceil((price+20000)*2)
        result['neededAsk']=math.ceil(result['target']/.85)
    if not (valid_num(price) and price<=150000 and fit and (not ask or ask.get('exit',0)>=(price+20000)*2)):
        gaps.append('price')
    verified=row.get('state')=='К рассмотрению' and row.get('fed') and row.get('terms') and row.get('count',0)>=3
    if not gaps:
        result['scenarios']=[max(0,min(150000,math.floor(ask['exit']/m-20000))) for m in (1.5,2,3)]
        result['result']='screened'
        if verified:
            terms=row['terms']
            until=instant(terms.get('until'))
            due=instant(terms.get('depositDue'))
            if (until and until>at and due and due>at and terms.get('deposit') is not None
                and valid_num(terms.get('price')) and terms['price']<=min(row.get('cap',0),result['scenarios'][1])):
                result['result']='review'
        if result['result']!='review':gaps.append('documents')
    else:
        result['result']='track' if row.get('rank',9)<2 and 'auction' not in gaps else 'unknown'
    return result
