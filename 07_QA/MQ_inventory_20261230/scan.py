import os,sys,queue,threading,time,json,stat
from pathlib import Path
root=Path(os.environ['D'])
out=Path(os.environ['L'])
q=queue.Queue();data={};errors=[];links=[]
def worker():
 while True:
  d=q.get()
  try:
   with os.scandir(root/d) as entries:
    for f in entries:
     name=str(d/f.name)
     if f.is_dir(follow_symlinks=False):q.put(d/f.name)
     elif f.is_symlink():links.append(name)
     elif f.is_file(follow_symlinks=False):
      try:data[name]=f.stat(follow_symlinks=False).st_size
      except FileNotFoundError:
       if not f.name.endswith('.part'):errors.append(name)
  except Exception as e:errors.append(repr(e))
  finally:q.task_done()
t=time.time()
for i in range(6):threading.Thread(target=worker,daemon=True).start()
q.put(Path('.'));q.join()
print('scan',time.time()-t,len(data),sum(data.values()),'errors',len(errors),errors[:4],'links',len(links),links[:3],flush=True)
(out/(sys.argv[1]+'.json')).write_text(json.dumps(dict(files=data,errors=errors,links=links),ensure_ascii=False))
