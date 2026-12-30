"""Replay the verified MQ single-return source at a causal 200 ms event cadence."""
from .check import *
import os,time
from collections import Counter

def run(key,rid,bundle='avf-001'):
    if not rid.replace('-','').isalnum():raise ValueError('run id')
    inputs,r,cap,eng=source(key,bundle)
    out=Path('测试验证/结果')/rid
    out.mkdir(parents=True,exist_ok=False)
    ref=dict(origin='FIRST_STOP_CENTERLINE_INTERSECTION',line_id='346-center',line_version='ZHEC-v2',origin_stop_id=1,
             x_axis='OUTBOUND',y_axis='LEFT_FACING_OUTBOUND',z_axis='UP')
    ver=dict(calibration=inputs['extrinsics.json'],models=bundle,taxonomy='pl-1.0' if bundle=='avf-002' else '13-v1',config='pilot-001')
    common=dict(algorithm='AVFusion',schema_version='1.2',run_id=rid,mode='REPLAY',airport_id='ZHEC',stand_id='346',
                 frame_id='S',frame_ref=ref,versions=ver,time_base='SESSION_MS')
    (out/'run.json').write_text(json.dumps(dict(**common,group=key,code=os.environ['REV'],inputs=inputs,origin_us=r.origin,
       interval=[0,90000],timing='precalibrated, no scan deskew',usage='demo' if key=='250' else 'independent',
       config_sha256=hashlib.sha256(Path(os.environ['PYTHONPATH']+'/测试验证/验收配置/定位.json').read_bytes()).hexdigest()),indent=2))
    p=out/'pending.jsonl'
    results=Counter()
    current=-1
    with p.open('x') as f:
        for seq in range(450):
            start=time.perf_counter();ms=seq*200;k=seq*2-1
            scan=None;image=None;pts=None
            if k>=0:
                while current<k:
                    if not cap.grab():break
                    current+=1
                if current==k:
                    ok,img=cap.retrieve();pts=cap.get(cv2.CAP_PROP_POS_MSEC)
                    if ok and abs(pts-k*100)<1:image=img
                scan=r.scan(k)
            src=dict(video_frame_id=k if image is not None else None,video_ms=pts if image is not None else None,
                     lidar_scan_id=k if scan is not None else None,lidar_end_ms=ms if scan is not None else None,
                     pair_skew_ms=(ms-50-pts) if image is not None else None,motion_compensated=False,
                     image_wh_px=eng.wh if image is not None else None)
            result=eng.run(ms/1000,scan,image);results[result['status']]+=1
            data=dict(**common,seq=seq,t_ms=ms,source=src,**result,processing_ms=round((time.perf_counter()-start)*1000,3))
            f.write(json.dumps(data,allow_nan=False,ensure_ascii=False)+'\n')
            if (seq+1)%45==0:f.flush();print(seq+1,dict(results),flush=True)
        f.flush();os.fsync(f.fileno())
    cap.release()
    dst=out/'ZHEC_346_results.jsonl'
    p.replace(dst);dst.chmod(0o440)
    (out/'sealed.sha256').write_text(hashlib.sha256(dst.read_bytes()).hexdigest()+'  '+dst.name+'\n')
if __name__=='__main__':run(*sys.argv[1:])
