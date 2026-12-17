"""Offline notification tests. All records here are synthetic."""
from copy import deepcopy
import datetime as dt
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

import alerts

NS = '{http://www.w3.org/2005/Atom}'
SAMPLE = {
    'ts': int(dt.datetime(2026, 12, 18, 1, 15, tzinfo=alerts.TYUMEN).timestamp()),
    'rows': [dict(id='100', cad='00:00:0000000:1', city='Город', state='Проверить', rank=1,
                  etp='https://torgi.cdtrf.ru/trades/100', status='приём заявок',
                  stamp='17.12.2026 23:12', end='24.02.2027 08:00')],
    'shortlist': [dict(id='100', tier='watch', start='20.01.2027 08:00', price=140805, target=321610)]
}


class Alerts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.data = deepcopy(SAMPLE)

    def render(self, events=1, entries=1):
        before = deepcopy(self.data)
        self.assertEqual(alerts.generate(self.data, self.out), dict(events=events, entries=entries))
        self.assertEqual(self.data, before)
        self.assertEqual({f.name for f in self.out.iterdir()}, {'alerts.ics', 'alerts.xml'})
        raw = (self.out / 'alerts.ics').read_bytes()
        for line in raw.split(b'\r\n'):
            self.assertLessEqual(len(line), 75)
            self.assertNotIn('\n', line.decode())
        calendar = raw.decode().replace('\r\n ', '')
        self.assertEqual(calendar.count('BEGIN:VEVENT\r\n'), events)
        self.assertEqual(calendar.count('BEGIN:VALARM\r\n'), 2*events)
        feed = ET.parse(self.out / 'alerts.xml').getroot()
        self.assertEqual(feed.tag, NS+'feed')
        items = feed.findall(NS+'entry')
        self.assertEqual(len(items), entries)
        return calendar, items

    def test_timezone_links_and_alarms(self):
        cal, items = self.render()
        for line in ('DTSTAMP:20261217T201500Z', 'DTSTART:20270120T050000Z',
                     'TRIGGER:-P1D', 'TRIGGER:-PT2H', 'STATUS:TENTATIVE'):
            self.assertIn(line+'\r\n', cal)
        summary = items[0].findtext(NS+'summary')
        for line in ('Только наблюдение. Выгода не подтверждена.', '321 610 ₽',
                     '20.01.2027 08:00 МСК', 'https://nspd.gov.ru/map?thematic=PKK&selectedCard='):
            self.assertIn(line, summary)
            self.assertIn(line, cal)
        self.assertEqual(items[0].find(NS+'link').get('href'), alerts.BASE+'#lot-100')

    def test_no_calendar_when_uncertain_or_past(self):
        for change in (dict(stamp='17.12.2026 21:00'), dict(stamp='17.12.2026 23:16'),
                       dict(status='объявлено'), dict(status='статус уточнить'),
                       dict(etp=''), dict(stamp=None)):
            self.data['rows'][0] = dict(SAMPLE['rows'][0], **change)
            _, items = self.render(0, 1)
            self.assertIn('Нет свежего подтверждения', items[0].findtext(NS+'summary'))
        self.data = deepcopy(SAMPLE)
        for start in ('20.01.2027', '17.12.2026 23:15', '16.12.2026 08:00'):
            self.data['shortlist'][0]['start'] = start
            self.render(0, 1)

    def test_only_live_valid_candidates(self):
        for change in (dict(archiveAt='вчера'), dict(end='17.12.2026 23:15'), dict(state='Риск'),
                       dict(rank=5), dict(status='завершено'), dict(decision={'result':'skip'}),
                       dict(cad='72:19:0000000:455'), dict(cad='00:00:0000000:1\r\nACTION:AUDIO')):
            self.data['rows'][0] = dict(SAMPLE['rows'][0], **change)
            self.render(0, 0)
        self.data = deepcopy(SAMPLE)
        for change in (dict(start='31.02.2027'), dict(start='24.02.2027 08:00'), dict(id='99'),
                       dict(price=150001), dict(price=float('inf')), dict(price=0), dict(tier='skip')):
            self.data['shortlist'][0] = dict(SAMPLE['shortlist'][0], **change)
            self.render(0, 0)
        del self.data['shortlist']
        self.render(0, 0)

    def test_stable_deduplication(self):
        def ids():
            cal, items = self.render()
            return next(s for s in cal.splitlines() if s.startswith('UID:')), items[0].findtext(NS+'id')
        initial = ids()
        self.data['rows'].append(dict(self.data['rows'][0], id='101'))
        self.data['shortlist'].insert(0, dict(self.data['shortlist'][0], id='101'))
        self.data['ts'] += 86400
        self.data['rows'][1]['stamp'] = '18.12.2026 23:10'
        self.assertEqual(ids(), initial)
        self.data['shortlist'][0]['start'] = '25.01.2027 08:00'
        self.assertNotEqual(ids(), initial)

    def test_no_private_fields_or_calendar_injection(self):
        self.data['rows'][0].update(city='X\r\nATTENDEE:trap', desc='private', etp='https://example.org/private')
        cal, items = self.render()
        for token in ('private', 'ATTENDEE', 'trap'):
            self.assertNotIn(token, cal)
            self.assertNotIn(token.encode(), ET.tostring(items[0]))
        self.assertEqual(alerts.ical_text('a,;\\\r\nb'), r'a\,\;\\\nb')


if __name__ == '__main__':
    unittest.main()
