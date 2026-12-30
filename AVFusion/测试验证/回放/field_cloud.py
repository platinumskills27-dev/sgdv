"""Decode the same completed field scans as the sealed replay for offline comparison."""
from pathlib import Path
import json,sys
import numpy as np

sys.path.insert(0,str(Path.home()/'mingqi_workspace/VDGS/Calibration/src'))
from algorithm.lidar import digest, sweeps, OT128, files

CAL = Path.home()/'mingqi_workspace/VDGS/Calibration/src/output/trial/modules_20261225_1154/solved/346'
ROOT = Path('测试验证/结果/field-1223-short-001')
def decode(dst):
    run = json.loads((ROOT/'run.json').read_text())
    src = next((Path.home()/'Downloads/20261223_22点').glob('field*/capture*'))
    dec = OT128()
    assert digest(src/'acquisition.json') == run['acquisition_sha256']
    assert digest(CAL/'calibration.json') == run['calibration_sha256']
    assert dec.meta == run['correction']
    P = ROOT/'ZHEC_346_results.jsonl'
    assert digest(P) == (ROOT/'sealed.sha256').read_text().split()[0]
    predictions = [json.loads(l) for l in P.read_text().splitlines()]
    T = np.asarray(json.loads((CAL/'calibration.json').read_text())['T_stand_from_lidar'])
    report = {}
    dst.mkdir(exist_ok=True)
    for scan in sweeps(src,run['start_us']-files(src)[0],run['scans']['duration_us'],report):
        if scan.index % 2:continue
        i = scan.index//2
        p = predictions[i]
        assert p['source']['lidar_scan_id'] == scan.index and p['t_ms']*1000 == run['start_us']+(scan.index+1)*100000
        if i%200==0:print(i,flush=True)
        if not (p['nose_gear'] or {}).get('bbox_3d'):continue
        a = dec.decode(scan)
        assert len(a)==p['source']['points']
        q = a[:,:3] @ T[:3,:3].T + T[:3,3]
        np.save(dst/f'{i}.npy',q[(q[:,2]>.65)&(q[:,2]<27)].astype('f'))
    assert report == run['scans']
    (dst/'checked.json').write_text(json.dumps(report))
if __name__=='__main__':decode(Path(sys.argv[1]))
