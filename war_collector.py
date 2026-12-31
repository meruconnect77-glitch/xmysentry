"""Independent War Radar collector. Public article references only; no APIs or tactical tracking."""
from __future__ import annotations
import concurrent.futures, hashlib, json, os, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from global_collector import GlobalFetcher, parse_feed, parse_html_listing
from intel import canonical

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'data/war-snapshot.json'
SOURCES=json.loads((ROOT/'war_sources.json').read_text())
COUNTRIES=json.loads((ROOT/'assets/war-world.json').read_text())
PATTERNS=[]
for country in COUNTRIES:
    for alias in country['aliases']:
        PATTERNS.append((country['code'],re.compile(r'(?<!\w)'+re.escape(alias)+r'(?!\w)',re.I)))
# Categories are public-source reporting themes, not tactical, predictive or operational intelligence.
RULES={
 'Peace Monitor':r'\b(ceasefire|peace talks?|peace agreement|peace process|truce|mediation|peacekeeping|peace negotiations|diplomatic breakthrough)\b',
 'Early Warning':r'\b(escalat\w*|tensions?|diplomatic crisis|travel (?:warning|advisory)|border dispute|warns? of (?:war|conflict|violence)|risk of (?:war|conflict)|threatens? war|bilateral dispute)\b',
 'Active Conflicts':r'\b(armed conflict|civil war|warfare|war|conflict|hostilities|fighting|invasion|combat|airstrikes?|shelling|bombardment)\b',
 'Global Impact':r'\b(refugees?|displac\w*|humanitarian|aid access|food insecurity|economic sanctions|trade disruption|shipping disruption|energy crisis|oil prices|humanitarian access)\b',
}
CONTEXT=re.compile(r'\b(war|conflict|hostilities|military|ceasefire|peace|humanitarian|refugees?|diplomati\w*|geopolitic\w*|border dispute|sanctions|escalat\w*|invasion)\b',re.I)
FALSE_POSITIVE=re.compile(r'\b(price war|trade war|war on drugs|war of words|world war (?:i|ii)|video game|star wars|console war|culture war|war memorial|war film)\b',re.I)
SENSITIVE=re.compile(r'\b(attack\w*|strike\w*|bomb\w*|shell\w*|shoot\w*|explos\w*|massacre|killed|dead|death toll|casualt\w*|drone\w*|missile\w*|assault\w*|raid\w*|offensive|ambush\w*|weapon\w*)\b',re.I)

def themes(text):
    if FALSE_POSITIVE.search(text) or not CONTEXT.search(text):
        return []
    return [key for key,pattern in RULES.items() if re.search(pattern,text,re.I)]

def country_codes(text):
    found=[]
    for code,pattern in PATTERNS:
        if pattern.search(text) and code not in found:
            found.append(code)
    if 'SSD' in found and not re.search(r'(?<!South )\bSudan\b',text,re.I): found=[x for x in found if x!='SDN']
    if 'COD' in found and 'COG' in found: found.remove('COG')
    return found[:8]

def record(row, source, date_now):
    title=' '.join(str(row.get('headline') or '').split())[:350]
    link=row.get('url') or ''
    if not title or urlsplit(link).scheme!='https' or not urlsplit(link).hostname: return None
    # Only classify on headlines. Do not publish or reconstruct article body, tactical details or casualty numbers.
    categories=themes(title)
    if not categories: return None
    date=row.get('published_date') or ''
    try:
        d=datetime.fromisoformat(date).date()
        if d < date_now-timedelta(days=30) or d>date_now+timedelta(days=1): return None
    except (ValueError,TypeError): date=''
    codes=country_codes(title)
    label=title
    if 'Active Conflicts' in categories or SENSITIVE.search(title):
        names=[next((c['name'] for c in COUNTRIES if c['code']==code),code) for code in codes]
        label=(' / '.join(names)+' — ' if names else '')+'Public report: '+categories[0].lower()
    url=canonical(link)
    return {'id':hashlib.sha256(url.encode()).hexdigest()[:24],'headline':label,'url':link,'source':source['name'],'org':source['org'],'tier':source['tier'],'published_date':date,'collected_at':datetime.now(timezone.utc).isoformat(),'categories':categories,'countries':codes,'evidence':'Official source report' if source['tier']=='Official' else 'Source report; not independently verified','fingerprint':hashlib.sha256(re.sub(r'\W+',' ',title.casefold()).strip().encode()).hexdigest()[:24]}

def collect(source,date_now):
    state={'source':source['name'],'org':source['org'],'url':source['url'],'method':source['method'],'status':'Reference','records':0}
    if source['method']=='reference': return [],state
    try:
        blob,final,*_=GlobalFetcher().get(source['url'],tries=0)
        rows=parse_feed(blob,source,limit=80) if source['method']=='rss' else parse_html_listing(blob,source,final,limit=80)
        items=[r for row in rows if (r:=record(row,source,date_now))]
        state.update(status='OK' if rows else 'No items',records=len(items))
        return items,state
    except Exception as e:
        state.update(status='Unavailable',error=str(e)[:160])
        return [],state

def merge(old,new,date_now):
    merged={}
    fingerprints=set()
    for r in sorted([*new,*old],key=lambda x:(x.get('published_date',''),x.get('collected_at','')),reverse=True):
        try:
            d=datetime.fromisoformat(r.get('published_date') or r['collected_at'][:10]).date()
            if d<date_now-timedelta(days=30) or d>date_now+timedelta(days=1): continue
        except (ValueError,KeyError,TypeError): continue
        if r['id'] in merged or r.get('fingerprint') in fingerprints: continue
        merged[r['id']]=r
        if r.get('fingerprint'): fingerprints.add(r['fingerprint'])
        if len(merged)>=500: break
    return list(merged.values())

def risk(rows,date_now):
    out=[]
    for c in COUNTRIES:
        relevant=[r for r in rows if c['code'] in r['countries'] and r['published_date'] and date_now-timedelta(days=7)<=datetime.fromisoformat(r['published_date']).date()<=date_now]
        if not relevant: continue
        active=[r for r in relevant if 'Active Conflicts' in r['categories']]
        warning=[r for r in relevant if 'Early Warning' in r['categories']]
        active_org={r['org'] for r in active}; warning_org={r['org'] for r in warning}
        # Multiple publication organizations increase review confidence, not event confirmation.
        status='Active Conflict' if len(active_org)>=2 and any(r['tier'] in ('Official','Humanitarian') for r in active) else 'Critical' if len(warning_org)>=2 and any(r['tier']=='Official' for r in warning) else 'Elevated' if active or len(warning_org)>=2 else 'Watch' if warning else 'Monitoring only'
        out.append({'code':c['code'],'country':c['name'],'status':status,'reports':len(relevant),'sources':len({r['org'] for r in relevant}),'active_reports':len(active),'warning_reports':len(warning)})
    order={'Active Conflict':0,'Critical':1,'Elevated':2,'Watch':3,'Monitoring only':4}
    return sorted(out,key=lambda x:(order[x['status']],-x['reports'],x['country']))

def build():
    stamp=datetime.now(timezone.utc); today=stamp.date()
    try: previous=json.loads(OUT.read_text())
    except (ValueError,OSError): previous={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(lambda s:collect(s,today),SOURCES))
    # Reuse fresh, previously collected UN/global public references without duplicating source requests.
    try: existing=json.loads((ROOT/'data/global/news.json').read_text())
    except (ValueError,OSError): existing=[]
    extra=[]
    for x in existing:
        if x.get('org') not in ('United Nations','United Nations Security Council','Channel News Asia'): continue
        # Existing source names are preserved; organization identity avoids double counting.
        src={'name':x.get('source') or x['org'],'org':x['org'],'tier':'Media' if x['org']=='Channel News Asia' else 'Official'}
        if item:=record(x,src,today): extra.append(item)
    news=merge(previous.get('records',[]),[r for group,_ in results for r in group]+extra,today)
    snapshot={'updated_at':stamp.isoformat(),'window_days':30,'records':news,'countries':risk(news,today),'sources':[s for _,s in results],'method':'Country-mention review signals, not confirmed events or forecasts. Unreported countries are unknown.'}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(snapshot,ensure_ascii=False,separators=(',',':')),encoding='utf-8');tmp.replace(OUT)
    if os.getenv('NEON_DATABASE_URL'):
        from db.neon import _connect
        conn=_connect()
        try:
            cur=conn.cursor()
            cur.execute("INSERT INTO public.war_radar_snapshot (key, payload, updated_at) VALUES ('current', %s::jsonb, NOW()) ON CONFLICT (key) DO UPDATE SET payload=EXCLUDED.payload, updated_at=NOW()",[json.dumps(snapshot,ensure_ascii=False)])
            conn.commit()
        finally: conn.close()
    print('War Radar:',len(news),'references;',sum(s['status']=='OK' for s in snapshot['sources']),'sources OK;',len(snapshot['countries']),'countries with dated signals')
    return snapshot

if __name__=='__main__': build()
