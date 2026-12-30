"""Extract a raw frame for annotate.html without any photometric or geometric changes."""

import argparse
from pathlib import Path

import cv2 as cv

from algorithm.cameras.undistort import load_frame
from algorithm.common import digest, require


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--frame-index", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    require(
        a.output.suffix.lower() == ".png" and not a.output.exists(),
        "Provide an unused PNG path",
    )
    raw = load_frame(a.video, a.frame_index)
    ok, encoded = cv.imencode(".png", raw)
    require(ok, "Failed to encode raw frame")
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("xb") as f:
        f.write(encoded)
    print(a.output, raw.shape[1], raw.shape[0], digest(a.output))


if __name__ == "__main__":
    main()
