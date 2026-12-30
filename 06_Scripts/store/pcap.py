"""Stream only published packets to the mounted output volume. Resume by hash."""
import hashlib,os,shlex,subprocess as sp,sys,uuid,time,concurrent.futures,re
from pathlib import Path
BASE=Path.home()/'MQ/VDGS/ZBAA'
def guard():
 if not os.path.ismount(BASE.parents[1]) or not (BASE/'Reg').is_dir():raise RuntimeError('~/MQ 未挂载或 Reg 目录不存在')
def digest(path):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def remote(cmd):return ['wellocean','set -e; cd ~/mingqi_workspace/VDGS/08_Exports; '+cmd]
def download(spec):
 name,h=spec
 guard()
 dst=BASE/'Reg'/name
 if dst.exists():
  if not dst.is_file() or digest(dst)!=h:raise ValueError('已有文件校验冲突 '+str(dst))
  print('verified',name,flush=True);return
 dst.parent.mkdir(parents=True,exist_ok=True)
 tmp=dst.with_name('.'+dst.name+'.'+uuid.uuid4().hex+'.part')
 try:
  for trial in range(3):
   try:
    with sp.Popen(remote('cat -- '+shlex.quote(name)),stdout=sp.PIPE) as p:
     with tmp.open('wb') as f:
      while buf:=p.stdout.read(2**20):f.write(buf)
      f.flush();os.fsync(f.fileno())
     if p.wait():raise IOError('remote read failed')
    if digest(tmp)!=h:raise IOError('PCAP checksum mismatch')
    os.link(tmp,dst);print(time.strftime('%T'),'complete',name,dst.stat().st_size,h,flush=True);return
   except FileExistsError:raise
   except OSError:
    if trial==2:raise
    time.sleep(4)
 finally:tmp.unlink(missing_ok=True)
def main():
 guard()
 args=sys.argv[1:]
 assert args and all(re.fullmatch('[A-Za-z0-9_-]+',a) for a in args)
 sources=[]
 for batch in args:
  cmd=f'''d={batch}; for p in "$d"/OT128.pcap "$d"/*/OT128.pcap; do
   test -f "$p" || continue
   c=${{p%/*}}/SHA256SUMS; if ! test -f "$c"; then c=${{d}}_GT/${{p#*/}}; c=${{c%/*}}/SHA256SUMS; fi
   printf "%s " "$p"; awk '$2=="OT128.pcap"{{print $1}}' "$c"
  done'''
  rows=sp.check_output(remote(cmd),text=True).splitlines()
  if not rows:raise RuntimeError(batch)
  for row in rows:
   name,h=row.split()
   assert re.fullmatch(batch+r'/(?:[0-9]+/)?OT128\.pcap',name) and re.fullmatch('[a-f0-9]{64}',h)
   sources.append((name,h))
 print('PCAP',len(sources),flush=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(download,sources))
 print('verified total',len(sources),flush=True)
if __name__=='__main__':main()
