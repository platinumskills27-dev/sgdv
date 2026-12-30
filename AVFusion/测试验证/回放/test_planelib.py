import unittest
import numpy as np
import json
from 算法.PlaneLib import PlaneLib,ROOT
from 算法.src.识别.激光轮廓判断 import Decision,observation
from 算法.src.识别.激光轮廓判断.decision import stable_measurement


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.d=Decision()
        self.lib=self.d.lib

    def batch(self, model, track='a'):
        m=self.lib.records[model]
        f={k:sum(v)/2 for k,v in m['reference_m'].items()}
        f['profile']=self.lib.profiles[m['profile']]['width_at_1_2_4_m']
        for i in range(3):
            a=self.d.candidates(track,i/5,f)
        return a

    def test_dimensions(self):
        truth=json.loads((ROOT/'mesh_truth.json').read_text())
        self.assertEqual(len(truth['aircraft']),13)
        self.assertTrue(set(truth['aircraft'])<=self.lib.records.keys())
        self.assertEqual(self.lib.family('A350-1000F'),'A350')
        for n in self.lib.records:
            a=self.batch(n,n)
            self.assertIn(n,a['candidates'])
            self.assertIn(self.d.resolve(a)['label'],(n,self.lib.family(n),'UNKNOWN'))

    def test_single(self):
        a=self.batch('A380-800')
        self.assertEqual(a['candidates'],['A380-800'])
        self.assertEqual(self.d.resolve(a,lambda _:self.fail())['label'],'A380-800')

    def test_three(self):
        a=self.batch('B777-300ER')
        self.assertEqual(len(a['candidates']),3)
        def choose(allowed):
            self.assertEqual(allowed,tuple(a['candidates']))
            return {**dict.fromkeys(allowed,.02),'B777-300ER':.96,'not_allowed':1}
        result=self.d.resolve(a,choose)
        self.assertEqual(result['label'],'B777-300ER')
        self.assertEqual(result['source'],'CANDIDATE_CLASSIFIER')
        self.assertTrue({n for n,_ in result['top_k']}<=set(a['candidates']))

    def test_missing_class_does_not_win_by_default(self):
        a=self.batch('B767-300F')
        self.assertEqual(len(a['candidates']),3)
        result=self.d.resolve(a,lambda _: {'B767-300F':1})
        self.assertEqual(result['level'],'MODEL')
        self.assertEqual(result['label'],'B767')

    def test_ambiguous_and_low_absolute_mass(self):
        a=self.batch('A330-300')
        for value in (.01,.2):
            result=self.d.resolve(a,lambda names:dict.fromkeys(names,value))
            self.assertEqual(result['label'],'UNKNOWN')

    def test_unknown_and_reset(self):
        for i in range(3):
            a=self.d.candidates(1,i/5,{'span':110.,'length':90.})
        self.assertEqual(a['reason'],'OUT_OF_LIBRARY')
        self.assertEqual(self.d.resolve(a,lambda _:self.fail())['label'],'UNKNOWN')
        for t,k in [(.6,2),(1.2,2),(1.4,2)]:
            self.assertFalse(self.d.candidates(k,t,{'span':79.75,'length':72.73})['candidates'])
        self.assertFalse(stable_measurement([{'length':float('nan')}]*3))
        self.assertFalse(observation(np.empty((0,3)),[0,0,0],0))

    def test_partial_and_rotated(self):
        for i in range(3):
            a=self.d.candidates(1,i/5,{'length_min':45.,'span':47.57,'nose_to_nlg':4.55})
        self.assertIn('B767-300F',a['candidates'])
        self.assertIn('B767-200',a['candidates'])
        y=np.linspace(5.5,30.45,800)
        x=14+.6*y
        pts=np.stack((x,y,np.full_like(x,6)),axis=1)
        nose=np.stack((np.linspace(0,.4,120),np.zeros(120),np.linspace(4,5,120)),axis=1)
        self.assertNotIn('span',observation(np.vstack([nose,pts]),[0,0,0],np.pi))
        both=np.vstack([nose,pts,pts*[1,-1,1]])
        for angle in (0,.8,2.1):
            c,s=np.cos(angle),np.sin(angle)
            R=np.array([[c,s,0],[-s,c,0],[0,0,1]])
            m=observation(both@R,[0,0,0],np.pi+angle)
            self.assertAlmostEqual(m['span'],60.9,delta=.5)
