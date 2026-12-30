"""Version a new inference policy while preserving the original bundle and weights."""
import json,hashlib
from pathlib import Path
from 算法.PlaneLib import PlaneLib
from 算法.src.识别.激光轮廓判断 import POLICY, POLICY_SHA


def create(root):
    previous=root/'avf-001.json'
    old=json.loads(previous.read_text())
    lib=PlaneLib()
    if not set(old['classes']+old['visual']).issubset(lib.records):
        raise ValueError('Model vocabulary outside PlaneLib')
    for entry in old['files'].values():
        if hashlib.sha256((root/entry['path']).read_bytes()).hexdigest()!=entry['sha256']:
            raise ValueError(entry['path'])
    new=dict(old,bundle_id='avf-002',parent_sha256=hashlib.sha256(previous.read_bytes()).hexdigest(),
             classification='contour_first',plane_lib=lib.version,plane_sha256=lib.sha256,
             policy=POLICY['version'],policy_sha256=POLICY_SHA)
    target=root/'avf-002.json'
    if target.exists():
        if json.loads(target.read_text())!=new:
            raise FileExistsError(target)
    else:
        with target.open('x') as f:json.dump(new,f,indent=2)
    print(new['bundle_id'],new['plane_lib'],new['policy'],len(lib.records))


if __name__=='__main__':create(Path('算法/ModelResult'))
