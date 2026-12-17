from verify import *
from pathlib import Path
from collections import Counter
observations=json.loads((here/'nspd_checks.json').read_text())
def context(a):
 cad=a['cad'];n=observations.get(cad,{});g=a.get('geo') or {};approx=a.get('approx',{})
 if g.get('point'):n={}
 official=(g if g.get('point') else n)
 point=official.get('point') or approx.get('point')
 flags=[];gaps=[];detail=[]
 if n.get('reject'):flags.append(n['reject'])
 if not point:
  gaps.append('Нет координат участка')
  return dict(group='Без проверки',reasons=gaps,rank=6)
 if n and n.get('area') and not a.get('area'):a['area']=n['area']
 if n.get('area') and n['area']!=a.get('area'):gaps.append(f"Площадь по НСПД {n['area']} м² отличается от торгов")
 if n.get('type') and a['vri'] and a['vri']!=n['type']:gaps.append('ВРИ отличается от группы объявления')
 if n.get('type') and not n.get('area'):gaps.append('Уточнённая площадь не подтверждена')
 if not official.get('point'):gaps.append('Проверить точку по номеру в НСПД')
 if n and (today.date()-dt.date.fromisoformat(n['date'])).days>30:gaps.append('Обновить сверку с НСПД')
 city=min(cities,key=lambda c:dist(point,c));km=dist(point,city)
 if km>50:flags.append('Вне радиуса 50 км')
 if official and approx.get('point'):
  delta=dist(point,('ref',*approx['point']))
  if delta>.1:
   gaps.append('Проверить расхождение координат')
   detail.append('Точка агрегатора отличается от центра карты НСПД на %.1f км. Расчёт по НСПД.'%delta)
   a['note']=re.sub('Торги.Открыто · по координатам агрегатора .*? км\\. ','',a.get('note',''))
 if a.get('approx'):a['approx'].update(point=point,city=city[0],km=round(km,1))
 datafile=here/'landscape'/(cad.replace(':','_')+'.json')
 data=json.loads(datafile.read_text()) if datafile.exists() else {}
 if data.get('pt')!=point or (data.get('at') and (today.date()-dt.date.fromisoformat(data['at'])).days>14):data={}
 o=data.get('osm',{});b=data.get('esa',{})
 road=o.get('road');trees=b.get('trees');buildings=o.get('structures')
 complete=bool(o and b and data.get('at') and not data.get('osmError') and not data.get('esaError'))
 if not complete:gaps.append('Слои карты неполные')
 if o:
  if road is None or road>150:flags.append('Автодорога не отмечена в пределах 150 м')
  elif road>60:gaps.append('До дороги больше 60 м')
  if buildings<8:gaps.append('В 250 м отмечено мало строений')
  if min([o.get(k,999) for k in ('industrial','quarry','cemetery','landfill')])<100:flags.append('Рядом промзона, карьер, свалка или кладбище')
  if o.get('waterbody',999)<40:flags.append('Вода ближе 40 м, проверить подтопление')
  if o.get('noisy',999)<60:flags.append('Вблизи крупная дорога или железнодорожная линия')
  if o.get('wood',999)==0:flags.append('Точка в лесном контуре OpenStreetMap')
 if b:
  if b['trees']>=70:flags.append('Плотный древесный покров в радиусе 50 м')
  elif b['trees']>=40:gaps.append('Заметная доля деревьев, проверить свежий снимок')
  if b['wet']+b['water']>=15:flags.append('Вода или заболоченность в радиусе 50 м')
 if b and o and buildings<3 and b['built']<2 and (road is None or road>60):flags.append('Мало признаков освоения')
 if not a.get('vri') or not a.get('area') or not t(a.get('end')):gaps.append('Недостаточно данных о лоте')
 if a.get('risk'):flags.append('Проверить ограничения по лоту')
 if a.get('area') and not 300<=a['area']<=3000:gaps.append('Нетипичный размер участка, нужен отдельный анализ')
 direct=a.get('cdt') or a.get('mets') or a.get('otherEtp') or {}
 fresh=bool(direct.get('status')=='приём заявок' and t(direct['stamp']) and 0<=(today-t(direct['stamp'])).total_seconds()<86400 or a.get('terms'))
 if not fresh:gaps.append('Приём заявок не подтверждён')
 if flags:rank=5;group='Отсев'
 elif not gaps:
  rank=0 if a.get('terms') and len(a.get('comps',[]))>=3 else 1;group='Приоритет'
 elif complete and road is not None and road<=60 and buildings>=8 and trees<40 and a.get('area') and a.get('vri') and t(a.get('end')):rank=2;group='Сверить точку'
 else:rank=3;group='Без проверки'
 if rank<2:detail.insert(0,'Близко к дороге и есть соседняя застройка. Подтвердите законный подъезд и спрос.')
 if o.get('track')!=None and road is None:detail.append('Ближайшая обозначенная колея или хозяйственная дорога в %s м.'%o['track'])
 return dict(rank=rank,group=group,pt=point,city=city[0],km=round(km,1),checked=n or None,verified=bool(official.get('point')),reasons=flags+gaps,detail=detail,buildings=buildings,road=road,trees=trees,built=b.get('built'),asof=data.get('at'))

