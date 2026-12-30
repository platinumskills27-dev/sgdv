"""Isolated checks. No production service, network or storage writes."""
import contextlib, io, tempfile, json, collections, os
from pathlib import Path
import batch as b, case_retry as cr, share
assert [cr.delay(i) for i in range(1,7)]==[0,180,360,720,900,900]
clock=[0]
def later(t):clock[0]+=t
def fail(i,stage,error):
    assert stage=='render'
    return clock[0]+cr.delay(count[i])
count=collections.Counter(); committed=[]
def render(i):
    count[i]+=1
    if i=='a' and count[i]<=2:raise RuntimeError()
cr.drive('abcd',render,lambda i:None,committed.append,fail,{'d':260},lambda:clock[0],later)
assert committed==list('bcad') and clock==[260] and count['a']==3
print('PASS delayed retry, restart ordering, no blocked neighbor')
def refused(call):
    try:call()
    except (RuntimeError,ValueError):return
    raise AssertionError('missing protection')
with tempfile.TemporaryDirectory(dir='/dev/shm') as wd:
    m=Path(wd)
    b.M=m;b.ram=str(m); b.B='Test'; b.REG=m/'Reg'/b.B;b.QA=b.REG/'QA'; b.QA.mkdir(parents=True)
    b.plan={i:b.plan[i] for i in ('0928','0929','0930','0931','0932','0933','0934')}
    b.pilos=[]
    def write(p,x):p.write_text(x if isinstance(x,str) else json.dumps(x))
    b.write=write
    write(b.QA/'locked.json',b.plan)
    b.ph=b.digest(b.QA/'locked.json')
    class Local:
        def call(self,op,path):
            assert op in ('unlink','rmdir')
            getattr(m/Path(path.decode()).relative_to(share.ROOT),op)()
    b.client=Local
    b.guard=lambda x:None
    old='0928'
    neighbor=b.REG/old;neighbor.mkdir()
    (neighbor/'OT128.pcap').write_bytes(b'safe')
    (m/'work'/old).mkdir(parents=True)
    (m/'static').mkdir()
    def clean(i,rows):
        cr.clear_partial(m,b.B,i,b.plan,b.QA,rows,Local(),share.path)
    refused(lambda:clean(old,{old:1}))
    for key in ('case-','ingest-'):
        p=b.QA/(key+old+'.json'); write(p,{})
        refused(lambda:clean(old,{}));p.unlink()
    refused(lambda:clean('../a',{}))
    refused(lambda:cr.clear_remote(m,old,b.plan,0))
    folder=b.REG/'0929';folder.mkdir()
    unexpected=folder/'unknown';unexpected.touch()
    refused(lambda:clean('0929',{}));unexpected.unlink()
    link=folder/'OT128.pcap';link.symlink_to(neighbor/'OT128.pcap')
    refused(lambda:clean('0929',{}));link.unlink();folder.rmdir()
    print('PASS protections for IDs, seeds, neighbors, receipts, unfamiliar files and links')
    rendered=collections.Counter();cleared=[];admitted=[];published=[]
    def simulate_remote(cmd,timeout):
        i,seed,h=cmd.split()[-3:]
        assert 'case_retry.py' in cmd and h==b.ph
        cr.clear_remote(m,i,b.plan,int(seed))
        cleared.append(i)
    b.remote=simulate_remote
    def simulate_render(i):
        rendered[i]+=1
        (m/'work'/i).mkdir(); (m/i).mkdir()
        assert not (b.REG/i).exists() and not (m/'staging'/i).exists()
        if i=='0929' and rendered[i]<3: raise AssertionError('ray mismatch')
        if i=='0930' and rendered[i]==1:raise TimeoutError('render')
    b.render=simulate_render
    def receive(i):
        (m/'staging'/i).mkdir(parents=True)
        if i=='0931' and rendered[i]==1:raise AssertionError('QA')
        for cat,f in [('GT','gt.json'),('Cal','rgb.mp4'),('CONFIG','config.json'),('Reg','OT128.pcap'),('Reg','QA/checks.json'),('Reg','QA/scan150.log'),('Reg','.mq-'+'0'*32+'.part')]:
            p=m/cat/b.B/i/f;p.parent.mkdir(parents=True,exist_ok=True);p.touch()
        if i=='0932' and rendered[i]==1: raise OSError('partial transfer')
        spec=b.plan[i]
        write(b.REG/i/'verified.json',dict(id=i,stand=spec['stand'],model=spec['model'],matched=384,rays=384,frames=900,bar=2,drift_m=.8,points=1500))
        write(b.QA/f'ingest-{i}.json',{})
        if i=='0933':raise OSError('after receipt')
    b.receive=receive
    b.cleared=admitted.append
    calls=[]
    def notice(n):
        calls.append(n)
        if len(calls)==1:raise OSError()
    b.notify=notice
    b.notice_backlog.add(50);b.send_due(50);b.send_due(51)
    assert calls==[50,50] and not b.notice_backlog
    print('PASS independent text notice retry')
    b.publish=lambda rows:published.append(list(rows))
    saved=b.state
    def state(*args,**kw):
        if '0934' in rows and not published and not kw.get('last_failure'):raise OSError('publish')
        saved(*args,**kw)
    b.state=state
    rows={old:1}
    cr.delay=lambda n:0 if n==1 else .1
    (m/'work'/'0934').mkdir()
    write(b.QA/'retry-0934.json',dict(id='0934',seed=b.plan['0934']['seed'],reset_required=True,retry_at=0,failures=1))
    with contextlib.redirect_stderr(io.StringIO()),contextlib.redirect_stdout(io.StringIO()):
        b.run_pending(rows,[],{'retry-0934.json'})
    assert set(rows)==set(b.plan) and sorted(admitted)==list(b.plan)[1:]
    assert rendered==dict(zip(list(b.plan)[1:],[3,2,2,2,1,1])),rendered
    assert sorted(cleared)==['0929','0929','0930','0931','0932','0934'],cleared
    assert (neighbor/'OT128.pcap').read_bytes()==b'safe' and (m/'work'/old).is_dir() and (m/'static').is_dir()
    assert all(b.get(b.QA/f'retry-{i}.json')['resolved'] for i in admitted)
    assert b.get(b.QA/'progress.json')['pending_retries']==[]
    print('PASS rendering, ray QA, delivery QA, partial writes, interrupted reset, post-ingest and metadata errors')
    print('attempts',rendered,'admitted',admitted)
