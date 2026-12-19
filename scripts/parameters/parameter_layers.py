"""Rebuild the part parameters as one base record plus override layers.

Before: every variant had its own full set of preset groups ('GripV abxy', 'GripX abxy', ...), each built
from constructor groups ('button parameters', 'trigger parameters', ...), and `selector` switched between
the variants.

After:
- `GripV parameters` is the base: one frame per slot with one plain Combine Bundle holding every value of
  that slot (tolerance sets, menus and switches the values need sit next to it). Its output is one bundle
  of slots: `abxy`, `R2`, `stick L`, ...
- `GripX parameters` is a layer: for each slot GripX changes, Get Bundle Item -> the slot's layer group
  (`GripX abxy`, `GripX R2 parameters`, ...) -> Store Bundle Item. A slot layer group holds one Store Bundle
  Item per value GripX sets differently, then (when the slot depends on the style) a Switch on gripD whose
  dualsense side stores what DualSense changes on top of xbox. Options (stick menus, R4 short / long) are a
  Menu Switch between Store chains.
- `parameters` stacks them: base -> GripX (variant) -> rig values (case rig scenes).
- `selector` is parameters -> Get Bundle Item with the slot name its `part` menu picks.

A value counts as the same when both sides make it the same way (equal typed value, or the same upstream
nodes such as tolerance sets and global switches), checked for every choice of the switches it depends on.

Run inside Blender with Grip.blend open, or: python parameter_layers.py -- Grip.blend
"""
import itertools
import sys

import bpy

SWITCHES = ("GeometryNodeSwitch", "GeometryNodeMenuSwitch", "GeometryNodeIndexSwitch")
GRIPD = ("global", "gripD")
OPAQUE = {"marks parameters"}            # processors kept as group nodes (repeat zones, text)
KEEP_GROUPS = {"global outputs", "tolerance set", "Stick hole subdivision", "sticks xy correction"}
PART_INDEX = "part index"
SKIP_PROPS = {"name", "label", "location", "location_absolute", "width", "height", "parent", "select", "hide",
              "mute", "show_options", "show_preview", "show_texture", "use_custom_color", "color", "node_tree",
              "warning_propagation", "color_tag", "bl_idname", "bl_label", "bl_description", "bl_icon",
              "bl_width_default", "bl_width_min", "bl_width_max", "bl_height_default", "bl_height_min",
              "bl_height_max", "active_index", "active_item", "define_signature"}


# ---------------------------------------------------------------- reading the old presets
def _from(s):
    if s is None or not s.is_linked:
        return None
    links = [l for l in s.links if not l.is_muted]
    return links[0].from_socket if links else None


def _gout(t):
    return next(n for n in t.nodes if n.bl_idname == "NodeGroupOutput" and n.is_active_output)


def _outer(ctx, sock):
    return next(x for x in ctx[-1].inputs if x.identifier == sock.identifier)


def _val(s):
    v = getattr(s, "default_value", None)
    if isinstance(v, bpy.types.ID):
        return ("ID", v.name)
    if hasattr(v, "__len__") and not isinstance(v, str):
        return tuple(round(x, 6) for x in v)
    if isinstance(v, float):
        return round(v, 6)
    return v


def _props(n):
    out = [(p, getattr(n, p)) for p in ("data_type", "operation", "domain", "input_type", "mode", "use_clamp", "integer")
           if hasattr(n, p)]
    if n.bl_idname == "GeometryNodeMenuSwitch":
        out.append(("items", tuple(e.name for e in n.enum_items)))
    return tuple(out)


def sig_in(s, ctx=(), d=0):
    f = _from(s)
    if f is None:
        return ("v", _val(s))
    return sig_out(f, ctx, d)


def sig_out(sock, ctx=(), d=0):
    n = sock.node
    if n.bl_idname == "NodeReroute":
        return sig_in(n.inputs[0], ctx, d)
    if n.bl_idname == "NodeGroupInput":
        if ctx:
            return sig_in(_outer(ctx, sock), ctx[:-1], d)
        return ("gi", sock.name)
    if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == "global outputs":
        return ("global", sock.name)
    if d > 60:
        return ("deep", n.name)
    return (n.bl_idname, n.node_tree.name if getattr(n, "node_tree", None) else "", sock.identifier, _props(n),
            tuple((i.identifier, sig_in(i, ctx, d + 1)) for i in n.inputs if i.enabled))


def _choices(n):
    if n.bl_idname == "GeometryNodeSwitch":
        return [False, True]
    if n.bl_idname == "GeometryNodeMenuSwitch":
        return [e.name for e in n.enum_items]
    return list(range(len(n.index_switch_items)))


def control_sig(n, ctx):
    """Signature of a switch's control; a constant (unlinked) menu is a control of its own, since an export
    preset can set it."""
    s = n.inputs[0]
    f = _from(s)
    if f is None:
        if n.bl_idname == "GeometryNodeMenuSwitch":
            return ("menu", n.id_data.name, n.name)
        return None
    return sig_out(f, ctx)


def controls(sock, ctx=(), seen=None, out=None):
    """{control signature: (choices, switch node, ctx)} of every switch a bundle depends on."""
    seen = set() if seen is None else seen
    out = {} if out is None else out
    if sock is None:
        return out
    n = sock.node
    key = (n.as_pointer(), sock.identifier, tuple(c.as_pointer() for c in ctx))
    if key in seen:
        return out
    seen.add(key)
    t = n.bl_idname
    if t in SWITCHES:
        c = control_sig(n, ctx)
        if c is not None:
            out.setdefault(c, (_choices(n), n, ctx))
        for i in n.inputs[1:]:
            controls(_from(i), ctx, seen, out)
    elif t == "GeometryNodeGroup" and n.node_tree:
        if n.node_tree.name in OPAQUE:
            return out
        s = next(x for x in _gout(n.node_tree).inputs if x.identifier == sock.identifier)
        controls(_from(s), ctx + (n,), seen, out)
    elif t == "NodeGroupInput":
        if ctx:
            controls(_from(_outer(ctx, sock)), ctx[:-1], seen, out)
    elif t in ("NodeReroute", "NodeJoinBundle"):
        for i in n.inputs:
            for l in i.links:
                if not l.is_muted:
                    controls(l.from_socket, ctx, seen, out)
    elif t == "NodeCombineBundle":
        for i in n.inputs:
            if i.type == "BUNDLE":
                controls(_from(i), ctx, seen, out)
    return out


def pick(n, ctx, assign):
    c = control_sig(n, ctx)
    v = n.inputs[0].default_value if c is None else assign[c]
    if n.bl_idname == "GeometryNodeSwitch":
        return n.inputs["True" if v else "False"]
    if n.bl_idname == "GeometryNodeMenuSwitch":
        return n.inputs[v]
    return n.inputs[v + 1]


class Entry:
    """One key of a record: how it is made (sig), its type and where it comes from."""
    __slots__ = ("sig", "typ", "sock", "ctx", "opaque")

    def __init__(self, sig, typ, sock, ctx, opaque=None):
        self.sig, self.typ, self.sock, self.ctx, self.opaque = sig, typ, sock, ctx, opaque


def record(sock, assign, ctx=()):
    """key -> Entry for the bundle `sock` makes under a choice of switches (Join Bundle: first link wins)."""
    if sock is None:
        return {}
    n = sock.node
    t = n.bl_idname
    if t == "NodeReroute":
        return record(_from(n.inputs[0]), assign, ctx)
    if t in SWITCHES:
        return record(_from(pick(n, ctx, assign)), assign, ctx)
    if t == "NodeJoinBundle":
        rec = {}
        for l in n.inputs[0].links:
            if not l.is_muted:
                for k, v in record(l.from_socket, assign, ctx).items():
                    rec.setdefault(k, v)
        return rec
    if t == "NodeCombineBundle":
        return {it.name: Entry(sig_in(n.inputs[i], ctx), it.socket_type, n.inputs[i], ctx)
                for i, it in enumerate(n.bundle_items)}
    if t == "GeometryNodeGroup" and n.node_tree:
        s = next(x for x in _gout(n.node_tree).inputs if x.identifier == sock.identifier)
        inner = record(_from(s), assign, ctx + (n,))
        if n.node_tree.name in OPAQUE:
            sig = sig_out(sock, ctx)
            return {k: Entry((sig, k), e.typ, None, ctx, opaque=(n, sock)) for k, e in inner.items()}
        return inner
    if t == "NodeGroupInput" and ctx:
        return record(_from(_outer(ctx, sock)), assign, ctx[:-1])
    raise ValueError(f"can't read a record through {n.name} ({t}) in {n.id_data.name}")


def assignments(cs):
    keys = list(cs)
    for combo in itertools.product(*(cs[k][0] for k in keys)):
        yield dict(zip(keys, combo))


# ---------------------------------------------------------------- writing the new trees
class Builder:
    """Copies what a record needs into a new tree: values typed in, upstream nodes copied once."""

    def __init__(self, tree, top_inputs, slot_bundle=None):
        self.t = tree
        self.memo = {}
        self.top_inputs = top_inputs      # old top-level group input name -> (new name or None, default)
        self.slot_bundle = slot_bundle    # socket marks 'parameter bundle' inputs read
        self.globals = None
        self.options = {}                 # constructor setting (old socket) -> group input it became
        self.prefix = ""
        self.branch_depth = 0
        self.x = 0
        self.y = 0

    def node(self, idname, label=""):
        n = self.t.nodes.new(idname)
        n.label = label
        return n

    def group_input(self, name, socket_type):
        if name not in [i.name for i in self.t.interface.items_tree if getattr(i, "in_out", "") == "INPUT"]:
            self.t.interface.new_socket(name, in_out="INPUT", socket_type=socket_type)
        gi = next((n for n in self.t.nodes if n.bl_idname == "NodeGroupInput"), None) or self.node("NodeGroupInput")
        return gi.outputs[name]

    def value_of(self, s, ctx):
        """('const', socket holding the value) or ('link', socket in the old tree, ctx)."""
        f = _from(s)
        if f is None:
            return ("const", s)
        n = f.node
        if n.bl_idname == "NodeReroute":
            return self.value_of(n.inputs[0], ctx)
        if n.bl_idname == "NodeGroupInput" and ctx:
            return self.value_of(_outer(ctx, f), ctx[:-1])
        return ("link", f, ctx)

    def set_input(self, dst, s, ctx, special=None):
        if special is not None:
            self.t.links.new(special, dst)
            return
        v = self.value_of(s, ctx)
        if v[0] == "const" and self.is_option(dst, s, v[1]):
            self.t.links.new(self.option(v[1]), dst)
            return
        if v[0] == "const":
            if hasattr(dst, "default_value") and hasattr(v[1], "default_value"):
                try:
                    dst.default_value = v[1].default_value
                except (TypeError, AttributeError, ValueError):
                    pass
        else:
            out = self.copy_out(v[1], v[2])
            if out is not None:
                self.t.links.new(out, dst)

    SWITCHES = ("GeometryNodeSwitch", "GeometryNodeMenuSwitch", "GeometryNodeIndexSwitch")
    OPTION_TYPES = {"MENU": "NodeSocketMenu", "BOOLEAN": "NodeSocketBool", "INT": "NodeSocketInt"}

    def is_option(self, dst, old, const):
        """A setting typed on a constructor that picks a switch (capacitive, top shape...): it becomes one
        input of the new group, shared by every switch it drove."""
        return (not self.branch_depth and dst.node.bl_idname in self.SWITCHES and dst == dst.node.inputs[0]
                and const.node != old.node and const.node.bl_idname == "GeometryNodeGroup"
                and const.type in self.OPTION_TYPES)

    def option(self, const):
        key = (const.node.as_pointer(), const.identifier)
        if key not in self.options:
            name = self.prefix + const.name
            taken = {o.name for o in self.options.values()}
            if name in taken:
                name = f"{self.prefix}{const.node.label or const.node.name} {const.name}"
            out = self.group_input(name, self.OPTION_TYPES[const.type])
            PENDING_OPTIONS.append((self.t, name, const.default_value))
            self.options[key] = out
        return self.options[key]

    def copy_out(self, sock, ctx):
        n = sock.node
        key = (n.as_pointer(), sock.identifier, tuple(c.as_pointer() for c in ctx))
        if key in self.memo:
            return self.memo[key]
        if n.bl_idname == "NodeGroupInput" and not ctx:
            new, default = self.top_inputs.get(sock.name, (None, None))
            if new is not None:
                out = self.group_input(new, "NodeSocketInt")
            else:
                c = self.node("FunctionNodeInputInt", sock.name)
                c.integer = int(default or 0)
                out = c.outputs[0]
            self.memo[key] = out
            return out
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "global outputs":
            if self.globals is None:
                self.globals = self.node("GeometryNodeGroup")
                self.globals.node_tree = n.node_tree
            out = self.globals.outputs[sock.name]
            self.memo[key] = out
            return out
        if (n.bl_idname == "GeometryNodeGroup" and n.node_tree.name not in OPAQUE | KEEP_GROUPS
                and sock.type == "BUNDLE"):
            # a constructor feeding a bundle value (e.g. the hollow array X/Y/Z): inline it as a Combine Bundle
            out = self.combine(record(sock, {}, ctx), n.node_tree.name)
            self.memo[key] = out
            return out
        nkey = ("node", n.as_pointer(), tuple(c.as_pointer() for c in ctx))
        m = self.memo.get(nkey)
        if m is None:  # one copy per node, whichever of its outputs are read
            m = self.memo[nkey] = self.copy_node(n)
            for i, s in enumerate(n.inputs):
                if i >= len(m.inputs):
                    break
                special = self.slot_bundle if (n.bl_idname == "GeometryNodeGroup" and n.node_tree.name in OPAQUE
                                               and s.name == "parameter bundle" and self.slot_bundle) else None
                self.set_input(m.inputs[i], s, ctx, special)
        out = next((o for o in m.outputs if o.identifier == sock.identifier), None)
        if out is None:
            idx = list(n.outputs).index(sock)
            out = m.outputs[idx] if idx < len(m.outputs) else None
        if out is None:
            raise ValueError(f"no output {sock.name} on the copy of {n.name} ({n.bl_idname})")
        self.memo[key] = out
        return out

    def copy_node(self, n):
        m = self.node(n.bl_idname, n.label)
        m.name = n.name
        if n.bl_idname == "GeometryNodeGroup":
            m.node_tree = n.node_tree
        for p in n.bl_rna.properties:
            if p.is_readonly or p.identifier in SKIP_PROPS or p.type not in ("ENUM", "BOOLEAN", "INT", "FLOAT", "STRING"):
                continue
            try:
                setattr(m, p.identifier, getattr(n, p.identifier))
            except (TypeError, AttributeError, ValueError):
                pass
        if n.bl_idname == "ShaderNodeValue":
            m.outputs[0].default_value = n.outputs[0].default_value
        if n.bl_idname == "FunctionNodeInputMenu":
            PENDING_MENUS.append((m, n.value))  # its items exist only once it is linked
        if n.bl_idname == "GeometryNodeMenuSwitch":
            m.enum_items.clear()
            for e in n.enum_items:
                m.enum_items.new(e.name)
        if n.bl_idname == "GeometryNodeIndexSwitch":
            while len(m.index_switch_items) < len(n.index_switch_items):
                m.index_switch_items.new()
        if n.bl_idname in ("NodeCombineBundle", "NodeSeparateBundle"):
            m.bundle_items.clear()
            for it in n.bundle_items:
                m.bundle_items.new(it.socket_type, it.name)
        return m

    # ------------------------------------------------ records into nodes
    def combine(self, rec, label):
        """A Combine Bundle with every plain key of `rec` (marks parameters joined on)."""
        cb = self.node("NodeCombineBundle", label)
        opaque = {}
        for k, e in rec.items():
            if e.opaque:
                opaque.setdefault(e.opaque, []).append(k)
                continue
            cb.bundle_items.new(e.typ, k)
            self.set_input(cb.inputs[len(cb.bundle_items) - 1], e.sock, e.ctx)
        out = cb.outputs[0]
        for (n, s), _keys in opaque.items():
            keep, self.slot_bundle = self.slot_bundle, out
            marks = self.copy_out(s, rec[_keys[0]].ctx)
            self.slot_bundle = keep
            out = self.join(out, marks)
        return out

    def join(self, base, over):
        """Join Bundle where `over` wins (the link made last comes first, and the first link wins)."""
        j = self.node("NodeJoinBundle")
        self.t.links.new(base, j.inputs[0])
        self.t.links.new(over, j.inputs[0])
        return j.outputs[0]

    def override(self, sock, diffs, label):
        """One Combine Bundle with the changed keys, joined over bundle `sock` (its values win)."""
        plain = {k: e for k, e in diffs if not e.opaque}
        opaque = {}
        for k, e in diffs:
            if e.opaque:
                opaque.setdefault(e.opaque, []).append((k, e))
        if plain:
            sock = self.join(sock, self.combine(plain, label))
        for (n, s), items in opaque.items():
            keep, self.slot_bundle = self.slot_bundle, sock
            marks = self.copy_out(s, items[0][1].ctx)
            self.slot_bundle = keep
            sock = self.join(sock, marks)
        return sock

    def switch(self, ctl, branches):
        """A switch like the old one (same type, items, control), choosing between new sockets."""
        choices, n, ctx = ctl
        m = self.node(n.bl_idname, n.label)
        m.name = n.name
        if n.bl_idname == "GeometryNodeSwitch":
            m.input_type = "BUNDLE"
            self.t.links.new(branches[0], m.inputs["False"])
            self.t.links.new(branches[1], m.inputs["True"])
        elif n.bl_idname == "GeometryNodeMenuSwitch":
            m.data_type = "BUNDLE"
            m.enum_items.clear()
            for c in choices:
                m.enum_items.new(c)
            for c, b in zip(choices, branches):
                self.t.links.new(b, m.inputs[c])
        else:
            m.data_type = "BUNDLE"
            while len(m.index_switch_items) < len(choices):
                m.index_switch_items.new()
            for i, b in enumerate(branches):
                self.t.links.new(b, m.inputs[i + 1])
        self.set_input(m.inputs[0], n.inputs[0], ctx)
        return m.outputs[0]


PENDING_MENUS = []
PENDING_OPTIONS = []


def set_pending_menus():
    for m, v in PENDING_MENUS:
        m.value = v
    for tree, _n, _v in PENDING_OPTIONS:
        tree.update_tag()
    bpy.context.view_layer.update()
    for tree, name, v in PENDING_OPTIONS:
        item = next(i for i in tree.interface.items_tree if getattr(i, "in_out", "") == "INPUT" and i.name == name)
        try:
            item.default_value = v
        except (TypeError, ValueError) as e:
            gi = next(n for n in tree.nodes if n.bl_idname == "NodeGroupInput")
            print("option default", tree.name, name, v, e,
                  [(l.to_node.name, l.to_node.bl_idname, [x.name for x in getattr(l.to_node, "enum_items", [])])
                   for l in gi.outputs[name].links])
        for g in bpy.data.node_groups:
            for n in g.nodes:
                if n.bl_idname == "GeometryNodeGroup" and n.node_tree == tree and not n.inputs[name].is_linked:
                    n.inputs[name].default_value = v


def tree_of(cs, fixed, leaf):
    """(signature, build(input socket) -> socket) over the controls that matter; identical branches collapse."""
    if not cs:
        return leaf(fixed)
    c, rest = cs[0], cs[1:]
    subs = [tree_of(rest, {**fixed, c[0]: v}, leaf) for v in c[1][0]]
    if all(s[0] == subs[0][0] for s in subs):
        return subs[0]
    sig = ("switch", c[0], tuple(s[0] for s in subs))

    def build(b, sock, subs=subs, c=c):
        return b.switch(c[1], [s[1](b, sock) for s in subs])
    return sig, build


def override_tree(cs, fixed, diff):
    """Like tree_of, for override chains: `diff(assignment)` -> [(key, Entry)]. Overrides every branch of
    a switch shares are stored once, before the switch, so each branch holds only its own values."""
    if not cs:
        d = diff(fixed)
        return {"sig": tuple((k, e.sig) for k, e in d), "top": list(d), "kids": None}
    c, rest = cs[0], cs[1:]
    kids = [override_tree(rest, {**fixed, c[0]: v}, diff) for v in c[1][0]]
    if all(k["sig"] == kids[0]["sig"] for k in kids):
        return kids[0]
    common = [(k, e) for k, e in kids[0]["top"]
              if all(any(k2 == k and e2.sig == e.sig for k2, e2 in kid["top"]) for kid in kids[1:])]
    names = {k for k, _ in common}
    for kid in kids:
        kid["top"] = [(k, e) for k, e in kid["top"] if k not in names]
    return {"sig": ("switch", c[0], tuple(k["sig"] for k in kids)), "top": common, "kids": kids, "ctl": c[1]}


def build_overrides(b, node, sock, label):
    if node["top"]:
        sock = b.override(sock, node["top"], label)
    if node["kids"] is None:
        return sock
    b.branch_depth += 1  # settings inside one option's branch stay fixed values of that option
    kids = [build_overrides(b, k, sock, label) for k in node["kids"]]
    b.branch_depth -= 1
    return b.switch(node["ctl"], kids)


def count_overrides(node):
    return len(node["top"]) + sum(count_overrides(k) for k in node["kids"] or [])


# ---------------------------------------------------------------- the migration
def slot_sources(group_name):
    """slot -> output socket of its old preset, rig wrappers unpacked."""
    g = bpy.data.node_groups[group_name]
    out = {}
    for s in g.nodes["parts bundle"].inputs:
        f = _from(s)
        if f is None:
            continue
        n = f.node
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name.endswith("(rig)"):
            out[s.name] = (_from(n.inputs[0]), n.node_tree)
        else:
            out[s.name] = (f, None)
    return out


def layer_name(sock, slot):
    n = sock.node
    if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name.startswith("GripX"):
        return n.node_tree.name
    return f"GripX {slot} parameters"


def frame(tree, label, nodes, x, y):
    f = tree.nodes.new("NodeFrame")
    f.label = label
    for i, n in enumerate(nodes):
        n.parent = f
    return f


def arrange(tree, start, x, y, step=200):
    """Lay out nodes made after index `start` in columns."""
    nodes = [n for n in list(tree.nodes)[start:] if n.bl_idname != "NodeFrame"]
    for i, n in enumerate(nodes):
        n.location = (x + (i // 14) * step, y - (i % 14) * 140)
    return nodes


def build(log):
    old_v, old_x = bpy.data.node_groups["GripV parameters"], bpy.data.node_groups["GripX parameters"]
    sel = bpy.data.node_groups["selector"]
    vnode = next(n for n in sel.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == old_v)
    xnode = next(n for n in sel.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == old_x)
    top_v = {s.name: ((PART_INDEX if s.name == "Index" else None), getattr(s, "default_value", 0)) for s in vnode.inputs}
    top_x = {s.name: ((PART_INDEX if s.name == "Index" else None), getattr(s, "default_value", 0)) for s in xnode.inputs}
    V, X = slot_sources(old_v.name), slot_sources(old_x.name)
    slots = [s.name for s in old_v.nodes["parts bundle"].inputs]

    # ---- base
    base = bpy.data.node_groups.new("GripV parameters (new)", "GeometryNodeTree")
    base.interface.new_socket("parameters", in_out="OUTPUT", socket_type="NodeSocketBundle")
    bb = Builder(base, top_v)
    top = bb.node("NodeCombineBundle", "GripV parameters")
    col = 0
    for slot in slots:
        start = len(base.nodes)
        bb.prefix = f"{slot}: "
        if slot in V:
            vsock = V[slot][0]
            cs = sorted(controls(vsock).items(), key=lambda c: str(c[0]))

            def leaf(a, vsock=vsock, slot=slot):
                rec = record(vsock, a)
                sig = tuple((k, e.sig) for k, e in rec.items())
                return sig, (lambda b, _s, rec=rec: b.combine(rec, slot))
            _sig, make = tree_of(cs, {}, leaf)
            out = make(bb, None)
        else:
            out = bb.node("NodeCombineBundle", f"{slot} (empty)").outputs[0]
        top.bundle_items.new("BUNDLE", slot)
        base.links.new(out, top.inputs[len(top.bundle_items) - 1])
        made = arrange(base, start, col * 1200, 0)
        frame(base, slot, made, 0, 0)
        col += 1
    go = bb.node("NodeGroupOutput")
    base.links.new(top.outputs[0], go.inputs[0])
    top.location = (col * 1200, 0)
    go.location = (col * 1200 + 300, 0)

    # ---- GripX layer
    lay = bpy.data.node_groups.new("GripX parameters (new)", "GeometryNodeTree")
    lay.interface.new_socket("parameters", in_out="INPUT", socket_type="NodeSocketBundle")
    lay.interface.new_socket(PART_INDEX, in_out="INPUT", socket_type="NodeSocketInt")
    lay.interface.new_socket("parameters", in_out="OUTPUT", socket_type="NodeSocketBundle")
    li = lay.nodes.new("NodeGroupInput")
    cur = li.outputs[0]
    made_layers = {}
    layer_of = {}
    x = 300
    for slot in slots:
        if slot not in X:
            continue
        xsock, vsock = X[slot][0], V[slot][0]
        cs = {**controls(vsock), **controls(xsock)}
        has_style = GRIPD in cs
        cs.pop(GRIPD, None)
        cs = sorted(cs.items(), key=lambda c: str(c[0]))

        def xdiff(a, xsock=xsock, vsock=vsock):
            rx, rv = record(xsock, {**a, GRIPD: False}), record(vsock, a)
            return [(k, e) for k, e in rx.items() if k not in rv or rv[k].sig != e.sig]

        def ddiff(a, xsock=xsock):
            rt, rf = record(xsock, {**a, GRIPD: True}), record(xsock, {**a, GRIPD: False})
            return [(k, e) for k, e in rt.items() if k not in rf or rf[k].sig != e.sig]

        xt = override_tree(cs, {}, xdiff)
        dt = override_tree(cs, {}, ddiff) if has_style else None
        xsig = count_overrides(xt) or xt["kids"]
        dsig = dt is not None and (count_overrides(dt) or dt["kids"])
        if not xsig and not dsig:
            log.append(f"{slot}: same as GripV")
            continue
        name = layer_name(xsock, slot)
        g = bpy.data.node_groups.new(name + " (new)", "GeometryNodeTree")
        g.interface.new_socket("Bundle", in_out="INPUT", socket_type="NodeSocketBundle")
        g.interface.new_socket("Bundle", in_out="OUTPUT", socket_type="NodeSocketBundle")
        b = Builder(g, top_x)
        gi = b.node("NodeGroupInput")
        s = build_overrides(b, xt, gi.outputs[0], "GripX")
        nx = len(g.nodes)
        if dsig:
            ds = build_overrides(b, dt, s, "dualsense")
            sw = b.node("GeometryNodeSwitch", "style")
            sw.input_type = "BUNDLE"
            g.links.new(s, sw.inputs["False"])
            g.links.new(ds, sw.inputs["True"])
            if b.globals is None:
                b.globals = b.node("GeometryNodeGroup")
                b.globals.node_tree = bpy.data.node_groups["global outputs"]
            g.links.new(b.globals.outputs["gripD"], sw.inputs["Switch"])
            s = sw.outputs[0]
        o = b.node("NodeGroupOutput")
        g.links.new(s, o.inputs[0])
        xs = arrange(g, 1, 200, 0)
        frame(g, "GripX on GripV", xs[:nx - 1], 0, 0)
        if nx < len(g.nodes):
            frame(g, "dualsense on xbox", [n for n in list(g.nodes)[nx:] if n.bl_idname != "NodeFrame"], 0, 0)
        gi.location = (0, 0)
        o.location = (200 + 200 * (len(g.nodes) // 14 + 1), 0)
        made_layers[name] = g
        layer_of[slot] = name
        stores = count_overrides(xt) + (count_overrides(dt) if dt else 0)
        log.append(f"{slot}: {name}, {stores} overrides")
    def change(slot, sock, loc):
        g = made_layers.get(layer_of.get(slot))
        if g is None:
            return None
        inst = lay.nodes.new("GeometryNodeGroup")
        inst.node_tree = g
        inst.location = loc
        lay.links.new(sock, inst.inputs[0])
        if PART_INDEX in inst.inputs:
            lay.links.new(li.outputs[PART_INDEX], inst.inputs[PART_INDEX])
        return inst.outputs[0]
    cur, x = slot_pass(lay, li.outputs[0], slots, change, 200)
    x += 250
    lo = lay.nodes.new("NodeGroupOutput")
    lo.location = (x, 0)
    lay.links.new(cur, lo.inputs[0])
    return base, lay, made_layers, V, X, slots


def slot_pass(tree, src, slots, change, x0=0):
    """Separate Bundle of the slots -> `change(slot, socket)` (None = straight through) -> Combine Bundle."""
    sep = tree.nodes.new("NodeSeparateBundle")
    com = tree.nodes.new("NodeCombineBundle")
    sep.bundle_items.clear()
    com.bundle_items.clear()
    for slot in slots:
        sep.bundle_items.new("BUNDLE", slot)
        com.bundle_items.new("BUNDLE", slot)
    tree.links.new(src, sep.inputs[0])
    y = 0
    for i, slot in enumerate(slots):
        out = change(slot, sep.outputs[i], (x0 + 250, y))
        if out is None:
            out = sep.outputs[i]
        else:
            y -= 220
        tree.links.new(out, com.inputs[i])
    sep.location, com.location = (x0, 0), (x0 + 700, 0)
    return com.outputs[0], x0 + 700


def build_parameters(base, lay, V, X, slots):
    """`parameters`: base -> GripX layer (variant) -> rig values."""
    p = bpy.data.node_groups.new("Grip parameters", "GeometryNodeTree")
    p.interface.new_socket(PART_INDEX, in_out="INPUT", socket_type="NodeSocketInt")
    p.interface.new_socket("parameters", in_out="OUTPUT", socket_type="NodeSocketBundle")
    gi = p.nodes.new("NodeGroupInput")
    glob = p.nodes.new("GeometryNodeGroup")
    glob.node_tree = bpy.data.node_groups["global outputs"]
    b = p.nodes.new("GeometryNodeGroup")
    b.node_tree = base
    if PART_INDEX in b.inputs:
        p.links.new(gi.outputs[PART_INDEX], b.inputs[PART_INDEX])
    x = p.nodes.new("GeometryNodeGroup")
    x.node_tree = lay
    p.links.new(b.outputs[0], x.inputs[0])
    p.links.new(gi.outputs[PART_INDEX], x.inputs[PART_INDEX])
    sw = p.nodes.new("GeometryNodeIndexSwitch")
    sw.label = "variant"
    sw.data_type = "BUNDLE"
    p.links.new(glob.outputs["variant index"], sw.inputs[0])
    p.links.new(b.outputs[0], sw.inputs[1])
    p.links.new(x.outputs[0], sw.inputs[2])
    cur = sw.outputs[0]
    gi.location, glob.location, b.location, x.location, sw.location = (-600, 0), (-600, 300), (-400, 0), (-200, -150), (0, 0)
    def change(slot, sock, loc):
        rv, rx = V.get(slot, (None, None))[1], X.get(slot, (None, None))[1]
        if rv is None and rx is None:
            return None
        rs = p.nodes.new("GeometryNodeIndexSwitch")
        rs.data_type = "BUNDLE"
        rs.label = f"{slot} rig"
        rs.location = (loc[0] + 250, loc[1])
        p.links.new(glob.outputs["variant index"], rs.inputs[0])
        for i, tree in enumerate((rv, rx)):
            if tree is None:
                p.links.new(sock, rs.inputs[i + 1])
                continue
            r = p.nodes.new("GeometryNodeGroup")
            r.node_tree = tree
            r.location = (loc[0], loc[1] - 100 * i)
            p.links.new(sock, r.inputs[0])
            p.links.new(r.outputs[0], rs.inputs[i + 1])
        return rs.outputs[0]
    cur, px = slot_pass(p, cur, slots, change, 250)
    px += 250
    go = p.nodes.new("NodeGroupOutput")
    go.location = (px, 0)
    p.links.new(cur, go.inputs[0])
    return p


def rebuild_selector(params):
    """selector: parameters -> Get Bundle Item with the slot name the `part` menu picks. The old Menu Switch
    is kept and turned into a string switch, so its menu items (and every saved `part` choice) stay."""
    sel = bpy.data.node_groups["selector"]
    ms = sel.nodes["Menu Switch.001"]
    items = [e.name for e in ms.enum_items]
    for n in list(sel.nodes):
        if n.bl_idname not in ("NodeGroupInput", "NodeGroupOutput") and n != ms:
            sel.nodes.remove(n)
    gi = next(n for n in sel.nodes if n.bl_idname == "NodeGroupInput")
    go = next(n for n in sel.nodes if n.bl_idname == "NodeGroupOutput")
    ms.data_type = "STRING"
    ms.label = "slot"
    for it in items:
        ms.inputs[it].default_value = it
    if not ms.inputs["Menu"].is_linked:
        sel.links.new(gi.outputs["part"], ms.inputs["Menu"])
    p = sel.nodes.new("GeometryNodeGroup")
    p.node_tree = params
    sel.links.new(gi.outputs["part index"], p.inputs[PART_INDEX])
    get = sel.nodes.new("NodeGetBundleItem")
    get.socket_type = "BUNDLE"
    sel.links.new(p.outputs[0], get.inputs["Bundle"])
    sel.links.new(ms.outputs[0], get.inputs["Path"])
    sel.links.new(get.outputs["Item"], go.inputs[0])
    gi.location, p.location, ms.location, get.location, go.location = (-500, 0), (-250, 150), (-250, -100), (0, 0), (250, 0)


def rebuild_panels(base, lay, layers):
    """GripV controls / GripX controls: where the values are edited, now the base and the GripX layer."""
    for name, trees in (("GripV controls", [base]), ("GripX controls", [lay] + list(layers.values()))):
        g = bpy.data.node_groups.get(name)
        if g is None:
            continue
        keep = [n for n in g.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree
                and n.node_tree.name == "global"]
        for n in list(g.nodes):
            if n not in keep:
                g.nodes.remove(n)
        for i, t in enumerate(trees):
            n = g.nodes.new("GeometryNodeGroup")
            n.node_tree = t
            n.location = (300 + 250 * (i // 8), -200 * (i % 8))


def fix_readers(base, lay, V, X):
    """Other groups that read an old preset straight (the rig arch widgets) read the slot from the
    new base (GripV) or base + GripX layer (GripX) instead."""
    presets = {}
    for variant, src in (("V", V), ("X", X)):
        for slot, (sock, _rig) in src.items():
            n = sock.node
            if n.bl_idname == "GeometryNodeGroup":
                presets[n.node_tree.name] = (variant, slot)
    skip = {base.name, lay.name, "GripV parameters", "GripX parameters"} | set(presets)
    for g in list(bpy.data.node_groups):
        if g.name in skip or g.bl_idname != "GeometryNodeTree":
            continue
        for n in [n for n in g.nodes if n.bl_idname == "GeometryNodeGroup"
                  and n.node_tree is not None and n.node_tree.name in presets]:
            variant, slot = presets[n.node_tree.name]
            src = g.nodes.new("GeometryNodeGroup")
            src.node_tree = base
            src.location = n.location.x - 200, n.location.y
            out = src.outputs[0]
            if variant == "X":
                x = g.nodes.new("GeometryNodeGroup")
                x.node_tree = lay
                x.location = n.location
                g.links.new(out, x.inputs[0])
                out = x.outputs[0]
            get = g.nodes.new("NodeGetBundleItem")
            get.socket_type = "BUNDLE"
            get.inputs["Path"].default_value = slot
            get.location = n.location.x + 200, n.location.y
            g.links.new(out, get.inputs["Bundle"])
            for l in list(n.outputs[0].links):
                g.links.new(get.outputs["Item"], l.to_socket)
            get.parent = src.parent = n.parent
            g.nodes.remove(n)


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    users_before = {g.name: g.users for g in bpy.data.node_groups}
    log = []
    base, lay, layers, V, X, slots = build(log)
    params = build_parameters(base, lay, V, X, slots)
    rebuild_selector(params)
    fix_readers(base, lay, V, X)
    set_pending_menus()
    # old groups out, new ones take their names
    old_names = ["GripV parameters", "GripX parameters"] + list(layers)
    rebuild_panels(base, lay, layers)
    for name in old_names:
        g = bpy.data.node_groups.get(name)
        if g is not None:
            bpy.data.node_groups.remove(g)
    base.name = "GripV parameters"
    lay.name = "GripX parameters"
    for name, g in layers.items():
        g.name = name
    # instances carry their group's name, so exports can point at "Grip parameters > GripV parameters"
    # or "GripX parameters > GripX abxy"
    named = {base, lay, *layers.values()}
    for holder in (bpy.data.node_groups["Grip parameters"], lay):
        for n in holder.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree in named:
                n.name = n.label = n.node_tree.name
    # groups only the old presets used
    while True:
        gone = [g for g in bpy.data.node_groups if g.users == 0 and users_before.get(g.name, 0) > 0
                and not g.use_fake_user]
        if not gone:
            break
        for g in gone:
            log.append(f"  removed {g.name}")
            bpy.data.node_groups.remove(g)
    print("\n".join(log))
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
