"""Run one calibrated, synchronous 10 Hz VDGS capture at 5 Hz event time."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import time
import uuid

import cv2
import numpy as np

from 算法.src.接口.输入.ot128 import ScanReader


def require(ok, message):
    if not ok:
        raise ValueError(message)


# One reviewed calibration, restricted to the original offline capture.
MANUAL_SHA = '843acfbdf3ce71d3487149ee6301e69f8a74017a3a411ddb02981a7047557f16'
MANUAL_ID = ('ZHEC', 'ZHEC_20261224_145656_4f12d958', '01', '307')
MANUAL_INPUTS = {
    'rgb.mp4': '41bc02625e238730cbba53c54f04d2ad24c6e8572081d7a2fc63868825624791',
    'angles.csv': '1982b9e7ac0b566a9e3d024764048b86979cb1a51295ba651561adf8406850ef',
    'fire.csv': '5717224a2b5ee5db3786ac249a4fcf018f452360d723589ba1d85cc0890622d6',
    'OT128.pcap': '908e068ce9c77ed4e8f7303b6a4156700755b26a0ba3ce99303df55c38f58bbf',
}


def manual_preview(folder, case, cal, digest):
    if cal['status'] == 'estimated' and cal.get('mode') != 'manual':
        return {}
    require(digest == MANUAL_SHA and cal.get('mode') == 'manual'
            and cal['status'] == 'manual_review' and cal.get('approved') is False
            and cal['stand_line'].get('approved') is False,
            'unrecognized manual calibration, offline preview refused')
    require(tuple(case[k] for k in ('airport', 'batch', 'id', 'stand')) == MANUAL_ID,
            'manual calibration restricted to reviewed case')
    for name, expected in MANUAL_INPUTS.items():
        with (folder / name).open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha256').hexdigest() == expected,
                    f'reviewed input mismatch: {name}')
    return dict(calibration_review=dict(mode='manual', status='manual_review',
                                        approved=False, preview_only=True))


def read_case(folder):
    require(folder.is_absolute() and folder.is_dir(), 'expected absolute case directory')
    require(not os.path.lexists(folder / 'results.jsonl'), 'results.jsonl already exists')
    files = ('case.json', 'calibration.json', 'rgb.mp4', 'OT128.pcap', 'angles.csv', 'fire.csv')
    for name in files:
        p = folder / name
        require(not p.is_symlink() and p.is_file() and p.stat().st_size, f'invalid input {name}')
    case = json.loads((folder / 'case.json').read_bytes())
    for k in ('airport', 'batch', 'id', 'stand'):
        require(isinstance(case[k], str) and case[k].strip(), f'invalid case.{k}')
    raw = (folder / 'calibration.json').read_bytes()
    cal = json.loads(raw)
    require(cal['schema'] == 'vdgs.calibration.v1' and cal['translation_unit'] == 'm',
            'expected metric calibration')
    digest = hashlib.sha256(raw).hexdigest()
    preview = manual_preview(folder, case, cal, digest)
    require((case['airport'], case['stand']) == (cal['airport'], cal['stand']),
            'calibration and case disagree')
    line = cal['stand_line']
    ref = line['frame_ref']
    require(line['frame_id'] == 'S' and ref['origin_stop_id'] == 1 and
            ref['origin'] == 'FIRST_STOP_CENTERLINE_INTERSECTION' and
            [ref[k] for k in ('x_axis', 'y_axis', 'z_axis')] == ['OUTBOUND', 'LEFT_FACING_OUTBOUND', 'UP']
            and ref['line_id'] and ref['line_version'], 'invalid S frame')
    # Do not expose stop lists, aircraft labels or other case metadata to the engine.
    transforms = {}
    for key in ('T_stand_from_lidar', 'T_stand_from_camera', 'T_camera_from_lidar'):
        m = np.asarray(cal[key], dtype=float)
        require(m.shape == (4, 4) and np.isfinite(m).all()
                and np.allclose(m[3], [0, 0, 0, 1]), f'invalid {key}')
        transforms[key] = m
    require(np.allclose(transforms['T_stand_from_camera'] @ transforms['T_camera_from_lidar'],
                        transforms['T_stand_from_lidar'], rtol=0, atol=1e-6), 'sensor chain mismatch')
    camera = {k: cal['camera'][k] for k in ('K', 'distortion', 'image_size')}
    K = np.asarray(camera['K'], dtype=float)
    require(K.shape == (3, 3) and np.isfinite(K).all() and min(K[0, 0], K[1, 1]) > 0
            and np.isfinite(camera['distortion']).all(), 'invalid intrinsics')
    versions = dict(models='avf-002', taxonomy='pl-1.0', config='dispatch-v1',
                    calibration=digest)
    header = dict(algorithm='AVFusion', schema_version='1.2', mode='REPLAY', time_base='SESSION_MS',
                  run_id='dispatch-' + uuid.uuid4().hex, airport_id=case['airport'], stand_id=case['stand'],
                  frame_id='S', frame_ref=ref, versions=versions, **preview)
    return header, transforms, camera


@contextmanager
def output(folder):
    # Publish the complete file in one step. Neither inspect nor overwrite older predictions.
    f = NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, prefix='.infer-', delete=False)
    try:
        with f:
            yield f
            f.flush()
            os.fsync(f.fileno())
        os.link(f.name, folder / 'results.jsonl')
    finally:
        os.unlink(f.name)


def samples(reader, cap, wh):
    require(cap.isOpened() and abs(cap.get(cv2.CAP_PROP_FPS) - 10) < 0.001, 'expected 10 Hz video')
    require(reader.count > 0 and cap.get(cv2.CAP_PROP_FRAME_COUNT) == reader.count, 'duration mismatch')
    require([cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)] == wh,
            'video resolution differs from calibration')
    for seq in range((reader.count + 1) // 2):
        start = time.perf_counter()
        ms = seq * 200
        # Scan k covers [100*k,100*(k+1)) ms. Use the earlier image on a midpoint tie.
        k = seq * 2 - 1
        scan = image = pts = None
        if k >= 0:
            require(cap.grab() and cap.grab(), f'missing video frame {k}')
            ok, image = cap.retrieve()
            pts = cap.get(cv2.CAP_PROP_POS_MSEC)
            require(ok and abs(pts - k * 100) < 0.01, f'video timestamp mismatch at {k}')
            pts = round(pts, 3)
            scan = reader.scan(k)
        source = dict(video_frame_id=k if image is not None else None, video_ms=pts,
                      image_wh_px=wh if image is not None else None, motion_compensated=False,
                      lidar_scan_id=k if scan is not None else None, lidar_end_ms=ms if scan is not None else None,
                      pair_skew_ms=ms - 50 - pts if pts is not None else None)
        yield start, seq, ms, scan, image, source


def infer(folder):
    header, transforms, camera = read_case(folder)
    reader = ScanReader(folder)
    cap = cv2.VideoCapture(str(folder / 'rgb.mp4'), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 3])
    counts = Counter()
    try:
        from 算法.src.识别.engine import Engine
        engine = Engine('算法/ModelResult', transforms, camera, bundle=header['versions']['models'])
        with output(folder) as f:
            for start, seq, ms, scan, image, src in samples(reader, cap, camera['image_size']):
                result = engine.run(ms / 1000, scan, image)
                row = dict(header, seq=seq, t_ms=ms, source=src, **result,
                           processing_ms=round((time.perf_counter() - start) * 1000, 3))
                f.write(json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')
                counts[result['status']] += 1
                if (seq + 1) % 100 == 0:
                    print('inference', seq + 1, dict(counts), file=sys.stderr)
            require(hashlib.sha256((folder / 'calibration.json').read_bytes()).hexdigest()
                    == header['versions']['calibration'], 'calibration changed')
    finally:
        cap.release()
    print(json.dumps(dict(file=str(folder / 'results.jsonl'), run_id=header['run_id'],
                          cycles=sum(counts.values()), status_counts=counts, versions=header['versions'])))


if __name__ == '__main__':
    infer(Path(sys.argv[1]))
