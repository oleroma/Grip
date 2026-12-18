"""add_arch_follow.py: the 'R2/R4 arch' handle is shaped like the trigger's real arch and follows the trigger.

Olex, 2026-12-18: "it should be just a handle that follows our trigger and allows us to change its arch". A bone
shape normally moves only with its bone, while the real arch swings round its own axis when 'button top' moves.
So the arch bone's shape is a Geometry Nodes widget built from the same values the trigger is built from:

  * widget 'WGT <rig>: <R2|R4> arch' (collection 'case rig widgets') with a Geometry Nodes group of the same name:
    '<Variant> <part> parameters' -> '... (rig)' -> Separate Bundle -> trigger_model.py's arch: axis at
    base + Rz(button rotation) (x offset, sqrt(R^2 - z^2) - button radius offset, shift z) over the switch
    ('SMD button' object, base = switch - (0, 0, 1.6 + button pressed height)), outer arch radius R, 35 mm each way from
    the press face (the same arc as before). Edges only, moved into 'grip root' bone space.
  * the bone draws it with custom_shape_transform = 'grip root', so the shape sits exactly on the real arch
    and turns with the trigger round the switch when 'button top' moves (also after a manual edit).
  * G, not S (Olex): drag the arch handle along its arrow (out of the arch at the press face): out = bigger arch,
    arch radius = manual + the drag (mm), clamped to the old range. Its scale is locked; the drivers that read
    its scale read its location instead.
  * the earlier separate red '<rig>: R2/R4 arch line' objects and the swing driver are removed.

Run on Grip main's Grip.blend (after add_arch_handles.py):

    python tools/case_rig/add_arch_follow.py [--blend blender/Grip.blend]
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

import build_case_rig as bcr  # noqa: E402
import add_stopper_handles as stop  # noqa: E402
import add_arch_handles as ah  # noqa: E402
import trigger_model as tm  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
POINTS = 128
ROOT = "grip root"
ITEMS = ("trigger radius", "shift z", "button rotation", "button radius offset", "button pressed height",
         "x offset", "trigger length", "trigger top bevel")


class G:
    """Small helper to wire math nodes: every call takes sockets or numbers and returns an output socket."""

    def __init__(self, ng):
        self.ng, self.x, self.y = ng, -1200, 0

    def node(self, kind, **props):
        n = self.ng.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (self.x, self.y)
        self.y -= 160
        if self.y < -2400:
            self.x, self.y = self.x + 220, 0
        return n

    def _in(self, sock, val):
        if isinstance(val, (int, float)):
            sock.default_value = val
        else:
            self.ng.links.new(val, sock)

    def math(self, op, a, b=None):
        n = self.node("ShaderNodeMath", operation=op)
        self._in(n.inputs[0], a)
        if b is not None:
            self._in(n.inputs[1], b)
        return n.outputs[0]

    def xyz(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        for s, v in zip(n.inputs, (x, y, z)):
            self._in(s, v)
        return n.outputs[0]


def line_group(name, variant, part, smd, root_inv):
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = G(ng)
    L = ng.links
    out = ng.nodes.new("NodeGroupOutput")
    out.location = (1400, 0)
    man = g.node("GeometryNodeGroup")
    man.node_tree = bpy.data.node_groups[f"{variant} {part} parameters"]
    rig = g.node("GeometryNodeGroup")
    rig.node_tree = bpy.data.node_groups[f"{variant} {part} parameters (rig)"]
    L.new(man.outputs[0], rig.inputs[0])
    sep = g.node("NodeSeparateBundle")
    for it in ITEMS:
        sep.bundle_items.new("FLOAT", it)
    L.new(rig.outputs[0], sep.inputs[0])
    v = {it: sep.outputs[it] for it in ITEMS}
    R, z = v["trigger radius"], v["shift z"]
    info = g.node("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = smd
    info.transform_space = "ORIGINAL"
    # tal = (pi/2 - asin(z / R)) R; contact at -tal/R, press face at (L - top bevel - tal)/R
    tal = g.math("MULTIPLY", g.math("SUBTRACT", math.pi / 2, g.math("ARCSINE", g.math("DIVIDE", z, R))), R)
    # the same arc as before: ARC_HALF_MM each way from the press face (at most 120 degrees)
    face = g.math("DIVIDE", g.math("SUBTRACT", g.math("SUBTRACT", v["trigger length"], v["trigger top bevel"]), tal), R)
    half = g.math("MINIMUM", g.math("DIVIDE", ah.ARC_HALF_MM, R), math.radians(120.0))
    th0 = g.math("SUBTRACT", face, half)
    th1 = g.math("ADD", face, half)
    line = g.node("GeometryNodeMeshLine")
    line.inputs["Count"].default_value = POINTS
    idx = g.node("GeometryNodeInputIndex")
    t = g.math("DIVIDE", idx.outputs[0], float(POINTS - 1))
    th = g.math("ADD", th0, g.math("MULTIPLY", t, g.math("SUBTRACT", th1, th0)))
    # axis (trigger frame) + point on the outer arch at angle th
    ay = g.math("SUBTRACT", g.math("SQRT", g.math("SUBTRACT", g.math("MULTIPLY", R, R), g.math("MULTIPLY", z, z))),
                v["button radius offset"])
    py = g.math("ADD", ay, g.math("MULTIPLY", R, g.math("SINE", th)))
    pz = g.math("SUBTRACT", z, g.math("MULTIPLY", R, g.math("COSINE", th)))
    local = g.xyz(v["x offset"], py, pz)
    rot = g.node("ShaderNodeVectorRotate", rotation_type="Z_AXIS")
    L.new(local, rot.inputs["Vector"])
    L.new(v["button rotation"], rot.inputs["Angle"])
    drop = g.xyz(0.0, 0.0, g.math("MULTIPLY", g.math("ADD", v["button pressed height"], tm.SMD_DROP), -1.0))
    base = g.node("ShaderNodeVectorMath", operation="ADD")
    L.new(info.outputs["Location"], base.inputs[0])
    L.new(drop, base.inputs[1])
    pos = g.node("ShaderNodeVectorMath", operation="ADD")
    L.new(base.outputs[0], pos.inputs[0])
    L.new(rot.outputs[0], pos.inputs[1])
    setp = g.node("GeometryNodeSetPosition")
    L.new(line.outputs[0], setp.inputs["Geometry"])
    L.new(pos.outputs[0], setp.inputs["Position"])
    # bone space of 'grip root' (the shape's custom_shape_transform): local = inverse(root rest) @ world
    mat = g.node("FunctionNodeCombineMatrix")
    for k, val in enumerate(v for col in root_inv.col for v in col):
        mat.inputs[k].default_value = val
    tr = g.node("GeometryNodeTransform")
    tr.inputs["Mode"].default_value = "Matrix"
    L.new(setp.outputs[0], tr.inputs["Geometry"])
    L.new(mat.outputs[0], tr.inputs["Transform"])
    L.new(tr.outputs[0], out.inputs[0])
    return ng


def drop_old(rig, part):
    """Remove the earlier separate red arch line (object, group, material) and the swing driver."""
    name = f"{rig.name}: {part} arch line"
    if bpy.data.objects.get(name) is not None:
        bpy.data.objects.remove(bpy.data.objects[name])
    if bpy.data.node_groups.get(name) is not None:
        bpy.data.node_groups.remove(bpy.data.node_groups[name])
    pb = rig.pose.bones[f"{part} arch"]
    pb.driver_remove("custom_shape_rotation_euler")
    pb.custom_shape_rotation_euler = (0.0, 0.0, 0.0)
    pb.custom_shape_translation = (0.0, 0.0, 0.0)
    pb.custom_shape_scale_xyz = (1.0, 1.0, 1.0)


def arch_handle(rig, part, variant, smd):
    """The 'R2/R4 arch' bone's shape is the trigger's real arch, drawn in 'grip root' space."""
    pb = rig.pose.bones[f"{part} arch"]
    root = rig.pose.bones[ROOT]
    root_inv = (rig.matrix_world @ root.bone.matrix_local).inverted()
    name = f"WGT {rig.name}: {pb.name}"
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old)
    ng = line_group(name, variant, part, smd, root_inv)
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    bpy.data.collections[bcr.WGT_COLL].objects.link(ob)
    ob.modifiers.new("arch", "NODES").node_group = ng
    pb.custom_shape = ob
    pb.custom_shape_transform = root
    pb.use_custom_shape_bone_size = False
    return ob


def drag_handle(rig, part, r0, rng):
    """G, not S (Olex): drag the arch handle out along its arrow (bone Y, out of the arch at the press face) for a
    bigger arch, in for a smaller one. arch radius = manual + clamp(y), 1 mm per mm; rest (y = 0) is exact."""
    pb = rig.pose.bones[f"{part} arch"]
    lo, hi = rng[0] - r0, rng[1] - r0
    for c in [c for c in pb.constraints if c.type in ("LIMIT_SCALE", "LIMIT_LOCATION")]:
        pb.constraints.remove(c)
    c = pb.constraints.new("LIMIT_LOCATION")
    c.name = "stay in range"
    c.use_min_x = c.use_max_x = c.use_min_z = c.use_max_z = True
    c.use_min_y = c.use_max_y = True
    c.min_y, c.max_y = lo, hi
    c.owner_space = "LOCAL"
    c.use_transform_limit = True
    pb.lock_location = (True, False, True)
    pb.lock_rotation = (True, True, True)
    pb.lock_scale = (True, True, True)
    pb.scale = (1.0, 1.0, 1.0)
    pb["ui"] = json.dumps({"1": "arch radius (drag along the arrow)"})
    move = f"min(max(y, {lo!r}), {hi!r})"
    old = f'pose.bones["{pb.name}"].scale[0]'
    done = 0
    for ng in bpy.data.node_groups:
        if not ng.animation_data:
            continue
        for fc in ng.animation_data.drivers:
            d = fc.driver
            vs = [v for v in d.variables if v.targets[0].id == rig and v.targets[0].data_path == old]
            if not vs:
                continue
            vs[0].name = "y"
            vs[0].targets[0].data_path = f'pose.bones["{pb.name}"].location[1]'
            d.expression = ("m + " + move) if d.expression.startswith("m + ") else move
            assert d.is_simple_expression, d.expression
            done += 1
    if done == 0:
        raise RuntimeError(f"{rig.name}: nothing read {old}")
    return done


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
    for rig_name, (variant, tag, style, _coll, ranges) in ah.RIGS.items():
        rig = bpy.data.objects[rig_name]
        for part in ah.TRIGGERS:
            rng = ranges[part]
            smd = stop.control_node(variant, tag, part).inputs["SMD button"].default_value
            drop_old(rig, part)
            arch_handle(rig, part, variant, smd)
            r0 = float(stop.manual_node(variant, style, part).inputs["trigger radius"].default_value)
            n = drag_handle(rig, part, r0, rng)
            print(rig_name, part, "arch handle on", smd.name, "drivers", n)
    m = bpy.data.materials.get("case rig arch line")
    if m is not None and m.users == 0:
        bpy.data.materials.remove(m)
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


if __name__ == "__main__":
    main()
