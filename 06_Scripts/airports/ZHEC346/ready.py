from delivery import *
def ready(i):
 r=root(i);guard(r)
 q=r/'Reg'/B/'QA';d=q.parent/i;v=get(d/'verified.json')
 assert v['matched']==v['rays']>0 and v['stand']=='346' and v['frames']==900
 files=get(q/('case-'+i+'.json'))
 assert all(k in files for k in [str(Path('Reg')/B/i/n) for n in ['camera.json','OT128.pcap','fire.csv','angles.csv']])
 assert (D/'Reg'/B/'QA/cargo-approved').is_file()
 if not (d/'READY.json').exists():
  write(d/'READY.json',dict(batch=B,id=i,airport='ZHEC',stand='346',time=now(),fps=10,frames=900,approved=True))
  print(now(),'READY',i,flush=True)
if __name__=='__main__':ready(sys.argv[1])
