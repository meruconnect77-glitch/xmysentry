"""Public-source intelligence collector for the Global Intelligence module."""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import html as htmlmod
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

try:
    from db.neon import (upsert_news, upsert_sanctions, upsert_ofac, upsert_monitor,
                         upsert_fatf, upsert_meta, fetch_news, fetch_sanctions, fetch_ofac,
                         fetch_monitor, fetch_meta)
    NEON_AVAILABLE = True
except Exception:
    NEON_AVAILABLE = False

from collector import Page, date_of
from intel import ROOT, canonical, now

CONFIG_PATH = ROOT / 'global_sources.json'
OUT = ROOT / 'data' / 'global'
SOURCES = None
# Individual designation/name lists are intentionally idle. News and updates remain active.
NAME_COLLECTION_ENABLED = False
NAME_COLLECTION_METHODS = {'xml_sanctions', 'csv_ofac'}
UA = 'MYSENTRY/3.0 (public intelligence reader)'
TIMEOUT = 15
MAX_BYTES = 25_000_000
MAX_ITEMS = 120
MAX_FEEDS = 5


class FetchError(Exception):
    pass


class GlobalFetcher:
    def __init__(self):
        self.cache = {}
        self.last = {}

    def _raw(self, url):
        if urlsplit(url).scheme != 'https':
            raise FetchError('Only HTTPS sources are accepted')
        req = Request(url, headers={'User-Agent': UA, 'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/html, */*'})
        with urlopen(req, timeout=TIMEOUT) as response:
            if urlsplit(response.geturl()).scheme != 'https':
                raise FetchError('Non-HTTPS redirect')
            blob = response.read(MAX_BYTES + 1)
            if len(blob) > MAX_BYTES:
                raise FetchError('Response exceeds download limit')
            if blob[:2] == b'\x1f\x8b' or 'gzip' in response.headers.get('Content-Encoding', '').lower():
                try:
                    blob = gzip.decompress(blob)
                except Exception:
                    pass
            return blob, response.geturl(), response.headers.get('Content-Type', ''), dict(response.headers)

    def get(self, url, tries=2):
        parts = urlsplit(url)
        root = f'{parts.scheme}://{parts.netloc}'
        if root not in self.cache:
            parser = RobotFileParser(root + '/robots.txt')
            try:
                blob, _, _, _ = self._raw(root + '/robots.txt')
                parser.parse(blob.decode('utf-8', 'replace').splitlines())
            except HTTPError as exc:
                if exc.code == 404:
                    parser.parse([])
                else:
                    raise FetchError(f'robots.txt HTTP {exc.code}; collection skipped') from None
            except Exception as exc:
                raise FetchError(f'Cannot verify robots.txt ({type(exc).__name__}); collection skipped') from None
            self.cache[root] = parser
        parser = self.cache[root]
        if not parser.can_fetch(UA, url):
            raise FetchError('robots.txt disallows collection')
        delay = max(1, parser.crawl_delay(UA) or parser.crawl_delay('*') or 1)
        if delay > 20:
            raise FetchError('Crawl delay exceeds collector budget')
        for attempt in range(tries + 1):
            wait = max(0, delay - (time.monotonic() - self.last.get(root, 0)))
            if wait > 0:
                time.sleep(wait)
            try:
                blob, final, ctype, headers = self._raw(url)
                self.last[root] = time.monotonic()
                return blob, final, ctype, headers
            except HTTPError as exc:
                self.last[root] = time.monotonic()
                if exc.code in (429, 500, 502, 503, 504) and attempt < tries:
                    retry = exc.headers.get('Retry-After') if exc.headers else None
                    try:
                        wait = int(retry) if retry else min(30, 2 ** (attempt + 1))
                    except ValueError:
                        wait = min(30, 2 ** (attempt + 1))
                    time.sleep(min(wait, 30))
                    continue
                raise FetchError(f'HTTP {exc.code}') from None
            except Exception as exc:
                self.last[root] = time.monotonic()
                if attempt < tries:
                    time.sleep(min(30, 2 ** (attempt + 1)))
                    continue
                raise FetchError(f'{type(exc).__name__}: {exc}') from None


FETCHER = GlobalFetcher()


def fetch_bytes(url):
    return FETCHER.get(url)


def _local(tag):
    return tag.split('}')[-1].lower()


def _text(element, *names):
    for name in names:
        for item in element.iter():
            if _local(item.tag) == name and (item.text or '').strip():
                return ' '.join(item.text.split())
    return ''


def _all(element, name):
    return [item for item in element.iter() if _local(item.tag) == name]


def _children(element, name):
    return [item for item in element if _local(item.tag) == name]


def _strip_html(value):
    value = re.sub(r'<[^>]+>', ' ', value or '')
    return ' '.join(htmlmod.unescape(value).split())


def _same_site(a, b):
    return (urlsplit(a).hostname or '').removeprefix('www.') == (urlsplit(b).hostname or '').removeprefix('www.')


def _allowed(link, source, base=None):
    host = (urlsplit(link).hostname or '').removeprefix('www.')
    return _same_site(link, source.get('url', '')) or (base and _same_site(link, base)) or host in (source.get('allowed_hosts') or [])


def _dedup_key(source, url, guid='', headline='', ref=''):
    guid = (guid or '').strip()
    if guid and len(guid) >= 8 and not re.search(r'(generic|no id|undefined|n/a)', guid, re.I):
        return 'guid:' + guid.lower()
    key = canonical(url)
    if key:
        return 'url:' + key
    if ref:
        return 'ref:' + ref.lower()
    return 'title:' + re.sub(r'\s+', ' ', headline).strip().lower()[:300]


AML_RE = re.compile(r'\bAML\b|anti-money laundering|\bCFT\b|\bCPF\b|compliance|KYC|due diligence|sanction|financial crime|money laundering|terrorist financing|proliferation|fraud|scam|corruption|bribery|asset recovery|virtual asset|crypto|launder', re.I)
CYBER_RE = re.compile(r'cyber|cybersecurity|cybercrime|ransom|malware|phishing|data breach|data leak|breach|vulnerab|exploit|zero.day|ddos|botnet|infostealer|backdoor|espionage|identity theft|account takeover|credential|network intrusion', re.I)
AML_CATEGORIES = {'Money Laundering', 'Financial Crime', 'Terrorist Financing', 'Proliferation Financing', 'Sanctions', 'Fraud and Scam', 'Corruption and Bribery', 'Asset Recovery', 'Virtual Assets'}
CYBER_CATEGORIES = {'Cybersecurity', 'Fraud and Scam', 'Organised Crime'}
ASEAN = re.compile(r'malaysia|indonesia|singapore|thailand|vietnam|philippines|brunei|cambodia|myanmar|laos|timor', re.I)
COUNTRIES = {
    'malaysia': 'Malaysia', 'indonesia': 'Indonesia', 'singapore': 'Singapore', 'thailand': 'Thailand',
    'vietnam': 'Vietnam', 'philippines': 'Philippines', 'brunei': 'Brunei', 'cambodia': 'Cambodia',
    'myanmar': 'Myanmar', 'laos': 'Laos', 'timor-leste': 'Timor-Leste', 'india': 'India',
    'pakistan': 'Pakistan', 'afghanistan': 'Afghanistan', 'iran': 'Iran', 'syria': 'Syria',
    'yemen': 'Yemen', 'iraq': 'Iraq', 'lebanon': 'Lebanon', 'saudi arabia': 'Saudi Arabia',
    'united arab emirates': 'UAE', 'qatar': 'Qatar', 'kuwait': 'Kuwait', 'bahrain': 'Bahrain',
    'oman': 'Oman', 'ethiopia': 'Ethiopia', 'somalia': 'Somalia', 'nigeria': 'Nigeria',
    'ghana': 'Ghana', 'kenya': 'Kenya', 'congo': 'Congo', 'russia': 'Russia', 'ukraine': 'Ukraine',
    'china': 'China', 'taiwan': 'Taiwan', 'north korea': 'DPRK', 'south korea': 'South Korea',
    'japan': 'Japan', 'bangladesh': 'Bangladesh', 'sri lanka': 'Sri Lanka',
}
CATEGORY_RULES = [
    ('Money Laundering', r'money\s*launder|laundering|placement|layering|integration|suspicion (?:report|activity)|transaction monitoring|trade-based money laundering'),
    ('Financial Crime', r'financial crime|financial scandal|corporate fraud|bank fraud|wire fraud|payment fraud|card fraud|insider trading|market manipulation|embezzlement|misappropriation'),
    ('Terrorist Financing', r'terrorist financing|terrorist fund|funding of terrorism|terrorist group|funding terrorist'),
    ('Proliferation Financing', r'proliferation financing|wmd|weapons of mass destruction|missile|nuclear|chemical|biological|dual-use'),
    ('Terrorism', r'terroris|terrorist|terrorist group|jihad|islamic state|al-qaeda|isis|terror attack'),
    ('Sanctions', r'\bsanction|designat|consolidated list|restricted entity|blocking|asset freeze|targeted sanction'),
    ('Cybersecurity', r'cyber(?:security|crime|attack|threat)?|malware|ransom(?:ware)?|phishing|data breach|data leak|breach|vulnerab|exploit|zero.day|ddos|botnet|infostealer|backdoor|\bapt\b|espionage'),
    ('Fraud and Scam', r'fraud|scam|credential|phishing|identity theft|investment scam|romance scam|business email compromise|advance-fee|consumer fraud|insurance fraud|tax fraud|cyber fraud'),
    ('Organised Crime', r'organised crime|organized crime|criminal network|gang|mafia|drug traffick|smuggling|trafficking|extortion|criminal syndicate|illegal mining'),
    ('Human Trafficking', r'traffick|human traffic|forced labour|forced labor|trafficking in persons|modern slavery|scam (?:centre|compound)'),
    ('Drug Trafficking', r'drug traffick|narcotic|trafficking.*drugs|controlled substance|precursor|cocaine|heroin|fentanyl'),
    ('Corruption and Bribery', r'corrupt|brib|embezzl|gratuity|influence peddling|conflict of interest'),
    ('Asset Recovery', r'asset recovery|stolen asset|frozen asset|confiscat|restitution|proceeds of crime'),
    ('Virtual Assets', r'virtual asset|crypto|bitcoin|blockchain|stablecoin|tokenized|digital asset'),
    ('Regulatory Developments', r'regulatory|regulation|guidance|recommendation|standard|framework|rule ?making|notice of proposed|supervisory|compliance (?:requirement|rule)|fatf recommendation|mutual evaluation'),
    ('Geopolitical Risk', r'geopolitical|conflict|tension|diplomatic|invasion|occupation|territorial|border|coup|election'),
    ('Armed Conflict', r'armed conflict|civil war|war |invasion|ceasefire|hostage|military operation'),
    ('Peacekeeping', r'peacekeeping|peace keep|peace process|monitoring mission'),
    ('Humanitarian Crisis', r'humanitarian|crisis|disaster|famine|flood|earthquake|refugee|displaced|aid (?:crisis|response)|food insecurity'),
    ('Human Rights', r'human rights|abuse|persecution|torture|freedom of expression|detention|trial'),
    ('Food Security', r'food security|famine|malnutrition|hunger|crop failure|food supply'),
    ('Public Health Security', r'public health|epidemic|pandemic|outbreak|health (?:emergency|security)|disease|vaccin'),
]
CATEGORY_ORDER = [category for category, _ in CATEGORY_RULES] + ['General Intelligence']


def _score(text):
    low = text.lower()
    scored = []
    for category, pattern in CATEGORY_RULES:
        count = len(re.findall(pattern, low, re.I))
        if count:
            scored.append((count, category))
    if not scored:
        return 'General Intelligence', []
    scored.sort(key=lambda pair: (-pair[0], CATEGORY_ORDER.index(pair[1]) if pair[1] in CATEGORY_ORDER else 99))
    return scored[0][1], [category for _, category in scored[1:6]]


def classify(text):
    primary, secondary = _score(text)
    low = text.lower()
    thematic = []
    if AML_RE.search(low):
        thematic.append('AML/CFT')
    if CYBER_RE.search(low):
        thematic.append('Cybersecurity')
    if re.search(r'sanction|designat', low, re.I):
        thematic.append('Sanctions')
    if ASEAN.search(low):
        thematic.append('Malaysia/ASEAN')
    secondary = list(dict.fromkeys(secondary + thematic))[:8]
    aml = bool(AML_RE.search(low)) or primary in AML_CATEGORIES
    cyber = bool(CYBER_RE.search(low)) or primary in CYBER_CATEGORIES
    reason = 'No category keyword match; retained as General Intelligence.' if not any(re.search(pattern, text, re.I) for _, pattern in CATEGORY_RULES) else f'Primary category matched local rules ({primary}); secondary tags from keyword matches.'
    return primary, secondary, aml, cyber, reason


def detect_region(text, source):
    low = text.lower()
    found = [name for pattern, name in COUNTRIES.items() if re.search(r'\b' + re.escape(pattern) + r'\b', low)]
    country = found[0] if found else ''
    asia = bool(ASEAN.search(low)) or any(name in {'Malaysia', 'Indonesia', 'Singapore', 'Thailand', 'Vietnam', 'Philippines', 'Brunei', 'Cambodia', 'Myanmar', 'Laos', 'Timor-Leste'} for name in found)
    if 'malaysia' in low or source.get('region') == 'Malaysia':
        region = 'Malaysia'
    elif asia:
        region = 'ASEAN'
    else:
        region = source.get('region') or 'Global'
    return country, region, asia


def priority_for(text, source, aml, cyber, primary):
    high = re.search(r'designat|sanctions (?:list|designation|listing)|terrorist financing|proliferation|ransomware|actively (?:exploited|attack|crime)|critical (?:infrastructure|vulnerability)|human traffick|forced labour|forced labor|scam (?:centre|compound)|underground banking|cyber fraud|drug traffick|organised crime|corrupt|brib', text, re.I)
    medium = re.search(r'money laundering|financial crime|fraud|scam|corruption|bribery|terroris|prolifer|asset recovery|virtual asset|regulatory|geopolitical|armed conflict|peacekeeping|humanitarian|human rights|food security|public health', text, re.I)
    if high:
        return 'Review now', 'High-risk keyword/classification match; verify against the original official source.'
    if medium:
        if source.get('priority') == 'Critical':
            return 'High attention', 'Critical-source match; review before publication.'
        return 'Monitor', 'Relevant keyword/classification match; manual review recommended.'
    if aml or cyber:
        return 'Monitor', 'Relevance flag from local keyword rules; manual review recommended.'
    if primary == 'General Intelligence':
        return 'Informational', 'No strong category match; General Intelligence.'
    return 'Monitor', 'Classification match; manual review recommended.'


def make_news(source, headline, url, date='', summary='', content_type='news', guid='', image_url=None):
    headline = ' '.join((headline or '').split())[:350]
    summary = ' '.join((summary or '').split())[:1000]
    primary, secondary, aml, cyber, reason = classify(headline + ' ' + summary)
    country, region, asia = detect_region(headline + ' ' + summary, source)
    priority, priority_reason = priority_for(headline + ' ' + summary, source, aml, cyber, primary)
    key = _dedup_key(source, url, guid, headline)
    method = source.get('method')
    if method in ('rss', 'atom'):
        source_type, collection = 'RSS', 'RSS' if method == 'rss' else 'Atom'
    elif method == 'xml_sanctions':
        source_type, collection = 'XML', 'XML download'
    elif method == 'rss_html':
        source_type, collection = 'RSS + HTML', 'RSS + HTML'
    elif method == 'discovery':
        source_type, collection = 'RSS', 'Feed discovery'
    elif method == 'fatf_jurisdictions':
        source_type, collection = 'HTML', 'HTML extraction'
    else:
        source_type, collection = 'HTML', 'HTML extraction'
    return {
        'id': hashlib.sha256(key.encode()).hexdigest()[:24],
        'source_id': source['id'], 'source': source['name'], 'org': source['org'],
        'source_type': source_type, 'collection_method': collection,
        'headline': headline, 'summary': summary, 'url': url, 'canonical_url': canonical(url),
        'published_date': date or '', 'first_seen': now(), 'collected_at': now(),
        'country': country, 'region': region, 'asia_asean': asia, 'malaysia': region == 'Malaysia',
        'primary_category': primary, 'secondary_tags': secondary,
        'aml_cft_relevance': bool(aml), 'cyber_relevance': bool(cyber),
        'review_priority': priority, 'classification_reason': reason,
        'guid': guid or None, 'image_url': image_url or None, 'content_type': content_type,
    }


def parse_feed(blob, source, limit=MAX_ITEMS):
    try:
        root = ET.fromstring(blob)
    except ET.ParseError as exc:
        raise FetchError(f'Invalid feed XML: {exc}') from None
    if _local(root.tag) not in ('rss', 'feed'):
        raise FetchError('Not a RSS/Atom feed')
    entries = _all(root, 'item') + _all(root, 'entry')
    seen = set()
    out = []
    for element in entries[:limit * 3]:
        title = _text(element, 'title') or _text(element, 'name')
        link = ''
        for item in _children(element, 'link'):
            href = item.get('href')
            if href and (item.get('rel', 'alternate') in ('', 'alternate') or not link):
                link = href
        if not link:
            for item in _all(element, 'link'):
                if item.get('href') and item.get('rel', 'alternate') == 'alternate':
                    link = item.get('href')
                    break
        if not link:
            for item in _children(element, 'link'):
                if (item.text or '').strip():
                    link = item.text.strip()
                    break
        if not title or not link:
            continue
        guid = _text(element, 'guid', 'id') or link
        if guid in seen or canonical(link) in seen:
            continue
        seen.add(guid)
        seen.add(canonical(link))
        summary = _text(element, 'description', 'summary', 'content')
        image = ''
        for item in _all(element, 'media:content') + _all(element, 'enclosure'):
            if item.get('url'):
                image = item.get('url')
                break
        if not image:
            for item in _all(element, 'link'):
                if 'image' in (item.get('rel') or '').lower() or (item.get('type') or '').startswith('image/'):
                    image = item.get('href')
                    break
        out.append(make_news(source, title, link, date_of(_text(element, 'pubdate', 'published', 'updated', 'date')) or date_of(urlsplit(link).path), _strip_html(summary), source.get('content_type') or 'news', guid, image or None))
        if len(out) >= limit:
            break
    return out


def parse_html_listing(blob, source, base, limit=MAX_ITEMS):
    doc = Page()
    doc.feed(blob.decode('utf-8', 'replace'))
    seen = set()
    out = []
    for href, title, raw in doc.links:
        link = urljoin(base, href)
        if not _allowed(link, source, base):
            continue
        if source.get('match') and not re.search(source['match'], link, re.I):
            continue
        if source.get('exclude') and re.search(source['exclude'], link, re.I):
            continue
        title = _strip_html(title or raw)
        if len(title) < 18 or len(title) > 400:
            continue
        if re.match(r'^(read more|learn more|view more|view all|see all|download|subscribe|click here|home|about|contact)$', title, re.I):
            continue
        key = canonical(link)
        if key in seen:
            continue
        seen.add(key)
        date = date_of(raw) or date_of(title) or date_of(urlsplit(link).path)
        out.append(make_news(source, title, link, date, _strip_html(raw)))
        if len(out) >= limit:
            break
    return out


def _change(source, change_type, ref='', name='', summary='', url='', date='', regime='UN Security Council', previous=None, current=None):
    key = '|'.join([change_type, ref.lower(), date, summary[:120], url])
    return {
        'id': hashlib.sha256(key.encode()).hexdigest()[:24],
        'change_type': change_type, 'ref_number': ref or '', 'name': name[:350],
        'regime': regime, 'summary': summary[:500], 'official_url': url,
        'update_date': date or '', 'detected_at': now(), 'source': source['name'],
        'org': source['org'], 'source_type': 'RSS + HTML', 'collection_method': 'RSS + HTML table',
        'previous_fields': previous or {}, 'new_fields': current or {},
    }


def parse_unsc_updates(rss_blob, html_blob, source):
    changes = []
    seen = set()

    def add(change):
        key = (change['update_date'], change['regime'], change['ref_number'].lower(), change['change_type'], change['official_url'])
        if key in seen:
            return
        seen.add(key)
        changes.append(change)

    if rss_blob:
        try:
            root = ET.fromstring(rss_blob)
        except ET.ParseError:
            root = None
        if root is not None:
            for element in _all(root, 'item') + _all(root, 'entry'):
                title = _text(element, 'title') or ''
                summary = _strip_html(_text(element, 'description', 'summary', 'content'))
                link = ''
                for item in _children(element, 'link'):
                    if item.get('href'):
                        link = item.get('href')
                        break
                if not link:
                    for item in _children(element, 'link'):
                        if (item.text or '').strip():
                            link = item.text.strip()
                            break
                text = title + ' ' + summary
                date = date_of(_text(element, 'pubdate', 'published', 'updated', 'date')) or date_of(link)
                change_type = 'Amendment' if re.search(r'amend|update|revision', text, re.I) else ('Delisting' if re.search(r'delist|remove', text, re.I) else 'New listing')
                ref = ''
                match = re.search(r'(?:ref(?:erence)?(?: number)?|id)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{2,})', text, re.I)
                if match:
                    ref = match.group(1)
                add(_change(source, change_type, ref, title[:350], summary[:500], link, date))
    if html_blob:
        doc = Page()
        doc.feed(html_blob.decode('utf-8', 'replace'))
        rows = [([' '.join(' '.join(p).split()) for p in parts], hrefs) for parts, hrefs in doc.table_rows]
        header_index = None
        for index, (cells, _) in enumerate(rows):
            low = [cell.lower() for cell in cells]
            if any('regime' in cell or 'reference' in cell or 'sanction' in cell for cell in low) and any('date' in cell or 'update' in cell for cell in low):
                header_index = index
                break
        def column(names, default):
            if header_index is None:
                return default
            header = rows[header_index][0]
            for index, cell in enumerate(header):
                if any(name in cell.lower() for name in names):
                    return index
            return default
        date_i = column(('date', 'update'), 0)
        regime_i = column(('regime', 'list', 'sanction'), 1)
        ref_i = column(('ref', 'reference', 'number'), 2)
        type_i = column(('type', 'change', 'action'), 3)
        count_i = column(('count', 'number'), 4)
        start = header_index + 1 if header_index is not None else 0
        for parts, hrefs in rows[start:]:
            if len(parts) < 4:
                continue
            date = date_of(parts[date_i]) if date_i < len(parts) else ''
            regime = parts[regime_i] if regime_i < len(parts) else ''
            ref = parts[ref_i] if ref_i < len(parts) else ''
            type_text = parts[type_i] if type_i < len(parts) else ''
            count = parts[count_i] if count_i < len(parts) else ''
            link = urljoin(source.get('url2') or source['url'], hrefs[0]) if hrefs else source.get('url2') or source['url']
            change_type = 'Delisting' if re.search(r'delist|remove', type_text, re.I) else ('Amendment' if re.search(r'amend|update|revision', type_text, re.I) else 'New listing')
            add(_change(source, change_type, ref, regime, ' '.join(part for part in (regime, ref, type_text, count) if part)[:500], link, date))
    unique = []
    seen_out = set()
    for change in changes:
        key = (change['update_date'], change['regime'], change['ref_number'].lower(), change['change_type'], change['official_url'])
        if key in seen_out:
            continue
        seen_out.add(key)
        unique.append(change)
    return unique


def parse_sanctions_xml(blob, source):
    try:
        root = ET.fromstring(blob)
    except ET.ParseError as exc:
        raise FetchError(f'Invalid sanctions XML: {exc}') from None
    if root.tag == 'CONSOLIDATED_LIST' or root.find('INDIVIDUALS') is not None or root.find('ENTITIES') is not None:
        records = []
        for tag, parent, entity_type in (('INDIVIDUAL', 'INDIVIDUALS', 'Individual'), ('ENTITY', 'ENTITIES', 'Entity')):
            for item in root.findall(f'{parent}/{tag}'):
                first = _text(item, 'first_name')
                second = _text(item, 'second_name')
                third = _text(item, 'third_name')
                fourth = _text(item, 'fourth_name')
                name = ' '.join(part for part in (first, second, third, fourth) if part).strip()
                if not name:
                    name = _text(item, 'name_original_script') or _text(item, 'name')
                ref = _text(item, 'reference_number') or _text(item, 'dataid')
                un_list_type = _text(item, 'un_list_type')
                country = ''
                node = item.find('NATIONALITY/VALUE')
                if node is not None and (node.text or '').strip():
                    country = node.text.strip()
                if not country:
                    for path in ('INDIVIDUAL_ADDRESS/COUNTRY', 'ENTITY_ADDRESS/COUNTRY'):
                        node = item.find(path)
                        if node is not None and (node.text or '').strip():
                            country = node.text.strip()
                            break
                listed_on = _text(item, 'LISTED_ON')
                last_updated_node = item.find('LAST_DAY_UPDATED/VALUE')
                last_updated = last_updated_node.text.strip() if last_updated_node is not None and (last_updated_node.text or '').strip() else ''
                comments = _text(item, 'COMMENTS1')
                summary = ' '.join(part for part in (name, un_list_type, country, comments[:240]) if part)[:500]
                records.append({
                    'id': hashlib.sha256(('sanctions:' + (ref or name).lower()).encode()).hexdigest()[:24],
                    'ref_number': ref or '', 'name': name, 'entity_type': entity_type,
                    'country': country, 'region': 'Malaysia' if re.search(r'malaysia', country, re.I) else ('ASEAN' if re.search(r'asean|indonesia|singapore|thailand|vietnam|philippines|brunei|cambodia|myanmar', country, re.I) else 'Global'),
                    'address': '', 'function': un_list_type, 'document': '', 'summary': summary,
                    'source': 'UN Consolidated Sanctions List', 'org': 'United Nations Security Council',
                    'source_type': 'XML download', 'collection_method': 'XML download',
                    'url': source['url'], 'canonical_url': canonical(source['url']),
                    'first_seen': now(), 'collected_at': now(),
                })
        if not records:
            raise FetchError('No valid sanctions records in XML')
        return records
    try:
        root = ET.fromstring(blob)
    except ET.ParseError as exc:
        raise FetchError(f'Invalid sanctions XML: {exc}') from None
    records = []
    for record in _all(root, 'record'):
        ref = _text(record, 'party_id', 'ref_number', 'reference_number', 'id')
        name_parts = []
        for name in ('name_full', 'name_loose', 'entity_name', 'individual_name', 'first_name', 'last_name'):
            value = _text(record, name)
            if value:
                name_parts.append(value)
        if not name_parts:
            for item in record.iter():
                if 'name' in _local(item.tag) and (item.text or '').strip():
                    name_parts.append(' '.join(item.text.split()))
        name = ' '.join(dict.fromkeys(name_parts))[:350]
        if not ref and not name:
            continue
        def first(*names):
            for item in record.iter():
                if _local(item.tag) in names and (item.text or '').strip():
                    return ' '.join(item.text.split())
            return ''
        country = first('country', 'nationality', 'citizenship')
        address = first('address', 'street', 'city', 'state')
        function = first('function', 'position', 'title', 'occupation')
        document = first('document', 'document_name', 'public_license')
        individual = bool(_text(record, 'individual_name', 'first_name', 'last_name'))
        summary = ' '.join(part for part in (name, function, address, country, document) if part)[:500]
        records.append({
            'id': hashlib.sha256(('sanctions:' + (ref or name).lower()).encode()).hexdigest()[:24],
            'ref_number': ref or '', 'name': name, 'entity_type': 'Individual' if individual else 'Entity',
            'country': country, 'region': 'Malaysia' if re.search(r'malaysia', country, re.I) else ('ASEAN' if re.search(r'asean|indonesia|singapore|thailand|vietnam|philippines|brunei|cambodia|myanmar', country, re.I) else 'Global'),
            'address': address, 'function': function, 'document': document, 'summary': summary,
            'source': 'UN Consolidated Sanctions List', 'org': 'United Nations Security Council',
            'source_type': 'XML download', 'collection_method': 'XML download',
            'url': source['url'], 'canonical_url': canonical(source['url']),
            'first_seen': now(), 'collected_at': now(),
        })
    if not records:
        raise FetchError('No valid sanctions records in XML')
    return records


def parse_ofac_csv(blob):
    """Parse OFAC's headerless SDN.CSV; reject anything that is not a complete file."""
    text = blob.decode('utf-8-sig', 'replace').rstrip()
    # OFAC ends the file with a DOS EOF marker; its absence means a truncated download.
    if not text.endswith('\x1a'):
        raise FetchError('OFAC CSV is incomplete (end-of-file marker missing)')
    records = []
    for row in csv.reader(io.StringIO(text[:-1], newline='')):
        if not row:
            continue
        if len(row) != 12 or not row[0].strip().isdigit():
            raise FetchError('Unexpected OFAC CSV format')
        uid, name, kind, program, title, _, _, _, _, flag, _, remarks = (
            '' if value.strip() == '-0-' else ' '.join(value.split()) for value in row)
        # No per-row timestamps: an unchanged list must produce an unchanged file.
        records.append({
            'id': 'ofac:' + uid, 'ref_number': uid, 'name': name,
            'entity_type': kind.capitalize() or 'Entity',
            'program': program.replace('] [', '; '), 'title': title,
            'vessel_flag': flag, 'remarks': remarks,
        })
    if not records:
        raise FetchError('No valid OFAC records in CSV')
    return records


def parse_ofac_actions(blob, source, limit=MAX_ITEMS):
    """Parse the public index file behind OFAC's Recent Actions page, newest first."""
    try:
        items = json.loads(blob.decode('utf-8-sig', 'replace'))
    except ValueError as exc:
        raise FetchError(f'Invalid OFAC actions JSON: {exc}') from None
    if not isinstance(items, list):
        raise FetchError('Unexpected OFAC actions format')
    valid = [item for item in items if isinstance(item, dict) and item.get('title') and item.get('url') and date_of(item.get('date'))]
    valid.sort(key=lambda item: date_of(item['date']), reverse=True)
    out, seen = [], set()
    for item in valid:
        link = urljoin(source['url'], item['url'])
        if not _allowed(link, source) or canonical(link) in seen:
            continue
        seen.add(canonical(link))
        row = make_news(source, _strip_html(item['title']), link, date_of(item['date']), _strip_html(item.get('category_label')))
        row.update(source_type='JSON', collection_method='JSON index', aml_cft_relevance=True)
        # Shared keyword rules decide the category; OFAC's own label is used only when none match.
        if row['primary_category'] == 'General Intelligence':
            row['primary_category'] = 'Regulatory Developments' if item.get('category') == 'general-licenses' else 'Sanctions'
            row['classification_reason'] = 'No category keyword match; category assigned from the OFAC action type.'
        row['secondary_tags'] = [tag for tag in dict.fromkeys([*row['secondary_tags'], 'Sanctions', 'AML/CFT']) if tag != row['primary_category']]
        out.append(row)
        if len(out) >= limit:
            break
    if not out:
        raise FetchError('No valid OFAC actions in JSON')
    return out


def parse_fatf_jurisdictions(blob, source, limit=200):
    doc = Page()
    doc.feed(blob.decode('utf-8', 'replace'))
    statuses = [
        ('High-risk call for action', r'call for action|high-risk|high risk'),
        ('Increased monitoring', r'increased monitoring|monitor'),
        ('Newly added', r'newly added|added|new jurisdiction'),
        ('Removed', r'removed|deleted|no longer'),
    ]

    def status_for(text):
        return next((name for name, pattern in statuses if re.search(pattern, text, re.I)), None)

    def add(jurisdiction, status, date, url):
        jurisdiction = ' '.join(jurisdiction.split())[:350]
        status = status_for(status) or status
        if not jurisdiction or len(jurisdiction) < 2:
            return
        if not re.search(r'jurisdiction|country|territor|state|region|compliance|monitoring', jurisdiction+' '+status, re.I):
            return
        key = (status.lower(), jurisdiction.lower(), date, url)
        if key in seen:
            return
        seen.add(key)
        out.append({
            'id': hashlib.sha256(('fatf:' + '|'.join(key)).encode()).hexdigest()[:24],
            'jurisdiction': jurisdiction, 'status': status, 'statement_date': date or '',
            'effective_date': '', 'statement_url': url, 'source': source['name'], 'org': source['org'],
            'source_type': 'HTML extraction', 'collection_method': 'HTML extraction',
            'first_seen': now(), 'collected_at': now(), 'notes': 'Official FATF page listing.',
        })
        if len(out) >= limit:
            return

    out, seen = [], set()
    items = [(heading.strip(), heading.strip(), ident) for heading, ident in doc.headers if heading.strip()]
    items.extend((title or raw, title or raw, href) for href, title, raw in doc.links if (title or raw).strip())
    table_rows = []
    for parts, hrefs in doc.table_rows:
        cells = [' '.join(' '.join(p).split()) for p in parts]
        if len(cells) >= 3:
            table_rows.append((cells, hrefs))
    header_index = None
    for index, (cells, _) in enumerate(table_rows):
        low = [cell.lower() for cell in cells]
        if any('jurisdiction' in cell or 'country' in cell for cell in low) and any('status' in cell or 'monitoring' in cell or 'category' in cell for cell in low):
            header_index = index
            break
    if header_index is not None:
        header = table_rows[header_index][0]
        def column(*names):
            for index, cell in enumerate(header):
                if any(name in cell.lower() for name in names):
                    return index
            return -1
        jidx, sidx, didx = column('jurisdiction', 'country', 'territor'), column('status', 'monitoring', 'category'), column('date', 'statement', 'updated')
        if jidx >= 0 and sidx >= 0:
            for cells, hrefs in table_rows[header_index + 1:]:
                if len(cells) <= max(jidx, sidx):
                    continue
                url = urljoin(source.get('url2') or source['url'], hrefs[0]) if hrefs else source.get('url2') or source['url']
                add(cells[jidx], cells[sidx], date_of(cells[didx]) if didx >= 0 and didx < len(cells) else '', url)
    for text, label, ident in items:
        status = status_for(text)
        if not status or not re.search(r'jurisdiction|country|territor|state|region|compliance|monitoring', text, re.I):
            continue
        date = date_of(label) or date_of(text) or date_of(ident)
        url = urljoin(source.get('url2') or source['url'], ident) if ident and ident.startswith('/') else (ident or source.get('url2') or source['url'])
        add(label or text, status, date, url)
    return out


def discover_feeds(blob, base, source, limit=MAX_FEEDS):
    doc = Page()
    doc.feed(blob.decode('utf-8', 'replace'))
    candidates = list(doc.feeds)
    for href, _, _ in doc.links:
        if re.search(r'(feed|rss|atom)', href, re.I):
            candidates.append(href)
    seen = set()
    feeds = []
    for href in candidates:
        absolute = urljoin(base, href)
        if absolute in seen:
            continue
        seen.add(absolute)
        try:
            blob, final, ctype, _ = fetch_bytes(absolute)
            head = blob[:2000].lower()
            if b'<rss' in head or b'<feed' in head or 'xml' in ctype.lower() or 'atom' in ctype.lower():
                feeds.append(absolute)
        except Exception:
            continue
        if len(feeds) >= limit:
            break
    return feeds


def collect_source(source):
    started = now()
    result = {'news': [], 'sanctions': [], 'ofac': [], 'changes': [], 'fatf': [], 'fatf_history': [], 'monitor': None}
    if not NAME_COLLECTION_ENABLED and source['method'] in NAME_COLLECTION_METHODS:
        result['monitor'] = dict(source_id=source['id'], source=source['name'], org=source['org'], url=source.get('url', ''), method=source['method'], priority=source.get('priority', 'High'), status='GREY', last_attempted=None, last_success=None, total_collected=0, new_records=0, duplicates_excluded=0, latest_error='', next_refresh='Paused', note='Name list collection disabled.')
        return result
    if source.get('manual'):
        result['monitor'] = dict(source_id=source['id'], source=source['name'], org=source['org'], url=source.get('url', ''), method='Manual Reference', priority=source.get('priority', 'High'), status='GREY', last_attempted=started, last_success=None, total_collected=0, new_records=0, duplicates_excluded=0, latest_error='Manual lookup resource; no automated collection configured.', next_refresh='Daily', manual_reason='Manual Reference', note='No automated collection configured.')
        return result
    news, sanctions, ofac, changes, fatf, history, errors, methods = [], [], [], [], [], [], [], []

    def fetch(url):
        return fetch_bytes(url)

    def collect_news(url, parser, method_name):
        try:
            blob, final, _, _ = fetch(url)
            rows = parser(blob, source, final) if parser is parse_html_listing else parser(blob, source)
            # Filter: only keep cyber or AML/CFT relevant news for sources with filter_topics
            filter_topics = source.get('filter_topics')
            if filter_topics:
                kept = []
                for row in rows:
                    if 'cyber' in filter_topics and row.get('cyber_relevance'):
                        kept.append(row)
                    elif 'aml_cft' in filter_topics and row.get('aml_cft_relevance'):
                        kept.append(row)
                rows = kept
                print(f'{source["name"]}: filtered {len(rows)} cyber/AML-CFT articles from RSS', flush=True)
            news.extend(rows)
            methods.append(method_name)
            return bool(rows)
        except Exception as exc:
            errors.append(f'{method_name}: {type(exc).__name__}: {str(exc)[:200]}')
            return False

    method = source['method']
    if method == 'xml_sanctions':
        try:
            blob, final, _, _ = fetch(source['url'])
            sanctions.extend(parse_sanctions_xml(blob, source))
            methods.append('XML download')
        except Exception as exc:
            errors.append(f'XML download: {type(exc).__name__}: {str(exc)[:200]}')
    elif method == 'json_ofac_actions':
        collect_news(source['url'], parse_ofac_actions, 'JSON index')
    elif method == 'csv_ofac':
        try:
            blob, final, _, _ = fetch(source['url'])
            ofac.extend(parse_ofac_csv(blob))
            methods.append('CSV download')
        except Exception as exc:
            errors.append(f'CSV download: {type(exc).__name__}: {str(exc)[:200]}')
    elif method == 'rss_html_table':
        rss_blob = html_blob = None
        try:
            rss_blob, _, _, _ = fetch(source['url'])
        except Exception as exc:
            errors.append(f'RSS: {type(exc).__name__}: {str(exc)[:160]}')
        if source.get('url2'):
            try:
                html_blob, _, _, _ = fetch(source['url2'])
            except Exception as exc:
                errors.append(f'HTML: {type(exc).__name__}: {str(exc)[:160]}')
        changes.extend(parse_unsc_updates(rss_blob, html_blob, source))
        methods.append('RSS + HTML table' if changes else 'RSS/HTML')
    elif method == 'fatf_jurisdictions':
        try:
            blob, final, _, _ = fetch(source['url'])
            fatf.extend(parse_fatf_jurisdictions(blob, source))
            methods.append('HTML extraction')
        except Exception as exc:
            errors.append(f'HTML: {type(exc).__name__}: {str(exc)[:160]}')
    elif method == 'discovery':
        try:
            blob, final, _, _ = fetch(source['url'])
            feeds = discover_feeds(blob, final, source)
            for feed in feeds:
                try:
                    feed_blob, feed_final, _, _ = fetch(feed)
                    news.extend(parse_feed(feed_blob, source, limit=60))
                except Exception as exc:
                    errors.append(f'Feed {feed}: {type(exc).__name__}: {str(exc)[:140]}')
            methods.append('RSS discovery' if news else 'HTML discovery')
        except Exception as exc:
            errors.append(f'Discovery: {type(exc).__name__}: {str(exc)[:160]}')
    else:
        if method == 'rss_html':
            collect_news(source['url'], parse_feed, 'RSS')
            if source.get('url2'):
                collect_news(source['url2'], parse_html_listing, 'HTML fallback')
        else:
            collect_news(source['url'], parse_feed if method in ('rss', 'atom') else parse_html_listing, 'RSS' if method == 'rss' else ('Atom' if method == 'atom' else ('RSS + HTML' if method == 'rss_html' else 'HTML')))
            if not news and source.get('url2'):
                collect_news(source['url2'], parse_html_listing, 'HTML fallback')
        if method == 'html' and source.get('paginate'):
            for page in range(2, source['paginate'].get('max_pages', 3) + 1):
                separator = '&' if '?' in source['url'] else '?'
                collect_news(source['url'] + separator + source['paginate']['param'] + '=' + str(page), parse_html_listing, f'HTML page {page}')

    total_items = len(news) + len(sanctions) + len(ofac) + len(changes) + len(fatf)
    if total_items:
        status = 'AMBER' if errors else 'GREEN'
        note = '; '.join(errors[:2]) if errors else ''
        monitor = dict(source_id=source['id'], source=source['name'], org=source['org'], url=source.get('url', ''), method=', '.join(sorted(set(methods))) or source['method'], priority=source.get('priority', 'High'), status=status, last_attempted=now(), last_success=now(), total_collected=total_items, new_records=total_items, duplicates_excluded=0, latest_error='; '.join(errors[:2]) or '', next_refresh='Hourly at :12 and :46 UTC', note=note)
    else:
        status = 'RED' if errors else 'AMBER'
        monitor = dict(source_id=source['id'], source=source['name'], org=source['org'], url=source.get('url', ''), method=', '.join(sorted(set(methods))) or source['method'], priority=source.get('priority', 'High'), status=status, last_attempted=now(), last_success=None, total_collected=0, new_records=0, duplicates_excluded=0, latest_error='; '.join(errors[:2]) or 'No usable records found; check markup, filters or JS rendering.', next_refresh='Every 3 hours', note='Partial collection; previous data retained.' if errors else 'No new records returned; previous data retained.')
    result['news'] = news
    result['sanctions'] = sanctions
    result['ofac'] = ofac
    result['changes'] = changes
    result['fatf'] = fatf
    result['fatf_history'] = fatf
    result['monitor'] = monitor
    return result


def _load(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return default


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def _merge_news(old, new, limit=20000):
    merged = {row['id']: row for row in new}
    for row in old:
        if row['id'] not in merged:
            continue
        prev = merged.get(row['id'])
        if prev and not prev.get('published_date') and row.get('published_date'):
            merged[row['id']] = {**prev, 'published_date': row['published_date']}
    rows = sorted(merged.values(), key=lambda row: (row.get('published_date') or '', row.get('collected_at') or '', row.get('headline') or ''), reverse=True)
    return rows[:limit]


def _merge_sanctions(old, new):
    if not new:
        return old
    return list(new)


def _merge_changes(old, new):
    merged = {row['id']: row for row in old}
    for row in new:
        merged[row['id']] = row
    return list(merged.values())


def _merge_fatf_current(old, new):
    merged = {}
    for row in list(old) + list(new):
        key = (row.get('jurisdiction') or '').lower() + '|' + (row.get('status') or '').lower()
        current = merged.get(key)
        if current is None or (row.get('statement_date') or '') >= (current.get('statement_date') or ''):
            merged[key] = row
    return list(merged.values())


def _merge_fatf_history(old, new):
    merged = {row['id']: row for row in old}
    for row in new:
        merged[row['id']] = row
    return list(merged.values())


def _id_set(rows):
    return {row.get('id') for row in rows if row.get('id')}


def _monitor_counts(source_id, result, previous_news, previous_sanctions, previous_changes, previous_fatf, previous_ofac=()):
    previous = {'news': _id_set(previous_news), 'sanctions': _id_set(previous_sanctions),
                'changes': _id_set(previous_changes), 'fatf': _id_set(previous_fatf),
                'ofac': _id_set(previous_ofac)}
    total = 0
    new = 0
    for key in ('news', 'sanctions', 'ofac', 'changes', 'fatf'):
        for row in result.get(key, []):
            total += 1
            if row.get('id') not in previous[key]:
                new += 1
    return total, new, max(0, total - new)


def refresh():
    OUT.mkdir(parents=True, exist_ok=True)
    previous_news = _load(OUT / 'news.json', [])
    previous_sanctions = _load(OUT / 'sanctions.json', []) if NAME_COLLECTION_ENABLED else []
    previous_ofac = _load(OUT / 'ofac.json', []) if NAME_COLLECTION_ENABLED else []
    previous_changes = _load(OUT / 'sanctions_changes.json', [])
    previous_fatf_current = _load(OUT / 'fatf_jurisdictions.json', [])
    previous_fatf_history = _load(OUT / 'fatf_jurisdiction_history.json', [])
    previous_monitor = {row.get('source_id') or row.get('id'): row for row in _load(OUT / 'sources.json', []) if (row.get('source_id') or row.get('id'))}
    sources = SOURCES or json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    all_news, all_sanctions, all_changes, all_fatf, monitors = [], [], [], [], []
    results_by_source = {}
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=6)
    futures = {pool.submit(collect_source, source): source for source in sources}
    try:
        for future in concurrent.futures.as_completed(futures, timeout=120):
            source = futures[future]
            try:
                result = future.result(timeout=30)
            except Exception as exc:
                result = {'news': [], 'sanctions': [], 'changes': [], 'fatf': [], 'fatf_history': [], 'monitor': dict(source_id=source['id'], source=source['name'], org=source['org'], url=source.get('url', ''), method=source['method'], priority=source.get('priority', 'High'), status='RED', last_attempted=now(), last_success=None, total_collected=0, new_records=0, duplicates_excluded=0, latest_error=type(exc).__name__ + ': ' + str(exc)[:200], next_refresh='Hourly at :12 and :46 UTC', note='Collection failed; previous data retained.')}
            results_by_source[source['id']] = result
            all_news.extend(result.get('news', []))
            all_sanctions.extend(result.get('sanctions', []))
            all_changes.extend(result.get('changes', []))
            all_fatf.extend(result.get('fatf', []))
            monitors.append(result.get('monitor'))
            print(f"{source['name']}: {result.get('monitor', {}).get('status', 'RED')}", flush=True)
    except Exception:
        pass
    finally:
        pool.shutdown(wait=False)

    news = _merge_news(previous_news, all_news)
    sanctions = (_merge_sanctions(previous_sanctions, all_sanctions) if all_sanctions else previous_sanctions) if NAME_COLLECTION_ENABLED else []
    ofac = next((r['ofac'] for r in results_by_source.values() if r.get('ofac')), previous_ofac) if NAME_COLLECTION_ENABLED else []
    changes = _merge_changes(previous_changes, all_changes)
    fatf_current = _merge_fatf_current(previous_fatf_current, all_fatf)
    fatf_history = _merge_fatf_history(previous_fatf_history, all_fatf)
    monitor_rows = []
    for monitor in monitors:
        if monitor is None:
            continue
        result = results_by_source.get(monitor['source_id'], {})
        total, new, duplicates = _monitor_counts(monitor['source_id'], result, previous_news, previous_sanctions, previous_changes, previous_fatf_current, previous_ofac)
        monitor['total_collected'] = total
        monitor['new_records'] = new
        monitor['duplicates_excluded'] = duplicates
        if total and not monitor.get('last_success'):
            monitor['last_success'] = now()
        if not total and not monitor.get('last_success') and monitor.get('status') == 'AMBER':
            monitor['note'] = 'No new records returned; previous data retained.'
        monitor_rows.append(monitor)

    _write(OUT / 'news.json', news)
    if all_sanctions or not NAME_COLLECTION_ENABLED:
        _write(OUT / 'sanctions.json', sanctions)
    if ofac or not NAME_COLLECTION_ENABLED:
        _write(OUT / 'ofac.json', ofac)
    if all_changes or previous_changes:
        _write(OUT / 'sanctions_changes.json', changes)
    if all_fatf or previous_fatf_current or previous_fatf_history:
        _write(OUT / 'fatf_jurisdictions.json', fatf_current)
        _write(OUT / 'fatf_jurisdiction_history.json', fatf_history)
    _write(OUT / 'sources.json', monitor_rows)
    today = datetime.now(timezone.utc).date().isoformat()
    last_seven = (datetime.now(timezone.utc).date() - timedelta(days=7)).isoformat()
    countries = {row.get('country') for row in news if row.get('country')}
    meta = {
        'updated_at': now(),
        'next_refresh': 'Hourly at :12 and :46 UTC via cron-job.org',
        'counts': {
            'news_total': len(news),
            'today': sum(1 for row in news if row.get('published_date') == today),
            'last7': sum(1 for row in news if row.get('published_date') and last_seven <= row['published_date'] <= today),
            'aml_cft': sum(1 for row in news if row.get('aml_cft_relevance')),
            'cyber': sum(1 for row in news if row.get('cyber_relevance')),
            'countries': len(countries),
            'sanctions': len(sanctions),
            'ofac': len(ofac),
            'sanctions_changes': len(changes),
            'fatf_jurisdictions': len(fatf_current),
            'sources': len(monitor_rows),
            'manual_references': sum(1 for row in monitor_rows if row.get('status') == 'GREY'),
        },
        'latest_success': max((row.get('last_success') or '' for row in monitor_rows), default=''),
        'collector': 'global_collector.py',
        'notes': 'Public-source collection only; no APIs or API keys. Unknown publication dates remain unknown. Country mention counts are not country risk ratings.',
    }
    if NEON_AVAILABLE:
        import threading
        upsert_error = [None]
        def _do_upsert():
            try:
                upsert_news(news)
                if NAME_COLLECTION_ENABLED and (all_sanctions or sanctions):
                    upsert_sanctions(sanctions)
                if NAME_COLLECTION_ENABLED and ofac:
                    upsert_ofac(ofac)
                if all_fatf or previous_fatf_current or previous_fatf_history:
                    upsert_fatf(fatf_current)
                upsert_monitor(monitor_rows)
                upsert_meta(meta)
                print('Neon DB: upserted news=%d sanctions=%d ofac=%d sources=%d' % (len(news), len(sanctions), len(ofac), len(monitor_rows)), flush=True)
            except Exception as exc:
                upsert_error[0] = str(exc)[:200]
        t = threading.Thread(target=_do_upsert, daemon=True)
        t.start()
        t.join(timeout=120)
        if t.is_alive():
            print('Neon DB upsert timed out after 120s', flush=True)
        elif upsert_error[0]:
            print('Neon DB upsert failed: %s' % upsert_error[0], flush=True)
    _write(OUT / 'meta.json', meta)
    return meta


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', nargs='+', choices=[source['id'] for source in json.loads(CONFIG_PATH.read_text(encoding='utf-8'))])
    options = parser.parse_args()
    if options.only:
        selected = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        SOURCES = [source for source in selected if source['id'] in options.only]
    meta = refresh()
    print('Global Intelligence: ' + json.dumps(meta['counts'], ensure_ascii=False))
