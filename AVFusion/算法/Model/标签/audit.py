import numpy as np
import json,sys
from collections import Counter
from pathlib import Path
root=Path.cwd()
folders=[root/'算法/Model/派生标签/geo-v1',root/'测试验证/用例/geo-v1']
count=Counter()
filtered=Counter()
for f in sorted(p for folder in folders for p in folder.rglob('meta.json')):
    d=json.loads(f.read_text())
    g=dict(np.load(f.parent/'labels.npz'))
    assert not d['key'].startswith('ZHEC/')
    assert len(g['t_s'])==900 and np.allclose(np.diff(g['t_s']),.1)
    assert np.all(np.isfinite(g['body'])) and np.allclose(g['axle'],(g['left']+g['right'])*.5)
    assert np.allclose(g['nominal_contact'][:,:2],g['axle'][:,:2])
    assert np.allclose(g['nominal_contact'][:,2],0.)
    assert np.allclose(g['rotation'][:,0,0],-np.cos(g['heading']))
    if not g['axle_valid']:filtered[d['model']]+=1
    count[d['role']]+=1
    if '--geometry' in sys.argv: continue
    with np.load(f.parent/'visibility.npz') as v:
        ix=v['frame'];assert np.array_equal(ix,np.arange(0,900,30))
        a=v['visible_xyxy'];vis=v['visible_fraction']
        assert np.all((vis>=0)&(vis<=1))
        valid=vis>0
        b=g['clipped_projection'][ix]
        assert np.all((a[valid,:2]+4.1)>=b[valid,:2]) and np.all(a[valid,2:]-4.1<=b[valid,2:])
        assert np.all(a[valid,2:]>a[valid,:2])
        count['visible_total']+=len(ix)
        count['rejected']+=int((vis<.3).sum())
        count['both_tire_regions']+=int((v['rubber_pixels_lr']>0).all(axis=1).sum())
assert [count[x] for x in ('train','validation','test')]==[186,121,74]
print(count,filtered)
