"""add_arch_lines.py: draw each rigged trigger's real arch as a line that follows the trigger.

Olex, 2026-12-18: the arch handle's arc should follow the trigger "so when we drag top handle it follows our
trigger". The 'R2/R4 arch' bone shape can only move with its bone, while the real arch swings round its own axis
when 'button top' moves. So the arch is drawn by Geometry Nodes from the same values the trigger is built from:

  * object '<rig>: <R2|R4> arch line' (in the rig's collection, in front, not selectable, never renders) with a
    Geometry Nodes group of the same name: '<Variant> <part> parameters' -> '... (rig)' -> Separate Bundle ->
    trigger_model.py's arch: axis at base + Rz(button rotation) (x offset, sqrt(R^2 - z^2) - button radius
    offset, shift z) over the switch ('SMD button' object, base = switch - (0, 0, 1.6 + button pressed height)),
    outer arch radius R, from the switch contact to the press face, 25 mm further each way. A thin tube.
    It reads the live values, so it shows the arch with 'use rig' off (manual), with the handles moved, after a
    manual edit, and for whichever trigger a menu picks.
  * the 'R2/R4 arch' bone keeps its S control but its shape becomes a short arc (6 mm each way) at the press face,
    so there is one long arch line, the real one.

Run on Grip main's Grip.blend (after add_arch_handles.py):

    python tools/case_rig/add_arch_lines.py [--blend blender/Grip.blend]
"""
import argparse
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
EXTEND_MM = 25.0            # drawn past the switch contact and past the press face
POINTS = 128
TUBE_MM = 0.3
HANDLE_HALF_MM = 6.0        # the arch bone's own shape: a short arc at the press face
MATERIAL = "case rig arch line"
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


def line_group(name, variant, part, smd, mat):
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
    th0 = g.math("DIVIDE", g.math("SUBTRACT", g.math("MULTIPLY", tal, -1.0), EXTEND_MM), R)
    face = g.math("SUBTRACT", g.math("SUBTRACT", v["trigger length"], v["trigger top bevel"]), tal)
    th1 = g.math("DIVIDE", g.math("ADD", face, EXTEND_MM), R)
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
    m2c = g.node("GeometryNodeMeshToCurve")
    L.new(setp.outputs[0], m2c.inputs["Mesh"])
    prof = g.node("GeometryNodeCurvePrimitiveCircle")
    prof.inputs["Resolution"].default_value = 6
    prof.inputs["Radius"].default_value = TUBE_MM
    c2m = g.node("GeometryNodeCurveToMesh")
    L.new(m2c.outputs[0], c2m.inputs["Curve"])
    L.new(prof.outputs["Curve"], c2m.inputs["Profile Curve"])
    sm = g.node("GeometryNodeSetMaterial")
    sm.inputs["Material"].default_value = mat
    L.new(c2m.outputs[0], sm.inputs["Geometry"])
    L.new(sm.outputs[0], out.inputs[0])
    return ng


def material():
    m = bpy.data.materials.get(MATERIAL) or bpy.data.materials.new(MATERIAL)
    m.diffuse_color = (0.85, 0.15, 0.1, 1.0)
    return m


def line_object(rig, part, ng):
    name = ng.name
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old)
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    rig.users_collection[0].objects.link(ob)
    ob.modifiers.new("arch line", "NODES").node_group = ng
    ob.hide_select = True
    ob.hide_render = True
    ob.show_in_front = True
    return ob


def short_handle(rig, part, man, smd):
    """The arch bone's shape becomes a short arc at the press face (the long arch is the line)."""
    pb = rig.pose.bones[f"{part} arch"]
    top = rig.matrix_world @ rig.pose.bones[f"{part} button top"].bone.head_local
    f = ah.arch_frame(man, smd, top)
    rest = rig.matrix_world @ pb.bone.matrix_local
    keep = ah.ARC_HALF_MM
    ah.ARC_HALF_MM = HANDLE_HALF_MM
    try:
        pb.custom_shape = ah.arc_widget(f"WGT {rig.name}: {pb.name}", rest, f,
                                        bpy.data.collections[bcr.WGT_COLL])
    finally:
        ah.ARC_HALF_MM = keep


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
    mat = material()
    for rig_name, (variant, tag, style, _coll, _rng) in ah.RIGS.items():
        rig = bpy.data.objects[rig_name]
        for part in ah.TRIGGERS:
            smd = stop.control_node(variant, tag, part).inputs["SMD button"].default_value
            ng = line_group(f"{rig_name}: {part} arch line", variant, part, smd, mat)
            line_object(rig, part, ng)
            short_handle(rig, part, stop.manual_node(variant, style, part), tuple(smd.location))
            print(rig_name, part, "arch line on", smd.name)
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


if __name__ == "__main__":
    main()
