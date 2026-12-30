import numpy as np

# Global sparse occupancy features at 20 cm XY. Pool to 40 cm for the small network.
def voxelize(xyz):
    x,y,z=xyz.T
    i=((x+8)*5).astype('i')
    j=((y+96)*5).astype('i')
    k=np.searchsorted([.65,1.2,2.,3.5,5.5,8.,12.,18.],z)
    valid=(x>=-8)&(i<1024)&(y>=-96)&(j<960)&(z>.18)&(z<32)
    return np.unique(((k[valid]*480+j[valid]//2)*512+i[valid]//2).astype('i'))
