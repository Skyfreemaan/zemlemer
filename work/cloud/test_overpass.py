"""Offline tests for the limited OSM fallback and partial landscape checks."""
import datetime as dt
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daily'))
import overpass as op


def sample():
    stamp = dt.datetime.now(dt.timezone.utc).isoformat()
    def way(tags, points):
        return {'type':'way', 'tags':tags, 'geometry':[dict(lat=55+y, lon=65+x) for x,y in points]}
    house = [(.0003,0),(.00043,0),(.00043,.0001),(.0003,.0001),(.0003,0)]
    return dict(osm3s=dict(timestamp_osm_base=stamp, timestamp_areas_base=stamp),
                elements=[way({'highway':'residential'},[(0,.0002),(.001,.0002)]),
                          way({'highway':'service','access':'private'},[(0,0),(.001,0)]),
                          way({'waterway':'river'},[(0,.0001),(.001,.0001)]),
                          {'type':'area','tags':{'landuse':'forest'}},
                          way({'building':'yes'},house),way({'building':'yes'},house)])


class OverpassChecks(unittest.TestCase):
    def test_features(self):
        val = op.parse(sample(),55,65)
        self.assertEqual((val['structures'],val['road'],val['waterbody'],val['wood']), (1,22,11,0))
        for change in ({'remark':'timeout'}, {'elements':[]},
                       {'osm3s':dict.fromkeys(['timestamp_osm_base','timestamp_areas_base'],'2021-01-01T10:00:00Z')}):
            with self.assertRaises(ValueError):
                op.parse(dict(sample(), **change),55,65)

    def test_limit_denial_and_cache(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(op.requests,'get') as get:
            r = get.return_value.__enter__.return_value
            r.status_code = 200
            r.iter_content.return_value = [json.dumps(sample()).encode()]
            backup = op.Backup(folder,limit=1)
            self.assertEqual(backup.lookup(55,65),backup.lookup(55,65))
            with self.assertRaises(ValueError):
                backup.lookup(56,65)
            self.assertEqual(get.call_count,1)
            for code in (403,429):
                backup = op.Backup(folder)
                r.raise_for_status.side_effect = requests.HTTPError(response=MagicMock(status_code=code))
                with self.assertRaises(requests.HTTPError):
                    backup.lookup(56,65)
                with self.assertRaises(ValueError):
                    backup.lookup(57,65)
            self.assertEqual(get.call_count,3)

    def test_failed_refresh_and_priority(self):
        cwd=Path.cwd()
        try:
            import landscape as ls
            import liquidity
        finally:
            os.chdir(cwd)
        with tempfile.TemporaryDirectory() as tmp:
            tmp=Path(tmp)
            for folder in ('nspd','landscape'):
                (tmp/folder).mkdir()
            (tmp/'nspd_checks.json').write_text('{}')
            cad='00:00:0000000:7'
            pt=[55,65]
            geo=dict(cad=cad, point=pt, km=1)
            (tmp/'nspd/101.out').write_text(json.dumps(geo))
            f=tmp/'landscape/00_00_0000000_7.json'
            old=(dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).date()-dt.timedelta(days=9)).isoformat()
            f.write_text(json.dumps(dict(pt=pt,at=old,osm={'structures':8,'road':7,'waterbody':8},
                                         esa={'trees':85,'wet':0,'water':0,'built':1})))
            row=dict(cad=cad,id='101',area=500,vri='СНТ',approx=dict(point=[55,64],km=2))
            with patch.object(ls,'home',tmp),patch.object(ls,'root',tmp),patch.object(ls,'lots'), \
                    patch.object(ls,'merge',return_value={'active':[row]}), \
                    patch.object(ls,'vectors',side_effect=ValueError),patch.object(ls,'esa',side_effect=ValueError), \
                    patch.object(ls.Backup,'lookup',side_effect=ValueError) as backup,patch.object(liquidity,'here',tmp):
                ls.run()
                backup.assert_called_once_with(*pt)
                result=json.loads(f.read_text())
                self.assertEqual(result['at'],old)
                self.assertEqual(result['osm']['waterbody'],8)
                self.assertEqual(result['esa']['trees'],85)
                self.assertEqual(liquidity.context(dict(row,geo=geo))['rank'],5)
                f.unlink()
                ls.run()
                self.assertNotIn('at',json.loads(f.read_text()))
                self.assertIsNone(liquidity.context(dict(row,geo=geo))['asof'])


if __name__ == '__main__':
    unittest.main()
