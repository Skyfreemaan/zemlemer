"""Network-independent NSPD adapter tests."""
import json
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'daily'))
import geo_source as geo

CAD = '00:00:0000000:1'
OTHER = '00:00:0000000:2'
THIRD = '00:00:0000000:3'


def sample(cad=CAD, point=False):
    geom = {'type': 'Point', 'coordinates': [65, 55]} if point else {
        'type': 'Polygon',
        'coordinates': [[[65, 55], [65.000311, 55], [65.000311, 55.00027], [65, 55.00027], [65, 55]]]}
    return {'data': {'features': [{'properties': {'options': {
        'cad_num': cad, 'land_area': 600, 'permitted_use': 'садоводство', 'extra': 'private'}},
        'geometry': geom}]}}


class GeoSourceChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'feed.json'
        self.context = patch.object(geo, '_nspd_context', None)
        self.context.start()
        self.addCleanup(self.context.stop)
        sleep = patch.object(geo.time, 'sleep')
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_batch_dedup_limit_and_minimal_output(self):
        cwd = Path.cwd()
        with patch.object(geo, 'get_parcel', side_effect=[sample(), sample(OTHER, True)]) as fetch:
            data = geo.run_batch([CAD, CAD, OTHER, THIRD], self.path, limit=2)
        self.assertEqual(cwd, Path.cwd())
        self.assertEqual(json.loads(self.path.read_text()), data)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(data['attempted'], 2)
        self.assertEqual(data['error'], '')
        self.assertNotIn('private', self.path.read_text())
        match = data['items'][CAD]
        self.assertEqual(set(match), {'cad', 'point', 'km', 'city', 'kind', 'area', 'boundary', 'day'})
        self.assertEqual(match['kind'], 'СНТ')
        self.assertTrue(match['boundary'])
        self.assertFalse(data['items'][OTHER]['boundary'])

    def test_ambiguous_or_mismatched_results_rejected(self):
        ambiguous = sample(OTHER)
        ambiguous['data']['features'] *= 2
        with patch.object(geo, 'get_parcel', side_effect=[sample(OTHER), ambiguous]):
            self.assertFalse(geo.run_batch([CAD, OTHER], self.path)['items'])

    def test_denial_stops_and_does_not_replace_trust(self):
        self.path.write_text('stale')
        for code in (302, 403, 429):
            with patch.object(geo, '_read', side_effect=HTTPError('test', code, '', {}, None)) as fetch:
                data = geo.run_batch([CAD, OTHER], self.path)
            self.assertEqual(data['error'], 'HTTP_' + str(code))
            self.assertEqual(data['attempted'], 1)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(json.loads(self.path.read_text())['items'], {})

    def test_timeout_preserves_only_checked_records(self):
        with patch.object(geo, 'get_parcel', side_effect=[sample(), TimeoutError()]):
            result = geo.run_batch([CAD, OTHER, THIRD], self.path)
        self.assertEqual(result['error'], 'TIMEOUT')
        self.assertEqual(list(result['items']), [CAD])
        self.assertEqual(result['attempted'], 2)

    def test_root_pin_and_invalid_input(self):
        with patch.object(geo, '_read', return_value=ssl.DER_cert_to_PEM_cert(b'bad').encode()):
            with self.assertRaises(ssl.SSLError):
                geo._russian_root()
        with patch.object(geo, '_read') as fetch:
            with self.assertRaises(ValueError):
                geo.get_parcel(CAD + '&url=x')
            self.assertFalse(fetch.called)

    def test_verified_root_only_for_unknown_issuer(self):
        cert = ssl.SSLCertVerificationError('test')
        cert.verify_code = 62
        with patch.object(geo, '_read', side_effect=cert), patch.object(geo, '_russian_root') as root:
            self.assertEqual(geo.run_batch([CAD], self.path)['error'], 'TLS')
            self.assertFalse(root.called)
        cert.verify_code = 19
        with patch.object(geo, '_read', side_effect=[cert, json.dumps(sample())]) as fetch, \
                patch.object(geo, '_russian_root', return_value=object()) as root:
            self.assertEqual(geo.get_parcel(CAD), sample())
            root.assert_called_once()
            self.assertEqual(fetch.call_args[0][0], 'nspd.gov.ru')
            self.assertIs(fetch.call_args[0][2], root.return_value)


if __name__ == '__main__':
    unittest.main()
