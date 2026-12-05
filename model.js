export const iso=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
export const parse=d=>new Date(d+'T12:00:00');
export const today=()=>{const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(x=>[x.type,x.value]));return `${p.year}-${p.month}-${p.day}`};
export const add=(d,n)=>{const a=parse(d);a.setDate(a.getDate()+n);return iso(a)};
export const days=(a,b,limit=3660)=>{let out=[];for(let d=a;d<=b&&out.length<limit;d=add(d,1))out.push(d);return out};
export const num=x=>Number.isFinite(Number(x))?Number(x):0;
export const money=n=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0}).format(n);
export const label=d=>d?parse(d).toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'}):'—';
export const monthLabel=m=>parse(m+'-01').toLocaleDateString('en-IN',{month:'long',year:'numeric'});
export const profile=(s,id)=>s.profiles.find(p=>p.id===id)||{id:'',name:'Unassigned',color:'#64748b',rate:0,unit:'Day'};
export const academic=(s,i)=>i.type==='event'&&(i.forecast===true||(i.forecast!==false&&(/^academic-/.test(i.id)||profile(s,i.profile).type==='Academic')));
export const occurs=(i,d)=>{if(d<i.date||i.until&&d>i.until)return false;if(i.repeat==='none')return d===i.date;if(i.repeat==='daily')return true;if(i.repeat==='weekly')return parse(d).getDay()===parse(i.date).getDay();return parse(d).getDate()===parse(i.date).getDate()};
export const done=(i,d)=>i.status==='Done'||(i.doneDates||[]).includes(d);
export const working=(d,mode)=>mode==='7'||(parse(d).getDay()!==0&&(mode!=='5'||parse(d).getDay()!==6));
export function earning(s,i,d){if(!academic(s,i)||!occurs(i,d)||i.status==='Cancelled'||!working(d,s.forecastMode||'6')||(s.excludedDays||[]).includes(d)||(i.excludedDays||[]).includes(d))return 0;const p=profile(s,i.profile||s.fallbackProfile||'');return p.unit==='Day'?Math.max(0,num(p.rate)):0}
export function forecast(s){const months={},rows=[];for(const i of s.items.filter(i=>academic(s,i)&&i.status!=='Cancelled').sort((a,b)=>a.date.localeCompare(b.date))){let count=0,gross=0;for(const d of days(i.date,i.until||i.date)){if(!occurs(i,d)||!working(d,s.forecastMode||'6')||(s.excludedDays||[]).includes(d)||(i.excludedDays||[]).includes(d))continue;const v=earning(s,i,d);count++;gross+=v;const m=d.slice(0,7);months[m]??={days:0,gross:0,dates:new Set()};months[m].days++;months[m].gross+=v;months[m].dates.add(d)}rows.push({i,days:count,gross,provisional:!i.profile})}return {months,rows,total:rows.reduce((a,r)=>a+r.gross,0),days:rows.reduce((a,r)=>a+r.days,0),provisional:rows.filter(r=>r.provisional).reduce((a,r)=>a+r.gross,0)}}
export function ledger(s){let gross=0,received=0,tds=0,outstanding=0,expenses=0;for(const f of s.finance){const a=num(f.amount);if(f.kind==='Invoice'){gross+=a;received+=num(f.paid);tds+=num(f.tds);outstanding+=Math.max(0,a-num(f.paid)-num(f.tds))}else if(f.kind==='Income')received+=a;else if(f.kind==='Expense')expenses+=a}return {gross,received,tds,outstanding,expenses,net:received-expenses}}
export const id=()=>globalThis.crypto?.randomUUID?.()||'r-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
export const calendarDays=m=>{const d=m+'-01';return days(add(d,-((parse(d).getDay()+6)%7)),add(d,41-((parse(d).getDay()+6)%7)))};
export const shiftMonth=(m,n)=>{let d=parse(m+'-01');d.setMonth(d.getMonth()+n);return iso(d).slice(0,7)};
export const nextTask=(i,from=today())=>i.repeat==='none'?i.date:days(i.date>from?i.date:from,i.until||add(from,366),3660).find(d=>occurs(i,d)&&!done(i,d));
