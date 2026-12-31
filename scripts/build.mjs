import {cp, mkdir, readFile, rm, writeFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {packRecords} from '../web/pack.js';
import {getSourceRows} from '../web/model.js';

const root = fileURLToPath(new URL('../',import.meta.url));
const snapshot=JSON.parse(await readFile(path.join(root,'data/snapshot.json'),'utf8'));
const sources=JSON.parse(await readFile(path.join(root,'sources.json'),'utf8'));
const globalDir=path.join(root,'data','global');
const globalFiles=['news.json','sanctions.json','ofac.json','sanctions_changes.json','fatf_jurisdictions.json','fatf_jurisdiction_history.json','sources.json','meta.json'];
const globalData={};
for (const file of globalFiles) {
  const full=path.join(globalDir,file);
  if (existsSync(full)) globalData[file]=JSON.parse(await readFile(full,'utf8'));
}
if(!Array.isArray(snapshot.records)||!Array.isArray(snapshot.health)||!Array.isArray(sources)) throw new Error('Invalid MYSENTRY dataset');
if(sources.some(s=>typeof s.id!=='string'||typeof s.name!=='string')) throw new Error('Invalid source directory');
if(snapshot.records.some(r=>typeof r.id!=='string'||typeof r.title!=='string'||!Array.isArray(r.cves)||!Array.isArray(r.topics))) throw new Error('Invalid intelligence record');
const dist=path.join(root,'dist');
await rm(dist,{recursive:true,force:true});
await mkdir(path.join(dist,'data'),{recursive:true});
await cp(path.join(root,'web'),dist,{recursive:true});
await cp(path.join(root,'assets'),path.join(dist,'assets'),{recursive:true});
// Publish an explicit allowlist: only public data, frontend code and approved design assets.
await writeFile(path.join(dist,'data/snapshot.json'),JSON.stringify(snapshot));
await writeFile(path.join(dist,'data/sources.json'),JSON.stringify(sources));
// A small metadata file makes AI, War, Politics and Global Intelligence
// independent of the full cyber download. Cyber views receive lossless compact data.
const {records,...siteMeta}=snapshot;
const healthRows=getSourceRows(sources,snapshot.health);
await writeFile(path.join(dist,'data/site-meta.json'),JSON.stringify({...siteMeta,record_count:records.length,source_count:sources.length,sources_ok:healthRows.filter(r=>r.status==='OK').length}));
const packed={updated_at:snapshot.updated_at,...packRecords(records)};
await writeFile(path.join(dist,'data/cyber-pack.json'),JSON.stringify(packed));
await mkdir(path.join(dist,'data','global'),{recursive:true});
for (const file of globalFiles) {
  if (globalData[file] !== undefined) await writeFile(path.join(dist,'data','global',file), JSON.stringify(globalData[file]));
}
const warSnapshot=path.join(root,'data','war-snapshot.json');
if (existsSync(warSnapshot)) {
  const war=JSON.parse(await readFile(warSnapshot,'utf8'));
  if(!Array.isArray(war.records)||!Array.isArray(war.countries)||!Array.isArray(war.sources))throw Error('Invalid War Radar dataset');
  await writeFile(path.join(dist,'data','war-snapshot.json'),JSON.stringify(war));
}
const polSnapshot=path.join(root,'data','politics-snapshot.json');
if (existsSync(polSnapshot)) {
  const pol=JSON.parse(await readFile(polSnapshot,'utf8'));
  if(!Array.isArray(pol.records)||!Array.isArray(pol.sources)||!Array.isArray(pol.bills))throw Error('Invalid Malaysia Political Radar dataset');
  await writeFile(path.join(dist,'data','politics-snapshot.json'),JSON.stringify(pol));
}
const aiSnapshot=path.join(root,'data','ai-snapshot.json');
if (existsSync(aiSnapshot)) {
  const ai=JSON.parse(await readFile(aiSnapshot,'utf8'));
  if(!Array.isArray(ai.records)||!Array.isArray(ai.sources))throw Error('Invalid AI Radar dataset');
  await writeFile(path.join(dist,'data','ai-snapshot.json'),JSON.stringify(ai));
}
console.log('MYSENTRY: built '+snapshot.records.length+' public intelligence records, '+sources.length+' directory entries into dist/');
