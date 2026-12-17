"""Synthetic Rosreestr v2 archive. No network or personal data."""
import datetime as dt
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daily'))
import rosreestr as rr

TODAY = dt.date(2026, 12, 18)
BLOCK = '01:02:0123456'


def sale(**changes):
    row = dict(deals_number=1, region_code='01', quarter_cad_number=BLOCK,
               realestate_type_code='002001001000', purpose_code='141004000000',
               area=600, period_start_date='2026-07-01', deal_price=300000,
               currency='руб', doc_type='ДКП')
    row.update(changes)
    return '~'.join(str(row.get(k, '')) for k in rr.FIELDS)


def archive(*items):
    file = io.BytesIO()
    with zipfile.ZipFile(file, 'w') as z:
        z.writestr('dataset_СДЕЛКИ_r-r_01-92_y_2026_q_3_v2.csv',
                   '~'.join(rr.FIELDS) + '\n' + '\n'.join(items))
    return file.getvalue()


class TestSales(unittest.TestCase):
    def test_exact_area_block_and_kind(self):
        body = archive(sale(), sale(), sale(area=500, deal_price=200000),
                       sale(area=700, deal_price=420000), sale(area=300), sale(area=900),
                       sale(deals_number=2), sale(currency='USD'), sale(doc_type='ДДУ'),
                       sale(quarter_cad_number='01:02:0123457'), sale(deal_price=0),
                       sale(deal_price='NaN'), sale(purpose_code='141003000000'),
                       sale(realestate_type_code='002001002000'), sale(period_start_date='2026-04-01'))
        rows = [dict(kind='СНТ', cad=BLOCK + ':123', area=600),
                dict(kind='ИЖС', cad=BLOCK + ':321', area=600),
                dict(kind='СНТ', cad='01:02:0000000:987', area=600)]
        with patch.object(rr, '_latest', return_value=body):
            source = rr.enrich(rows, TODAY)
        self.assertEqual(source['matched'], 1)
        self.assertEqual(rows[0]['rrDeals'], dict(n=3, median=50000, q1=45000, q3=55000,
                                                 block=BLOCK, highDispersion=False))
        self.assertNotIn('asking', rows[0])

    def test_too_few(self):
        rows = [dict(kind='СНТ', cad=BLOCK + ':123', area=600)]
        with patch.object(rr, '_latest', return_value=archive(sale())):
            rr.enrich(rows, TODAY)
        self.assertEqual(rows[0]['rrDeals'], dict(n=1, block=BLOCK))

    def test_latest_closed_quarter(self):
        # A future directory and untrusted external URLs must be ignored.
        from urllib.parse import quote_from_bytes
        folder = quote_from_bytes('3 квартал 2026г, версия 2/'.encode('cp1251'))
        filename = quote_from_bytes('dataset_СДЕЛКИ_r-r_01-92_y_2026_q_3_v2.csv.zip'.encode('cp1251'))
        root = (f'<a href="{folder}">x</a><a href="{folder.replace("3%", "4%", 1)}">y</a>'
                '<a href="https://invalid.example/">x</a>').encode()
        with patch('geo_source._read', side_effect=[root, f'<a href="{filename}">'.encode(), b'zip']) as read:
            self.assertEqual(rr._latest(TODAY), b'zip')
            self.assertEqual(read.call_args.args[:2], (rr.HOST, rr.ROOT + folder + filename))

    def test_offline_exact_only(self):
        rows=[dict(cad='27:17:0315901:79',kind='СНТ',area=600),dict(cad='27:17:0315901:79',kind='СНТ',area=601)]
        source=rr.fallback(rows,dt.date(2026,12,18))
        self.assertTrue(source['cached'])
        self.assertEqual(source['matched'],1)
        self.assertEqual(rows[0]['rrDeals'],dict(n=1,block='27:17:0315901'))
        self.assertNotIn('rrDeals',rows[1])
        with self.assertRaises(ValueError):rr.fallback(rows,dt.date(2027,10,1))

    def test_dates(self):
        for day in (dt.date(2026, 9, 15), dt.date(2027, 12, 5)):
            with self.assertRaises(ValueError):
                rr._scan(archive(sale()), set(), day)


if __name__ == '__main__':
    unittest.main()
