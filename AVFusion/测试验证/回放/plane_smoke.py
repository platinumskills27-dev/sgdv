"""GPU integration smoke check. Synthetic points are not scored as field observations."""
import json
import numpy as np
from 算法.src.识别.engine import Engine


def smoke():
    I=np.eye(4).tolist()
    cal=dict(T_stand_from_lidar=I,T_stand_from_camera=I,T_camera_from_lidar=I)
    camera=dict(K=[[600.,0.,320.],[0.,600.,240.],[0.,0.,1.]],distortion=[0.]*5,image_size=[640,480])
    e=Engine('算法/ModelResult',cal,camera,bundle='avf-002')
    assert e.run(0,None,None)['status']=='INPUT_INVALID'
    rng=np.random.default_rng(11)
    x=rng.uniform(15,80,9000)
    theta=rng.uniform(0,2*np.pi,len(x))
    xyz=np.column_stack([x,3*np.cos(theta),5+3*np.sin(theta)]).astype('f')
    scan=(xyz,np.zeros(len(x)),np.zeros(len(x)),None)
    for i in range(5):
        value=e.run(.2*i,scan,None)
        json.dumps(value,allow_nan=False)
    print('GPU load and inference',e.contour.lib.version,len(e.classes),value['status'])
    # Controlled detector proposals exercise the full geometry dispatch with real gear weights.
    y=np.linspace(5.5,39.8,900)
    wing=np.column_stack([15+20+.5*y,y,np.full(len(y),6)])
    nose=np.column_stack([15+np.linspace(0,.4,120),np.zeros(120),np.linspace(4,5,120)])
    body=np.vstack([np.column_stack([np.full(120,15+d),np.linspace(-3.57,3.57,120),np.full(120,5)])
                    for d in (9,10,11,12,13,14)])
    xyz=np.vstack([nose,wing,wing*[1,-1,1],body]).astype('f')
    scan=(xyz,np.zeros(len(xyz)),np.zeros(len(xyz)),None)
    e.track=type(e.track)(e.classes)
    e.aircraft=lambda q:[dict(nose=np.array([15.,0.,4.]),score=.95,angle=-np.pi,
                              xy=np.array([51.,0.]),z=9.,size=np.array([73.,80.,22.]))]
    for i in range(5):
        value=e.run(1+i*.2,scan,None)
    kind=value['aircraft']['type']
    assert kind['source']=='LIDAR_UNIQUE' and kind['label']=='A380-800',kind
    json.dumps(value,allow_nan=False)
    print('Controlled proposal',kind['source'],kind['label'])

if __name__=='__main__':smoke()
