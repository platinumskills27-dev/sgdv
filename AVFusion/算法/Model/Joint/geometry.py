from freeze import W,require
import numpy as np
import json
from scipy.spatial import ConvexHull
from 算法.Model.标签.geometry import aircraft,wheels
from pathlib import Path

def build():
    g=json.loads((W/'lateral.json').read_bytes())
    for name in sorted({r['asset'] for r in json.loads((W/'manifest.json').read_bytes())['train'] if not r['camera']}):
        with np.load(W/'meshes'/(name+'.npz')) as d:
            v=d['v']
            a=aircraft(v)
            a.update(wheels(v,d['f'],d['m'],np.array([s.split('.')[0] for s in d['names']])))
            a['donor']=str(d['donor'])
            a['hull']=v[ConvexHull(v).vertices].tolist()
            print(name,a['geometry_review'],np.round(a['axle'],3),np.round(a['gear']['size'],3),len(a['hull']))
            g[name]=a
    (W/'geometry.json').write_text(json.dumps(g))
if __name__=='__main__':build()
