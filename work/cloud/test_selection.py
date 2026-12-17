from pathlib import Path
import sys,unittest,copy
work=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(work/'daily'),str(work/'publish')]
from test_evidence import AT,DAY,parcel,offers,ev
from selection import shortlist, queue
from remote_source import validate


class SelectionTests(unittest.TestCase):
    def rank(self,*rows):
        for row in rows:row['decision']=ev.assess(row,AT)
        return shortlist(dict(rows=rows,ts=int(AT.timestamp())))

    def test_watch_is_not_profit(self):
        a=dict(parcel(),city='Город',price=110000,deals=dict(district='00:00',n=501,q1=99999,median=100000))
        result=self.rank(a,a)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['tier'],'watch')
        self.assertNotIn('profit',result[0])
        for changes in (dict(road=80),dict(trees=40),dict(verified=False,rank=3),dict(archiveAt=DAY),
                        dict(fit=['15.12.2026',70000]),dict(registry={'offset':.7}),dict(rank=5),
                        dict(area=99),dict(km=51),dict(state='Риск'),dict(cad='72:19:0000000:455')):
            self.assertEqual(self.rank({**a,**changes}),[])

    def test_price_verified(self):
        a=dict(parcel(),city='Город',price=110000)
        ev.market(a,offers(),DAY)
        ranked=self.rank(a)
        self.assertEqual(ranked[0]['tier'],'screened')
        self.assertEqual(ranked[0]['price'],90000)
        self.assertEqual(ranked[0]['profit'],145000)
        self.assertEqual(ranked[0]['cap'],107500)
        self.assertEqual(self.rank(dict(a,nspd={}))[0]['tier'],'watch')
        self.assertEqual(self.rank(dict(a,stamp='15.12.2026 10:15'))[0]['tier'],'watch')

    def test_queue(self):
        a=dict(parcel(),city='Город',price=110000)
        rows=[dict(a,cad=a['cad']+str(i),id=str(i)) for i in range(90)]
        data=dict(rows=rows,ts=int(AT.timestamp()),shortlist=[{'id':'79'}])
        self.assertEqual(queue(data)[0],rows[79]['cad'])
        self.assertEqual(len(queue(data)),50)
        self.assertEqual(len(self.rank(*rows)),10)

    def test_fresh_remote_only(self):
        a=parcel()
        cad=a['cad']
        sample=dict(day=DAY,attempted=1,items={cad:dict(a['nspd'],cad=cad,point=a['point'],extra='ignore')})
        cities=[('Город',55.,65.)]
        self.assertEqual(validate(sample,set(),cities,DAY),{})
        self.assertNotIn('extra',validate(sample,{cad},cities,DAY)[cad])
        with self.assertRaises(ValueError):validate(sample,{cad},cities,'2026-12-17')
        sample['items'][cad]['point']=[-20,157]
        self.assertEqual(validate(sample,{cad},cities,DAY),{})

if __name__=='__main__':unittest.main()
