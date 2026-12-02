import unittest
from email.utils import format_datetime
from radar import *
class Tests(unittest.TestCase):
    def test_parse(self):
        xml=f'<rss><channel><item><title>VALORANT team signs player - VLR.gg</title><link>https://example.com/1</link><source>VLR.gg</source><pubDate>{format_datetime(now())}</pubDate></item></channel></rss>'
        i=parse_feed(xml,'EMEA')[0]; self.assertEqual(i['title'],'VALORANT team signs player'); self.assertEqual(category(i),'Roster / organization'); self.assertTrue(duplicate(i,[remember(i)]))
    def test_stale(self):
        xml=f'<rss><channel><item><title>VALORANT news</title><link>https://example.com/1</link><pubDate>{format_datetime(now()-dt.timedelta(days=5))}</pubDate></item></channel></rss>'
        self.assertEqual(parse_feed(xml,'Game'),[])
    def test_scores(self):
        a=dict(title='VALORANT long match report team wins 2-1',url='https://example.com/1'); b=dict(title='VALORANT long match report team wins 2-0',url='https://example.com/2'); self.assertFalse(duplicate(b,[remember(a)]))
if __name__=='__main__': unittest.main()
