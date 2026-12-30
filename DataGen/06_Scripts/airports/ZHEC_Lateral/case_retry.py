"""Per-case retries for the locked ZHEC plan. One render in flight, one delivery."""
import collections
import concurrent.futures
import heapq
import os
from pathlib import Path
import re
import shutil
import time

def delay(failures):
    # Give every failed job one prompt retry. Repeated failures share the GPU
    # with untouched cases and stay pending until validated.
    return 0 if failures == 1 else min(900, 180 * 2**min(3, failures-2))

def drive(ids, compute, receive, commit, failed, initial=None, clock=time.time, sleep=time.sleep):
    ready=collections.deque()
    later=[]
    for i in ids:
        due=(initial or {}).get(i)
        if due is None:
            ready.append(i)
        else:
            heapq.heappush(later,(due,i))
    last_retry=False
    def take():
        nonlocal last_retry
        # Even a long backlog of recurring failures must leave slots for new jobs.
        if later and later[0][0]<=clock() and (not ready or not last_retry):
            last_retry=True
            return heapq.heappop(later)[1]
        last_retry=False
        return ready.popleft() if ready else None
    def retry(i,stage,error):
        due=failed(i,stage,error)
        heapq.heappush(later,(due,i))
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        job=None
        while job is not None or ready or later:
            if job is None:
                i=take()
                if i is None:
                    sleep(min(30,max(0,later[0][0]-clock())))
                    continue
                job=pool.submit(compute,i)
            try:
                job.result()
            except Exception as exc:
                job=None
                retry(i,'render',exc)
                continue
            nxt=take()
            job=pool.submit(compute,nxt) if nxt else None
            try:
                receive(i)
            except Exception as exc:
                retry(i,'delivery',exc)
            else:
                # Publication, notification and cleanup after commitment must
                # never turn into a request to regenerate an accepted group.
                try:
                    commit(i)
                except Exception as exc:
                    retry(i,'publication',exc)
            i=nxt

def ensure_case(i,plan):
    if not re.fullmatch('[0-9]{4}',i) or i not in plan:
        raise ValueError('Unknown case id')

def clear_tmp(base, dirs):
    base=Path(base)
    if base.resolve()!=base or base.parent!=Path('/dev/shm') or not os.path.ismount(base.parent):
        raise ValueError('Invalid tmpfs batch root')
    for d in dirs:
        if d.resolve()!=d or not d.is_relative_to(base) or d==base or d.is_symlink():
            raise ValueError('Unsafe temporary path')
        if d.exists() and (not d.is_dir() or any(p.is_symlink() for p in d.rglob('*'))):
            raise ValueError('Unexpected temporary files')
    for d in dirs:
        if d.exists():
            shutil.rmtree(d)

def clear_remote(base,i,plan,seed):
    ensure_case(i,plan)
    if plan[i]['seed']!=seed:
        raise ValueError('Plan seed mismatch')
    clear_tmp(base,[base/i,base/'work'/i])

def clear_partial(m,b,i,plan,qa,rows,client,encode):
    """Remove only known incomplete outputs. Never traverse links or committed cases."""
    ensure_case(i,plan)
    if i in rows or (qa/f'case-{i}.json').exists() or (qa/f'ingest-{i}.json').exists():
        raise RuntimeError('Refusing to remove committed data')
    allowed={
        'Cal':{'rgb.mp4','lidar.mp4'},
        'Reg':{'OT128.pcap','angles.csv','fire.csv','camera.json','verified.json','SHA256SUMS','rgb.png','lidar.png'},
        'GT':{'gt.json','lines.csv'},'CONFIG':{'config.json'}}
    evidence={'stages.jpg','source.sha256','rays.csv','checks.json','case','scene.json','secondary.json','precision.json'}
    files=[]; dirs=[]
    for cat,names in allowed.items():
        folder=m/cat/b/i
        for parent in (m/cat,m/cat/b,folder):
            if parent.exists() and (parent.is_symlink() or not parent.is_dir()):
                raise RuntimeError('Unexpected directory '+str(parent))
        if not folder.exists():
            continue
        for f in folder.rglob('*'):
            if f.is_symlink():
                raise RuntimeError('Unexpected link '+str(f))
            if f.is_dir() and cat=='Reg' and f==folder/'QA':
                dirs.append(f)
                continue
            ok=(f.parent==folder and f.name in names)
            if cat=='Reg' and f.parent==folder/'QA':
                ok=f.name in evidence or re.fullmatch(r'[a-zA-Z_0-9]+\.log',f.name)
            if not f.is_file() or not (ok or re.fullmatch(r'\.mq-[0-9a-f]{32}\.part',f.name)):
                raise RuntimeError('Unknown file in partial group '+str(f))
            files.append(f)
        dirs.append(folder)
    for f in files:
        client.call('unlink',encode(f.relative_to(m)))
    for d in dirs:
        client.call('rmdir',encode(d.relative_to(m)))

if __name__=='__main__':
    # Invoked only under the per-case worker lock by the single local controller.
    import hashlib,json,sys
    base=Path('/dev/shm/ZHEC_Lateral_20261228')
    case,seed,ph=sys.argv[1:]
    data=(base/'locked.json').read_bytes()
    if hashlib.sha256(data).hexdigest()!=ph:
        raise ValueError('Invalid locked plan')
    clear_remote(base,case,json.loads(data),int(seed))
