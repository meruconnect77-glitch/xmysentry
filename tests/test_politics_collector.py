import unittest
from datetime import date
from politics_collector import article,merge,parse_bills,breakdown
TODAY=date(2026,12,31)
SOURCE={'id':'malaymail','name':'Example','org':'Example','tier':'Media'}
def item(headline,url='https://example.com/report',date='2026-12-30',source=SOURCE):
    return article({'headline':headline,'url':url,'published_date':date},source,TODAY)
class PoliticsTest(unittest.TestCase):
    def test_party_state_mentions_and_claims(self):
        r=item('UMNO denies cabinet claim in Selangor')
        self.assertIn('Policy & Governance',r['categories'])
        self.assertIn('Party Monitor',r['categories'])
        self.assertIn('Selangor',r['states'])
        self.assertIn('UMNO',r['parties'])
        self.assertIn('unverified',r['evidence'])
        self.assertNotIn('PAS',breakdown('pas sempadan')[1])
    def test_election_parliament_independent(self):
        r=item('SPR announces PRN Sarawak dates')
        self.assertIn('Election Watch',r['categories'])
        r=item('Dewan Rakyat debates rang undang-undang')
        self.assertIn('Parliament Monitor',r['categories'])
        self.assertIsNone(item('Football finals draw big crowds'))
        self.assertIsNone(item('Parliament discusses bill',date='2025-01-01'))
    def test_source_and_dedup(self):
        a=item('UMNO cabinet statement')
        b=item('UMNO cabinet statement','https://example.com/repeat')
        self.assertEqual(len(merge([a],[b],TODAY)),1)
        p=item('UMNO cabinet statement',source={'id':'umno','name':'Example Party','org':'UMNO','tier':'Party publisher','party':'UMNO','forced':'Party Monitor'})
        self.assertIn('Party publication',p['evidence'])
        self.assertIsNone(item('Parliament debates bill',url='javascript:alert(1)'))
    def test_bill_registry(self):
        html=b'<table><tr><td>D.R.1/2026</td><td>2026</td><td>RUU Example</td><td>Lulus</td></tr></table>'
        self.assertEqual(parse_bills(html,'https://example.com')[0]['status'],'Lulus')
        self.assertEqual(parse_bills(b'<html>No records</html>','https://example.com'),[])
