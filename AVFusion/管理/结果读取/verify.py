"""Verify archived predictions, per-frame scoring, summaries and model weights."""
from pathlib import Path
import hashlib
import json


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify(root):
    bundle = root / '算法/ModelResult'
    for entry in json.loads((bundle/'avf-001.json').read_text())['files'].values():
        if digest(bundle / entry['path']) != entry['sha256']:
            raise ValueError(entry['path'])
        print(entry['path'], 'OK')
    for run in ['pilot-051-001', 'pilot-052-001', 'demo-250-001']:
        path = root / '测试验证/结果' / run
        dest = path / '评估/eval-001'
        stats = json.loads((dest/'summary.json').read_text())
        pred = path / 'ZHEC_346_results.jsonl'
        if not digest(pred) == stats['prediction_sha256'] == (path/'sealed.sha256').read_text().split()[0]:
            raise ValueError(run)
        frames = [json.loads(line) for line in (dest/'frame_errors.jsonl').read_text().splitlines()]
        if len(frames) != 450 or run != stats['run']:
            raise ValueError(run)
        for i, (e, line) in enumerate(zip(frames, pred.read_text().splitlines(), strict=True)):
            p = json.loads(line)
            if not e['seq'] == p['seq'] == i or not e['t_ms'] == p['t_ms'] == i*200:
                raise ValueError((run,i))
            if e['associated'] and e['predicted'] is not None:
                delta = [100*(a-b) for a,b in zip(p['nose_gear']['contact']['point_s_m'][:2], e['reference_xy'], strict=True)]
                state = 'WITHIN' if max(map(abs,delta)) <= 5 else 'OVER'
                if delta != [e['dx_cm'],e['dy_cm']] or e['state'] != state:
                    raise ValueError((run,i))
        for state, name in [('OVER','over'),('WITHIN','within'),('MISSING','missing'),('WRONG_TARGET','unmatched')]:
            if sum(e['state'] == state for e in frames) != stats[name]:
                raise ValueError((run,name))
        print(run, stats['valid'], stats['within'], 'OK')


if __name__ == '__main__':
    verify(Path.cwd())
