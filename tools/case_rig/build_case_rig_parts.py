"""build_case_rig_parts.py: stick and bumper handles for GripV and both GripX styles. Called by
build_case_rig.py (GripV) and build_case_rig_x.py (GripX, once per style).

Same pattern as the triggers: the parameters node a part reads stays the manual one; a copy of it,
'<node> (rig)', gets simple drivers from the handles, and a switch on the global 'use rig' picks which one
the part uses. Nothing inside the part's node groups changes. At rest every handle gives the original
value exactly.

Handles (bones in the 'case rig' armature, every one on its own, one or two axes each):
  StickR / StickL top        G Z         stick height            (basic stick parameters)
  StickR / StickL top edge   G sideways  stick top radius        (basic stick parameters; rides on the top)
  StickR / StickL hole edge  G sideways  hole radius in the case (advanced stick parameters)
  R1 button                  G X / G Y   button front shift X / button height (R1L1 lever parameters;
                                         L1 mirrors). The handle sits on the centre of the button's face.

GripX: the two styles share the stick parameters nodes (the stick type menu picks one set), so each style
gets its own copy, '<node> (rig dualsense)' / '<node> (rig xbox)', and a switch on the global gripD
('style: <node>') picks the copy of the style in use; 'use rig: <node>' then picks manual or rig as on GripV.
Each style has its own bumper parameters node already, so those get a plain '(rig)' copy.
"""
import json

import bpy
from mathutils import Vector

import build_case_rig as bcr

RIG_SUFFIX = " (rig)"
SWITCH = "use rig: "
STYLE_SW = "style: "
RANGE_MM = 8.0
# scene to measure in, global variant / style, the basemesh, sticks {object: (group, basic node, advanced node)},
# bumper (group, node), and the style tag of shared stick nodes (None: not shared)
GRIPV = dict(scene="GripV", variant="GripV", style=None, cage="basemesh GripV",
             sticks={"StickR": ("GripV stick R parameters", "basic stick parameters", "advanced stick parameters"),
                     "StickL": ("GripV stick L parameters", "basic stick parameters", "advanced stick parameters")},
             bumper=("GripV lever R1L1", "R1L1 lever parameters"), share=None)


def _upstream(sock, tree_name):
    """The group node of node tree tree_name that feeds sock (through reroutes and bundles)."""
    seen, todo = set(), [sock]
    while todo:
        for l in todo.pop().links:
            n = l.from_node
            if n.name in seen or " (rig" in n.name:          # never the other style's rig copy
                continue
            seen.add(n.name)
            if getattr(n, "node_tree", None) is not None and n.node_tree.name == tree_name:
                return n
            todo.extend(n.inputs)
    raise KeyError(tree_name)


def gripx_config(style):
    """GripX: the stick parameters the stick type menu has picked, and the bumper node the style uses."""
    import build_case_rig_x as bx
    sticks = {}
    for ob, grp in (("StickR", "GripX stick R parameters"), ("StickL", "GripX stick L parameters")):
        ms = bpy.data.node_groups[grp].nodes["Menu Switch"]
        item = ms.inputs[0].links[0].from_node.value                # the stick type in use
        sock = bcr._sock(ms.inputs, item)
        sticks[ob] = (grp, _upstream(sock, "basic stick parameters").name,
                      _upstream(sock, "advanced stick parameters").name)
    lever = bpy.data.node_groups["GripX lever R1L1"]
    sw = next(n for n in lever.nodes if n.bl_idname == "GeometryNodeSwitch" and n.inputs[0].links
              and n.inputs[0].links[0].from_socket.name == "gripD")
    bumper = bcr._sock(sw.inputs, bx.STYLES[style]["input"]).links[0].from_node.name
    return dict(scene="GripX", variant="GripX", style=style, cage=bx.STYLES[style]["cage"], sticks=sticks,
                bumper=("GripX lever R1L1", bumper), share=style)


def _glob(ng, at):
    glob = next((n for n in ng.nodes if getattr(n, "node_tree", None) is bpy.data.node_groups["global outputs"]),
                None)
    if glob is None:
        glob = ng.nodes.new("GeometryNodeGroup")
        glob.node_tree = bpy.data.node_groups["global outputs"]
        glob.location = (at.x - 250, at.y - 900)
    return glob


def rig_copy(group, node_name, share=None):
    """'<node> (rig)' next to the manual node (same values, same input links) and a 'use rig' switch that
    takes over everything the manual node's Bundle fed. Returns the copy.
    share = style (GripX sticks, one manual node for both styles): the copy is '<node> (rig <style>)'; the
    second style's copy is put next to the first one behind a gripD switch."""
    ng = bpy.data.node_groups[group]
    man = ng.nodes[node_name]
    at = bcr._abs_location(man)
    cp = ng.nodes.new("GeometryNodeGroup")
    cp.node_tree = man.node_tree
    cp.name = cp.label = node_name + (RIG_SUFFIX if share is None else f" (rig {share})")
    cp.location = (at.x, at.y - (600 if share in (None, "dualsense") else 1100))
    cp.width = man.width
    for sm, sr in zip(man.inputs, cp.inputs):
        if hasattr(sm, "default_value") and not sm.is_linked:
            sr.default_value = sm.default_value
    for l in list(ng.links):
        if l.to_node == man:
            ng.links.new(l.from_socket, next(s for s in cp.inputs if s.identifier == l.to_socket.identifier))
    glob = _glob(ng, at)
    sw = ng.nodes.get(SWITCH + node_name)
    if sw is not None:                                 # the other style already has its copy
        assert share is not None, node_name + " already has a rig copy"
        t = bcr._sock(sw.inputs, "True")
        other = t.links[0].from_socket
        ng.links.remove(t.links[0])
        ss = ng.nodes.new("GeometryNodeSwitch")
        ss.input_type = "BUNDLE"
        ss.name = ss.label = STYLE_SW + node_name
        ss.location = (at.x + 150, at.y - 800)
        mine = bcr._sock(cp.outputs, "Bundle")
        d, x = (mine, other) if share == "dualsense" else (other, mine)
        ng.links.new(d, bcr._sock(ss.inputs, "True"))
        ng.links.new(x, bcr._sock(ss.inputs, "False"))
        ng.links.new(bcr._sock(glob.outputs, "gripD"), bcr._sock(ss.inputs, "Switch"))
        ng.links.new(ss.outputs[0], t)
        return cp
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


def measure(cfg):
    """Sticks, bumper and basemesh as the variant / style of cfg evaluates them (in its own scene)."""
    gpn = bpy.data.node_groups["global"].nodes["global parameters"]
    keep = (bpy.context.window.scene, gpn.inputs["variant"].default_value, gpn.inputs["style"].default_value)
    bpy.context.window.scene = bpy.data.scenes[cfg["scene"]]
    gpn.inputs["variant"].default_value = cfg["variant"]
    if cfg["style"]:
        gpn.inputs["style"].default_value = cfg["style"]
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    out = {}
    for name in list(cfg["sticks"]) + ["R1"]:
        out[name] = bcr.eval_mesh(bpy.data.objects[name], dg)
    out["cage"] = bcr.eval_mesh(bpy.data.objects[cfg["cage"]], dg)
    bpy.context.window.scene = keep[0]
    gpn.inputs["variant"].default_value, gpn.inputs["style"].default_value = keep[1], keep[2]
    return out


def face_centre(V, T, out=Vector((0.0, 1.0, 0.0))):
    """Centre of a button's outer face: the area-weighted middle of the triangles facing out (within 35 deg)
    that lie on the outermost layer (within 1.5 mm of the furthest point out)."""
    import numpy as np
    o = np.array(out[:])
    A, B, C = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    cr = np.cross(B - A, C - A)
    area = np.linalg.norm(cr, axis=1) / 2
    n = cr / np.maximum(2 * area, 1e-12)[:, None]
    cen = (A + B + C) / 3
    d = cen @ o
    sel = (n @ o > np.cos(np.radians(35))) & (d > (V @ o).max() - 1.5)
    return Vector(((cen[sel] * area[sel, None]).sum(0) / area[sel].sum()).tolist())


def surface_z(cage, x, y):
    """Height of the basemesh top above (x, y)."""
    from mathutils.bvhtree import BVHTree
    V, T = cage
    bvh = BVHTree.FromPolygons([Vector(v) for v in V.tolist()], T.tolist())
    hit = bvh.ray_cast(Vector((x, y, float(V[:, 2].max()) + 10.0)), Vector((0.0, 0.0, -1.0)))
    return float(hit[0].z) if hit[0] is not None else float(V[:, 2].max())


def build(rig, cfg):
    M = measure(cfg)
    nodes = {}
    for stick, (grp, basic, adv) in cfg["sticks"].items():
        nodes[stick] = (rig_copy(grp, basic, cfg["share"]), rig_copy(grp, adv, cfg["share"]))
    lever = rig_copy(*cfg["bumper"])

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
        V = M[stick][0]
        c = (V[:, :2].min(0) + V[:, :2].max(0)) / 2
        out = 1.0 if c[0] > 0 else -1.0                # outward, away from the middle
        rt = float(basic.inputs["stick top radius"].default_value)
        rh = float(adv.inputs["hole radius"].default_value)
        top = bone(stick + " top", (c[0], c[1], float(V[:, 2].max())))
        bone(stick + " top edge", (c[0] + out * rt, c[1], float(V[:, 2].max()) - 1.5), top)
        hx = float(c[0] + out * rh)
        bone(stick + " hole edge", (hx, c[1], surface_z(M["cage"], hx, float(c[1]))))
    bone("R1 button", face_centre(*M["R1"]))           # on the middle of the bumper's face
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
    get = bpy.data.objects.get                         # shared by every rig
    return {"part": get("WGT part handle") or bcr.widget("WGT part handle", bcr.ball(2.5) + [bcr.square(6.0, "z")],
                                                         coll),
            "edge": get("WGT radius handle") or bcr.widget("WGT radius handle", bcr.ball(1.8), coll)}

