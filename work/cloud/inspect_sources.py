"""Public sample check. A successful response is not proof of complete coverage."""
import json,sys,requests,time
from pathlib import Path
work=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(work/'daily'),str(work/'publish')]
from verify import parseCad
import evidence
from ads import export_records
import direct
cad='27:17:0315901:79'
try:
    r=requests.get('https://torgiopen.ru/api/lots/19e8077f-5a15-4374-9982-fd84ac1f2d69',timeout=(7,15))
    r.raise_for_status()
    entry={'cad':cad,'id':'16026278','area':600}
    evidence.add_registry(entry,evidence.registry_index([r.json()['item']]),time.strftime('%Y-%m-%d'))
    print('Проверка Торги.Открыто ·',cad,'·',entry.get('registry',{}).get('area'),'м²')
except Exception as exc:print('Данные Торги.Открыто недоступны ·',type(exc).__name__)
try:
    r=requests.get('https://nspd.gov.ru/api/geoportal/v2/search/geoportal',params={'thematicSearchId':1,'query':cad},timeout=(6,15))
    r.raise_for_status()
    print('Контур НСПД ·',bool(parseCad(r.json(),cad).get('boundary')))
except Exception as exc:print('Контур НСПД недоступен ·',type(exc).__name__)
try:print('Объявления Авито с разрешением на обработку ·',len(export_records()))
except Exception:print('Подтверждённая лента Авито не подключена')
try:
    direct.main()
    print('Прямая продажа · проверка выполнена')
except Exception as exc:print('Проверка прямых продаж неполная ·',type(exc).__name__)
