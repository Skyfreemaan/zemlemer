"""Synthetic district data only. No live requests during unit tests."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daily'))
import market_sources as market

TODAY = dt.date(2026, 12, 18)
VERSION = 'v20261101.m11'
HEADER = 'coreVersion,regionCode,cadr,segment,period,n,q1,median,q3,areaMedian,highDispersion\n'
GARDEN = VERSION + ',01,01:07,land_garden,pool,37,110.111,210.125,372.1,625.5,false\n'
BODY = (HEADER + GARDEN).encode()


class DistrictTests(unittest.TestCase):
    def test_exact_district_and_use(self):
        index = market._index(BODY, VERSION, 1)
        rows = [dict(cad=c, kind=k) for c, k in [
            ('01:07:0010203:7', 'СНТ'), ('01:07:0010203:8', 'ЛПХ'),
            ('01:08:0010203:7', 'СНТ'), ('01:07', 'СНТ')]]
        with patch.object(market, '_load', return_value=({}, index)):
            self.assertEqual(market.enrich(rows, TODAY)['matched'], 1)
        self.assertEqual(rows[0]['deals'], dict(
            district='01:07', n=37, q1=11011, median=21013, q3=37210,
            areaMedian=625.5, highDispersion=False))
        self.assertNotIn('asking', rows[0])
        self.assertTrue(all('deals' not in row for row in rows[1:]))

    def test_invalid_or_mixed_data(self):
        for bad in (GARDEN.replace('37,', '29,'), GARDEN.replace('pool', 'year:2025'),
                    GARDEN.replace('210.125', 'NaN'), GARDEN.replace('210.125', '1'),
                    GARDEN.replace('01:07', '02:07'), GARDEN.replace('land_garden', 'apt')):
            with self.assertRaises(ValueError):
                market._index((HEADER + bad).encode(), VERSION, 1)
        for text, count in [(HEADER + GARDEN * 2, 2), (HEADER + GARDEN, 2)]:
            with self.assertRaises(ValueError):
                market._index(text.encode(), VERSION, count)

    def test_release(self):
        doi = '10.5281/zenodo.24043728'
        info = dict(id=24043728, conceptrecid=market.CONCEPT, doi=doi,
                    metadata={'license': {'id': 'cc-by-4.0'}})
        fields = [dict(name=k, description='₽/м²') for k in ('q1', 'median', 'q3')]
        fields.append(dict(name='period', description='пул 2025Q3–2026Q2'))
        resource = dict(path=market.FILE, schema=dict(fields=fields), rows=1,
                        bytes=len(BODY), hash='sha256:' + hashlib.sha256(BODY).hexdigest())
        package = dict(id='https://doi.org/' + doi, version=VERSION,
                       licenses=[dict(name='CC-BY-4.0')], yavanna=dict(coreVersion=VERSION),
                       resources=[resource])
        def verify(body=BODY):
            with patch.object(market, '_read', side_effect=[json.dumps(info), json.dumps(package), body]):
                return market._load(TODAY)
        self.assertEqual(verify()[0]['period'], 'III кв. 2025 – II кв. 2026')
        with self.assertRaises(ValueError):
            verify(BODY.replace(b'37,', b'38,'))
        info['metadata']['license']['id'] = 'other'
        with self.assertRaises(ValueError):
            verify()

    def test_period_range(self):
        for text in ('пул 2023Q3–2024Q2', 'пул 2026Q3–2027Q2', 'пул 2026Q1–2026Q2', 'нет'):
            with self.assertRaises(ValueError):
                market._period(text, TODAY)

    def test_snapshot_and_cutoff(self):
        source = dict(doi='10.5281/zenodo.24043728', version=VERSION,
                      period='III кв. 2025 – II кв. 2026', checked=TODAY.isoformat(),
                      pool='пул 2025Q3–2026Q2', sourceSha256=hashlib.sha256(BODY).hexdigest())
        index = market._index(BODY, VERSION, 1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'districts.json'
            with patch.object(market, '_load', return_value=(source, index)):
                self.assertEqual(market.refresh(TODAY, path)['cells'], 1)
            saved = path.read_bytes()
            with patch.object(market, 'CACHE', path), patch.object(market, '_load', side_effect=ValueError()):
                rows = [dict(cad='01:07:0010203:123', kind='СНТ')]
                fallback = market.enrich(rows, dt.date(2027, 6, 30))
                self.assertEqual(rows[0]['deals']['median'], 21013)
                self.assertTrue(fallback['cached'])
                self.assertEqual(fallback['checked'], TODAY.isoformat())
                for day in (dt.date(2027, 7, 1), TODAY - dt.timedelta(days=1)):
                    with self.assertRaises(ValueError):
                        market.enrich(rows, day)
                with self.assertRaises(ValueError):
                    market.refresh(TODAY, path)
                self.assertEqual(saved, path.read_bytes())
                path.write_bytes(saved.replace(b'21013', b'31013'))
                with self.assertRaises(ValueError):
                    market.enrich(rows, TODAY)


if __name__ == '__main__':
    unittest.main()
