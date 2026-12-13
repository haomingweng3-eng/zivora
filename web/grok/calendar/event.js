import ICAL from './ical.min.js';

const pad = v=>String(v).padStart(2,'0');
const clock = m=>pad(Math.floor(m/60))+':'+pad(m%60);
const drafts = new Map();

export async function mount(block,file,request,insertDraft) {
  const response = await request('/api/uploads/'+encodeURIComponent(file.id));
  if (!response.ok) return;
  const cal = new ICAL.Component(ICAL.parse(await response.text()));
  const events = cal.getAllSubcomponents('vevent');
  if (events.length!==1 || cal.hasProperty('method')) return;
  const event = new ICAL.Event(events[0]);
  if (event.isRecurring() || event.startDate.isDate || !event.uid?.startsWith('orca-') ||
      [event.startDate,event.endDate].some(d=>d.zone!==ICAL.Timezone.utcTimezone)) return;
  const start = event.startDate.toJSDate(), end = event.endDate.toJSDate();
  const local = d=>new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
  const original = {day:local(start).slice(0,10),at:start.getHours()*60+start.getMinutes(),mins:(end-start)/60000};
  if(original.mins<1 || original.at+original.mins>1440 || original.mins%1 || start.getSeconds()) return;
  const draft=drafts.get(file.id) || {...original};
  const card=document.createElement('section');
  card.className='z-event';
  card.innerHTML=`<header><strong></strong><button type="button">还原</button></header>
    <div class="place"></div>
    <div class="dates"><input aria-label="日期" type="date"><input type="time" aria-label="开始时间">–<input type="time" aria-label="结束时间"></div>
    <div class="track"><input aria-label="拖动改期，保留时长" type="range" min="0" step="1"></div>
    <div class="hours"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div>
    <footer><output></output><button>继续修改</button><button>下载 ICS</button></footer>`;
  const [day,from,to,slider]=card.querySelectorAll('input');
  const [reset,edit,save]=card.querySelectorAll('button');
  const output=card.querySelector('output');
  card.querySelector('strong').textContent=event.summary;
  card.querySelector('.place').textContent=[event.location,Intl.DateTimeFormat().resolvedOptions().timeZone].filter(Boolean).join(' · ');
  const date=m=>new Date(draft.day+'T'+clock(m===1440?0:m)+':00');
  function paint() {
    day.value=draft.day;from.value=clock(draft.at);to.value=clock((draft.at+draft.mins)%1440);
    slider.max=1440-draft.mins;slider.value=draft.at;
    slider.setAttribute('aria-valuetext',from.value+' – '+to.value);
    slider.style.setProperty('--length',draft.mins/14.4+'%');
    reset.hidden=Object.keys(original).every(k=>original[k]===draft[k]);
    output.textContent=draft.mins+' 分钟'+(reset.hidden?'':' · 已调整');
    drafts.set(file.id,draft);
  }
  slider.oninput=()=>{draft.at=Math.min(+slider.max,Math.round(+slider.value/15)*15);paint()};
  slider.onkeydown=e=>{
    if(!['ArrowLeft','ArrowRight'].includes(e.key)) return;
    e.preventDefault();draft.at=Math.min(+slider.max,Math.max(0,draft.at+(e.key==='ArrowLeft'?-15:15)));paint();
  };
  day.onchange=()=>{if(day.value) draft.day=day.value;paint()};
  from.onchange=to.onchange=e=>{
    const a=from.valueAsNumber/60000,b=to.valueAsNumber/60000;
    const length=e.target===from?draft.mins:(b===0?1440:b)-a;
    if(length>0 && a+length<=1440){draft.at=a;draft.mins=length;paint()}
    else {paint();output.textContent='请选同一天内的有效时段'}
  };
  reset.onclick=()=>{Object.assign(draft,original);paint()};
  edit.onclick=()=>insertDraft('请修改「'+event.summary+'」的日历文件（'+file.name+'），时间设为 '+draft.day+' '+from.value+'–'+to.value+'（'+Intl.DateTimeFormat().resolvedOptions().timeZone+'），保留其他信息，重新生成 ICS，不写入日历。');
  const utc=d=>ICAL.Time.fromJSDate(d,true);
  const sequence=event.sequence || 0;
  save.onclick=()=>{
    const first=date(draft.at),last=date(draft.at+draft.mins);
    if(draft.at+draft.mins===1440) last.setDate(last.getDate()+1);
    if(local(first)!==draft.day+'T'+from.value || last-first!==draft.mins*60000) {
      output.textContent='时区切换，请重选时间';return;
    }
    event.startDate=utc(first);event.endDate=utc(last);
    event.sequence=sequence+Number(!reset.hidden);
    events[0].updatePropertyWithValue('dtstamp',utc(new Date()));
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([cal.toString()+'\r\n'],{type:'text/calendar'}));
    link.download=event.summary+'.ics';link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  };
  paint();
  if (block.isConnected && block.dataset.calendar===file.id) block.append(card);
}
