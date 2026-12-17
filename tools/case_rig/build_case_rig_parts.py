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
  R1 button X                G X         button front shift X (R1L1 lever parameters; L1 mirrors)
  R1 button height           G Y         button height        (R1L1 lever parameters; L1 mirrors)
                                         Both sit on the centre of the button's face.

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


SCALE_RANGE = (0.5, 2.0)                # radius circles scale between these


def build(rig, cfg):
    """Handles (in the rig's own armature, each on its own):
      <stick> top          arrow pointing up at the stick top: G = stick height
      <stick> top radius   circle on the stick top's edge: S = stick top radius (original x scale);
                           child of '<stick> top', so it follows the height
      <stick> hole radius  circle on the hole's edge in the case: S = hole radius
      R1 button X          on the middle of the bumper's face: two-sided arrow along X, G = button front shift X
      R1 button height     same place: arrow along Y, G = button height. L1 mirrors both."""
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
    radius = {}

    def bone(name, head, parent=root):
        b = eb.new(name)
        b.head, b.tail = Vector(head), Vector(head) + Vector((0.0, 0.0, 6.0))
        b.align_roll(Vector((0.0, 1.0, 0.0)))          # bone points up (local Y = world Z), local Z = world Y
        b.parent = parent
        b.use_deform = False
        made.append(name)
        return b
    for stick, (basic, adv) in nodes.items():
        V = M[stick][0]
        c = (V[:, :2].min(0) + V[:, :2].max(0)) / 2
        top_z = float(V[:, 2].max())
        rt = float(basic.inputs["stick top radius"].default_value)
        rh = float(adv.inputs["hole radius"].default_value)
        top = bone(stick + " top", (c[0], c[1], top_z))
        bone(stick + " top radius", (c[0], c[1], top_z - 1.5), parent=top)   # rides up/down with the height
        bone(stick + " hole radius", (c[0], c[1], surface_z(M["cage"], float(c[0]), float(c[1]))))
        radius[stick + " top radius"], radius[stick + " hole radius"] = rt, rh
    fc = face_centre(*M["R1"])                         # both on the middle of the bumper's face
    bone("R1 button X", fc)
    bone("R1 button height", fc)
    bpy.ops.object.mode_set(mode="OBJECT")

    pbs = rig.pose.bones
    for n in made:
        pb = pbs[n]
        pb.rotation_mode = "XYZ"
        pb.lock_rotation = pb.lock_scale = pb.lock_location = (True, True, True)
        pb.custom_shape = None
        pb.use_custom_shape_bone_size = False
        if n in radius:
            pb.lock_scale = (False, True, False)        # S scales the circle in its own plane
            c = pb.constraints.new("LIMIT_SCALE")
            c.name = "stay in range"
            for ax in "xz":
                setattr(c, f"use_min_{ax}", True)
                setattr(c, f"use_max_{ax}", True)
                setattr(c, f"min_{ax}", SCALE_RANGE[0])
                setattr(c, f"max_{ax}", SCALE_RANGE[1])
            c.owner_space = "LOCAL"
            c.use_transform_limit = True
        else:
            bcr._limit(pb, RANGE_MM)

    def axis_of(pb, world):
        """index and sign of the pose bone's local axis that lies along the world axis."""
        m = pb.bone.matrix_local.to_3x3()
        cols = [m.col[i] for i in range(3)]
        i = max(range(3), key=lambda k: abs(cols[k].dot(world)))
        return i, (1.0 if cols[i].dot(world) > 0 else -1.0)

    X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
    for stick, (basic, adv) in nodes.items():
        pb = pbs[stick + " top"]
        i, sg = axis_of(pb, Z)
        lock = [True, True, True]
        lock[i] = False
        pb.lock_location = lock
        drive(basic, "stick height", rig, pb.name, i, sg)
        pb["ui"] = json.dumps({str(i): "stick height"})          # the panel's slider label
        pb["show"] = json.dumps([[basic.id_data.name, basic.name, "stick height", "mm"]])   # viewport label
        for b, node, sock in ((stick + " top radius", basic, "stick top radius"),
                              (stick + " hole radius", adv, "hole radius")):
            sk = node.inputs[sock]
            r0 = float(sk.default_value)

            def tgt(t, b=b):
                t.id, t.data_path = rig, f'pose.bones["{b}"].scale[0]'
            bcr._driver(sk, "default_value", None, f"{r0!r} * s", [("s", "SINGLE_PROP", tgt)])
            pbs[b]["ui"] = json.dumps({"s": sock})
            pbs[b]["show"] = json.dumps([[node.id_data.name, node.name, sock, "mm"]])
    for b, world, sock in (("R1 button X", X, "button front shift X"), ("R1 button height", Y, "button height")):
        pb = pbs[b]
        i, s = axis_of(pb, world)
        lock = [True, True, True]
        lock[i] = False
        pb.lock_location = lock
        drive(lever, sock, rig, b, i, s)
        pb["ui"] = json.dumps({str(i): sock + " (L1 mirrors)"})
        pb["show"] = json.dumps([[lever.id_data.name, lever.name, sock, "mm"]])
    rig["part radii"] = json.dumps(radius)
    return made


def widgets(rig, w, made):
    """Arrows for moves, circles on the real edge for radii (one widget per circle: its own radius)."""
    pbs = rig.pose.bones
    radius = json.loads(rig.get("part radii", "{}"))
    coll = w["arrow up"].users_collection[0]
    for n in made:
        pb = pbs[n]
        if n in radius:
            name = f"WGT {rig.name}: {n}"
            pb.custom_shape = bpy.data.objects.get(name) or bcr.widget(name, [bcr.circle(radius[n], "y", 48)], coll)
        elif n == "R1 button X":
            pb.custom_shape = w["bumper X"]
        elif n == "R1 button height":
            pb.custom_shape = w["bumper height"]
        else:
            pb.custom_shape = w["arrow up"]
        pb.custom_shape_wire_width = 2.5


def _flip(part, axis):
    pts, edges = part
    return [tuple(-v if k == axis else v for k, v in enumerate(p)) for p in pts], edges


def part_widgets(coll):
    """Shared shapes. Bone space: Y = up (world Z), X = world -X, Z = world +Y."""
    get = bpy.data.objects.get
    up = get("WGT arrow up") or bcr.widget("WGT arrow up", [bcr.arrow(10.0, 1, 2.5), bcr.circle(1.2, "y")], coll)
    x = bcr.arrow(7.0, 0, 2.0)
    bx = get("WGT bumper X") or bcr.widget("WGT bumper X", [x, _flip(x, 0), bcr.circle(1.5, "z")], coll)
    by = get("WGT bumper height") or bcr.widget("WGT bumper height", [bcr.arrow(7.0, 2, 2.0)], coll)
    return {"arrow up": up, "bumper X": bx, "bumper height": by}


# ---------------------------------------------------------------- value labels (native: Geometry Nodes text)
LABEL_SIZE_MM = 2.6


def _label_group(name, prefix, unit):
    """'<name>': text '<prefix> <value> <unit>' (String to Curves, filled). value is the Value node 'value',
    which a driver keeps equal to the parameter the handle drives."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    go = bcr._node(ng, "NodeGroupOutput", (900, 0))
    val = bcr._node(ng, "ShaderNodeValue", (-600, 0))
    val.name = val.label = "value"
    v2s = bcr._node(ng, "FunctionNodeValueToString", (-400, 0))
    bcr._sock(v2s.inputs, "Decimals").default_value = 2
    L.new(val.outputs[0], bcr._sock(v2s.inputs, "Value"))
    a = bcr._node(ng, "FunctionNodeInputString", (-400, 150))
    a.string = prefix + " "
    b = bcr._node(ng, "FunctionNodeInputString", (-400, -150))
    b.string = " " + unit
    join = bcr._node(ng, "GeometryNodeStringJoin", (-150, 0))
    for src in (a.outputs[0], bcr._sock(v2s.outputs, "String"), b.outputs[0]):
        L.new(src, bcr._sock(join.inputs, "Strings"))
    txt = bcr._node(ng, "GeometryNodeStringToCurves", (100, 0))
    bcr._sock(txt.inputs, "Size").default_value = LABEL_SIZE_MM
    L.new(bcr._sock(join.outputs, "String"), bcr._sock(txt.inputs, "String"))
    real = bcr._node(ng, "GeometryNodeRealizeInstances", (350, 0))
    L.new(bcr._sock(txt.outputs, "Curve Instances"), real.inputs[0])
    fill = bcr._node(ng, "GeometryNodeFillCurve", (600, 0))
    L.new(real.outputs[0], bcr._sock(fill.inputs, "Curve"))
    L.new(bcr._sock(fill.outputs, "Mesh"), go.inputs[0])
    return ng


def labels(rig, coll, made):
    """A text label for every value a handle drives, following the handle (Child Of, no scale, so a scaled
    radius circle doesn't scale its text). Stick labels lie flat (read from the top), bumper labels stand
    facing the front (+Y)."""
    from mathutils import Matrix
    import math
    bpy.context.view_layer.update()
    pbs = rig.pose.bones
    for n in made:
        pb = pbs[n]
        if "show" not in pb:
            continue
        rest = rig.matrix_world @ pb.bone.matrix_local
        head = rest.to_translation()
        for k, (grp, node, sock, unit) in enumerate(json.loads(pb["show"])):
            name = f"{rig.name}: {n}" + (f" ({sock})" if k else "") + " label"
            ng = _label_group(name, sock, unit)
            sk = bpy.data.node_groups[grp].nodes[node].inputs[sock]

            def tgt(t, grp=grp, node=node, sock=sock):
                t.id_type = "NODETREE"
                t.id = bpy.data.node_groups[grp]
                t.data_path = f'nodes["{node}"].inputs["{sock}"].default_value'
            d = bcr._driver(ng.nodes["value"].outputs[0], "default_value", None, "v", [("v", "SINGLE_PROP", tgt)])
            ob = bpy.data.objects.new(name, bpy.data.meshes.new(name))
            coll.objects.link(ob)
            m = ob.modifiers.new("label", "NODES")
            m.node_group = ng
            if n.startswith("R1 button"):               # stands up, read from the front (+Y)
                rot = Matrix.Rotation(math.pi, 4, "Z") @ Matrix.Rotation(math.pi / 2, 4, "X")
                at = head + Vector((-4.0, 2.0, 6.0 if n == "R1 button X" else 2.4))
            else:                                       # flat, read from the top
                rot = Matrix.Identity(4)
                off = {"top": (3.0, 3.0, 3.0), "top radius": (3.0, -1.0, 0.0), "hole radius": (3.0, -5.0, 2.0)}
                key = n.split(" ", 1)[1]
                at = head + Vector(off.get(key, (3.0, 0.0, 0.0)))
            ob.matrix_world = Matrix.Translation(at) @ rot
            c = ob.constraints.new("CHILD_OF")
            c.name = "follow the handle"
            c.target, c.subtarget = rig, n
            c.use_scale_x = c.use_scale_y = c.use_scale_z = False
            c.inverse_matrix = rest.inverted()
            ob.hide_select = True
            ob.hide_render = True
            ob.show_in_front = True                     # readable over the case surface
