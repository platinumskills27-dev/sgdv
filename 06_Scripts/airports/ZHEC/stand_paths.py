"""Local airport assets used by the ZHEC stand tools and plan preview."""

from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[3]
MODELS = WORKSPACE / "05_Models/ZHEC"
CALIBRATION = WORKSPACE / "Calibration/src"
STAND_DIR = CALIBRATION / "airports/ZHEC/Reg/StandLibrary"
STAND_LIBRARY = STAND_DIR / "stand_library.json"
