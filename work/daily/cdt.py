from public_api import *
out=root/'cdt'
out.mkdir(exist_ok=True)
def check():
 rows=etp_targets(merge(lots())['active'])
 seen=set()
 for a in rows:
  url=a.get('origin') or ''
  if not re.fullmatch(r'https://torgi\.cdtrf\.ru/trades/\d+',url):continue
  if (url,a['cad']) in seen:continue
  seen.add((url,a['cad']))
  try:
   res=s.get(url,timeout=(8,18));res.raise_for_status()
   txt=' '.join(soup(res.content,'html.parser').stripped_strings).replace('\xa0',' ')
   if not re.search(r'(?<![\d:])'+re.escape(a['cad'])+r'(?![\d:])',txt):continue
   counts=re.findall(r'Всего подано заявок:\s*(\d+)\b',txt)
   status='завершено' if re.search('Торги завершены|Торги состоялись|Торги отменены|Торги не состоялись|Договор заключ[её]н с единственным участником',txt[-1800:],re.I) else 'приём заявок' if 'Участники могут подавать заявки' in txt else 'проверить'
   periods=re.findall(r'Начало периода ([0-9.]+ [0-9:]+) Конец периода ([0-9.]+ [0-9:]+) Цена лота ([0-9 ,]+) ₽',txt)
   f=out/(url.split('/')[-1]+'.out')
   save(f,dict(cad=a['cad'],url=url,status=status,count=counts[0] if len(counts)==1 else None,periods=periods,stamp=dt.datetime.now(today.tzinfo).strftime('%d.%m.%Y %H:%M')))
   print(url,status,flush=True)
   time.sleep(1)
  except Exception as e:save(out/'error.info',dict(why=type(e).__name__));break
if __name__=='__main__':check()
