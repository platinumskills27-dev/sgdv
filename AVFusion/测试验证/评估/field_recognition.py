"""Summarize published outputs. No annotations or ground truth are assumed."""
from pathlib import Path
from collections import Counter
import json, csv, hashlib, sys


def analyze(root):
    meta = json.loads((root/'run.json').read_text())
    pred = root/'ZHEC_346_results.jsonl'
    if hashlib.sha256(pred.read_bytes()).hexdigest() != (root/'sealed.sha256').read_text().split()[0]:
        raise ValueError('seal')
    a = [json.loads(l) for l in pred.read_text().splitlines()]
    b = [json.loads(l) for l in (root/'short-check.jsonl').read_text().splitlines()]
    assert len(a) == len(b) == meta['count'] == 1478
    rows = []
    for i, (x,det) in enumerate(zip(a,b,strict=True)):
        s,ac,g = x['source'],x['aircraft'],x['nose_gear']
        k = s['video_frame_id']
        assert i == x['seq'] == det['seq'] and k == det['video_frame_id']
        assert x['t_ms'] == meta['start_us']//1000+100+i*200
        assert s['video_received_ns'] <= x['t_ms']*1000000 and abs(s['pair_skew_ms']) <= 50
        rows.append(dict(seq=i,video_frame=k,video_s=k/25,track=x['track_id'],status=x['status'],
                         label=ac['type']['label'] if ac else 'NO_TRACK',level=ac['type']['level'] if ac else None,
                         visual_boxes=len(det['boxes']),associated=int(bool(ac and ac['bbox_2d_xyxy_px'])),
                         gear_box=int(bool(g and g['bbox_3d'])),gear_projection=g['bbox_2d_xyxy_px'] if g else None,
                         reasons='|'.join(x['reasons'])))
    def counts(group):
        return dict(cycles=len(group),tracked=sum(bool(r['track']) for r in group),
                    vision=sum(bool(r['visual_boxes']) for r in group),linked=sum(r['associated'] for r in group),
                    gear=sum(r['gear_box'] for r in group),labels=Counter(r['label'] for r in group))
    start = len(rows)-1
    while start and rows[start-1]['track'] == rows[-1]['track']:
        start -= 1
    stats = dict(all=counts(rows),first_50s=counts(rows[:250]),continuous_start_index=start,
                 continuous_start_s=rows[start]['video_s'],continuous=counts(rows[start:]),
                 after_120s=counts(rows[600:]), max_pair_skew_ms=max(abs(x['source']['pair_skew_ms']) for x in a))
    with (root/'recognition.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (root/'recognition.json').write_text(json.dumps(stats,indent=2))
    print(json.dumps(stats))
    return rows


if __name__ == '__main__':
    analyze(Path('测试验证/结果') / sys.argv[1])
