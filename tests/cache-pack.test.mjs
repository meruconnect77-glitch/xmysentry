import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {packRecords,unpackRecords} from '../web/pack.js';
import {cachedPublicResponse} from '../worker.mjs';
test('cyber packing preserves every public record and field',async()=>{
 const d=JSON.parse(await readFile(new URL('../data/snapshot.json',import.meta.url),'utf8'));
 const p=packRecords(d.records);
 assert.deepEqual(unpackRecords(p),d.records);
 assert.ok(JSON.stringify(p).length < JSON.stringify(d.records).length * .75);
});
test('edge cache uses one public key, only successful GET responses, never trigger or lists',async()=>{
 const entries=new Map();const puts=[];
 const cache={match:async k=>entries.get(k.url)?.clone(),put:async(k,r)=>{entries.set(k.url,r.clone());puts.push(k.url)}};
 let reads=0;const load=async()=>{reads++;return Response.json({records:[{id:1}]})};
 let r=await cachedPublicResponse(new Request('https://test.example/api/ai?one=1'),load,null,cache);
 assert.equal(r.headers.get('X-MYSENTRY-Cache'),'MISS');assert.equal(r.headers.get('Cache-Control'),'public, max-age=300, must-revalidate');
 r=await cachedPublicResponse(new Request('https://test.example/api/ai?two=2'),load,null,cache);
 assert.equal(r.headers.get('X-MYSENTRY-Cache'),'HIT');assert.equal(reads,1);assert.equal(puts.length,1);
 await cachedPublicResponse(new Request('https://test.example/api/trigger',{method:'POST'}),load,null,cache);
 await cachedPublicResponse(new Request('https://test.example/api/global/ofac'),load,null,cache);
 await cachedPublicResponse(new Request('https://test.example/api/global/sanctions'),load,null,cache);
 await cachedPublicResponse(new Request('https://test.example/api/politics'),async()=>Response.json({error:'unavailable'},{status:503}),null,cache);
 assert.equal(puts.length,1);
 const broken={match:async()=>{throw Error('cache down')},put:async()=>{throw Error('cache down')}};
 assert.equal((await cachedPublicResponse(new Request('https://test.example/api/war'),load,null,broken)).status,200);
});
