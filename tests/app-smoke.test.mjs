import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {packRecords} from '../web/pack.js';

// Lightweight DOM contract test for all routes. This is not a browser/layout test.
class NodeStub {
 constructor(tag='div'){this.tagName=tag;this.children=[];this.dataset={};this.style={};this.value='';this.textContent='';this.checked=false;this.className='';this.events={};this.attributes={};this.hidden=false;this.classList={toggle:(c,force)=>{const set=new Set(this.className.split(' ').filter(Boolean));const on=force??!set.has(c);on?set.add(c):set.delete(c);this.className=[...set].join(' ');return on},add:(c)=>this.classList.toggle(c,true),remove:(c)=>this.classList.toggle(c,false)}}
 append(...nodes){for(const n of nodes){assert.ok(n instanceof NodeStub);this.children.push(n)}}
 replaceChildren(...nodes){this.children=[];this.append(...nodes)}
 get firstChild(){return this.children[0]}
 get options(){return this.children}
 setAttribute(k,v){this.attributes[k]=v}
 removeAttribute(k){delete this.attributes[k]}
 addEventListener(k,fn){this.events[k]=fn}
 showModal(){this.open=true}
 close(){this.open=false}
 querySelector(tag){return walk(this).find(n=>n.tagName===tag)}
}
function walk(e){return [e,...e.children.flatMap(walk)]}
test('all intelligence routes render with retained snapshot, search, CVE evidence and source controls',async()=>{
 const html=await readFile(new URL('../web/index.html',import.meta.url),'utf8');
 const ids=new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],new NodeStub()]));
 ids.get('period').value='all';
 const winEvents={};
 globalThis.Node=NodeStub;
 globalThis.document={getElementById:id=>{assert.ok(ids.has(id),'Missing element: '+id);return ids.get(id)},createElement:t=>new NodeStub(t),createElementNS:(_,t)=>new NodeStub(t)};
 globalThis.window={addEventListener:(k,fn)=>winEvents[k]=fn};
 globalThis.location={hash:'#ai'};
 const requested=[];
 const cyber=JSON.parse(await readFile(new URL('../data/snapshot.json',import.meta.url),'utf8'));
 const directory=JSON.parse(await readFile(new URL('../sources.json',import.meta.url),'utf8'));
 const ofac=[{ref_number:'1',name:'DOE, John',entity_type:'Individual',program:'SDGT',remarks:'DOB 1970'},{ref_number:'2',name:'ACME LTD',entity_type:'Entity',program:'CUBA',remarks:''}];
 let ofacFetches=0;
 globalThis.fetch=async url=>{
  requested.push(url);
  if(url.endsWith('/site-meta.json'))return {ok:true,json:async()=>({updated_at:cyber.updated_at,health:cyber.health,source_count:directory.length,sources_ok:0})};
  if(url.endsWith('/cyber-pack.json'))return {ok:true,json:async()=>({updated_at:cyber.updated_at,...packRecords(cyber.records)})};
  if(url==='/api/ai')return {ok:true,json:async()=>JSON.parse(await readFile(new URL('../data/ai-snapshot.json',import.meta.url),'utf8'))};
  if(url==='/api/politics')return {ok:true,json:async()=>JSON.parse(await readFile(new URL('../data/politics-snapshot.json',import.meta.url),'utf8'))};
  if(url==='/api/war')return {ok:true,json:async()=>JSON.parse(await readFile(new URL('../data/war-snapshot.json',import.meta.url),'utf8'))};
  if(url.endsWith('/assets/war-world.json'))return {ok:true,json:async()=>JSON.parse(await readFile(new URL('../assets/war-world.json',import.meta.url),'utf8'))};
  if(url==='/api/global/ofac'){ofacFetches++;return ofacFetches===1?{ok:false,status:503}:{ok:true,json:async()=>ofac};}
  if(url.startsWith('/api/global/')){const name=url.split('/').pop()+'.json';return {ok:true,json:async()=>JSON.parse(await readFile(new URL('../data/global/'+name,import.meta.url),'utf8'))};}
  const file=url.includes('/global/')?'../data/global/'+url.split('/').pop():url.endsWith('snapshot.json')?'../data/snapshot.json':'../sources.json';
  return {ok:true,json:async()=>JSON.parse(await readFile(new URL(file,import.meta.url),'utf8'))};
 };
 await import('../web/app.js');
 // Explicit reload waits for both document promises and verifies rendering.
 await ids.get('reload').onclick();
 assert.equal(ids.get('status').children.length,0);
 const page=ids.get('page');
 for(let i=0;i<100&&!walk(page).some(n=>n.textContent==='Latest AI developments');i++)await new Promise(r=>setTimeout(r,10));
 assert.ok(walk(page).some(n=>n.textContent==='Latest AI developments'),'Independent AI menu loaded');
 assert.ok(!requested.includes('./data/cyber-pack.json')&&!requested.includes('./data/snapshot.json'),'AI route must not download cyber dataset');
 location.hash='#overview';winEvents.hashchange();
 for(let i=0;i<100&&!walk(page).some(n=>n.tagName==='table');i++)await new Promise(r=>setTimeout(r,10));
 assert.ok(requested.includes('./data/cyber-pack.json'),'Cyber overview lazily downloads packed data');
 assert.ok(!requested.includes('./data/snapshot.json'),'Packed data should avoid full JSON fallback');
 for(const route of ['overview','malaysia','vulnerabilities','finance','technology','feed','global']){
  location.hash='#'+route;winEvents.hashchange();
  if(route!=='global'){assert.ok(walk(page).some(n=>n.tagName==='table'),'No table on '+route);assert.ok(walk(page).some(n=>n.tagName==='tbody'),'No table body on '+route);}
  if(route==='vulnerabilities'){
   const cve=walk(page).find(n=>n.className==='cve-name');
   assert.ok(cve);cve.events.click();
   assert.ok(ids.get('detail-dialog').open);
   assert.ok(ids.get('detail-title').textContent.includes('CVE-'));
   ids.get('close-dialog').onclick();
  }
 }
 const button=text=>walk(page).find(n=>n.tagName==='button'&&n.textContent===text);
  const tabs=walk(page).filter(n=>n.tagName==='button').map(n=>n.textContent);
  assert.ok(!tabs.includes('OFAC'),'OFAC tab should be removed');
  assert.ok(!tabs.includes('Sanctions'),'Sanctions tab should be removed');
  location.hash='#war';winEvents.hashchange();
 for(let i=0;i<100&&!walk(page).some(n=>n.textContent==='Global Conflict Map');i++)await new Promise(r=>setTimeout(r,10));
 assert.ok(walk(page).some(n=>n.textContent==='Global Conflict Map'));
 for(const tab of ['Active Conflicts','Early Warning','Peace Monitor','Global Impact','Sources']){
  const b=walk(page).find(n=>n.tagName==='button'&&n.textContent===tab);assert.ok(b);b.events.click();
  assert.ok(walk(page).some(n=>n.tagName==='table')||walk(page).some(n=>n.className==='empty-state'));
 }
 location.hash='#politics';winEvents.hashchange();
 for(let i=0;i<100&&!walk(page).some(n=>n.textContent==='Coverage by subject');i++)await new Promise(r=>setTimeout(r,10));
 assert.ok(walk(page).some(n=>n.textContent==='Coverage by subject'));
 for(const tab of ['Federal & State Watch','Party Monitor','Election Watch','Policy & Governance','Political Timeline','Sources']){
  const b=walk(page).find(n=>n.tagName==='button'&&n.textContent===tab);assert.ok(b);b.events.click();
  assert.ok(walk(page).some(n=>n.tagName==='table')||walk(page).some(n=>n.className==='empty-state'));
 }
 location.hash='#ai';winEvents.hashchange();
 for(let i=0;i<100&&!walk(page).some(n=>n.textContent==='Latest AI developments');i++)await new Promise(r=>setTimeout(r,10));
 assert.ok(walk(page).some(n=>n.textContent==='Latest AI developments'));
 assert.ok(walk(page).some(n=>n.textContent==='Publication trend'));
 assert.ok(walk(page).some(n=>n.tagName==='svg'&&n.className==='') || walk(page).some(n=>n.attributes.role==='img'));
 for(const tab of ['Model Tracker','Agents & Tools','Open Models','Research Radar','Safety & Governance','Industry & Applications','Sources']){
  const b=button(tab);assert.ok(b,tab);b.events.click();
  assert.ok(walk(page).some(n=>n.tagName==='table')||walk(page).some(n=>n.className==='empty-state'));
  if(tab==='Research Radar')assert.ok(walk(page).some(n=>n.textContent==='Recent research preprints'));
 }
 assert.equal(ids.get('global-filters').hidden,true);
 location.hash='#malaysia';winEvents.hashchange();
 const topicSelect=()=>walk(page).find(n=>n.tagName==='select');
 const total=()=>Number(walk(page).find(n=>n.className==='metric-value').textContent.replace(/,/g,''));
 const all=total(),choice=topicSelect().options.at(-1),expected=Number(choice.textContent.match(/\((\d+)\)$/)[1]);
 assert.ok(expected>0&&expected<all);
 topicSelect().value=choice.value;topicSelect().onchange();
 assert.equal(total(),expected);assert.equal(topicSelect().value,choice.value);
 ids.get('reset').onclick();assert.equal(total(),all);assert.equal(topicSelect().value,'');
 location.hash='#feed';winEvents.hashchange();ids.get('query').value=' IIS ';ids.get('priority').events.change();
 assert.ok(walk(page).some(n=>n.className==='news-title'&&n.textContent));
 ids.get('reset').onclick();assert.equal(ids.get('query').value,'');
 assert.equal(ids.get('period').value,'all');
});
