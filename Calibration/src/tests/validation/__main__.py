"""Check a calibration product or inspect one sealed run. Never modify the source."""

import argparse
import json
import sys
from pathlib import Path

import cv2 as cv
import numpy as np

from algorithm.common import digest
from algorithm.redis_output import load_result
from algorithm.result import UPGRADE_SCHEMA

from .check import check_product, read
from .inspect_run import add_links, inspect_run, write


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--run", type=Path, help="One result directory containing run.json")
    g.add_argument(
        "--calibration", type=Path, help="Check one standalone calibration.json"
    )
    p.add_argument(
        "--output", required=True, type=Path, help="New verification directory"
    )
    p.add_argument(
        "--video",
        type=Path,
        help="Original synchronized RGB to render a full field replay",
    )
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument(
        "--font",
        type=Path,
        default=Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    )
    args = p.parse_args(argv)
    out = args.output
    if out.exists() or (args.run and out.resolve().is_relative_to(args.run.resolve())):
        p.error("Choose a new output directory outside the input run")
    if args.calibration and args.video:
        p.error("--video requires --run with all synchronized point clouds")
    if (
        args.calibration
        and (args.calibration.parent / "run.json").exists()
        and out.resolve().is_relative_to(args.calibration.parent.resolve())
    ):
        p.error("Choose an output outside the source run")
    out.mkdir(parents=True)
    try:
        upgraded = args.run and read(args.run / "run.json")["schema"] == UPGRADE_SCHEMA
        if args.calibration or upgraded:
            if upgraded:
                if args.video:
                    raise ValueError(
                        "Video verification requires the original full run"
                    )
                _, payload, checksum = load_result(args.run)
                data = json.loads(payload)
            else:
                data = read(args.calibration)
                checksum = digest(args.calibration)
            report = {
                "schema": "vdgs.validation.v1",
                "status": "consistent",
                "scope": "upgraded_product" if upgraded else "product_only",
                "approved": False,
                "independent_ground_truth_verified": False,
                "calibration_sha256": checksum,
                "checks": check_product(data),
            }
        else:
            report = inspect_run(args.run, out)
            if args.video:
                from .field_video import render

                args.output = out / "review.mp4"
                render(args, detail_folder=out)
        code = 3 if report["status"] == "match_failed" else 0
        write(out / "validation.json", report)
        if args.run and not upgraded:
            add_links(out, args.video)
        print(report["status"], out)
        return code
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        RuntimeError,
        OSError,
        cv.error,
        np.linalg.LinAlgError,
        OverflowError,
    ) as exc:
        write(
            out / "validation.json",
            {"status": "error", "approved": False, "error": str(exc)},
        )
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
