"""Small deterministic tests. All ad records here are synthetic and never published as lots."""
import sys,unittest,datetime as dt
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
