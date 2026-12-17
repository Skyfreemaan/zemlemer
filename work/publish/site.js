'use strict';
const data=JSON.parse(document.getElementById('data').textContent), rev='REVISION_ID';
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const num=n=>n.toLocaleString('ru-RU',{maximumFractionDigits:2});
const money=n=>n==null?'Уточнить':num(n)+' ₽';
const link=(url,label)=>url?'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(label)+'</a>':'';
const cadURL=c=>'https://nspd.gov.ru/map?thematic=PKK&selectedCard='+encodeURIComponent('undefined,undefined,'+c);
const epoch=s=>s?Date.parse(s.slice(0,10).split('.').reverse().join('-')+'T'+(s.slice(11)||'23:59')+':00+03:00'):Infinity;
const now=()=>Date.now();
const expired=a=>epoch(a.end)<=now();
const checks=a=>a.bids!=null, openAtCheck=a=>a.status==='приём заявок'&&!expired(a);
const rows=data.rows, archive=data.archive||[], count=fn=>rows.filter(fn).length;
const stale=()=>now()-data.ts*1000>30*3600*1000;
let saved=new Set(), storageOK=true;
try{saved=new Set(JSON.parse(localStorage.getItem('zemlemer-lots')||'[]'))}catch{storageOK=false}
const tabs=[
 ['Все лоты',()=>true],
 ['Приоритет',a=>a.rank<2&&!expired(a)],
 ['Сверить точку',a=>a.rank===2],
 ['Без проверки',a=>a.rank===3||a.rank===6],
 ['Отсев',a=>a.rank===5],
 ['Избранное',a=>saved.has(a.id)]
];
if(archive.length)tabs.push(['Архив',()=>true]);
const dayLabel=iso=>iso?iso.split('-').reverse().join('.'):'';
const assessment=a=>a.decision?.result||'unknown';
const activeEvidence=a=>a.nspd?.boundary&&a.nspd.day;
const passed=a=>['screened','review'].includes(assessment(a))&&!expired(a)&&now()-epoch(a.stamp)>=0&&now()-epoch(a.stamp)<=3600000;
const labels={skip:'Пропустить',unknown:'Недостаточно данных',track:'Наблюдать',screened:'Проверить документы',review:'К рассмотрению'};
const reasons={offset:'Расхождение координат более 100 м',risk:'Есть признаки риска',ended:'Приём завершён',border:'Нужен контур НСПД',typeArea:'Сверить площадь и назначение',location:'Проверить окружение и подъезд',prices:'Нужно 3 аналога Авито',variance:'Слишком большой разброс цен',auction:'Обновить статус ЭТП',price:'Проверить подходящий этап',documents:'Сверить права, проезд, ЕФРСБ и задаток'};
function verdict(a){
  const code=assessment(a);
  if(a.archiveAt)return 'Архив';
  if(expired(a))return 'Срок прошёл';
  if((code==='review'||code==='screened')&&!passed(a))return 'Обновить проверку';
  if(code==='track'&&stale())return 'Обновить проверку';
  return labels[code];
}
function evidencePanel(a){
  const r=a.registry,g=a.nspd,d=a.decision||{},place=r?.locality||a.locality;
  const blockers=(d.gaps||[]).map(k=>reasons[k]).filter(Boolean);
  const title='<div class="spread"><b>'+esc(verdict(a))+'</b><small>'+esc(place||a.cad)+'</small></div>';
  const terms=d.target?'<div class="goal"><div><small>Покупка по графику</small><b>'+money(d.price)+'</b></div><div><small>Продажа для 2×</small><b>'+money(d.target)+'</b></div><div><small>Нужная медиана объявлений</small><b>'+money(d.neededAsk)+'</b></div></div><small>При расходах 20 000 ₽ и скидке покупателю 15%. Эти суммы показывают цель. Рыночную цену подтверждают отдельно.</small>':'';
  const geometry=g?'<p><b>НСПД · '+esc(dayLabel(g.day))+'</b> · '+(g.boundary?'контур получен':'границы не подтверждены')+(g.area?' · '+num(g.area)+' м²':'')+(g.kind?' · '+esc(g.kind):'')+'</p>':'';
  const cad=r?'<p>'+link('https://torgiopen.ru/lot/'+r.id,'Кадастровые данные через Торги.Открыто')+' · '+esc(dayLabel(r.day))+(r.status?' · '+esc(r.status):'')+(r.area?' · '+num(r.area)+' м²':'')+(r.value?' · кадастровая стоимость '+money(r.value):'')+'</p>':'<p>Для этого номера нет дополнительных сведений от Торги.Открыто.</p>';
  const delta=r?.offset?'<p class="caution">Точка агрегатора отличается от точки НСПД на '+num(r.offset)+' км. Для оценки окружения выбрана точка НСПД.</p>':'';
  const offers=a.avito||[];
  const comps=offers.length?'<p><b>Авито · '+num(offers.length)+' сопоставимых предложений</b></p><div class="actions">'+offers.map(c=>link(c.url,money(c.price)+' за '+num(c.area/100)+' сот. · '+num(c.km)+' км · '+dayLabel(c.date))).join('')+'</div>':'<p>Нет подтверждённых сопоставимых объявлений Авито.</p>';
  const ask=a.asking?'<p>Медиана цен предложений в пересчёте на площадь участка — '+money(a.asking.median)+'. При торге 15% — '+money(a.asking.exit)+'. Цены фактических сделок неизвестны.</p>':'';
  const scenario=passed(a)&&d.scenarios?'<p>Расчётный предел покупки с учётом расходов · '+[1.5,2,3].map((n,i)=>num(n)+'× '+money(d.scenarios[i])).join(' · ')+'</p>'+(d.later?'<p>Этап для цели 2× · '+esc(d.later[0])+' · '+money(d.later[1])+'. Уточните время начала на площадке.</p>':''):'';
  const elsewhere=a.otherSales?.length?'<p>Другие прямые продажи поблизости. В расчёт по Авито не входят.</p><div class="actions">'+a.otherSales.map(c=>link('https://torgiopen.ru/lot/'+c.id,money(c.price)+' за '+num(c.area/100)+' сот. · '+num(c.km)+' км')).join('')+'</div>':'';
  return '<section class="verdict">'+title+(blockers.length?'<p>'+esc(blockers.join(' · '))+'</p>':'')+terms+'</section>'+geometry+cad+delta+localEvidence(a)+comps+ask+scenario+elsewhere;
}

const filters={sales:a=>!!(a.deals||a.localDeals||a.rrDeals),local:a=>!!(a.localDeals||a.rrDeals),registry:a=>!!a.registry,geo:a=>!!(a.checked||a.nspd),contour:activeEvidence,priceData:a=>!!a.asking,selected:passed,track:a=>assessment(a)==="track"&&!expired(a),budget:a=>a.price>0&&a.price<=150000,accept:openAtCheck,known:checks,zero:a=>a.bids===0,cut:a=>a.change==='цена снизилась',fresh:a=>a.change==='новый',review:a=>assessment(a)==='review'&&passed(a)};
const score=(a,key)=>key==='end'?epoch(a.end):a[key]??Infinity;
const numberOfCards=20;
let mode=0,page=0;
function message(s=''){
  const part=data.missing?.length?'Неполный охват. Нет полной выгрузки '+data.missing.join(', ')+'. В отборе только свежие данные.'+(archive.length?' Прошлые карточки вынесены в «Архив». ':' '):'';
  $('feedback').textContent=part+(stale()?'Данные старше 30 часов. Сверьте цену и статус на площадке. ':'')+s;
}
function overview(){
  if(window.innerWidth<=680)$('q').placeholder='Город, регион или номер участка';
  $('asof').textContent='Сводка за '+data.at+' · Тюмень';
  $('stats').innerHTML=[['Лотов в свежей сводке',rows.length],['Цена снизилась',count(filters.cut)],['Приоритет по месту',count(tabs[1][1])],['К рассмотрению',count(filters.review)]].map(([label,n])=>'<div><b>'+num(n)+'</b><span>'+label+'</span></div>').join('');
  $('summary').textContent=(count(filters.review)?'Перед подачей заявки сверьте условия на ЭТП. ':'Полностью проверенных вариантов пока нет. ')+
    'По '+num(count(checks))+' из '+num(rows.length)+' лотов площадки показали число заявок.';
  $('coverage').textContent='Probankrot · '+(data.read?num(data.read)+' записей':'не проверен')+'. Торги.Открыто · '+(data.api?num(data.api)+' записей':'не проверено')+'. Выборки могут пересекаться. Сверено по номеру в НСПД вручную — '+count(a=>a.checked)+'. '+(data.unavailable?.length?'Автоматическая проверка неполная для следующих источников — '+data.unavailable.join(', ')+'. ':'')+'Счётчик заявок относится ко всему лоту на момент чтения и может запаздывать. Количество допущенных участников по нему определить нельзя.';
  const audit=[['sales','Цены сделок',count(filters.sales)],['local','В том же квартале',count(filters.local)],['registry','Кадастровые сведения',count(a=>a.registry)],['geo','Точка НСПД',count(a=>a.checked||a.nspd)],['contour','Границы НСПД',count(activeEvidence)],['priceData','Сравнение с Авито',count(a=>a.asking)],['selected','Прошли расчёт 2×',count(passed)]];
  $('audit').innerHTML=audit.map(([k,label,n])=>'<button data-check="'+k+'">'+label+' <b>'+num(n)+'</b></button>').join('');
  $('audit').onclick=e=>{const btn=e.target.closest('[data-check]');if(!btn)return;$('filter').value=btn.dataset.check;$('q').value='';$('kind').value='';mode=page=0;draw();$('heading').scrollIntoView()};
  const coverage=$('sourceStatus');
  if(coverage){
    const labels=(data.unavailable||[]).filter(label=>label!=='Авито');
    coverage.textContent=((data.unavailable||[]).includes('Авито')?'Подтверждённой ленты Авито нет. ':'')+(labels.length?'Не удалось полностью проверить — '+labels.join(', ')+'.':'');
  }
  message();
}
function tabButtons(){
  $('tabs').innerHTML=tabs.map(([label,fn],i)=>'<button data-tab="'+i+'" aria-pressed="'+(mode===i)+'">'+label+' · '+num(i===6?archive.length:count(fn))+'</button>').join('');
}
function auction(a){
  if(a.archiveAt)return '<p class="caution">Архив за '+esc(a.archiveAt)+' по Тюмени. Статус и цены требуют проверки на площадке.</p>';
  const bids=checks(a)?'Заявок по лоту · '+num(a.bids):'Число заявок неизвестно';
  const proof=a.stamp?' · '+link(a.etp,a.platform)+' · '+esc(a.stamp)+' МСК · '+esc(a.status):'';
  const t=a.terms;
  const terms=t?'<p>Этап '+esc(t.from)+' — '+esc(t.until)+' МСК · '+money(t.price)+' · задаток '+money(t.deposit)+' до '+esc(t.depositDue||'уточнения срока на ЭТП')+'</p>':'';
  let fit=a.fit&&!expired(a)?'<p>Этап в пределах бюджета на дату сводки · <b>'+esc(a.fit[0])+' · '+money(a.fit[1])+'</b>. Сверьте время и приём заявок на ЭТП.</p>':'';
  return '<p><b>'+bids+'</b>'+proof+'</p>'+fit+terms;
}
function locationInfo(a){
  const tiles=[['До автодороги',a.road==null?'Нет данных':'≈ '+num(a.road)+' м'],['Строения в 250 м',a.buildings==null?'—':num(a.buildings)],['Деревья в 50 м · 2021',a.trees==null?'—':num(a.trees)+'%'],['Аналоги Авито',num(a.avito?.length||0)+' из 3']];
  const m=a.checked?'Точка сверена в НСПД '+a.checked.split('-').reverse().join('.')+'.':a.verified?'Есть координаты по кадастру.':a.point?'Точка из агрегатора, нужна сверка в НСПД.':'Точка участка не подтверждена.';
  return '<div class="metrics">'+tiles.map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')+'</div><small>'+esc(m)+(a.asof?' Расчёт окружения от '+esc(a.asof.split('-').reverse().join('.'))+'.':'')+' Уточните границы, права и проезд.</small>'+
    (a.warnings?'<p class="caution">'+esc(a.warnings.join(' · '))+'</p>':'');
}
function calculator(a){
  const start=a.fit?.[1]??a.price??a.floor??'';
  const table=a.stages?'<div class="scroll"><table><thead><tr><th>Этап</th><th>Покупка</th><th>Продажа 1,5×</th><th>2×</th><th>3×</th></tr></thead><tbody>'+a.stages.map(([when,price])=>'<tr><td>'+esc(when)+'</td><td>'+money(price)+'</td>'+[1.5,2,3].map(n=>'<td>'+money((price+20000)*n)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div><small>В таблице учтены расходы 20 000 ₽. Даты ориентировочные, время МСК.</small>':'';
  return '<details class="more"><summary>'+(table?'График снижения и расчёт перепродажи':'Расчёт перепродажи')+'</summary>'+
    '<div class="calc"><label>Покупка, ₽<input class="buy" type="number" step="any" min="0" value="'+start+'"></label><label>Расходы, ₽<input class="cost" type="number" step="any" min="0" value="20000"></label></div><p class="answer"></p><small>Целевые цены продажи до налогов. Реальная цена зависит от спроса.</small>'+table+'</details>';
}
function compute(el){
  const cost=el.querySelector('.cost').valueAsNumber,buy=el.querySelector('.buy').valueAsNumber;
  el.querySelector('.answer').textContent=buy>0&&cost>=0&&Number.isFinite(buy+cost)?[1.5,2,3].map(n=>num(n)+'× за '+money((buy+cost)*n)).join('  ·  '):'Укажите цену покупки и расходы.';
}
function sources(a){
  const api=a.id.includes('-');
  let links=link(api?'https://torgiopen.ru/lot/'+a.id:'https://www.probankrot.ru/node/'+a.id,api?'Торги.Открыто':'Probankrot № '+a.id)+link(a.etp,a.platform)+link(a.fed,'ЕФРСБ')+link(cadURL(a.cad),'Участок в НСПД');
  if(a.point){
    const [lat,lon]=a.point;
    links+=link('https://yandex.ru/maps/?l=sat&ll='+lon+','+lat+'&z=17&pt='+lon+','+lat,'Спутниковый снимок')+
    link('https://www.openstreetmap.org/?mlat='+lat+'&mlon='+lon+'#map=17/'+lat+'/'+lon,'Дороги и застройка');
  }
  const place=[a.region,a.registry?.locality||a.locality||a.city,a.kind].filter(Boolean).join(' ');
  const nearby=['cian.ru','farpost.ru','realty.yandex.ru'].map((host,i)=>link('https://yandex.ru/search/?text='+encodeURIComponent('site:'+host+' купить земельный участок '+place),['Циан','FarPost','Яндекс Недвижимость'][i]+' · поиск')).join('');
  return '<div class="actions">'+links+nearby+link('https://www.avito.ru/rossiya/zemelnye_uchastki?q='+encodeURIComponent([a.region,a.registry?.locality||a.locality||a.city,a.kind].filter(Boolean).join(' ')),'Поиск на Авито')+'</div>';
}
function card(a,expanded){
  const end=expired(a),star=saved.has(a.id);
  const previousState=a.archiveAt?'Архив · '+a.archiveAt.slice(0,10):end?'Срок прошёл':a.rank===5?'Отсев':a.state==='К рассмотрению'&&stale()?'Проверить':a.state;
  const state=a.archiveAt?previousState:verdict(a);
  const location=a.city?' · '+esc(a.city)+(a.km!=null?' в '+num(a.km)+' км':''):'';
  const place=a.archiveAt?'Предыдущая сводка':a.rank<2?'Приоритет по месту':a.rank===2?'Сверить точку':a.rank===5?'Риски по месту или лоту':'Место не проверено';
  const title=esc(a.region)+' · '+esc(a.kind||'ВРИ не указан');
  return '<details class="lot" data-id="'+a.id+'" '+(expanded?'open':'')+'><summary><div><b class="title">'+title+'</b><small>'+link(cadURL(a.cad),a.cad)+(a.area?' · '+num(a.area/100)+' сот.':'')+'</small><small>'+place+location+'</small></div>'+
    '<div><b>'+money(a.price)+'</b><small>Цена по источнику</small></div><div><b>'+money(a.floor)+'</b><small>Минимум по графику</small></div>'+
    '<div class="status"><span class="tag '+(end||a.rank===5||a.state==='Риск'?'bad':a.rank<2?'good':'')+'">'+esc(state)+'</span><small>'+(a.end?'До '+esc(a.end)+' МСК':'Срок уточняется')+'</small></div><span class="arrow"></span></summary>'+
    '<div class="body"><div class="spread"><p>Участок '+link(cadURL(a.cad),a.cad)+(a.area?' · '+num(a.area)+' м²':'')+(a.change?' <span class="change">'+esc(a.change)+'</span>':'')+'</p><button class="fav" aria-label="В избранное" aria-pressed="'+star+'">'+(star?'★':'☆')+'</button></div>'+
    (a.archiveAt?'':evidencePanel(a)+locationInfo(a))+auction(a)+sources(a)+(a.archiveAt?'':calculator(a))+'</div></details>';
}
function draw(){
  tabButtons();
  const q=$('q').value.trim().toLowerCase(),kind=$('kind').value, filter=filters[$('filter').value], order=$('order').value;
  if(!tabs[mode])mode=0;
  $('q').placeholder=mode===6?'Поиск в архиве':window.innerWidth<=680?'Город, регион или номер участка':'Регион, город, кадастровый номер или лот';
  const items=(mode===6?archive:rows).filter(a=>tabs[mode][1](a)&&(!filter||filter(a))&&(!kind||a.kind===kind)&&(!q||[a.cad,a.region,a.id,a.city,a.kind,a.registry?.locality,a.locality].join(' ').toLowerCase().includes(q)));
  if(order!=='normal')items.sort((a,b)=>score(a,order)-score(b,order));
  const pages=Math.ceil(items.length/numberOfCards);
  page=Math.min(page,Math.max(0,pages-1));
  for(const btn of $('audit').querySelectorAll('button'))btn.setAttribute('aria-pressed',String(btn.dataset.check===$('filter').value));
  $('heading').textContent=(mode===6?'Архив · ':'Участки · ')+num(items.length);
  $('list').innerHTML=items.slice(page*numberOfCards,(page+1)*numberOfCards).map(a=>card(a,items.length===1||mode===1)).join('')||'<div class="empty">Лотов по этим условиям нет. <button data-reset>Сбросить фильтры</button></div>';
  $('list').querySelectorAll('.more').forEach(compute);
  $('pages').innerHTML=pages>1?'<button data-delta="-1" '+(page===0?'disabled':'')+'>Назад</button><span>'+(page+1)+' из '+pages+'</span><button data-delta="1" '+(page===pages-1?'disabled':'')+'>Далее</button>':'';
}
$('tabs').onclick=e=>{if(e.target.dataset.tab!=null){mode=+e.target.dataset.tab;page=0;draw()}};
$('pages').onclick=e=>{if(e.target.dataset.delta){page+=+e.target.dataset.delta;draw();$('heading').scrollIntoView()}};
$('list').onclick=e=>{
  const btn=e.target.closest('button');
  if(!btn)return;
  if(btn.hasAttribute('data-reset')){for(const id of ['q','filter','kind'])$(id).value='';page=mode=0;draw();return}
  if(!btn.classList.contains('fav'))return;
  const id=btn.closest('.lot').dataset.id;
  saved.has(id)?saved.delete(id):saved.add(id);
  try{localStorage.setItem('zemlemer-lots',JSON.stringify([...saved]))}catch{storageOK=false}
  if(!storageOK)message('Избранное доступно только до закрытия страницы.');
  btn.setAttribute('aria-pressed',String(saved.has(id)));
  btn.textContent=saved.has(id)?'★':'☆';tabButtons();if(mode===5)draw();
};
$('list').oninput=e=>{if(e.target.closest('.more'))compute(e.target.closest('.more'))};
for(const id of ['q','filter','kind','order'])$(id).oninput=()=>{page=0;if(id==='q'&&mode!==6)mode=0;draw()};
$('about').onclick=()=>{$('method').open=true};
const historyKey='zemlemer-view';
function restore(){
  let s;
  try{s=JSON.parse(sessionStorage.getItem(historyKey));sessionStorage.removeItem(historyKey)}catch{}
  if(s&&Date.now()-s.at<120000&&s.revision===rev){
    for(const k of ['q','filter','kind','order'])$(k).value=s.fields[k];
    page=s.page;mode=s.mode;draw();
    for(const el of document.querySelectorAll('.lot')){
      const prev=s.open.find(item=>item.id===el.dataset.id);
      if(!prev)continue;
      el.open=true;
      if(prev.calc&&el.querySelector('.more')){const calc=el.querySelector('.more');calc.open=true;calc.querySelector('.buy').value=prev.buy;calc.querySelector('.cost').value=prev.cost;compute(calc)}
    }
    window.scrollTo(0,s.top);message('Загружена новая сводка.');
  }else draw();
}
let checking=false,manualRequested=false;
async function sync(manual=false){
  if(manual)manualRequested=true;
  if(checking)return;
  checking=true;
  try{
    if(location.protocol==='file:'){if(manual)location.reload();return}
    const res=await fetch('./revision.json?t='+Date.now(),{cache:'no-store',signal:globalThis.AbortSignal?.timeout?.(12000)});
    if(!res.ok)throw Error();
    const meta=await res.json();
    if(meta.revision===rev||meta.ts<data.ts){message(manualRequested?'У вас последняя опубликованная сводка.':'');return}
    if(!/^[a-f0-9]{20}$/.test(meta.revision))throw Error();
    const params=new URLSearchParams(location.search);
    const retry=params.get('v')===meta.revision;
    if(retry && now()-Number(params.get('t'))<240000 && !manualRequested){message('Новый выпуск загружается на сервер. Повторим проверку через 5 минут.');return}
    const fields=Object.fromEntries(['q','filter','kind','order'].map(k=>[k,$(k).value]));
    const open=[...document.querySelectorAll('.lot[open]')].map(el=>({id:el.dataset.id,calc:!!el.querySelector('.more')?.open,buy:el.querySelector('.buy')?.value,cost:el.querySelector('.cost')?.value}));
    try{sessionStorage.setItem(historyKey,JSON.stringify({revision:meta.revision,at:now(),fields,mode,page,open,top:window.scrollY}))}catch{}
    location.replace('./?v='+meta.revision+(retry?'&t='+now():''));
  }catch{message('Не удалось проверить обновление. Показана сводка за '+data.at+' по Тюмени.')}
  finally{checking=false;manualRequested=false}
}
$('refresh').onclick=()=>sync(true);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync()});
setInterval(()=>{if(!document.hidden)sync()},300000);
/*picks.js*/
overview();restore();picksPanel();openFromUrl();
let priorScreened=count(passed),priorStale=stale();
setInterval(()=>{
  if(!document.hidden&&(count(passed)!==priorScreened||priorStale!==stale())){
    priorScreened=count(passed);priorStale=stale();picksPanel();overview();draw();
  }
},60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){picksPanel();overview()}});
if(location.protocol==='https:'&&new URLSearchParams(location.search).get('v')!==rev)sync();
