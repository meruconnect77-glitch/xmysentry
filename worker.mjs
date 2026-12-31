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

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    try {
      if (path === '/api/ai') {
        if (request.method !== 'GET') return reply({error:'GET required'},405);
        if (!env.DATABASE_URL) return reply({error:'Data unavailable.'},503);
        const sql = neon(env.DATABASE_URL);
        const rows = await sql`SELECT payload FROM public.ai_radar_snapshot WHERE key='current'`;
        if (!rows[0]) return reply({error:'AI Radar not yet collected'},503);
        return reply(rows[0].payload,200,'public, max-age=60, must-revalidate');
      }
      if (path === '/api/politics') {
        if (request.method !== 'GET') return reply({error:'GET required'},405);
        if (!env.DATABASE_URL) return reply({error:'Data unavailable.'},503);
        const sql = neon(env.DATABASE_URL);
        const rows = await sql`SELECT payload FROM public.politics_radar_snapshot WHERE key='current'`;
        if (!rows[0]) return reply({error:'Malaysia Political Radar not yet collected'},503);
        return reply(rows[0].payload,200,'public, max-age=60, must-revalidate');
      }
      if (path === '/api/war') {
        if (request.method !== 'GET') return reply({error:'GET required'},405);
        if (!env.DATABASE_URL) return reply({error:'Data unavailable.'},503);
        const sql = neon(env.DATABASE_URL);
        const rows = await sql`SELECT payload FROM public.war_radar_snapshot WHERE key='current'`;
        if (!rows[0]) return reply({error:'War Radar not yet collected'},503);
        return reply(rows[0].payload,200,'public, max-age=60, must-revalidate');
      }
      if (path === '/api/trigger') return await trigger(request, env);
      if (path.startsWith('/api/')) {
        const read = feeds.get(path.match(/^\/api\/global\/([a-z]+)$/)?.[1]);
        if (!read) return reply({error:'Not found'},404);
        if (request.method !== 'GET') return reply({error:'GET required'},405);
        if (!env.DATABASE_URL) return reply({error:'Data unavailable.'},503);
        return reply(await read(neon(env.DATABASE_URL)), 200, 'public, max-age=60, must-revalidate');
      }
      const asset = await env.ASSETS.fetch(request);
      const response = new Response(asset.body, asset);
      response.headers.set('X-Content-Type-Options','nosniff');
      response.headers.set('X-Frame-Options','DENY');
      response.headers.set('Referrer-Policy','strict-origin-when-cross-origin');
      response.headers.set('Permissions-Policy','camera=(), microphone=(), geolocation=()');
      response.headers.set('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'");
      return response;
    } catch {
      return reply({error:'Service unavailable.'},503);
    }
  }
};

