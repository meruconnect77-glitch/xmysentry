import { neon } from '@neondatabase/serverless';
import { timingSafeEqual } from 'node:crypto';
import { Buffer } from 'node:buffer';

const feeds = new Map([
  ['news', sql => sql`SELECT * FROM news_records ORDER BY published_date DESC NULLS LAST`],
  ['sanctions', sql => sql`SELECT * FROM sanctions_records ORDER BY name`],
  ['ofac', sql => sql`SELECT * FROM ofac_records ORDER BY name`],
  ['sources', sql => sql`SELECT * FROM monitor_rows ORDER BY source`],
  ['meta', async sql => (await sql`SELECT * FROM snapshot_meta WHERE key='current' ORDER BY updated_at_ts DESC LIMIT 1`)[0] ?? null]
]);

function reply(data, status = 200, cache = 'no-store') {
  return Response.json(data, { status, headers: {
    'Cache-Control': cache, 'X-Content-Type-Options': 'nosniff'
  } });
}

async function trigger(request, env) {
  if (request.method !== 'POST') return reply({error:'POST required'}, 405);
  if (!env.GH_TRIGGER_TOKEN || !env.TRIGGER_PASSPHRASE) return reply({error:'Collector unavailable.'}, 503);
  if (request.headers.get('Origin') !== new URL(request.url).origin ||
      request.headers.get('Content-Type')?.split(';')[0] !== 'application/json') {
    return reply({error:'Invalid request.'}, 403);
  }
  const length = Number(request.headers.get('Content-Length'));
  if (!length || length > 2048) return reply({error:'Invalid request size.'}, 413);
  const data = await request.json().catch(() => null);
  const provided = Buffer.from(typeof data?.passphrase === 'string' ? data.passphrase : '');
  const expected = Buffer.from(env.TRIGGER_PASSPHRASE);
  if (provided.length !== expected.length || !timingSafeEqual(provided, expected)) {
    return reply({error:'Unauthorized.'}, 401);
  }
  const result = await fetch('https://api.github.com/repos/meruconnect77-glitch/xmysentry/actions/workflows/refresh.yml/dispatches', {
    method:'POST', redirect:'error',
    headers:{'User-Agent':'MYSENTRY', Authorization:'Bearer '+env.GH_TRIGGER_TOKEN,
             Accept:'application/vnd.github+json','Content-Type':'application/json'},
    body: JSON.stringify({ref:'main'})
  });
  return result.ok ? reply({ok:true,message:'Collector workflow started.'})
                   : reply({error:'Collector could not start.'}, 502);
}

// Only known, public read endpoints may use edge cache. The trigger and
// name-list endpoints are deliberately excluded; never cache errors.
const CACHEABLE = new Set(['/api/ai','/api/politics','/api/war','/api/global/news','/api/global/sources','/api/global/meta']);
export const PUBLIC_CACHE_TTL = 300;
export async function cachedPublicResponse(request, load, ctx, cache = globalThis.caches?.default) {
  const u = new URL(request.url);
  if (request.method !== 'GET' || !CACHEABLE.has(u.pathname)) return load();
  // No endpoint accepts query parameters: bound cardinality and avoid cache poisoning.
  const key = new Request(u.origin + u.pathname + '?cache=mysentry-public-v1', {method:'GET'});
  const tagged = (response, value) => {
    const headers = new Headers(response.headers);
    headers.set('X-MYSENTRY-Cache',value);
    return new Response(response.body,{status:response.status,statusText:response.statusText,headers});
  };
  if(cache) {
    try {
      const hit = await cache.match(key);
      if(hit?.status===200) return tagged(hit,'HIT');
    } catch { /* cache outage does not block database reads */ }
  }
  const fresh = await load();
  if(fresh.status!==200 || fresh.headers.has('Set-Cookie')) return fresh;
  const headers=new Headers(fresh.headers);
  headers.set('Cache-Control','public, max-age='+PUBLIC_CACHE_TTL+', must-revalidate');
  const cacheable=new Response(fresh.body,{status:fresh.status,statusText:fresh.statusText,headers});
  if(cache) {
    const writing=cache.put(key,cacheable.clone()).catch(()=>{});
    if(ctx?.waitUntil)ctx.waitUntil(writing);else await writing;
  }
  return tagged(cacheable,'MISS');
}
const radarReads = new Map([
  ['/api/ai',sql=>sql`SELECT payload FROM public.ai_radar_snapshot WHERE key='current'`],
  ['/api/politics',sql=>sql`SELECT payload FROM public.politics_radar_snapshot WHERE key='current'`],
  ['/api/war',sql=>sql`SELECT payload FROM public.war_radar_snapshot WHERE key='current'`]
]);
function secureAsset(asset) {
  const response = new Response(asset.body, asset);
  response.headers.set('X-Content-Type-Options','nosniff');
  response.headers.set('X-Frame-Options','DENY');
  response.headers.set('Referrer-Policy','strict-origin-when-cross-origin');
  response.headers.set('Permissions-Policy','camera=(), microphone=(), geolocation=()');
  response.headers.set('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'");
  return response;
}
export default {
  async fetch(request, env, ctx) {
    const path = new URL(request.url).pathname;
    try {
      if (path === '/api/trigger') return await trigger(request, env);
      if (path.startsWith('/api/')) {
        const radar=radarReads.get(path);
        const read=feeds.get(path.match(/^\/api\/global\/([a-z]+)$/)?.[1]);
        if(!radar&&!read)return reply({error:'Not found'},404);
        if (request.method !== 'GET') return reply({error:'GET required'},405);
        if (!env.DATABASE_URL) return reply({error:'Data unavailable.'},503);
        return await cachedPublicResponse(request,async()=>{
          const sql=neon(env.DATABASE_URL);
          if(radar){const rows=await radar(sql);return rows[0]?reply(rows[0].payload):reply({error:'Radar not yet collected'},503)}
          return reply(await read(sql));
        },ctx);
      }
      // Existing static files use Cloudflare asset-first routing, with equivalent
      // security headers in web/_headers. This fallback covers unmatched paths.
      return secureAsset(await env.ASSETS.fetch(request));
    } catch {
      return reply({error:'Service unavailable.'},503);
    }
  }
};
