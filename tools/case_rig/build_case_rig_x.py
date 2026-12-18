"""build_case_rig_x.py: the GripX part of the case rig, one rig per style (DualSense, Xbox). Called by
build_case_rig.py.

Same rules as the GripV rig: each style has its own scene ('GripX dualsense rig', 'GripX xbox rig') and
armature ('case rig X dualsense', 'case rig X xbox'), the one global 'use rig' switch (off = GripX exactly as
modelled), and at rest every handle gives the original, bit for bit.

Handles:
  handle tip     ball where the handle's axis (through its centre of mass) leaves the handle end. The handle
                 swings about the axis's upper end (the handle's centre of mass) to reach the ball: left / right =
                 splay, up / down = swing, along the axis = longer / shorter. The other side mirrors.
  handle front   the front face of the handle (under the triggers). R tilts it forward / back about the
                 point where it leaves the top shell.
  R2 / R4        the same trigger handles as GripV (the face always points where the handle points).
Never moves: the flat top and everything above Z_PIN_MM, and the middle of the body (|x| < X_PIN_MM,
which holds the battery).
"""
import json
import math

import bpy
import numpy as np
from mathutils import Vector

import build_case_rig as bcr

SRC_SCENE = "GripX"
PARTS_SHOWN = ("caps", "buttons", "triggers", "bumpers", "sticks", "dpad stick", "scrollwheel")
ROOT, HANDLE, TIP, FRONT, WIDTH = "grip root", "handle", "handle tip", "handle front", "handle width"
MOD_WIDTH = "case rig width"
STYLE_SWITCH = "Switch"                 # in GripX R2/R4 parameters: global gripD picks True = DualSense trigger
STYLES = {
    # style: cage, armature (and its collection), scene, basemesh collection shown, style switch input, tag
    # axis: 'solid' = main direction of the whole handle solid; 'slices' = line through the middles of the
    # handle's cross sections below the top shell (the Xbox handle leans out, the whole solid pulls it off)
    "dualsense": dict(cage="basemesh_D_style", rig="case rig X dualsense", scene="GripX dualsense rig",
                      basemesh="basemesh dualsense style", input="True", tag="", axis="solid"),
    "xbox": dict(cage="basemesh_X_style", rig="case rig X xbox", scene="GripX xbox rig",
                 basemesh="basemesh xbox style", input="False", tag=" (xbox)", axis="slices"),
}


def buttons_of(style):
    tag = STYLES[style]["tag"]
    return {"R2": ("GripX R2 parameters", "R2_pcb_button", (15.0, 80.0), bcr.CONTROL_NODE + tag),
            "R4": ("GripX R4 parameters", "R4_pcb_button", (15.0, 200.0), bcr.CONTROL_NODE + tag)}

HANDLE_TOP_Z_MM = 58.5                  # the handle's solid (for its axis): all of it, up to the flat top
Z_PIN_MM = 57.0                         # at and above this nothing moves (flat top at 58)
Z_FREE_MM = 45.0                        # below this the handle bends freely (its whole height bends as one)
X_PIN_MM = 28.0                         # |x| below this never moves (battery: |x| <= 19.3)
X_FREE_MM = 44.0
FRONT_BACK_Y, FRONT_Y = -50.0, -25.0    # the front face handle takes over from FRONT_BACK_Y to FRONT_Y ...
FRONT_TOP_Z, FRONT_LOW_Z = 42.0, 32.0   # ... and below FRONT_TOP_Z
BEND_START_MM = -6.0                    # the bend starts this far in front of the pivot (along the axis) ...
BEND_LEN_MM = 42.0                      # ... and is complete this far further back: a long, even bend, no fold
WIDTH_RANGE_MM = 15.0
WIDTH_START_MM = 60.0                   # the width fades out this far in front of the pivot (at the shoulder)
WIDTH_SIDE_MM = 14.0                    # the outer side of the handle: from the axis out to this (full weight)
SEAM_Z_MM = 40.0                        # cross sections for the 'slices' axis: below the top shell
TIP_RANGE_MM = 20.0
FRONT_TURN_DEG = 25.0


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def cage_points(cage):
    me = cage.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    M = np.array(cage.matrix_world)
    return co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]


def handle_axis(V, T, method="solid"):
    """The handle's own axis, through its centre of mass. Returns (pivot, tip, centre); the tip is where the
    axis leaves the surface at the handle end.
    solid: main direction of the handle's solid (inside points, right handle, up to the flat top); pivot =
    its centre of mass.
    slices: the line through the middles of the handle's cross sections (every 3 mm along y, below the top
    shell, behind the body); pivot = the point of that line level with the whole solid's centre of mass."""
    from mathutils.bvhtree import BVHTree
    bvh = BVHTree.FromPolygons([Vector(v) for v in V.tolist()], T.tolist())
    g = np.mgrid[X_FREE_MM:V[:, 0].max():2.0, V[:, 1].min():V[:, 1].max():2.0, V[:, 2].min():HANDLE_TOP_Z_MM:2.0]
    pts = g.reshape(3, -1).T
    inside = []
    for p in pts:                                       # ray parity along +x
        o, n_hit = Vector(p.tolist()), 0
        d = Vector((1.0, 0.0, 0.0))
        while True:
            hit = bvh.ray_cast(o, d)
            if hit[0] is None:
                break
            n_hit += 1
            o = hit[0] + d * 1e-4
        inside.append(n_hit % 2 == 1)
    S = pts[np.array(inside)]
    c = S.mean(0)
    u = np.linalg.svd(S - c)[2][0]
    if method == "slices":
        H = S[(S[:, 2] < SEAM_Z_MM) & (S[:, 1] < -45.0)]
        mids = []
        for yy in np.arange(H[:, 1].min() + 3.0, -45.0, 3.0):
            sl = H[np.abs(H[:, 1] - yy) < 1.0]
            if len(sl) > 8:
                mids.append(sl.mean(0))
        C = np.array(mids)
        cm = C.mean(0)
        u = np.linalg.svd(C - cm)[2][0]
        c = cm + u * ((c - cm) @ u) / (u @ u)
    if u[1] > 0:
        u = -u                                          # toward the handle end (back)
    hit = bvh.ray_cast(Vector(c.tolist()), Vector(u.tolist()))
    tip = np.array(hit[0][:])
    return c, tip, c


def landmarks(V, T, method="solid"):
    """Pivot P and tip T of the handle axis; the front pivot Q (top of the handle's front face, just under the
    top shell) and F (bottom of that front face)."""
    P, Tip, _ = handle_axis(V, T, method)
    S = V[V[:, 0] >= 0.0]
    h = S[S[:, 0] > X_FREE_MM]
    fr = h[(h[:, 2] < FRONT_TOP_Z) & (h[:, 2] > 30.0)]
    Q = fr[np.argmax(fr[:, 1])]
    fb = h[(h[:, 1] > Q[1] - 20.0) & (h[:, 2] < 30.0)]
    F = fb[np.argmin(fb[:, 2] - 0.3 * fb[:, 1])]       # low, and toward the front
    return P, Tip, Q, F


def width_frame(P, T):
    """Outward direction for 'handle width': level, square to the handle axis, away from the middle."""
    u = (T - P) / np.linalg.norm(T - P)
    d = np.array([-u[1], u[0], 0.0])
    d /= np.linalg.norm(d)
    return d if d[0] > 0 else -d


def weights(co, P, T):
    """grip root / handle / handle front weights per cage point, and the 'handle width' weight.
    The handle part bends: its weight grows evenly along the axis, from BEND_START_MM in front of the pivot
    over BEND_LEN_MM, through the handle's whole height (only the flat top and the middle stay), so a swing
    spreads over the handle instead of folding it under the top shell. The front face handle takes the front
    of the handle below the top shell. Width: the outer side of the handle, most in the middle of its length,
    fading to the top shell and toward the end."""
    x, y, z = co[:, 0], co[:, 1], co[:, 2]
    keep = smooth((Z_PIN_MM - z) / (Z_PIN_MM - Z_FREE_MM)) * smooth((x - X_PIN_MM) / (X_FREE_MM - X_PIN_MM))
    L = np.linalg.norm(T - P)
    u = (T - P) / L
    t = (co - P) @ u
    along = smooth((t - BEND_START_MM) / BEND_LEN_MM)
    f = smooth((y - FRONT_BACK_Y) / (FRONT_Y - FRONT_BACK_Y)) * \
        smooth((FRONT_TOP_Z - z) / (FRONT_TOP_Z - FRONT_LOW_Z))
    wf = keep * f
    wh = keep * along * (1.0 - f)
    W = {ROOT: 1.0 - wh - wf, HANDLE: wh, FRONT: wf}
    d = width_frame(P, T)
    side = smooth(((co - P) @ d + 0.2 * WIDTH_SIDE_MM) / (1.2 * WIDTH_SIDE_MM))
    s_ = np.clip((t + WIDTH_START_MM) / (L + WIDTH_START_MM), 0.0, 1.0)   # 0 at the shoulder, 1 at the tip
    bump = np.sin(np.pi * s_)            # rises from the shoulder at once: the side stays one smooth arch
    ww = keep * side * bump
    wt = wh + wf
    mask = np.ones((len(co), 3))
    mask[(wt <= 0.0) & (ww <= 0.0)] = 0.0
    mask[np.abs(x) < 1e-4, 0] = 0.0                     # mirror seam stays on x = 0
    return W, ww, mask, wt


def width_group(style, d):
    """'case rig width (<style>)': position += d * width * rig_width weight, before the armature. width is a
    Value node the 'handle width' bone drives; at 0 nothing moves (adds an exact zero)."""
    ng = bpy.data.node_groups.new(f"{MOD_WIDTH} ({style})", "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = bcr._node(ng, "NodeGroupInput", (-700, 0))
    go = bcr._node(ng, "NodeGroupOutput", (400, 0))
    wv = bcr._node(ng, "ShaderNodeValue", (-700, -200))
    wv.name = wv.label = "width"
    wv.outputs[0].default_value = 0.0
    at = bcr._node(ng, "GeometryNodeInputNamedAttribute", (-700, -350), data_type="FLOAT")
    bcr._sock(at.inputs, "Name").default_value = "rig_width"
    dv = bcr._node(ng, "FunctionNodeInputVector", (-700, -500))
    dv.name = dv.label = "outward"
    dv.vector = tuple(float(v) for v in d)
    m1 = bcr._node(ng, "ShaderNodeMath", (-450, -250), operation="MULTIPLY")
    L.new(wv.outputs[0], m1.inputs[0])
    L.new(bcr._sock(at.outputs, "Attribute"), m1.inputs[1])
    sc = bcr._node(ng, "ShaderNodeVectorMath", (-250, -350), operation="SCALE")
    L.new(dv.outputs[0], sc.inputs[0])
    L.new(m1.outputs[0], bcr._sock(sc.inputs, "Scale"))
    sp = bcr._node(ng, "GeometryNodeSetPosition", (150, 0))
    L.new(gi.outputs[0], bcr._sock(sp.inputs, "Geometry"))
    L.new(sc.outputs[0], bcr._sock(sp.inputs, "Offset"))
    L.new(bcr._sock(sp.outputs, "Geometry"), go.inputs[0])
    return ng


def install_width(cage, ng, ww):
    vg = cage.vertex_groups.new(name="rig_width")
    for i, v in enumerate(ww):
        if v > 0.0:
            vg.add([i], float(v), "REPLACE")
    m = cage.modifiers.new(MOD_WIDTH, "NODES")
    m.node_group = ng
    cage.modifiers.move(cage.modifiers.find(MOD_WIDTH), cage.modifiers.find(bcr.MOD_ARM))   # rest > width > armature


def trigger_sources(part, style):
    """The style's trigger bundle (what the style switch's True (DualSense) / False (Xbox) input reads) and its
    manual node."""
    ng = bpy.data.node_groups[buttons_of(style)[part][0]]
    sw = ng.nodes[STYLE_SWITCH]
    t = bcr._sock(sw.inputs, STYLES[style]["input"])
    src = t.links[0].from_socket
    node = src.node
    if node.bl_idname == "GeometryNodeMenuSwitch":      # R4: long / short, pick the one in use
        item = node.inputs[0].default_value
        node = bcr._sock(node.inputs, item).links[0].from_node
    return node.name, (src, [t])


def build_armature(P, T, Q, F, coll, style, W0=None, d=None):
    data = bpy.data.armatures.new(STYLES[style]["rig"])
    rig = bpy.data.objects.new(STYLES[style]["rig"], data)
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
    P, T, Q, F = (Vector(v.tolist()) for v in (P, T, Q, F))
    root = eb.new(ROOT)
    root.head, root.tail = Vector((0.0, -50.0, 30.0)), Vector((0.0, -50.0, 45.0))
    h = eb.new(HANDLE)
    h.head, h.tail = P, T
    h.parent = root
    h.align_roll(Vector((0.0, 1.0, 0.0)))
    ax = (T - P).normalized()
    t = eb.new(TIP)
    t.head, t.tail = T, T + ax * 8.0
    side = Vector((-ax.y, ax.x, 0.0)).normalized()      # horizontal, square to the handle
    if side.x < 0:
        side = -side                                    # local X = splay outward
    up = side.cross(ax)
    if up.y < 0:
        up = -up                                        # local Z = swing forward
    t.align_roll(up)
    t.parent = root                                     # on its own, like every other handle
    t.use_deform = False
    fr = eb.new(FRONT)
    fr.head, fr.tail = Q, F
    fr.align_roll(Vector((0.0, 1.0, 0.0)))              # local X ~ world X: R X tilts the face forward / back
    fr.parent = root                                    # on its own, like every other handle
    wb = eb.new(WIDTH)                                  # on the outer side, in the middle of the handle
    wb.head = Vector(W0.tolist())
    wb.tail = wb.head + Vector((0.0, 0.0, 6.0))
    wb.align_roll(Vector(d.tolist()))                   # local Z = outward
    wb.parent = root
    wb.use_deform = False
    bcr.add_button_bones(eb, root, buttons_of(style))
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
        pb.lock_scale = (True, True, True)
    return rig


def front_widget(length, coll):
    pts, edges = bcr.circle(3.0, "x")
    line = ([(0, 0, 0), (0, length, 0)], [(0, 1)])
    end = [(p, e) for p, e in bcr.ball(3.0)]
    end = [([(a, b + length, c) for a, b, c in p], e) for p, e in end]
    arc = []
    for s in (-1, 1):                                   # little arrows: the face turns forward / back
        arc.append(([(0, length, 0), (0, length - 1.5, s * 5.0), (0, length - 0.5, s * 3.6)],
                    [(0, 1), (1, 2)]))
    return bcr.widget("WGT handle front", [(pts, edges), line] + end + arc, coll)


def wire(rig, w, front_len, style):
    pbs = rig.pose.bones
    pbs[ROOT].lock_location = pbs[ROOT].lock_rotation = (True, True, True)
    tip = pbs[TIP]
    tip.lock_rotation = (True, True, True)
    tip.custom_shape = w["fin"]
    bcr._limit(tip, TIP_RANGE_MM)
    h = pbs[HANDLE]
    c = h.constraints.new("STRETCH_TO")                 # the handle reaches the ball: swing, splay and length
    c.name = "reach the handle tip"
    c.target, c.subtarget = rig, TIP
    c.rest_length = h.bone.length
    c.volume = "NO_VOLUME"
    c.keep_axis = "SWING_Y"
    h.lock_location = h.lock_rotation = (True, True, True)
    fr = pbs[FRONT]
    fr.lock_location = (True, True, True)
    fr.lock_rotation = (False, True, True)
    fr.custom_shape = front_widget(front_len, w["fin"].users_collection[0])
    c = fr.constraints.new("LIMIT_ROTATION")
    c.name = "stay in range"
    c.use_limit_x = True
    c.min_x, c.max_x = -math.radians(FRONT_TURN_DEG), math.radians(FRONT_TURN_DEG)
    c.owner_space = "LOCAL"
    c.use_transform_limit = True
    wd = pbs[WIDTH]                                     # G: out = wider; drives the width group's value
    wd.lock_rotation = (True, True, True)
    wd.lock_location = (True, True, False)
    wd.custom_shape = w["fin"]
    bcr._limit(wd, WIDTH_RANGE_MM)
    wd["ui"] = json.dumps({"2": "handle width"})
    bcr.wire_buttons(rig, w, buttons_of(style))


def drive_width(rig, ng):
    def tgt(t):
        t.id, t.data_path = rig, f'pose.bones["{WIDTH}"].location[2]'
    bcr._driver(ng.nodes["width"].outputs[0], "default_value", None, "d", [("d", "SINGLE_PROP", tgt)])


def bone_collections(rig, parts=()):
    arm = rig.data
    groups = {"grip shape (drag these)": [TIP, FRONT, WIDTH],
              "buttons (drag these)": ["R2 button top", "R4 button top"],
              "sticks and bumpers (drag these)": list(parts),
              "mechanics (do not touch)": [ROOT, HANDLE]}
    for name, bones in groups.items():
        c = arm.collections.new(name)
        for b in bones:
            c.assign(arm.bones[b])
        c.is_visible = not name.startswith("mechanics")
    for b, p in ((TIP, "THEME03"), (FRONT, "THEME04"), (WIDTH, "THEME09"), ("R2 button top", "THEME05"), ("R4 button top", "THEME05"),
                 *((b, "THEME02") for b in parts)):
        arm.bones[b].color.palette = p


def build(control, w, style="dualsense"):
    """One GripX style's rig: measures that style's basemesh with the global variant / style set to it, then
    puts both back."""
    cfg = STYLES[style]
    buttons = buttons_of(style)
    gpn = bpy.data.node_groups["global"].nodes["global parameters"]
    variant, style0 = gpn.inputs["variant"].default_value, gpn.inputs["style"].default_value
    gpn.inputs["variant"].default_value = "GripX"
    gpn.inputs["style"].default_value = style
    cage = bpy.data.objects[cfg["cage"]]
    assert not any(m.name == bcr.MOD_ARM for m in cage.modifiers), cfg["cage"] + " already has the case rig"

    # measure on the evaluated (mirrored, subdivided) basemesh of this style
    keep = bpy.context.window.scene
    bpy.context.window.scene = bpy.data.scenes[SRC_SCENE]
    V, Tr = bcr.eval_mesh(cage)
    bpy.context.window.scene = keep
    P, T, Q, F = landmarks(V, Tr, cfg["axis"])
    co = cage_points(cage)
    W, ww, mask, wt = weights(co, P, T)
    d = width_frame(P, T)
    # the width handle sits on the outer surface where the width weight is largest
    W0 = V[np.argmin(np.linalg.norm(V - co[np.argmax(ww)], axis=1))]
    bcr.log("GripX", style, "handle: pivot", P.round(1), "tip", T.round(1), "front", Q.round(1), "->", F.round(1),
            "moving cage points", int((wt > 0).sum()), "of", len(co))

    for part in buttons:
        manual, source = trigger_sources(part, style)
        bcr.add_trigger_rig(part, control, buttons, manual=manual, source=source)
        bcr.log("GripX", style, part, "rig trigger from", manual)

    coll = bpy.data.collections.new(cfg["rig"])
    start = bpy.context.window.scene
    sc = bcr.make_scene(coll, SRC_SCENE, cfg["scene"], (cfg["basemesh"],) + PARTS_SHOWN)
    coll.children.link(w["fin"].users_collection[0])      # the shared widget shapes
    bcr.add_hole_preview(sc, coll, cfg["basemesh"])
    rig = build_armature(P, T, Q, F, coll, style, W0, d)
    bcr.write_groups(cage, W)
    bcr.write_mask(cage, mask)
    bcr.install_modifiers(cage, rig)
    wng = width_group(style, d)
    install_width(cage, wng, ww)
    drive_width(rig, wng)
    stack = [m.name for m in cage.modifiers]
    bcr.log(cfg["cage"], "modifiers", stack)
    wire(rig, w, float(np.linalg.norm(F - Q)), style)
    bcr.add_button_drivers(rig, buttons)
    import build_case_rig_parts as parts
    made = parts.build(rig, parts.gripx_config(style))
    parts.widgets(rig, parts.part_widgets(w["fin"].users_collection[0]), made)
    parts.labels(rig, coll, made)
    bone_collections(rig, made)
    bcr.store_rest(rig, "GripX", buttons)
    rig["style"] = style
    rig["case_rig_info"] = json.dumps({"pivot": P.tolist(), "tip": T.tolist(), "front": [Q.tolist(), F.tolist()],
                                       "moving_cage_points": int((wt > 0).sum()), "modifiers": stack})
    rig.select_set(False)
    bpy.context.window.scene = start
    gpn.inputs["variant"].default_value = variant
    gpn.inputs["style"].default_value = style0
    return rig, sc
