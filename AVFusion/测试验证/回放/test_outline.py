import unittest
import numpy as np
from 测试验证.评估.p10_outline import History,measure


class OutlineTests(unittest.TestCase):
    def test_history(self):
        h = History()
        obs = dict(span_m=47.,visible_length_m=52.)
        for i in range(4):
            self.assertIsNone(h.check(i,'a',obs))
        hit = h.check(4,'a',obs)
        self.assertEqual(hit['candidates'],['B767'])
        self.assertEqual(hit['visual_classes'],[])
        self.assertEqual(hit['decision'],'UNKNOWN')
        self.assertIsNone(h.check(5,'b',obs))
        self.assertIsNone(h.check(6,'b',None))
        for i in (7,8,9,10,12):
            self.assertIsNone(h.check(i,'b',obs))

    def test_other_aircraft(self):
        h = History()
        for i in range(5):
            r = h.check(i,'a',dict(span_m=61.,visible_length_m=61.))
        self.assertIn('B777-200ER',r['visual_classes'])
        self.assertNotIn('B767',r['candidates'])
        self.assertIsNone(h.check(5,'a',dict(span_m=47.,visible_length_m=52.)))

    def test_incomplete_and_turn(self):
        y = np.linspace(0.,24.,1000)
        pts = np.column_stack((12+y*.6,y,np.full(len(y),5.)))
        nose = np.tile([-4.,0.,5.],(200,1))
        self.assertIsNone(measure(np.vstack((nose,pts)),[0,0,0],180))
        both = np.vstack((nose,pts,pts*[1,-1,1]))
        self.assertIsNone(measure(both,[0,0,0],135))
        result=measure(both,[0,0,0],180)
        self.assertAlmostEqual(result[0]['span_m'],48.,delta=.5)
