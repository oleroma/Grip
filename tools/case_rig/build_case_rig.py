"""build_case_rig.py: add the GripV case rig to Grip.blend.

    blender -b --python tools/case_rig/build_case_rig.py -- [--grip blender/Grip.blend] [--out FILE | --in-place]
    (or plain python with bpy as a module: pip install bpy==5.3.1 numpy)

The case rig lets anyone reshape the GripV handle by dragging handles, no hand scan needed. It is
built so that Grip does not change unless you want it to:

  * one switch, global parameters > 'use rig' (off by default). Off: every part is exactly what it
    was without the rig, whatever the handles say. On: the GripV basemesh and the R2/R4 triggers
    follow the handles. GripX never reads any of it.
  * the handles live in their own scene 'GripV rig' (collection 'case rig'); GripV and GripX do not
    show them.
  * basemesh GripV gets three modifiers in front of MirrorX: 'case rig rest' (remembers the cage),
    'case rig' (armature), 'case rig pins' (puts the exception zone, flat top, battery and mirror seam
    back exactly, and gives back the plain cage when 'use rig' is off).
  * GripV R2/R4 parameters: your 'trigger parameters' node stays the manual one. A second one,
    'trigger parameters (rig)', is fed by 'button top control' (the R2/R4 handles), and a switch on
    'use rig' picks which one the trigger uses.
  * at rest every handle gives the original GripV, bit for bit, also with 'use rig' on.

Handles (all in the 'GripV rig' scene, 3D view sidebar > Case rig tab):
  palm swell, fin middle/ring/pinky handle, stand handle, thenar surface   grip shape
  R2 button top, R4 button top (+ 'arch radius')                           triggers
Every handle follows the same rules: a bone in the one 'case rig' armature, reads out as plain
numbers (location / rotation / custom property) through simple drivers or constraints (no Python
drivers), rest = original, limited range, saved and loaded with the shape presets.

A hand rig (grip_scan) can plug in later from outside: it only moves these handles.
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import case_rig_core as rc  # noqa: E402
import trigger_model as tm  # noqa: E402
import trigger_nodes as tn  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))
GRIP_BLEND = os.path.join(REPO, "blender", "Grip.blend")
EXTENSIONS_DIR = os.path.join(REPO, "extensions")
EXTENSIONS = ("combi_export", "blender_tracking", "grip_controls", "orca_3mf")

CAGE = "basemesh GripV"
RIG = "case rig"
COLL = "case rig"
WGT_COLL = "case rig widgets"
MOCK_COLL = "case rig mock-up"
SRC_SCENE = "GripV"
SCENE = "GripV rig"
UI_TEXT = "case_rig_ui.py"
MOD_REST, MOD_ARM, MOD_PINS = "case rig rest", "case rig", "case rig pins"
USE_RIG = "use rig"
ZONE_OBJ = "exception zone (never changes)"
MANUAL_NODE = "trigger parameters.001"          # the trigger parameters node GripV R2/R4 use
RIG_NODE = "trigger parameters (rig)"
CONTROL_NODE = "button top control"
SWITCH_NODE = "use rig: trigger"
def ctrl_name(buttons, part):
    """The 'button top control' node of a trigger (GripX's two styles share one group: the Xbox one is tagged)."""
    e = (buttons or BUTTONS)[part]
    return e[3] if len(e) > 3 else CONTROL_NODE


BUTTONS = {"R2": ("GripV R2 parameters", "R2_pcb_button", (15.0, 80.0)),
           "R4": ("GripV R4 parameters", "R4_pcb_button", (40.0, 200.0))}
HANDLE_FINS = ("fin middle", "fin ring", "fin pinky", "stand")
GRIP_RANGE_MM = 15.0          # grip handles stay within this of their rest position (each axis)
NORMAL_RADIUS_MM = 4.0       # handle arrows = the grip surface normal averaged over this radius
BUTTON_RANGE_MM = 10.0        # R2/R4 button tops stay within this of the original top
MAX_PRESS_DEG = 30.0
PASS = tn.PASS
MOCK_PARTS = ["abxy cap up", "abxy cap down", "abxy cap left", "abxy cap right",
              "dpad cap up", "dpad cap down", "dpad cap left", "dpad cap right",
              "select cap top left", "select cap top right", "select cap down left", "select cap down right",
              "home cap", "R2", "R4", "L2", "L4", "R1", "L1", "StickR", "StickL", "scrollwheel (alpakka)"]
# the only collections linked into the rig scene (besides 'case rig')
SHOW_COLLS = ("basemesh GripV", "caps", "buttons", "triggers", "bumpers", "sticks", "dpad stick",
              "scrollwheel")


def log(*a):
    print("[case_rig]", *a, flush=True)


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grip", default=GRIP_BLEND)
    ap.add_argument("--out", default=os.path.join(REPO, "build", "case_rig", "Grip.blend"))
    ap.add_argument("--in-place", action="store_true", help="save over --grip (blender/Grip.blend)")
    ap.add_argument("--no-extensions", action="store_true")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return ap.parse_args(argv)


# ---------------------------------------------------------------- small node helpers
def _sock(sockets, name):
    for s in sockets:
        if s.name == name and s.enabled:
            return s
    for s in sockets:
        if s.name == name:
            return s
    raise KeyError(name)


def _node(nt, kind, loc, **props):
    n = nt.nodes.new(kind)
    n.location = loc
    for k, v in props.items():
        setattr(n, k, v)
    return n


def _abs_location(n):
    loc = getattr(n, "location_absolute", None)
    return Vector(loc) if loc is not None else Vector(n.location)


# ---------------------------------------------------------------- 'use rig' switch
def add_use_rig_switch():
    """global parameters > 'use rig' (Bool, off), carried in the global bundle like 'case bake', and
    read back by 'global outputs' > 'use rig'."""
    gp = bpy.data.node_groups["global parameters"]
    s = gp.interface.new_socket(USE_RIG, in_out="INPUT", socket_type="NodeSocketBool")
    s.default_value = False
    s.description = "On: GripV's grip shape and R2/R4 follow the case rig handles (scene 'GripV rig'). Off: exactly GripV as modelled"
    gi = next(n for n in gp.nodes if n.bl_idname == "NodeGroupInput" and USE_RIG in n.outputs)
    cb = gp.nodes["Combine Bundle"]
    cb.bundle_items.new("BOOLEAN", USE_RIG)
    gp.links.new(_sock(gi.outputs, USE_RIG), _sock(cb.inputs, USE_RIG))
    go_grp = bpy.data.node_groups["global outputs"]
    sb = go_grp.nodes["Separate Bundle.001"]
    sb.bundle_items.new("BOOLEAN", USE_RIG)
    go_grp.interface.new_socket(USE_RIG, in_out="OUTPUT", socket_type="NodeSocketBool")
    out = next(n for n in go_grp.nodes if n.bl_idname == "NodeGroupOutput")
    go_grp.links.new(_sock(sb.outputs, USE_RIG), _sock(out.inputs, USE_RIG))


def use_rig_value(on):
    n = bpy.data.node_groups["global"].nodes["global parameters"]
    n.inputs[USE_RIG].default_value = bool(on)


# ---------------------------------------------------------------- measuring the cage
def eval_mesh(ob, dg=None, world=True):
    dg = dg or bpy.context.evaluated_depsgraph_get()
    e = ob.evaluated_get(dg)
    me = e.to_mesh()
    me.calc_loop_triangles()
    V = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3)
    T = np.empty(len(me.loop_triangles) * 3, np.int64)
    me.loop_triangles.foreach_get("vertices", T)
    e.to_mesh_clear()
    if world:
        M = np.array(ob.matrix_world)
        V = V @ M[:3, :3].T + M[:3, 3]
    return V, T.reshape(-1, 3)


def subdivision_matrix(cage):
    """A (n_out, n_cage): how much each cage vertex moves each output vertex (MirrorX + subdivision
    surface are linear in the cage positions); found by moving one cage vertex at a time in Z."""
    me = cage.data
    co0 = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co0)
    co0 = co0.reshape(-1, 3)
    base, T = eval_mesh(cage, world=False)
    A = np.zeros((len(base), len(co0)))
    for i in range(len(co0)):
        c = co0.copy()
        c[i, 2] += 1.0
        me.vertices.foreach_set("co", c.ravel())
        me.update()
        V, _ = eval_mesh(cage, world=False)
        A[:, i] = V[:, 2] - base[:, 2]
    me.vertices.foreach_set("co", co0.ravel())       # the same float32 values: the cage is unchanged
    me.update()
    A[np.abs(A) < 1e-5] = 0.0
    return A, base, co0.astype(float)


def measure(cage):
    sc = bpy.data.scenes.new("case rig scratch")
    for n in (CAGE, "R2", "R4", "battery bool"):
        sc.collection.objects.link(bpy.data.objects[n])
    keep = bpy.context.window.scene
    bpy.context.window.scene = sc
    A, S0, co = subdivision_matrix(cage)
    dg = bpy.context.evaluated_depsgraph_get()
    trig = np.vstack([eval_mesh(bpy.data.objects[n], dg)[0] for n in ("R2", "R4")])
    bat, _ = eval_mesh(bpy.data.objects["battery bool"], dg)
    bvh = BVHTree.FromObject(cage, dg)
    bpy.context.window.scene = keep
    bpy.data.scenes.remove(sc)
    return A, S0, co, trig, bat, bvh


def surface_normals(marks, bvh, mw, radius=NORMAL_RADIUS_MM):
    """Point each landmark's normal along the grip mesh's own surface normal there (face normals within
    'radius' averaged, so one facet doesn't tip it), keeping the outward side."""
    inv = mw.inverted()
    for m in marks.values():
        p = inv @ Vector(m["p"])
        hits = bvh.find_nearest_range(p, radius) or [bvh.find_nearest(p)]
        n = Vector()
        for _, fn, _, _ in hits:
            n += fn
        n = (mw.to_3x3() @ n).normalized()
        if n.dot(Vector(m["n"])) < 0:
            n = -n
        m["n"] = list(n)


# ---------------------------------------------------------------- modifiers on the cage
def make_rest_group():
    ng = bpy.data.node_groups.new(MOD_REST, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = _node(ng, "NodeGroupInput", (-400, 0))
    go = _node(ng, "NodeGroupOutput", (300, 0))
    pos = _node(ng, "GeometryNodeInputPosition", (-400, -150))
    st = _node(ng, "GeometryNodeStoreNamedAttribute", (0, 0), data_type="FLOAT_VECTOR", domain="POINT")
    _sock(st.inputs, "Name").default_value = "rig_rest"
    ng.links.new(gi.outputs[0], _sock(st.inputs, "Geometry"))
    ng.links.new(pos.outputs[0], _sock(st.inputs, "Value"))
    ng.links.new(_sock(st.outputs, "Geometry"), go.inputs[0])
    return ng


def make_pins_group():
    """position = rest + (position - rest) * rig_axis_mask; moves below 1e-4 mm (armature float noise)
    snap to rest, so the rest pose is bit-exact; with global 'use rig' off every point goes back to
    rest. Then the helper attributes are removed."""
    ng = bpy.data.node_groups.new(MOD_PINS, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    L = ng.links
    gi = _node(ng, "NodeGroupInput", (-900, 0))
    go = _node(ng, "NodeGroupOutput", (900, 0))
    pos = _node(ng, "GeometryNodeInputPosition", (-900, -200))
    rest = _node(ng, "GeometryNodeInputNamedAttribute", (-900, -350), data_type="FLOAT_VECTOR")
    _sock(rest.inputs, "Name").default_value = "rig_rest"
    msk = _node(ng, "GeometryNodeInputNamedAttribute", (-900, -500), data_type="FLOAT_VECTOR")
    _sock(msk.inputs, "Name").default_value = "rig_axis_mask"
    sub = _node(ng, "ShaderNodeVectorMath", (-650, -250), operation="SUBTRACT")
    L.new(pos.outputs[0], sub.inputs[0])
    L.new(_sock(rest.outputs, "Attribute"), sub.inputs[1])
    mul = _node(ng, "ShaderNodeVectorMath", (-450, -300), operation="MULTIPLY")
    L.new(sub.outputs[0], mul.inputs[0])
    L.new(_sock(msk.outputs, "Attribute"), mul.inputs[1])
    ln = _node(ng, "ShaderNodeVectorMath", (-250, -450), operation="LENGTH")
    L.new(mul.outputs[0], ln.inputs[0])
    small = _node(ng, "FunctionNodeCompare", (-50, -450), data_type="FLOAT", operation="LESS_THAN")
    L.new(_sock(ln.outputs, "Value"), small.inputs[0])
    small.inputs[1].default_value = 1e-4
    glob = _node(ng, "GeometryNodeGroup", (-250, -650))
    glob.node_tree = bpy.data.node_groups["global outputs"]
    off = _node(ng, "FunctionNodeBooleanMath", (-50, -650), operation="NOT")
    L.new(_sock(glob.outputs, USE_RIG), off.inputs[0])
    back = _node(ng, "FunctionNodeBooleanMath", (150, -500), operation="OR")
    L.new(_sock(small.outputs, "Result"), back.inputs[0])
    L.new(off.outputs[0], back.inputs[1])
    add = _node(ng, "ShaderNodeVectorMath", (-250, -250), operation="ADD")
    L.new(_sock(rest.outputs, "Attribute"), add.inputs[0])
    L.new(mul.outputs[0], add.inputs[1])
    sw = _node(ng, "GeometryNodeSwitch", (350, -250), input_type="VECTOR")
    L.new(back.outputs[0], _sock(sw.inputs, "Switch"))
    L.new(add.outputs[0], _sock(sw.inputs, "False"))
    L.new(_sock(rest.outputs, "Attribute"), _sock(sw.inputs, "True"))
    sp = _node(ng, "GeometryNodeSetPosition", (550, 0))
    L.new(gi.outputs[0], _sock(sp.inputs, "Geometry"))
    L.new(sw.outputs[0], _sock(sp.inputs, "Position"))
    rm = _node(ng, "GeometryNodeRemoveAttribute", (750, 0))
    L.new(_sock(sp.outputs, "Geometry"), _sock(rm.inputs, "Geometry"))
    _sock(rm.inputs, "Pattern Mode").default_value = "Wildcard"
    _sock(rm.inputs, "Name").default_value = "rig_*"
    L.new(_sock(rm.outputs, "Geometry"), go.inputs[0])
    return ng


def install_modifiers(cage, rig):
    mr = cage.modifiers.new(MOD_REST, "NODES")
    mr.node_group = bpy.data.node_groups.get(MOD_REST) or make_rest_group()
    ma = cage.modifiers.new(MOD_ARM, "ARMATURE")
    ma.object = rig
    ma.use_vertex_groups = True
    ma.use_bone_envelopes = False
    ma.use_deform_preserve_volume = False
    mp = cage.modifiers.new(MOD_PINS, "NODES")
    mp.node_group = bpy.data.node_groups.get(MOD_PINS) or make_pins_group()
    for i, n in enumerate((MOD_REST, MOD_ARM, MOD_PINS)):
        cage.modifiers.move(cage.modifiers.find(n), i)
    cage.data.update()
    return [m.name for m in cage.modifiers]


def write_groups(cage, W):
    for name, w in W.items():
        vg = cage.vertex_groups.get(name) or cage.vertex_groups.new(name=name)
        for i in np.nonzero(w > 1e-5)[0]:
            vg.add([int(i)], float(w[i]), "REPLACE")


def write_mask(cage, mask):
    a = cage.data.attributes.new("rig_axis_mask", "FLOAT_VECTOR", "POINT")
    a.data.foreach_set("vector", mask.astype(np.float32).ravel())


# ---------------------------------------------------------------- widgets
def circle(r, axis, n=32):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        u, v = r * math.cos(a), r * math.sin(a)
        pts.append({"x": (0, u, v), "y": (u, 0, v), "z": (u, v, 0)}[axis])
    return pts, [(i, (i + 1) % n) for i in range(n)]


def ball(r):
    return [circle(r, a) for a in "xyz"]


def arrow(length, axis=1, head=2.0):
    tip = [0.0, 0.0, 0.0]
    tip[axis] = length
    side = [0.0, 0.0, 0.0]
    side[(axis + 1) % 3] = head * 0.6
    back = list(tip)
    back[axis] -= head
    b1 = [back[k] + side[k] for k in range(3)]
    b2 = [back[k] - side[k] for k in range(3)]
    return [(0, 0, 0), tuple(tip), tuple(b1), tuple(b2)], [(0, 1), (1, 2), (1, 3)]


def square(s, axis="z"):
    h = s / 2
    q = {"z": [(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)],
         "y": [(-h, 0, -h), (h, 0, -h), (h, 0, h), (-h, 0, h)]}[axis]
    return q, [(0, 1), (1, 2), (2, 3), (3, 0)]


def widget(name, parts, coll):
    V, E = [], []
    for pts, edges in parts:
        o = len(V)
        V += list(pts)
        E += [(a + o, b + o) for a, b in edges]
    me = bpy.data.meshes.new(name)
    me.from_pydata(V, E, [])
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def make_widgets(parent_coll):
    coll = bpy.data.collections.new(WGT_COLL)
    parent_coll.children.link(coll)
    coll.hide_viewport = True
    coll.hide_render = True
    return {
        "palm": widget("WGT palm swell", ball(7.0) + [arrow(16.0)], coll),
        "fin": widget("WGT fin handle", ball(4.0) + [arrow(9.0, head=1.6)], coll),
        "stand": widget("WGT stand handle", ball(5.0) + [square(12.0, "z")], coll),
        "thenar": widget("WGT thenar", [square(14.0, "z"), circle(3.0, "z"), arrow(10.0, axis=2)], coll),
        "button": widget("WGT button top", [square(10.0, "y"), circle(2.0, "y"), arrow(11.0, head=2.0),
                                             ([(-7, 0, 0), (7, 0, 0)], [(0, 1)]),
                                             ([(0, 0, -7), (0, 0, 7)], [(0, 1)])], coll),
    }


# ---------------------------------------------------------------- triggers
def trigger_values(node):
    return {s.name: s.default_value for s in node.inputs if hasattr(s, "default_value") and not s.is_linked}


def add_trigger_rig(part, control, buttons=None, manual=MANUAL_NODE, source=None):
    """Second trigger parameters node fed by 'button top control'; a switch on 'use rig' picks it.
    'source' (optional): the output socket the switch stands in for, and the inputs it fed; default: the
    manual node's Bundle and every input it fed."""
    grp, smd_name = (buttons or BUTTONS)[part][:2]
    tag = ctrl_name(buttons, part)[len(CONTROL_NODE):]      # '' or ' (xbox)'
    ng = bpy.data.node_groups[grp]
    man = ng.nodes[manual]
    at = _abs_location(man)
    rig_node = ng.nodes.new("GeometryNodeGroup")
    rig_node.node_tree = man.node_tree
    rig_node.name = rig_node.label = RIG_NODE + tag
    rig_node.location = (at.x, at.y - 700)
    rig_node.width = man.width
    for sm, sr in zip(man.inputs, rig_node.inputs):
        if hasattr(sm, "default_value") and not sm.is_linked:
            sr.default_value = sm.default_value
    for l in list(ng.links):                           # the tolerances feed both
        if l.to_node == man:
            ng.links.new(l.from_socket, next(s for s in rig_node.inputs if s.identifier == l.to_socket.identifier))
    val = trigger_values(man)
    p = dict(R=val["trigger radius"], z=val["shift z"], rot=val["button rotation"], L=val["trigger length"],
             tb=val["top bevel"], h=val["height"], bro=val["button radius offset"], ph=val["button pressed height"],
             xoff=val["x offset"], o=val["tip angle offset"], sh=val["tip shear"])
    smd = bpy.data.objects[smd_name]
    T, N0, _ = tm.forward(p, tuple(smd.location), drop=tn.SMD_DROP)
    c = ng.nodes.new("GeometryNodeGroup")
    c.node_tree = control
    c.name = c.label = CONTROL_NODE + tag
    c.location = (at.x - 300, at.y - 700)
    c.width = 220
    c.inputs["button top"].default_value = tuple(T)
    c.inputs["arch radius"].default_value = p["R"]
    c.inputs["SMD button"].default_value = smd
    for k in PASS:
        c.inputs[k].default_value = val[k]
        c.inputs["original " + k].default_value = val[k]
    c.inputs["original button top"].default_value = tuple(T)
    c.inputs["face normal"].default_value = tuple(N0)
    c.inputs["original face normal"].default_value = tuple(N0)
    c.inputs["original arch radius"].default_value = p["R"]
    for k in ("button rotation", "shift z", "trigger length"):
        c.inputs["original " + k].default_value = val[k]
    for out in c.outputs:
        if out.name in rig_node.inputs:
            ng.links.new(out, rig_node.inputs[out.name])
    # switch: manual (off) / rig (on)
    glob = next(n for n in ng.nodes if getattr(n, "node_tree", None) is bpy.data.node_groups["global outputs"])
    sw = ng.nodes.new("GeometryNodeSwitch")
    sw.input_type = "BUNDLE"
    sw.name = sw.label = SWITCH_NODE + tag
    sw.location = (at.x + 250, at.y - 350)
    out_m, users = source if source else (_sock(man.outputs, "Bundle"), None)
    users = users or [l.to_socket for l in ng.links if l.from_socket == out_m]
    ng.links.new(out_m, _sock(sw.inputs, "False"))
    ng.links.new(_sock(rig_node.outputs, "Bundle"), _sock(sw.inputs, "True"))
    ng.links.new(_sock(glob.outputs, USE_RIG), _sock(sw.inputs, "Switch"))
    for s in users:
        ng.links.new(sw.outputs[0], s)
    return p, T


def face_params(part, buttons=None):
    """Original trigger values -> rot0, tip angle offset o0, tip shear sh0, arch angle a0 and the
    handle's shear angle psi0 (press-face normal = rz(rot) @ rx(o) @ rz(psi) @ +Y, tan psi = sh cos(a - o))."""
    node = bpy.data.node_groups[(buttons or BUTTONS)[part][0]].nodes[ctrl_name(buttons, part)]
    g = lambda n: float(node.inputs["original " + n].default_value)  # noqa: E731
    p = dict(R=g("arch radius"), z=g("shift z"), rot=g("button rotation"), L=g("trigger length"),
             tb=g("top bevel"), h=g("height"), bro=g("button radius offset"), ph=g("button pressed height"),
             xoff=g("x offset"), o=g("tip angle offset"), sh=g("tip shear"))
    _, _, a0 = tm.forward(p, np.zeros(3))
    o0 = float(node.inputs["tip angle offset"].default_value)
    sh0 = float(node.inputs["tip shear"].default_value)
    return dict(rot0=p["rot"], o0=o0, sh0=sh0, a0=float(a0), psi0=math.atan(sh0 * math.cos(a0 - o0)))


# ---------------------------------------------------------------- armature
def build_armature(marks, top_edge_pts, coll):
    data = bpy.data.armatures.new(RIG)
    rig = bpy.data.objects.new(RIG, data)
    coll.objects.link(rig)
    data.display_type = "STICK"
    data.show_names = True
    data.relation_line_position = "HEAD"
    rig.show_in_front = True
    view = bpy.context.view_layer
    for o in view.objects:
        o.select_set(False)
    view.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = data.edit_bones
    P0 = Vector(marks[rc.PALM]["p"])
    root = eb.new(rc.ROOT)
    root.head, root.tail = Vector((0.0, -50.0, 30.0)), Vector((0.0, -50.0, 45.0))
    ps = eb.new(rc.PALM)
    ps.head = P0
    ps.tail = P0 + Vector(marks[rc.PALM]["n"]) * rc.PARAMS["palm_tail_mm"]
    ps.parent = root
    ps.align_roll(Vector((0.0, 0.0, 1.0)))
    for name in rc.FINS + (rc.STAND, rc.THENAR):
        b = eb.new(name)
        b.head = P0
        b.tail = Vector(marks[name]["p"])
        b.parent = root if name == rc.THENAR else ps     # the fins start at the palm swell; thenar is its own handle
        b.align_roll(Vector(marks[name]["n"]))          # local Z = outward surface normal at the tip
    te = eb.new(rc.TOP_EDGE)
    c = Vector(top_edge_pts.mean(0))
    te.head, te.tail = c, c + Vector((0.0, -12.0, 0.0))
    te.parent = root
    te.align_roll(Vector((0.0, 0.0, 1.0)))
    # fin / stand handles at the bone tips (local Y = the outward normal)
    for n in HANDLE_FINS:
        b = eb[n]
        z = Vector(marks[n]["n"]).normalized()        # arrow = the outward surface normal at the lobe tip
        y = (b.tail - b.head).normalized()
        h = eb.new(n + " handle")
        h.head = b.tail.copy()
        h.tail = b.tail + z * 8.0
        h.align_roll(-y)
        h.parent = root                               # every handle on its own (select several to move them together)
        h.use_deform = False
    add_button_bones(eb, root, BUTTONS)
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.lock_scale = (True, True, True)
    pbs = rig.pose.bones
    pbs[rc.ROOT].lock_location = pbs[rc.ROOT].lock_rotation = (True, True, True)
    pbs[rc.TOP_EDGE].lock_location = (True, False, True)
    pbs[rc.TOP_EDGE].lock_rotation = (True, True, True)
    return rig


def add_button_bones(eb, root, buttons):
    """R2/R4: one handle per trigger. Its rest frame IS the original press face (local Y = face normal), so
    rotation 0 = original trigger and Alt+R resets it. The grip skin does not follow the triggers."""
    for part, e in buttons.items():
        t = Vector(bpy.data.node_groups[e[0]].nodes[ctrl_name(buttons, part)].inputs["button top"].default_value)
        f = face_params(part, buttons)
        r0 = f["rot0"]
        h = eb.new(part + " button top")
        h.head, h.tail = t, t + Vector((0.0, 8.0, 0.0))
        face = (Matrix.Rotation(r0, 3, "Z") @ Matrix.Rotation(f["o0"], 3, "X") @ Matrix.Rotation(f["psi0"], 3, "Z"))
        h.matrix = Matrix.Translation(t) @ face.to_4x4()
        h.parent = root
        h.use_deform = False


def _limit(pb, rng, name="stay in range"):
    c = pb.constraints.new("LIMIT_LOCATION")
    c.name = name
    for ax in "xyz":
        setattr(c, f"use_min_{ax}", True)
        setattr(c, f"use_max_{ax}", True)
        setattr(c, f"min_{ax}", -rng)
        setattr(c, f"max_{ax}", rng)
    c.owner_space = "LOCAL"
    c.use_transform_limit = True


def wire_handles(rig, w, marks):
    pbs = rig.pose.bones
    for n in HANDLE_FINS:
        h = pbs[n + " handle"]
        h.lock_rotation = (True, True, True)
        h.custom_shape = w["stand" if n == "stand" else "fin"]
        _limit(h, GRIP_RANGE_MM)
        pb = pbs[n]
        c = pb.constraints.new("STRETCH_TO")          # the lobe tip stays on its handle wherever the palm swell goes
        c.name = "reach the handle"
        c.target, c.subtarget = rig, h.name
        c.rest_length = pb.bone.length
        c.volume = "NO_VOLUME"
        c.keep_axis = "SWING_Y"
        pb.lock_location = pb.lock_rotation = (True, True, True)
    for n, key in ((rc.PALM, "palm"), (rc.THENAR, "thenar")):
        pb = pbs[n]
        pb.lock_rotation = (True, True, True)
        pb.custom_shape = w[key]
        _limit(pb, GRIP_RANGE_MM)
        if n == rc.THENAR:
            pb.custom_shape_translation = (0.0, pb.bone.length, 0.0)   # drawn at the thenar end
            # the bone's Z is the normal squared to the bone; turn the widget so its arrow is the true surface normal
            nl = pb.bone.matrix_local.to_3x3().inverted() @ Vector(marks[n]["n"]).normalized()
            pb.custom_shape_rotation_euler = Vector((0.0, 0.0, 1.0)).rotation_difference(nl).to_euler()
    wire_buttons(rig, w, BUTTONS)


def wire_buttons(rig, w, buttons):
    pbs = rig.pose.bones
    for part in buttons:
        # One handle: G moves the press face, R tilts it (X = tilt, Z = sideways tilt; Y = spin, locked).
        # It rests at rotation 0 = the original face, so Alt+G / Alt+R give back the original trigger.
        pb = pbs[part + " button top"]
        pb.custom_shape = w["button"]
        pb.rotation_mode = "ZYX"
        pb.lock_rotation = (False, True, False)
        _limit(pb, BUTTON_RANGE_MM, "stay near the switch")
    for pb in pbs:
        pb.use_custom_shape_bone_size = False
        if pb.custom_shape is not None:
            pb.custom_shape_wire_width = 2.5


def _driver(owner, path, index, expr, variables):
    fc = owner.driver_add(path, index) if index is not None else owner.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    d.expression = expr
    for name, kind, setup in variables:
        v = d.variables.new()
        v.name, v.type = name, kind
        setup(v.targets[0])
    return d


def add_button_drivers(rig, buttons=None):
    """R2/R4 handle -> 'button top control' inputs. Simple expressions only (no Python drivers),
    written as original + move, so the rest pose gives the original values exactly."""
    pbs = rig.pose.bones
    bpy.context.view_layer.update()
    buttons = buttons or BUTTONS
    for part, e in buttons.items():
        grp, (lo, hi) = e[0], e[2]
        node = bpy.data.node_groups[grp].nodes[ctrl_name(buttons, part)]
        pb = pbs[part + " button top"]
        r0 = float(node.inputs["arch radius"].default_value)
        pb["arch radius"] = r0
        pb.id_properties_ui("arch radius").update(min=lo, max=hi, soft_min=lo, soft_max=hi, step=50, precision=2,
                                                  default=r0, description=f"radius of the {part} trigger arch, mm (default {r0:g})")
        sock = node.inputs["button top"]
        T0 = [float(x) for x in sock.default_value]
        H0 = rig.matrix_world @ pb.head
        for i, ax in enumerate("XYZ"):
            def tgt(t, ax=ax):
                t.id, t.bone_target = rig, pb.name
                t.transform_type, t.transform_space = "LOC_" + ax, "WORLD_SPACE"
            _driver(sock, "default_value", i, f"{T0[i]!r} + (top - {float(H0[i])!r})", [("top", "TRANSFORMS", tgt)])
        # The handle's local Y is the press face. Its rest frame is the original face M = rz(rot0) rx(o0) rz(psi0)
        # and it turns by euler ZYX with Y locked (R = rx(x) rz(z)), so its world Y is, up to length,
        #   M (-tan z, cos x, sin x).
        # That direction goes to the control node's 'face normal': the trigger keeps it wherever the top moves
        # (the node works out tip angle offset / tip shear). At rotation 0 the original value is used exactly.
        f = face_params(part, buttons)
        M = Matrix.Rotation(f["rot0"], 3, "Z") @ Matrix.Rotation(f["o0"], 3, "X") @ Matrix.Rotation(f["psi0"], 3, "Z")
        k = lambda v: format(v, ".12g")  # noqa: E731
        N0 = [float(v) for v in node.inputs["original face normal"].default_value]

        def rot(i):
            def s_(t):
                t.id, t.data_path = rig, f'pose.bones["{pb.name}"].rotation_euler[{i}]'
            return s_
        vs = [("x", "SINGLE_PROP", rot(0)), ("z", "SINGLE_PROP", rot(2))]
        for i in range(3):
            r = M[i]
            e = f"({k(-r[0])}*tan(z)+{k(r[1])}*cos(x)+{k(r[2])}*sin(x)) if abs(x)+abs(z)>0 else {N0[i]!r}"
            assert len(e) < 256, e
            _driver(node.inputs["face normal"], "default_value", i, e, vs)

        def rad(t, pb=pb):
            t.id, t.data_path = rig, f'pose.bones["{pb.name}"]["arch radius"]'
        d = _driver(node.inputs["arch radius"], "default_value", None, "radius", [("radius", "SINGLE_PROP", rad)])
        d.type = "AVERAGE"


def bone_collections(rig, parts=()):
    arm = rig.data
    groups = {
        "grip shape (drag these)": ["palm swell", "fin middle handle", "fin ring handle", "fin pinky handle",
                                    "stand handle", "thenar surface"],
        "buttons (drag these)": ["R2 button top", "R4 button top"],
        "sticks and bumpers (drag these)": list(parts),
        "mechanics (do not touch)": ["grip root", "fin middle", "fin ring", "fin pinky", "stand", "top back edge"],
    }
    for name, bones in groups.items():
        c = arm.collections.new(name)
        for b in bones:
            c.assign(arm.bones[b])
        c.is_visible = not name.startswith("mechanics")
    cols = {"palm swell": "THEME01", "fin middle handle": "THEME03", "fin ring handle": "THEME04",
            "fin pinky handle": "THEME09", "stand handle": "THEME07", "thenar surface": "THEME06",
            "R2 button top": "THEME05", "R4 button top": "THEME05"}
    cols.update({b: "THEME02" for b in parts})
    for b, p in cols.items():
        arm.bones[b].color.palette = p


def store_rest(rig, variant="GripV", groups=None):
    """The neutral pose (= original GripV), for the panel's reset buttons and the shape presets."""
    P = {}
    for pb in rig.pose.bones:
        e = {"loc": list(pb.location), "rot": list(pb.rotation_euler)}
        for k in pb.keys():
            if isinstance(pb[k], float):
                e[k] = float(pb[k])
        P[pb.name] = e
    rig["rest_pose"] = json.dumps(P)
    rig["variant"] = variant
    groups = BUTTONS if groups is None else groups
    rig["trigger groups"] = json.dumps({p: e[0] for p, e in groups.items()})
    rig["trigger controls"] = json.dumps({p: ctrl_name(groups, p) for p in groups})
    rig["max press angle"] = MAX_PRESS_DEG
    rig.id_properties_ui("max press angle").update(min=5.0, max=60.0, default=MAX_PRESS_DEG,
                                                    description="press angle above this shows TOO STEEP")


# ---------------------------------------------------------------- mock-up
def build_mockup(parent_coll):
    coll = bpy.data.collections.new(MOCK_COLL)
    parent_coll.children.link(coll)
    ng = bpy.data.node_groups.new("case rig mock-up whole", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    L = ng.links
    go = _node(ng, "NodeGroupOutput", (900, 0))
    bv = _node(ng, "GeometryNodeGroup", (-400, 200))
    bv.node_tree = bpy.data.node_groups["basemesh variant"]
    join = _node(ng, "GeometryNodeJoinGeometry", (0, 0))
    for i, name in enumerate(MOCK_PARTS):
        ob = bpy.data.objects.get(name)
        if ob is None:
            log("mock-up: no object", name)
            continue
        oi = _node(ng, "GeometryNodeObjectInfo", (-400, -120 * i), transform_space="RELATIVE")
        oi.inputs["Object"].default_value = ob
        oi.label = name
        L.new(_sock(oi.outputs, "Geometry"), join.inputs[0])
    real = _node(ng, "GeometryNodeRealizeInstances", (200, 0))
    L.new(join.outputs[0], real.inputs[0])
    boo = _node(ng, "GeometryNodeMeshBoolean", (450, 100), operation="UNION", solver="MANIFOLD")
    L.new(bv.outputs[0], boo.inputs[1])
    L.new(real.outputs[0], boo.inputs[1])
    L.new(boo.outputs[0], go.inputs[0])

    def obj(name, group, bottom=None):
        ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
        coll.objects.link(ob)
        m = ob.modifiers.new(group.name, "NODES")
        m.node_group = group
        if bottom is not None:
            for it in group.interface.items_tree:
                if it.item_type == "SOCKET" and it.in_out == "INPUT" and it.name == "bottom":
                    getattr(m.properties.inputs, it.identifier).value = bool(bottom)
        return ob
    whole = obj("mock-up whole", ng)
    half = bpy.data.node_groups.new("case rig mock-up half", "GeometryNodeTree")
    half.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s = half.interface.new_socket("bottom", in_out="INPUT", socket_type="NodeSocketBool")
    s.default_value = False
    half.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = _node(half, "NodeGroupInput", (-600, 0))
    go = _node(half, "NodeGroupOutput", (400, 0))
    oi = _node(half, "GeometryNodeObjectInfo", (-400, 100), transform_space="RELATIVE")
    oi.inputs["Object"].default_value = whole
    cut = _node(half, "GeometryNodeGroup", (0, 0))
    cut.node_tree = bpy.data.node_groups["cut basemesh"]       # the case's own top/bottom split (Z = 40)
    half.links.new(_sock(oi.outputs, "Geometry"), _sock(cut.inputs, "Mesh 1"))
    half.links.new(_sock(gi.outputs, "bottom"), _sock(cut.inputs, "bottom"))
    half.links.new(_sock(cut.outputs, "Geometry"), go.inputs[0])
    obj("mock-up top", half, bottom=False)
    obj("mock-up bottom", half, bottom=True)
    whole.hide_viewport = True
    whole.hide_render = True
    coll.hide_viewport = True                      # the booleans only run when you show the mock-up
    coll.hide_render = True
    return coll


# ---------------------------------------------------------------- stick hole preview
HOLE_PREVIEW = "case rig stick hole preview"


def add_hole_preview(sc, coll, basemesh_coll):
    """'<scene> grip with stick holes': the rigged basemesh (what 'basemesh variant' gives, so it follows the
    handles and the variant / style) minus the case's own stick cutouts (group 'sticks cutouts', the ones
    'top bools' cuts with), so the stick hole handles show their effect. Nothing reads it, so exports don't
    change. In this scene the plain basemesh collection is hidden (eye only; it still evaluates)."""
    ng = bpy.data.node_groups.get(HOLE_PREVIEW)
    if ng is None:
        ng = bpy.data.node_groups.new(HOLE_PREVIEW, "GeometryNodeTree")
        ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        go = _node(ng, "NodeGroupOutput", (600, 0))
        bv = _node(ng, "GeometryNodeGroup", (-300, 100))
        bv.node_tree = bpy.data.node_groups["basemesh variant"]
        cut = _node(ng, "GeometryNodeGroup", (-300, -100))
        cut.node_tree = bpy.data.node_groups["sticks cutouts"]
        boo = _node(ng, "GeometryNodeMeshBoolean", (200, 0), operation="DIFFERENCE", solver="EXACT")
        ng.links.new(bv.outputs[0], _sock(boo.inputs, "Mesh 1"))
        ng.links.new(cut.outputs[0], _sock(boo.inputs, "Mesh 2"))
        ng.links.new(_sock(boo.outputs, "Mesh"), go.inputs[0])
    name = sc.name.replace(" rig", "") + " grip with stick holes"
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
    coll.objects.link(ob)
    m = ob.modifiers.new(HOLE_PREVIEW, "NODES")
    m.node_group = ng
    for vl in sc.view_layers:
        lc = next((c for c in vl.layer_collection.children if c.collection.name == basemesh_coll), None)
        if lc is not None:
            lc.hide_viewport = True
    return ob


# ---------------------------------------------------------------- scene, panel, add-ons
def make_scene(coll, src_name=SRC_SCENE, name=SCENE, show=SHOW_COLLS):
    """'GripV rig': a linked copy of the GripV scene (same collections and settings, nothing copied)
    holding only the collections in SHOW_COLLS plus the 'case rig' collection."""
    src = bpy.data.scenes[src_name]
    bpy.context.window.scene = src
    names = {s.name for s in bpy.data.scenes}
    bpy.ops.scene.new(type="LINK_COPY")
    sc = next(s for s in bpy.data.scenes if s.name not in names)
    sc.name = name
    sc.collection.children.link(coll)
    # Olex's export add-ons treat a scene with presets as a controller and write its JSON next to the file:
    # the rig scene has none of its own (export the rigged grip from GripV with 'use rig' on)
    if hasattr(sc, "batch_stl_presets"):
        sc.batch_stl_presets.clear()
        sc.batch_stl_save_json = False
    if hasattr(sc, "orca_reload"):
        sc.orca_reload.projects.clear()
        sc.orca_reload.save_json = False

    # Only the grip, triggers, bumpers and the rig are linked into this scene (the rest stay in GripV only;
    # unlinking from this scene deletes nothing). A collection inside another one is linked directly.
    keep = {n: bpy.data.collections[n] for n in show}
    for ch in list(sc.collection.children):
        if ch != coll:
            sc.collection.children.unlink(ch)
    for n in show:
        sc.collection.children.link(keep[n])
    for o in list(sc.collection.objects):
        sc.collection.objects.unlink(o)
    for vl in sc.view_layers:
        for lc in vl.layer_collection.children:
            lc.exclude = False
    bpy.context.window.scene = sc
    return sc


def install_ui():
    src = open(os.path.join(HERE, "case_rig_ui.py")).read()
    t = bpy.data.texts.new(UI_TEXT)
    t.write(src)
    t.use_module = True                      # registers on load when the file is trusted


def enable_extensions():
    """Turn on the add-ons Grip.blend is made with, so their file data and save handlers behave as in
    Olex's Blender (their presets land next to the saved file)."""
    import addon_utils
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=EXTENSIONS_DIR, source="USER")
    for m in EXTENSIONS:
        addon_utils.enable("bl_ext.grip_repo." + m, default_set=True)
        log("add-on", m, "on" if addon_utils.check("bl_ext.grip_repo." + m)[1] else "MISSING")


# ---------------------------------------------------------------- main
def main():
    a = args()
    out = os.path.abspath(a.grip if a.in_place else a.out)
    if not a.in_place:
        assert out != os.path.abspath(GRIP_BLEND), "use --in-place to write blender/Grip.blend"
    if not a.no_extensions:
        enable_extensions()
    bpy.ops.wm.open_mainfile(filepath=a.grip)
    assert RIG not in bpy.data.objects and SCENE not in bpy.data.scenes, "this file already has the case rig"
    cage = bpy.data.objects[CAGE]
    gpn = bpy.data.node_groups["global"].nodes["global parameters"]
    variant = gpn.inputs["variant"].default_value
    gpn.inputs["variant"].default_value = "GripV"            # measure on GripV; put back below

    add_use_rig_switch()
    A, S0, co, trig, bat, bvh = measure(cage)
    zone = rc.zone_mesh()
    cz, infl, oz = rc.zone_pins(co, A, S0, zone)
    top = rc.top_face(co)
    top_edge = top & ~cz
    bat_lo = np.array([0.0, bat[:, 1].min(), bat[:, 2].min()])
    bat_hi = np.array([np.abs(bat[:, 0]).max(), bat[:, 1].max(), bat[:, 2].max()])
    bat_pin = rc.battery_pins(co, bat_lo, bat_hi, rc.PARAMS["battery_margin_mm"])
    pinned = cz | infl | bat_pin
    marks = {k: v for k, v in json.load(open(os.path.join(HERE, "gripv_rig_points.json"))).items() if k != "about"}
    surface_normals(marks, bvh, cage.matrix_world)
    W, free = rc.compute_weights(co, marks, pinned | top_edge, trig, top_edge)
    mask = rc.axis_mask(co, pinned & ~top_edge, top_edge)
    log("pins: zone", int(cz.sum()), "reach into zone", int((infl & ~top_edge).sum()), "top back edge",
        int(top_edge.sum()), "battery extra", int((bat_pin & ~cz & ~infl).sum()), "free", int((~pinned).sum()))

    solve = tn.build_solve()
    control = tn.build_control(solve)
    for part in BUTTONS:
        add_trigger_rig(part, control)

    start_scene = bpy.context.window.scene
    coll = bpy.data.collections.new(COLL)
    sc = make_scene(coll)                          # the rig is built in its own scene
    add_hole_preview(sc, coll, "basemesh GripV")
    rig = build_armature(marks, co[top_edge], coll)
    zme = bpy.data.meshes.new(ZONE_OBJ)
    zme.from_pydata(zone[0].tolist(), [], zone[1].tolist())
    zob = bpy.data.objects.new(ZONE_OBJ, zme)
    coll.objects.link(zob)
    zob.display_type = "WIRE"
    zob.hide_render = zob.hide_select = True
    w = make_widgets(coll)
    write_groups(cage, W)
    write_mask(cage, mask)
    stack = install_modifiers(cage, rig)
    log("basemesh GripV modifiers", stack)
    wire_handles(rig, w, marks)
    add_button_drivers(rig)
    import build_case_rig_parts as parts
    made = parts.build(rig, parts.GRIPV)
    parts.widgets(rig, parts.part_widgets(w["fin"].users_collection[0]), made)
    bone_collections(rig, made)
    store_rest(rig)
    build_mockup(coll)
    import build_case_rig_x
    for style in build_case_rig_x.STYLES:
        build_case_rig_x.build(control, w, style)
    install_ui()
    rig.select_set(False)
    bpy.context.window.scene = start_scene
    gpn.inputs["variant"].default_value = variant
    info = {"pins": {"cage_vertices": int(len(co)), "in_zone": int(cz.sum()),
                     "reach_into_zone": int((infl & ~top_edge).sum()), "top_back_edge": int(top_edge.sum()),
                     "free": int((~pinned).sum())},
            "params": rc.PARAMS, "modifiers": stack}
    rig["case_rig_info"] = json.dumps(info)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
    log("saved", out, "scene", sc.name)


if __name__ == "__main__":
    main()
