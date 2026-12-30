"""Shared Neon DB helper for MYSENTRY collectors (Python, using pg8000)."""
import os
import ssl
from urllib.parse import urlparse
import pg8000


def _connect():
    url = os.environ.get('NEON_DATABASE_URL', '').strip()
    if not url:
        raise RuntimeError('NEON_DATABASE_URL not set')
    p = urlparse(url)
    return pg8000.connect(
        user=p.username,
        password=p.password,
        host=p.hostname,
        port=p.port or 5432,
        database=p.path.lstrip('/'),
        ssl_context=ssl.create_default_context(),
        timeout=30,
    )


def _exec_many(conn, sql, rows, cols):
    # One network round-trip per batch, not per row. Every caller uses an
    # INSERT VALUES tuple ending in NOW(), followed by ON CONFLICT.
    marker = "(" + ",".join(["%s"] * len(cols)) + ",NOW())"
    if sql.count(marker) != 1:
        raise ValueError("Unexpected bulk upsert SQL shape")
    # A single ON CONFLICT statement cannot process the same key twice.
    # Keep the last row for each primary key, matching sequential upserts.
    unique = list({row[cols[0]]: row for row in rows}.values())
    cur = conn.cursor()
    batch_size = 500
    try:
        for i in range(0, len(unique), batch_size):
            batch = unique[i:i + batch_size]
            statement = sql.replace(marker, ",".join([marker] * len(batch)), 1)
            params = [row.get(c) for row in batch for c in cols]
            cur.execute(statement, params)
            conn.commit()
    finally:
        cur.close()


# ---- News ----
NEWS_COLS = ['id', 'source_id', 'source', 'org', 'headline', 'summary', 'url', 'canonical_url',
             'published_date', 'first_seen', 'collected_at', 'country', 'region', 'asia_asean',
             'malaysia', 'primary_category', 'secondary_tags', 'aml_cft_relevance', 'cyber_relevance',
             'review_priority', 'classification_reason', 'guid', 'image_url', 'content_type',
             'source_type', 'collection_method', 'tier', 'provenance', 'topics', 'cves', 'priority_reason']

NEWS_UPSERT = """
INSERT INTO news_records (id, source_id, source, org, headline, summary, url, canonical_url,
  published_date, first_seen, collected_at, country, region, asia_asean, malaysia,
  primary_category, secondary_tags, aml_cft_relevance, cyber_relevance, review_priority,
  classification_reason, guid, image_url, content_type, source_type, collection_method,
  tier, provenance, topics, cves, priority_reason, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
ON CONFLICT (id) DO UPDATE SET
  headline=EXCLUDED.headline, summary=EXCLUDED.summary, url=EXCLUDED.url,
  published_date=EXCLUDED.published_date, collected_at=EXCLUDED.collected_at,
  country=EXCLUDED.country, region=EXCLUDED.region, primary_category=EXCLUDED.primary_category,
  secondary_tags=EXCLUDED.secondary_tags, aml_cft_relevance=EXCLUDED.aml_cft_relevance,
  cyber_relevance=EXCLUDED.cyber_relevance, review_priority=EXCLUDED.review_priority,
  updated_at=NOW()
"""

# ---- Sanctions ----
SANCTIONS_COLS = ['id', 'ref_number', 'name', 'entity_type', 'country', 'region', 'address',
                  'function', 'document', 'summary', 'source', 'org', 'source_type',
                  'collection_method', 'url', 'canonical_url', 'first_seen', 'collected_at']

SANCTIONS_UPSERT = """
INSERT INTO sanctions_records (id, ref_number, name, entity_type, country, region, address,
  function, document, summary, source, org, source_type, collection_method, url, canonical_url,
  first_seen, collected_at, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
ON CONFLICT (id) DO UPDATE SET
  name=EXCLUDED.name, country=EXCLUDED.country, region=EXCLUDED.region, summary=EXCLUDED.summary,
  collected_at=EXCLUDED.collected_at, updated_at=NOW()
"""

# ---- OFAC ----
OFAC_COLS = ['id', 'ref_number', 'name', 'entity_type', 'program', 'title', 'vessel_flag',
             'remarks', 'source', 'org', 'source_type', 'collection_method', 'url', 'canonical_url',
             'first_seen', 'collected_at']

OFAC_UPSERT = """
INSERT INTO ofac_records (id, ref_number, name, entity_type, program, title, vessel_flag,
  remarks, source, org, source_type, collection_method, url, canonical_url, first_seen,
  collected_at, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
ON CONFLICT (id) DO UPDATE SET
  name=EXCLUDED.name, program=EXCLUDED.program, title=EXCLUDED.title, remarks=EXCLUDED.remarks,
  collected_at=EXCLUDED.collected_at, updated_at=NOW()
"""

# ---- Monitor rows ----
MONITOR_COLS = ['source_id', 'source', 'org', 'url', 'method', 'priority', 'status',
                'last_attempted', 'last_success', 'total_collected', 'new_records',
                'duplicates_excluded', 'latest_error', 'next_refresh', 'note', 'manual_reason']

MONITOR_UPSERT = """
INSERT INTO monitor_rows (source_id, source, org, url, method, priority, status,
  last_attempted, last_success, total_collected, new_records, duplicates_excluded,
  latest_error, next_refresh, note, manual_reason, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
ON CONFLICT (source_id) DO UPDATE SET
  status=EXCLUDED.status, last_attempted=EXCLUDED.last_attempted, last_success=EXCLUDED.last_success,
  total_collected=EXCLUDED.total_collected, new_records=EXCLUDED.new_records,
  latest_error=EXCLUDED.latest_error, note=EXCLUDED.note, updated_at=NOW()
"""

# ---- FATF jurisdictions ----
FATF_COLS = ['id', 'jurisdiction', 'status', 'statement_date', 'effective_date', 'statement_url',
             'source', 'org', 'source_type', 'collection_method', 'first_seen', 'collected_at', 'notes']

FATF_UPSERT = """
INSERT INTO fatf_jurisdictions (id, jurisdiction, status, statement_date, effective_date,
  statement_url, source, org, source_type, collection_method, first_seen, collected_at, notes, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
ON CONFLICT (id) DO UPDATE SET
  status=EXCLUDED.status, statement_date=EXCLUDED.statement_date, collected_at=EXCLUDED.collected_at,
  updated_at=NOW()
"""

FATF_HIST_UPSERT = """
INSERT INTO fatf_history (id, jurisdiction, status, statement_date, effective_date,
  statement_url, source, org, source_type, collection_method, first_seen, collected_at, notes, updated_at)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
ON CONFLICT (id) DO UPDATE SET collected_at=EXCLUDED.collected_at, updated_at=NOW()
"""


def upsert_news(rows):
    conn = _connect()
    try:
        _exec_many(conn, NEWS_UPSERT, rows, NEWS_COLS)
    finally:
        conn.close()


def upsert_sanctions(rows):
    conn = _connect()
    try:
        _exec_many(conn, SANCTIONS_UPSERT, rows, SANCTIONS_COLS)
    finally:
        conn.close()


def upsert_ofac(rows):
    conn = _connect()
    try:
        _exec_many(conn, OFAC_UPSERT, rows, OFAC_COLS)
    finally:
        conn.close()


def upsert_monitor(rows):
    conn = _connect()
    try:
        _exec_many(conn, MONITOR_UPSERT, rows, MONITOR_COLS)
    finally:
        conn.close()


def upsert_fatf(rows):
    conn = _connect()
    try:
        _exec_many(conn, FATF_UPSERT, rows, FATF_COLS)
        _exec_many(conn, FATF_HIST_UPSERT, rows, FATF_COLS)
    finally:
        conn.close()


def upsert_meta(meta):
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO snapshot_meta (key, updated_at, next_refresh, latest_success, collector, notes, counts, updated_at_ts)
            VALUES ('current', %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (key) DO UPDATE SET
              updated_at=EXCLUDED.updated_at, next_refresh=EXCLUDED.next_refresh,
              latest_success=EXCLUDED.latest_success, collector=EXCLUDED.collector,
              notes=EXCLUDED.notes, counts=EXCLUDED.counts, updated_at_ts=NOW()
        """, [meta.get('updated_at'), meta.get('next_refresh'), meta.get('latest_success'),
              meta.get('collector'), meta.get('notes'), __import__('json').dumps(meta.get('counts', {}))])
        conn.commit()
    finally:
        conn.close()


def fetch_all(table, limit=None):
    import json
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT * FROM {table}" + (" LIMIT %s" if limit else ""), [limit] if limit else [])
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return rows
    finally:
        conn.close()


def fetch_news(limit=None):
    return fetch_all('news_records', limit)


def fetch_sanctions(limit=None):
    return fetch_all('sanctions_records', limit)


def fetch_ofac(limit=None):
    return fetch_all('ofac_records', limit)


def fetch_monitor(limit=None):
    return fetch_all('monitor_rows', limit)


def fetch_meta():
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM snapshot_meta WHERE key='current'")
        cols = [d[0] for d in cur.description]
        row = cur.fetchone()
        return dict(zip(cols, row)) if row else None
    finally:
        conn.close()
