"""add_case_width.py: one 'case width' handle per case rig that makes the whole controller wider (or narrower)
evenly, shell only.

Olex's pictures (2026-12-18): two vertical lines through the controller, moved in to the crease beside the
battery section so the handles keep their shape: GripV X 21 .. 27, GripX X 24.6 .. 28.2 (after the battery
section's slope, so the slope keeps its shape too). The middle between the lines stays as it is, everything outside them moves straight out
sideways, and the shell stretches at the lines. The case top and bottom simply get wider (they are cut from
the basemesh), the handles move out whole.

Shell only (Olex): sticks, buttons, D-pad, bumpers and triggers stay where the board puts them. Only the
basemesh moves, so everything built from it (case top / bottom, fill, mock-up) follows.

What it adds, per rig (GripV 'case rig', GripX 'case rig X dualsense' / 'case rig X xbox'):

  * node group 'case width (<rig>)' as modifier 'case width' on the rig's basemesh, after 'case rig pins'
    and before MirrorX (so the pins never undo it). Every cage vertex moves out along X by
        side move x smoothstep(X from 'stretch at X' - 'stretch zone'/2 to 'stretch at X' + 'stretch zone'/2)
    The flat top only slides sideways, so it stays exactly flat; the mirror seam (X = 0) never moves.
    With 'use rig' off, or the handle at rest, the move is exactly 0 (parts byte-identical).
  * bone 'case width' (two-sided X arrow) on the outer edge of the flat top, right side: G along X =
    'side move' (each side moves that much; the controller gets twice that wider). Range -5 .. +15 mm.
    The left side mirrors. Value label 'wider by <2 x move> mm'.
  * the grip handles that sit on the moving part (palm swell, fins, stand, thenar; GripX handle tip /
    width / front) draw their shape shifted by the same move (custom shape offset driven by the handle),
    so they stay on the surface. Only the drawing moves: the bones themselves don't, so nothing deforms
    twice.

Run on Grip main's Grip.blend (case rig with live '(rig)' groups, PR 36):

    python tools/case_rig/add_case_width.py [--blend blender/Grip.blend]
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import addon_utils  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import build_case_rig as bcr  # noqa: E402
import build_case_rig_parts as parts  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
BONE = "case width"
MOD = "case width"
# The stretch band lies between two columns of cage vertices: the last one of the battery section (moves 0) and
# the first one of the handle (moves fully), so only the crease faces between them stretch.
RANGE = (-5.0, 15.0)         # side move limits (mm): shell only, so narrowing soon runs into the parts
# rig: (basemesh, stretch at X, stretch zone)
RIGS = {"case rig": ("basemesh GripV", 24.0, 6.0),                # X 21 .. 27: battery column 20.8, handle 27.0
        "case rig X dualsense": ("basemesh_D_style", 26.4, 3.6),  # X 24.6 .. 28.2: battery slope top 24.2, crease
        "case rig X xbox": ("basemesh_X_style", 26.4, 3.6)}       # end 28.5 (the slope itself never stretches)
# handles on the moving part whose drawing follows the move (bones a rig doesn't have are skipped)
FOLLOW = ("palm swell", "fin middle handle", "fin ring handle", "fin pinky handle", "stand handle",
          "thenar surface", "handle tip", "handle width", "handle front")


def smoothstep(x, at, zone):
    t = min(max((x - (at - zone / 2)) / zone, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def width_group(rig_name, at_x, zone_w):
    """'case width (<rig>)': offset X = use rig ? side move x smoothstep(X) : 0."""
    name = f"case width ({rig_name})"
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    L = ng.links
    gi = bcr._node(ng, "NodeGroupInput", (-1000, 200))
    go = bcr._node(ng, "NodeGroupOutput", (600, 200))
    pos = bcr._node(ng, "GeometryNodeInputPosition", (-1000, -50))
    sep = bcr._node(ng, "ShaderNodeSeparateXYZ", (-800, -50))
    L.new(pos.outputs[0], sep.inputs[0])
    at = bcr._node(ng, "ShaderNodeValue", (-1000, -250))
    at.name = at.label = "stretch at X"
    at.outputs[0].default_value = at_x
    zone = bcr._node(ng, "ShaderNodeValue", (-1000, -400))
    zone.name = zone.label = "stretch zone"
    zone.outputs[0].default_value = zone_w
    half = bcr._node(ng, "ShaderNodeMath", (-800, -400), operation="MULTIPLY")
    half.inputs[1].default_value = 0.5
    L.new(zone.outputs[0], half.inputs[0])
    lo = bcr._node(ng, "ShaderNodeMath", (-600, -250), operation="SUBTRACT")
    hi = bcr._node(ng, "ShaderNodeMath", (-600, -400), operation="ADD")
    for m in (lo, hi):
        L.new(at.outputs[0], m.inputs[0])
        L.new(half.outputs[0], m.inputs[1])
    ramp = bcr._node(ng, "ShaderNodeMapRange", (-400, -100), interpolation_type="SMOOTHSTEP", clamp=True)
    L.new(bcr._sock(sep.outputs, "X"), bcr._sock(ramp.inputs, "Value"))
    L.new(lo.outputs[0], bcr._sock(ramp.inputs, "From Min"))
    L.new(hi.outputs[0], bcr._sock(ramp.inputs, "From Max"))
    move = bcr._node(ng, "ShaderNodeMath", (-600, 100), operation="ADD")
    move.name = move.label = "side move"                  # inputs[0] = the handle (driver), mm per side
    move.inputs[1].default_value = 0.0
    glob = bcr._node(ng, "GeometryNodeGroup", (-600, 300))
    glob.node_tree = bpy.data.node_groups["global outputs"]
    sw = bcr._node(ng, "GeometryNodeSwitch", (-350, 200), input_type="FLOAT")
    sw.name = sw.label = "use rig"
    L.new(bcr._sock(glob.outputs, bcr.USE_RIG), bcr._sock(sw.inputs, "Switch"))
    bcr._sock(sw.inputs, "False").default_value = 0.0
    L.new(move.outputs[0], bcr._sock(sw.inputs, "True"))
    mul = bcr._node(ng, "ShaderNodeMath", (-150, 0), operation="MULTIPLY")
    L.new(sw.outputs[0], mul.inputs[0])
    L.new(bcr._sock(ramp.outputs, "Result"), mul.inputs[1])
    comb = bcr._node(ng, "ShaderNodeCombineXYZ", (50, 0))
    L.new(mul.outputs[0], bcr._sock(comb.inputs, "X"))
    setp = bcr._node(ng, "GeometryNodeSetPosition", (300, 200))
    L.new(gi.outputs[0], bcr._sock(setp.inputs, "Geometry"))
    L.new(comb.outputs[0], bcr._sock(setp.inputs, "Offset"))
    L.new(bcr._sock(setp.outputs, "Geometry"), go.inputs[0])
    return ng


def install(cage, ng):
    mod = cage.modifiers.get(MOD) or cage.modifiers.new(MOD, "NODES")
    mod.node_group = ng
    pins = list(cage.modifiers).index(cage.modifiers["case rig pins"])
    with bpy.context.temp_override(object=cage):
        bpy.ops.object.modifier_move_to_index(modifier=MOD, index=pins + 1)
    return [m.name for m in cage.modifiers]


def handle_spot(cage):
    """Outer edge of the flat top on the right: the cage vertex furthest out among those on the top."""
    mw = cage.matrix_world
    co = [mw @ v.co for v in cage.data.vertices]
    top = max(v.z for v in co)
    edge = max((v for v in co if v.z > top - 0.5), key=lambda v: v.x)
    return Vector((edge.x + 3.0, edge.y, top))


def add_bone(rig, spot, w):
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    if BONE in eb:
        eb.remove(eb[BONE])
    b = eb.new(BONE)
    b.head, b.tail = spot, spot + Vector((0.0, 0.0, 6.0))
    b.align_roll(Vector((0.0, 1.0, 0.0)))               # same frame as the stick / bumper handles
    b.parent = eb[bcr.rc.ROOT]
    b.use_deform = False
    bpy.ops.object.mode_set(mode="OBJECT")
    pb = rig.pose.bones[BONE]
    pb.rotation_mode = "XYZ"
    pb.custom_shape = w
    pb.use_custom_shape_bone_size = False
    pb.custom_shape_wire_width = 2.5
    m = pb.bone.matrix_local.to_3x3()
    i = max(range(3), key=lambda k: abs(m.col[k].x))
    sign = 1.0 if m.col[i].x > 0 else -1.0
    lock = [True, True, True]
    lock[i] = False
    pb.lock_location = lock
    pb.lock_rotation = pb.lock_scale = (True, True, True)
    c = pb.constraints.new("LIMIT_LOCATION")
    c.name = "stay in range"
    for k, ax in enumerate("xyz"):
        setattr(c, f"use_min_{ax}", True)
        setattr(c, f"use_max_{ax}", True)
        lo, hi = (sorted((sign * RANGE[0], sign * RANGE[1])) if k == i else (0.0, 0.0))
        setattr(c, f"min_{ax}", lo)
        setattr(c, f"max_{ax}", hi)
    c.owner_space = "LOCAL"
    c.use_transform_limit = True
    pb["ui"] = json.dumps({str(i): "case width: side move (each side)"})
    return pb, i, sign


def drive_move(ng, rig, i, sign):
    def tgt(t):
        t.id, t.data_path = rig, f'pose.bones["{BONE}"].location[{i}]'
    s = "" if sign > 0 else "-"
    bcr._driver(ng.nodes["side move"].inputs[0], "default_value", None, f"{s}d", [("d", "SINGLE_PROP", tgt)])


def follow_shapes(rig, i, sign, at_x, zone_w):
    """Draw the handles on the moving part shifted by the same move (custom shape offset, bone space)."""
    done = []
    for n in FOLLOW:
        pb = rig.pose.bones.get(n)
        if pb is None or pb.custom_shape is None:
            continue
        head = rig.matrix_world @ pb.bone.head_local
        f = smoothstep(head.x, at_x, zone_w)
        if f <= 0.0:
            continue
        local = pb.bone.matrix_local.to_3x3().inverted() @ Vector((f, 0.0, 0.0))
        for k in range(3):
            if abs(local[k]) < 1e-6:
                continue
            base = float(pb.custom_shape_translation[k])

            def tgt(t):
                t.id, t.data_path = rig, f'pose.bones["{BONE}"].location[{i}]'
            bcr._driver(pb, "custom_shape_translation", k, f"{base!r} + {sign * local[k]!r} * d",
                        [("d", "SINGLE_PROP", tgt)])
        done.append(n)
    return done


def label(rig, coll, i, sign):
    name = f"{rig.name}: {BONE} label"
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old)
    if name in bpy.data.node_groups:
        bpy.data.node_groups.remove(bpy.data.node_groups[name])
    ng = parts._label_group(name, "wider by", "mm")

    def tgt(t):
        t.id, t.data_path = rig, f'pose.bones["{BONE}"].location[{i}]'
    s = "" if sign > 0 else "-"
    bcr._driver(ng.nodes["value"].outputs[0], "default_value", None, f"2 * {s}d", [("d", "SINGLE_PROP", tgt)])
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    coll.objects.link(ob)
    ob.modifiers.new("label", "NODES").node_group = ng
    rest = rig.matrix_world @ rig.pose.bones[BONE].bone.matrix_local
    ob.matrix_world = Matrix.Translation(rest.to_translation() + Vector((-14.0, 4.0, 1.0)))
    c = ob.constraints.new("CHILD_OF")
    c.name = "follow the handle"
    c.target, c.subtarget = rig, BONE
    c.use_scale_x = c.use_scale_y = c.use_scale_z = False
    c.inverse_matrix = rest.inverted()
    ob.hide_select = True
    ob.hide_render = True
    ob.show_in_front = True


def bone_collection(rig):
    arm = rig.data
    coll = next((c for c in arm.collections_all if c.name.startswith("grip shape")), None)
    if coll is None:
        coll = arm.collections.get("case width (drag this)") or arm.collections.new("case width (drag this)")
    coll.assign(arm.bones[BONE])
    arm.bones[BONE].color.palette = "THEME02"


def add_rest(rig):
    P = json.loads(rig.get("rest_pose", "{}"))
    P[BONE] = {"loc": [0.0, 0.0, 0.0], "rot": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}
    rig["rest_pose"] = json.dumps(P)


def widget_x():
    w = bpy.data.objects.get("WGT bumper X")
    if w is None:
        raise KeyError("WGT bumper X (the stick / bumper handles' widgets) is missing")
    return w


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
    w = widget_x()
    for rig_name, (cage_name, at_x, zone_w) in RIGS.items():
        rig, cage = bpy.data.objects[rig_name], bpy.data.objects[cage_name]
        bpy.context.window.scene = rig.users_scene[0]
        ng = width_group(rig_name, at_x, zone_w)
        stack = install(cage, ng)
        pb, i, sign = add_bone(rig, handle_spot(cage), w)
        drive_move(ng, rig, i, sign)
        moved = follow_shapes(rig, i, sign, at_x, zone_w)
        label(rig, rig.users_collection[0], i, sign)
        bone_collection(rig)
        add_rest(rig)
        rig.select_set(False)
        print(rig_name, "handle at", tuple(round(v, 1) for v in pb.bone.head_local), "axis", i, sign,
              "| shapes follow:", moved, "|", cage_name, stack)
    bpy.context.window.scene = start
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


if __name__ == "__main__":
    main()
