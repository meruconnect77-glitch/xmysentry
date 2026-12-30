import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import DEFAULT, patch

import global_collector as gc

NONE = ',-0- '
ROW1 = '36,"AEROCARIBBEAN AIRLINES",-0- ,"CUBA] [CUBA-EO14404"' + NONE * 7 + ',"a.k.a. \'X\'."\r\n'
ROW2 = '99,"DOE, John","individual","SDGT","Director"' + NONE * 7 + '\r\n'
SOURCE = {'id': 'ofac-sdn', 'name': 'OFAC', 'org': 'OFAC', 'method': 'csv_ofac', 'url': 'https://example.test/sdn.csv'}


def blob(*rows, end='\x1a'):
    return (''.join(rows) + end).encode()


class OfacTests(unittest.TestCase):
    def test_parses_rows_and_null_markers(self):
        entity, person = gc.parse_ofac_csv(blob(ROW1, ROW2))
        self.assertEqual((entity['entity_type'], entity['program'], entity['title']), ('Entity', 'CUBA; CUBA-EO14404', ''))
        self.assertEqual((person['name'], person['entity_type'], person['title']), ('DOE, John', 'Individual', 'Director'))

    def test_rejects_incomplete_or_invalid_files(self):
        for bad in (blob(ROW1, end=''), blob(), b'<html>error</html>\x1a'):
            with self.assertRaises(gc.FetchError):
                gc.parse_ofac_csv(bad)

    def test_refresh_replaces_list_and_retains_it_on_failure(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(gc, 'OUT', Path(folder)), patch.object(gc, 'SOURCES', [SOURCE]), patch.object(gc, 'NAME_COLLECTION_ENABLED', True), patch.object(gc, 'NEON_AVAILABLE', False):
            def run(content):
                with patch.object(gc, 'fetch_bytes', return_value=(content, '', '', {})):
                    gc.refresh()
                return [r['ref_number'] for r in json.loads((Path(folder) / 'ofac.json').read_text(encoding='utf-8'))]
            self.assertEqual(run(blob(ROW1, ROW2)), ['36', '99'])
            self.assertEqual(run(blob(ROW2)), ['99'])
            self.assertEqual(run(b'broken'), ['99'])
            self.assertFalse((Path(folder) / 'sanctions.json').exists())


    def test_idle_name_lists_do_not_fetch_or_reimport_and_news_continues(self):
        self.assertFalse(gc.NAME_COLLECTION_ENABLED)
        sanctions_source = {'id': 'un-list', 'name': 'UN name list', 'org': 'UN',
                            'method': 'xml_sanctions', 'url': 'https://example.test/list.xml'}
        news_source = {'id': 'news', 'name': 'News', 'org': 'News',
                       'method': 'rss', 'url': 'https://example.test/news.xml'}
        feed = b'<rss><channel><item><title>Cybersecurity alert</title><link>https://example.test/news/1</link><pubDate>Wed, 30 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>'
        with tempfile.TemporaryDirectory() as folder, patch.object(gc, 'OUT', Path(folder)), patch.object(gc, 'SOURCES', [SOURCE, sanctions_source, news_source]), patch.object(gc, 'NEON_AVAILABLE', True):
            for name in ('sanctions', 'ofac'):
                (Path(folder) / (name + '.json')).write_text('[{"id":"old","name":"stale fixture"}]', encoding='utf-8')
            with patch.object(gc, 'fetch_bytes', return_value=(feed, news_source['url'], '', {})) as fetch, patch.multiple(gc, upsert_news=DEFAULT, upsert_sanctions=DEFAULT, upsert_ofac=DEFAULT, upsert_fatf=DEFAULT, upsert_monitor=DEFAULT, upsert_meta=DEFAULT, create=True) as db:
                meta = gc.refresh()
                fetch.assert_called_once_with(news_source['url'])
                db['upsert_sanctions'].assert_not_called()
                db['upsert_ofac'].assert_not_called()
                db['upsert_news'].assert_called_once()
                self.assertEqual(len(db['upsert_news'].call_args.args[0]), 1)
                db['upsert_meta'].assert_called_once_with(meta)
                self.assertEqual((meta['counts']['sanctions'], meta['counts']['ofac'], meta['counts']['news_total']), (0, 0, 1))
            for name in ('sanctions', 'ofac'):
                self.assertEqual(json.loads((Path(folder) / (name + '.json')).read_text(encoding='utf-8')), [])


class OfacActionsTests(unittest.TestCase):
    source = {'id': 'ofac-recent-actions', 'name': 'OFAC Recent Actions', 'org': 'OFAC', 'method': 'json_ofac_actions',
              'url': 'https://ofac.treasury.gov/recent-actions/index.json'}

    def test_actions_become_dated_sanctions_news(self):
        def item(title, date, url):
            return {'title': title, 'date': date, 'url': url, 'category_label': 'Sanctions List Updates'}
        rows = gc.parse_ofac_actions(json.dumps([
            item('Older action', '2026-12-01', '/recent-actions/20261201/'),
            item('Cyber-related Designations', '2026-12-15', '/recent-actions/20261215/'),
            item('Repeated link', '2026-12-15', '/recent-actions/20261215/'),
            item('Other site', '2026-12-16', 'https://example.test/x'),
            item('Undated', '', '/recent-actions/undated/'),
        ]).encode(), self.source)
        self.assertEqual([r['headline'] for r in rows], ['Cyber-related Designations', 'Older action'])
        self.assertEqual(rows[0]['url'], 'https://ofac.treasury.gov/recent-actions/20261215/')
        self.assertEqual((rows[0]['published_date'], rows[0]['primary_category']), ('2026-12-15', 'Sanctions'))
        self.assertTrue(rows[0]['cyber_relevance'] and rows[0]['aml_cft_relevance'])

    def test_categories_follow_shared_rules_then_ofac_type(self):
        def category(title, kind, label):
            return gc.parse_ofac_actions(json.dumps([{'title': title, 'date': '2026-12-01', 'url': '/recent-actions/x/',
                                                      'category': kind, 'category_label': label}]).encode(), self.source)[0]
        self.assertEqual(category('Notice', 'regulations-and-guidance', 'Regulations and Guidance')['primary_category'], 'Regulatory Developments')
        licence = category('Issuance of Iran-related General License', 'general-licenses', 'General Licenses')
        self.assertEqual(licence['primary_category'], 'Regulatory Developments')
        self.assertEqual(licence['secondary_tags'], ['Sanctions', 'AML/CFT'])
        self.assertEqual(category('Settlement Agreement', 'enforcement-actions', 'Enforcement Actions')['primary_category'], 'Sanctions')

    def test_rejects_invalid_index(self):
        for bad in (b'<html>', b'{}', b'[]'):
            with self.assertRaises(gc.FetchError):
                gc.parse_ofac_actions(bad, self.source)


if __name__ == '__main__':
    unittest.main()
