"""Validate a completed dispatch file against its own inputs; no accuracy claims."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys


def check(ok, why):
    if not ok:
        raise ValueError(why)


def vector(v, size):
    return isinstance(v, list) and len(v) == size and all(math.isfinite(x) for x in v)


def verify(folder):
    meta = json.loads((folder / 'case.json').read_bytes())
    raw = (folder / 'calibration.json').read_bytes()
    ref = json.loads(raw)['stand_line']['frame_ref']
    cal_sha = hashlib.sha256(raw).hexdigest()
    results = folder / 'results.jsonl'
    digest = hashlib.sha256()
    status, labels, counts = Counter(), Counter(), Counter()
    run_id = None
    with results.open('rb') as f:
        for i, line in enumerate(f):
            digest.update(line)
            r = json.loads(line)
            if i == 0:
                run_id = r['run_id']
            check(r['run_id'] == run_id and run_id and r['algorithm'] == 'AVFusion'
                  and r['schema_version'] == '1.2' and r['mode'] == 'REPLAY', f'header {i}')
            check(r['airport_id'] == meta['airport'] and r['stand_id'] == meta['stand']
                  and r['versions']['calibration'] == cal_sha and r['versions']['models'] == 'avf-002'
                  and r['frame_ref'] == ref and r['frame_id'] == 'S', f'binding {i}')
            check(r['seq'] == i and r['t_ms'] == 200*i and r['time_base'] == 'SESSION_MS',
                  f'timing {i}')
            src = r['source']
            k = 2*i-1 if i else None
            check(src['lidar_scan_id'] == src['video_frame_id'] == k and
                  src['lidar_end_ms'] == (i*200 if i else None) and
                  src['video_ms'] == (100*k if i else None) and
                  src['pair_skew_ms'] == (50 if i else None), f'source {i}')
            status[r['status']] += 1
            check(math.isfinite(r['processing_ms']) and r['processing_ms'] >= 0, f'duration {i}')
            if not i:
                check(r['status'] == 'INPUT_INVALID' and r['reasons'] == ['LIDAR_MISSING'], 'startup')
            else:
                check(r['status'] in ('OK', 'PARTIAL', 'NO_TARGET', 'AMBIGUOUS'), f'status {i}')
            a, g = r['aircraft'], r['nose_gear']
            if a is None:
                check(g is None and r['track_id'] is None and r['status'] not in ('OK','PARTIAL'), f'empty {i}')
                continue
            check(r['track_id'] and r['status'] in ('OK','PARTIAL'), f'track {i}')
            check(vector(a['bbox_3d']['center_s_m'], 3) and vector(a['nose_anchor_s_m'], 3)
                  and math.isfinite(a['heading_deg']), f'pose {i}')
            counts['aircraft'] += 1
            counts['visual_box'] += int(a['bbox_2d_xyxy_px'] is not None)
            counts['nose_box'] += int(g['bbox_3d'] is not None)
            t = a['type']
            labels[t['label']] += 1
            check(t['level'] in ('SUBTYPE','MODEL','UNKNOWN'), f'type {i}')
            if t['level'] == 'SUBTYPE':
                check(t['label'] == t['subtype'] and t['subtype'] in t['geometry']['candidates'],
                      f'candidate mismatch {i}')
            c = g['contact']
            if c['state'] == 'MEASURED':
                check(vector(c['point_s_m'], 3), f'position {i}')
                counts['contact'] += 1
            else:
                check(c['state'] == 'UNAVAILABLE' and c['point_s_m'] is None, f'unavailable {i}')
    expected = ((folder/'OT128.pcap').stat().st_size-24)//(880*900)
    check(status.total() == (expected+1)//2 and expected > 0, 'incomplete file')
    return dict(run_id=run_id, sha256=digest.hexdigest(), cycles=status.total(),
                status=status, labels=labels, counts=counts)


if __name__ == '__main__':
    print(json.dumps(verify(Path(sys.argv[1])), ensure_ascii=False))
