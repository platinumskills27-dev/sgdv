"""Evaluate the direct coordinate transform term after predictions are sealed."""
import hashlib
import json
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2] / '测试验证/结果'
MQ = Path.home() / 'MQ/VDGS/ZHEC'
BATCH = 'ZHEC346_20261224'


def checked(path, sha):
    buf = path.read_bytes()
    if hashlib.sha256(buf).hexdigest() != sha:
        raise ValueError(path)
    return buf


def summarize(rows, times):
    result = dict(count=len(rows), ms_p95=float(np.percentile(times, 95)),
                  over200=int(np.count_nonzero(np.array(times) > 200)))
    for key in ('raw_cm', 'mapping_cm', 'residual_cm'):
        x = np.array([r[key] for r in rows])
        result[key] = dict(mean=x.mean(0).tolist(), p95=np.percentile(abs(x), 95, axis=0).tolist(),
                           maximum=abs(x).max(0).tolist(), both=int((abs(x) <= 5).all(1).sum()))
    return result


def decompose(group):
    path = ROOT / f'pilot-{group}-001'
    dest = path / '评估/eval-001'
    meta = json.loads((path/'run.json').read_text())
    summary = json.loads((dest/'summary.json').read_text())
    sha = (path/'sealed.sha256').read_text().split()[0]
    if sha != summary['prediction_sha256'] or meta['usage'] != 'independent':
        raise ValueError(path)
    preds = checked(path/'ZHEC_346_results.jsonl', sha).splitlines()
    gt = json.loads(checked(MQ/'GT'/BATCH/group/'gt.json', summary['gt_sha256']))
    ext = json.loads(checked(MQ/'Reg'/BATCH/group/'Alignment/extrinsics.json', meta['inputs']['extrinsics.json']))
    transform = np.array(gt['lidar_to_stand']) @ np.linalg.inv(ext['T_stand_from_lidar'])
    rows, times = [], []
    errors = (dest/'frame_errors.jsonl').read_text().splitlines()
    for a, b in zip(preds, errors, strict=True):
        pred, e = json.loads(a), json.loads(b)
        times.append(pred['processing_ms'])
        if e['dx_cm'] is None:
            continue
        p = np.array(pred['nose_gear']['contact']['point_s_m'])
        q = (transform @ np.r_[p, 1])[:2]
        raw = np.array([e['dx_cm'], e['dy_cm']])
        mapping = 100 * (p[:2] - q)
        residual = 100 * (q - e['reference_xy'])
        np.testing.assert_allclose(raw, mapping + residual, rtol=0, atol=1e-8)
        if e['seq'] != pred['seq'] or e['predicted'] != p.tolist():
            raise ValueError(e['seq'])
        rows.append(dict(seq=e['seq'], raw_cm=raw.tolist(), mapping_cm=mapping.tolist(),
                         residual_cm=residual.tolist()))
    stats = summarize(rows, times)
    assert len(rows) == summary['valid'] and stats['raw_cm']['both'] == summary['within']
    output = dict(group=group, prediction_sha256=sha, stats=stats, rows=rows)
    (dest/'decomposition.json').write_text(json.dumps(output, allow_nan=False))
    print(group, stats)
    return rows, times


if __name__ == '__main__':
    a, t = decompose('051')
    b, u = decompose('052')
    print('combined', summarize(a+b, t+u))
    pairs = []
    for key, data in [('051', a), ('052', b)]:
        path = ROOT / f'pilot-{key}-001/评估/eval-001/frame_errors.jsonl'
        lookup = {r['seq']: r for r in data}
        for line in path.read_text().splitlines():
            item = json.loads(line)
            pairs.append((item['reference_xy'][0], lookup.get(item['seq'])))
    for lower, upper in [(0, 10), (10, 30), (30, 60), (60, np.inf)]:
        group = [r for x, r in pairs if lower <= x < upper]
        valid = np.array([r['raw_cm'] for r in group if r])
        if len(valid):
            print(lower, upper, len(group), len(valid), (abs(valid) <= 5).all(1).sum(),
                  np.percentile(abs(valid), 95, axis=0))
