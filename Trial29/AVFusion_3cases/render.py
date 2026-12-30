from pathlib import Path
import json,hashlib,sys,functools,gzip,subprocess as sp,csv,collections
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import guidance
FF=str(Path.home()/'.cache/uv/archive-v0/GLrQzM6x9nKJUts0/imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v9.0.2')
cases=('0002','0005','0010')
batch='ZHEC_TEST10_20261228'
folder=Path('verification')
merged='VDGS_ZHEC_3cases_AVFusion_90s.mp4'
def name(n):return f'{n}_AVFusion.mp4'
def items(n):
    directory=folder/n
    def raw(s):return gzip.decompress((directory/(s+'.gz')).read_bytes())
    case,plan,cal,done=[json.loads(raw(k+'.json')) for k in ['case','plan','calibration','infer.done']]
    assert case['batch']==batch and case['id']==n and case['stand']==str(cal['stand_id'])
    assert done['status']=='COMPLETE' and done['replay_id']==case['replay_id']
    data=raw('results.jsonl')
    assert hashlib.sha256(data).hexdigest()==done['results_sha256']
    results=list(map(json.loads,data.splitlines()))
    decisions=list(map(json.loads,raw('decisions.jsonl').splitlines()))
    assert len(results)==len(decisions)==done['result_count']==1800
    goal=guidance.target(plan,cal)
    byframe={}
    for seq,r in enumerate(results):
        assert r['seq']==seq and r['algorithm']=='AVFusion' and r['run_id']==done['run_id']
        assert r['versions']['calibration']==cal['calib_digest'] and r['frame_id']=='S' and r['preview_only'] and not r['approved']
        src=r['source']
        if not seq%2:
            assert 'NO_NEW_SCAN' in r['reasons'] and not src['video_frame_id']
            continue
        scan=src['lidar_scan_id']
        frame=src['video_frame_id']
        assert scan==seq//2+1 and frame==(scan+1 if scan<900 else None)
        if frame is None:continue
        assert frame not in byframe and abs(src['pair_skew_ms'])<=35
        byframe[frame]=r
    assert len(byframe)==899
    rows=[]
    for f in range(1,901):
        r=byframe.get(f)
        reason=guidance.sample_error(r) if r else 'NO_PAIRED_SCAN'
        x=y=lat=dist=None
        if not reason:
            assert r['nose_gear']['contact']['state']=='MEASURED'
            x,y,_=r['nose_gear']['contact']['point_s_m']
            m=guidance.measured(r,goal['y_stop_m'])
            lat,dist=m['lateral_pilot'],m['distance_raw_m']
            assert lat==-x and abs(dist-(y-goal['y_stop_m']))<1e-10
        if r:
            # Independently check both values against the integration archive. No fallback.
            sim=decisions[r['seq']]['simulation']
            assert sim['video_frame_id']==f and sim['lateral_pilot']==lat and sim['distance_raw_m']==dist
        rows.append(dict(case=n,rgb_frame=f,scan=r['source']['lidar_scan_id'] if r else None,seq=r['seq'] if r else None,
            time_s=(f-1)/10,stop=goal['active_stop_line_id'],template_y_m=goal['y_stop_m'],status=reason or 'MEASURED',
            x_s_m=x,y_s_m=y,lateral_pilot=lat,distance_raw_m=dist,
            lateral_text=f'{lat:+.2f}' if lat is not None else '',distance_text=f'{dist:.2f}' if dist is not None else ''))
    assert sum(i['status']=='MEASURED' for i in rows)==done['counts']['measured']
    return case,goal,rows,done

bg='#091724'; white='#eff6fc'; muted='#afc3d6'; cyan='#4de0cf'; blue='#8dc6ff'; dim='#8ba2b6'
@functools.lru_cache(None)
def font(sz,cjk):
    return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc' if cjk else '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',sz,index=2 if cjk else 0)
def t(d,x,y,s,sz,fill=white,anchor='lm'):
    d.text((x,y),s,font=font(sz,not s.isascii()),fill=fill,anchor=anchor)
def layout(case,goal,rows):
    im=Image.new('RGB',(1920,1080),bg);d=ImageDraw.Draw(im)
    d.rectangle((42,38,50,96),fill=cyan)
    t(d,74,66,'VDGS',52);t(d,267,66,'鄂州花湖机场  /  3 号货机坪',32)
    t(d,985,68,'计划',26,muted);t(d,1065,66,goal['planned_type'],44)
    t(d,1450,66,'机位 '+case['stand'],35,cyan);t(d,1870,66,f"0{cases.index(case['id'])+1} / 03",31,muted,'rm')
    d.line((42,128,1878,128),fill='#325064',width=2)
    for x,title,tag in [(48,'RGB   /   可见光相机','CAM  01'),(976,'LiDAR   /   激光雷达点云','HESAI  OT128')]:
        t(d,x,174,title,30);t(d,x+896,174,tag,22,cyan,'rm')
    for x,title in zip([48,520,992,1464],[f"距计划停位线 {goal['active_stop_line_id']}  (m)",'横向偏移  (m)    右正左负','原片时间  (s)','回放速度']):
        t(d,x,800,title,28,muted)
    t(d,48,1028,'ZHEC   /   TEST  '+case['id'],23,muted)
    t(d,1872,1028,'AVFusion   /   离线预览  ·  未核准',24,muted,'rm')
    d.rectangle((692,1021,712,1035),fill=cyan)
    count=sum(r['status']=='MEASURED' for r in rows)
    t(d,729,1028,f'鼻轮接地点实测帧    {count} / 900',23,muted)
    return im
def bar(rows):
    im=Image.new('RGB',(1920,160),bg);d=ImageDraw.Draw(im)
    t(d,1464,52,'3x',58)
    d.rounded_rectangle((48,122,1872,132),5,fill='#2b455b')
    for k,row in enumerate(rows):
        if row['status']=='MEASURED':
            d.rectangle((48+round(1824*k/900),122,47+round(1824*(k+1)/900),132),fill=cyan)
    return im
def panel(base,row):
    im=base.copy();d=ImageDraw.Draw(im)
    if row['status']=='MEASURED':
        t(d,48,52,row['distance_text'],62,cyan)
        t(d,520,52,row['lateral_text'],62,blue)
    else:
        for x in [48,520]:
            t(d,x,52,'—',56,dim);t(d,x+94,52,'无测量',30,muted)
    t(d,992,52,f"{row['time_s']:04.1f} / 90",51)
    x=48+round(1824*(row['rgb_frame']-.5)/900)
    d.rounded_rectangle((x-3,115,x+3,139),3,fill=white)
    return im
def render(n):
    case,goal,rows,done=items(n)
    path=folder/n
    layout(case,goal,rows).save(path/'title.png')
    with (path/'frames.csv').open('w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    print(n,goal['active_stop_line_id'],goal['y_stop_m'],collections.Counter(i['status'] for i in rows),flush=True)
    graph=('[0:v]settb=1/30,setpts=N,scale=896:504:flags=lanczos[a];'
           '[1:v]tpad=start=1:color=black,trim=end_frame=900,settb=1/30,setpts=N,scale=896:504:flags=lanczos[b];'
           '[2:v]tpad=stop_mode=clone:stop_duration=31,fps=30[bg];'
           '[bg][a]overlay=48:216:shortest=1[m];[m][b]overlay=976:216:shortest=1[n];[n][3:v]overlay=0:834:shortest=1[v]')
    cmd=[FF,'-v','error','-n','-filter_complex_threads','3','-i',str(path/'rgb_720p.mp4'),'-i',str(path/'lidar.mp4'),'-i',str(path/'title.png'),
         '-f','rawvideo','-pix_fmt','rgb24','-s','1920x160','-r','30','-i','pipe:0','-filter_complex',graph,'-map','[v]','-frames:v','900','-pix_fmt','yuv420p','-c:v','libx264','-threads','6','-preset','veryfast','-crf','16','-an','-movflags','+faststart',name(n)]
    base=bar(rows)
    with sp.Popen(cmd,stdin=sp.PIPE) as p:
        for r in rows:p.stdin.write(panel(base,r).tobytes())
        p.stdin.close()
        assert p.wait()==0
    return dict(case=case,source_sha256=done['results_sha256'],run=done['run_id'],goal=goal,frames=collections.Counter(r['status'] for r in rows))
if __name__=='__main__':
    records=[render(n) for n in cases]
    (folder/'sources.json').write_text(json.dumps(records,indent=2))
    (folder/'parts.txt').write_text(''.join("file '../"+name(n)+"'\n" for n in cases))
    sp.run([FF,'-v','error','-n','-f','concat','-safe','0','-i',str(folder/'parts.txt'),'-c','copy','-movflags','+faststart',merged],check=True)
