"""trigger_nodes.py: the node groups that turn an R2/R4 button-top handle into trigger parameters.

  trigger top solve    math only: button top + arch radius -> button rotation, shift z, trigger
                       length (the inputs of Olex's 'trigger parameters' group)
  trigger top control  'button top' (x, y, z), 'arch radius' and the offsets the solve needs;
                       outputs = original + solve(new) - solve(original), so at the original
                       button top the outputs equal the original values bit for bit.

Same math as trigger_model.py (numpy). Built by build_case_rig.py.
"""
import math

import bpy

# Constant in 'trigger align': the trigger is lowered by 1.6 + pressed height.
SMD_DROP = 1.6
ITERATIONS = 8

PASS = ["top bevel", "height", "button radius offset", "button pressed height",
        "x offset", "tip angle offset", "tip shear"]


class Builder:
    def __init__(self, ng):
        self.ng = ng
        self.x = 0

    def node(self, kind, **props):
        n = self.ng.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (self.x, 0)
        self.x += 160
        return n

    def feed(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.ng.links.new(v, sock)
        else:
            sock.default_value = v

    def math(self, op, a, b=None):
        n = self.node("ShaderNodeMath", operation=op)
        self.feed(n.inputs[0], a)
        if b is not None:
            self.feed(n.inputs[1], b)
        return n.outputs[0]

    def add(self, a, b): return self.math("ADD", a, b)
    def sub(self, a, b): return self.math("SUBTRACT", a, b)
    def mul(self, a, b): return self.math("MULTIPLY", a, b)
    def div(self, a, b): return self.math("DIVIDE", a, b)
    def atan2(self, y, x): return self.math("ARCTAN2", y, x)

    def sqrt_pos(self, a):
        return self.math("SQRT", self.math("MAXIMUM", a, 0.0))

    def sq(self, a): return self.mul(a, a)

    def xyz(self, v):
        n = self.node("ShaderNodeSeparateXYZ")
        self.feed(n.inputs[0], v)
        return n.outputs

    def combine(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        for s, v in zip(n.inputs, (x, y, z)):
            self.feed(s, v)
        return n.outputs[0]

    def vmath(self, op, a, b=None):
        n = self.node("ShaderNodeVectorMath", operation=op)
        self.feed(n.inputs[0], a)
        if b is not None:
            self.feed(n.inputs[1], b)
        return n.outputs[0]


def new_group(name):
    old = bpy.data.node_groups.get(name)
    if old:
        bpy.data.node_groups.remove(old)
    return bpy.data.node_groups.new(name, "GeometryNodeTree")


def sock(ng, name, io, kind, default=None, desc=""):
    s = ng.interface.new_socket(name, in_out=io, socket_type=kind)
    if default is not None:
        s.default_value = default
    s.description = desc
    return s


def build_solve():
    """button top + arch radius (+ offsets) -> rotation, shift z, length.

    Same math as trigger_model.inverse(): a fixed-point loop over the tip
    angle a, because the top bevel follows the top face normal, which tilts
    with a. Converges to float precision in 3-4 rounds.

    Arch floor (Olex, 2026-12-18: the arch centre never goes lower than the button): the arch axis never
    drops below the switch contact (shift z >= 0). shift z grows with the radius, so the radius used is
    max(arch radius, R0), where R0 puts the axis level with the contact:
        R0 = (U^2 + V^2 - h^2/4) / (2 U - h)
    (axis at (R0, 0) from the contact, R0 - h/2 from the top). Output 'arch radius' = the radius used.
    """
    ng = new_group("trigger top solve")
    for n, k in [("button top", "NodeSocketVector"), ("arch radius", "NodeSocketFloat"),
                 ("SMD", "NodeSocketVector"), ("face normal", "NodeSocketVector")] + [(p, "NodeSocketFloat") for p in PASS]:
        sock(ng, n, "INPUT", k)
    for n in ["button rotation", "shift z", "trigger length", "tip angle", "tip angle offset", "tip shear",
              "arch radius"]:
        sock(ng, n, "OUTPUT", "NodeSocketFloat")
    b = Builder(ng)
    gi = b.node("NodeGroupInput")
    go = b.node("NodeGroupOutput")
    I = {s.name: s for s in gi.outputs}
    R = I["arch radius"]
    tb, h, bro = I["top bevel"], I["height"], I["button radius offset"]
    xo = I["x offset"]
    N = b.vmath("NORMALIZE", I["face normal"])     # wanted press-face direction, world

    drop = b.add(I["button pressed height"], SMD_DROP)
    d = b.vmath("SUBTRACT", I["button top"], b.combine(0.0, 0.0, b.mul(drop, -1.0)))
    d = b.vmath("SUBTRACT", d, I["SMD"])
    dx, dy, dz = b.xyz(d)
    dxy2 = b.add(b.sq(dx), b.sq(dy))
    phi_t = b.atan2(dy, dx)

    ri = b.node("GeometryNodeRepeatInput")
    ro = b.node("GeometryNodeRepeatOutput")
    ri.pair_with_output(ro)
    ro.repeat_items.clear()
    for n in ("a", "rot", "cz", "R"):
        ro.repeat_items.new("FLOAT", n)
    ri.inputs["Iterations"].default_value = ITERATIONS
    a = ri.outputs["a"]

    # the press face keeps the wanted world direction N: in the trigger frame (before 'button rotation')
    # it is rz(-rot) N. Start rot at the zero-bevel answer.
    b.feed(ri.inputs["rot"], b.sub(phi_t, b.atan2(b.sqrt_pos(b.sub(dxy2, b.sq(xo))), xo)))
    nx, ny, nz = b.xyz(rot_z(b, N, b.mul(ri.outputs["rot"], -1.0)))

    qx = b.add(xo, b.mul(tb, nx))
    qy = b.sqrt_pos(b.sub(dxy2, b.sq(qx)))
    rot = b.sub(phi_t, b.atan2(qy, qx))
    U = b.add(b.sub(qy, b.mul(tb, ny)), bro)
    V = b.sub(dz, b.mul(tb, nz))
    # arch floor: never a radius that puts the axis below the switch contact
    floor = b.div(b.sub(b.add(b.sq(U), b.sq(V)), b.mul(b.sq(h), 0.25)),
                  b.math("MAXIMUM", b.sub(b.mul(U, 2.0), h), 1e-6))
    R = b.math("MAXIMUM", I["arch radius"], floor)
    rho = b.sub(R, b.mul(h, 0.5))
    rr = b.sub(b.sq(R), b.sq(rho))
    W = b.math("MAXIMUM", b.sqrt_pos(b.add(b.sq(U), b.sq(V))), 1e-6)
    xx = b.div(b.add(rr, b.sq(W)), b.mul(W, 2.0))
    yy = b.sqrt_pos(b.sub(b.sq(R), b.sq(xx)))
    cy = b.div(b.sub(b.mul(xx, U), b.mul(yy, V)), W)
    cz = b.div(b.add(b.mul(xx, V), b.mul(yy, U)), W)
    a_new = b.atan2(b.sub(U, cy), b.sub(cz, V))
    b.feed(ro.inputs["a"], a_new)
    b.feed(ro.inputs["rot"], rot)
    b.feed(ro.inputs["cz"], cz)
    b.feed(ro.inputs["R"], R)

    A, ROT, CZ, R = ro.outputs["a"], ro.outputs["rot"], ro.outputs["cz"], ro.outputs["R"]
    b.feed(go.inputs["arch radius"], R)
    asin = b.math("ARCSINE", b.math("MINIMUM", b.math("MAXIMUM", b.div(CZ, R), -1.0), 1.0))
    tal = b.mul(b.sub(math.pi / 2, asin), R)
    L = b.add(b.add(tal, b.mul(R, A)), tb)
    b.feed(go.inputs["button rotation"], ROT)
    b.feed(go.inputs["shift z"], CZ)
    b.feed(go.inputs["trigger length"], L)
    b.feed(go.inputs["tip angle"], A)
    # tip angle offset / tip shear that give that face (trigger_model.face_normal solved for o and sh):
    # n' = rz(-rot) N = (-sh cos(a-o), cos o, sin o) / k  ->  o = atan2(n'z, n'y), sh = -n'x / (cos a n'y + sin a n'z)
    fx, fy, fz = b.xyz(rot_z(b, N, b.mul(ROT, -1.0)))
    b.feed(go.inputs["tip angle offset"], b.atan2(fz, fy))
    den = b.add(b.mul(b.math("COSINE", A), fy), b.mul(b.math("SINE", A), fz))
    b.feed(go.inputs["tip shear"], b.div(b.mul(fx, -1.0), den))
    return ng


def rot_z(b, v, angle):
    vr = b.node("ShaderNodeVectorRotate", rotation_type="Z_AXIS")
    b.feed(vr.inputs["Vector"], v)
    b.feed(vr.inputs["Angle"], angle)
    return vr.outputs[0]


def build_control(solve):
    """The node you edit. Its outputs feed 'trigger parameters.001'.

    The panel 'original (do not edit)' holds the values the trigger had before.
    The outputs are original + solve(new) - solve(original), so with the
    default inputs they equal the original values bit for bit (float rounding
    in the solve cancels), and anywhere else they differ from a plain solve by
    float noise only (~1e-5 mm).
    """
    ng = new_group("trigger top control")
    sock(ng, "button top", "INPUT", "NodeSocketVector", (0, 0, 0),
         "Centre of the button's top (press) face, on its outer surface, mm. "
         "The arch is fitted between the SMD switch and this point")
    ng.interface.items_tree["button top"].subtype = "TRANSLATION"
    sock(ng, "arch radius", "INPUT", "NodeSocketFloat", 30.0,
         "Radius of the arch (the old 'trigger radius'), mm")
    sock(ng, "face normal", "INPUT", "NodeSocketVector", (0, 1, 0),
         "Direction the press face points, world (any length). The trigger keeps it wherever the top goes")
    sock(ng, "SMD button", "INPUT", "NodeSocketObject", None,
         "The switch the trigger presses (R2_pcb_button / R4_pcb_button)")
    for p in PASS:
        sock(ng, p, "INPUT", "NodeSocketFloat")
    panel = ng.interface.new_panel("original (do not edit)", default_closed=True)
    refs = ["button top", "arch radius", "face normal", "button rotation", "shift z", "trigger length"] + PASS
    for r in refs:
        kind = "NodeSocketVector" if r in ("button top", "face normal") else "NodeSocketFloat"
        s = sock(ng, "original " + r, "INPUT", kind)
        ng.interface.move_to_parent(s, panel, len(panel.interface_items))
    for n in ["trigger radius", "button rotation", "shift z", "trigger length"] + PASS:
        sock(ng, n, "OUTPUT", "NodeSocketFloat")
    b = Builder(ng)
    gi = b.node("NodeGroupInput")
    go = b.node("NodeGroupOutput")
    oi = b.node("GeometryNodeObjectInfo", transform_space="ORIGINAL")
    b.feed(oi.inputs["Object"], gi.outputs["SMD button"])
    solves = []
    for pre in ("", "original "):
        s = b.node("GeometryNodeGroup")
        s.node_tree = solve
        b.feed(s.inputs["button top"], gi.outputs[pre + "button top"])
        b.feed(s.inputs["arch radius"], gi.outputs[pre + "arch radius"])
        b.feed(s.inputs["SMD"], oi.outputs["Location"])
        b.feed(s.inputs["face normal"], gi.outputs[pre + "face normal"])
        for p in PASS:
            b.feed(s.inputs[p], gi.outputs[pre + p])
        solves.append(s)
    for p in PASS:
        if p not in ("tip angle offset", "tip shear"):
            b.feed(go.inputs[p], gi.outputs[p])
    b.feed(go.inputs["trigger radius"], solves[0].outputs["arch radius"])   # = arch radius unless the floor lifts it
    for n in ["button rotation", "shift z", "trigger length", "tip angle offset", "tip shear"]:
        delta = b.sub(solves[0].outputs[n], solves[1].outputs[n])
        b.feed(go.inputs[n], b.add(gi.outputs["original " + n], delta))
    return ng
