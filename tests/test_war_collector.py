import unittest
from datetime import date
from war_collector import themes,record,country_codes,merge,risk

TODAY=date(2026,12,31)
SRC={'name':'Example publisher','org':'Publisher A','tier':'Official'}
def article(headline, url='https://example.org/a', published_date='2026-12-30', source=SRC):
    return record({'headline':headline,'url':url,'published_date':published_date},source,TODAY)

class WarRadarTest(unittest.TestCase):
    def test_classification(self):
        self.assertIn('Peace Monitor', themes('Ukraine peace talks resume'))
        self.assertIn('Early Warning',themes('Iran faces diplomatic escalation'))
        self.assertIn('Global Impact', themes('Humanitarian needs rise amid Sudan conflict'))
        self.assertEqual(themes('A price war hits retailers'),[])
        self.assertIn('MYS',country_codes('Malaysia reports diplomatic tension'))
    def test_reference_and_dates(self):
        self.assertIsNone(article('Ukraine war',published_date='2025-12-30'))
        self.assertIsNone(article('Ukraine war',url='javascript:alert(1)'))
        self.assertNotIn('missiles',article('Ukraine war: report of missiles')['headline'])
        self.assertEqual(article('Ukraine peace talks resume',published_date='')['published_date'],'')
    def test_deduplication_and_no_forecast(self):
        a=article('Ukraine war public report')
        b=article('Ukraine war public report','https://example.org/duplicate')
        self.assertEqual(len(merge([a],[b],TODAY)),1)
        one=risk([a],TODAY)
        self.assertEqual(one[0]['status'],'Elevated')
        b=article('Ukraine armed conflict update','https://example.org/other',source={'name':'Independent publisher','org':'Publisher B','tier':'Media'})
        self.assertEqual(risk([a,b],TODAY)[0]['status'],'Active Conflict')
        self.assertEqual(risk([article('Ukraine peace talks',published_date='')],TODAY),[])
