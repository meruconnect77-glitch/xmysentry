import unittest
from datetime import datetime, timezone, timedelta
from scripts.should_publish import decision

NOW=datetime(2026,12,31,12,0,tzinfo=timezone.utc)
def data(minutes=30,title='News',status='OK',count=1):
    return {'data/snapshot.json':{'updated_at':(NOW-timedelta(minutes=minutes)).isoformat(),
        'records':[{'id':'1','title':title,'collected_at':NOW.isoformat()}],
        'health':[{'source_id':'x','status':status,'items':count,'checked_at':NOW.isoformat()}]},
        'data/global/meta.json':{'updated_at':NOW.isoformat(),'counts':{'news':1}}}
class PublishGateTests(unittest.TestCase):
    def test_timestamp_only(self):
        a,b=data(),data(0)
        b['data/snapshot.json']['health'][0]['checked_at']='different'
        self.assertFalse(decision(a,b,NOW)[0])
    def test_content_health_and_counts(self):
        a=data()
        for b in (data(title='New article'),data(status='Unavailable'),data(count=2)):
            self.assertTrue(decision(a,b,NOW)[0])
    def test_heartbeat_manual_and_new_file(self):
        self.assertTrue(decision(data(120),data(0),NOW)[0])
        self.assertTrue(decision(data(),data(),NOW,manual=True)[0])
        b=data();b['data/ai-snapshot.json']={}
        self.assertTrue(decision(data(),b,NOW)[0])
