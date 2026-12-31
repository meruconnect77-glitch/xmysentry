"""Neutral Malaysian institutional and political news references. RSS and public HTML only."""
from __future__ import annotations
import concurrent.futures, hashlib, json, os, re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from global_collector import GlobalFetcher, parse_feed, parse_html_listing
from intel import canonical

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'data/politics-snapshot.json'
def src(id,name,org,method,url,tier,**extra):
    return dict(id=id,name=name,org=org,method=method,url=url,tier=tier,region='Malaysia',**extra)
SOURCES=[
 src('spr','SPR – official media releases','Election Commission Malaysia','rss','https://spr.gov.my/feed/','Official',match=r'/blog/hebahan/|/km-pru',forced='Election Watch'),
 src('spr-archive','SPR – Official notice archive','Election Commission Malaysia','html','https://spr.gov.my/arkib-kenyataan-media/','Official',match=r'/wp-content/uploads/20\d{2}/[0-9]{2}/.*\.pdf',forced='Election Watch'),
 src('parliament','Dewan Rakyat – Bills register','Parliament of Malaysia','bills','https://www.parlimen.gov.my/bills-dewan-rakyat.html?uweb=dr','Official',forced='Parliament Monitor'),
 src('hansard','Digital Hansard – Parliament','Parliament of Malaysia','html','https://hansard.parlimen.gov.my/katalog/dewan-rakyat','Official',match=r'/hansard/dewan-(rakyat|negara)/20\d\d-\d\d-\d\d',forced='Parliament Monitor'),
 src('hansard-senate','Digital Hansard – Dewan Negara','Parliament of Malaysia','html','https://hansard.parlimen.gov.my/katalog/dewan-negara','Official',match=r'/hansard/dewan-negara/20\d\d-\d\d-\d\d',forced='Parliament Monitor'),
 src('pmo','Prime Minister’s Office – Media','Prime Minister’s Office','html','https://www.pmo.gov.my/ms/kategori/kenyataan-media/','Official',match=r'/ms/(kenyataan-media|ucapan|teks-ucapan|media)/[^/]',forced='Policy & Governance'),
 src('bernama','Bernama English','Bernama','rss','https://www.bernama.com/en/rssfeed.php','Media'),
 src('bernama-bm','Bernama Bahasa Melayu','Bernama','rss','https://www.bernama.com/bm/rssfeed.php','Media'),
 src('bernama-politics','Bernama – Politics','Bernama','html','https://www.bernama.com/en/politics/','Media',match=r'/en/politics/news\.php\?id=\d+',forced='Federal & State Watch'),
 src('bernama-politik','Bernama – Politik','Bernama','html','https://www.bernama.com/bm/politik/','Media',match=r'/bm/politik/news\.php\?id=\d+',forced='Federal & State Watch'),
 src('malaymail','Malay Mail – Malaysia','Malay Mail','rss','https://www.malaymail.com/feed/rss/malaysia','Media'),
 src('mk','Malaysiakini – English news','Malaysiakini','rss','https://www.malaysiakini.com/rss/en/news.rss','Media'),
 src('fmt','Free Malaysia Today','Free Malaysia Today','rss','https://cms.freemalaysiatoday.com/feed','Media',allowed_hosts=['freemalaysiatoday.com']),
 src('umno','UMNO Online','UMNO','rss','https://umno-online.my/feed/','Party publisher',party='UMNO',forced='Party Monitor'),
 src('pas','Berita PAS','PAS','rss','https://berita.pas.org.my/feed/','Party publisher',party='PAS',forced='Party Monitor'),
 src('pkr','Parti Keadilan Rakyat','PKR','rss','https://keadilanrakyat.org/feed/','Party publisher',party='PKR',forced='Party Monitor'),
 src('amanah','Parti Amanah Negara','AMANAH','rss','https://amanah.org.my/feed/','Party publisher',party='AMANAH',forced='Party Monitor'),
 src('dap','DAP Malaysia','DAP','html','https://dapmalaysia.org/en/','Party publisher',party='DAP',forced='Party Monitor',match=r'/en/[^/]+/?$',exclude=r'/(?:about-dap|archive|category|tag|contact|donate|pakatan-harapan-manifesto|privacy|dap-national-congress|diversity-multiculturalism)'),
 src('bersatu','Parti Pribumi Bersatu Malaysia','BERSATU','rss','https://bersatu.org/feed/','Party publisher',party='BERSATU',forced='Party Monitor'),
]
# Groups are topics of public reporting, never voter segmentation or estimates of party support.
TOPICS=[
 ('Cabinet & appointments',r'\b(cabinet|kabinet|reshuffle|rombakan|pelantikan|appointment|ministerial post|jawatan menteri|menteri besar|ketua menteri)\b'),
 ('Parliament & legislation',r'\b(parliament|parlimen|dewan rakyat|dewan negara|hansard|rang undang-undang|ruu|legislation|motion|usul|undian|bacaan kali|bill)\b'),
 ('Elections & electoral administration',r'\b(election\w*|by-election|pilihan raya|pilihanraya|PRU\d*|PRN\d*|PRK|SPR|nomination|penamaan calon|pengundi|pengundian|kerusi kosong|by-election)\b'),
 ('Party & coalition developments',r'\b(umno|DAP|PKR|PAS|BERSATU|AMANAH|MCA|MIC|MUDA|PEJUANG|WARISAN|GPS|GRS|barisan nasional|pakatan harapan|perikatan nasional|coalition|parti politik|political party|unity government|kerajaan perpaduan|party president|majlis kerja tertinggi)\b'),
 ('Governance & integrity',r'\b(corruption|rasuah|SPRM|MACC|integriti|integrity|audit negara|accountability|reformasi institusi|institutional reform|tadbir urus|governance)\b'),
 ('Public policy & finance',r'\b(policy|dasar|belanjawan|budget|subsidi|subsidy|reform|reformasi|cukai|tax|tarif|tariff|peruntukan|allocation)\b'),
 ('Federal & state administration',r'\b(kerajaan negeri|state government|state assembly|dewan undangan negeri|DUN|Menteri Besar|Chief Minister|ketua menteri|kerajaan persekutuan|federal government|majlis mesyuarat kerajaan negeri|EXCO)\b'),
]
# Conservative, explicit state mentions. No inferred demographics, individual political beliefs or voter profiles.
STATES=['Johor','Kedah','Kelantan','Melaka','Negeri Sembilan','Pahang','Pulau Pinang','Perak','Perlis','Sabah','Sarawak','Selangor','Terengganu','Kuala Lumpur','Labuan','Putrajaya']
STATE_ALIAS={'Penang':'Pulau Pinang','Malacca':'Melaka'}
PARTIES=['UMNO','PAS','PKR','DAP','BERSATU','AMANAH','MCA','MIC','MUDA','PEJUANG','WARISAN','GPS','GRS','SUPP','PBB','STAR','PBS','PBRS','UPKO','PBM','PSM','Barisan Nasional','Pakatan Harapan','Perikatan Nasional','Gabungan Parti Sarawak','Gabungan Rakyat Sabah','Parti Keadilan Rakyat','Parti Amanah Negara','Parti Pribumi Bersatu Malaysia','Parti Islam Se-Malaysia']
CLAIM=re.compile(r'\b(dakwa\w*|allege\w*|claim\w*|tuduh\w*|accus\w*|denies|nafi\w*|suspect\w*|spekulasi|rumou?r\w*)\b',re.I)
LOCAL=re.compile(r'\b(Malaysia|Malaysian|Putrajaya|Dewan Rakyat|Dewan Negara|Parlimen|Parliament of Malaysia|Prime Minister Anwar|Perdana Menteri Anwar|Anwar Ibrahim|SPR|SPRM|MACC|UMNO|Malaysia’s)\b',re.I)

def tags(text, choices, case_insensitive=True):
    flags=re.I if case_insensitive else 0
    return [x for x in choices if re.search(r'(?<!\w)'+re.escape(x)+r'(?!\w)',text,flags)]
def breakdown(text):
    states=tags(text,STATES)
    states+= [dst for alias,dst in STATE_ALIAS.items() if tags(text,[alias]) and dst not in states]
    # Party acronyms are uppercase to avoid false matches with ordinary words in Bahasa Melayu or English.
    parties=tags(text,[p for p in PARTIES if p.isupper()],False)+tags(text,[p for p in PARTIES if not p.isupper()])
    return states,list(dict.fromkeys(parties))
def classify(text,source):
    states,parties=breakdown(text)
    if source.get('party') and source['party'] not in parties:parties.append(source['party'])
    topics=[k for k,p in TOPICS if re.search(p,text,re.I)]
    if not source.get('forced') and not topics:return None
    # Do not treat every foreign news headline mentioning a prime minister as Malaysian politics.
    if source['id'] in ('bernama','bernama-bm','fmt') and not(source.get('forced') or states or parties or LOCAL.search(text)):return None
    if not topics and source['tier']=='Party publisher': return None
    categories=[]
    if source.get('forced'):categories.append(source['forced'])
    for topic in topics:
        target={'Cabinet & appointments':'Policy & Governance','Parliament & legislation':'Parliament Monitor','Elections & electoral administration':'Election Watch','Party & coalition developments':'Party Monitor','Governance & integrity':'Policy & Governance','Public policy & finance':'Policy & Governance','Federal & state administration':'Federal & State Watch'}[topic]
        if target not in categories:categories.append(target)
    if states and 'Federal & State Watch' not in categories:categories.append('Federal & State Watch')
    return states,parties,topics or ['Institutional updates'],categories
def article(row,source,today):
    headline=' '.join(str(row.get('headline') or '').split())[:350]
    url=row.get('url') or ''
    if source['id'].startswith('spr') and not re.search(r'(kenyataan media|kenyataan akhbar|pilihan raya|pilihanraya|pengundi|penamaan calon|keputusan penuh|kerusi)',headline,re.I):return None
    if not headline or urlsplit(url).scheme!='https' or not urlsplit(url).hostname:return None
    if source['id']=='pmo' and re.search(r'\b(pembedahan|pemeriksaan kesihatan|medical procedure|surgery|hernia)\b',headline,re.I):return None
    groups=classify(headline,source)
    if not groups:return None
    date=row.get('published_date') or ''
    try:
        d=datetime.fromisoformat(date).date()
        if d<today-timedelta(days=30) or d>today+timedelta(days=1):return None
    except (ValueError,TypeError):date=''
    # Election archive titles contain explicit years; an undated historical notice must not appear as recent.
    if not date and source['id'].startswith('spr'):
        years=re.findall(r'(?<!\d)(20\d{2})(?!\d)',headline)
        if years and int(years[0])<today.year:return None
    states,parties,topics,cats=groups
    kind=('Party publication — allegation or denial, unverified' if source['tier']=='Party publisher' else 'Reported allegation or denial — unverified') if CLAIM.search(headline) else 'Official communication' if source['tier']=='Official' else 'Party publication — attributed position' if source['tier']=='Party publisher' else 'Media report — not independently verified'
    # Headlines only, never repeat allegations as verified; no private data or personal information aggregation.
    key=canonical(url)
    return dict(id=hashlib.sha256(key.encode()).hexdigest()[:24],headline=headline,url=url,source=source['name'],org=source['org'],tier=source['tier'],evidence=kind,published_date=date,collected_at=datetime.now(timezone.utc).isoformat(),states=states,parties=parties,topics=topics,categories=cats,fingerprint=hashlib.sha256(re.sub(r'\W+',' ',headline.casefold()).strip().encode()).hexdigest()[:24])

class BillTable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.rows=[];self.row=None;self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=='tr':self.row=[]
        elif tag in ('td','th') and self.row is not None:self.cell=[]
    def handle_endtag(self,tag):
        if tag in ('td','th') and self.cell is not None and self.row is not None:
            self.row.append(' '.join(' '.join(self.cell).split()));self.cell=None
        elif tag=='tr' and self.row is not None:
            self.rows.append(self.row);self.row=None
    def handle_data(self,txt):
        if self.cell is not None:self.cell.append(txt)
def parse_bills(blob,url):
    p=BillTable();p.feed(blob.decode('utf8','replace'))
    out={}
    for row in p.rows:
        if len(row)<4:continue
        match=re.fullmatch(r'D\.?[RN]\.?\s*\d+\s*/\s*20\d{2}',row[0],re.I)
        if not match or not re.fullmatch(r'20\d{2}',row[1]):continue
        ref=re.sub(r'\s+','',row[0])
        title=row[2][:300];status=row[3][:140]
        if not title or not status:continue
        out[ref]={'reference':ref,'year':row[1],'title':title,'status':status,'url':url,'source':'Parliament of Malaysia'}
    return list(out.values())[:120]

def collect(source,today):
    state={k:source[k] for k in ('name','org','tier','url','method')}
    state.update(status='Unavailable',records=0)
    try:
        blob,final,*_=GlobalFetcher().get(source['url'],tries=0)
        # Public RSS must not lead to an API-only endpoint.
        if '/api/' in urlsplit(final).path:raise ValueError('API-only endpoint skipped')
        if source['method']=='bills':
            bills=parse_bills(blob,source['url'])
            state.update(status='OK' if bills else 'No items',records=len(bills))
            return [],bills,state
        rows=parse_feed(blob,source,limit=95) if source['method']=='rss' else parse_html_listing(blob,source,final,limit=25 if source['id']=='spr-archive' else 30 if source['id'].startswith('bernama-p') else 100)
        # Exclude navigation and non-article metadata, keep only public original publication links.
        items=[r for row in rows if (r:=article(row,source,today))]
        state.update(status='OK' if rows else 'No items',records=len(items))
        return items,[],state
    except Exception as e:
        state.update(error=str(e)[:160])
        return [],[],state

def merge(old,new,today):
    seen=set();fps=set();out=[]
    for row in sorted([*new,*old],key=lambda r:(r.get('published_date') or '',r.get('collected_at') or ''),reverse=True):
        try:
            d=datetime.fromisoformat(row.get('published_date') or row['collected_at'][:10]).date()
            if d<today-timedelta(days=30) or d>today+timedelta(days=1):continue
        except (KeyError,ValueError,TypeError):continue
        if row['id'] in seen or (row['published_date'] and (row['org'],row.get('published_date'),row.get('fingerprint')) in fps):continue
        seen.add(row['id']);fps.add((row['org'],row.get('published_date'),row.get('fingerprint')));out.append(row)
        if len(out)>=600:break
    return out

def build():
    stamp=datetime.now(timezone.utc);today=stamp.date()
    try:previous=json.loads(OUT.read_text(encoding='utf8'))
    except (ValueError,OSError):previous={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(lambda s:collect(s,today),SOURCES))
    records=merge(previous.get('records',[]),[r for rows,_,_ in results for r in rows],today)
    bill_list=[b for _,bills,_ in results for b in bills]
    # Preserve last successful official register on a blocked/empty source; explicitly label fallback.
    bills_stale=not bill_list and bool(previous.get('bills'))
    if bills_stale:bill_list=previous['bills']
    snapshot={'updated_at':stamp.isoformat(),'window_days':30,'records':records,'sources':[s for _,_,s in results],'bills':bill_list,'bills_stale':bills_stale,'bills_mode':previous.get('bills_mode','retained') if bills_stale else 'live' if bill_list else 'unavailable','bills_checked_at':previous.get('bills_checked_at') if bills_stale else stamp.isoformat() if bill_list else None,'method':'Public reporting chronology by themes and explicit state/party mentions; no political persuasion or predictive scores.'}
    tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(snapshot,ensure_ascii=False,separators=(',',':')),encoding='utf8');tmp.replace(OUT)
    if os.getenv('NEON_DATABASE_URL'):
        from db.neon import _connect
        conn=_connect()
        try:
            cur=conn.cursor();cur.execute("INSERT INTO public.politics_radar_snapshot (key,payload,updated_at) VALUES ('current', %s::jsonb,NOW()) ON CONFLICT (key) DO UPDATE SET payload=EXCLUDED.payload,updated_at=NOW()",[json.dumps(snapshot,ensure_ascii=False)]);conn.commit()
        finally:conn.close()
    print('Malaysia Political Radar:',len(records),'references;',sum(s['status']=='OK' for s in snapshot['sources']),'sources OK;',len(bill_list),'official bill records')
    return snapshot
if __name__=='__main__':build()
