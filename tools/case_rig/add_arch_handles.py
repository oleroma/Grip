"""add_arch_handles.py: an 'arch' handle for every rigged trigger, in place of the 'arch radius' custom property.

Olex, 2026-12-18: "we want to have handle to control arch of the trigger". Until now the arch radius was a custom
property of the 'R2/R4 button top' handle (sidebar > Bone), not something to grab in the viewport.

What it adds, per rig (GripV 'case rig', GripX 'case rig X dualsense' / 'case rig X xbox') and trigger (R2, R4):

  * bone '<R2|R4> arch', a child of '<R2|R4> button top' with the same rest frame (so it moves and turns with
    the press face). Its shape is the trigger's arch: the arc round the arch axis through the press face centre
    (radius rho), drawn about 35 mm each way. S scales it about the press face, so the drawn arc keeps passing
    through the face and its radius becomes rho x s: that is the arch you get, because
        arch radius = manual trigger radius + rho * (s - 1)
    (the solve keeps the press face where the 'button top' handle puts it). The solve also keeps the switch contact,
    so the arch axis swings round the press face as the radius changes: a driver turns the drawn arc the same way
    (custom shape rotation about the arch axis, closed-form circle intersection). Location and rotation are locked;
    Alt+S puts it back. Range = the old property's range (R2 15 .. 80 mm, R4 40 .. 200 / GripX 15 .. 200 mm),
    as a Limit Scale constraint and clamped in the driver.
  * the 'move<style>: arch radius' drivers in the '(rig)' groups read the new bone's scale instead of the
    property; the property is removed from the 'button top' bones and from the rig's rest pose.
  * a value label 'arch radius <R> mm' that follows the handle (in the rig's 'handle labels' collection).

Run on Grip main's Grip.blend (after add_stopper_handles.py):

    python tools/case_rig/add_arch_handles.py [--blend blender/Grip.blend]
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import addon_utils  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import build_case_rig as bcr  # noqa: E402
import build_case_rig_parts as parts  # noqa: E402
import add_stopper_handles as stop  # noqa: E402
import trigger_model as tm  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
PROP = "arch radius"
ARC_HALF_MM = 35.0          # arc drawn this far each way from the press face (at most 120 degrees)
# rig: (variant, style tag in the (rig) group, style, labels collection, {part: (min, max) arch radius})
RIGS = {"case rig": ("GripV", "", None, "handle labels", {"R2": (15.0, 80.0), "R4": (40.0, 200.0)}),
        "case rig X dualsense": ("GripX", " dualsense", "dualsense", "handle labels (dualsense)",
                                 {"R2": (15.0, 80.0), "R4": (15.0, 200.0)}),
        "case rig X xbox": ("GripX", " xbox", "xbox", "handle labels (xbox)",
                            {"R2": (15.0, 80.0), "R4": (15.0, 200.0)})}
TRIGGERS = ("R2", "R4")


def arch_frame(man, smd, top):
    """Arch axis point C, axis direction a (world), and rho = distance of the press face centre from the axis."""
    v, p, base, axis, _ = stop.trigger_frame(man, smd)
    rz = np.array(Matrix.Rotation(p["rot"], 3, "Z"))
    C = Vector((base + rz @ axis).tolist())
    a = Vector((rz @ np.array([1.0, 0.0, 0.0])).tolist())
    d = top - C
    radial = d - a * d.dot(a)
    f = dict(C=C + a * d.dot(a), a=a, rho=radial.length, out=radial.normalized(), R0=float(p["R"]),
             width=float(v["width"]))
    # The solve keeps the press face and the switch contact: the new axis is R' from the contact point P and
    # R' - h/2 from the (bevel-corrected) top Tc, so it swings round the top as R changes. In the arch plane:
    #   cos(beta) = (rc^2 + D^2 - R'^2) / (2 rc D),  rc = R' - h/2,  D = |Tc - P|
    # (beta = angle at Tc between P and the axis); the arc turns by beta(R') - beta(R0) about the face.
    q = dict(p, o=float(v["tip angle offset"]), sh=float(v["tip shear"]))
    _, n0, _ = tm.forward(q, smd)
    P = base + rz @ np.array([p["xoff"], -p["bro"], 0.0])
    Tc = np.array(top) - p["tb"] * np.asarray(n0)
    an = np.array(a)
    dv = Tc - P
    D = float(np.linalg.norm(dv - an * dv.dot(an)))
    h = float(p["h"])
    f.update(D=D, h=h, beta0=beta(f["R0"], D, h))
    # sign: which way the axis really turns (trigger_model's solve, a little bigger arch), about +a
    sol = tm.inverse(np.array(top), f["R0"] + 2.0, smd, q)
    C1 = base + np.array(Matrix.Rotation(sol["rot"], 3, "Z")) @ np.array(
        [p["xoff"], math.sqrt((f["R0"] + 2.0) ** 2 - sol["z"] ** 2) - p["bro"], sol["z"]])
    v0, v1 = np.array(C) - np.array(top), C1 - np.array(top)
    turn = math.atan2(float(np.cross(v0, v1) @ an), float(v0 @ v1))
    f["sign"] = 1.0 if turn * (beta(f["R0"] + 2.0, D, h) - f["beta0"]) > 0 else -1.0
    return f


def beta(R, D, h):
    rc = R - h / 2
    return math.acos(max(-1.0, min(1.0, (rc * rc + D * D - R * R) / (2 * rc * D))))


def arc_widget(name, rest, f, coll):
    """The arc (bone space of the rest frame): centre C, radius rho, in the plane through the face centre."""
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old)
    rho, out, a = f["rho"], f["out"], f["a"]
    across = a.cross(out)
    half = min(ARC_HALF_MM / rho, math.radians(120.0))
    n = 48
    inv = rest.inverted()
    pts = []
    for k in range(n + 1):
        t = -half + 2 * half * k / n
        w = f["C"] + rho * (math.cos(t) * out + math.sin(t) * across)
        pts.append(tuple(inv @ w))
    edges = [(k, k + 1) for k in range(n)]
    return bcr.widget(name, [(pts, edges)], coll)


def add_bone(rig, part, f, rng, widget_coll):
    name = f"{part} arch"
    top = f"{part} button top"
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    if name in eb:
        eb.remove(eb[name])
    b = eb.new(name)
    b.head = eb[top].head
    b.tail = b.head + 6.0 * f["out"]                      # bone Y: out of the arch, bone Z: the arch axis
    b.align_roll(f["a"])
    b.parent = eb[top]
    b.use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    pb = rig.pose.bones[name]
    rest = rig.matrix_world @ pb.bone.matrix_local
    pb.custom_shape = arc_widget(f"WGT {rig.name}: {name}", rest, f, widget_coll)
    pb.use_custom_shape_bone_size = False
    pb.custom_shape_wire_width = 2.5
    assert (pb.bone.matrix_local.to_3x3().col[2] - f["a"]).length < 1e-4
    pb.rotation_mode = "XYZ"
    pb.lock_location = pb.lock_rotation = (True, True, True)
    pb.lock_scale = (False, False, False)
    s_lo, s_hi = scale_range(f, rng)
    c = pb.constraints.new("LIMIT_SCALE")
    c.name = "stay in range"
    for ax in "xyz":
        setattr(c, f"use_min_{ax}", True)
        setattr(c, f"use_max_{ax}", True)
        setattr(c, f"min_{ax}", s_lo)
        setattr(c, f"max_{ax}", s_hi)
    c.owner_space = "LOCAL"
    c.use_transform_limit = True
    pb["ui"] = json.dumps({"scale": "arch radius (S)"})
    swing_driver(rig, pb, f, rng)
    return pb


def swing_expr(f, rng):
    """beta(R') - beta(R0) with R' = R0 + rho (x - 1), x = the clamped scale; written as
    acos((n0 - n1 x) / (d0 + d1 x)) (cos beta = (c^2 + D^2 - 2 c R') / (2 D (R' - c)), c = h / 2)."""
    lo, hi = scale_range(f, rng)
    k = lambda v: format(v, ".9g")  # noqa: E731
    c, D, A, B = f["h"] / 2, f["D"], f["R0"] - f["rho"], f["rho"]
    n0, n1 = c * c + D * D - 2 * c * A, 2 * c * B
    d0, d1 = 2 * D * (A - c), 2 * D * B
    x = f"min(max(s,{k(lo)}),{k(hi)})"
    e = f"{k(f['sign'])}*(acos(({k(n0)}-{k(n1)}*{x})/({k(d0)}+{k(d1)}*{x}))-{k(f['beta0'])})"
    assert len(e) < 256, (len(e), e)
    return e


def swing_driver(rig, pb, f, rng):
    """The drawn arc turns about the press face (bone Z = arch axis) the way the real arch axis swings."""
    pb.custom_shape_rotation_euler = (0.0, 0.0, 0.0)

    def tgt(t):
        t.id, t.data_path = rig, f'pose.bones["{pb.name}"].scale[0]'
    d = bcr._driver(pb, "custom_shape_rotation_euler", 2, swing_expr(f, rng), [("s", "SINGLE_PROP", tgt)])
    assert d.is_simple_expression, d.expression


def scale_range(f, rng):
    return 1.0 + (rng[0] - f["R0"]) / f["rho"], 1.0 + (rng[1] - f["R0"]) / f["rho"]


def move_expr(f, rng):
    lo, hi = scale_range(f, rng)
    return f"{f['rho']!r} * (min(max(s, {lo!r}), {hi!r}) - 1)"


def rewire(rig, part, bone, f, rng):
    """Every driver that read the 'arch radius' property of this rig's button top now reads the arch bone."""
    path = f'pose.bones["{part} button top"]["{PROP}"]'
    done = []
    for ng in bpy.data.node_groups:
        if not ng.animation_data:
            continue
        for fc in list(ng.animation_data.drivers):
            d = fc.driver
            hit = [v for v in d.variables for t in v.targets if t.id == rig and t.data_path == path]
            if not hit:
                continue
            if not fc.data_path.startswith('nodes["move') or not fc.data_path.endswith(f': {PROP}"].outputs[0].default_value'):
                raise RuntimeError(f"unexpected driver on the arch radius property: {ng.name} {fc.data_path}")
            for v in list(d.variables):
                d.variables.remove(v)
            v = d.variables.new()
            v.name, v.type = "s", "SINGLE_PROP"
            v.targets[0].id = rig
            v.targets[0].data_path = f'pose.bones["{bone}"].scale[0]'
            d.expression = move_expr(f, rng)
            assert d.is_simple_expression, d.expression
            done.append(f"{ng.name} > {fc.data_path.split(chr(34))[1]}")
    if not done:
        raise RuntimeError(f"{rig.name}: nothing read {path}")
    return done


def drop_property(rig, part):
    pb = rig.pose.bones[f"{part} button top"]
    if PROP in pb:
        del pb[PROP]
    P = json.loads(rig.get("rest_pose", "{}"))
    P.get(pb.name, {}).pop(PROP, None)
    P[f"{part} arch"] = {"loc": [0.0, 0.0, 0.0], "rot": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}
    rig["rest_pose"] = json.dumps(P)


def label(rig, bone, coll, man, f, rng):
    name = f"{rig.name}: {bone} label"
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old)
    if name in bpy.data.node_groups:
        bpy.data.node_groups.remove(bpy.data.node_groups[name])
    ng = parts._label_group(name, PROP, "mm")
    grp = man.id_data

    def tgt_s(t):
        t.id, t.data_path = rig, f'pose.bones["{bone}"].scale[0]'

    def tgt_m(t):
        t.id_type = "NODETREE"
        t.id = grp
        t.data_path = f'nodes["{man.name}"].inputs["trigger radius"].default_value'
    d = bcr._driver(ng.nodes["value"].outputs[0], "default_value", None, f"m + {move_expr(f, rng)}",
                    [("s", "SINGLE_PROP", tgt_s), ("m", "SINGLE_PROP", tgt_m)])
    assert d.is_simple_expression, d.expression
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    coll.objects.link(ob)
    ob.modifiers.new("label", "NODES").node_group = ng
    rest = rig.matrix_world @ rig.pose.bones[bone].bone.matrix_local
    # in the plane of the arch, read from the outer side of the controller (+X), beside the press face
    n, out = f["a"].copy(), f["out"]
    if n.x < 0:
        n = -n
    up = out if out.z >= 0 else -out                        # text along the arch, up = away from the arch axis
    x = up.cross(n)                                         # or towards it, whichever points up in the world
    frame = Matrix((x, up, n)).transposed().to_4x4()
    at = rest.to_translation() + n * (f["width"] / 2 + 1.0) + up * 3.0 - x * 8.0
    ob.matrix_world = Matrix.Translation(at) @ frame
    c = ob.constraints.new("CHILD_OF")
    c.name = "follow the handle"
    c.target, c.subtarget = rig, bone
    c.use_scale_x = c.use_scale_y = c.use_scale_z = False
    c.inverse_matrix = rest.inverted()
    ob.hide_select = True
    ob.hide_render = True
    ob.show_in_front = True
    rig.pose.bones[bone]["show"] = json.dumps([[grp.name, man.name, "trigger radius", "mm"]])


def bone_collection(rig, bone):
    arm = rig.data
    coll = arm.collections_all.get("buttons (drag these)") or arm.collections.new("buttons (drag these)")
    coll.assign(arm.bones[bone])
    arm.bones[bone].color.palette = "THEME05"


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=os.path.join(REPO, "blender", "Grip.blend"))
    a = ap.parse_args(argv)
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=os.path.join(REPO, "extensions"),
                  source="USER")
    for mod in ("combi_export", "blender_tracking", "grip_controls", "orca_3mf"):
        addon_utils.enable("bl_ext.grip_repo." + mod, default_set=True)
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    start = bpy.context.window.scene
    wcoll = bpy.data.collections[bcr.WGT_COLL]
    for rig_name, (variant, tag, style, coll_name, ranges) in RIGS.items():
        rig = bpy.data.objects[rig_name]
        bpy.context.window.scene = rig.users_scene[0]
        coll = bpy.data.collections[coll_name]
        for part in TRIGGERS:
            bone = f"{part} arch"
            man = stop.manual_node(variant, style, part)
            smd = stop.control_node(variant, tag, part).inputs["SMD button"].default_value
            top = rig.matrix_world @ rig.pose.bones[f"{part} button top"].bone.head_local
            f = arch_frame(man, tuple(smd.location), top)
            rng = ranges[part]
            add_bone(rig, part, f, rng, wcoll)
            done = rewire(rig, part, bone, f, rng)
            drop_property(rig, part)
            label(rig, bone, coll, man, f, rng)
            bone_collection(rig, bone)
            print(f"{rig_name} {bone}: R {f['R0']:g}, rho {f['rho']:.2f}, scale {scale_range(f, rng)}, drives {done}")
        rig.select_set(False)
    bpy.context.window.scene = start
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


if __name__ == "__main__":
    main()
