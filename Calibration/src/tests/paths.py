"""Repository-local defaults for the Fleet30 offline tools and tests."""

import os
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
PROJECT_DIR = TEST_DIR.parent
OUTPUT_DIR = PROJECT_DIR / "output"
RUNTIME_DIR = PROJECT_DIR / "algorithm/runtime"
# PEK-specific offline tools use the same layout as runtime without importing OpenCV.
STAND_LIBRARY = (
    PROJECT_DIR / "management/airports/ZBAA/Reg/StandLibrary/stand_library.json"
)
WORKSPACE = TEST_DIR.parent.parent
FLEET = WORKSPACE / "08_Exports" / "Fleet30"
VIDEO_FLEET = Path(os.environ.get("VDGS_VIDEO_FLEET") or FLEET).expanduser()
