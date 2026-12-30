import base64, json, gzip, hashlib, io, functools, subprocess as sp, sys, csv
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
ff=next((Path.home()/'mingqi_workspace/VDGS/02_Tools').rglob('ffmpeg-linux-x86_64-v9.0.2'))
cases=['0002','0005','0010']
def movie(n):return n+'_Integration.mp4'
merged='VDGS_ZHEC_Integration_90s.mp4'
def sha(data):return hashlib.sha256(data).hexdigest()
def frames(n):
    a=json.loads(Path('../logs',n+'.json').read_bytes());group=a['group']
    assert group['batch']=='ZHEC_TEST10_20261228' and group['id']==n
    def read(filename):
        b=Path('verify',n,filename).read_bytes()
        assert [sha(b),len(b)]==a['files'][filename]
        return b
    def raw(name):return gzip.decompress(read(name+'.gz'))
    c=json.loads(raw('calibration.json'));done=json.loads(raw('decision.done.json'));av=json.loads(raw('infer.done.json'))
    assert c['calib_digest']==group['digest'] and c['stand_id']==group['stand'] and not c['approved']
    T=np.asarray(c['extrinsics']['T_S_from_lidar'])
    assert np.allclose(T@c['extrinsics']['T_lidar_from_S'],np.eye(4),atol=1e-5)
    assert np.allclose(np.array(c['extrinsics']['T_camera_from_lidar'])@np.linalg.inv(T),group['cam']['T'])
    assert group['bars']==[s['template_bar_s_m'] for s in c['stand_line']['stops']]
    assert done['status']==av['status']=='COMPLETE' and not done['usable']
    d=raw('decisions.jsonl');r=raw('results.jsonl')
    assert sha(d)==done['sha256']['decisions.jsonl'] and sha(r)==done['results_sha256']==av['results_sha256']
    decisions=list(map(json.loads,d.splitlines()));results=list(map(json.loads,r.splitlines()))
    assert len(results)==len(decisions)==1800
    for j in range(60):
        p=read(f'{j}.js');head=f'ipsPut("{n}/{j}",'.encode()
        assert p.startswith(head) and p.endswith(b');')
        data=json.loads(p[len(head):-2]);assert len(data)==15
        for k,f in enumerate(data):
            scan=j*15+k+1; seq=2*scan-1
            d=decisions[seq];r=results[seq];g=d['simulation']
            assert f['guide']==g and not d['usable'] and not g['approved'] and not g['held']
            assert f['scan']==g['lidar_scan_id']==r['source']['lidar_scan_id']==scan
            assert f['video']==g['video_frame_id']==r['source']['video_frame_id']==(scan+1 if scan!=900 else None)
            assert f['meta']['seq']==g['source_seq']==r['seq']==seq and r['algorithm']=='AVFusion'
            assert r['versions']['calibration']==group['digest'] and done['run_id']==av['run_id']==r['run_id']
            assert g['active_stop_line_id']==group['goal'] and g['y_stop_m']==dict(group['lines'])[group['goal']]
            contact=(r.get('nose_gear') or {}).get('contact') or {}
            if g['contact_s_m'] is not None:
                assert contact['state']=='MEASURED' and contact['point_s_m']==g['contact_s_m'] and f['video']
                x,y,z=contact['point_s_m']
                assert g['lateral_pilot']==-x and abs(g['distance_raw_m']-(y-g['y_stop_m']))<1e-8
            else:
                assert g['distance_raw_m'] is None and g['lateral_pilot'] is None and contact.get('state')!='MEASURED'
            f['guide']=g
            yield group,f
white='#eff6fc';muted='#a7bfd2';cyan='#51e4fa';yellow='#ffc052';teal='#58e0bb';dark='#081524';navy='#102236'
@functools.lru_cache(None)
def font(sz,cjk):
    return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc' if cjk else '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',sz,index=2 if cjk else 0)
def text(d,x,y,s,sz,col=white,anc='lm',width=999):
    if not s:return
    ft=font(sz,not s.isascii())
    while ft.getlength(s)>width and sz>12:
        sz-=1;ft=font(sz,not s.isascii())
    d.text((x,y),s,font=ft,fill=col,anchor=anc)
def screen(s):
    im=Image.new('RGB',(346,310),'black');d=ImageDraw.Draw(im)
    color='#ff4848' if s['color']=='RED' else '#ffe336'
    def msg(y,a,sz):text(d,173,y,a,sz,color,'mm',320)
    if s['symbol']=='STOP':
        msg(136,'STOP',80);msg(224,s['secondary'] if s['secondary']!='STOP' and s['secondary'] else s['advisory'],26)
    elif s['symbol']!='AIRCRAFT':
        msg(125,s['primary'] or s['title'],43);msg(202,s['secondary'] or s['advisory'] or 'WAIT',34)
    else:
        msg(28,s['title'],36);msg(76,s['distance_text'],37)
        if s['template'] in ('AZIMUTH','GUIDE'):
            d.line((137,104,209,104),color,9);d.line((173,104,173,round(116+51*s['bar_ratio'])),color,11)
        x=35+276*(s['x_norm'] if s['x_norm']!=None else .5);y=92+168*(s['y_norm'] if s['y_norm']!=None else .52)
        d.polygon([(x+1.38*a,y+1.38*b) for a,b in [(0,-21),(3,-17),(3,-6),(24,5),(24,8),(3,3),(2,15),(8,19),(8,21),(0,19),(-8,21),(-8,19),(-2,15),(-3,3),(-24,8),(-24,5),(-3,-6),(-3,-17)]],fill=color)
        if s['arrow'] in ('LEFT','RIGHT'):
            sign=1 if s['arrow']=='RIGHT' else -1
            u=173+137*sign
            d.line([(u-17*sign,y-19),(u,y),(u-17*sign,y+19)],color,6)
        msg(282,s['advisory'] or s['lateral_text'] or s['secondary'],30)
    return im
def photo(f,near=False):
    W,H=(406,310) if near else (768,420)
    img=Image.new('RGB',(W,H),'#050e18');d=ImageDraw.Draw(img)
    raw=f['patch' if near else 'jpg']
    if not raw:
        text(d,W//2,H//2,'本帧无鼻轮局部框' if near else '本扫无匹配画面',23,muted,'mm')
        return img
    src=Image.open(io.BytesIO(base64.b64decode(raw)))
    i,j,w,h=f['roi'] if near else [0,0,4096,3000]
    r=min(W/w,H/h);a=(W-round(w*r))//2;b=(H-round(h*r))//2
    img.paste(src.resize((round(w*r),round(h*r)),Image.Resampling.BILINEAR),(a,b))
    def pos(x,y):return a+(x-i)*r,b+(y-j)*r
    for box,hue in [(None if near else f['plane'],cyan),(f['gear'],yellow)]:
        if box:
            l,t=pos(*box[:2]);xx,yy=pos(*box[2:])
            d.rectangle([l,t,xx,yy],outline=hue,width=3 if near or hue==cyan else 2)
            if hue==cyan:
                top=max(0,t-26);d.rectangle([l,top,l+56,top+25],fill=cyan)
                text(d,l+28,top+12,'飞机',17,dark,'mm')
    if f['uv'] and f['guide']['contact_s_m']:
        x,y=pos(*f['uv']);a=5 if near else 3;d.ellipse((x-a,y-a,x+a,y+a),fill=yellow)
    return img
cols=np.array([[86,100,237],[31,164,255],[10,219,226],[32,235,154],[206,239,78],[255,181,52],[255,77,93]])
lut=np.array([np.interp(np.linspace(0,6,256),range(7),c) for c in cols.T]).T.astype('uint8')
def cloud(group,f):
    W,H=1096,794
    im=Image.new('RGB',(W,H),'#091724');d=ImageDraw.Draw(im)
    t=f['scan']/900
    # A smooth camera move independent of measurement availability.
    y0=72-48*(t*t*(3-2*t))
    zoom=7.05+5.1*(t*t*(3-2*t))
    ca,sa=np.cos(.65),np.sin(.65);ct,st=np.cos(.53),np.sin(.53)
    def proj(x,y,z=0):
        return (W*.50+zoom*(ca*x+sa*(y-y0)),H*.57+zoom*((sa*x-ca*(y-y0))*st-ct*z))
    for v in range(-200,201,4):
        col='#244052' if not v%20 else '#36546a'
        d.line([proj(v,-200),proj(v,300)],col)
        d.line([proj(-200,v),proj(200,v)],col)
    d.line([proj(0,-5),proj(0,155)],yellow,3)
    for i,(bar,(sid,y)) in enumerate(zip(group['bars'],group['lines'])):
        x0,y1=proj(*bar[0]);x2,y2=proj(*bar[1]);active=sid==group['goal']
        hue=yellow if active else '#9cb4c6'
        d.line([(x0,y1),(x2,y2)],hue,5 if active else 3)
        xx,yy=proj(0,0);xx-=92;yy=min(744,yy+15)-i*32
        d.line([(xx+5,yy),(x0,y1)],hue,1)
        d.rectangle((xx-111,yy-14,xx+2,yy+14),fill=dark)
        text(d,xx,yy,sid+('  目标线' if active else ''),19,hue,'rm')
    if f['corners']:
        a=[proj(*pt) for pt in f['corners']]
        for i,p in enumerate(a):
            for bit in (1,2,4):
                if i&bit:continue
                q=a[i|bit];d.line([p,q],'#4196a8',2)
                for u,v in ((p,q),(q,p)):
                    dx,dy=v[0]-u[0],v[1]-u[1];k=min(.2,15/(np.hypot(dx,dy)+.01))
                    d.line([u,(u[0]+dx*k,u[1]+dy*k)],cyan,3)
    cloud=np.frombuffer(base64.b64decode(f['q']),dtype='<i2').reshape(-1,4)
    x,y,z=cloud[:,:3].astype('f').T/100;u,v=proj(x,y,z)
    ix=u.astype(int);iy=v.astype(int);good=(ix>=1)&(iy>=1)&(ix<W-2)&(iy<H-2)
    pixels=np.array(im)
    ground=good&(z<=.27)
    pixels[iy[ground],ix[ground]]=[62,92,146]
    good&=(z>.27)
    ix=ix[good];iy=iy[good];colors=lut[np.clip(z[good]*255/14,0,255).astype(int)]
    for ux,uy in ((0,0),(0,1),(1,0),(1,1),(-1,0),(0,-1)):
        pixels[iy+uy,ix+ux]=colors
    im=Image.fromarray(pixels);d=ImageDraw.Draw(im)
    pt=f['guide']['contact_s_m']
    if pt:
        x,y=proj(*pt)
        d.ellipse((x-10,y-10,x+10,y+10),outline=yellow,width=3)
        d.line((x-17,y,x+17,y),yellow,2);d.line((x,y-17,x,y+17),yellow,2)
        d.line((x+12,y+11,x+46,y+42),yellow,2)
        d.rectangle((x+46,y+27,x+150,y+57),fill=dark);text(d,x+98,y+42,'鼻轮接地点',18,yellow,'mm')
    d.rectangle((12,13,322,51),fill=dark)
    text(d,25,33,f'OT128   /   {len(cloud):,} pts',21,cyan)
    d.rectangle((710,13,1084,51),fill=dark);text(d,725,32,'高度',18,muted)
    text(d,792,32,'0',17,white,'mm');text(d,1040,32,'14 m',17,white,'mm')
    im.paste(Image.fromarray(lut.reshape(1,256,3)).resize((190,11)),(811,27))
    for pt,c,s in [((1,0,0),'#ff9478','X'),((0,1,0),teal,'Y'),((0,0,1),cyan,'Z')]:
        x,y=proj(*pt);a,b=proj(0,0);u=(x-a)/zoom;v=(y-b)/zoom
        d.line([78,721,78+55*u,721+55*v],c,3);text(d,78+74*u,721+74*v,s,19,c,'mm')
    return im
@functools.lru_cache(None)
def base(n,stand,plan,goal):
    im=Image.new('RGB',(1920,1080),dark);d=ImageDraw.Draw(im)
    d.rectangle((0,0,1919,78),fill=navy)
    text(d,24,39,'VDGS',37,cyan);text(d,174,39,'鄂州花湖  /  '+stand+' 机位',28)
    text(d,535,39,'计划  '+plan,26);text(d,868,39,'ZHEC    /    '+n,24,muted)
    text(d,1894,39,'离线模拟  ·  未核准',24,yellow,'rm')
    for x,y,w,title,sub in [(20,94,1096,'三维点云   /   S 坐标系','Calibration     ·     OT128'),(1132,94,768,'相机画面   /   RGB','AVFusion'),(1132,576,406,'鼻轮局部','试算投影'),(1554,576,346,'引导屏预览','Integration')]:
        d.rectangle((x,y,x+w-1,y+45),fill=navy)
        text(d,x+15,y+23,title,22)
        text(d,x+w-14,y+23,sub,18,muted,'rm')
    d.rectangle((20,950,1899,1064),fill=navy)
    for x,title in [(44,'距计划停位线 '+goal+'   /   m'),(406,'横向偏移   /   m     右正左负'),(820,'接近速度   /   m/s'),(1160,'接地点测量状态'),(1555,'引导屏状态')]:
        if x>44:d.line((x-24,967,x-24,1049),'#304559',2)
        text(d,x,978,title,21,muted)
    return im
def draw(group,f):
    g=f['guide'];s=g['screen']
    im=base(group['id'],group['stand'],group['plan'],group['goal']).copy();d=ImageDraw.Draw(im)
    text(d,1170,39,f"SCAN {f['scan']:03}     {f['ms']/1000:04.1f} s     3×",23)
    im.paste(cloud(group,f),(20,140));im.paste(photo(f),(1132,140));im.paste(photo(f,True),(1132,622));im.paste(screen(s),(1554,622))
    for x,v,fmt in [(44,g['distance_raw_m'],'.2f'),(406,g['lateral_pilot'],'+.2f'),(820,g['approach_speed_mps'],'.2f')]:
        text(d,x,1028,format(v,fmt) if v is not None else '—',41,cyan if v is not None else muted)
    text(d,1160,1026,'鼻轮实测' if g['contact_s_m'] else '无测量',31,teal if g['contact_s_m'] else muted)
    text(d,1555,1027,s['template'],34,'#ff5a5a' if s['color']=='RED' else '#ffe336')
    return im
def run(n,test):
    path=Path('verify',n)
    if test:
        for i,(group,f) in enumerate(frames(n)):
            if i in (0,group['start'],899):
                draw(group,f).resize((1152,648)).save(path/f'{i}.jpg',quality=92)
        print(n,'validated',flush=True);return
    cmd=[str(ff),'-v','error','-n','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r','30','-i','-','-an','-c:v','libx264','-preset','veryfast','-threads','4','-crf','21','-maxrate','2260k','-bufsize','3600k','-pix_fmt','yuv420p','-movflags','+faststart',movie(n)]
    with sp.Popen(cmd,stdin=sp.PIPE) as p,(path/'frames.csv').open('w') as out:
        writer=csv.writer(out);writer.writerow(['scan','rgb_frame','seq','points','distance_raw_m','lateral_pilot','screen','screen_distance','screen_lateral'])
        for i,(group,f) in enumerate(frames(n)):
            g=f['guide'];s=g['screen']
            writer.writerow([f['scan'],f['video'],g['source_seq'],len(base64.b64decode(f['q']))//8,g['distance_raw_m'],g['lateral_pilot'],s['template'],s['distance_text'],s['lateral_text']])
            img=draw(group,f)
            p.stdin.write(img.tobytes())
            if (i+1)%300==0:print(n,i+1,flush=True)
        p.stdin.close();assert p.wait()==0
if __name__=='__main__':
    for n in cases:run(n,'--test' in sys.argv)
    if '--test' not in sys.argv:
        Path('parts.txt').write_text(''.join("file '"+movie(n)+"'\n" for n in cases))
        sp.run([str(ff),'-v','error','-n','-f','concat','-safe','0','-i','parts.txt','-c','copy','-movflags','+faststart',merged],check=True)
