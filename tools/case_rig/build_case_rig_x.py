"""build_case_rig_x.py: the GripX part of the case rig, one rig per style (DualSense, Xbox). Called by
build_case_rig.py.

Same rules as the GripV rig: each style has its own scene ('GripX rig' = DualSense, 'GripX xbox rig') and
armature ('case rig X', 'case rig X xbox'), the one global 'use rig' switch (off = GripX exactly as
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
ROOT, HANDLE, TIP, FRONT = "grip root", "handle", "handle tip", "handle front"
STYLE_SWITCH = "Switch"                 # in GripX R2/R4 parameters: global gripD picks True = DualSense trigger
STYLES = {
    # style: cage, armature (and its collection), scene, basemesh collection shown, style switch input, tag
    "dualsense": dict(cage="basemesh_D_style", rig="case rig X", scene="GripX rig",
                      basemesh="basemesh dualsense style", input="True", tag=""),
    "xbox": dict(cage="basemesh_X_style", rig="case rig X xbox", scene="GripX xbox rig",
                 basemesh="basemesh xbox style", input="False", tag=" (xbox)"),
}


def buttons_of(style):
    tag = STYLES[style]["tag"]
    return {"R2": ("GripX R2 parameters", "R2_pcb_button", (15.0, 80.0), bcr.CONTROL_NODE + tag),
            "R4": ("GripX R4 parameters", "R4_pcb_button", (15.0, 200.0), bcr.CONTROL_NODE + tag)}

HANDLE_TOP_Z_MM = 58.5                  # the handle's solid (for its axis): all of it, up to the flat top
Z_PIN_MM = 50.0                         # at and above this nothing moves (flat top at 58)
Z_FREE_MM = 32.0                        # the handle follows fully below this
X_PIN_MM = 28.0                         # |x| below this never moves (battery: |x| <= 19.3)
X_FREE_MM = 44.0
FRONT_BACK_Y, FRONT_Y = -50.0, -25.0    # the front face handle takes over from FRONT_BACK_Y to FRONT_Y ...
FRONT_TOP_Z, FRONT_LOW_Z = 42.0, 32.0   # ... and below FRONT_TOP_Z
AXIS_RAMP_MM = 22.0                     # behind the pivot the handle takes over within this distance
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


def handle_axis(V, T):
    """The handle's own axis: the main direction of its solid (inside points of the mesh, right handle, below
    its full height), through its centre of mass. Returns (pivot, tip, centre): the pivot is the centre of
    mass itself, the tip where the axis leaves the surface at the handle end."""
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
    if u[1] > 0:
        u = -u                                          # toward the handle end (back)
    hit = bvh.ray_cast(Vector(c.tolist()), Vector(u.tolist()))
    tip = np.array(hit[0][:])
    return c, tip, c


def landmarks(V, T):
    """Pivot P and tip T of the handle axis; the front pivot Q (top of the handle's front face, just under the
    top shell) and F (bottom of that front face)."""
    P, Tip, _ = handle_axis(V, T)
    S = V[V[:, 0] >= 0.0]
    h = S[S[:, 0] > X_FREE_MM]
    fr = h[(h[:, 2] < FRONT_TOP_Z) & (h[:, 2] > 30.0)]
    Q = fr[np.argmax(fr[:, 1])]
    fb = h[(h[:, 1] > Q[1] - 20.0) & (h[:, 2] < 30.0)]
    F = fb[np.argmin(fb[:, 2] - 0.3 * fb[:, 1])]       # low, and toward the front
    return P, Tip, Q, F


def weights(co, P, T):
    """grip root / handle / handle front weights per cage point. The handle part is what lies behind the
    pivot along the axis (fading in over AXIS_RAMP_MM), so the swing pivots there and the body and the
    front of the handle stay; the front face handle takes the front of the handle below the top shell.
    Nothing above Z_PIN_MM or within X_PIN_MM of the middle moves."""
    x, y, z = co[:, 0], co[:, 1], co[:, 2]
    keep = smooth((Z_PIN_MM - z) / (Z_PIN_MM - Z_FREE_MM)) * smooth((x - X_PIN_MM) / (X_FREE_MM - X_PIN_MM))
    u = (T - P) / np.linalg.norm(T - P)
    along = smooth(((co - P) @ u) / AXIS_RAMP_MM)
    f = smooth((y - FRONT_BACK_Y) / (FRONT_Y - FRONT_BACK_Y)) * \
        smooth((FRONT_TOP_Z - z) / (FRONT_TOP_Z - FRONT_LOW_Z))
    wf = keep * f
    wh = keep * along * (1.0 - f)
    W = {ROOT: 1.0 - wh - wf, HANDLE: wh, FRONT: wf}
    wt = wh + wf
    mask = np.ones((len(co), 3))
    mask[wt <= 0.0] = 0.0
    mask[np.abs(x) < 1e-4, 0] = 0.0                     # mirror seam stays on x = 0
    return W, mask, wt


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


def build_armature(P, T, Q, F, coll, style):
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
    bcr.wire_buttons(rig, w, buttons_of(style))


def bone_collections(rig, parts=()):
    arm = rig.data
    groups = {"grip shape (drag these)": [TIP, FRONT],
              "buttons (drag these)": ["R2 button top", "R4 button top"],
              "sticks and bumpers (drag these)": list(parts),
              "mechanics (do not touch)": [ROOT, HANDLE]}
    for name, bones in groups.items():
        c = arm.collections.new(name)
        for b in bones:
            c.assign(arm.bones[b])
        c.is_visible = not name.startswith("mechanics")
    for b, p in ((TIP, "THEME03"), (FRONT, "THEME04"), ("R2 button top", "THEME05"), ("R4 button top", "THEME05"),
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
    P, T, Q, F = landmarks(V, Tr)
    co = cage_points(cage)
    W, mask, wt = weights(co, P, T)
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
    rig = build_armature(P, T, Q, F, coll, style)
    bcr.write_groups(cage, W)
    bcr.write_mask(cage, mask)
    stack = bcr.install_modifiers(cage, rig)
    bcr.log(cfg["cage"], "modifiers", stack)
    wire(rig, w, float(np.linalg.norm(F - Q)), style)
    bcr.add_button_drivers(rig, buttons)
    import build_case_rig_parts as parts
    made = parts.build(rig, parts.gripx_config(style))
    parts.widgets(rig, parts.part_widgets(w["fin"].users_collection[0]), made)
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
