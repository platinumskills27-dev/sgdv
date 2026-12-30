import unittest,json,threading,time
import fakeredis
import numpy as np
from 算法.src.接口.输出.redis_sink import RedisSink
from 算法.src.接口.服务.live import Inputs,serve

class LiveTests(unittest.TestCase):
    def test_pair(self):
        q=Inputs()
        q.push_scan('l',1000,950,'scan');q.push_image('v',890,np.zeros((1,2,3)))
        self.assertIsNone(q.take(1000)[2])
        self.assertIsNone(q.take(1000)[1])
        q.push_scan('l2',1300,1250,'scan');q.push_image('v2',1200,np.zeros((2,3,3)))
        self.assertIsNone(q.take(1100)[1])
        self.assertEqual(q.take(1300)[0]['image_wh_px'],[3,2])
    def test_bound(self):
        class Engine:
            def run(self,*args):
                time.sleep(.24)
                return dict(status='OK')
        client=fakeredis.FakeRedis()
        sink=RedisSink(client,'ZHEC','346','offline-check')
        meta=dict(run_id='offline-check',airport_id='ZHEC',stand_id='346')
        serve(Engine(),Inputs(),sink,meta,threading.Event(),2)
        rows=[json.loads(data[b'payload']) for uid,data in client.xrange(sink.prefix+':results')]
        self.assertEqual([r['status'] for r in rows],['TIMEOUT','TIMEOUT'])
        self.assertEqual(rows[1]['t_ms']-rows[0]['t_ms'],200)
        self.assertEqual(json.loads(client.get(sink.prefix+':latest')),rows[-1])
        self.assertFalse(sink.publish(rows[-1]))
        self.assertFalse(client.keys('vdgs:prod:*'))
        self.assertGreater(client.pttl(sink.prefix+':latest'),0)
if __name__=='__main__':unittest.main()
