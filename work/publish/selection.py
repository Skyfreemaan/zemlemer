"""Rank actionable windows and separately label leads that still need checks."""
from datetime import datetime, timedelta, timezone
from math import ceil
import evidence as ev


def instant(value):
    try:
        return datetime.strptime(value, '%d.%m.%Y %H:%M').replace(tzinfo=ev.ZONE)
    except (ValueError,TypeError):
        return None


def shortlist(data):
    at = datetime.fromtimestamp(data['ts'], ev.ZONE)
    ranked = []
    for row in data['rows']:
        decision = row.get('decision') or {}
        tier = decision.get('result')
        if tier not in ('review','screened','track','unknown'):continue
        cad = row['cad']
        end = instant(row.get('end'))
        area = row.get('area')
        if (row.get('archiveAt') or cad=='72:19:0000000:455' or row.get('state')=='Риск'
            or row.get('rank',6)>2 or not end or end<=at or row.get('status')=='завершено'
            or row.get('kind') not in ('ИЖС','СНТ','ЛПХ') or not ev.valid_num(area) or not 300<=area<=3000
            or not row.get('city') or not row.get('point') or row.get('km',999)>50
            or row.get('road',999)>60 or row.get('buildings',0)<8 or row.get('trees',100)>=40):
            continue
        asof = ev.iso(row.get('asof'))
        if not asof or not 0<=(at.astimezone(timezone(timedelta(hours=5))).date()-asof).days<=14:continue
        reg = row.get('registry') or {}
        if reg.get('conflict') or reg.get('offset',0)>.1:continue
        geo = row.get('nspd') or {}
        if (geo.get('area') and abs(geo['area']/area-1)>.02) or (geo.get('kind') and geo['kind']!=row['kind']):continue
        if any('Расхождение координат' in note or 'Слои карты неполные' in note or 'расходится' in note or 'Обновить сверку' in note or 'повторная проверка' in note
               for note in row.get('warnings',[])):continue
        step = decision.get('later') or row.get('fit')
        if not step or len(step)!=2:continue
        start, price = step
        begins = instant(start+' 00:00' if len(start)==10 else start)
        if not begins or begins>=end or not ev.valid_num(price) or price>150000:continue
        # A passed calendar step may already have been replaced by a lower one.
        if begins<=at and row.get('price')!=price:continue
        stamp = instant(row.get('stamp'))
        live = bool(row.get('status')=='приём заявок' and row.get('etp') and stamp and
                    timedelta(0)<=at-stamp<=timedelta(hours=1))
        cost = price+20000
        asking = row.get('asking') or {}
        valid = (live and row.get('verified') and geo.get('boundary') and row.get('rank',6)<2
                 and tier in ('screened','review') and asking.get('exit',0)>=cost*2 and decision.get('scenarios'))
        if not valid:tier='watch'
        item = dict(id=row['id'],tier=tier,start=start,price=price,target=ceil(cost*2))
        if valid:
            item.update(profit=round(asking['exit']-cost), multiple=round(asking['exit']/cost,2),
                        cap=decision['scenarios'][1])
        deals = row.get('deals') or {}
        # The lower quartile is used for ordering only, never for a resale forecast.
        support = 0
        if (deals.get('n',0)>=30 and deals.get('district')==cad.rsplit(':',2)[0]
            and ev.valid_num(deals.get('q1')) and not deals.get('highDispersion')):
            support = deals['q1']*area/100/cost
        local = row.get('localDeals') or {}
        recent = row.get('rrDeals') or {}
        if recent.get('median') and not recent.get('highDispersion'):
            support = recent['q1']*area/100/cost
        elif local.get('comparable') and local.get('count',0)>=3 and not local.get('wideSpread'):
            support = local['p50']*area/100/cost
        order = (dict(review=0,screened=1,watch=2)[tier], -item.get('multiple',0),
                 -item.get('profit',0), not live, not row.get('verified'), -support, row['km'], begins, cad)
        ranked.append((order,cad,item))
    chosen = {}
    for _,cad,item in sorted(ranked,key=lambda entry:entry[0]):
        chosen.setdefault(cad,item)
    return list(chosen.values())[:10]


def queue(data,limit=50):
    """Prioritise promising lots, rotate the rest, expose only public cadastral numbers."""
    from hashlib import sha256
    preferred = {pick['id']:n for n,pick in enumerate(data['shortlist'])}
    day = str(data['ts']//86400)
    def priority(a):
        return (preferred.get(a['id'],100), a.get('rank',6)>2,
                a.get('km',999)>50, sha256((day+a['cad']).encode()).hexdigest())
    return list(dict.fromkeys(a['cad'] for a in sorted(data['rows'],key=priority)
        if a.get('kind') and a.get('rank')!=5 and a.get('km',0)<=50
        and (a.get('floor') or a.get('price') or 0)<=150000))[:limit]
