"""Read a zero-based scan of a Dock30 simulated capture into lidar XYZ + reflectivity."""
import numpy as np
from pathlib import Path
def decode(pcap,k):
 p=Path(pcap)
 if not 0<=k<900:raise ValueError('scan index must be 0..899')
 angles=np.loadtxt(p.parent.parent/'angles.csv',delimiter=',',skiprows=1)
 b=np.memmap(p,mode='r',dtype='u1',offset=24+k*900*919,shape=(900,919))
 assert np.all(b[:,58:62]==[238,255,1,4])
 blocks=b[:,70:842].copy().reshape(1800,386)
 az=blocks[:,:2].copy().view('<u2')*.01
 data=blocks[:,2:].reshape(1800,128,3)
 r=data[:,:,:2].copy().view('<u2')[:,:,0]*.004
 e=np.deg2rad(angles[:,1]);a=np.deg2rad(az+angles[:,2])
 xy=r*np.cos(e)
 return np.stack((xy*np.sin(a),xy*np.cos(a),r*np.sin(e),data[:,:,2]),axis=2)[r>0].astype('f')
if __name__=='__main__':
 import sys
 xyz=decode(sys.argv[1],int(sys.argv[2]))
 print(xyz.shape)
 if len(sys.argv)>3:np.save(sys.argv[3],xyz)
