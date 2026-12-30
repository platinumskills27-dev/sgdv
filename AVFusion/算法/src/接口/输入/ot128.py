"""Strict reader for the MQ simulated single-return OT128 captures."""
import struct
from pathlib import Path
import numpy as np

RECORD=880
PACKETS=900
STEP=100000
SIZE=RECORD*PACKETS

class ScanReader:
    def __init__(self,folder):
        folder=Path(folder)
        self.path=folder/'OT128.pcap'
        with self.path.open('rb') as stream:
            h=struct.unpack('<IHHIIII',stream.read(24))
        if h[:3]!=(0xa1b2c3d4,2,4) or h[-1]!=1 or (self.path.stat().st_size-24)%SIZE:
            raise ValueError('Not a complete simulated Ethernet PCAP')
        self.count=(self.path.stat().st_size-24)//SIZE
        angles=np.loadtxt(folder/'angles.csv',delimiter=',',skiprows=1)
        fire=np.loadtxt(folder/'fire.csv',delimiter=',',skiprows=2,usecols=(0,5,6))
        for table in [angles,fire]:
            if not np.array_equal(table[:,0],np.arange(1,129)) or not np.isfinite(table).all():
                raise ValueError('Invalid laser geometry')
        us=np.tile(fire[:,1:].T,(900,1))
        self.dt=(np.arange(1800)[:,None]/18000+us*1e-6).ravel()
        e=np.deg2rad(angles[:,1])
        az=np.deg2rad(np.arange(1800)[:,None]*.2+angles[:,2]+us*.0036)
        self.rays=np.stack([np.sin(az)*np.cos(e),np.cos(az)*np.cos(e),
                            np.broadcast_to(np.sin(e),az.shape)],-1).reshape(-1,3).astype('f')
        with self.path.open('rb') as stream:
            stream.seek(24)
            sec,usec=struct.unpack('<II',stream.read(8))
            self.origin=sec*1000000+usec-55

    def ranges(self,k):
        if not 0<=k<self.count: raise IndexError(k)
        with self.path.open('rb') as stream:
            stream.seek(24+k*SIZE)
            a=np.frombuffer(stream.read(SIZE),dtype='u1').reshape(PACKETS,RECORD)
        meta=a[:,:16].copy().view('<u4')
        if not np.all(meta[:,2:]==864) or not np.all(a[:,58:70]==[238,255,1,4,0,0,128,2,1,4,2,1]):
            raise ValueError('Packet mode or length mismatch')
        j=np.arange(900)
        times=meta[:,0].astype('i8')*1000000+meta[:,1]
        seq=a[:,872:876].copy().view('<u4').ravel()
        if not np.array_equal(seq,k*900+j) or not np.array_equal(times,self.origin+k*STEP+(j*STEP+50000)//900):
            raise ValueError('Broken time or sequence')
        blocks=a[:,70:842].copy().reshape(1800,386)
        if not np.array_equal(blocks[:,:2].copy().view('<u2').ravel(),np.arange(1800)*20):
            raise ValueError('Azimuth sequence mismatch')
        raw=blocks[:,2:].reshape(-1,3)
        return raw[:,:2].copy().view('<u2').ravel().astype('f')*.004,raw[:,2]

    def scan(self,k):
        dist,refl=self.ranges(k)
        i=np.flatnonzero(dist)
        return self.rays[i]*dist[i,None],refl[i],k*.1+self.dt[i],i
