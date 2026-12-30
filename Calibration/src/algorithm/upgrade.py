"""Derive S-frame stop attributes from a sealed legacy product without re-solving."""

import argparse
import json
import sys
from pathlib import Path

import cv2 as cv

from . import result
from .common import digest, require
from .contract import check_product
from .redis_output import FIELD, load_result
from .runtime.calibrate import write_json


def upgrade(source, out):
    """Only the two sealed JSON files are needed. No live template or Redis access."""
    require(
        not out.resolve().is_relative_to(source.resolve()),
        "Choose a new directory outside the source run",
    )
    run_sha = digest(source / "run.json")
    _, payload, source_sha = load_result(source)
    require(digest(source / "run.json") == run_sha, "Source changed during upgrade")
    doc = json.loads(payload)
    previous = doc["stand_line"]
    require(
        set(previous) == {"template_stops", "observed_x_m"},
        "Expected a legacy stand_line with exactly two fields",
    )
    doc["stand_line"] = result.build_stand_line(
        doc["airport"],
        doc["stand"],
        doc["layout_id"],
        previous["template_stops"],
        previous["observed_x_m"],
        mode=doc["mode"],
    )
    check_product(doc)
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / FIELD, doc)
    run = {
        "schema": result.UPGRADE_SCHEMA,
        "source_schema": "vdgs.auto-run.v1"
        if doc["mode"] == "auto"
        else "vdgs.field-run.v1",
        "source_run_sha256": run_sha,
        "source_calibration_sha256": source_sha,
        "schema_version": doc["schema"],
        "stand_line_schema": result.LINE_SCHEMA,
        "result_writer_sha256": digest(result.__file__),
        "upgrade_sha256": digest(__file__),
        "calibration": FIELD,
        "calibration_sha256": digest(out / FIELD),
        **{
            k: doc[k]
            for k in (
                "airport",
                "stand",
                "mode",
                "layout_id",
                "algorithm_sha256",
                "approved",
                "status",
            )
        },
        "match_status": doc["match"]["status"],
        "match_scope": doc["match"]["scope"],
        "expected_count": doc["match"]["expected_count"],
        "observed_count": doc["match"]["observed_count"],
    }
    result.finish(out, run, 0)
    load_result(out)
    return run


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        run = upgrade(args.run, args.output)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
        RecursionError,
        cv.error,
    ) as exc:
        print(f"Unable to upgrade calibration: {exc}", file=sys.stderr)
        return 2
    print(run["calibration_sha256"], args.output / FIELD)
    return 0
