"""Push finalized files only, over the configured wellocean SSH transport."""
import json,subprocess,os,time,sys,hashlib
from pathlib import Path
W=Path(os.environ['WORK'])
mode=sys.argv[1]
spec=json.loads((W/'manifest.json').read_bytes())
ids=[x['id'] for x in spec['train']]
remote='/data/AVFusion~/算法/Model/派生标签/joint-261230-v2'
done=set()
def send(paths):
    proc=subprocess.Popen(['tar','cf','-',*paths],cwd=W,stdout=subprocess.PIPE)
    try:
        cmd=f'cd {remote} && mkdir -p .{mode}.in && tar xmf - -C .{mode}.in && for f in .{mode}.in/{mode}/*.npz; do mv "$f" {mode}/; done'
        subprocess.run([str(Path.home()/'.local/bin/wellocean'),cmd],stdin=proc.stdout,check=True,timeout=150)
    finally:
        proc.stdout.close()
        if proc.wait(timeout=15):raise RuntimeError('tar delivery failure')
while len(done)<len(ids):
    batch=[i for i in ids if i not in done and (W/mode/(i+'.npz')).is_file()][:60]
    if len(batch)>=15 or len(done)+len(batch)==len(ids):
        send([mode+'/'+i+'.npz' for i in batch])
        done.update(batch)
        (W/(mode+'.sent')).write_text(str(len(done)))
        print(mode,'uploaded',len(done),flush=True)
    else:time.sleep(4)
    if (W/(mode+'.sent')).exists() and time.time()-(W/(mode+'.sent')).stat().st_mtime>3600:raise RuntimeError('producer idle')
