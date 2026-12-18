"""check_case_rig.py: fingerprint every part of a scene, to prove the case rig changes nothing unless asked.

    python tools/case_rig/check_case_rig.py BLEND OUT.json [--scene GripV] [--variant GripV] [--style xbox]
                                            [--use-rig on|off] [--pose test]

Writes {object: {verts, faces, hash of the rounded vertex positions, bbox}} for every mesh object the
scene shows (rig objects left out). Compare two runs with --compare A.json B.json.
--pose test moves a few handles (palm swell, ring fin, R2 top, stoppers) so the rig-on case can be checked too.
"""
import argparse
import hashlib
import json
import sys

TEST_POSE = {"palm swell": (3.0, 0.0, 0.0), "fin ring handle": (0.0, 3.0, 0.0), "R2 button top": (0.0, 2.0, 0.0),
             "R4 button top": (1.0, 0.0, 1.0), "StickR top": (0.0, 1.5, 0.0), "R1 button X": (1.0, 0.0, 0.0),
             "R1 button height": (0.0, 0.0, 1.0), "case width": (-2.0, 0.0, 0.0),
             "R2 stopper": (2.0, 0.0, 0.0), "R4 stopper": (-2.0, 0.0, 0.0),
             "R4 arch": (0.0, 8.0, 0.0)}   # bones a rig doesn't have are skipped
TEST_EDIT = (("R2 parameters", "trigger parameters", "trigger length", 2.0),
             ("R4 parameters", "trigger parameters", "top bevel", 0.3),
             ("stick R parameters", "basic stick parameters", "stick height", 1.0),
             ("stick L parameters", "advanced stick parameters", "hole radius", 0.5),
             ("lever R1L1", "R1L1 lever parameters", "button front shift X", 1.0))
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


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    if argv and argv[0] == "--compare":
        sys.exit(0 if compare(argv[1], argv[2]) else 1)
    ap = argparse.ArgumentParser()
    ap.add_argument("blend")
    ap.add_argument("out")
    ap.add_argument("--scene", default="GripV")
    ap.add_argument("--variant", default="GripV")
    ap.add_argument("--style", default=None, help="GripX style (dualsense / xbox)")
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
    if a.style:
        gp.inputs["style"].default_value = a.style
    if a.use_rig is not None:
        gp.inputs["use rig"].default_value = a.use_rig == "on"
    if a.edit == "manual":
        for grp, tree, sock, delta in TEST_EDIT:
            for n in bpy.data.node_groups[f"{a.variant} {grp}"].nodes:
                if getattr(n, "node_tree", None) is not None and n.node_tree.name == tree and " (rig" not in n.name:
                    n.inputs[sock].default_value += delta
    if a.pose == "test":
        rig = bpy.data.objects["case rig" if a.variant == "GripV" else f"case rig X {a.style or 'dualsense'}"]
        for b, loc in TEST_POSE.items():
            if b in rig.pose.bones:
                rig.pose.bones[b].location = loc
        for b, sc_ in TEST_SCALE.items():
            if b in rig.pose.bones:
                rig.pose.bones[b].scale = sc_
    sc = bpy.data.scenes[a.scene]
    bpy.context.window.scene = sc
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    rig_coll = bpy.data.collections.get("case rig")
    skip = set(o.name for o in rig_coll.all_objects) if rig_coll else set()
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
