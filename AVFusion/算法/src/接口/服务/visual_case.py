"""Offline diagnostic only. Never substitute these scores for a confirmed aircraft type."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import time

import cv2
import numpy as np


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def associated_box(row, wh):
    a = row.get('aircraft') or {}
    s = row['source']
    if (row['status'] not in ('PARTIAL', 'OK') or not row['track_id']
            or a.get('category') != 'AIRCRAFT' or a.get('bbox_2d_source') != 'DETECTED'
            or s['video_frame_id'] is None or s['lidar_scan_id'] is None):
        return None
    box = a.get('bbox_2d_xyxy_px')
    if not isinstance(box, list) or len(box) != 4 or not all(type(v) is int for v in box):
        return None
    x, y, x2, y2 = box
    if min(x2-x, y2-y) < 12 or min(x, y) < 0 or x2 > wh[0] or y2 > wh[1]:
        return None
    require(s['image_wh_px'] == wh, 'resolution mismatch')
    k = s['video_frame_id']
    require(type(k) is int and k >= 0 and abs(s['video_ms'] - k*100) < .01
            and 0 <= row['t_ms'] - s['video_ms'] <= 150 and abs(s['pair_skew_ms']) <= 50,
            'invalid association time')
    return box


def patch(image, box):
    # Same padding and resize as avf-002 Engine.vision, on the matched full-resolution frame.
    x, y, x2, y2 = box
    w, h = x2-x, y2-y
    cut = image[max(0, y-h//8):y2+h//8, max(0, x-w//12):x2+w//12]
    scale = 224 / max(cut.shape[:2])
    crop = cv2.resize(cut, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    H, W = crop.shape[:2]
    u, v = (224-H)//2, (224-W)//2
    rgb = np.full((224, 224, 3), 114, np.uint8)
    rgb[u:u+H, v:v+W] = crop
    return rgb


def classifier():
    from ultralytics import YOLO
    root = Path('算法/ModelResult')
    config = json.loads((root / 'avf-002.json').read_bytes())
    weight = config['files']['classify.pt']
    path = root / weight['path']
    require(hashlib.sha256(path.read_bytes()).hexdigest() == weight['sha256'], 'classification weights')
    model = YOLO(str(path))
    labels = config['visual']
    require([model.names[i] for i in range(len(model.names))] == labels, 'classification labels')
    return model, labels


def run(folder):
    start = time.perf_counter()
    require(folder.is_absolute() and folder.is_dir(), 'expected absolute case directory')
    src, video, dst = (folder / name for name in ('results.jsonl', 'rgb.mp4', 'visual.jsonl'))
    require(not os.path.lexists(dst), 'visual.jsonl already exists')
    require(all(p.is_file() and not p.is_symlink() for p in (src, video)), 'missing inputs')
    raw = src.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    rows = [json.loads(line) for line in raw.splitlines()]
    require(rows and rows[0]['run_id'], 'empty result')
    cap = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 3])
    wh = [int(cap.get(k)) for k in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT)]
    require(cap.isOpened() and abs(cap.get(cv2.CAP_PROP_FPS)-10) < .001
            and (int(cap.get(cv2.CAP_PROP_FRAME_COUNT))+1)//2 == len(rows), 'video clock')
    counts = Counter()
    model = None
    current = -1
    f = NamedTemporaryFile('w', dir=folder, encoding='utf-8', prefix='.visual-', delete=False)
    try:
        with f:
            for i, row in enumerate(rows):
                require(row['run_id'] == rows[0]['run_id'] and row['seq'] == i and row['t_ms'] == 200*i
                        and row['schema_version'] == '1.2' and row['mode'] == 'REPLAY'
                        and row['algorithm'] == 'AVFusion' and row['time_base'] == 'SESSION_MS'
                        and row['versions']['models'] == 'avf-002', f'bad result row {i}')
                s = row['source']
                box = associated_box(row, wh)
                label = score = None
                if box is not None:
                    k = s['video_frame_id']
                    require(k > current, 'repeated or stale frame')
                    while current < k:
                        require(cap.grab(), f'missing frame {k}')
                        current += 1
                    ok, image = cap.retrieve()
                    require(ok and abs(cap.get(cv2.CAP_PROP_POS_MSEC) - s['video_ms']) < .01, 'PTS mismatch')
                    if model is None:
                        model, labels = classifier()
                    result = model.predict(patch(image, box), device=0, verbose=False, save=False, imgsz=224)[0]
                    label = labels[result.probs.top1]
                    score = float(result.probs.top1conf.item())
                    require(0 <= score <= 1, 'invalid classification score')
                    counts[label] += 1
                out = dict(schema='avfusion.visual.v1', run_id=row['run_id'], seq=i, t_ms=row['t_ms'],
                           results_sha256=digest, video_frame_id=s['video_frame_id'],
                           lidar_scan_id=s['lidar_scan_id'], track_id=row['track_id'],
                           bbox_2d_xyxy_px=box, associated=box is not None,
                           label=label, score=score, verified=False)
                if 'calibration_review' in row:
                    require(row['calibration_review'] == dict(mode='manual', status='manual_review',
                                                              approved=False, preview_only=True),
                            'unexpected calibration review')
                    out['calibration_review'] = row['calibration_review']
                f.write(json.dumps(out, allow_nan=False, separators=(',', ':'))+'\n')
            f.flush()
            os.fsync(f.fileno())
        require(src.read_bytes() == raw, 'results changed')
        os.link(f.name, dst)
    finally:
        cap.release()
        os.unlink(f.name)
    print(json.dumps(dict(rows=len(rows), candidates=counts, results_sha256=digest,
                          seconds=round(time.perf_counter() - start, 3))))


if __name__ == '__main__':
    run(Path(sys.argv[1]))
