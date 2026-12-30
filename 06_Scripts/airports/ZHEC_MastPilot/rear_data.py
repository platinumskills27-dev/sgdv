import numpy as np,sys
from pathlib import Path
roots=[Path('/dev/shm')/b for b in ('ZHEC1200_20261225','ZHEC_MastPilot_20261228')]
r=np.load(roots[0]/'0001/test.npz')['r']
assert np.array_equal(r,np.load(roots[1]/'0001/test.npz')['r'])
az=np.degrees(np.arctan2(r[:,1],-r[:,0]))
el=np.degrees(np.arcsin(r[:,2]))
ids=np.flatnonzero((abs(az)<32)&(el>-14)&(el<24))
packet=ids//256
off=72+386*((ids//128)%2)+3*(ids%128)
def get(p):
 raw=np.memmap(p/'work/0001/OT128.pcap',mode='r',dtype='u1',offset=24,shape=(900,900,880))
 return raw[:,packet,off].astype('uint16')+256*raw[:,packet,off+1].astype('uint16')
np.savez_compressed(sys.stdout.buffer,x=az[ids],y=el[ids],old=get(roots[0]),new=get(roots[1]))
