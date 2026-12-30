"""Bundle verified code and tables, excluding videos, input data and communication logs."""

import argparse
import hashlib
import json
from zipfile import ZIP_DEFLATED, ZipFile

from algorithm.runtime.calibrate import RUNTIME_FILES, fingerprint
from management.manual_presets import AIRPORTS
from tests.paths import OUTPUT_DIR, PROJECT_DIR

SOURCES = [
    "algorithm/__init__.py",
    "algorithm/__main__.py",
    "algorithm/common.py",
    "algorithm/contract.py",
    "algorithm/redis_output.py",
    "algorithm/upgrade.py",
    "algorithm/redis-interface.md",
    "algorithm/automatic.py",
    "algorithm/manual.py",
    "algorithm/result.py",
    "algorithm/ground.py",
    "algorithm/lidar.py",
    "algorithm/pose.py",
    "tests/validation/__init__.py",
    "tests/validation/__main__.py",
    "tests/validation/check.py",
    "tests/validation/inspect_run.py",
    "tests/validation/review.py",
    "tests/validation/field_video.py",
    "management/__init__.py",
    "management/__main__.py",
    "management/frame.py",
    "management/stand_catalog.py",
    "management/manual_presets.py",
    "management/manual/annotate.html.in",
    "management/manual/annotate.js",
    "management/manual/editor.html.in",
    "management/manual/editor.js",
    "management/manual/project.js",
    "management/manual/style.css",
    "management/manual/media.js",
    "management/manual/shared.js",
    "management/manual/stand_library.html.in",
    "algorithm/README.md",
    "management/README.md",
    "tests/validation/README.md",
    "output/README.md",
]
FIELD_FILES = [
    *SOURCES,
    "tests/field/README.md",
    "tests/field/__init__.py",
    "tests/field/calibrate.py",
    "tests/field/frame.py",
    "tests/field/ground.py",
    "tests/field/lidar.py",
    "tests/field/pose.py",
    "tests/field/review.py",
    "algorithm/ot128/angles.csv",
    "algorithm/ot128/firetimes.csv",
    "algorithm/ot128/LICENSE.txt",
    "algorithm/cameras/__init__.py",
    "algorithm/cameras/README.md",
    "algorithm/cameras/short_4096x3000.json",
    "algorithm/cameras/undistort.py",
    "tests/field_video.py",
    "tests/test_camera_profile.py",
    "tests/test_field.py",
    "tests/test_modules.py",
    "tests/test_redis_output.py",
    "tests/test_stand_line.py",
    "tests/test_stand_catalog.py",
]

# Ship only the runtime and offline verification files, never notification scripts.
code = [
    *FIELD_FILES,
    "README.md",
    "requirements-lock.txt",
    "requirements.txt",
    *("algorithm/runtime/" + name for name in RUNTIME_FILES),
    "management/manual/manual-example.png",
    "management/airports/index.html",
    *(
        f"management/airports/{airport}/Reg/StandLibrary/{filename}"
        for airport in AIRPORTS
        for filename in (
            "stand_library.json",
            "stand_library.html",
            "editor.html",
            "annotate.html",
            "presets.js",
            "README.md",
            "CREDITS.txt",
        )
    ),
    "management/build_library.py",
    "management/build_scene_library.py",
    "management/paths.py",
    "management/extract_markings.py",
    "management/stand_views.py",
    "management/render_stand_views.py",
    "management/check_stand_views.py",
    "tests/validation/evaluate.py",
    "tests/validation/validate.py",
    "tests/validation/proof.py",
    "tests/validation/paths.py",
    "tests/README.md",
    "tests/lint-baseline.md",
    "tests/manual_presets.py",
    "tests/manual_browser.py",
    "tests/test_manual.py",
    "tests/test_review.py",
    "tests/__init__.py",
    "tests/paths.py",
    "tests/fleet30_stands.json",
    "tests/build_library.py",
    "tests/build_scene_library.py",
    "tests/extract_markings.py",
    "tests/stand_views.py",
    "tests/render_stand_views.py",
    "tests/check_stand_views.py",
    "tests/test_stand_library.py",
    "tests/test_calibration.py",
    "tests/test_deployment.py",
    "tests/limits.json",
    "tests/evaluate.py",
    "tests/decode.cpp",
    "tests/build.sh",
    "tests/decode.sh",
    "tests/validate.py",
    "tests/stability.py",
    "tests/proof.py",
    "tests/run_case.py",
    "tests/replay.py",
    "tests/aggregate.py",
    "tests/report.py",
    "tests/design.py",
    "tests/trace_methods.py",
    "tests/package.py",
]
case_files = [
    "extrinsics.json",
    "review.png",
    "frame.png",
    "validation.json",
    "repeatability.json",
    "pose_check.json",
    "stop_lines.csv",
    "sweeps.csv",
    "aircraft_controls.csv",
    "proof.json",
]
tables = [
    "summary.json",
    "Fleet30.csv",
    "Fleet30.json",
    "Stops.csv",
    "Fleet30-report.pdf",
    "Fleet30-report.html",
    "replay.json",
    "method_trace.json",
    "Fleet30-design.pdf",
    "Fleet30-design.html",
]


def release():
    d = OUTPUT_DIR / "dist"
    d.mkdir(parents=True, exist_ok=True)
    summary = json.loads((OUTPUT_DIR / "results/summary.json").read_text())
    if not (
        summary["verified_replay"]
        and summary["scenes"] == 30
        and summary["algorithm_sha256"] == fingerprint()
    ):
        raise RuntimeError("Not a full release")
    path = d / "Fleet30-calibration.zip"
    files = (
        list(code)
        + ["output/results/" + n for n in tables]
        + [f"output/results/{i:02d}/" + n for i in range(1, 31) for n in case_files]
    )
    assert len(files) == len(set(files))
    with ZipFile(path, "w", compression=ZIP_DEFLATED, compresslevel=7) as zf:
        sums = []
        for name in files:
            contents = (PROJECT_DIR / name).read_bytes()
            assert contents
            sums.append(hashlib.sha256(contents).hexdigest() + "  " + name)
            zf.writestr("calibration/" + name, contents)
        zf.writestr("calibration/SHA256SUMS", "\n".join(sums) + "\n")
    with ZipFile(path, "r") as zf:
        assert zf.testzip() is None
        print(
            len(zf.namelist()),
            path.stat().st_size,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )


def field_package():
    """Portable source bundle only. No Fleet30 validation or field data."""
    names = [
        *FIELD_FILES,
        "tests/__init__.py",
        "requirements-lock.txt",
        "management/airports/index.html",
        *("algorithm/runtime/" + name for name in RUNTIME_FILES),
        *(
            f"management/airports/{airport}/Reg/StandLibrary/{name}"
            for airport in AIRPORTS
            for name in (
                "presets.js",
                "annotate.html",
                "editor.html",
                "stand_library.html",
                "stand_library.json",
                "CREDITS.txt",
                "README.md",
            )
        ),
    ]
    path = OUTPUT_DIR / "dist" / "VDGS-field-calibration.zip"
    if len(names) != len(set(names)):
        raise ValueError("Duplicate source in archive")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".zip.tmp")
    with ZipFile(tmp, "w", compression=ZIP_DEFLATED, compresslevel=7) as zf:
        sums = []
        for name in names:
            data = (PROJECT_DIR / name).read_bytes()
            sums.append(hashlib.sha256(data).hexdigest() + "  " + name)
            zf.writestr("Calibration/" + name, data)
        zf.writestr("Calibration/SHA256SUMS", "\n".join(sums) + "\n")
    with ZipFile(tmp) as zf:
        if zf.testzip() is not None:
            raise ValueError("Damaged field package")
    tmp.replace(path)
    print(path, hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--field", action="store_true")
    if parser.parse_args().field:
        field_package()
    else:
        release()
