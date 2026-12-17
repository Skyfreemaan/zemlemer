"""Generate read-only calendar and Atom subscriptions from the public shortlist."""
import datetime as dt
import hashlib
from pathlib import Path
import re
from urllib.parse import quote
import xml.etree.ElementTree as ET

BASE = 'https://skyfreemaan.github.io/zemlemer/'
MSK = dt.timezone(dt.timedelta(hours=3))
TYUMEN = dt.timezone(dt.timedelta(hours=5))
TITLE = 'Землемер · Этапы снижения цены'
CAD = r'[0-9]{2}:[0-9]{2}:[0-9]{5,8}:[0-9]{1,10}'
LOT = r'[0-9]{1,12}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}'
TIERS = {
    'watch': ('Наблюдать', 'Только наблюдение. Выгода не подтверждена.'),
    'screened': ('Сверить документы', 'Расчёт предварительный. Проверьте документы и ограничения.'),
    'review': ('К рассмотрению', 'Перепроверьте документы и актуальность оценки.'),
}


def instant(value):
    """Auction dates and ETP observations are in Moscow time. Never invent a clock time."""
    if not isinstance(value, str) or len(value) != 16:
        return None
    try:
        return dt.datetime.strptime(value, '%d.%m.%Y %H:%M').replace(tzinfo=MSK)
    except ValueError:
        return None


def money(price):
    return f'{price:,.2f}'.removesuffix('.00').replace(',', ' ').replace('.', ',') + ' ₽'


def cards(data, issued):
    rows = {r['id']: r for r in data['rows']}
    seen = set()
    for pick in data.get('shortlist', []):
        ident, tier = pick.get('id'), pick.get('tier')
        row = rows.get(ident)
        if not row or tier not in TIERS or not re.fullmatch(LOT, ident):
            continue
        cad = row['cad']
        start = pick.get('start')
        price = pick.get('price')
        end = instant(row.get('end'))
        if (not re.fullmatch(CAD, cad) or cad in seen or cad == '72:19:0000000:455'
                or row.get('archiveAt') or row.get('state') == 'Риск' or row.get('rank') == 5
                or row.get('status') == 'завершено' or row.get('decision', {}).get('result') == 'skip'
                or type(price) not in (int, float) or not 0 < price <= 150000
                or not end or end <= issued):
            continue
        begin = instant(start)
        if begin:
            if begin >= end:
                continue
            when = start + ' МСК'
        else:
            try:
                day = dt.datetime.strptime(start, '%d.%m.%Y').date()
            except (TypeError, ValueError):
                continue
            if len(start) != 10 or day > end.date():
                continue
            when = start + ' · время уточните на ЭТП'
        seen.add(cad)
        stamp = instant(row.get('stamp'))
        checked = (row.get('status') == 'приём заявок' and row.get('etp') and stamp
                   and stamp <= issued and stamp.astimezone(TYUMEN).date() == issued.date())
        label, note = TIERS[tier]
        city = row.get('city') or row.get('region') or ''
        # Text is drawn from allowlisted public fields only, never raw lot descriptions.
        if not re.fullmatch(r'[А-Яа-яЁё0-9 .()–—-]{1,90}', city):
            city = ''
        title = ' · '.join(filter(None, (label, city, cad, money(price))))
        parts = [note, f'Начало этапа по графику — {when}. Цена этапа {money(price)}.']
        target = pick.get('target')
        if type(target) in (int, float) and 0 < target < 10**12:
            parts.append(f'Для цели 2× нужна продажа за {money(target)}. Это расчётная цель.')
        if checked:
            parts.append(f'На {row["stamp"]} МСК площадка принимала заявки.')
        else:
            parts.append('Нет свежего подтверждения приёма заявок.')
        parts.append('Торги могут закончиться раньше. Проверьте статус, график и срок задатка на ЭТП.')
        parts.append('НСПД https://nspd.gov.ru/map?thematic=PKK&selectedCard=' + quote('undefined,undefined,' + cad))
        uid = hashlib.sha256(f'{cad}|{start}'.encode()).hexdigest()[:32]
        yield dict(uid=uid, title=title, body='\n'.join(parts), url=BASE+'#lot-'+ident,
                   begin=begin if checked and begin and issued < begin else None)


def ical_text(value):
    return (value.replace('\\', '\\\\').replace('\r', '').replace('\n', '\\n')
            .replace(',', '\\,').replace(';', '\\;'))


def fold(line):
    """RFC 5545 §3.1. Fold at 75 octets without splitting a UTF-8 character."""
    size = 0
    out = []
    for char in line:
        width = len(char.encode())
        if size + width > 75:
            out.append('\r\n ')
            size = 1
        out.append(char)
        size += width
    return ''.join(out)


def utc(at):
    return at.astimezone(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def calendar(events, issued):
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Zemlemer//Land auctions//RU',
             'CALSCALE:GREGORIAN', 'X-WR-CALNAME:'+TITLE,
             'REFRESH-INTERVAL;VALUE=DURATION:PT1H', 'X-PUBLISHED-TTL:PT1H']
    # A valid subscription still needs a component on a day without any events.
    if not events:
        lines.extend(['BEGIN:VTIMEZONE', 'TZID:Etc/UTC', 'BEGIN:STANDARD',
                      'DTSTART:19700101T000000', 'TZOFFSETFROM:+0000', 'TZOFFSETTO:+0000',
                      'TZNAME:UTC', 'END:STANDARD', 'END:VTIMEZONE'])
    for card in events:
        summary = ical_text(card['title'])
        lines.extend(['BEGIN:VEVENT', 'UID:'+card['uid']+'@skyfreemaan.github.io',
                      'DTSTAMP:'+utc(issued), 'SEQUENCE:'+str(int(issued.timestamp())//60),
                      'DTSTART:'+utc(card['begin']), 'STATUS:TENTATIVE', 'TRANSP:TRANSPARENT',
                      'SUMMARY:'+summary, 'URL:'+card['url'],
                      'DESCRIPTION:'+ical_text(card['body']+'\n'+card['url'])])
        for offset in ('-P1D', '-PT2H'):
            lines.extend(['BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:'+offset,
                          'DESCRIPTION:'+summary, 'END:VALARM'])
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ''.join(fold(line)+'\r\n' for line in lines).encode()


def atom(entries, issued):
    updated = issued.isoformat(timespec='seconds')
    feed = ET.Element('feed', xmlns='http://www.w3.org/2005/Atom')
    ET.SubElement(feed, 'title').text = TITLE
    ET.SubElement(feed, 'id').text = BASE+'alerts.xml'
    ET.SubElement(feed, 'updated').text = updated
    ET.SubElement(ET.SubElement(feed, 'author'), 'name').text = 'Землемер'
    ET.SubElement(feed, 'link', rel='self', href=BASE+'alerts.xml', type='application/atom+xml')
    ET.SubElement(feed, 'link', rel='alternate', href=BASE)
    for card in entries:
        item = ET.SubElement(feed, 'entry')
        ET.SubElement(item, 'id').text = BASE+'alerts.xml#'+card['uid']
        ET.SubElement(item, 'title').text = card['title']
        ET.SubElement(item, 'updated').text = updated
        ET.SubElement(item, 'link', rel='alternate', href=card['url'])
        ET.SubElement(item, 'summary', type='text').text = card['body']
    return ET.tostring(feed, encoding='utf-8', xml_declaration=True)


def generate(data, out: Path):
    # Derive everything from the snapshot, including on an offline re-publication.
    issued = dt.datetime.fromtimestamp(data['ts'], TYUMEN)
    entries = list(cards(data, issued))
    events = sorted((c for c in entries if c['begin']), key=lambda c: c['begin'])
    out.mkdir(exist_ok=True, parents=True)
    for name, body in [('alerts.ics', calendar(events, issued)), ('alerts.xml', atom(entries, issued))]:
        temp = out / (name+'.tmp')
        temp.write_bytes(body)
        temp.replace(out / name)
    return dict(events=len(events), entries=len(entries))
