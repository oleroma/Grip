"""add_stopper_handles.py: a 'stopper length' handle for every rigged trigger, and one collection for the value
labels of each rig.

Stopper (Olex, 2026-12-18: "trigger stopper length to also have handle"). The stopper is the ridge on the inner
side of the trigger arch. It starts near the switch and ends 'stopper length' mm (arc length on the outer arch,
radius R) from the switch contact; 'trigger base' cuts the stopper body at that angle. In the trigger frame of
trigger_model.py the end sits at arc angle

    theta_end = (stopper length - tal) / R          (tal = (pi/2 - asin(shift z / R)) * R)

on the ridge top, radius r = R - height - stopper height. The handle sits there, as a two-sided arrow along the arch.

What it adds, per rig (GripV 'case rig', GripX 'case rig X dualsense' / 'case rig X xbox') and trigger (R2, R4):

  * bone '<R2|R4> stopper' (child of 'grip root') at the end of the stopper, local X along the arch. G along X
    moves the end of the stopper; the move d (mm, along the arch at the ridge) becomes
        stopper length = manual + R * atan(d / r)      (d clamped to the range)
    so the end of the stopper stays under the handle (its cut is radial). Range: stopper length from 2 mm of ridge (the
    ridge starts 2 .. 17 mm from the contact, measured per trigger) to +10 mm (and 4 mm short of the press face). Alt+G puts it back.
  * in '<Variant> <R2|R4> parameters (rig)': 'move<style>: stopper length' (driver), 'apply<style>: stopper
    length' (manual + move) and a Store Bundle Item 'rig value<style>: stopper length' at the end of that
    style's chain. 'use rig' off or the handle at rest: the manual value exactly.
  * a value label 'stopper <length> mm' that follows the handle.

The handle reads the trigger at rest. It does not follow the 'button top' handle (that one re-solves the trigger
round the switch); the stopper move is still applied to the moved trigger.

Labels (Olex: "can we make handle labels optional? ... just hide them in single collection"): every '... label'
object of a rig goes into one collection, 'handle labels' (GripV rig), 'handle labels (dualsense)', 'handle
labels (xbox)', inside the rig's collection. Hide that collection (eye) to hide all labels.

Run on Grip main's Grip.blend (after add_case_width.py):

    python tools/case_rig/add_stopper_handles.py [--blend blender/Grip.blend]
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
import trigger_model as tm  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
ITEM = "stopper length"
MIN_RIDGE = 2.0             # mm of ridge kept at least (the ridge starts 2 .. 17 mm from the contact, per trigger)
MAX_GROW = 10.0             # mm longer than the manual value at most ...
FACE_GAP = 4.0              # ... and this far short of the press face
# rig: (variant, style tag in the (rig) group, style for trigger_sources, labels collection)
RIGS = {"case rig": ("GripV", "", None, "handle labels"),
        "case rig X dualsense": ("GripX", " dualsense", "dualsense", "handle labels (dualsense)"),
        "case rig X xbox": ("GripX", " xbox", "xbox", "handle labels (xbox)")}
TRIGGERS = ("R2", "R4")


def manual_node(variant, style, part):
    """The 'trigger parameters' node of the manual group that this rig's trigger uses."""
    if style is None:
        return bpy.data.node_groups[f"{variant} {part} parameters"].nodes[bcr.MANUAL_NODE]
    import build_case_rig_x as bx
    name, _ = bx.trigger_sources(part, style)
    return bpy.data.node_groups[f"{variant} {part} parameters"].nodes[name]


def control_node(variant, tag, part):
    rg = bpy.data.node_groups[f"{variant} {part} parameters (rig)"]
    return rg.nodes[bcr.CONTROL_NODE + (" (xbox)" if tag == " xbox" else "")]


def trigger_frame(man, smd):
    v = {s.name: s.default_value for s in man.inputs if hasattr(s, "default_value") and not s.is_linked}
    p = dict(R=v["trigger radius"], z=v["shift z"], rot=v["button rotation"], L=v["trigger length"],
             tb=v["top bevel"], h=v["height"], bro=v["button radius offset"], ph=v["button pressed height"],
             xoff=v["x offset"], o=v["tip angle offset"], sh=v["tip shear"])
    R = p["R"]
    base = np.asarray(smd, float) - np.array([0.0, 0.0, tm.SMD_DROP + p["ph"]])
    axis = np.array([p["xoff"], math.sqrt(R * R - p["z"] ** 2) - p["bro"], p["z"]])
    tal = (math.pi / 2 - math.asin(p["z"] / R)) * R
    return v, p, base, axis, tal


def ridge_start(ob, man, smd):
    """Arc length (mm, outer arch) from the switch contact to where the stopper ridge starts, measured on the
    evaluated trigger (the start comes from the bar's own shape, not from a parameter)."""
    v, p, base, axis, tal = trigger_frame(man, smd)
    R = p["R"]
    r = R - p["h"] - float(v["stopper height"])
    dg = bpy.context.evaluated_depsgraph_get()
    e = ob.evaluated_get(dg)
    me = e.to_mesh()
    co = np.array([e.matrix_world @ w.co for w in me.vertices])
    e.to_mesh_clear()
    loc = (tm.rz(-p["rot"]) @ (co - base).T).T - axis
    rad = np.hypot(loc[:, 1], loc[:, 2])
    th = np.arctan2(loc[:, 1], -loc[:, 2])
    ridge = rad < r + 0.5
    if not ridge.any():
        raise RuntimeError(f"{ob.name}: no stopper ridge found")
    return float(R * th[ridge].min() + tal)


def stopper_frame(man, smd, start):
    """End of the stopper on the ridge top (world), the arch direction there (world, towards the press face),
    and R, r, the manual stopper length and its limits."""
    v, p, base, axis, tal = trigger_frame(man, smd)
    R, sl = p["R"], float(v[ITEM])
    r = R - p["h"] - float(v["stopper height"])
    th = (sl - tal) / R
    local = tm.rx(th) @ np.array([0.0, 0.0, -r])
    tang = tm.rx(th) @ np.array([0.0, 1.0, 0.0])
    at = base + tm.rz(p["rot"]) @ (axis + local)
    t = tm.rz(p["rot"]) @ tang
    radial = tm.rz(p["rot"]) @ (local / r)                  # from the axis out to the ridge
    hi = min(sl + MAX_GROW, p["L"] - p["tb"] - FACE_GAP)
    lo = min(start + MIN_RIDGE, sl)
    return dict(at=Vector(at.tolist()), t=Vector(t.tolist()), radial=Vector(radial.tolist()), R=R, r=r, sl=sl,
                width=float(v["width"]), lo=lo, hi=max(hi, sl), start=start)


def add_bone(rig, name, f, widget):
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    if name in eb:
        eb.remove(eb[name])
    b = eb.new(name)
    y = -f["radial"]                                        # bone Y: from the ridge towards the arch axis
    b.head, b.tail = f["at"], f["at"] + 6.0 * y
    b.align_roll(f["t"].cross(y))                           # bone X = along the arch (Y x Z = X)
    b.parent = eb["grip root"]
    b.use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    pb = rig.pose.bones[name]
    x_axis = pb.bone.matrix_local.to_3x3().col[0]
    assert x_axis.dot(f["t"]) > 0.999, (name, x_axis, f["t"])
    pb.rotation_mode = "XYZ"
    pb.custom_shape = widget
    pb.use_custom_shape_bone_size = False
    pb.custom_shape_wire_width = 2.5
    pb.lock_location = (False, True, True)
    pb.lock_rotation = pb.lock_scale = (True, True, True)
    # handle move d along the arch <-> stopper length change R atan(d / r)
    d_lo, d_hi = move_range(f)
    c = pb.constraints.new("LIMIT_LOCATION")
    c.name = "stay in range"
    for ax in "xyz":
        setattr(c, f"use_min_{ax}", True)
        setattr(c, f"use_max_{ax}", True)
        setattr(c, f"min_{ax}", d_lo if ax == "x" else 0.0)
        setattr(c, f"max_{ax}", d_hi if ax == "x" else 0.0)
    c.owner_space = "LOCAL"
    c.use_transform_limit = True
    pb["ui"] = json.dumps({"0": "stopper length (along the arch)"})
    return pb


def move_range(f):
    """The handle's range along the arch (mm), from the stopper length limits."""
    return (f["r"] * math.tan((f["lo"] - f["sl"]) / f["R"]), f["r"] * math.tan((f["hi"] - f["sl"]) / f["R"]))


def move_expr(f):
    """Handle move d -> change of stopper length. Clamped, so a value typed past the range does not break the
    trigger (the Limit Location constraint only limits G in the viewport, the driver reads the raw value)."""
    lo, hi = move_range(f)
    return f"{f['R']!r} * atan(min(max(d, {lo!r}), {hi!r}) / {f['r']!r})"


def wire_group(variant, tag, part, rig, bone, f):
    """manual 'stopper length' + move -> Store Bundle Item at the end of the style's chain."""
    rg = bpy.data.node_groups[f"{variant} {part} parameters (rig)"]
    N, L = rg.nodes, rg.links
    for n in (f"move{tag}: {ITEM}", f"apply{tag}: {ITEM}", f"rig value{tag}: {ITEM}"):
        if n in N:
            raise RuntimeError(f"{rg.name} already has '{n}'")
    sep = N["manual values"]
    if ITEM not in sep.outputs:
        sep.bundle_items.new("FLOAT", ITEM)
    # the last store of this style's chain and the socket it feeds
    last = N[f"rig value{tag}: tip shear"]
    users = [l.to_socket for l in last.outputs["Bundle"].links]
    y = last.location.y
    val = N.new("ShaderNodeValue")
    val.name = val.label = f"move{tag}: {ITEM}"
    val.location = (-350, y - 800)
    mth = N.new("ShaderNodeMath")
    mth.operation = "ADD"
    mth.name = mth.label = f"apply{tag}: {ITEM}"
    mth.location = (-100, y - 800)
    L.new(sep.outputs[ITEM], mth.inputs[0])
    L.new(val.outputs[0], mth.inputs[1])
    st = N.new("NodeStoreBundleItem")
    st.name = st.label = f"rig value{tag}: {ITEM}"
    st.socket_type = "FLOAT"
    st.inputs["Path"].default_value = ITEM
    st.location = (last.location.x + 200, y)
    L.new(last.outputs["Bundle"], st.inputs["Bundle"])
    L.new(mth.outputs[0], st.inputs["Item"])
    for s in users:
        L.new(st.outputs["Bundle"], s)

    def tgt(t):
        t.id, t.data_path = rig, f'pose.bones["{bone}"].location[0]'
    d = bcr._driver(val.outputs[0], "default_value", None, move_expr(f), [("d", "SINGLE_PROP", tgt)])
    assert d.is_simple_expression, d.expression
    return st


def label(rig, bone, coll, man, f):
    name = f"{rig.name}: {bone} label"
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old)
    if name in bpy.data.node_groups:
        bpy.data.node_groups.remove(bpy.data.node_groups[name])
    ng = parts._label_group(name, "stopper", "mm")
    grp = man.id_data

    def tgt_d(t):
        t.id, t.data_path = rig, f'pose.bones["{bone}"].location[0]'

    def tgt_m(t):
        t.id_type = "NODETREE"
        t.id = grp
        t.data_path = f'nodes["{man.name}"].inputs["{ITEM}"].default_value'
    d = bcr._driver(ng.nodes["value"].outputs[0], "default_value", None, f"m + {move_expr(f)}",
                    [("d", "SINGLE_PROP", tgt_d), ("m", "SINGLE_PROP", tgt_m)])
    assert d.is_simple_expression, d.expression
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    coll.objects.link(ob)
    ob.modifiers.new("label", "NODES").node_group = ng
    rest = rig.matrix_world @ rig.pose.bones[bone].bone.matrix_local
    # in the plane of the arch, read from the outer side of the controller (+X), beside the trigger's side face,
    # just inside the arch: text along the arch (bone X), up = towards the arch axis (bone Y)
    m = rest.to_3x3()
    x, y = m.col[0].normalized(), m.col[1].normalized()
    n = x.cross(y)
    if n.x < 0:                                             # facing out of the controller
        n, x = -n, -x
    frame = Matrix((x, y, n)).transposed().to_4x4()
    at = rest.to_translation() + n * (f["width"] / 2 + 1.0) + y * 1.5 - x * 6.0
    ob.matrix_world = Matrix.Translation(at) @ frame
    c = ob.constraints.new("CHILD_OF")
    c.name = "follow the handle"
    c.target, c.subtarget = rig, bone
    c.use_scale_x = c.use_scale_y = c.use_scale_z = False
    c.inverse_matrix = rest.inverted()
    ob.hide_select = True
    ob.hide_render = True
    ob.show_in_front = True
    pb = rig.pose.bones[bone]
    pb["show"] = json.dumps([[grp.name, man.name, ITEM, "mm"]])


def labels_collection(rig, name):
    """One collection per rig for all its value labels (hide it to hide them all)."""
    parent = rig.users_collection[0]
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        parent.children.link(coll)
    for ob in list(parent.objects):
        if ob.name.startswith(rig.name + ":") and ob.name.endswith(" label"):
            coll.objects.link(ob)
            parent.objects.unlink(ob)
    return coll


def bone_collection(rig, bone):
    arm = rig.data
    coll = arm.collections_all.get("buttons (drag these)")
    if coll is None:
        coll = arm.collections.new("buttons (drag these)")
    coll.assign(arm.bones[bone])
    arm.bones[bone].color.palette = "THEME05"


def add_rest(rig, bone):
    P = json.loads(rig.get("rest_pose", "{}"))
    P[bone] = {"loc": [0.0, 0.0, 0.0], "rot": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}
    rig["rest_pose"] = json.dumps(P)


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
    w = bpy.data.objects["WGT bumper X"]                     # two-sided arrow along bone X
    gp = bpy.data.node_groups["global"].nodes["global parameters"]
    keep = {k: gp.inputs[k].default_value for k in ("variant", "style", "use rig")}
    for rig_name, (variant, tag, style, coll_name) in RIGS.items():
        rig = bpy.data.objects[rig_name]
        bpy.context.window.scene = rig.users_scene[0]
        coll = labels_collection(rig, coll_name)
        gp.inputs["variant"].default_value = variant
        if style:
            gp.inputs["style"].default_value = style
        gp.inputs["use rig"].default_value = False
        bpy.context.view_layer.update()
        starts = {}
        for part in TRIGGERS:
            man = manual_node(variant, style, part)
            smd = control_node(variant, tag, part).inputs["SMD button"].default_value
            starts[part] = ridge_start(bpy.data.objects[part], man, tuple(smd.location))
        for part in TRIGGERS:
            bone = f"{part} stopper"
            man = manual_node(variant, style, part)
            smd = control_node(variant, tag, part).inputs["SMD button"].default_value
            f = stopper_frame(man, tuple(smd.location), starts[part])
            add_bone(rig, bone, f, w)
            wire_group(variant, tag, part, rig, bone, f)
            label(rig, bone, coll, man, f)
            bone_collection(rig, bone)
            add_rest(rig, bone)
            print(f"{rig_name} {bone}: at {tuple(round(x, 2) for x in f['at'])} on '{man.id_data.name}' > "
                  f"'{man.name}', stopper {f['sl']:g} mm ({f['lo']:.2f} .. {f['hi']:.2f}, ridge starts at "
                  f"{f['start']:.2f}), R {f['R']:g}, r {f['r']:g}")
        rig.select_set(False)
        print(rig_name, "labels in", coll.name, len(coll.objects))
    for k, val in keep.items():
        gp.inputs[k].default_value = val
    bpy.context.window.scene = start
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


if __name__ == "__main__":
    main()
