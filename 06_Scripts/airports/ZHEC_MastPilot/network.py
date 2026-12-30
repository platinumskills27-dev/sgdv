from pathlib import PosixPath,Path
import ctypes as c,io,stat,threading
from types import SimpleNamespace
from share import Share,lib,path
class Dirent(c.Structure):
 _fields_=[('next',c.c_void_p),('name',c.c_char_p)]
lib.nfs_readdir.restype=c.POINTER(Dirent)
lib.nfs_closedir.restype=None
local=threading.local()
def client():
 if not hasattr(local,'reader'):local.reader=Share()
 return local.reader
class Network(PosixPath):
 def rel(self):
  r=self.relative_to(M)
  assert '..' not in r.parts
  return Path(r)
 def space(self):
  st=(c.c_uint64*64)()
  client().call('statvfs64',path(self.rel()),c.byref(st))
  return st[1]*st[4]
 def stat(self,**kw):
  s=client().stat(self.rel())
  if s is None:raise FileNotFoundError(str(self))
  return SimpleNamespace(st_mode=s[2],st_size=s[7])
 def exists(self,**kw):return client().stat(self.rel()) is not None
 def is_file(self,**kw):
  s=client().stat(self.rel());return bool(s and stat.S_ISREG(s[2]))
 def is_dir(self,**kw):
  s=client().stat(self.rel());return bool(s and stat.S_ISDIR(s[2]))
 def is_symlink(self):return stat.S_ISLNK(self.stat().st_mode)
 def read_bytes(self):return b''.join(client().read(self.rel()))
 def read_text(self,encoding='utf-8',**kw):return self.read_bytes().decode(encoding or 'utf-8')
 def open(self,mode='r',**kw):
  assert mode in ['r','rb']
  return io.BytesIO(self.read_bytes()) if mode=='rb' else io.StringIO(self.read_text(**kw))
 def iterdir(self):
  s=client();h=c.c_void_p()
  s.call('opendir',path(self.rel()),c.byref(h))
  names=[]
  try:
   while True:
    f=lib.nfs_readdir(s.ctx,h)
    if not f:break
    name=f.contents.name.decode()
    if name in ['.','..']:continue
    assert '/' not in name and name
    names.append(name)
  finally:lib.nfs_closedir(s.ctx,h)
  return iter([self/name for name in names])
 def rglob(self,pattern):
  assert pattern=='*'
  for f in self.iterdir():
   yield f
   if f.is_dir():yield from f.rglob('*')
M=Network(Path.home()/'MQ/VDGS/ZHEC')
