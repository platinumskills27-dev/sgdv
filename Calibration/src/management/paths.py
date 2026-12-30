"""Local defaults for the optional Blender asset importers."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAND_LIBRARY = ROOT / "management/airports/ZBAA/Reg/StandLibrary/stand_library.json"
FLEET = ROOT.parent / "08_Exports/Fleet30"
