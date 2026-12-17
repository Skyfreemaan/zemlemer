"""Small synthetic archive. No live source is needed for these checks."""
import datetime as dt
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import duckdb
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daily'))
import local_sales as sales

TODAY = dt.date(2026, 12, 18)
LOT = dict(cad='00:00:000001:1', kind='СНТ', area=600)
SAMPLE = dict(quarter_cad_number='00:00:000001', purpose_code='141004000000',
              realestate_type_code='002001001000', currency='рубль', doc_type='ДКП',
              number=1, area=600, deal_price=300000, period_start_date=dt.date(2026, 4, 1))


def archive(path):
    bad = [dict(quarter_cad_number='00:00:000002'), dict(purpose_code='141003000000'),
           dict(realestate_type_code='002001002000'), dict(currency='EUR'), dict(doc_type='ДДУ'),
           dict(number=2), dict(area=1000), dict(deal_price=0),
           dict(period_start_date=dt.date(2023, 10, 1)), dict(period_start_date=dt.date(2026, 10, 1))]
    inputs = [SAMPLE, SAMPLE, dict(SAMPLE, deal_price=720000, area=600)] + [dict(SAMPLE, **x) for x in bad]
    with duckdb.connect() as db:
        db.execute('CREATE TABLE observations AS SELECT unnest(?::STRUCT('
                   'quarter_cad_number VARCHAR, purpose_code VARCHAR, realestate_type_code VARCHAR, '
                   'currency VARCHAR, doc_type VARCHAR, number INT, area INT, deal_price INT, '
                   'period_start_date DATE)[], recursive:=true)', [inputs])
        db.execute('COPY observations TO ? (FORMAT PARQUET)', [str(path)])


class Transactions(unittest.TestCase):
    def test_exact_matching_and_duplicates(self):
        rows = [dict(LOT), dict(LOT, kind='ИЖС'), dict(LOT, cad='00:00:000000:100'), dict(LOT, area=None)]
        with patch.object(sales, 'download', archive):
            meta = sales.enrich(rows, TODAY)
        self.assertNotIn('error', meta)
        self.assertEqual(meta['covered'], 1)
        self.assertEqual(meta['fileRows'], 13)
        self.assertEqual(rows[0]['localDeals'], {
            'count': 2, 'from': '2026-04-01', 'until': '2026-06-30', 'areaMin': 600,
            'areaMax': 600, 'minPrice': 300000, 'maxPrice': 720000, 'p50': 85000,
            'comparable': True, 'wideSpread': True})
        self.assertFalse(any('localDeals' in r for r in rows[1:]))
        self.assertFalse({'asking', 'market', 'decision', 'cap'} & rows[0].keys())

    def test_failure_removes_previous_data(self):
        rows = [dict(LOT, localDeals={'count': 99})]
        with patch.object(sales, 'download', side_effect=TimeoutError()):
            meta = sales.enrich(rows, TODAY)
        self.assertEqual(meta['covered'], 0)
        self.assertEqual(meta['error'], 'TimeoutError')
        self.assertEqual(rows, [LOT])

    def test_invalid_archive(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sales.requests, 'get') as get:
            get.return_value.__enter__.return_value = MagicMock(status_code=200, iter_content=lambda _: [b'PAR1'])
            with patch.object(sales, 'SIZE', 4), self.assertRaises(ValueError):
                sales.download(Path(tmp) / 'deals.parquet')


if __name__ == '__main__':
    unittest.main()
