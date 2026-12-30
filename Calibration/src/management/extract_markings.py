"""Run in Blender in background mode. Read only the physical marking and number meshes."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np

destination = Path(sys.argv[sys.argv.index("--") + 1])
destination.mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
for name in ("GE05", "GE06"):
    obj = scene.objects[name]
    mesh = obj.data
    if obj.modifiers or obj.hide_render or mesh.uv_layers.active.name != "WFSS":
        raise RuntimeError(f"Unexpected scene geometry at {name}")
    xyz = np.array([v.co[:] for v in mesh.vertices])
    m = np.array(obj.matrix_world)
    xyz = xyz @ m[:3, :3].T + m[:3, 3]
    triangles = np.array([t.vertices[:] for t in mesh.loop_triangles])
    loops = np.array([t.loops[:] for t in mesh.loop_triangles])
    uv = np.array([p.uv[:] for p in mesh.uv_layers.active.data])[loops]
    np.savez(destination / (name + ".npz"), v=xyz, f=triangles, uv=uv)
    texture = mesh.materials[0].name + ".PNG"
    packed = bpy.data.images[texture].packed_file
    (destination / texture).write_bytes(packed.data)
# Object names are a cross-check only. No plane position is used to identify a stand.
planes = {
    o.name: {"stand": o["stand"], "M": np.array(o.matrix_world).tolist()}
    for o in scene.objects
    if "bar" in o
}
(destination / "planes.json").write_text(json.dumps(planes))
print("Extracted GE05, GE06 and", len(planes), "cross-checks")
