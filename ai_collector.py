"""AI Radar: public publisher RSS/Atom and permitted HTML; no source APIs."""
from __future__ import annotations
import concurrent.futures, hashlib, json, os, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from html.parser import HTMLParser
from global_collector import GlobalFetcher, parse_feed, parse_html_listing, date_of
from intel import canonical

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'data/ai-snapshot.json'
WINDOW = 30
NEWS_CAP, RESEARCH_CAP = 250, 240

def source(id, name, org, method, url, tier, **extra):
    return dict(id=id,name=name,org=org,method=method,url=url,tier=tier,**extra)

SOURCES = [
    source('openai','OpenAI News','OpenAI','rss','https://openai.com/news/rss.xml','Publisher announcement',trusted=True),
    source('anthropic','Anthropic News','Anthropic','html','https://www.anthropic.com/news','Publisher announcement',match=r'/news/[^/]+/?$',exclude=r'/news/(?:announcements|models|research|policy|product|company)/?$',trusted=True),
    source('google-ai','Google AI Blog','Google','rss','https://blog.google/technology/ai/rss/','Publisher announcement'),
    source('google-research','Google Research','Google','rss','https://research.google/blog/rss/','Research institution'),
    source('hf','Hugging Face Blog','Hugging Face','rss','https://huggingface.co/blog/feed.xml','Publisher and community'),
    source('mistral','Mistral News','Mistral AI','html','https://mistral.ai/news','Publisher announcement',match=r'/news/[^/]+/?$',trusted=True),
    source('github','GitHub Changelog','GitHub','rss','https://github.blog/changelog/feed/','Developer changelog'),
    source('nvidia','NVIDIA Blog','NVIDIA','rss','https://blogs.nvidia.com/feed/','Publisher announcement'),
    source('mit','MIT News – Artificial Intelligence','MIT','rss','https://news.mit.edu/rss/topic/artificial-intelligence2','Research institution'),
    source('arxiv-ai','arXiv – Artificial Intelligence','arXiv','rss','https://rss.arxiv.org/rss/cs.AI','Research preprint',preprint=True),
    source('arxiv-ml','arXiv – Machine Learning','arXiv','rss','https://rss.arxiv.org/rss/cs.LG','Research preprint',preprint=True),
    source('bernama','Bernama English','Bernama','rss','https://www.bernama.com/en/rssfeed.php','Media report',local=True),
]

AI = re.compile(r'\b(?:artificial intelligence|AI|machine learning|deep learning|LLMs?|language models?|foundation models?|agentic|AI agents?|generative|ChatGPT|Copilot|Claude|Gemini|Gemma|OpenAI|Anthropic|Hugging Face|Qwen|DeepSeek|Mistral|Llama|LLM|neural networks?|transformers|diffusion models?|AI-powered|robotics)\b', re.I)
RULES=[
 ('Model Tracker',r'\b(new model|model release|model launch|model update|GPT[- ]?\d|GPT[- ]Ada|Claude (?:Opus|Sonnet|Haiku|Fable)|Gemini (?:\d|[A-Z][a-z]+)|Gemma\s?\d|Qwen\s?\d|Mistral\s?\d|Llama\s?\d|DeepSeek|LFM\d|foundation model|multimodal model)\b'),
 ('Agents & Tools',r'\b(agentic|agent|agents|Copilot|Codex|automation|automations|workflow|workflows|coding|developer|tools|tool use|tool calling|image generation|video generation|speech|audio|voice|translation|robotics)\b'),
 ('Open Models',r'\b(open[- ]weight(?:s)?|open[- ]source|open model|open models|open foundation model|local model|on[- ]device|offline|laptops and phones|llama\.cpp|LoRA)\b'),
 ('Research Radar',r'\b(research|benchmark|benchmarks|scientific|scientists|study|paper|preprint|evaluation|experiment|experiments|neural network|machine learning)\b'),
 ('Safety & Governance',r'\b(safety|safeguards?|security scanning|secret scanning|governance|regulation|AI Act|security|privacy|alignment|risk|responsible AI|policy|prompt injection|misuse|cryptography|evaluation|red teaming|constitution|self-improvement|speed limit)\b'),
 ('Industry & Applications',r'\b(finance|financial|enterprise|business|industry|health|healthcare|medicine|science|education|infrastructure|investment|chips|GPU|data center|datacentre|deployment|productivity)\b'),
]
MALAYSIA = re.compile(r'\b(Malaysia|Malaysian|Putrajaya|Kuala Lumpur|NAIO|AI Malaysia)\b',re.I)

class PublicationMeta(HTMLParser):
    """Read only explicit publication dates, never infer them from retrieval time."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.dates=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='meta' and (a.get('property') or a.get('name') or a.get('itemprop') or '').lower() in ('article:published_time','datepublished','date','publication_date','pubdate','publish-date'):
            self.dates.append(a.get('content',''))
        if tag=='time' and a.get('datetime'):
            self.dates.append(a['datetime'])

def explicit_date(blob):
    p=PublicationMeta();p.feed(blob.decode('utf-8','replace'))
    for candidate in p.dates:
        d=date_of(candidate)
        if d:return d
    # JSON-LD datePublished is explicit source metadata.
    for candidate in re.findall(r'"datePublished"\s*:\s*"([^"]+)"',blob.decode('utf-8','replace'))[:3]:
        d=date_of(candidate)
        if d:return d
    return ''

def classify(text, src):
    if not (src.get('trusted') or src.get('preprint') or AI.search(text)):return []
    if src.get('preprint'):return ['Research Radar']
    groups=[key for key,pat in RULES if re.search(pat,text,re.I)]
    if src.get('local') or MALAYSIA.search(text):groups.append('Malaysia AI')
    return groups or ['Industry & Applications']

def access(text):
    if re.search(r'\b(open[- ]weight(?:s)?|open[- ]source|open model|on[- ]device|offline)\b',text,re.I):return 'Open / local mentioned'
    if re.search(r'\b(early access|limited access|private preview|approved partners|research preview|waitlist)\b',text,re.I):return 'Limited / preview mentioned'
    if re.search(r'\b(available now|generally available|rolling out|public preview|free plan)\b',text,re.I):return 'Public availability mentioned'
    return 'Not specified'

def article(row,src,today):
    headline=' '.join(str(row.get('headline') or '').split())[:350]
    summary=' '.join(str(row.get('summary') or '').split())[:1000]
    url=row.get('url') or ''
    parsed=urlsplit(url)
    if not headline or parsed.scheme!='https' or not parsed.hostname or '/api/' in parsed.path:return None
    combined=headline+' '+summary
    groups=classify(combined,src)
    if not groups:return None
    date=row.get('published_date') or ''
    try:
        day=datetime.fromisoformat(date).date()
        if day<today-timedelta(days=WINDOW) or day>today:return None
    except (ValueError,TypeError):return None
    key=canonical(url)
    if src.get('preprint'):
        # Cross-listings and version revisions use a single arXiv record ID.
        m=re.search(r'/abs/([^/?]+)',parsed.path)
        if m:key='arxiv:'+re.sub(r'v\d+$','',m.group(1))
    record_type='Preprint' if src.get('preprint') else 'Publication'
    return dict(id=hashlib.sha256(key.encode()).hexdigest()[:24],headline=headline,url=url,source=src['name'],org=src['org'],tier=src['tier'],type=record_type,published_date=date,collected_at=datetime.now(timezone.utc).isoformat(),categories=groups,access='Not applicable' if src.get('preprint') else access(combined),method='RSS' if src['method']=='rss' else 'HTML')

def collect(src,today):
    state={k:src[k] for k in ('name','org','tier','url','method')}
    state.update(status='Unavailable',records=0)
    try:
        fetcher=GlobalFetcher()
        blob,final,*_=fetcher.get(src['url'],tries=0)
        if '/api/' in urlsplit(final).path:raise ValueError('API-only endpoint skipped')
        rows=parse_feed(blob,src,limit=120 if src.get('preprint') else 95) if src['method']=='rss' else parse_html_listing(blob,src,final,limit=24)
        out=[]
        date_checks=0
        for row in rows:
            if not classify(str(row.get('headline',''))+' '+str(row.get('summary','')),src):continue
            # Fetch at most 8 public article metadata documents when a listing omits dates.
            if not row.get('published_date') and not src.get('preprint') and date_checks<8:
                href=row.get('url','')
                if urlsplit(href).scheme!='https' or '/api/' in urlsplit(href).path:continue
                date_checks+=1
                try:
                    page,end,*_=fetcher.get(href,tries=0)
                    if '/api/' not in urlsplit(end).path:row['published_date']=explicit_date(page)
                except Exception:pass
            if (r:=article(row,src,today)):out.append(r)
        state.update(status='OK' if rows else 'No items',records=len(out))
        return out,state
    except Exception as e:
        state.update(error=str(e)[:160])
        return [],state

def merge(old,new,today):
    allowed={s['name'] for s in SOURCES}
    seen=set();counts={'Publication':0,'Preprint':0};out=[]
    for r in sorted([*new,*old],key=lambda x:(x.get('published_date',''),x.get('collected_at','')),reverse=True):
        if r.get('source') not in allowed or r.get('type') not in counts or r.get('id') in seen:continue
        try:
            date=datetime.fromisoformat(r['published_date']).date()
            if not today-timedelta(days=WINDOW)<=date<=today:continue
        except (KeyError,ValueError,TypeError):continue
        kind=r['type'];cap=RESEARCH_CAP if kind=='Preprint' else NEWS_CAP
        if counts[kind]>=cap:continue
        counts[kind]+=1;seen.add(r['id']);out.append(r)
    return out

def build():
    stamp=datetime.now(timezone.utc);today=stamp.date()
    try: previous=json.loads(OUT.read_text(encoding='utf8'))
    except (ValueError,OSError):previous={}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:results=list(pool.map(lambda s:collect(s,today),SOURCES))
    records=merge(previous.get('records',[]),[r for rows,_ in results for r in rows],today)
    if not records:raise RuntimeError('No automatically collected dated AI references; previous snapshot preserved')
    snapshot={'updated_at':stamp.isoformat(),'window_days':WINDOW,'records':records,'sources':[s for _,s in results],'method':'Public RSS/Atom and permitted HTML only; dated references; preprints separate; access labels are source mentions, not verified availability.'}
    tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(snapshot,ensure_ascii=False,separators=(',',':')),encoding='utf8');tmp.replace(OUT)
    if os.getenv('NEON_DATABASE_URL'):
        from db.neon import _connect
        conn=_connect()
        try:
            cur=conn.cursor();cur.execute("INSERT INTO public.ai_radar_snapshot (key,payload,updated_at) VALUES ('current', %s::jsonb,NOW()) ON CONFLICT (key) DO UPDATE SET payload=EXCLUDED.payload,updated_at=NOW()",[json.dumps(snapshot,ensure_ascii=False)]);conn.commit()
        finally:conn.close()
    print('AI Radar:',len(records),'references;',sum(r['type']=='Preprint' for r in records),'preprints;',sum(s['status']=='OK' for s in snapshot['sources']),'sources OK')
    return snapshot
if __name__=='__main__':build()
