"""update_width_weights.py: rewrite the 'rig_width' weights of both GripX rigs (DualSense, Xbox) with the
current weights() of build_case_rig_x.py, without rebuilding the rig. Uses the pivot and tip stored on each
armature (case_rig_info). Saves blender/Grip.blend with its UI kept.

  blender -b blender/Grip.blend --python tools/case_rig/update_width_weights.py
"""
import json
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_case_rig_x as X

D = bpy.data
if not D.filepath:
    sys.exit("open blender/Grip.blend first: blender -b blender/Grip.blend --python " + __file__)
for style, cfg in X.STYLES.items():
    rig, cage = D.objects[cfg["rig"]], D.objects[cfg["cage"]]
    info = json.loads(rig["case_rig_info"])
    P, T = np.array(info["pivot"]), np.array(info["tip"])
    co = X.cage_points(cage)
    _, ww, _, _ = X.weights(co, P, T)
    vg = cage.vertex_groups["rig_width"]
    vg.remove(list(range(len(co))))
    for i, w in enumerate(ww):
        if w > 0.0:
            vg.add([i], float(w), "REPLACE")
    cage.data.update()
    print("rig_width", style, "points", int((ww > 0).sum()), "max", round(float(ww.max()), 3), flush=True)
bpy.ops.wm.save_mainfile(filepath=D.filepath)
print("saved", D.filepath, flush=True)
