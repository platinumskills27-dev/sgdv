"""Loopback only. Serve reviewed cases and store notes outside prediction files."""
from pathlib import Path
import json,re,cv2,numpy as np,threading,time,os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from 算法.src.接口.输入.ot128 import ScanReader
root=Path(__file__).resolve().parents[1]
mq=Path.home()/'MQ/VDGS/ZHEC'
batch='ZHEC346_20261224'
data=json.loads((root/'assets/runs.js').read_text().removeprefix('window.RUNS=').removesuffix(';'))
runs={r['s']['run']:r for r in data}
limit=threading.Semaphore(2)
class Handler(BaseHTTPRequestHandler):
    def answer(self,body,kind='application/json'):
        self.send_response(200)
        self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)))
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path in ('/','/index.html','/assets/runs.js'):
            self.answer((root/(path[1:] or 'index.html')).read_bytes(),'text/javascript' if path.endswith('.js') else 'text/html; charset=utf-8')
            return
        m=re.fullmatch(r'/(camera|cloud|notes)/([a-z0-9-]+)/(\d{1,3})',path)
        if not m or m[2] not in runs or int(m[3])>=450:return self.send_error(404)
        mode,rid,seq=m.groups();run=runs[rid];group=run['s']['group'];e=run['frames'][int(seq)]
        if mode=='notes':
            p=root/'复核记录'/rid/(seq+'.json')
            return self.answer(p.read_bytes() if p.exists() else b'{}')
        if not limit.acquire(timeout=2):return self.send_error(503)
        try:
            if mode=='camera' and e['video'] is not None:
                cap=cv2.VideoCapture(str(mq/'Cal'/batch/group/'rgb.mp4'),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
                try:
                    cap.set(1,e['video']);ok,im=cap.read()
                    if not ok:return self.send_error(404)
                finally:cap.release()
                for rect,col in [(e['box'],(55,230,125)),(e['gear'],(26,195,255))]:
                    if rect:cv2.rectangle(im,rect[:2],rect[2:],col,6)
                return self.answer(cv2.imencode('.jpg',cv2.resize(im,(960,703)))[1].tobytes(),'image/jpeg')
            if mode=='cloud' and e['lidar'] is not None:
                p=mq/'Reg'/batch/group
                L=np.array(json.loads((p/'Alignment/extrinsics.json').read_bytes())['T_stand_from_lidar'])
                xyz=ScanReader(p).scan(e['lidar'])[0]
                q=xyz@L[:3,:3].T+L[:3,3];q=q[(q[:,2]>-.06)&(q[:,2]<1.7)]
                q=q[(abs(q[:,:2]-e['reference_xy'])<1.5).all(1)]
                return self.answer(json.dumps(q.round(3).tolist()).encode())
            self.send_error(404)
        except (ValueError,OSError,cv2.error):self.send_error(503)
        finally:limit.release()
    def do_POST(self):
        if self.headers.get('Origin')!='http://127.0.0.1:8765' or self.headers.get('Content-Type')!='application/json':return self.send_error(403)
        m=re.fullmatch(r'/notes/([a-z0-9-]+)/(\d{1,3})',self.path)
        if not m or m[1] not in runs or int(m[2])>=450:return self.send_error(400)
        size=int(self.headers.get('Content-Length','0'))
        if not 0<size<=12000:return self.send_error(400)
        value=json.loads(self.rfile.read(size))
        p=root/'复核记录'/m[1];p.mkdir(parents=True,exist_ok=True)
        doc=json.dumps(dict(run=m[1],seq=int(m[2]),evaluation='eval-001',time=time.time(),note=str(value['note'])[:2000]),ensure_ascii=False)
        tmp=p/f'{m[2]}-{time.time_ns()}.json'
        tmp.write_text(doc)
        current=p/(m[2]+'.json')
        alias=tmp.with_suffix('.tmp')
        os.link(tmp,alias);alias.replace(current)
        self.answer(b'{"ok":true}')
if __name__=='__main__': ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
