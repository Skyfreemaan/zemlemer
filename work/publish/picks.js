const picks=data.shortlist||[];
function localEvidence(a){
  const r=a.deals,l=a.localDeals,t=a.rrDeals,ref=data.dealSource;
  const rate=a.decision?.price&&a.area?Math.round(a.decision.price*100/a.area):null;
  const details=[];
  for(const [key,field,name] of [['dealSource','deals','Район'],['localSource','localDeals','Архив'],['rrSource','rrDeals','Росреестр']]){
    if(a[field]&&data[key]?.cached)details.push('<small>'+name+' · сохранены данные от '+esc(dayLabel(data[key].checked))+'. Повторное получение не удалось.</small>');
  }
  if(rate)details.push('<div class="priceLine"><span>На выбранном этапе</span><strong>'+money(rate)+' за сотку</strong></div>');
  if(t){
    details.push('<div class="priceLine"><span>Квартал '+esc(t.block)+' · '+esc(data.rrSource?.period)+' · сделок '+num(t.n)+'</span><strong>'+(t.median?money(t.median)+' за сотку':'Мало данных')+'</strong></div>');
    if(t.median)details.push('<small>Средние 50% сделок · '+money(t.q1)+' – '+money(t.q3)+' за сотку.'+(t.highDispersion?' Сильный разброс цен.':'')+'</small>');
  }
  if(l){
    details.push('<div class="priceLine"><span>Квартал '+esc(a.cad.split(':').slice(0,3).join(':'))+' · архив · записей '+num(l.count)+'</span><strong>'+(l.count>=3&&l.p50?money(l.p50)+' за сотку':'Мало данных')+'</strong></div>');
    details.push('<small>'+esc(dayLabel(l.from))+' – '+esc(dayLabel(l.until))+' · '+num(l.areaMin/100)+' – '+num(l.areaMax/100)+' сот. · '+money(l.minPrice)+' – '+money(l.maxPrice)+' за участок.'+(l.wideSpread?' Разброс цены за сотку выше 2×.':'')+(!l.comparable?' Назначение не подтверждено.':'')+'</small>');
  }
  if(r&&ref){
    details.push('<div class="priceLine"><span>Район '+esc(r.district)+' · '+esc(a.kind)+' · сделок '+num(r.n)+'</span><strong>'+money(r.median)+' за сотку</strong></div>');
    details.push('<small>'+esc(ref.period)+' · средние 50% сделок от '+money(r.q1)+' до '+money(r.q3)+' за сотку.'+(r.highDispersion?' Сильный разброс цен.':'')+'</small>');
  }
  if(!(l||t||r))return '';
  return '<section class="history"><b>Цены зарегистрированных сделок</b>'+details.join('')+
    '<p>В сделке с домом стоимость земли могла определяться расчётным путём. Для садовых участков в выборку также входит огородничество. Состояние, сети и проезд у соседей могут отличаться.</p></section>';
}
function picksPanel(){
  const ref=data.dealSource;
  if(ref&&/^10\.5281\/zenodo\.\d+$/.test(ref.doi))$('dealCredit').innerHTML='К. А. Мурашев, Yavanna, DigitalPM. Источник сведений — Росреестр. '+link('https://doi.org/'+ref.doi,ref.version+' · DOI '+ref.doi)+' · '+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')+'. Цены пересчитаны в ₽ за сотку. Проверено '+dayLabel(ref.checked)+'.';
  const target=$('picks');
  const log=data.remote;
  const provider=log?.day?'Дополнительная проверка НСПД · '+esc(dayLabel(log.day))+
     (log.error==='UNAVAILABLE'?' · нет свежего ответа от Sourcecraft.':
        ' · запросов '+num(log.attempted)+' · контуров '+num(log.contours)+
        (log.error?' · остановлена ('+esc(log.error.replace('_',' '))+').':'.')):'';
  $('extraGeo').innerHTML=provider?provider+' '+link('https://sourcecraft.dev/skyfreemaan/zemlemer-nspd','Журнал'):'';

  const candidates=picks.map(p=>[p,rows.find(r=>r.id===p.id)]).filter(([p,r])=>r&&!expired(r)&&!stale());
  const ready=candidates.filter(([p,r])=>p.tier!=='watch'&&passed(r));
  const preview=candidates.filter(([p,r])=>p.tier==='watch'||!passed(r));
  function line([p,a],i){
    const screened=p.tier!=='watch'&&passed(a);
    const zone=a.registry?.locality||a.locality||a.region;
    const where=zone===a.region?a.city:zone+' · '+a.city;
    const stats=a.rrDeals?.median&&!a.rrDeals.highDispersion?[a.rrDeals.median,'Квартал, за сотку']:
      a.localDeals?.count>=3&&a.localDeals.comparable&&!a.localDeals.wideSpread?[a.localDeals.p50,'Архив квартала, за сотку']:
      a.deals?[a.deals.median,'Район, за сотку']:null;
    const detail=screened?'<b>'+money(p.profit)+'</b><small>Потенциал до налогов · '+num(p.multiple)+'×</small>':
      stats?'<b>'+money(stats[0])+'</b><small>'+stats[1]+'</small>':'<b>Нет оценки</b><small>Нужны аналоги</small>';
    const flags=[];
    if(!a.nspd?.boundary)flags.push('нет контура');
    if(a.localDeals?.wideSpread||a.rrDeals?.highDispersion)flags.push('разброс цен');
    if(!a.asking)flags.push('нет 3 объявлений');
    if(!openAtCheck(a))flags.push('сверить ЭТП');
    if(p.tier!=='watch'&&!passed(a))flags.push('обновить статус');
    if(screened)flags.push('лимит 2× '+money(p.cap));
    return '<div class="pick"><span class="rank">'+(i+1)+'</span><div class="spot"><a href="#lot-'+esc(a.id)+'">'+esc(where)+'</a>'+
      '<small>'+esc(a.kind)+' · '+num(a.area/100)+' сот. · '+link(cadURL(a.cad),a.cad)+'</small>'+
      '<small>До дороги '+num(a.road)+' м · строений '+num(a.buildings)+' · деревья '+num(a.trees)+'%</small></div>'+
      '<div><b>'+money(p.price)+'</b><small>'+esc(p.start)+(p.start.length===16?' МСК':' · по графику')+'</small></div>'+
      '<div><b>'+money(Math.round(100*p.price/a.area))+'</b><small>Покупка за сотку</small></div><div>'+detail+'</div>'+
      '<a class="openPick" href="#lot-'+esc(a.id)+'" aria-label="Открыть лот '+esc(a.cad)+'">↗</a>'+
      (flags.length?'<small class="needs">'+esc(flags.join(' · '))+'</small>':'')+'</div>';
  }
  target.innerHTML='<div class="panelHead"><h2>Подборка дня</h2><div class="subscriptions"><a href="webcal://skyfreemaan.github.io/zemlemer/alerts.ics">Подписаться на календарь</a><a href="./alerts.xml">Лента Atom</a></div></div>'+
    (ready.length?'<h3>Прошли расчёт 2× · '+ready.length+'</h3>'+ready.map(line).join(''):'<p class="muted">'+(stale()?'Сводка старше 30 часов. Список появится после обновления.':'Пока нет лотов со свежей проверкой, для которых расчёт показывает 2×.')+'</p>')+
    (preview.length?'<h3>Наблюдать · '+preview.length+'</h3><p class="muted">Выгода не подтверждена. Сравнение за сотку помогает выбрать, что проверить в первую очередь.</p>'+preview.map(line).join(''):'')+
    '<details class="subhelp"><summary>Как устроена подборка и напоминания</summary><p>До 10 разных участков. Сначала идут проверенные по цене варианты с большим расчётным множителем. Для наблюдения важны свежий статус ЭТП, точка НСПД, цены сделок и расстояние до города. Если подходящих лотов мало, остальные позиции оставляем пустыми.</p>'+
    '<p>Для будущих этапов с точным временем и проверенным приёмом заявок календарь содержит напоминания за сутки и за два часа. Один раз подпишитесь на <a href="./alerts.ics">адрес календаря</a> и разрешите уведомления в своём приложении. Импорт файла даёт только разовую копию. Частота синхронизации и поддержка напоминаний зависят от приложения.</p><p>Событий в выпуске — '+num(data.alerts?.events||0)+'. Лента Atom включает всю подборку. Сверяйте сроки задатка с условиями ЭТП.</p></details>';
}
function openFromUrl(){
  const id=location.hash.match(/^#lot-([a-f0-9-]{1,36})$/)?.[1];
  if(!id)return;
  const record=rows.find(a=>a.id===id)||archive.find(a=>a.id===id);
  if(!record){message('Этого лота больше нет в сводке. Проверьте статус на ЭТП.');return}
  mode=record.archiveAt?6:0;page=0;
  $('kind').value=$('filter').value='';$('q').value=id;draw();
  const el=Array.from(document.querySelectorAll('.lot')).find(a=>a.dataset.id===id);
  if(el){el.open=true;el.scrollIntoView?.({block:'start'});}
}
window.addEventListener('hashchange',openFromUrl);
$('picks').addEventListener('click',event=>{
  const href=event.target.closest('a')?.getAttribute('href');
  if(href?.startsWith('#lot-')&&href===location.hash)openFromUrl();
});
