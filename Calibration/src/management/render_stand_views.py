"""Blender background script for 854 x 480 PEK marking audits. No edits to source files."""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


def scene_for_audit(samples, gpu):
    original = bpy.context.scene
    scene = bpy.data.scenes.new("Apron review")
    bpy.context.window.scene = scene
    scene.world = bpy.data.worlds.new("Apron")
    scene.world.color = (0.17, 0.18, 0.19)
    # Copy only the apron layers, retaining the linked meshes and their real UVs.
    # Use unlit surface color so minor strokes remain legible without denoising.
    materials = {}
    for name in [f"GE{i:02}" for i in range(1, 8)] + ["Backdrop terrain"]:
        ob = original.objects[name].copy()
        scene.collection.objects.link(ob)
        for slot in ob.material_slots:
            src = slot.material
            if src not in materials:
                m = src.copy()
                m.cycles.emission_sampling = "NONE"
                materials[src] = m
                if m.use_nodes:
                    tree = m.node_tree
                    nodes = tree.nodes
                    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
                    out = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
                    base = bsdf.inputs["Base Color"]
                    shader = nodes.new("ShaderNodeEmission")
                    if base.is_linked:
                        tree.links.new(base.links[0].from_socket, shader.inputs[0])
                    else:
                        shader.inputs[0].default_value = base.default_value
                    alpha = bsdf.inputs["Alpha"]
                    if alpha.is_linked:
                        mix = nodes.new("ShaderNodeMixShader")
                        clear = nodes.new("ShaderNodeBsdfTransparent")
                        tree.links.new(alpha.links[0].from_socket, mix.inputs[0])
                        tree.links.new(clear.outputs[0], mix.inputs[1])
                        tree.links.new(shader.outputs[0], mix.inputs[2])
                        shader = mix
                    tree.links.new(shader.outputs[0], out.inputs[0])
            slot.link = "OBJECT"
            slot.material = materials[src]
    cam = bpy.data.objects.new("Oblique", bpy.data.cameras.new("Review"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type = "ORTHO"
    cam.data.clip_end = 800
    r = scene.render
    r.engine = "CYCLES"
    r.use_persistent_data = True
    scene.cycles.samples = samples
    scene.cycles.use_light_tree = False
    scene.cycles.max_bounces = 0
    scene.cycles.transparent_max_bounces = 20
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.filter_width = 1.15
    scene.view_settings.view_transform = "Standard"
    if gpu:
        p = bpy.context.preferences.addons["cycles"].preferences
        p.compute_device_type = gpu
        p.refresh_devices()
        for dev in p.devices:
            dev.use = dev.type == gpu
        if not any(d.use for d in p.devices):
            raise RuntimeError("Requested Cycles device unavailable")
        scene.cycles.device = "GPU"
    r.resolution_percentage = 100
    return scene


def shot(s, spec, w, h, tmp):
    cam = s.camera
    a, b = spec["right"]
    x, y = spec["center"]
    angle = math.radians(spec["down"])
    c, z = math.cos(angle), math.sin(angle)
    d = 80
    cam.matrix_world = Matrix(
        (
            (a, -b * z, b * c, x + d * b * c),
            (b, a * z, -a * c, y - d * a * c),
            (0, c, z, 0.08 + d * z),
            (0, 0, 0, 1),
        )
    )
    cam.data.ortho_scale = spec["meters"]
    r = s.render
    r.resolution_x, r.resolution_y = w, h
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_depth = "16"
    r.image_settings.exr_codec = "NONE"
    r.filepath = str(tmp)
    bpy.ops.render.render(write_still=True, scene=s.name)
    im = bpy.data.images.load(str(tmp), check_existing=False)
    try:
        pixels = np.empty((h, w, 4), dtype=np.float32)
        im.pixels.foreach_get(pixels.ravel())
        return pixels
    finally:
        bpy.data.images.remove(im)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--gates", nargs="+")
    p.add_argument("--gpu", choices=["CUDA", "OPTIX"])
    p.add_argument("--samples", type=int, default=16)
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    plan = json.loads(args.plan.read_text())
    folder = args.output.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    s = scene_for_audit(args.samples, args.gpu)
    composite = bpy.data.images.new(
        "Apron plates", width=854, height=480, alpha=True, float_buffer=True
    )
    frame = np.empty((480, 854, 4), dtype=np.float32)
    frame[:] = [0.008, 0.026, 0.045, 1.0]
    panels = [(0, 230, 854, 250), (0, 0, 530, 226), (534, 0, 320, 226)]
    for gate in args.gates or plan:
        dest = folder / (gate + ".png")
        if dest.exists():
            continue
        start = time.monotonic()
        for spec, (x, y, w, h) in zip(plan[gate]["cameras"], panels, strict=True):
            frame[y : y + h, x : x + w] = shot(s, spec, w, h, folder / ".frame.exr")
        composite.pixels.foreach_set(frame.ravel())
        s.render.image_settings.file_format = "PNG"
        s.render.image_settings.color_depth = "8"
        s.render.image_settings.color_mode = "RGB"
        s.render.image_settings.compression = 25
        temp = dest.with_suffix(".partial.png")
        composite.save_render(str(temp), scene=s)
        temp.replace(dest)
        print("STAND", gate, round(time.monotonic() - start, 3), flush=True)


main()
