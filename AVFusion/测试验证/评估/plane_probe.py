"""Component diagnosis on ZBAA validation. Pose, axle and extrinsics are oracle inputs."""
from pathlib import Path
import json,sys,os
from contextlib import nullcontext
from collections import Counter
import numpy as np
from 算法.src.识别.激光轮廓判断 import Decision,observation
from 算法.src.接口.输入.ot128 import ScanReader


def run(dst):
    split=json.loads(Path('测试验证/用例/split-1b4b9ecd8487.json').read_text())
    dirs=Path('/dev/shm/avfusion-labels/validation')
    sample={}
    for f in sorted(dirs.glob('*/*/meta.json')):
        meta=json.loads(f.read_text())
        if meta['role']!='validation' or split[meta['key']]!='validation':
            raise ValueError(f)
        sample.setdefault(meta['model'],f.parent)
    assert len(sample)==13
    stats=Counter()
    with dst.open('w') as out:
        for model,base in sorted(sample.items()):
            folder=base.relative_to(dirs)
            manager=nullcontext(Path.home()/'MQ/VDGS/ZBAA/Reg'/folder)
            if os.getenv('AVF_READ_SLICES'):
                from 算法.Model.mq import temporary
                manager=temporary(str(folder),scans=[j for i in (219,449,679,849) for j in range(i,i+16,2)])
            with manager as path:
                reader=ScanReader(path)
                data=dict(np.load(base/'labels.npz'))
                T=data['T_stand_from_lidar']
                decision=Decision()
                for start in (219,449,679,849):
                    for i in range(start,start+16,2):
                        q=reader.scan(i)[0]@T[:3,:3].T+T[:3,3]
                        features=observation(q,data['nose'][i],float(data['heading'][i]),
                                             data['axle'][i] if data['axle_valid'] else None)
                        audit=decision.candidates(model,i*.1,features)
                        names=audit['candidates']
                        flag=('warming' if i<start+4 else audit['reason'] if not names else
                              'retained' if model in names else 'excluded')
                        stats[flag]+=1
                        result=decision.resolve(audit)
                        row=dict(case=str(base.relative_to(dirs)),model=model,index=i,flag=flag,
                                 raw=features,audit=audit,decision=result['label'])
                        out.write(json.dumps(row,allow_nan=False)+'\n')
    print(stats)

if __name__=='__main__':run(Path(sys.argv[1]))
