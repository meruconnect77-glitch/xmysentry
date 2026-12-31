import unittest
from datetime import date
from ai_collector import SOURCES, article, classify, access, explicit_date, merge

TODAY=date(2026,12,31)
def src(id):return next(s for s in SOURCES if s['id']==id)
def row(title,url='https://openai.com/index/example',date='2026-12-30',summary=''):
    return {'headline':title,'url':url,'published_date':date,'summary':summary}

class AIRadarTests(unittest.TestCase):
    def test_model_and_agents(self):
        a=article(row('GPT-6.3 Astra for agentic coding'),src('openai'),TODAY)
        self.assertIn('Model Tracker',a['categories'])
        self.assertIn('Agents & Tools',a['categories'])
    def test_no_unrelated_blog_items(self):
        self.assertIsNone(article(row('New website navigation tips'),src('github'),TODAY))
    def test_preprint_separate_and_dedup(self):
        a=article(row('Study of model reasoning','https://arxiv.org/abs/2612.12345v1'),src('arxiv-ai'),TODAY)
        b=article(row('Study of model reasoning','https://arxiv.org/abs/2612.12345v2'),src('arxiv-ml'),TODAY)
        self.assertEqual(a['type'],'Preprint')
        self.assertEqual(a['categories'],['Research Radar'])
        self.assertEqual(a['id'],b['id'])
        self.assertEqual(len(merge([a],[b],TODAY)),1)
    def test_skips_undated_future_stale_and_api(self):
        for d in ('','2026-11-01','2027-01-02'):
            self.assertIsNone(article(row('AI model update',date=d),src('openai'),TODAY))
        self.assertIsNone(article(row('AI model update','https://openai.com/api/example'),src('openai'),TODAY))
    def test_access_is_qualified(self):
        self.assertEqual(access('New open-weight model'),'Open / local mentioned')
        self.assertEqual(access('Available to approved partners'),'Limited / preview mentioned')
        self.assertEqual(access('New model update'),'Not specified')
    def test_publication_date_metadata(self):
        self.assertEqual(explicit_date(b'<meta property="article:published_time" content="2026-12-20T00:00:00Z">'),'2026-12-20')
        self.assertEqual(explicit_date(b'<p>No publication date</p>'),'')
    def test_malaysia_conditional(self):
        self.assertIn('Malaysia AI',classify('AI development in Malaysia',src('google-ai')))
        self.assertEqual(classify('Malaysia badminton results',src('bernama')),[])
    def test_discard_unconfigured_old(self):
        a=article(row('AI model update'),src('openai'),TODAY)
        a['source']='Manual entry'
        self.assertEqual(merge([a],[],TODAY),[])
