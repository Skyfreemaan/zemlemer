"""Small deterministic tests. All ad records here are synthetic and never published as lots."""
import sys,unittest,datetime as dt
import tempfile,threading
from unittest.mock import patch,Mock
from pathlib import Path
w=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(w/'publish'),str(w/'daily')]
import evidence as ev
from ads import parse_csv
from cadastre import parse
AT=dt.datetime(2026,12,16,10,30,tzinfo=ev.ZONE)
DAY=AT.date().isoformat()
def parcel():
    return dict(cad='00:00:0000000:11',id='101',area=600,registry={'locality':'СНТ Пример'},
       kind='СНТ',point=[55,65],verified=True,rank=1,road=15,buildings=25,trees=10,asof=DAY,km=8,
       nspd={'day':DAY,'boundary':True,'area':600,'kind':'СНТ'},state='Проверить',
       end='31.12.2026 10:00',etp='https://example.org/',stamp='16.12.2026 10:15',status='приём заявок',
       fit=['16.12.2026',110000],stages=[['16.12.2026',110000],['23.12.2026',90000]])
def offers():
    head='url,type,date,checked,lat,lng,area,price,locality,landOnly,active,cad'
    body=[f'https://www.avito.ru/example/zemelnye_uchastki/example_{8800000+i},СНТ,{DAY},{DAY},55.00{i}0,65.0000,600,{price},СНТ Пример,1,1,00:00:0000000:{i}' for i,price in enumerate([290000,300000,310000],1)]
    return parse_csv('\n'.join([head]+body),AT.date())
class CatalogueChecks(unittest.TestCase):
    def run_catalogue(self,failures):
        import crawl as c
        from urllib.parse import urlparse,parse_qs
        from collections import Counter
        counts=Counter()
        def respond(session,url,**kwargs):
            i=int(parse_qs(urlparse(url).query).get('page',['0'])[0])
            counts[i]+=1
            if i==72 and failures:raise failures.pop(0)
            return Mock(content=str(i).encode())
        def parsed(index):
            return dict(first=int(index)*20+1,total=1480,rows=[])
        stop=threading.Event()
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,'root',Path(tmp)), \
                patch.object(c.requests.Session,'get',respond), patch.object(c,'page',parsed), \
                patch.object(c.time,'sleep'),patch.object(stop,'wait',return_value=False), \
                patch.object(c,'threading',Mock(Event=lambda:stop)):
            ok=c.crawl()
            result={p.name:c.json.loads(p.read_text()) for p in Path(tmp).iterdir()}
        return ok,counts,result
    def test_deferred_page(self):
        import requests
        ok,counts,files=self.run_catalogue([requests.ReadTimeout()]*2)
        self.assertTrue(ok)
        self.assertEqual(counts[72],3)
        self.assertEqual(sum(counts.values()),76)
        self.assertEqual(files['recovered.info']['pages'],[73])
        self.assertNotIn('error.info',files)
        self.assertTrue(all(str(i)+'.json' in files for i in range(74)))
    def test_exhausted(self):
        import requests
        ok,counts,files=self.run_catalogue([requests.ReadTimeout()]*4)
        self.assertFalse(ok)
        self.assertEqual(counts[72],4)
        self.assertEqual(files['error.info'],dict(page=73,error='ReadTimeout'))
        self.assertNotIn('72.json',files)
    def test_stop_on_denial_or_invalid_page(self):
        import requests
        for error in (requests.HTTPError(response=Mock(status_code=429)),
                      requests.HTTPError(response=Mock(status_code=403)),
                      requests.exceptions.SSLError(),ValueError()):
            ok,counts,files=self.run_catalogue([error])
            self.assertFalse(ok)
            self.assertEqual(counts[72],1)
            self.assertIn('error.info',files)

class Checks(unittest.TestCase):
    def test_api_category(self):
        from direct import is_land_sale
        self.assertTrue(is_land_sale({'category':{'slug':'land'},'auctionForm':'direct_sale'}))
        self.assertTrue(is_land_sale({'category':'land','auctionForm':'direct_sale'}))
        self.assertFalse(is_land_sale({'category':{'slug':'land'},'auctionForm':'public_offer'}))
        self.assertFalse(is_land_sale({'category':{'slug':'other'},'auctionForm':'direct_sale'}))
    def test_geo(self):
        cad=parcel()['cad']
        feature={'properties':{'options':{'cad_num':cad,'land_area':600,'permitted_use_established_by_document':'садоводство'}},'geometry':{'type':'Polygon','coordinates':[[[65,55],[65.000311,55],[65.000311,55.00027],[65,55.00027],[65,55]]]}}
        def check(f):return parse({'data':{'features':f}},cad,[('Пример',55,65)],lambda *_:1,ev.kind)
        self.assertTrue(check([feature])['boundary'])
        self.assertFalse(check([feature,feature]))
        self.assertFalse(check([{**feature,'properties':{'label':'00:00:0000000:99'}}]))
        self.assertFalse(check([{**feature,'geometry':{'type':'Point','coordinates':[65,55]}}])['boundary'])
    def test_ads(self):
        a=parcel()
        sample=offers()
        self.assertEqual(len(sample),3)
        ev.market(a,sample+[sample[1]],DAY)
        self.assertEqual(len(a['avito']),3)
        self.assertEqual(a['asking']['median'],300000)
        d=ev.assess(a,AT)
        self.assertEqual(d['result'],'screened')
        self.assertEqual(d['scenarios'][1],107500)
        self.assertEqual(d['later'],['23.12.2026',90000])
        self.assertNotEqual(d['result'],'review')
        for change in ({'locality':'СНТ Другое'},{'type':'ЛПХ'},{'landOnly':False},{'active':False,'date':'2024-10-12'},{'cad':a['cad']},{'area':3000},{'lat':57},{'url':'https://example.org/listing'},{'price':999999}):
            b=parcel()
            ev.market(b,sample[:2]+[{**sample[2],**change}],DAY)
            self.assertNotIn('asking',b)
            self.assertNotIn('scenarios',ev.assess(b,AT))
        for change in ({'nspd':{}},{'road':151},{'km':80},{'stamp':'15.12.2026 12:00'},{'rank':5},{'verified':False},{'trees':80}):
            self.assertNotIn('scenarios',ev.assess(dict(a,**change),AT))
    def test_registry(self):
        a=parcel()
        row={'cadastralNumber':a['cad'],'cadastralAreaSqm':610,'cadastralValue':100000,'cadastralStatus':'Учтенный','id':'01234567-abcd-1234-bbda-987654321abc'}
        ev.add_registry(a,ev.registry_index([row]),DAY)
        self.assertEqual(a['registry']['area'],610)
        self.assertNotIn('asking',a)
        ev.add_registry(a,ev.registry_index([{**row,'cadastralAreaSqm':705}]),DAY)
        self.assertEqual(a['rank'],5)
        self.assertEqual(ev.assess(a,AT)['result'],'skip')
        self.assertNotIn('scenarios',ev.assess(parcel(),AT))
if __name__=='__main__':unittest.main()
