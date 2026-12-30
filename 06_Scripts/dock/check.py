from common import *
import struct,csv,concurrent.futures
def verify(pair):
 f,z=pair
 while not all((f/x).exists() for x in ['rgb.mp4','OT128.pcap','lidar.mp4']):time.sleep(2)
 for name in ['rgb','lidar']:
  p=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-xerror','-threads','2','-i',str(f/(name+'.mp4')),'-progress','pipe:1','-f','null','-'],capture_output=True,check=True)
  assert b'frame=900\n' in p.stdout and b'out_time_us=90000000' in p.stdout,p.stdout[-320:]
 frames=z['frames'];assert len(frames)==900
 for k,a in enumerate(frames):
  assert a['frame']==k and a['t_s']==k/10
  v=np.array(z['lidar_to_stand'])@[*a['nosewheel_m'],1]
  assert np.linalg.norm(v[:2]-a['stand_pose'][:2])<1e-5
 drift=max(abs(a['stand_pose'][1]) for a in frames if a['stand_pose'][0]<95)
 assert drift<=2 and np.linalg.norm(frames[-1]['stand_pose'])<1e-6
 p=f/'OT128.pcap';assert p.stat().st_size==744390024
 b=np.memmap(p,mode='r',offset=24,dtype='u1',shape=(810000,919))
 def field(n,w):return b[:,n:n+w].copy().view('<u'+str(w)).ravel()
 t=field(0,4).astype('int64')*1000000+field(4,4)
 assert np.all((np.diff(t)>=111)&(np.diff(t)<=112))
 assert np.all(field(8,4)==903) and np.all(field(58,2)==0xffee)
 assert np.all(field(58+805+26,4)==np.arange(810000))
 assert np.all(field(70,2)==np.arange(810000)%900*40)
 assert np.all(field(456,2)==np.arange(810000)%900*40+20)
 print('OK',f.name)
 return [f.name,z['source'],z['terminal'],round(z['lidar_to_stand'][1][3],4),round(drift,4),len(frames),p.stat().st_size,810000]
with concurrent.futures.ThreadPoolExecutor(3) as pool:
 with open(root/'qa.csv','w') as file:
  w=csv.writer(file);w.writerow(['case','source','terminal','mount_y_m','max_straight_offset_m','frames','bytes','packets'])
  for r in pool.map(verify,jobs()):w.writerow(r);file.flush()
