"""Runs inside Blender (blender.py starts it with --python): makes Cycles render on the device from
Pipe's Blender settings, with its tile size. It applies when a render starts, so it wins over the
.blend file and over what a script set before. Without a usable GPU, Cycles renders on the CPU."""

import os

import bpy

# Fastest first; the first one the PC has a GPU for is used.
GPU_TYPES = ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")
DEVICE = os.environ.get("PIPE_BLENDER_DEVICE", "file")
TILE = int(os.environ.get("PIPE_BLENDER_TILE") or 0)


def enable_gpu(with_cpu):
    """Turns on the PC's GPUs for Cycles, with the CPU too when asked. False when there are none."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in GPU_TYPES:
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue  # This Blender has no support for it.
        prefs.refresh_devices()
        devices = prefs.get_devices_for_type(kind)
        if any(d.type == kind for d in devices):
            for d in devices:
                d.use = d.type == kind or (with_cpu and d.type == "CPU")
            return True
    prefs.compute_device_type = "NONE"
    return False


@bpy.app.handlers.persistent
def apply(scene, *_):
    if scene.render.engine != "CYCLES":
        return
    if TILE:
        scene.cycles.use_auto_tile = True
        scene.cycles.tile_size = TILE
    if DEVICE == "file":
        return
    gpu = DEVICE != "cpu" and enable_gpu(DEVICE == "gpu+cpu")
    scene.cycles.device = "GPU" if gpu else "CPU"
    if DEVICE != "cpu" and not gpu:
        print("No GPU Cycles can use: rendering on the CPU.", flush=True)


bpy.app.handlers.render_init.append(apply)
