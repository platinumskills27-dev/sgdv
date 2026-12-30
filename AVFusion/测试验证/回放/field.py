"""Replay the Dec 23 field session against avf-001, without ground truth."""
import sys, json, time, os
from pathlib import Path
import cv2
import numpy as np
from 算法.src.识别.engine import Engine

SRC = Path('/dev/shm/avf-field-1223')
sys.path.insert(0, str(SRC))
from algorithm.lidar import OT128, sweeps, digest, files, require

BEGIN = 1798033797300000
COUNT = 1478


def read(name):
    return json.loads((SRC/name).read_bytes())


def checked():
    run, cal = read('run.json'), read('calibration.json')
    sha = digest(SRC/'calibration.json')
    require(run['exit_code'] == 0 and run['calibration_sha256'] == sha ==
            '52094be920f8478269e6c2842d4bb49d9f2530157c77e74bcec55d871142704b', 'calibration')
    require(cal['airport'] == 'ZHEC' and cal['stand'] == '346' and cal['camera']['stream'] == 'short', 'stand')
    sync = run['sync']
    require(digest(SRC/'sample.mp4') == sync['video_sha256'] and
            digest(SRC/'frames.jsonl') == sync['frames_sha256'], 'wrong video')
    rows = [json.loads(line) for line in (SRC/'frames.jsonl').read_text().splitlines()]
    require(len(rows) == 7411 and all(r[0] == i and r[5]['boot'] == sync['boot']
            for i,r in enumerate(rows)) and sync['boot'] == read('acquisition.json')['boot_id'], 'boot')
    utc = np.array([r[5]['utc_ns'] for r in rows])
    ready = np.array([r[1] for r in rows])
    require(utc[sync['index']] == sync['utc_ns'] and np.all(np.diff(utc) > 0) and
            np.all(np.diff(ready) > 0) and np.all(ready >= utc), 'timestamps')
    dec = OT128()
    require(dec.meta == run['sensor_corrections'], 'corrections')
    epoch, packets = files(SRC)
    meta = dict(start_us=BEGIN, count=COUNT, capture_epoch_us=epoch,
                calibration_sha256=sha, sync=sync, correction=dec.meta, approved=cal['approved'],
                capture=read('acquisition.json')['run'], layout=cal['layout_id'],
                decoder_sha256=digest(SRC/'algorithm/lidar.py'), acquisition_sha256=digest(SRC/'acquisition.json'))
    return cal, utc, ready, dec, meta


def main(rid):
    require(rid.isascii() and rid.replace('-','').isalnum(), 'run')
    cal, utc, ready, dec, meta = checked()
    engine = Engine('算法/ModelResult', cal, cal['camera'],bundle='avf-001')
    cap = cv2.VideoCapture(str(SRC/'sample.mp4'), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 5])
    require(cap.isOpened() and [int(cap.get(i)) for i in (3,4,5,7)] == [4096,3000,25,7411], 'bad camera')
    directory = Path('测试验证/结果')/rid
    directory.mkdir(exist_ok=False)
    report = {}
    data = sweeps(SRC, BEGIN-meta['capture_epoch_us'], (2*COUNT-1)*100000, report)
    meta.update(run_id=rid, mode='FIELD_REPLAY', code=os.environ['REV'], bundle='avf-001',
                airport_id='ZHEC', stand_id='346', period_ms=200, frame_id='S', time_base='UTC_UNIX_MS',
                reference='manual_OX_on_measured_ground', gt=None, scans=report)
    last = -1
    pending = directory/'pending.jsonl'
    start = time.monotonic()
    with pending.open('x') as output:
        for sweep in data:
            if sweep.index % 2:
                continue
            seq = sweep.index // 2
            end_us = BEGIN + (sweep.index + 1)*100000
            mid_ns = (end_us-50000)*1000
            # The fit timestamp is an exposure proxy. Also require host receipt by the tick.
            limit = ready.searchsorted(end_us*1000, side='right')
            idx = min(int(limit)-1, int(utc.searchsorted(mid_ns)))
            if idx > 0 and abs(utc[idx-1]-mid_ns) <= abs(utc[idx]-mid_ns):
                idx -= 1
            require(idx > last and abs(utc[idx]-mid_ns) <= 50000000, 'frame not available')
            t0 = time.monotonic()
            while last < idx:
                require(cap.grab(), 'decode')
                last += 1
            ok, im = cap.retrieve()
            require(ok and im.shape[:2] == (3000,4096), 'video frame')
            cloud = dec.decode(sweep)
            # Recover packet indices in the same order as the native dual-return decoder.
            units = sweep.payload[:,12:784].reshape(-1,2,386)[:,:,2:].reshape(-1,2,128,3)
            d = units[:,:,:,:2].view('<u2').reshape(-1,2,128)
            keep = d != 0
            keep[:,1] &= d[:,1] != d[:,0]
            stamp = np.repeat((sweep.times-BEGIN)/1e6, keep.sum((1,2)))
            require(len(stamp) == len(cloud), 'point times')
            scan = (cloud[:,:3], cloud[:,3], stamp, None)
            result = engine.run((end_us-BEGIN)/1e6, scan, im)
            source = dict(video_frame_id=idx, video_utc_ns=int(utc[idx]), video_received_ns=int(ready[idx]),
                          lidar_scan_id=sweep.index, points=len(cloud), motion_compensated=False,
                          pair_skew_ms=float(mid_ns-utc[idx])/1e6, exposure_verified=False)
            entry = dict(seq=seq,t_ms=end_us//1000,run_id=rid,source=source,frame_id='S',
                         processing_ms=round((time.monotonic()-t0)*1000,3), **result)
            output.write(json.dumps(entry,allow_nan=False)+'\n')
            if seq in (0,49,492,985,1477) or (seq+1)%100 == 0:
                output.flush()
                print('cycles',seq+1,result['status'],round(time.monotonic()-start,2),flush=True)
    cap.release()
    require(seq+1 == COUNT and report['sequence_gaps'] == 0, 'incomplete capture')
    meta['wall_s'] = time.monotonic()-start
    pred = directory/'ZHEC_346_results.jsonl'
    pending.rename(pred)
    pred.chmod(0o440)
    (directory/'run.json').write_text(json.dumps(meta,indent=2))
    (directory/'sealed.sha256').write_text(digest(pred)+'  '+pred.name+'\n')


if __name__ == '__main__':
    main(sys.argv[1])
