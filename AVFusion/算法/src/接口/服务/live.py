"""Bounded real-time adapter. Producers provide capture timestamps in epoch milliseconds."""
import time,logging,threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor,TimeoutError

class Inputs:
    def __init__(self):
        self.lock=threading.Lock()
        self.scans=deque(maxlen=8);self.frames=deque(maxlen=8)
    def push_scan(self,uid,end_ms,ref_ms,scan):
        if ref_ms>end_ms:raise ValueError('future reference')
        with self.lock:self.scans.append((uid,end_ms,ref_ms,scan))
    def push_image(self,uid,exposure_ms,image):
        with self.lock:self.frames.append((uid,exposure_ms,image))
    def take(self,ms):
        with self.lock:
            scans=[r for r in self.scans if 0<=ms-r[1]<=150]
            self.scans=deque((r for r in self.scans if r[1]>ms),maxlen=8)
            scan=max(scans,key=lambda s:s[1],default=None)
            images=[f for f in self.frames if 0<=ms-f[1]<=150 and scan and abs(f[1]-scan[2])<=50]
            frame=min(images,key=lambda f:abs(f[1]-scan[2]),default=None)
            self.frames=deque((f for f in self.frames if f[1]>ms),maxlen=8)
        source=dict(lidar_scan_id=scan[0] if scan else None,lidar_end_ms=scan[1] if scan else None,
            video_frame_id=frame[0] if frame else None,video_ms=frame[1] if frame else None,
            pair_skew_ms=scan[2]-frame[1] if frame else None,motion_compensated=False,
            image_wh_px=list(frame[2].shape[1::-1]) if frame else None)
        return source,scan[3] if scan else None,frame[2] if frame else None

def serve(engine,inputs,sink,meta,stop,limit=None):
    # One worker, no backlog. A late inference must finish before we reuse the tracker.
    epoch=time.time_ns()//1000000; t0=time.monotonic();job=None;seq=0
    with ThreadPoolExecutor(1) as pool:
        while limit is None or seq<limit:
            start=t0+.2*seq
            if stop.wait(max(0,start-time.monotonic())):break
            ms=epoch+seq*200
            source,scan,image=inputs.take(ms)
            result=dict(status='TIMEOUT',reasons=['DEADLINE'],track_id=None,aircraft=None,nose_gear=None)
            if (job is None or job.done()) and time.monotonic()<start+.17:
                job=pool.submit(engine.run,ms/1000,scan,image)
                try: result=job.result(timeout=max(0,start+.175-time.monotonic()))
                except TimeoutError:pass
                except Exception:
                    logging.exception('inference failed at %d',seq)
                    result.update(status='INPUT_INVALID',reasons=['INFERENCE_ERROR'])
            row=dict(meta,mode='ONLINE',time_base='UTC_UNIX_MS',seq=seq,t_ms=ms,source=source,
                processing_ms=round((time.monotonic()-start)*1000,3),**result)
            try:sink.publish(row)
            except Exception:logging.exception('publish failed at %d',seq)
            seq+=1
