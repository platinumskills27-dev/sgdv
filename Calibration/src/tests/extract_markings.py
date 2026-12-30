"""Legacy Blender entry. Keep running under the Blender interpreter."""

import runpy
from pathlib import Path

runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "management" / Path(__file__).name),
    run_name="__main__",
)
