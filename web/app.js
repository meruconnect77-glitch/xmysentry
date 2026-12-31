import {PRIORITIES,PRIORITY_COLORS,OFFICIAL,list,clean,unique,isMalaysia,filterRecords,cveCount,countsBy,byDate,byPriority,cveGroups,timeline,getSourceRows,TECH,matchTechnology,safeURL,csvText,cutoffDays,validDate,dayKey} from './model.js';
import {unpackRecords} from './pack.js';
const $=id=>document.getElementById(id);
const num=n=>new Intl.NumberFormat('en-MY').format(n);
const stamp=s=>{if(!s)return '—';const d=new Date(s);return Number.isNaN(+d)?s:new Intl.DateTimeFormat('en-MY',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kuala_Lumpur'}).format(d)+' MYT'};
const E=(tag,cls,content)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(content!==undefined)e.textContent=content;return e};
const A=(text,url,cls='outside-link')=>{const href=safeURL(url);if(!href)return E('span',cls,text);const a=E('a',cls,text);a.href=href;a.target='_blank';a.rel='noopener noreferrer';return a};
const B=(text,fn,cls='button secondary')=>{const b=E('button',cls,text);b.type='button';b.addEventListener('click',fn);return b};
const svg=(tag,atts={})=>{const e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(atts))e.setAttribute(k,v);return e};
const paths={
 overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 malaysia:'M12 22s7-6 7-13a7 7 0 0 0-14 0c0 7 7 13 7 13z M12 6a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
 vulnerabilities:'M12 22C4 18 3 14 3 5l9-3 9 3c0 9-1 13-9 17z M12 7v5 M12 16h.01',
 finance:'M3 9l9-6 9 6 M4 10h16 M6 12v6 M12 12v6 M18 12v6 M3 21h18',
 technology:'M4 4h16v12H4z M8 20h8 M12 16v4',
 feed:'M4 4h16v16H4z M8 8h8 M8 12h8 M8 16h5',
 ai:'M8 3h8v4h4v10h-4v4H8v-4H4V7h4z M9 11h.01 M15 11h.01 M9 15h6',
 politics:'M4 10L12 4l8 6 M3 11h18 M6 12v6 M10 12v6 M14 12v6 M18 12v6 M3 21h18',
 war:'M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20 M12 5v14 M5 12h14 M12 8a4 4 0 1 0 0 8 4 4 0 1 0 0-8',
 global:'M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20 M2 12h20 M12 2c3 3 5 6.5 5 10s-2 7-5 10 M12 2c-3 3-5 6.5-5 10s2 7 5 10'
};
const routes=[
 ['overview','Overview','Cyber intelligence overview','A consolidated view of public advisories, vulnerabilities and emerging cybersecurity reporting.'],
 ['malaysia','Malaysia Watch','Malaysia watch','Prioritise Malaysia-related and Malaysian-publisher intelligence without treating publisher origin as proof of local impact.'],
 ['vulnerabilities','CVE Tracker','Vulnerability intelligence','Review CVE references, exploitation evidence, reported CVSS and available EPSS enrichment.'],
 ['finance','Financial Sector','Financial sector watch','Cybersecurity intelligence relevant to banks, payments, money services and financial institutions.'],
 ['technology','Technology Watch','Technology watch','Match public intelligence to your technology keywords. Matches are not evidence that your environment is affected.'],
 ['feed','Threat Feed','Threat intelligence feed','Browse public-source references with dates, provenance and review priorities.'],
 ['global','Global Intelligence','Global intelligence','International public-source intelligence: news, sanctions, and source monitoring.'],
 ['war','War Radar','War Radar','Country-level conflict reporting, public early warnings, diplomacy and global impacts.'],
 ['politics','Malaysia Politics','Malaysia Political Radar','Public institutional records and attributed political reporting across Malaysia.'],
 ['ai','AI Radar','AI Radar','Track AI model releases, agents, open models, research, safety and industry developments.']
];
let data={records:[],health:[],updated_at:''},sources=[],ready=false,route='overview',topic='',tech=new Set(['Microsoft IIS','Windows Server','Cisco']),keyword='',sourceSearch='',sourceGroup='',sourceStatus='',searchTimer;
let globalData=null,globalReady=false,globalTab='overview',globalLoading=false,globalQuery='',globalPeriod='all',globalOrg='',globalCategory='';
let malaysiaTopic='';
let ofacRows=null,ofacState='idle';
const page=$('page');
function icon(id){const s=svg('svg',{viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':'1.65','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'});s.append(svg('path',{d:paths[id]}));let span=E('span','nav-icon');span.append(s);return span}
for(const [id,label] of routes){const a=E('a','nav-link');a.href='#'+id;a.dataset.route=id;a.append(icon(id),E('span','',label));$('nav').append(a)}
function currentRoute(){return routes.some(r=>r[0]===location.hash.slice(1))?location.hash.slice(1):'overview'}
function closeMenu(){$('sidebar').classList.remove('open');$('menu-toggle').setAttribute('aria-expanded','false')}
$('menu-toggle').onclick=()=>{const open=$('sidebar').classList.toggle('open');$('menu-toggle').setAttribute('aria-expanded',String(open))};
$('nav').addEventListener('click',closeMenu);
window.addEventListener('hashchange',()=>{if(location.hash==='#content')return;route=currentRoute();closeMenu();render()});
function filters(){return {query:$('query').value,period:$('period').value,publisher:$('publisher').value,priority:$('priority').value,history:$('history').checked,unverified:$('unverified').checked}}
for(const id of ['period','publisher','priority','history','unverified'])$(id).addEventListener('change',render);
$('query').addEventListener('input',()=>{clearTimeout(searchTimer);searchTimer=setTimeout(render,160)});
$('reset').onclick=()=>{for(const id of ['query','publisher','priority'])$(id).value='';$('period').value='all';for(const id of ['history','unverified'])$(id).checked=false;topic='';malaysiaTopic='';render()};
$('close-dialog').onclick=()=>$('detail-dialog').close();
function notice(text,tone=''){const n=E('div','notice '+tone);n.append(E('span','dot '+(tone==='warning'?'amber':tone==='error'?'red':'')),E('span','',text));return n}
function metrics(items){const grid=E('div','metric-grid'+(items.length<=3?' three':''));for(const [label,value,note,tone] of items){const box=E('div','metric tone-'+(tone||'neutral'));box.append(E('div','metric-label',label),E('div','metric-value',typeof value==='number'?num(value):value),E('div','metric-note',note));grid.append(box)}return grid}
function panel(title,subtitle,...children){const box=E('section','panel panel-pad');const head=E('div','panel-head');const titleBox=E('div');titleBox.append(E('h2','',title));if(subtitle)titleBox.append(E('p','',subtitle));head.append(titleBox);box.append(head,...children);return box}
function grid(...children){const g=E('div','dashboard-grid');g.append(...children);return g}
function chartBars(entries){if(!entries.length)return E('div','empty-state','No matching records.');const wrap=E('div','bar-list');const max=Math.max(...entries.map(a=>a[1]),1);for(const [label,number] of entries){const item=E('div','bar-row'),l=E('span','bar-label',label);l.title=label;const track=E('div','bar-track'),fill=E('div','bar-fill');fill.style.width=String(100*number/max)+'%';track.append(fill);item.append(l,track,E('span','bar-value',num(number)));wrap.append(item)}return wrap}
function priorities(rows){const count=Object.fromEntries(PRIORITIES.map(p=>[p,rows.filter(r=>r.priority===p).length]));const total=Object.values(count).reduce((a,b)=>a+b,0),box=E('div'),bar=E('div','segmented-bar');const legend=E('div','priority-summary');for(const p of PRIORITIES){const seg=E('span','segment');seg.style.width=total?100*count[p]/total+'%':'0';seg.style.backgroundColor=PRIORITY_COLORS[p];seg.title=p+': '+count[p];bar.append(seg);const item=E('div','legend-item');const dot=E('span','dot');dot.style.backgroundColor=PRIORITY_COLORS[p];item.append(dot,E('span','',p),E('strong','',num(count[p])));legend.append(item)}box.append(bar,legend,E('p','chart-note','Triage labels are MYSENTRY review suggestions, not CVSS scores or confirmed incidents.'));return box}
function activity(rows){const t=timeline(rows);if(!t.length)return E('div','empty-state','No exact publication dates in this selection.');const w=600,h=202,left=37,bottom=164,top=20,width=w-left-10,step=width/t.length,max=Math.max(4,...t.map(x=>x.count)),scale=Math.ceil(max/4)*4;
const s=svg('svg',{viewBox:'0 0 '+w+' '+h,class:'timeline',role:'img','aria-label':'Publication counts over '+t.length+' days ending '+t.at(-1).date});
for(let i=0;i<=4;i++){const y=bottom-(bottom-top)*i/4;s.append(svg('line',{x1:left,x2:w-10,y1:y,y2:y,class:'chart-grid'}));const a=svg('text',{x:left-7,y:y+3,'text-anchor':'end'});a.textContent=String(scale*i/4);s.append(a)}
for(let i=0;i<t.length;i++){const {date,count}=t[i];const height=(bottom-top)*count/scale;const x=left+i*step+step*.13;const r=svg('rect',{x,y:bottom-height,width:step*.74,height:Math.max(0,height),rx:3,class:'chart-bar'});const title=svg('title');title.textContent=date+': '+count+' publications';r.append(title);s.append(r);if(i%3===0||i===t.length-1){const tx=svg('text',{x:x+step*.37,y:182,'text-anchor':'middle'});tx.textContent=date.slice(5);s.append(tx)}}
const box=E('div');box.append(s,E('div','chart-note','14 days ending '+t.at(-1).date+'; publication dates only. Catalog and historical dates excluded.'));return box}
function tag(text,tone='unknown'){return E('span','tag '+tone,text)}
const pTone={'Review now':'review','High attention':'high','Monitor':'monitor','Informational':'unknown'};
const sTone={'OK':'ok','Partial':'partial','Unavailable':'unavailable','No items':'partial','Watchlist only':'monitor','Reference only':'unknown','Not collected':'unknown'};
function tags(items){const t=E('div','tag-list');items.forEach(x=>t.append(typeof x==='string'?tag(x):x));return t}
function exportCSV(rows,fields,file){const blob=new Blob([csvText(rows,fields)],{type:'text/csv;charset=utf-8'}),url=URL.createObjectURL(blob);const a=E('a');a.href=url;a.download=file;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
const recordFields=[['title','Title'],['date','Date'],['date_kind','Date type'],['source','Source'],['tier','Source tier'],['provenance','Provenance'],['priority','Triage priority'],['priority_reason','Priority reason'],['cves','CVEs'],['topics','Topics'],['malaysia','Malaysia mentioned'],['malaysia_publisher','Malaysian publisher'],['finance','Finance'],['url','Source URL']].map(([key,label])=>({key,label}));
function table(title,subtitle,rows,cols,options={}){
 const section=E('section','panel table-panel'),head=E('div','table-header'),copy=E('div'),actions=E('div','table-header-actions');
 copy.append(E('h2','',title));if(subtitle)copy.append(E('p','',subtitle));head.append(copy,actions);section.append(head);
 if(options.fields)actions.append(B('Export CSV',()=>exportCSV(options.exportRows||rows,options.fields,options.file||'mysentry.csv')));
 if(!rows.length){section.append(E('div','empty-state',options.empty||'No matching records. Adjust your filters.'));return section}
 const wrap=E('div','table-wrap'),tbl=E('table'),thead=E('thead'),tr=E('tr');tbl.setAttribute('aria-label',title);for(const col of cols){const th=E('th','',col.label);th.scope='col';tr.append(th)}thead.append(tr);const tbody=E('tbody');tbl.append(thead,tbody);wrap.append(tbl);section.append(wrap);
 let p=0;const limit=options.limit||12,end=E('div','pagination'),count=E('span'),buttons=E('div','pager-controls'),pre=B('Previous',()=>{p--;draw()}),next=B('Next',()=>{p++;draw()});buttons.append(pre,next);end.append(count,buttons);section.append(end);
 function draw(){tbody.replaceChildren();const first=p*limit;for(const row of rows.slice(first,first+limit)){const tr=E('tr');for(const col of cols){const td=E('td',col.cls||'');const val=col.get(row);if(val instanceof Node)td.append(val);else td.textContent=val===null||val===undefined||val===''?'—':String(val);tr.append(td)}tbody.append(tr)}count.textContent=num(first+1)+'–'+num(Math.min(rows.length,first+limit))+' of '+num(rows.length)+' records';pre.disabled=p===0;next.disabled=first+limit>=rows.length}
 draw();return section
}
function cveButton(id){return B(id,()=>showCVE(id),'cv-tag')}
function recordTitle(r){const div=E('div');div.append(A(r.title,r.url,'news-title'),E('span','news-meta',r.tier+' · '+r.provenance));const cs=list(r.cves);if(cs.length){const v=E('div','tag-list');cs.slice(0,5).forEach(id=>v.append(cveButton(id)));if(cs.length>5)v.append(E('span','news-meta','+'+(cs.length-5)+' more'));div.append(v)}return div}
function recordsTable(title,subtitle,rows,opts={}){
 const cols=[{label:'Intelligence',cls:'title-cell',get:recordTitle},{label:'Date',cls:'muted',get:r=>{const x=E('div','',r.date||'Undated');if(r.date_kind)x.append(E('span','news-meta',r.date_kind));return x}},{label:'Publisher',get:r=>r.source},{label:'Triage',get:r=>{const n=E('div');n.append(tag(r.priority||'Unknown',pTone[r.priority]));n.append(E('span','news-meta',r.priority_reason||''));return n}},{label:'Context',get:r=>tags([...list(r.topics).slice(0,2),...(r.malaysia?[tag('Malaysia','ok')]:[]),...(r.finance?[tag('Finance','monitor')]:[])])}];
 return table(title,subtitle,rows,cols,{fields:recordFields,file:'MYSENTRY_'+route+'.csv',...opts})
}
function field(label,control){const d=E('div');const l=E('label','field-label',label);if(!control.id)control.id='control-'+label.toLowerCase().replace(/[^a-z]+/g,'-');l.htmlFor=control.id;d.append(l,control);return d}
function selector(options,value,onChange){const s=E('select','control');for(const opt of options){const [v,label]=Array.isArray(opt)?opt:[opt,opt];const o=E('option','',label);o.value=v;s.append(o)}s.value=value;s.onchange=()=>onChange(s.value);return s}
function input(value,placeholder,onChange){const x=E('input','control');x.type='search';x.value=value;x.placeholder=placeholder;x.onchange=()=>onChange(x.value);return x}
function checkItems(strs){const u=E('ul','checklist');for(const str of strs)u.append(E('li','',str));return u}
function attention(rows){return rows.filter(r=>['Review now','High attention'].includes(r.priority)).sort(byPriority)}
function overview(rows){
 const health=getSourceRows(sources,data.health);const ok=health.filter(h=>h.status==='OK').length,mal=rows.filter(isMalaysia);
 page.append(metrics([['Intelligence records',rows.length,'Current filtered view','teal'],['Review now',rows.filter(r=>r.priority==='Review now').length,'Priority review queue','rose'],['Malaysia-related',mal.length,'Mentions or local publisher','amber'],['Unique CVEs',cveCount(rows),'Distinct CVE identifiers','blue'],['Source checks OK',ok,health.length+' directory entries','teal']]));
 const p1=panel('Publication activity','Exact publication dates',activity(rows)),p2=panel('Triage distribution','Records by priority',priorities(rows),E('h3','field-label','Top topics'),chartBars(countsBy(rows,r=>r.topics).slice(0,6)));
 page.append(grid(p1,p2),recordsTable('Priority review queue','Review now and high-attention references; open original publications for context.',attention(rows),{limit:8}),grid(panel('Top publishers','References in current view',chartBars(countsBy(rows,r=>r.source).slice(0,7))),panel('Source health','Last recorded collection results.',chartBars(countsBy(health,h=>h.status)))));
}
function malaysia(rows){
 const local=rows.filter(isMalaysia),counts=countsBy(local,r=>list(r.topics));
 // Keep the chosen topic listed even when other filters leave it with no records.
 if(malaysiaTopic&&!counts.some(([t])=>t===malaysiaTopic))counts.push([malaysiaTopic,0]);
 const controls=E('div','controls-row');controls.append(field('Search by topic',selector([['','All topics ('+num(local.length)+')'],...counts.map(([t,n])=>[t,t+' ('+num(n)+')'])],malaysiaTopic,v=>{malaysiaTopic=v;render()})));page.append(controls);
 const rel=malaysiaTopic?local.filter(r=>list(r.topics).includes(malaysiaTopic)):local,mentions=rel.filter(r=>r.malaysia),publishers=rel.filter(r=>r.malaysia_publisher),official=rel.filter(r=>OFFICIAL.has(r.tier));
 page.append(metrics([['Local intelligence',rel.length,'Malaysia-related or publisher','teal'],['Malaysia mentions',mentions.length,'Content flags','amber'],['Local publisher',publishers.length,'May cover global events','blue'],['Government / regulatory / vendor',official.length,'Source classification','teal'],['Review now',rel.filter(r=>r.priority==='Review now').length,'Review priority','rose']]));
 page.append(notice('Local publisher and Malaysia mentions are separate indicators, not confirmation of a Malaysian incident.'),grid(panel('Malaysia topics','Number of references per topic',chartBars(countsBy(rel,r=>r.topics).slice(0,7))),panel('Local triage','Review priority profile',priorities(rel))),recordsTable('Malaysia intelligence','Official, research and media references, sorted by review priority.',rel.sort(byPriority)));
}
function vulnerabilities(rows){
 const groups=cveGroups(rows,data.records);
 page.append(metrics([['Unique CVEs',groups.length,'Distinct identifiers','teal'],['KEV in view',groups.filter(g=>g.kev).length,'CISA Known Exploited Vulnerabilities','rose'],['Official exploitation language',groups.filter(g=>g.exploited).length,'Advisories with exploitation wording','amber'],['CVSS available',groups.filter(g=>g.cvss!==null).length,'Reported scores','blue'],['EPSS enrichment',groups.filter(g=>g.epss!==null).length,'Latest retained score','teal']]));
 page.append(notice('KEV and exploitation wording reflect captured evidence only. No match does not establish that a CVE is unexploited. EPSS estimates probability; CVSS reports severity.'));
 const fields=[['id','CVE'],['publishers','Publishers'],['kev','KEV in view'],['exploited','Official exploitation language'],['cvss','CVSS'],['cvssProvider','CVSS source'],['epss','EPSS probability'],['epssDate','EPSS date'],['latest','Latest reference']].map(([key,label])=>({key,label}));
 page.append(table('CVE tracker','Click a CVE to inspect references and source links.',groups,[{label:'CVE',get:g=>B(g.id,()=>showCVE(g.id),'cve-name')},{label:'Evidence',get:g=>tags([g.kev?tag('KEV','review'):tag('KEV not in view'),...(g.exploited?[tag('Official wording','high')]:[])])},{label:'CVSS',get:g=>g.cvss==null?'—':g.cvss.toFixed(1)+' · '+g.cvssProvider},{label:'EPSS',get:g=>g.epss==null?'—':(g.epss*100).toFixed(2)+'%'},{label:'References',get:g=>g.references.length+' / '+g.publishers+' publishers'},{label:'Latest date',get:g=>g.latest}],{fields,file:'MYSENTRY_CVE_tracker.csv'}));
}
function showCVE(id){
 const matches=data.records.filter(r=>r.source_id!=='epss'&&list(r.cves).includes(id));const g=cveGroups(matches,data.records).find(g=>g.id===id);if(!g)return;
 $('detail-title').textContent=id+' · Evidence';const body=$('detail-body');body.replaceChildren();
 const actions=E('div','dialog-actions');actions.append(A('CVE Program','https://www.cve.org/CVERecord?id='+encodeURIComponent(id),'button secondary'),A('NVD record','https://nvd.nist.gov/vuln/detail/'+encodeURIComponent(id),'button secondary'));if(g.epssURL)actions.append(A('EPSS source',g.epssURL,'button secondary'));body.append(actions);
 body.append(metrics([['References',g.references.length,'All retained evidence','teal'],['CVSS',g.cvss==null?'—':g.cvss.toFixed(1),g.cvssProvider||'Not captured','blue'],['EPSS',g.epss==null?'—':(g.epss*100).toFixed(2)+'%',g.epssDate||'Not captured','amber']]));
 body.append(notice('Evidence includes all retained references for this CVE, including any user-supplied or historical entries; inspect the provenance of each item.'),recordsTable('Evidence references','Source publications and vulnerability records.',matches.sort(byPriority),{limit:8,file:id+'_references.csv'}));
 if(!$('detail-dialog').open)$('detail-dialog').showModal();
}
function finance(rows){
 const f=rows.filter(r=>r.finance),local=f.filter(isMalaysia),official=f.filter(r=>OFFICIAL.has(r.tier));
 page.append(metrics([['Finance references',f.length,'Sector keyword match','teal'],['Malaysia-related',local.length,'Mention or local publisher','amber'],['Official sources',official.length,'Government, regulator, vendor','blue'],['Unique CVEs',cveCount(f),'Mentioned identifiers','blue'],['Review now',f.filter(r=>r.priority==='Review now').length,'Priority review','rose']]));
 page.append(grid(panel('Sector themes','References by topic',chartBars(countsBy(f,r=>r.topics).slice(0,7))),panel('Defensive review checklist','For financial institutions and MSB operations',checkItems(['Check advisory applicability against your inventory and vendor guidance.','Review external-facing service exposure and access logs.','Confirm backup restoration and incident escalation readiness.','Track regulatory communication and reporting requirements through official channels.','Record action owner, due date and source evidence.']))),recordsTable('Financial sector intelligence','Finance flags are keyword-based, not proof of sector compromise.',f.sort(byPriority)));
}
function technology(rows){
 const results=matchTechnology(rows,[...tech],keyword);
 const chips=E('div','watch-chips');for(const name of TECH){const label=E('label','watch-chip'),c=E('input');c.type='checkbox';c.checked=tech.has(name);c.onchange=()=>{if(c.checked)tech.add(name);else tech.delete(name);render()};label.append(c,E('span','',name));chips.append(label)}
 const controls=E('div','controls-row');controls.append(field('Additional keyword',input(keyword,'e.g. network appliance',v=>{keyword=v;render()})),B('Apply keyword',()=>{keyword=controls.querySelector('input').value;render()}),B('Clear watchlist',()=>{tech.clear();keyword='';render()}));
 page.append(metrics([['Watchlist matches',results.length,'Title and link keyword matches','teal'],['Unique CVEs',cveCount(results),'Mentioned CVEs','blue'],['Review now',results.filter(r=>r.priority==='Review now').length,'Review priority','rose']]));
 const p=panel('Technology watchlist','Choose technologies or add a keyword; selections are combined with OR.',controls,chips);p.classList.add('full');page.append(p,notice('Keyword matches require manual validation of product, version, configuration, and remediation. They do not establish vulnerability of a deployed system.'),recordsTable('Matching intelligence','Selected technologies and keyword matches.',results.sort(byPriority)));
}
function feed(rows){
 const topics=unique(rows.flatMap(r=>list(r.topics))).sort();if(topic&&!topics.includes(topic))topic='';
 const controls=E('div','controls-row');controls.append(field('Topic',selector([['','All topics'],...topics],topic,v=>{topic=v;render()})));const f=topic?rows.filter(r=>list(r.topics).includes(topic)):rows;page.append(controls,recordsTable('All references','Sorted by recorded date; source status and date type are retained.',f.sort(byDate),{limit:15}));
}
async function ensureGlobal(){
 if(globalReady||globalLoading)return;
 globalLoading=true;
 try{
  // Name-list collection remains disabled; hidden name tabs are never requested.
  const [metaRes,newsRes,sourcesRes] = await Promise.all([
   fetch('/api/global/meta'),
   fetch('/api/global/news'),
   fetch('/api/global/sources')
  ]);
  if(!metaRes.ok||!newsRes.ok||!sourcesRes.ok)throw Error('Incomplete global API');
  const [meta,news,sources]=await Promise.all([metaRes.json(),newsRes.json(),sourcesRes.json()]);
  const sanctions=[];
  if(meta&&Array.isArray(news)&&Array.isArray(sources)){
   globalData={
    meta: meta || {},
    news: news,
    sanctions: sanctions,
    sanctions_changes: [],
    ofac: [],
    fatf_jurisdictions: [],
    fatf_jurisdiction_history: [],
    sources: sources
   };
   globalReady=true;
  }else{
   throw Error('API incomplete, falling back to static files');
  }
 }catch(e){
  const files=['meta.json','news.json','sources.json'];
  const results=await Promise.all(files.map(f=>fetch('./data/global/'+f,{cache:'no-store'}).then(r=>r.ok?r.json():null).catch(()=>null)));
  globalData={
   meta: results[0]||{},
   news: Array.isArray(results[1])?results[1]:[],
   sanctions: [],
   sanctions_changes: [],
   ofac: [],
   fatf_jurisdictions: [],
   fatf_jurisdiction_history: [],
   sources: Array.isArray(results[2])?results[2]:[]
  };
  globalReady=true;
 }
 finally{globalLoading=false;render();}
}
// The OFAC list is several MB, so it is fetched only when its tab is first opened.
async function ensureOfac(){
 if(ofacState!=='idle')return;
 ofacState='loading';
 try{
  const r=await fetch('/api/global/ofac',{cache:'no-cache'});if(!r.ok)throw Error('HTTP '+r.status);
  const rows=await r.json();if(!Array.isArray(rows))throw Error('Invalid OFAC data');
  ofacRows=rows;ofacState='ready';
 }catch(e){ofacState='error';}
 if(route==='global'&&globalTab==='ofac')render();
}
function ofacTab(terms,srcs){
 if(ofacState==='error'){page.append(notice('The OFAC list could not be loaded.','error'),B('Retry',()=>{ofacState='idle';render();}));return;}
 if(ofacState!=='ready'){page.append(E('div','loading','Loading OFAC list…'));ensureOfac();return;}
 const src=srcs.find(s=>s.source_id==='ofac-sdn');
 const orgMatch=!globalOrg||['US Treasury OFAC','OFAC Specially Designated Nationals List'].includes(globalOrg);
 // Names are stored as "LAST, First", so match every search term in any order.
 const rows=orgMatch?ofacRows.filter(r=>{const text=[r.ref_number,r.name,r.entity_type,r.program,r.title,r.vessel_flag,r.remarks].map(clean).join(' ').toLowerCase();return terms.every(t=>text.includes(t));}):[];
 const cols=[{label:'OFAC ID',get:r=>r.ref_number},{label:'Name',get:r=>r.name},{label:'Type',get:r=>r.entity_type},{label:'Program',get:r=>r.program},{label:'Title',get:r=>r.title},{label:'Remarks',get:r=>r.remarks}];
 page.append(notice('Primary SDN list only; the non-SDN list and separate alias and address files are not included. Reference use only, not a substitute for formal sanctions screening.','warning'),A('Official OFAC sanctions search','https://sanctionssearch.ofac.treas.gov/'),table('OFAC SDN list','US Treasury Specially Designated Nationals and Blocked Persons'+(src&&src.last_success?' · Last fetched: '+stamp(src.last_success):''),rows,cols,{fields:[{key:'ref_number',label:'OFAC ID'},{key:'name',label:'Name'},{key:'entity_type',label:'Type'},{key:'program',label:'Program'},{key:'title',label:'Title'},{key:'vessel_flag',label:'Vessel flag'},{key:'remarks',label:'Remarks'}],file:'MYSENTRY_ofac_sdn.csv'}));
}
function globalPage(){
 if(!globalReady){page.replaceChildren(E('div','loading','Loading global intelligence…'));ensureGlobal();return;}
 const gd=globalData||{};
 const newsAll=gd.news||[], sanctionsAll=gd.sanctions||[], changesAll=gd.sanctions_changes||[], fatfAll=gd.fatf_jurisdictions||[], fatfHistoryAll=gd.fatf_jurisdiction_history||[], srcsAll=gd.sources||[], meta=gd.meta||{};
 const cut=globalPeriod!=='all'?cutoffDays(globalPeriod):null;
 const dateOk=v=>!cut||validDate(v)&&v>=cut&&v<=dayKey();
 const q=globalQuery.trim().toLowerCase();
 const qOk=r=>!q||[r.headline,r.name,r.source,r.org,r.country,r.region,r.primary_category,r.ref_number,r.change_type,r.status,r.jurisdiction,r.summary,r.function].map(clean).join(' ').toLowerCase().includes(q);
 const orgOk=r=>!globalOrg||r.org===globalOrg||r.source===globalOrg;
 const catOk=r=>!globalCategory||r.primary_category===globalCategory;
 const news=newsAll.filter(r=>qOk(r)&&orgOk(r)&&catOk(r)&&dateOk(r.published_date));
 const sanctions=sanctionsAll.filter(r=>qOk(r)&&orgOk(r));
 const changes=changesAll.filter(r=>qOk(r)&&orgOk(r)&&dateOk(r.update_date));
 const fatf=fatfAll.filter(r=>qOk(r)&&orgOk(r)&&dateOk(r.statement_date));
 const fatfHistory=fatfHistoryAll.filter(r=>qOk(r)&&orgOk(r));
 const srcs=srcsAll.filter(r=>qOk(r)&&(!globalOrg||r.org===globalOrg||r.source===globalOrg));
  const tabs=['overview','news','coverage'];
  const labels={'overview':'Overview','news':'News','fatf':'FATF jurisdictions','sources':'Source monitor','coverage':'Coverage','method':'Data & method'};
 const controls=E('div','controls-row');
 const orgs=unique([...newsAll.map(r=>r.org),...srcsAll.map(r=>r.org),...srcsAll.map(r=>r.source)]).filter(Boolean).sort();
 const cats=unique(newsAll.map(r=>r.primary_category)).filter(Boolean).sort();
 controls.append(field('Search global intelligence',input(globalQuery,'CVE, country, source…',v=>{globalQuery=v;render();})),field('Organisation',selector([['', 'All organisations'],...orgs],globalOrg,v=>{globalOrg=v;render();})),field('News category',selector([['', 'All categories'],...cats],globalCategory,v=>{globalCategory=v;render();})),field('Date',selector([['all','All dates'],['7','Last 7 days'],['30','Last 30 days'],['90','Last 90 days']],globalPeriod,v=>{globalPeriod=v;render();})),B('Reset',()=>{globalQuery='';globalOrg='';globalCategory='';globalPeriod='all';render();}));
 page.append(controls);
 const bar=E('div','controls-row');
 for(const t of tabs){const b=E('button',t===globalTab?'button':'button secondary',labels[t]);b.onclick=()=>{globalTab=t;render();};bar.append(b);}
 page.append(bar);
 if(globalTab==='overview'){
  const countries=new Set(news.map(r=>r.country).filter(Boolean));
   page.append(metrics([['News records',news.length,'Retained global news','teal'],['AML/CFT relevant',news.filter(r=>r.aml_cft_relevance).length,'News records','teal'],['Cyber relevant',news.filter(r=>r.cyber_relevance).length,'News records','blue'],['Countries mentioned',countries.size,'News records','amber'],['Sources tracked',srcs.length,'Source monitor','teal'],['Manual references',srcs.filter(s=>s.status==='GREY').length,'Manual or blocked','rose']]));
  const p1=panel('News by category','Primary classification',chartBars(countsBy(news,r=>r.primary_category).slice(0,10)));
  const p2=panel('Daily publication trend','News records by publication date',activity(news));
  const p3=panel('Records by source organisation','Source org counts',chartBars(countsBy(news,r=>r.org).slice(0,8)));
  const p4=panel('AML/CFT vs cybersecurity relevance','News records',chartBars([['AML/CFT',news.filter(r=>r.aml_cft_relevance).length],['Cybersecurity',news.filter(r=>r.cyber_relevance).length],['Both',news.filter(r=>r.aml_cft_relevance&&r.cyber_relevance).length],['Neither',news.filter(r=>!r.aml_cft_relevance&&!r.cyber_relevance).length]]));
   page.append(grid(p1,p2),grid(p3,p4));
 } else if(globalTab==='news'){
  const cols=[{label:'Headline',get:r=>A(r.headline,r.url,'news-title')},{label:'Date',get:r=>r.published_date||'—'},{label:'Source',get:r=>r.source},{label:'Category',get:r=>r.primary_category},{label:'Region',get:r=>r.region},{label:'AML/CFT',get:r=>r.aml_cft_relevance?'Yes':'No'},{label:'Cyber',get:r=>r.cyber_relevance?'Yes':'No'},{label:'Priority',get:r=>r.review_priority}];
  page.append(table('Global news','Public-source international intelligence',news,cols,{fields:[{key:'headline',label:'Headline'},{key:'published_date',label:'Date'},{key:'source',label:'Source'},{key:'primary_category',label:'Category'},{key:'region',label:'Region'},{key:'url',label:'URL'}],file:'MYSENTRY_global_news.csv'}));
  } else if(globalTab==='sources'){
  const cols=[{label:'Source',get:r=>r.source},{label:'Organisation',get:r=>r.org},{label:'Method',get:r=>r.method},{label:'Status',get:r=>r.status},{label:'Collected',get:r=>r.total_collected},{label:'New',get:r=>r.new_records},{label:'Last success',get:r=>r.last_success||'—'},{label:'Error',get:r=>r.latest_error||'—'}];
  page.append(table('Source monitor','Collection status and errors',srcs,cols,{fields:[{key:'source',label:'Source'},{key:'status',label:'Status'},{key:'method',label:'Method'},{key:'total_collected',label:'Collected'},{key:'latest_error',label:'Error'}],file:'MYSENTRY_global_sources.csv'}));
 } else if(globalTab==='coverage'){
   page.append(panel('News by region','Region counts',chartBars(countsBy(news,r=>r.region).slice(0,12))),panel('News by source','Source counts',chartBars(countsBy(news,r=>r.source).slice(0,12))));
 } else if(globalTab==='method'){
  page.append(panel('Method','Collection and classification',E('div','checklist'),checkItems(['Public RSS, Atom, XML, CSV, JSON and HTML sources only; no APIs or API keys.','Robots.txt is checked before collection; blocked sources are listed as manual references.','Records are classified with local keyword rules; uncertain items become General Intelligence.','Deduplication uses GUID, canonical URL, headline and reference number.','Sanctions XML is not replaced by empty or invalid downloads.','FATF and sanctions history are retained across runs.'])));
  if(meta)page.append(panel('Dataset metadata','Last collection',E('div','news-meta','Updated: '+(meta.updated_at||'—')+' · Next refresh: '+(meta.next_refresh||'—'))));
 }
}
// War Radar is intentionally independent of Cyber and Global Intelligence.
let warSnapshot=null,warMap=[],warLoading=false,warError=false,warFallback=false,warTab='Map',warCountry='',warQuery='',warPeriod='7';
const WAR_COLORS={'Active Conflict':'#d65462','Critical':'#a56cce','Elevated':'#e09a46','Watch':'#d4c456','Monitoring only':'#419d91','Unknown':'#334454'};
function ensureWar(){
 if(warLoading||warSnapshot||warError)return;
 warLoading=true;
 const snapshot=async()=>{
  try{const r=await fetch('/api/war');if(!r.ok)throw Error('API unavailable');const d=await r.json();if(!d||!Array.isArray(d.records))throw Error('Not ready');return d;}
  catch(e){warFallback=true;const r=await fetch('./data/war-snapshot.json',{cache:'no-store'});if(!r.ok)throw e;return r.json();}
 };
 Promise.all([snapshot(),fetch('./assets/war-world.json').then(r=>{if(!r.ok)throw Error('Map unavailable');return r.json();})]).then(([d,m])=>{
  if(!Array.isArray(d.records)||!Array.isArray(d.countries)||!Array.isArray(d.sources)||!Array.isArray(m))throw Error('Invalid data');
  warSnapshot=d;warMap=m;
 }).catch(()=>{warError=true}).finally(()=>{warLoading=false;if(route==='war')render()});
}
function countryMap(){
 const container=E('div','war-map');const map=svg('svg',{viewBox:'0 0 900 420',role:'img','aria-label':'World map: recent country mentions and review signals'});
 const statuses=new Map(warSnapshot.countries.map(r=>[r.code,r]));
 for(const c of warMap){
  const status=statuses.get(c.code)?.status||'Unknown';const shape=svg('path',{d:c.path,fill:WAR_COLORS[status]||WAR_COLORS.Unknown,stroke:'#0c1d2d','stroke-width':'.3','aria-label':c.name+': '+status});
  const label=svg('title');label.textContent=c.name+' · '+status;shape.append(label);
  shape.addEventListener('click',()=>{warCountry=warCountry===c.code?'':c.code;render()});map.append(shape);
 }
 container.append(map);const key=E('div','war-legend');
 for(const [label,color] of Object.entries(WAR_COLORS)){const item=E('div','war-legend-item');const dot=svg('svg',{viewBox:'0 0 12 12','aria-hidden':'true'});dot.append(svg('circle',{cx:'6',cy:'6',r:'5',fill:color}));item.append(dot,E('span','',label));key.append(item)}
 container.append(key);return container;
}
function warPage(){
 if(!warSnapshot){
  if(warError){page.append(notice('War Radar could not load. Existing intelligence remains available.','error'),B('Retry',()=>{warError=false;render()}));}
  else{page.append(E('div','loading','Loading War Radar…'));ensureWar()}
  return;
 }
 const d=warSnapshot,all=d.records;
 const tabs=['Map','Active Conflicts','Early Warning','Peace Monitor','Global Impact','Sources'];
 const controls=E('div','controls-row');
 const countryNames=new Map(warMap.map(c=>[c.code,c.name]));
 const codes=[...new Set(all.flatMap(r=>r.countries||[]))].sort((a,b)=>(countryNames.get(a)||a).localeCompare(countryNames.get(b)||b));
 controls.append(field('Search War Radar',input(warQuery,'Country, subject or source…',v=>{warQuery=v;render()})),
  field('Country mentioned',selector([['','All countries'],...codes.map(c=>[c,countryNames.get(c)||c])],warCountry,v=>{warCountry=v;render()})),
  field('Publication date',selector([['7','Last 7 days'],['30','Last 30 days'],['all','All retained incl. undated']],warPeriod,v=>{warPeriod=v;render()})),
  B('Reset',()=>{warCountry='';warQuery='';warPeriod='7';render()}));
 const bar=E('div','controls-row');
 for(const t of tabs){bar.append(B(t,()=>{warTab=t;render()},warTab===t?'button':'button secondary'))}
 page.append(notice('Last collection: '+stamp(d.updated_at)+(warFallback?' · Published snapshot fallback':' · Live database')+'. Country indicators describe media and official reporting, not confirmed combatants or forecasts.','warning'),controls,bar);
 const query=warQuery.trim().toLowerCase(),cut=warPeriod==='all'?null:cutoffDays(warPeriod);
 const filtered=all.filter(r=>(!warCountry||(r.countries||[]).includes(warCountry))&&(!cut||validDate(r.published_date)&&r.published_date>=cut&&r.published_date<=dayKey())&&(!query||[r.headline,r.source,...(r.countries||[]).map(c=>countryNames.get(c)||c),...(r.categories||[])].join(' ').toLowerCase().includes(query)));
 const list=warTab==='Map'||warTab==='Sources'?filtered:filtered.filter(r=>(r.categories||[]).includes(warTab));
 const records=()=>table(warTab==='Map'?'Recent public reporting':warTab,'Original articles; source reports are not independent verification.',list,[
 {label:'Report',cls:'title-cell',get:r=>A(r.headline,r.url,'news-title')},{label:'Publication',get:r=>r.published_date||'Undated'},{label:'Source',get:r=>r.source},{label:'Countries mentioned',get:r=>(r.countries||[]).map(c=>countryNames.get(c)||c).join(', ')},{label:'Theme',get:r=>(r.categories||[]).join(' · ')},{label:'Evidence',get:r=>r.evidence}],{limit:12});
 if(warTab==='Map'){
  page.append(metrics([['Recent references',filtered.length,'Current filters','teal'],['Active conflict signals',d.countries.filter(r=>r.status==='Active Conflict').length,'Countries mentioned · last 7 days','rose'],['Early warning signals',d.countries.filter(r=>['Critical','Elevated','Watch'].includes(r.status)).length,'Review, not probability','amber'],['Source checks OK',d.sources.filter(r=>r.status==='OK').length,d.sources.length+' sources tracked','blue']]));
  page.append(panel('Global Conflict Map','7-day dated headline signals at country level · no precise locations',countryMap()));
  page.append(table('Country review indicators','Country mentions can include diplomacy, reporting and humanitarian work; not a declaration of war.',d.countries.filter(r=>!warCountry||r.code===warCountry),[{label:'Country',get:r=>r.country},{label:'Review status',get:r=>r.status},{label:'Dated reports',get:r=>r.reports},{label:'Organisations',get:r=>r.sources}],{limit:12}));
  page.append(records());
 } else if(warTab==='Sources'){
  page.append(table('War Radar source monitor','RSS first; public listing only if permitted. Reference links do not count as automated sources.',d.sources,[{label:'Source',get:r=>A(r.source,r.url)},{label:'Method',get:r=>r.method},{label:'Status',get:r=>r.status},{label:'Relevant reports',get:r=>r.records},{label:'Note',get:r=>r.error||'—'}]));
  page.append(panel('Assessment method','How to interpret the colour indicators',checkItems(['Unknown: no dated evidence in the 7-day window; not evidence of safety.','Monitoring only: recent non-escalation reporting. Watch: single warning source.','Elevated: active-conflict reference or multiple warning publishers. Critical: warning from two organisations including an official source.','Active Conflict: active-conflict references from two organisations including official/humanitarian source; no independent event verification is implied.','Publication dates are dates of source releases, not confirmed event times. Sensitive reports use neutral titles.'])));
 } else {
  page.append(metrics([['References',list.length,'Current filters','teal'],['Organisations',new Set(list.map(r=>r.org)).size,'Distinct publishers','blue'],['Countries mentioned',new Set(list.flatMap(r=>r.countries||[])).size,'Not a list of combatants','amber']]),records());
 }
}
// Malaysia Political Radar: neutral public-source monitoring, independent of all other menus.
let polData=null,polLoading=false,polError=false,polFallback=false,polTab='Overview',polQuery='',polState='',polParty='',polDate='7',polEvidence='',polTopic='';
function ensurePolitics(){
 if(polLoading||polData||polError)return;
 polLoading=true;
 (async()=>{
  try{let response=await fetch('/api/politics');if(!response.ok)throw Error('API');let d=await response.json();if(!Array.isArray(d.records))throw Error('Invalid data');return d}
  catch(e){polFallback=true;let response=await fetch('./data/politics-snapshot.json',{cache:'no-store'});if(!response.ok)throw e;return response.json()}
 })().then(d=>{if(!Array.isArray(d.records)||!Array.isArray(d.sources)||!Array.isArray(d.bills))throw Error('Invalid data');polData=d;}).catch(()=>{polError=true;}).finally(()=>{polLoading=false;if(route==='politics')render()});
}
const polStates=['Johor','Kedah','Kelantan','Melaka','Negeri Sembilan','Pahang','Pulau Pinang','Perak','Perlis','Sabah','Sarawak','Selangor','Terengganu','Kuala Lumpur','Labuan','Putrajaya'];
function politicsPage(){
 if(!polData){
  if(polError)page.append(notice('Malaysia Political Radar data not available. Other MYSENTRY modules remain available.','error'),B('Retry',()=>{polError=false;render()}));
  else{page.append(E('div','loading','Loading Malaysia Political Radar…'));ensurePolitics()}
  return;
 }
 const d=polData,all=d.records;
 const tabs=['Overview','Federal & State Watch',...(all.some(r=>(r.categories||[]).includes('Parliament Monitor'))?['Parliament Monitor']:[]),'Party Monitor','Election Watch','Policy & Governance','Political Timeline','Sources'];
 if(!tabs.includes(polTab))polTab='Overview';
 const controls=E('div','controls-row');
 const parties=unique(all.flatMap(r=>r.parties||[])).sort();
 const tiers=unique(all.map(r=>r.tier)).sort();
 const topics=unique(all.flatMap(r=>r.topics||[])).sort();
 controls.append(field('Search political reporting',input(polQuery,'Issue, bill, institution…',v=>{polQuery=v;render()})),
  field('State / territory mentioned',selector([['','All Malaysia'],...polStates],polState,v=>{polState=v;render()})),
  field('Party mentioned',selector([['','All parties'],...parties],polParty,v=>{polParty=v;render()})),
  field('Source type',selector([['','All source types'],...tiers],polEvidence,v=>{polEvidence=v;render()})),
  field('Publication date',selector([['7','Last 7 days'],['30','Last 30 days'],['all','All retained incl. undated']],polDate,v=>{polDate=v;render()})),
  B('Reset',()=>{polQuery='';polState='';polParty='';polDate='7';polEvidence='';polTopic='';render()}));
 const bar=E('div','controls-row');for(const tab of tabs)bar.append(B(tab,()=>{polTab=tab;render()},polTab===tab?'button':'button secondary'));
 page.append(notice('Last collection: '+stamp(d.updated_at)+(polFallback?' · Published snapshot fallback':' · Live database')+'. Coverage is not a popularity poll, prediction, endorsement or proof of political affiliation.','warning'),controls,bar);
 const cut=polDate==='all'?null:cutoffDays(polDate),q=polQuery.trim().toLowerCase();
 const filtered=all.filter(r=>(!cut||validDate(r.published_date)&&r.published_date>=cut&&r.published_date<=dayKey())&&(!polState||(r.states||[]).includes(polState))&&(!polParty||(r.parties||[]).includes(polParty))&&(!polEvidence||r.tier===polEvidence)&&(!q||[r.headline,r.source,...(r.states||[]),...(r.parties||[]),...(r.topics||[])].join(' ').toLowerCase().includes(q)));
 const selected=['Overview','Political Timeline','Sources'].includes(polTab)?filtered:filtered.filter(r=>(r.categories||[]).includes(polTab));
 const cols=[{label:'Public reference',cls:'title-cell',get:r=>A(r.headline,r.url,'news-title')},{label:'Publication date',get:r=>r.published_date||'Undated'},{label:'Source / attribution',get:r=>r.source},{label:'Evidence',get:r=>r.evidence},{label:'State mentions',get:r=>(r.states||[]).join(', ')},{label:'Subject',get:r=>(r.topics||[]).join(' · ')}];
 const rowsTable=(title,items,subtitle='Original references. Claims remain attributed and are not verified facts.')=>table(title,subtitle,items,cols,{limit:12});
 const sourceSummary=metrics([['Public references',selected.length,'Current filters','teal'],['Official communications',selected.filter(r=>r.tier==='Official').length,'Published institutional statements','blue'],['Party publications',selected.filter(r=>r.tier==='Party publisher').length,'Attributed party perspectives','amber'],['Source checks OK',d.sources.filter(s=>s.status==='OK').length,d.sources.length+' tracked sources','teal']]);
 if(polTab==='Overview'){
  page.append(sourceSummary,grid(panel('Coverage by subject','Headlines may relate to more than one topic; not issue severity.',chartBars(countsBy(filtered,r=>r.topics).slice(0,8))),panel('Source balance','Number of retained references by source type, not political support.',chartBars(countsBy(filtered,r=>r.tier)))),rowsTable('Recent political reporting',filtered));
 }else if(polTab==='Federal & State Watch'){
  page.append(sourceSummary,table('All states and federal territories','Counts indicate explicit mentions in current public reports, not estimates of public opinion.',polStates.map(name=>({name,count:filtered.filter(r=>(r.states||[]).includes(name)).length})),[{label:'State / territory',get:r=>B(r.name,()=>{polState=polState===r.name?'':r.name;render()},'button secondary')},{label:'Public references',get:r=>r.count}],{limit:16}),rowsTable('Federal and state developments',selected));
 }else if(polTab==='Parliament Monitor'){
  page.append(notice('Automatically collected parliamentary reporting only. Legislative status is not inferred from media reports.'));
  page.append(rowsTable('Parliamentary reporting',selected));
  const undated=all.filter(r=>!validDate(r.published_date)&&(r.categories||[]).includes('Parliament Monitor')&&(!polState||(r.states||[]).includes(polState))&&(!q||r.headline.toLowerCase().includes(q)));if(polDate!=='all'&&undated.length)page.append(rowsTable('Undated parliamentary references',undated,'Publication date not verified; not part of the selected time window.'));
 }else if(polTab==='Party Monitor'){
  page.append(sourceSummary,notice('Party publications reflect the publisher’s own perspective. No party ranking, voter profiling or support score is generated.'),rowsTable('Public party statements and reporting',selected));
 }else if(polTab==='Election Watch'){
  page.append(sourceSummary,panel('Election Commission','Authoritative information: check published SPR notices.',A('Official SPR media release archive','https://spr.gov.my/arkib-kenyataan-media/')),rowsTable('Election announcements and reporting',selected));
  const official=all.filter(r=>r.tier==='Official'&&(r.categories||[]).includes('Election Watch')&&!validDate(r.published_date)&&(!polState||(r.states||[]).includes(polState))&&(!q||r.headline.toLowerCase().includes(q)));if(polDate!=='all'&&official.length)page.append(rowsTable('Official SPR archive notices — undated',official,'Official notice references; publication dates not verified, excluded from chronological counts.'));
 }else if(polTab==='Policy & Governance'){
  page.append(sourceSummary,rowsTable('Public policy, administration and integrity reporting',selected));
 }else if(polTab==='Political Timeline'){
  const dated=filtered.filter(r=>validDate(r.published_date)).sort((a,b)=>b.published_date.localeCompare(a.published_date));
  const choices=E('div','controls-row');
  choices.append(field('Timeline subject',selector([['','All topics'],...topics],polTopic,v=>{polTopic=v;render()})));
  page.append(choices,notice('Chronology groups by subject and publication date, not by a verified event. Distinct publisher perspectives are retained.'));
  const list=polTopic?dated.filter(r=>(r.topics||[]).includes(polTopic)):dated;
  const days=unique(list.map(r=>r.published_date));
  const group=days.flatMap(day=>{const items=list.filter(r=>r.published_date===day);return [{day,items}]});
  page.append(table('Publication timeline','Dated records only. Choose a subject to follow a developing issue.',group,[{label:'Date',get:r=>r.day},{label:'Reporting',get:r=>{const section=E('div','tag-list');r.items.slice(0,12).forEach(a=>{const row=E('div');row.append(A(a.headline,a.url,'news-title'),E('div','news-meta',a.source+' · '+a.evidence));section.append(row)});if(r.items.length>12)section.append(E('div','news-meta',num(r.items.length-12)+' more: refine by topic or search'));return section}},{label:'References',get:r=>r.items.length}],{limit:7}));
  const undated=filtered.filter(r=>!validDate(r.published_date));if(undated.length)page.append(rowsTable('Undated public references — not included in chronology',undated));
 }else if(polTab==='Sources'){
  page.append(table('Political Radar source monitor','RSS or public HTML only. Unavailable sources are not counted as healthy.',d.sources,[{label:'Source',get:r=>A(r.name,r.url)},{label:'Type',get:r=>r.tier},{label:'Method',get:r=>r.method},{label:'Status',get:r=>r.status},{label:'References',get:r=>r.records},{label:'Note',get:r=>r.error||'—'}]),panel('Methodology','Source labels and evidence',checkItems(['Official communications: the institution’s published statement or record, not a blanket verification of every claim.','Party publisher: attributed communication, not an independent finding.','Media reporting and claims: retain the original source link; no endorsement or automated assessment of individuals.','Reporting coverage does not measure public support, voting intent or political affiliation.'])));
 }
}
// AI Radar is isolated from all other MYSENTRY views and data sets.
let aiData=null,aiLoading=false,aiError=false,aiFallback=false,aiTab='Overview',aiQuery='',aiOrg='',aiCategory='',aiAccess='',aiPeriod='30';
function ensureAI(){
 if(aiLoading||aiData||aiError)return;
 aiLoading=true;
 (async()=>{
  try{const r=await fetch('/api/ai');if(!r.ok)throw Error('Unavailable');const d=await r.json();if(!Array.isArray(d.records)||!Array.isArray(d.sources))throw Error('Invalid data');return d}
  catch(e){aiFallback=true;const r=await fetch('./data/ai-snapshot.json',{cache:'no-store'});if(!r.ok)throw e;return r.json()}
 })().then(d=>{if(!Array.isArray(d.records)||!Array.isArray(d.sources))throw Error('Invalid data');aiData=d}).catch(()=>{aiError=true}).finally(()=>{aiLoading=false;if(route==='ai')render()});
}
function aiPage(){
 if(!aiData){
  if(aiError)page.append(notice('AI Radar data could not load. Other intelligence remains available.','error'),B('Retry',()=>{aiError=false;aiFallback=false;render()}));
  else{page.append(E('div','loading','Loading AI Radar…'));ensureAI()}
  return;
 }
 const d=aiData,all=d.records;
 const cats=unique(all.flatMap(r=>r.categories||[])).sort();
 const orgs=unique(all.map(r=>r.org)).sort(),accesses=unique(all.map(r=>r.access)).sort();
 const tabs=['Overview','Model Tracker','Agents & Tools','Open Models','Research Radar','Safety & Governance','Industry & Applications',...(cats.includes('Malaysia AI')?['Malaysia AI']:[]),'Sources'];
 if(!tabs.includes(aiTab))aiTab='Overview';
 const controls=E('div','controls-row');
 controls.append(field('Search AI developments',input(aiQuery,'Model, company, research topic…',v=>{aiQuery=v;render()})),
  field('Organisation',selector([['','All organisations'],...orgs],aiOrg,v=>{aiOrg=v;render()})),
  field('Category',selector([['','All categories'],...cats],aiCategory,v=>{aiCategory=v;render()})),
  field('Access mentioned',selector([['','All access types'],...accesses],aiAccess,v=>{aiAccess=v;render()})),
  field('Publication date',selector([['7','Last 7 days'],['14','Last 14 days'],['30','Last 30 days'],['all','All retained']],aiPeriod,v=>{aiPeriod=v;render()})),
  B('Reset',()=>{aiQuery='';aiOrg='';aiCategory='';aiAccess='';aiPeriod='30';render()}));
 const bar=E('div','controls-row');
 for(const tab of tabs)bar.append(B(tab,()=>{aiTab=tab;render()},aiTab===tab?'button':'button secondary'));
 page.append(notice('Last collection: '+stamp(d.updated_at)+(aiFallback?' · Published snapshot fallback':' · Live database')+'. Source announcements and research reports are attributed; availability and performance are not independently verified.',aiFallback?'warning':''),controls,bar);
 const cut=aiPeriod==='all'?null:cutoffDays(aiPeriod),query=aiQuery.trim().toLowerCase();
 const filtered=all.filter(r=>(!cut||validDate(r.published_date)&&r.published_date>=cut&&r.published_date<=dayKey())&&(!aiOrg||r.org===aiOrg)&&(!aiCategory||(r.categories||[]).includes(aiCategory))&&(!aiAccess||r.access===aiAccess)&&(!query||[r.headline,r.source,r.org,r.access,...(r.categories||[])].join(' ').toLowerCase().includes(query)));
 const news=filtered.filter(r=>r.type!=='Preprint'),preprints=filtered.filter(r=>r.type==='Preprint');
 const chosen=aiTab==='Overview'?news:aiTab==='Research Radar'?filtered.filter(r=>(r.categories||[]).includes('Research Radar')):news.filter(r=>(r.categories||[]).includes(aiTab));
 const cols=[{label:'Development / original publication',cls:'title-cell',get:r=>A(r.headline,r.url,'news-title')},{label:'Publication date',get:r=>r.published_date},{label:'Publisher',get:r=>r.source},{label:'Evidence type',get:r=>r.type==='Preprint'?'Research preprint — not peer-reviewed by default':r.tier},{label:'Access mentioned',get:r=>r.access},{label:'Category',get:r=>(r.categories||[]).join(' · ')}];
 const rows=(title,items,subtitle='Public source references; open the original publication for details.')=>table(title,subtitle,items,cols,{limit:12,fields:[['headline','Headline'],['published_date','Date'],['source','Source'],['tier','Evidence type'],['access','Access mentioned'],['categories','Categories'],['url','URL']].map(([key,label])=>({key,label})),file:'MYSENTRY_AI_Radar.csv'});
 if(aiTab==='Sources'){
  page.append(metrics([['Sources tracked',d.sources.length,'Automated public sources','blue'],['Source checks OK',d.sources.filter(s=>s.status==='OK').length,'Latest collection','teal'],['Public references',all.length,'Retained dated references','amber']]),table('AI Radar source monitor','RSS / HTML only; no third-party source APIs. Unavailable sources are not healthy.',d.sources,[{label:'Source',get:r=>A(r.name,r.url)},{label:'Type',get:r=>r.tier},{label:'Method',get:r=>r.method.toUpperCase()},{label:'Status',get:r=>r.status},{label:'Dated references',get:r=>r.records},{label:'Note',get:r=>r.error||'—'}]),panel('Collection methodology','How to interpret the data',checkItems(['Only automatically retrieved public dated references are retained.','Publisher announcements are claims by the publisher, not independent benchmark verification.','Research preprints are shown separately from product and industry news.','Access labels reflect explicit publication wording and do not establish license rights or current availability.','No estimated model ranking, invented statistics or manual records.'])));
  return;
 }
 page.append(metrics([['News & updates',news.length,'Current filters','teal'],['Research preprints',preprints.length,'Separate from news','blue'],['Model-related updates',news.filter(r=>(r.categories||[]).includes('Model Tracker')).length,'Publication mentions','amber'],['Sources OK',d.sources.filter(s=>s.status==='OK').length,d.sources.length+' tracked sources','teal']]));
 if(aiTab==='Overview'){
  page.append(grid(panel('Development categories','A reference can match several categories',chartBars(countsBy(news,r=>r.categories).slice(0,8))),panel('Publication trend','News and product announcements only',activity(news.map(r=>({date:r.published_date,date_kind:'Publication'}))))),rows('Latest AI developments',news));
 }else if(aiTab==='Research Radar'){
  page.append(notice('Preprints are not necessarily peer reviewed. arXiv cross-listed papers are deduplicated and kept separately from AI news.'),rows('Research announcements',chosen.filter(r=>r.type!=='Preprint')),rows('Recent research preprints',preprints,'Public preprint metadata; findings are not independently validated.'));
 }else{
  const headings={'Model Tracker':'Model and release announcements','Agents & Tools':'AI agents, automation and creation tools','Open Models':'Open or local model announcements','Safety & Governance':'AI safety, security and governance','Industry & Applications':'Industry adoption and applications','Malaysia AI':'Malaysia AI developments'};
  page.append(rows(headings[aiTab]||aiTab,chosen,aiTab==='Model Tracker'?'Model-related publication mentions; no unverified benchmark leaderboard.':undefined));
 }
}

const pages={overview,malaysia,vulnerabilities,finance,technology,feed,global:globalPage,war:warPage,politics:politicsPage,ai:aiPage};
const independentRoutes=new Set(['global','war','politics','ai']);
let cyberReady=false,cyberError=false,cyberPromise=null,sitePromise=null;
function render(){
 route=currentRoute();const meta=routes.find(r=>r[0]===route);$('breadcrumb-current').textContent=meta[1];
 document.title='MYSENTRY | '+meta[1];
 for(const n of $('nav').children){const active=n.dataset.route===route;n.classList.toggle('active',active);if(active)n.setAttribute('aria-current','page');else n.removeAttribute('aria-current')}
 const header=E('div'),h=E('h1','',meta[2]);h.id='page-title';header.append(h,E('p','',meta[3]));const aside=E('div','heading-aside');aside.append(E('strong','','PUBLIC INTELLIGENCE'),E('div','','Malaysia · Global'));$('page-heading').replaceChildren(header,aside);
 $('global-filters').hidden=route==='sources'||route==='global'||route==='war'||route==='politics'||route==='ai';
 $('reload').style.display='none';
 $('trigger').style.display='none';
 if(!ready){page.replaceChildren(E('div','loading','Loading public intelligence…'));return}
 if(independentRoutes.has(route)){page.replaceChildren();pages[route]();return}
 if(!cyberReady){
  page.replaceChildren();
  if(cyberError){page.append(notice('Unable to load cyber intelligence. Other menus remain available.','error'),B('Retry',()=>{cyberError=false;render()}))}
  else{page.append(E('div','loading','Loading cyber intelligence…'));ensureCyber()}
  return;
 }
 const rows=filterRecords(data.records,filters(),route);$('filter-total').textContent=num(rows.length)+' of '+num(data.records.length)+' retained records';page.replaceChildren();pages[route](rows);
}
async function readData(path){
 const r=await fetch(path,{cache:'no-cache'});if(!r.ok)throw Error('Snapshot request failed');return r.json();
}
function updateSiteMeta(meta){
 data={...data,updated_at:meta.updated_at,health:meta.health||[]};
 $('snapshot-badge').replaceChildren(E('span','dot'),E('span','','Snapshot: '+stamp(meta.updated_at)));
 updateSchedule();
 const successful=meta.sources_ok??getSourceRows(sources,data.health).filter(h=>h.status==='OK').length;
 const total=meta.source_count??sources.length;
 $('side-health').replaceChildren(E('div','legend-item'),E('strong','',num(successful)+' / '+num(total)+' sources OK'),E('div','news-meta','Last refresh: '+stamp(meta.updated_at)));
 $('side-health').firstChild.append(E('span','dot'),E('span','','Source coverage'));
}
function setCyber(next,dir){
 if(!Array.isArray(next.records)||!Array.isArray(next.health)||!Array.isArray(dir))throw Error('Invalid snapshot format');
 data=next;sources=dir;cyberReady=true;cyberError=false;
 const old=$('publisher').value,select=$('publisher');select.replaceChildren();
 const all=E('option','','All publishers');all.value='';select.append(all);
 for(const publisher of unique(data.records.map(r=>r.source)).sort()){const o=E('option','',publisher);o.value=publisher;select.append(o)}
 select.value=[...select.options].some(o=>o.value===old)?old:'';
 updateSiteMeta(next);
}
async function fullCyber(){
 const [next,dir]=await Promise.all([readData('./data/snapshot.json'),readData('./data/sources.json')]);
 setCyber(next,dir);
}
function ensureCyber(){
 if(cyberReady)return Promise.resolve();
 if(cyberPromise)return cyberPromise;
 cyberPromise=(async()=>{
  try{
   const [packed,dir]=await Promise.all([readData('./data/cyber-pack.json'),readData('./data/sources.json')]);
   // A deployment could occur between the metadata and packed-data requests.
   if(packed.updated_at!==data.updated_at)throw Error('Snapshot version changed');
   setCyber({...data,records:unpackRecords(packed)},dir);
  }catch{
   try{await fullCyber()}catch{cyberError=true;}
  }
 })().finally(()=>{cyberPromise=null;if(!independentRoutes.has(currentRoute()))render()});
 return cyberPromise;
}
function load(){
 if(sitePromise)return sitePromise;
 $('reload').disabled=true;$('status').replaceChildren();
 sitePromise=(async()=>{
  try{
   const meta=await readData('./data/site-meta.json');
   if(!Array.isArray(meta.health)||!Number.isInteger(meta.source_count)||!Number.isInteger(meta.sources_ok)||!meta.updated_at)throw Error('Invalid site metadata');
   // No full cyber data request for independent menus.
   if(data.updated_at!==meta.updated_at){cyberReady=false;cyberError=false}
   updateSiteMeta(meta);ready=true;
   if(!independentRoutes.has(currentRoute()))await ensureCyber();
   render();
  }catch{
   try{await fullCyber();ready=true;render()}
   catch{ready=true;cyberError=true;$('status').append(notice('Unable to reload the published snapshot. '+(cyberReady?'Previously loaded records remain visible.':'Independent menus can still load.'),'error'));render()}
  }
 })().finally(()=>{sitePromise=null;$('reload').disabled=false});
 return sitePromise;
}
const SCHEDULE_MINUTES=[12,46];
function nextScheduledRun(){
  const now=new Date();
  const start=Date.UTC(now.getUTCFullYear(),now.getUTCMonth(),now.getUTCDate(),now.getUTCHours(),0,0,0);
  for(const minute of SCHEDULE_MINUTES){
    const cand=new Date(start+minute*60000);
    if(cand.getTime()>now.getTime())return cand;
  }
  return new Date(start+3600000+SCHEDULE_MINUTES[0]*60000);
}
function updateSchedule(){
  const el=$('snapshot-schedule');if(!el)return;
  const next=nextScheduledRun();
  el.textContent=next?'Scheduled hourly at :12 and :46 UTC · next: '+next.toLocaleString():'Scheduled hourly at :12 and :46 UTC';
}
updateSchedule();
route=currentRoute();render();$('reload').onclick=load;load();
$('trigger').onclick=()=>{
  const pass=prompt('Passphrase to start the collector:');
  if(pass===null)return;
  $('status').replaceChildren();
  $('trigger').disabled=true;
  fetch('/api/trigger',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({passphrase:pass})})
    .then(r=>r.json().catch(()=>({ok:false,error:'Unexpected response from the trigger service.'})))
    .then(j=>{
      $('trigger').disabled=false;
      if(j&&j.ok)$('status').append(notice('Collector workflow started. The site updates after the run commits and Vercel deploys.'));
      else $('status').append(notice('Could not start collector: '+((j&&j.error)||'unknown error'),'error'));
    })
    .catch(e=>{$('trigger').disabled=false;$('status').append(notice('Could not reach the trigger service: '+e.message,'error'))});
};
