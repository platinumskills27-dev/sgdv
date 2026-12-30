"""Decode the full recording and reject invalid streams before release."""

import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

p = Path(sys.argv[1])
v = cv.VideoCapture(str(p), cv.CAP_FFMPEG, [cv.CAP_PROP_N_THREADS, 3])
if not v.isOpened():
    raise ValueError("invalid mp4")
fps = v.get(cv.CAP_PROP_FPS)
count = int(v.get(cv.CAP_PROP_FRAME_COUNT))
codec = int(v.get(cv.CAP_PROP_FOURCC)).to_bytes(4, "little").decode()
if codec not in ("avc1", "h264") or abs(fps - 10) > 0.01 or not 1 <= count <= 901:
    raise ValueError((codec, count, fps))
s = []
for i in range(count):
    ok, f = v.read()
    if not ok or f.shape != (1080, 1920, 3):
        raise ValueError(f"bad frame {i}")
    if i % 10 == 0:
        s.append(cv.resize(f, (120, 68)))
    if i == int(count * 0.72):
        if not cv.imwrite(str(p.parent / "cover.jpg"), cv.resize(f, (960, 540))):
            raise IOError("cover")
if v.read()[0]:
    raise ValueError("extra frames")
v.release()
a = np.asarray(s, dtype=float)
if np.std(a) < 3 or len(s) > 2 and abs(a[-1] - a[0]).mean() < 0.05:
    raise ValueError("empty or frozen stream")
print(json.dumps(dict(frames=count, fps=fps, codec=codec, width=1920, height=1080)))
