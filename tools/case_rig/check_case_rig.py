"""check_case_rig.py: fingerprint every part of a scene, to prove the case rig changes nothing unless asked.

    python tools/case_rig/check_case_rig.py BLEND OUT.json [--variant GripX] [--scene GripX]
                                            [--use-rig on|off] [--pose test] [--edit manual]

Writes {object: {verts, faces, hash of the rounded vertex positions, bbox}} for every mesh object the
scene shows (rig objects left out). Compare two runs with --compare A.json B.json.
--pose test moves a few handles of the variant's case rig and of the parts rig, so the rig-on case can be
checked too.
"""
import argparse
import hashlib
import json
import sys

# Each variant's layers, the ones on top first (the group "layers" in Grip.blend), and its case rig. GripS has no rig.
LAYERS = {"GripV": ("GripV",), "GripX": ("GripX", "GripV"), "GripD": ("GripD", "GripX", "GripV"),
          "GripS": ("GripS", "GripV")}
CASE_RIGS = {"GripV": "case rig", "GripX": "case rig X xbox", "GripD": "case rig X dualsense"}
PARTS_RIG = "parts rig"      # the handles of the sticks, triggers and bumpers, for every variant

TEST_POSE = {"palm swell": (3.0, 0.0, 0.0), "handle tip": (0.0, 2.0, 0.0), "fin ring handle": (0.0, 3.0, 0.0), "R2 button top": (0.0, 2.0, 0.0),
             "R4 button top": (1.0, 0.0, 1.0), "StickR top": (0.0, 1.5, 0.0), "R1 button X": (1.0, 0.0, 0.0),
             "R1 button height": (0.0, 0.0, 1.0), "case width": (-2.0, 0.0, 0.0),
             "R2 stopper": (2.0, 0.0, 0.0), "R4 stopper": (-2.0, 0.0, 0.0),
             "R4 arch": (0.0, 8.0, 0.0)}   # bones a rig doesn't have are skipped
TEST_EDIT = (("R2 parameters", "trigger length", 2.0), ("R4 parameters", "trigger top bevel", 0.3),
             ("stick R parameters", "stick heght", 1.0), ("stick L parameters", "hole radius", 0.5),
             ("R1L1 parameters", "button front shift X", 1.0))
TEST_SCALE = {"StickL hole radius": (1.2, 1.0, 1.2), "StickR top radius": (0.9, 1.0, 0.9)}


def compare(a, b):
    A, B = json.load(open(a)), json.load(open(b))
    same, diff = [], []
    for k in sorted(set(A) | set(B)):
        (same if A.get(k) == B.get(k) else diff).append(k)
    print(f"{len(same)} parts identical, {len(diff)} differ")
    for k in diff:
        print("  differs:", k, A.get(k, {}).get("verts"), "->", B.get(k, {}).get("verts"))
    return not diff


def edit_values(node_groups, variant):
    """Adds the TEST_EDIT amounts to the variant's values, in the topmost layer that sets each."""
    for part, name, delta in TEST_EDIT:
        for layer in LAYERS[variant]:
            group = node_groups.get(f"{layer} {part}")
            nodes = [n for n in group.nodes if n.bl_idname == "NodeCombineBundle" and name in n.inputs] if group else []
            for n in nodes:
                n.inputs[name].default_value += delta
            if nodes:
                break
        else:
            sys.exit(f"No layer of {variant} sets {part} / {name}")


def pose(objects, variant):
    """Moves the TEST_POSE and TEST_SCALE handles of the variant's case rig and the parts rig."""
    if variant not in CASE_RIGS:
        sys.exit(f"{variant} has no rig to pose")
    for rig in (objects[CASE_RIGS[variant]], objects[PARTS_RIG]):
        for values, attribute in ((TEST_POSE, "location"), (TEST_SCALE, "scale")):
            for bone in rig.pose.bones:
                if bone.name in values:
                    setattr(bone, attribute, values[bone.name])


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv and argv[0] == "--compare":
        sys.exit(0 if compare(argv[1], argv[2]) else 1)
    ap = argparse.ArgumentParser()
    ap.add_argument("blend")
    ap.add_argument("out")
    ap.add_argument("--variant", choices=LAYERS, default="GripV")
    ap.add_argument("--scene", default=None, help="default: the variant's")
    ap.add_argument("--use-rig", choices=("on", "off"), default=None)
    ap.add_argument("--pose", choices=("test",), default=None)
    ap.add_argument("--edit", choices=("manual",), default=None,
                    help="change a few values in the manual parameter groups first (rig on and off must then agree)")
    a = ap.parse_args(argv)
    import bpy
    import numpy as np
    bpy.ops.wm.open_mainfile(filepath=a.blend, load_ui=False)
    gp = bpy.data.node_groups["global"].nodes["global parameters"]
    gp.inputs["variant"].default_value = a.variant
    if a.use_rig is not None:
        gp.inputs["use rig"].default_value = a.use_rig == "on"
    if a.edit == "manual":
        edit_values(bpy.data.node_groups, a.variant)
    if a.pose == "test":
        pose(bpy.data.objects, a.variant)
    sc = bpy.data.scenes[a.scene or a.variant]
    bpy.context.window.scene = sc
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    rig_colls = [c for c in bpy.data.collections if c.name in (*CASE_RIGS.values(), PARTS_RIG)]
    skip = set(o.name for c in rig_colls for o in c.all_objects)
    out = {}
    for ob in sc.objects:
        if ob.type != "MESH" or ob.name in skip:
            continue
        lc_ok = ob.visible_get(view_layer=bpy.context.view_layer) or not ob.hide_viewport
        if not lc_ok:
            continue
        e = ob.evaluated_get(dg)
        try:
            me = e.to_mesh()
        except RuntimeError:
            continue
        V = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", V)
        nf = len(me.polygons)
        e.to_mesh_clear()
        V = V.reshape(-1, 3)
        out[ob.name] = {"verts": len(V), "faces": nf,
                        "hash": hashlib.md5(np.round(V.astype(np.float64), 4).tobytes()).hexdigest()[:16],
                        "bbox": [np.round(V.min(0), 3).tolist(), np.round(V.max(0), 3).tolist()] if len(V) else None}
    json.dump(out, open(a.out, "w"), indent=1)
    print("parts", len(out))


if __name__ == "__main__":
    main()
