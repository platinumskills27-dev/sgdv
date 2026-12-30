import ctypes as c
import hashlib
import os
import time
import uuid
from pathlib import Path

lib = c.CDLL("libnfs.so.14")
lib.nfs_init_context.restype = c.c_void_p
lib.nfs_get_error.restype = c.c_char_p
ROOT = Path("/VDGS")


def path(rel):
    assert rel and not Path(rel).is_absolute() and ".." not in Path(rel).parts
    return str(ROOT / rel).encode()


class Share:
    def __init__(self):
        self.ctx = c.c_void_p(lib.nfs_init_context())
        self.dirs = set()
        lib.nfs_set_version(self.ctx, 3)
        lib.nfs_set_timeout(self.ctx, 30000)
        self.call("mount", b"mq.internal", b"/volume1/MQ")

    def call(self, n, *args):
        r = getattr(lib, "nfs_" + n)(self.ctx, *args)
        if r < 0:
            raise OSError(
                -r, n + ": " + lib.nfs_get_error(self.ctx).decode(errors="replace")
            )
        return r

    def stat(self, r):
        st = (c.c_uint64 * 64)()
        try:
            self.call("lstat64", path(r), c.byref(st))
        except FileNotFoundError:
            return None
        return st

    def mkdirs(self, r):
        if str(r) == "." or r in self.dirs:
            return
        self.mkdirs(r.parent)
        try:
            self.call("mkdir", path(r))
        except FileExistsError:
            pass
        if (self.stat(r)[2] & 0o170000) != 0o040000:
            raise ValueError(r)
        self.dirs.add(r)

    def read(self, r):
        h = c.c_void_p()
        self.call("open", path(r), os.O_RDONLY, c.byref(h))
        b = c.create_string_buffer(1024 * 1024)
        try:
            while True:
                n = self.call("read", h, c.c_uint64(len(b)), b)
                if n == 0:
                    break
                yield b.raw[:n]
        finally:
            self.call("close", h)

    def sha(self, r):
        h = hashlib.sha256()
        for block in self.read(r):
            h.update(block)
        return h.hexdigest()

    def put(self, r, stream, want, replace=False):
        self.mkdirs(Path(r).parent)
        tmp = Path(r).with_name(".mq-" + uuid.uuid4().hex + ".part")
        h = c.c_void_p()
        self.call(
            "open2", path(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o664, c.byref(h)
        )
        try:
            hasher = hashlib.sha256()
            try:
                while data := stream.read(1024 * 1024):
                    hasher.update(data)
                    while data:
                        n = self.call("write", h, c.c_uint64(len(data)), data)
                        if n <= 0:
                            raise IOError("short write")
                        data = data[n:]
                self.call("fsync", h)
            finally:
                self.call("close", h)
            if hasher.hexdigest() != want:
                raise ValueError("source mismatch: " + str(r))
            if self.sha(tmp) != want:
                raise ValueError("readback mismatch: " + str(r))
            if replace:
                # NAS can delay metadata updates while serving the same file over NFSv4.
                for delay in (0, 1, 2, 4, 8, 16, 30, 60):
                    if delay:
                        time.sleep(delay)
                    try:
                        self.call("rename", path(tmp), path(r))
                        return
                    except BlockingIOError as e:
                        if "NFS3ERR_JUKEBOX" not in str(e) or delay == 60:
                            raise
            try:
                self.call("link", path(tmp), path(r))
            except FileExistsError:
                if self.sha(r) != want:
                    raise ValueError("conflict: " + str(r))
        finally:
            if not replace or self.stat(tmp) != None:
                self.call("unlink", path(tmp))

    def close(self):
        lib.nfs_destroy_context(self.ctx)
