from render import *
from PIL import ImageChops
import re
def decoder(path,filter):
    return [FF,'-xerror','-hide_banner','-threads','4','-i',path,'-an','-vf',filter,'-fps_mode','passthrough']
def proof(path,frames):
    out=sp.run(decoder(path,'scale=160:90:flags=area')+['-f','framemd5','-'],stdout=sp.PIPE,stderr=sp.PIPE,check=True)
    info=out.stderr.decode()
    head=info.split('Stream mapping:')[0]
    assert '1920x1080' in head and '30 fps' in head and 'Video: h264' in head
    assert ('00:00:30.00' if frames==900 else '00:01:30.00') in head
    lines=[i.split(',') for i in out.stdout.decode().splitlines() if not i.startswith('#')]
    assert len(lines)==frames and all(int(l[2])==j and int(l[3])==1 for j,l in enumerate(lines))
    print(path,'decoded',len(lines),flush=True)
    return [l[-1].strip() for l in lines]
allframes=[]
for n in cases:
    case,goal,rows,done=items(n)
    base=bar(rows)
    maxerr=0
    with sp.Popen(decoder(name(n),'crop=1350:92:32:840,format=gray')+['-loglevel','error','-f','rawvideo','-'],stdout=sp.PIPE) as p:
        for row in rows:
            buf=p.stdout.read(1350*92)
            actual=Image.frombytes('L',(1350,92),buf).point(lambda a:255 if a>=101 else 0)
            expected=panel(base,row).crop((32,6,1382,98)).convert('L').point(lambda a:255 if a>=101 else 0)
            for b in ((0,0,340,92),(470,0,810,92),(950,0,1350,92)):
                e=expected.crop(b);a=actual.crop(b)
                error=ImageChops.difference(e,a).histogram()[255]/e.histogram()[255]
                maxerr=max(error,maxerr)
                assert error<.065,(n,row['rgb_frame'],b,error)
        assert not p.stdout.read(1) and p.wait()==0
    print(n,'max_text_mask_error',maxerr,flush=True)
    allframes+=proof(name(n),900)
assert allframes==proof(merged,2700)
print('merged matches in order')
for stem in (*cases,'VDGS_ZHEC_3cases_90s'):
    receipt=json.loads((Path('../receipts/videos-2117')/(stem+'.json')).read_text())
    assert hashlib.sha256(Path(receipt['file']).read_bytes()).hexdigest()==receipt['sha']
print('Original files unchanged')
