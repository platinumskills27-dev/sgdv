from movie import *
import time
# Check each encoded panel against the corresponding decision and each measurement against the scan CSV.
for n in cases:
    while not (Path('verify')/n/'encoded.jpg').is_file():time.sleep(1)
    a=[json.loads(x)['simulation'] for x in gzip.decompress(Path('verify',n,'decisions.jsonl.gz').read_bytes()).splitlines()][1::2]
    filters='[0:v]split[led][met];[led]crop=346:310:1554:622,scale=173:155,format=gray[a];[met]crop=800:64:20:996,scale=400:32,format=gray[b];[a][b]vstack' 
    filters=filters.replace('format=gray[a]', 'format=gray,pad=400:155:0:0:black[a]')
    cmd=[str(ff),'-v','error','-threads','3','-i',movie(n),'-filter_complex',filters,'-pix_fmt','gray','-f','rawvideo','-']
    scores=[]
    with sp.Popen(cmd,stdout=sp.PIPE) as p:
        for i,g in enumerate(a):
            pix=np.frombuffer(p.stdout.read(400*187),dtype=np.uint8).reshape(187,400)
            led=screen(g['screen']).convert('L').resize((173,155))
            nums=Image.new('RGB',(800,64),navy);d=ImageDraw.Draw(nums)
            for x,v,fmt in [(24,g['distance_raw_m'],'.2f'),(386,g['lateral_pilot'],'+.2f')]:
                text(d,x,32,format(v,fmt) if v is not None else '—',41,cyan if v is not None else muted)
            for exp,act in [(led,pix[:155,:173]),(nums.convert('L').resize((400,32)),pix[155:])]:
                x=np.asarray(exp).flatten().astype('f');y=act.flatten().astype('f')
                x-=x.mean();y-=y.mean()
                score=(x@y)/(np.linalg.norm(x)*np.linalg.norm(y))
                scores.append(score)
                assert score>.88,(n,i,score)
        assert not p.stdout.read(1) and p.wait()==0
    print(n,len(a),float(min(scores)),flush=True)
