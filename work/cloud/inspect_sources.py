"""Public sample check. A successful response is not proof of complete coverage."""
import json,sys,requests,time
from pathlib import Path
work=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(work/'daily'),str(work/'publish')]
from verify import parseCad
from geo_source import get_parcel,error_code
from crawl import s,base,page
import evidence
from ads import export_records
import direct
cad='27:17:0315901:79'
try:
    probe=s.get(base+'&page=72',timeout=(12,55))
    probe.raise_for_status()
    parsed=page(probe.content.decode())
    if parsed['first']!=1441:raise ValueError('unexpected page')
    print('Probankrot · страница 73 · записей',len(parsed['rows']),'· всего',parsed['total'])
except Exception as exc:print('Probankrot · страница 73 недоступна ·',type(exc).__name__)
try:
    r=requests.get('https://torgiopen.ru/api/lots/19e8077f-5a15-4374-9982-fd84ac1f2d69',timeout=(7,15))
    r.raise_for_status()
    entry={'cad':cad,'id':'16026278','area':600}
    evidence.add_registry(entry,evidence.registry_index([r.json()['item']]),time.strftime('%Y-%m-%d'))
    print('Проверка Торги.Открыто ·',cad,'·',entry.get('registry',{}).get('area'),'м²')
except Exception as exc:print('Данные Торги.Открыто недоступны ·',type(exc).__name__)
try:
    print('Контур НСПД ·',bool(parseCad(get_parcel(cad),cad).get('boundary')))
except Exception as exc:print('Контур НСПД недоступен ·',error_code(exc))
try:print('Объявления Авито с разрешением на обработку ·',len(export_records()))
except Exception:print('Подтверждённая лента Авито не подключена')
try:
    direct.main()
    print('Прямая продажа · проверка выполнена')
except Exception as exc:print('Проверка прямых продаж неполная ·',type(exc).__name__)

import build
sample=json.loads((work.parent/'index.html').read_text().split('type="application/json">')[1].split('</script>')[0])
import remote_source
from verify import cities
try:
    report={}
    batch=remote_source.load({a['cad'] for a in sample['rows']},cities,report)
    print('Итог Sourcecraft',report)
    print('Проверка Sourcecraft · кадастровых номеров',len(batch),'· контуров',sum(x['boundary'] for x in batch.values()))
except Exception as exc:print('Sourcecraft · нет данных на сегодня ·',type(exc).__name__)
build.compare_sales(sample)
print('Резервные данные', [key for key in ('localSource','rrSource','dealSource') if sample.get(key,{}).get('cached')])
print('Районные ориентиры',sum('deals' in a for a in sample['rows']),'сделки по кварталу',sum('localDeals' in a for a in sample['rows']),'новая выгрузка Росреестра',sum('rrDeals' in a for a in sample['rows']))
