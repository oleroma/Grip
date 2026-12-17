"""build_case_rig_parts.py: GripV stick and bumper handles. Called by build_case_rig.py.

Same pattern as the triggers: the parameters node a part reads stays the manual one; a copy of it,
'<node> (rig)', gets simple drivers from the handles, and a switch on the global 'use rig' picks which one
the part uses. Nothing inside the part's node groups changes. At rest every handle gives the original
value exactly.

Handles (bones in the 'case rig' armature, every one on its own, one or two axes each):
  StickR / StickL top        G Z         stick height            (basic stick parameters)
  StickR / StickL top edge   G sideways  stick top radius        (basic stick parameters; rides on the top)
  StickR / StickL hole edge  G sideways  hole radius in the case (advanced stick parameters)
  R1 button                  G X / G Y   button front shift X / button height (R1L1 lever parameters;
                                         L1 mirrors)
"""
import json

import bpy
from mathutils import Vector

import build_case_rig as bcr

STICKS = {"StickR": "GripV stick R parameters", "StickL": "GripV stick L parameters"}
BUMPER_GROUP, BUMPER_NODE = "GripV lever R1L1", "R1L1 lever parameters"
RIG_SUFFIX = " (rig)"
SWITCH = "use rig: "
RANGE_MM = 8.0


def rig_copy(group, node_name):
    """'<node> (rig)' next to the manual node (same values, same input links) and a 'use rig' switch that
    takes over everything the manual node's Bundle fed. Returns the copy."""
    ng = bpy.data.node_groups[group]
    man = ng.nodes[node_name]
    at = bcr._abs_location(man)
    cp = ng.nodes.new("GeometryNodeGroup")
    cp.node_tree = man.node_tree
    cp.name = cp.label = node_name + RIG_SUFFIX
    cp.location = (at.x, at.y - 600)
    cp.width = man.width
    for sm, sr in zip(man.inputs, cp.inputs):
        if hasattr(sm, "default_value") and not sm.is_linked:
            sr.default_value = sm.default_value
    for l in list(ng.links):
        if l.to_node == man:
            ng.links.new(l.from_socket, next(s for s in cp.inputs if s.identifier == l.to_socket.identifier))
    glob = next((n for n in ng.nodes if getattr(n, "node_tree", None) is bpy.data.node_groups["global outputs"]),
                None)
    if glob is None:
        glob = ng.nodes.new("GeometryNodeGroup")
        glob.node_tree = bpy.data.node_groups["global outputs"]
        glob.location = (at.x - 250, at.y - 900)
    sw = ng.nodes.new("GeometryNodeSwitch")
    sw.input_type = "BUNDLE"
    sw.name = sw.label = SWITCH + node_name
    sw.location = (at.x + 300, at.y - 300)
    out_m = bcr._sock(man.outputs, "Bundle")
    users = [l.to_socket for l in ng.links if l.from_socket == out_m]
    for l in [l for l in ng.links if l.from_socket == out_m]:
        ng.links.remove(l)                    # multi-input sockets (Join Bundle) keep old links otherwise
    ng.links.new(out_m, bcr._sock(sw.inputs, "False"))
    ng.links.new(bcr._sock(cp.outputs, "Bundle"), bcr._sock(sw.inputs, "True"))
    ng.links.new(bcr._sock(glob.outputs, bcr.USE_RIG), bcr._sock(sw.inputs, "Switch"))
    for s in users:
        ng.links.new(sw.outputs[0], s)
    return cp


def drive(node, socket, rig, bone, axis, sign=1.0):
    """socket = original + sign * the bone's move along one of its own axes (mm)."""
    sock = node.inputs[socket]
    v0 = float(sock.default_value)

    def tgt(t):
        t.id, t.data_path = rig, f'pose.bones["{bone}"].location[{axis}]'
    s = "+" if sign > 0 else "-"
    bcr._driver(sock, "default_value", None, f"{v0!r} {s} d", [("d", "SINGLE_PROP", tgt)])


def measure():
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for name in list(STICKS) + ["R1"]:
        V, _ = bcr.eval_mesh(bpy.data.objects[name], dg)
        out[name] = V
    cage, _ = bcr.eval_mesh(bpy.data.objects[bcr.CAGE], dg)
    out["top z"] = float(cage[:, 2].max())
    return out


def build(rig):
    M = measure()
    nodes = {}
    for stick, grp in STICKS.items():
        nodes[stick] = (rig_copy(grp, "basic stick parameters"), rig_copy(grp, "advanced stick parameters"))
    lever = rig_copy(BUMPER_GROUP, BUMPER_NODE)

    view = bpy.context.view_layer
    view.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones
    root = eb[bcr.rc.ROOT]
    made = []

    def bone(name, head, parent=root):
        b = eb.new(name)
        b.head, b.tail = Vector(head), Vector(head) + Vector((0.0, 0.0, 6.0))
        b.align_roll(Vector((0.0, 1.0, 0.0)))          # bone points up; axis_of() finds which local axis is which
        b.parent = parent
        b.use_deform = False
        made.append(name)
        return b
    for stick, (basic, adv) in nodes.items():
        V = M[stick]
        c = (V[:, :2].min(0) + V[:, :2].max(0)) / 2
        out = 1.0 if c[0] > 0 else -1.0                # outward, away from the middle
        rt = float(basic.inputs["stick top radius"].default_value)
        rh = float(adv.inputs["hole radius"].default_value)
        top = bone(stick + " top", (c[0], c[1], float(V[:, 2].max())))
        bone(stick + " top edge", (c[0] + out * rt, c[1], float(V[:, 2].max()) - 1.5), top)
        bone(stick + " hole edge", (c[0] + out * rh, c[1], M["top z"]))
    R = M["R1"]
    bone("R1 button", (float(R[:, 0].max()) - 4.0, float(R[:, 1].max()), float(R[:, 2].mean())))
    bpy.ops.object.mode_set(mode="OBJECT")

    pbs = rig.pose.bones
    for n in made:
        pb = pbs[n]
        pb.rotation_mode = "XYZ"
        pb.lock_rotation = pb.lock_scale = (True, True, True)
        pb.custom_shape = None
        bcr._limit(pb, RANGE_MM)
        pb.use_custom_shape_bone_size = False

    def axis_of(pb, world):
        """index and sign of the pose bone's local axis that lies along the world axis."""
        m = pb.bone.matrix_local.to_3x3()
        cols = [m.col[i] for i in range(3)]
        i = max(range(3), key=lambda k: abs(cols[k].dot(world)))
        return i, (1.0 if cols[i].dot(world) > 0 else -1.0)

    X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
    for stick, (basic, adv) in nodes.items():
        out = 1.0 if pbs[stick + " top"].head.x > 0 else -1.0
        for b, world, node, sock, sgn in ((stick + " top", Z, basic, "stick height", 1.0),
                                          (stick + " top edge", X, basic, "stick top radius", out),
                                          (stick + " hole edge", X, adv, "hole radius", out)):
            pb = pbs[b]
            i, s = axis_of(pb, world)
            lock = [True, True, True]
            lock[i] = False
            pb.lock_location = lock
            drive(node, sock, rig, b, i, s * sgn)
            pb["ui"] = json.dumps({str(i): sock})          # the panel's slider label
    pb = pbs["R1 button"]
    lock = [True, True, True]
    ui = {}
    for world, sock in ((X, "button front shift X"), (Y, "button height")):
        i, s = axis_of(pb, world)
        lock[i] = False
        drive(lever, sock, rig, "R1 button", i, s)
        ui[str(i)] = sock + " (L1 mirrors)"
    pb.lock_location = lock
    pb["ui"] = json.dumps(ui)
    return made


def widgets(rig, w, made):
    pbs = rig.pose.bones
    for n in made:
        pbs[n].custom_shape = w["part"] if not n.endswith("edge") else w["edge"]
        pbs[n].custom_shape_wire_width = 2.5


def part_widgets(coll):
    return {"part": bcr.widget("WGT part handle", bcr.ball(2.5) + [bcr.square(6.0, "z")], coll),
            "edge": bcr.widget("WGT radius handle", bcr.ball(1.8), coll)}

