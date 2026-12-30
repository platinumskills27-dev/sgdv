"""Rectify a local image or a selected video frame using an explicit camera profile."""

import argparse
import json
from pathlib import Path

import cv2 as cv
import numpy as np


class Rectifier:
    """Build one inverse pixel map per stream. Use on the original, uncropped frames."""

    def __init__(self, profile: Path, *, stream: str, size: tuple[int, int]):
        data = json.loads(Path(profile).read_text(encoding="utf-8"))
        if (
            data.get("schema") != "vdgs.camera.v1"
            or data.get("model") != "opencv_pinhole"
            or data.get("pixel_origin") != "center_of_top_left_pixel"
            or data.get("distortion_order") != ["k1", "k2", "p1", "p2", "k3"]
            or data.get("rectification") != "keep_K_and_size"
        ):
            raise ValueError("Unsupported camera profile or coefficient order")
        if data["stream"] != stream or data["image_size"] != list(size):
            raise ValueError(f"Profile does not match stream {stream} at {size}")
        self.size = size
        self.K = np.asarray(data["K"], dtype=np.float64)
        self.D = np.asarray(data["distortion"], dtype=np.float64)
        k = self.K
        if (
            k.shape != (3, 3)
            or self.D.shape != (5,)
            or not np.isfinite(k).all()
            or not np.isfinite(self.D).all()
            or not np.array_equal(k[2], [0, 0, 1])
            or k[0, 1] != 0
            or k[1, 0] != 0
            or min(k[0, 0], k[1, 1]) <= 0
            or not 0 <= k[0, 2] < size[0]
            or not 0 <= k[1, 2] < size[1]
        ):
            raise ValueError("Invalid camera matrix or distortion")
        # Keep the output K and pixel convention. No crop, scaling or half-pixel shift.
        self._maps = cv.initUndistortRectifyMap(k, self.D, None, k, size, cv.CV_16SC2)

    def frame(self, raw: np.ndarray) -> np.ndarray:
        if raw.shape[:2][::-1] != self.size:
            raise ValueError(f"Expected raw frame width and height {self.size}")
        return cv.remap(raw, *self._maps, interpolation=cv.INTER_LINEAR)

    def points(self, pixels: np.ndarray) -> np.ndarray:
        """Transform Nx2 original pixel centres, e.g. clicks on the raw frame."""
        xy = np.asarray(pixels, dtype=np.float64)
        if xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all():
            raise ValueError("Expected finite Nx2 pixel coordinates")
        if not len(xy):
            return xy.copy()
        return cv.undistortPoints(
            np.ascontiguousarray(xy[:, None, :]), self.K, self.D, P=self.K
        ).reshape(-1, 2)


def load_frame(source: Path, index: int | None):
    if not source.is_file():
        raise ValueError(f"Expected local file {source}")
    if index is None:
        raw = cv.imread(str(source), cv.IMREAD_COLOR | cv.IMREAD_IGNORE_ORIENTATION)
        if raw is None:
            raise ValueError("Cannot read image. For a video specify --frame INDEX")
        return raw
    if index < 0:
        raise ValueError("Frame index must be nonnegative")
    cap = cv.VideoCapture(str(source), cv.CAP_FFMPEG)
    try:
        cap.set(cv.CAP_PROP_ORIENTATION_AUTO, 0)
        if cap.isOpened() and cap.set(cv.CAP_PROP_POS_FRAMES, index):
            ok, raw = cap.read()
            if ok and int(cap.get(cv.CAP_PROP_POS_FRAMES)) == index + 1:
                return raw
        raise ValueError(f"Cannot decode frame {index}")
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--stream", required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--frame", type=int, help="Zero-based index for video input")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        folder = args.input.resolve().parent.name.lower()
        if folder in ("short", "long") and args.stream != folder:
            raise ValueError("Requested stream conflicts with input folder")
        if args.output.suffix.lower() != ".png" or args.output.exists():
            raise ValueError("Choose an unused PNG output path")
        raw = load_frame(args.input, args.frame)
        model = Rectifier(args.profile, stream=args.stream, size=raw.shape[:2][::-1])
        ok, png = cv.imencode(".png", model.frame(raw))
        if not ok:
            raise ValueError("Cannot encode result")
        args.output.parent.mkdir(exist_ok=True, parents=True)
        with args.output.open("xb") as target:
            target.write(png)
    except (KeyError, OSError, TypeError, ValueError, cv.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
