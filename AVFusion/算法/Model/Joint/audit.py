from prepare import *
from collections import Counter
def check_case(pos):
    s=Share()
    try:
        a,i,read,g,c,m,L,pose=source(s,pos)
        return sha(json.dumps([f['stand_pose'] for f in g['frames']]).encode())
    finally:s.close()
with ThreadPoolExecutor(6) as pool:
    traj=list(pool.map(check_case,range(len(cases))))
require(len(set(traj))==COUNT,'duplicate trajectory')
old=json.loads((rootdir:=Path(os.environ['ROOT'])/'测试验证/用例'/'split-1b4b9ecd8487.json').read_bytes())
for code in ('ZBAA','ZHEC'):
    for r in map(json.loads,(rootdir.parent/(code+'.jsonl')).read_text().splitlines()):
        if old[r['key']] in ('blind','test') or (code=='ZHEC' and str(r['stand'])=='346'):
            require(r.get('trajectory') not in traj,r['key'])
print('validated',len(traj),Counter(t['batch'] for t in cases))
(W/'trajectory.json').write_text(json.dumps(dict(zip([a['id'] for a in cases],traj))))
