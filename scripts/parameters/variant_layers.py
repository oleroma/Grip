"""Part parameters as layers: GripV holds every value, GripX / GripD hold only what they change.

For each part this makes plain groups:
  GripV <part>      one Combine Bundle with every value (options such as R4 length or the stick
                    type are a Menu Switch between small Combines that hold only what the option changes)
  GripX <part>      one Combine with only the values GripX sets differently
  GripD <part>      one Combine with only what GripD (DualSense shape) changes on top of GripX
Layer groups `GripV layer`, `GripX layer`, `GripD layer` gather their part groups in one Combine; each
takes a part name and gives that part's values (GripX and GripD give nothing when their flag from
`global outputs` is off). `part layers` joins the three (the top link wins).
`rig` is not a layer: it drives values from the handles. With `use rig` on, a part that has handles (R2, R4, R1L1, sticks) gets the
values its handles drive on top, from the handle set of the chosen variant (`<part> rig` groups, drivers
on their Value nodes read the bones of case rig / case rig X xbox / case rig X dualsense).
The selector is: part menu -> part name -> part layers -> rig. `controls` shows every part group.

Values are folded: a value that only goes through switches set by constants, reroutes and group inputs
is typed straight into the Combine. Only values that really depend on global settings (tolerance sets)
keep their nodes.

Run: python variant_layers.py -- Grip.blend "R4" "stick L"
"""
import sys

import bpy

SWITCHES = ("GeometryNodeSwitch", "GeometryNodeMenuSwitch", "GeometryNodeIndexSwitch")
GRIPD = ("global", "gripD")         # the old style flag, read before variant_menu replaces it
KEEP_GROUPS = {"global outputs", "tolerance set", "Stick hole subdivision", "sticks xy correction"}
LAYERS = ("GripV", "GripX", "GripD", "OSUMGP")
FLAGS = {"GripX": "GripX layer", "GripD": "GripD layer", "OSUMGP": "OSUMGP layer"}
BOARD_PARTS = ("abxy", "dpad", "home", "select")   # the OSUMGP board layer starts with the front buttons
MARKS = "marks parameters"                         # its values stay in their own Combine in a part group
SKIP_PROPS = {"name", "label", "location", "location_absolute", "width", "height", "parent", "select", "hide",
              "mute", "show_options", "show_preview", "show_texture", "use_custom_color", "color", "node_tree",
              "warning_propagation", "color_tag", "active_index", "active_item", "define_signature"}
CONST_NODES = {"FunctionNodeInputMenu": "value", "FunctionNodeInputBool": "boolean",
               "FunctionNodeInputInt": "integer", "FunctionNodeInputString": "string",
               "FunctionNodeInputVector": "vector"}


# ---------------------------------------------------------------- reading the old presets
def _from(s):
    if s is None or not s.is_linked:
        return None
    links = [l for l in s.links if not l.is_muted]
    return links[0].from_socket if links else None


def _gout(t):
    return next(n for n in t.nodes if n.bl_idname == "NodeGroupOutput" and n.is_active_output)


def _outer(ctx, sock):
    try:
        return next(x for x in ctx[-1].inputs if x.identifier == sock.identifier)
    except StopIteration:
        raise ValueError(f"outer of {sock.node.id_data.name}:{sock.name} ({sock.identifier}) not on "
                         f"{ctx[-1].id_data.name}:{ctx[-1].name} {[i.identifier for i in ctx[-1].inputs]}")


def _inner_out(n, sock):
    return next(x for x in _gout(n.node_tree).inputs if x.identifier == sock.identifier)


def _val(v):
    if isinstance(v, bpy.types.ID):
        return ("ID", v.name)
    if hasattr(v, "__len__") and not isinstance(v, str):
        return tuple(round(x, 6) for x in v)
    if isinstance(v, float):
        return round(v, 6)
    return v


NOFOLD = object()


def fold_in(s, ctx):
    """The constant an input ends up with, or NOFOLD when it depends on something live."""
    f = _from(s)
    if f is None:
        return s.default_value if hasattr(s, "default_value") else NOFOLD
    return fold_out(f, ctx)


def fold_out(sock, ctx):
    n = sock.node
    t = n.bl_idname
    if t == "NodeReroute":
        return fold_in(n.inputs[0], ctx)
    if t == "NodeGroupInput":
        return fold_in(_outer(ctx, sock), ctx[:-1]) if ctx else NOFOLD
    if t in CONST_NODES:
        return getattr(n, CONST_NODES[t])
    if t == "ShaderNodeValue":
        return n.outputs[0].default_value
    if t in SWITCHES:
        c = fold_in(n.inputs[0], ctx)
        if c is NOFOLD:
            return NOFOLD
        if t == "GeometryNodeMenuSwitch" and sock.name != "Output":
            return sock.name == c                      # the per-item boolean outputs
        return fold_in(pick_by(n, c), ctx)
    if t == "GeometryNodeGroup" and n.node_tree and n.node_tree.name not in KEEP_GROUPS:
        return fold_in(_inner_out(n, sock), ctx + (n,))
    return NOFOLD


def pick_by(n, v):
    if n.bl_idname == "GeometryNodeSwitch":
        return n.inputs["True" if v else "False"]
    if n.bl_idname == "GeometryNodeMenuSwitch":
        return n.inputs[v]
    return n.inputs[int(v) + 1]


def sig_in(s, ctx=(), d=0):
    f = _from(s)
    if f is None:
        return ("v", _val(getattr(s, "default_value", None)))
    return sig_out(f, ctx, d)


def sig_out(sock, ctx=(), d=0):
    n = sock.node
    if n.bl_idname == "NodeReroute":
        return sig_in(n.inputs[0], ctx, d)
    if n.bl_idname == "NodeGroupInput":
        return sig_in(_outer(ctx, sock), ctx[:-1], d) if ctx else ("gi", sock.name)
    if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == "global outputs":
        return ("global", sock.name)
    if d > 60:
        return ("deep", n.name)
    return (n.bl_idname, getattr(getattr(n, "node_tree", None), "name", ""), sock.identifier,
            tuple((i.identifier, sig_in(i, ctx, d + 1)) for i in n.inputs if i.enabled))


def control_key(n, ctx):
    """What a switch above the bundles is controlled by: ('global', name), ('gi', name) or, for a
    constant, ('const', tree, node) so every switch keeps its own identity."""
    f = _from(n.inputs[0])
    if f is not None:
        s = sig_out(f, ctx)
        if s[0] in ("global", "gi"):
            return s
    return ("const", n.id_data.name, n.name, tuple(c.name for c in ctx))


def _choices(n):
    if n.bl_idname == "GeometryNodeSwitch":
        return [False, True]
    if n.bl_idname == "GeometryNodeMenuSwitch":
        return [e.name for e in n.enum_items]
    return list(range(len(n.index_switch_items)))


class Control:
    def __init__(self, key, node, ctx, nested):
        self.key, self.node, self.ctx, self.nested = key, node, ctx, nested
        self.choices = _choices(node)
        self.const = fold_in(node.inputs[0], ctx)
        f = _from(node.inputs[0])
        src = f.node if f is not None else None
        # name of the setting: the constructor input or menu node it comes from, else the switch
        name = node.label or node.name
        while src is not None and src.bl_idname in ("NodeGroupInput", "NodeReroute"):
            if src.bl_idname == "NodeGroupInput" and ctx:
                outer = _outer(ctx, f)
                name = outer.name
                f = _from(outer)
                ctx = ctx[:-1]
                src = f.node if f is not None else None
            elif src.bl_idname == "NodeReroute":
                f = _from(src.inputs[0])
                src = f.node if f is not None else None
            else:
                break
        if src is not None and src.bl_idname == "FunctionNodeInputMenu":
            name = src.label or src.name
        self.name = name

    @property
    def option(self):
        """A constant menu at the top of a part: kept as a Menu Switch the user (and exports) can set."""
        return self.key[0] == "const" and not self.nested and self.node.bl_idname == "GeometryNodeMenuSwitch"


def controls(sock, ctx=(), out=None, seen=None, nested=False):
    """Every switch the record of `sock` passes through, outer ones first."""
    out = {} if out is None else out
    seen = set() if seen is None else seen
    if sock is None:
        return out
    n = sock.node
    key = (n.as_pointer(), sock.identifier, tuple(c.as_pointer() for c in ctx))
    if key in seen:
        return out
    seen.add(key)
    t = n.bl_idname
    if t in SWITCHES:
        k = control_key(n, ctx)
        if k not in out:
            out[k] = Control(k, n, ctx, nested)
        inner_nested = nested or (k[0] == "const" and n.bl_idname == "GeometryNodeMenuSwitch")
        for i in n.inputs[1:]:
            controls(_from(i), ctx, out, seen, inner_nested)
    elif t == "GeometryNodeGroup" and n.node_tree:
        controls(_from(_inner_out(n, sock)), ctx + (n,), out, seen, nested)
    elif t == "NodeGroupInput" and ctx:
        controls(_from(_outer(ctx, sock)), ctx[:-1], out, seen, nested)
    elif t in ("NodeReroute", "NodeJoinBundle"):
        for i in n.inputs:
            for l in i.links:
                if not l.is_muted:
                    controls(l.from_socket, ctx, out, seen, nested)
    elif t == "NodeCombineBundle":
        for i in n.inputs:
            if i.type == "BUNDLE":
                controls(_from(i), ctx, out, seen, nested)
    return out


class Entry:
    __slots__ = ("typ", "sock", "ctx", "value", "sig")

    def __init__(self, typ, sock, ctx):
        self.typ, self.sock, self.ctx = typ, sock, ctx
        self.value = fold_in(sock, ctx)
        self.sig = ("c", _val(self.value)) if self.value is not NOFOLD else ("s", sig_in(sock, ctx))


def record(sock, assign, ctx=()):
    """key -> Entry of the bundle `sock` makes when its switches are set as `assign` says
    (constants pick their own branch). Join Bundle: first link wins."""
    if sock is None:
        return {}
    n = sock.node
    t = n.bl_idname
    if t == "NodeReroute":
        return record(_from(n.inputs[0]), assign, ctx)
    if t in SWITCHES:
        k = control_key(n, ctx)
        v = assign[k] if k in assign else fold_in(n.inputs[0], ctx)
        return record(_from(pick_by(n, v)), assign, ctx)
    if t == "NodeJoinBundle":
        rec = {}
        for l in n.inputs[0].links:
            if not l.is_muted:
                for key, e in record(l.from_socket, assign, ctx).items():
                    rec.setdefault(key, e)
        return rec
    if t == "NodeCombineBundle":
        return {it.name: Entry(it.socket_type, n.inputs[i], ctx) for i, it in enumerate(n.bundle_items)}
    if t == "GeometryNodeGroup" and n.node_tree:
        return record(_from(_inner_out(n, sock)), assign, ctx + (n,))
    if t == "NodeGroupInput" and ctx:
        return record(_from(_outer(ctx, sock)), assign, ctx[:-1])
    raise ValueError(f"can't read a record through {n.name} ({t}) in {n.id_data.name}")


def menu_items(s, ctx):
    """Items of the menu an input carries: from the Menu Switches its source also drives."""
    f = _from(s)
    while f is not None:
        for l in f.links:
            if l.to_node.bl_idname == "GeometryNodeMenuSwitch" and l.to_socket == l.to_node.inputs[0]:
                return [e.name for e in l.to_node.enum_items]
        n = f.node
        if n.bl_idname == "NodeGroupInput" and ctx:
            s, ctx = _outer(ctx, f), ctx[:-1]
            f = _from(s)
        elif n.bl_idname == "NodeReroute":
            f = _from(n.inputs[0])
        else:
            break
    raise ValueError(f"no menu items for {s.node.name}:{s.name}")


# ---------------------------------------------------------------- writing
class Builder:
    """Writes records into a new tree: folded values typed in, live upstream nodes copied once."""

    def __init__(self, tree):
        self.t = tree
        self.memo = {}
        self.globals = None
        self.menus = []

    def node(self, idname, label=""):
        n = self.t.nodes.new(idname)
        n.label = label
        return n

    def set_value(self, dst, v):
        try:
            dst.default_value = v
        except (TypeError, ValueError, AttributeError):
            try:
                dst.default_value = type(dst.default_value)(v)
            except Exception:
                print(f"  could not type {v!r} into {dst.node.name}:{dst.name}")

    def set_input(self, dst, s, ctx):
        v = fold_in(s, ctx)
        if v is not NOFOLD:
            self.set_value(dst, v)
            return
        f = _from(s)
        while f.node.bl_idname == "NodeReroute" or (f.node.bl_idname == "NodeGroupInput" and ctx):
            if f.node.bl_idname == "NodeReroute":
                s = f.node.inputs[0]
            else:
                s = _outer(ctx, f)
                ctx = ctx[:-1]
            f = _from(s)
        self.t.links.new(self.copy_out(f, ctx), dst)

    def copy_out(self, sock, ctx):
        n = sock.node
        key = (n.as_pointer(), sock.identifier, tuple(c.as_pointer() for c in ctx))
        if key in self.memo:
            return self.memo[key]
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "global outputs":
            if self.globals is None:
                self.globals = self.node("GeometryNodeGroup")
                self.globals.node_tree = n.node_tree
            out = self.globals.outputs[sock.name]
        elif n.bl_idname in SWITCHES and fold_in(n.inputs[0], ctx) is not NOFOLD:
            # a switch set by a constant: take its branch
            br = pick_by(n, fold_in(n.inputs[0], ctx))
            f = _from(br)
            out = self.copy_out(f, ctx) if f is not None else None
            if out is None:
                raise ValueError(f"constant branch of {n.name} is not linked")
        elif n.bl_idname == "GeometryNodeGroup" and n.node_tree.name not in KEEP_GROUPS:
            # a helper group: inline what its output needs
            inner = _from(_inner_out(n, sock))
            out = self.copy_out(inner, ctx + (n,))
        elif n.bl_idname == "NodeGroupInput" and not ctx:
            out = part_index_input(self.t)           # the preset's "Index" = which screw etc.
        elif n.bl_idname == "NodeGroupInput":
            return self.copy_out(_from(_outer(ctx, sock)), ctx[:-1])
        else:
            nkey = ("node", n.as_pointer(), tuple(c.as_pointer() for c in ctx))
            m = self.memo.get(nkey)
            if m is None:
                m = self.memo[nkey] = self.copy_node(n)
                for i, s in enumerate(n.inputs):
                    if i < len(m.inputs) and s.enabled:
                        self.set_input(m.inputs[i], s, ctx)
            out = next((o for o in m.outputs if o.identifier == sock.identifier), None)
            if out is None:
                out = m.outputs[list(n.outputs).index(sock)]
        self.memo[key] = out
        return out

    def copy_node(self, n):
        m = self.node(n.bl_idname, n.label)
        m.name = n.name
        if n.bl_idname == "GeometryNodeGroup":
            m.node_tree = n.node_tree
        for p in n.bl_rna.properties:
            if p.is_readonly or p.identifier in SKIP_PROPS or p.identifier.startswith("bl_") \
                    or p.type not in ("ENUM", "BOOLEAN", "INT", "FLOAT", "STRING"):
                continue
            try:
                setattr(m, p.identifier, getattr(n, p.identifier))
            except (TypeError, AttributeError, ValueError):
                pass
        if n.bl_idname == "ShaderNodeValue":
            m.outputs[0].default_value = n.outputs[0].default_value
        if n.bl_idname == "GeometryNodeMenuSwitch":
            m.enum_items.clear()
            for e in n.enum_items:
                m.enum_items.new(e.name)
        if n.bl_idname == "GeometryNodeIndexSwitch":
            while len(m.index_switch_items) < len(n.index_switch_items):
                m.index_switch_items.new()
        return m

    def combine(self, items, label):
        cb = self.node("NodeCombineBundle", label)
        cb.name = label
        cb.bundle_items.clear()
        for k, e in items:
            cb.bundle_items.new(e.typ, k)
            dst = cb.inputs[len(cb.bundle_items) - 1]
            if e.typ == "MENU" and e.value is not NOFOLD:
                self.menu_value(dst, e)
            else:
                self.set_input(dst, e.sock, e.ctx)
        return cb.outputs[0]

    def menu_value(self, dst, e):
        """A menu value needs its items defined: a Menu node driving a Menu Switch with the old items."""
        items = menu_items(e.sock, e.ctx)
        menu = self.node("FunctionNodeInputMenu", dst.name)
        d = self.node("GeometryNodeMenuSwitch", f"{dst.name} items")
        d.data_type = "BOOLEAN"
        d.enum_items.clear()
        for it in items:
            d.enum_items.new(it)
        self.t.links.new(menu.outputs[0], d.inputs[0])
        self.t.links.new(menu.outputs[0], dst)
        self.menus.append((menu, e.value))

    def join(self, base, over):
        """Join Bundle where `over` wins (link made last comes first; first link wins)."""
        j = self.node("NodeJoinBundle")
        self.t.links.new(base, j.inputs[0])
        self.t.links.new(over, j.inputs[0])
        return j.outputs[0]

    def switch(self, ctl, branches):
        n = ctl.node
        m = self.node(n.bl_idname, ctl.name)
        m.name = ctl.name
        if n.bl_idname == "GeometryNodeSwitch":
            m.input_type = "BUNDLE"
            self.t.links.new(branches[0], m.inputs["False"])
            self.t.links.new(branches[1], m.inputs["True"])
        elif n.bl_idname == "GeometryNodeMenuSwitch":
            m.data_type = "BUNDLE"
            m.enum_items.clear()
            for c in ctl.choices:
                m.enum_items.new(c)
            for c, b in zip(ctl.choices, branches):
                self.t.links.new(b, m.inputs[c])
        else:
            m.data_type = "BUNDLE"
            while len(m.index_switch_items) < len(ctl.choices):
                m.index_switch_items.new()
            for i, b in enumerate(branches):
                self.t.links.new(b, m.inputs[i + 1])
        if ctl.option:
            m.inputs[0].default_value = ctl.const      # unlinked: set it here (or from an export preset)
        else:
            self.set_input(m.inputs[0], n.inputs[0], ctl.ctx)
        return m.outputs[0]


# ---------------------------------------------------------------- override trees
def override_tree(ctls, fixed, diff):
    """Options / live switches as a tree; values all branches share are hoisted above the switch."""
    if not ctls:
        d = diff(fixed)
        return {"sig": tuple((k, e.sig) for k, e in d), "top": list(d), "kids": None}
    c, rest = ctls[0], ctls[1:]
    kids = [override_tree(rest, {**fixed, c.key: v}, diff) for v in c.choices]
    if all(k["sig"] == kids[0]["sig"] for k in kids):
        return kids[0]
    common = [(k, e) for k, e in kids[0]["top"]
              if all(any(k2 == k and e2.sig == e.sig for k2, e2 in kid["top"]) for kid in kids[1:])]
    names = {k for k, _ in common}
    for kid in kids:
        kid["top"] = [(k, e) for k, e in kid["top"] if k not in names]
    return {"sig": ("switch", c.key, tuple(k["sig"] for k in kids)), "top": common, "kids": kids, "ctl": c}


def is_mark(e):
    return any(c.node_tree and c.node_tree.name == MARKS for c in e.ctx if c.bl_idname == "GeometryNodeGroup")


def own_values(b, items, label):
    """The part's own values in one Combine, the marks values in another (`<label> marks`), joined."""
    marks = [(k, e) for k, e in items if is_mark(e)]
    rest = [(k, e) for k, e in items if not is_mark(e)]
    if not marks:
        return b.combine(rest, label)
    m = b.combine(marks, f"{label} marks")
    return b.join(b.combine(rest, label), m) if rest else m


def build_tree(b, node, label):
    """Combine of the node's own values (marks apart), joined under its switch of branches."""
    own = own_values(b, node["top"], label) if node["top"] or node["kids"] is None else None
    if node["kids"] is None:
        return own
    kids = [build_tree(b, k, f"{label}: {c}") for k, c in zip(node["kids"], node["ctl"].choices)]
    sw = b.switch(node["ctl"], kids)
    return b.join(own, sw) if own is not None else sw


def count(node):
    return len(node["top"]) + sum(count(k) for k in node["kids"] or [])


# ---------------------------------------------------------------- the build
def slot_sources(group_name):
    """slot -> output socket of its old preset (rig wrappers skipped)."""
    g = bpy.data.node_groups[group_name]
    out = {}
    for s in g.nodes["parts bundle"].inputs:
        f = _from(s)
        if f is None:
            continue
        n = f.node
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name.endswith("(rig)"):
            f = _from(n.inputs[0])
        out[s.name] = f
    return out


PART_INDEX = "part index"


def part_index_input(tree):
    if PART_INDEX not in [i.name for i in tree.interface.items_tree if getattr(i, "in_out", "") == "INPUT"]:
        tree.interface.new_socket(PART_INDEX, in_out="INPUT", socket_type="NodeSocketInt")
    gi = next((n for n in tree.nodes if n.bl_idname == "NodeGroupInput"), None) or tree.nodes.new("NodeGroupInput")
    return gi.outputs[PART_INDEX]


def pass_part_index(tree, inst):
    """Hand `part index` down to a group instance that wants it."""
    if PART_INDEX in inst.inputs:
        tree.links.new(part_index_input(tree), inst.inputs[PART_INDEX])


MADE = set()


def new_group(name):
    old = bpy.data.node_groups.get(name)
    if old is not None:
        if old.name not in MADE:
            raise ValueError(f"a group called {name!r} already exists")
        bpy.data.node_groups.remove(old)
    MADE.add(name)
    g = bpy.data.node_groups.new(name, "GeometryNodeTree")
    g.interface.new_socket("Bundle", in_out="OUTPUT", socket_type="NodeSocketBundle")
    return g


def layout(g):
    nodes = [n for n in g.nodes if n.bl_idname not in ("NodeGroupOutput", "NodeFrame")]
    combines = [n for n in nodes if n.bl_idname == "NodeCombineBundle"]
    others = [n for n in nodes if n not in combines]
    for i, n in enumerate(others):
        n.location = (-500 - 220 * (i // 6), -160 * (i % 6))
    for i, n in enumerate(combines):
        n.location = (0, -60 - 420 * i) if len(combines) > 1 else (0, 0)
        n.width = 200
    o = next(n for n in g.nodes if n.bl_idname == "NodeGroupOutput")
    o.location = (600, 0)


def part_group(name, node, log):
    g = new_group(name)
    b = Builder(g)
    out = build_tree(b, node, name)
    o = g.nodes.new("NodeGroupOutput")
    g.links.new(out, o.inputs[0])
    for menu, v in b.menus:
        menu.value = v
    joins = [n for n in g.nodes if n.bl_idname in ("NodeJoinBundle",) or n.bl_idname in SWITCHES and n.outputs[0].type == "BUNDLE"]
    layout(g)
    for i, n in enumerate(joins):
        n.location = (300, -200 * i)
    log.append(f"  {name}: {count(node)} values")
    return g


def build_part(part, V, X):
    log = []
    vs, xs = V[part], X[part]
    cv, cx = controls(vs), controls(xs)
    # GripV: everything; options and live switches as a tree
    vctl = [c for c in cv.values() if c.option or c.key[0] in ("global", "gi")]
    vfix = {k: c.const for k, c in cv.items() if c not in vctl}
    vdef = {**vfix, **{c.key: c.const for c in vctl if c.option}}

    def vdiff(a):
        return list(record(vs, {**vfix, **a}).items())
    groups = {"GripV": part_group(f"GripV {part} parameters", override_tree(vctl, {}, vdiff), log)}
    vbase = record(vs, vdef) if not [c for c in vctl if not c.option] else None

    xctl = [c for c in cx.values() if (c.option or c.key[0] in ("global", "gi")) and c.key != GRIPD]
    xfix = {k: c.const for k, c in cx.items() if c not in xctl and k != GRIPD}

    def xdiff(a):
        rx = record(xs, {**xfix, **a, GRIPD: False})
        rv = vbase if vbase is not None else record(vs, {**vdef, **{k: v for k, v in a.items() if k in cv}})
        return [(k, e) for k, e in rx.items() if k not in rv or rv[k].sig != e.sig]

    def ddiff(a):
        rt = record(xs, {**xfix, **a, GRIPD: True})
        rf = record(xs, {**xfix, **a, GRIPD: False})
        return [(k, e) for k, e in rt.items() if k not in rf or rf[k].sig != e.sig]
    xt = override_tree(xctl, {}, xdiff)
    if count(xt):
        groups["GripX"] = part_group(f"GripX {part} parameters", xt, log)
    if GRIPD in cx:
        dt = override_tree(xctl, {}, ddiff)
        if count(dt):
            groups["GripD"] = part_group(f"GripD {part} parameters", dt, log)
    print(f"{part}:", *log, sep="\n")
    return groups


def layer_group(layer, parts):
    """<layer> layer: part name in, that part's values out (nothing when the layer's flag is off)."""
    g = new_group(f"{layer} layer")
    g.interface.new_socket("part", in_out="INPUT", socket_type="NodeSocketString")
    gi = g.nodes.new("NodeGroupInput")
    gi.location = (-600, 300)
    top = g.nodes.new("NodeCombineBundle")
    top.name = top.label = layer
    top.bundle_items.clear()
    for i, (part, pg) in enumerate(parts.items()):
        n = g.nodes.new("GeometryNodeGroup")
        n.node_tree = pg
        n.location = (-300, -150 * i)
        top.bundle_items.new("BUNDLE", part)
        g.links.new(n.outputs[0], top.inputs[part])
        pass_part_index(g, n)
    get = g.nodes.new("NodeGetBundleItem")
    get.socket_type = "BUNDLE"
    get.label = "this part"
    get.location = (250, 0)
    g.links.new(top.outputs[0], get.inputs["Bundle"])
    g.links.new(gi.outputs["part"], get.inputs["Path"])
    out = get.outputs["Item"]
    if layer in FLAGS:
        glob = g.nodes.new("GeometryNodeGroup")
        glob.node_tree = bpy.data.node_groups["global outputs"]
        glob.location = (250, 250)
        sw = g.nodes.new("GeometryNodeSwitch")
        sw.input_type = "BUNDLE"
        sw.label = f"{layer} on"
        sw.location = (500, 0)
        g.links.new(glob.outputs[FLAGS[layer]], sw.inputs["Switch"])
        g.links.new(out, sw.inputs["True"])
        out = sw.outputs[0]
    o = g.nodes.new("NodeGroupOutput")
    o.location = (750, 0)
    g.links.new(out, o.inputs[0])
    return g


def variant_menu():
    """One `variant` menu: GripV / GripX / GripD (the old `style` menu is gone: with layers a style is a variant).
    global outputs passes `variant index` (0 GripV, 1 GripX, 2 GripD; a new variant = a new menu item) and the
    two layer flags `GripX layer` (GripX or GripD: GripD sits on the GripX layer) and `GripD layer`.
    The old overlapping outputs (gripx, gripD, GripV, variant index as GripV/GripX, GripX/dualsense layer)
    are replaced at every reader."""
    gp = bpy.data.node_groups["global parameters"]
    go = bpy.data.node_groups["global outputs"]
    cb = next(n for n in gp.nodes if n.bl_idname == "NodeCombineBundle")
    sep = next(n for n in go.nodes if n.bl_idname == "NodeSeparateBundle")
    outs = {i.name: i for i in go.interface.items_tree if getattr(i, "in_out", "") == "OUTPUT"}
    # readers of global outputs
    for t in bpy.data.node_groups:
        for n in [n for n in t.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == go]:
            gx, gd = n.outputs["gripx"], n.outputs["gripD"]
            for old, new in (("GripX layer", gx), ("dualsense layer", gd), ("variant index", gx)):
                if old in n.outputs:
                    for l in list(n.outputs[old].links):
                        t.links.new(new, l.to_socket)
            for l in list(n.outputs["GripV"].links):
                to = l.to_socket
                sw = to.node
                if sw.bl_idname == "GeometryNodeSwitch" and to == sw.inputs[0]:
                    f, tr = sw.inputs["False"], sw.inputs["True"]
                    fl, tl = _from(f), _from(tr)
                    fv, tv = getattr(f, "default_value", None), getattr(tr, "default_value", None)
                    for x in list(f.links) + list(tr.links):
                        t.links.remove(x)
                    if fv is not None:
                        f.default_value, tr.default_value = tv, fv
                    if tl is not None:
                        t.links.new(tl, f)
                    if fl is not None:
                        t.links.new(fl, tr)
                    t.links.new(gx, to)
                else:
                    no = t.nodes.new("FunctionNodeBooleanMath")
                    no.operation = "NOT"
                    no.label = "GripV = not GripX layer"
                    no.location = (n.location.x + 200, n.location.y)
                    no.parent = n.parent
                    t.links.new(gx, no.inputs[0])
                    t.links.new(no.outputs[0], to)
    for name in ("GripV", "variant index", "GripX layer", "dualsense layer"):
        if name in outs:
            go.interface.remove(outs[name])
    outs["gripx"].name, outs["gripD"].name = "GripX layer", "GripD layer"
    # global parameters: one menu
    ms_v = _from(cb.inputs["gripx"]).node                    # variant Menu Switch (GripX / GripV)
    ms_s = _from(cb.inputs["gripD"]).node                    # style Menu Switch (xbox / dualsense)
    sw_s = _from(ms_s.inputs[0]).node                        # passes the style only for GripX
    olds = {}
    for t in bpy.data.node_groups:
        for n in t.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree == gp:
                olds[n] = (n.inputs["variant"].default_value, n.inputs["style"].default_value)
    x_readers = [l.to_socket for l in ms_v.outputs["GripX"].links if l.to_node not in (cb, sw_s)]
    ms_v.enum_items.new("GripD")
    names = [e.name for e in ms_v.enum_items]
    ms_v.enum_items.move(names.index("GripV"), 0)
    ms_v.data_type = "INT"
    ms_v.inputs["GripV"].default_value, ms_v.inputs["GripX"].default_value, ms_v.inputs["GripD"].default_value = 0, 1, 2
    ms_v.name = ms_v.label = "variant"
    lay_x = gp.nodes.new("FunctionNodeBooleanMath")
    lay_x.operation = "NOT"
    lay_x.label = "GripX layer = GripX or GripD"
    lay_x.location = (ms_v.location.x + 250, ms_v.location.y - 150)
    gp.links.new(ms_v.outputs["GripV"], lay_x.inputs[0])
    for to in x_readers:
        gp.links.new(lay_x.outputs[0], to)
    for name in ("GripV", "variant index"):
        for node in (cb, sep):
            i = next((k for k, it in enumerate(node.bundle_items) if it.name == name), None)
            if i is not None:
                node.bundle_items.remove(node.bundle_items[i])
    for node in (cb, sep):
        for it in node.bundle_items:
            if it.name in ("gripx", "gripD"):
                it.name = {"gripx": "GripX layer", "gripD": "GripD layer"}[it.name]
        node.bundle_items.new("INT", "variant index")
    gp.links.new(lay_x.outputs[0], cb.inputs["GripX layer"])
    gp.links.new(ms_v.outputs["GripD"], cb.inputs["GripD layer"])
    gp.links.new(ms_v.outputs[0], cb.inputs["variant index"])
    gp.nodes.remove(ms_s)
    gp.nodes.remove(sw_s)
    st = next(i for i in gp.interface.items_tree if getattr(i, "in_out", "") == "INPUT" and i.name == "style")
    gp.interface.remove(st)
    for n, (v, sty) in olds.items():
        n.inputs["variant"].default_value = "GripD" if v == "GripX" and sty == "dualsense" else v
    go.interface.new_socket("variant index", in_out="OUTPUT", socket_type="NodeSocketInt")
    gout = _gout(go)
    for name in ("GripX layer", "GripD layer", "variant index"):
        go.links.new(sep.outputs[name], gout.inputs[name])


def board_layer(by_layer):
    """OSUMGP layer: on when the global `board` is osumgp. Its part groups start as full copies of the GripV
    front buttons (every value), to be trimmed down to what the board changes."""
    gp = bpy.data.node_groups["global parameters"]
    go = bpy.data.node_groups["global outputs"]
    cb = next(n for n in gp.nodes if n.bl_idname == "NodeCombineBundle")
    sep = next(n for n in go.nodes if n.bl_idname == "NodeSeparateBundle")
    board = _from(cb.inputs["board index"]).node
    flag = FLAGS["OSUMGP"]
    for node in (cb, sep):
        node.bundle_items.new("BOOLEAN", flag)
    gp.links.new(board.outputs["osumgp"], cb.inputs[flag])
    go.interface.new_socket(flag, in_out="OUTPUT", socket_type="NodeSocketBool")
    go.links.new(sep.outputs[flag], _gout(go).inputs[flag])
    for part in BOARD_PARTS:
        src = by_layer["GripV"][part]
        g = src.copy()
        g.name = f"OSUMGP {part} parameters"
        for n in g.nodes:
            for attr in ("name", "label"):
                v = getattr(n, attr)
                if v.startswith("GripV "):
                    setattr(n, attr, "OSUMGP " + v[len("GripV "):])
        by_layer["OSUMGP"][part] = g


BUMPER_SMD = "bumper smd height"
BUMPER_SMD_TIP = ("Y distance from the bumper switch's KiCad footprint origin (board CSV row right_shoulder) to the "
                  "pressing surface of the bumper. Footprint libraries put the origin in different spots for the same "
                  "switch (Alpakka SKHHLM vs OSUMGP SKHHLN, 1.27 mm apart), so a board layer sets its own value and "
                  "the switch press point stays where it is. shaft offset is measured from that pressing surface")
BUMPER_SMD_VALUES = {"GripV": 5.07, "OSUMGP": 3.80}   # Alpakka: measured on the current bumper; OSUMGP: - 1.27


def bumper_smd_height(by_layer):
    """`bumper smd height` in R1L1: the bumper is placed from the switch's pressing surface, not from the footprint
    origin. GripV holds Alpakka's value (its `shaft offset` Y loses the same amount, so Alpakka is unchanged);
    the OSUMGP layer overrides only this value, so its bumpers press the switch where Alpakka's do."""
    v = by_layer["GripV"]["R1L1"]
    c = v.nodes[v.name]
    c.bundle_items.new("FLOAT", BUMPER_SMD)
    c.inputs[BUMPER_SMD].default_value = BUMPER_SMD_VALUES["GripV"]
    for layer in by_layer.values():
        g = layer.get("R1L1")
        if g is None:
            continue
        for n in g.nodes:
            if n.bl_idname == "NodeCombineBundle" and "shaft offset" in n.inputs and not n.inputs["shaft offset"].is_linked:
                off = n.inputs["shaft offset"].default_value
                off[1] -= BUMPER_SMD_VALUES["GripV"]
    o = new_group("OSUMGP R1L1 parameters")
    oc = o.nodes.new("NodeCombineBundle")
    oc.name = oc.label = o.name
    oc.bundle_items.clear()
    oc.bundle_items.new("FLOAT", BUMPER_SMD)
    oc.inputs[BUMPER_SMD].default_value = BUMPER_SMD_VALUES["OSUMGP"]
    out = o.nodes.new("NodeGroupOutput")
    out.location = (300, 0)
    o.links.new(oc.outputs[0], out.inputs[0])
    by_layer["OSUMGP"]["R1L1"] = o
    lo = bpy.data.node_groups["lever R1L1 outputs"]
    sep = next(n for n in lo.nodes if n.bl_idname == "NodeSeparateBundle")
    sep.bundle_items.new("FLOAT", BUMPER_SMD)
    sock = lo.interface.new_socket(BUMPER_SMD, in_out="OUTPUT", socket_type="NodeSocketFloat")
    sock.description = BUMPER_SMD_TIP
    lo.links.new(sep.outputs[BUMPER_SMD], _gout(lo).inputs[BUMPER_SMD])
    lb = bpy.data.node_groups["lever R1L1 base"]
    add = lb.nodes["Vector Math.011"]                  # board part position + shaft offset
    src = next(n for n in lb.nodes if getattr(n, "node_tree", None) == lo and n.outputs["shaft offset"].is_linked)
    xyz = lb.nodes.new("ShaderNodeCombineXYZ")
    xyz.label = "to pressing surface"
    xyz.location = (add.location.x - 200, add.location.y - 150)
    xyz.parent = add.parent
    lb.links.new(src.outputs[BUMPER_SMD], xyz.inputs["Y"])
    plus = lb.nodes.new("ShaderNodeVectorMath")
    plus.operation = "ADD"
    plus.label = "pressing surface + shaft offset"
    plus.location = (add.location.x, add.location.y - 150)
    plus.parent = add.parent
    lb.links.new(xyz.outputs[0], plus.inputs[0])
    lb.links.new(src.outputs["shaft offset"], plus.inputs[1])
    lb.links.new(plus.outputs[0], add.inputs[1])


def plain_labels(by_layer, layer_groups):
    """Combines that hold parameters carry no layer or part in their label, so a copied group needs no renaming:
    a part's main Combine has none, its marks Combine says `marks`, a preset Combine only its preset name; a
    layer's top Combine has none. Node names stay (scripts and the Grip tab find the nodes by name)."""
    for parts in by_layer.values():
        for g in parts.values():
            for n in g.nodes:
                if n.bl_idname != "NodeCombineBundle":
                    continue
                if n.name == g.name:
                    n.label = ""
                elif n.name.startswith(g.name + ": "):
                    n.label = n.name[len(g.name) + 2:]
                elif n.name.startswith(g.name + " "):
                    n.label = n.name[len(g.name) + 1:]
    for lg in layer_groups.values():
        for n in lg.nodes:
            if n.bl_idname == "NodeCombineBundle":
                n.label = ""


def part_layers(layer_groups):
    """Part name in: every layer's values for that part joined (most specific on top wins)."""
    g = new_group("part layers")
    g.interface.new_socket("part", in_out="INPUT", socket_type="NodeSocketString")
    gi = g.nodes.new("NodeGroupInput")
    gi.location = (-500, 0)
    j = g.nodes.new("NodeJoinBundle")
    j.label = "top wins"
    j.location = (0, 0)
    for i, layer in enumerate(LAYERS):     # GripV first ... most specific last = shown on top = wins
        ln = g.nodes.new("GeometryNodeGroup")
        ln.node_tree = layer_groups[layer]
        if layer in FLAGS:      # a part this layer doesn't change is simply missing there: no warning for that
            ln.warning_propagation = "ERRORS"
        ln.location = (-250, 200 - 180 * i)
        g.links.new(gi.outputs["part"], ln.inputs["part"])
        pass_part_index(g, ln)
        g.links.new(ln.outputs[0], j.inputs[0])
    o = g.nodes.new("NodeGroupOutput")
    o.location = (250, 0)
    g.links.new(j.outputs[0], o.inputs[0])
    return g


def rebuild_selector(pl, rig):
    """selector = part layers. Its `part` menu (and every saved choice) stays; a String Menu Switch
    turns the choice into the part name."""
    sel = bpy.data.node_groups["selector"]
    ms = sel.nodes["Menu Switch.001"]
    items = [e.name for e in ms.enum_items]
    for n in list(sel.nodes):
        if n.bl_idname not in ("NodeGroupInput", "NodeGroupOutput") and n != ms:
            sel.nodes.remove(n)
    gis = [n for n in sel.nodes if n.bl_idname == "NodeGroupInput"]
    for n in gis[1:]:
        sel.nodes.remove(n)
    gi = gis[0]
    go = next(n for n in sel.nodes if n.bl_idname == "NodeGroupOutput")
    ms.data_type = "STRING"
    ms.name = ms.label = "part name"
    for it in items:
        ms.inputs[it].default_value = it
    sel.links.new(gi.outputs["part"], ms.inputs["Menu"])
    p = sel.nodes.new("GeometryNodeGroup")
    p.node_tree = pl
    sel.links.new(ms.outputs[0], p.inputs["part"])
    if PART_INDEX in p.inputs:
        sel.links.new(gi.outputs["part index"], p.inputs[PART_INDEX])
    r = sel.nodes.new("GeometryNodeGroup")
    r.node_tree = rig
    sel.links.new(p.outputs[0], r.inputs["Bundle"])
    sel.links.new(ms.outputs[0], r.inputs["part"])
    sel.links.new(r.outputs[0], go.inputs[0])
    gi.location, ms.location, p.location, r.location, go.location = (-600, 0), (-350, -100), (-100, 0), (150, 0), (400, 0)


# ---------------------------------------------------------------- rig
RIGS = ("GripV", "GripX", "GripD")     # handle sets: armatures case rig / case rig X xbox / case rig X dualsense
RIG_LABEL = {"GripV": "case rig", "GripX": "case rig X xbox", "GripD": "case rig X dualsense"}


def rig_sources(group_name):
    """slot -> old (rig) group wrapping it."""
    g = bpy.data.node_groups[group_name]
    out = {}
    for s in g.nodes["parts bundle"].inputs:
        f = _from(s)
        if f is not None and f.node.bl_idname == "GeometryNodeGroup" and f.node.node_tree.name.endswith("(rig)"):
            out[s.name] = f.node.node_tree
    return out


def rig_chains(rig):
    """old (rig) group -> {handle set: [(key, type, item socket)]} from its Store Bundle Item chains."""
    use = _from(_gout(rig).inputs[0]).node                     # `use rig` switch
    top = _from(use.inputs["True"])
    if top.node.bl_idname == "GeometryNodeSwitch":             # GripX: style switch, False xbox / True dualsense
        ends = {"GripX": _from(top.node.inputs["False"]), "GripD": _from(top.node.inputs["True"])}
    else:
        ends = {"GripV": top}
    chains = {}
    for hs, f in ends.items():
        items, n = [], f.node
        while n.bl_idname == "NodeStoreBundleItem":
            items.append((n.inputs["Path"].default_value, n.socket_type, n.inputs["Item"]))
            n = _from(n.inputs["Bundle"]).node
        chains[hs] = items[::-1]
    return chains


def _rig_name(name, hs):
    for w in (" (xbox)", " dualsense", " xbox"):
        name = name.replace(w, "")
    return f"{hs}: {name}"


class RigCopy(Builder):
    """Copies one handle set's nodes: groups stay instances, nothing is folded (the values carry drivers)."""

    def __init__(self, tree, old, sep, gi, hs, frame):
        super().__init__(tree)
        self.old, self.sep, self.gi, self.hs, self.frame = old, sep, gi, hs, frame
        self.renamed = {}

    def link_in(self, dst, src):
        f = _from(src)
        if f is None:
            if hasattr(src, "default_value") and hasattr(dst, "default_value"):
                self.set_value(dst, src.default_value)
            return
        self.t.links.new(self.out(f), dst)

    def out(self, f):
        n = f.node
        while n.bl_idname == "NodeReroute":
            f = _from(n.inputs[0])
            n = f.node
        if n.bl_idname == "NodeSeparateBundle":
            return self.sep.outputs[f.name]
        if n.bl_idname == "NodeGroupInput":
            return self.gi.outputs["Bundle"]
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name == "global outputs":
            if self.globals is None:
                self.globals = self.node("GeometryNodeGroup")
                self.globals.node_tree = n.node_tree
            return self.globals.outputs[f.name]
        m = self.memo.get(n.as_pointer())
        if m is None:
            m = self.memo[n.as_pointer()] = self.copy_node(n)
            m.name = m.label = _rig_name(n.name, self.hs)
            m.parent = self.frame
            self.renamed[n.name] = m.name
            for i, s in enumerate(n.inputs):
                if i < len(m.inputs) and s.enabled:
                    self.link_in(m.inputs[i], s)
        return next(o for o in m.outputs if o.identifier == f.identifier)


def copy_drivers(old, new, renamed):
    import re
    ad = old.animation_data
    for fc in (ad.drivers if ad else ()):
        m = re.match(r'nodes\["(.+?)"\](.*)', fc.data_path)
        if not m or m.group(1) not in renamed:
            continue
        path = f'nodes["{renamed[m.group(1)]}"]{m.group(2)}'
        try:
            nf = new.driver_add(path, fc.array_index)
        except TypeError:
            nf = new.driver_add(path)
        d, od = nf.driver, fc.driver
        d.type, d.expression, d.use_self = od.type, od.expression, od.use_self
        for v in od.variables:
            nv = d.variables.new()
            nv.name, nv.type = v.name, v.type
            for t, nt in zip(v.targets, nv.targets):
                if v.type == "SINGLE_PROP":
                    nt.id_type = t.id_type
                nt.id = t.id
                for a in ("data_path", "bone_target", "transform_type", "transform_space", "rotation_mode"):
                    try:
                        setattr(nt, a, getattr(t, a))
                    except (AttributeError, TypeError):
                        pass


def _drivers(old):
    """node name -> [(path after the node, fcurve)]"""
    import re
    out = {}
    ad = old.animation_data
    for fc in (ad.drivers if ad else ()):
        m = re.match(r'nodes\["(.+?)"\](.*)', fc.data_path)
        if m:
            out.setdefault(m.group(1), []).append((m.group(2), fc))
    return out


def _upstream(sock, seen):
    f = _from(sock)
    if f is None or f.node.as_pointer() in seen:
        return
    seen[f.node.as_pointer()] = f.node
    for s in f.node.inputs:
        _upstream(s, seen)


def handle_sets(old):
    """{handle set: (chain items, {handle: (node, input index or None, fcurves, type)})}: the values the bones
    drive, found from the drivers on the nodes each chain reads."""
    import re
    drv = _drivers(old)
    res = {}
    for hs, items in rig_chains(old).items():
        seen = {}
        for _, _, src in items:
            _upstream(src, seen)
        hands = {}
        for n in seen.values():
            for rest, fc in drv.get(n.name, []):
                if n.bl_idname == "ShaderNodeValue":
                    key = n.name.split(":", 1)[-1].strip()
                    hands.setdefault(key, (n, None, [], "FLOAT"))[2].append(fc)
                else:
                    k = int(re.match(r"\.inputs\[(\d+)\]", rest).group(1))
                    sock = n.inputs[k]
                    hands.setdefault(sock.name, (n, k, [], "VECTOR" if sock.type == "VECTOR" else "FLOAT"))[2].append(fc)
        # unlinked values on the rig's helper groups (rest pose of the handles: original button top ...)
        # differ per armature too, so they sit with the handles
        for n in seen.values():
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name != "global outputs":
                for k, sock in enumerate(n.inputs):
                    if sock.enabled and not sock.is_linked and sock.type in ("VECTOR", "VALUE") \
                            and sock.name not in hands:
                        hands[sock.name] = (n, k, [], "VECTOR" if sock.type == "VECTOR" else "FLOAT")
        res[hs] = (items, hands)
    return res


def _copy_fc(fc, tree, path, index):
    try:
        nf = tree.driver_add(path, index)
    except TypeError:
        nf = tree.driver_add(path)
    d, od = nf.driver, fc.driver
    d.type, d.expression, d.use_self = od.type, od.expression, od.use_self
    for v in od.variables:
        nv = d.variables.new()
        nv.name, nv.type = v.name, v.type
        for t, nt in zip(v.targets, nv.targets):
            if v.type == "SINGLE_PROP":
                nt.id_type = t.id_type
            nt.id = t.id
            for a in ("data_path", "bone_target", "transform_type", "transform_space", "rotation_mode"):
                try:
                    setattr(nt, a, getattr(t, a))
                except (AttributeError, TypeError):
                    pass


class MathCopy(RigCopy):
    """Copies the rig math once; every value a bone drives comes from the `handles` Separate instead."""

    def __init__(self, tree, old, sep, gi, frame, by_node, by_input):
        super().__init__(tree, old, sep, gi, "", frame)
        self.by_node, self.by_input = by_node, by_input

    def link_in(self, dst, src):
        h = self.by_input.get((src.node.as_pointer(), list(src.node.inputs).index(src)))
        if h is not None:
            self.t.links.new(h, dst)
            return
        super().link_in(dst, src)

    def out(self, f):
        h = self.by_node.get(f.node.as_pointer())
        if h is not None:
            return h
        fresh = f.node.as_pointer() not in self.memo
        sock = super().out(f)
        m = sock.node
        if not fresh or self.memo.get(f.node.as_pointer()) is not m:
            return sock
        name = f.node.name
        for w in (" (xbox)", " dualsense", " xbox"):
            name = name.replace(w, "")
        m.name = m.label = name
        return sock


def rig_group(part, olds):
    """<part> rig: only the rig math. The part's values and its handles (from `handles`) in; the values the
    handles drive are put on top. Returns the group and the part's handles per armature."""
    g = new_group(f"{part} rig")
    g.interface.new_socket("Bundle", in_out="INPUT", socket_type="NodeSocketBundle")
    g.interface.new_socket("handles", in_out="INPUT", socket_type="NodeSocketBundle")
    gi = g.nodes.new("NodeGroupInput")
    gi.location = (-500, 0)
    sep = g.nodes.new("NodeSeparateBundle")
    sep.name = sep.label = "values"
    sep.location = (-250, 150)
    sep.bundle_items.clear()
    have = set()
    for old in olds:
        for it in next(n for n in old.nodes if n.bl_idname == "NodeSeparateBundle").bundle_items:
            if it.name not in have:
                have.add(it.name)
                sep.bundle_items.new(it.socket_type, it.name)
    g.links.new(gi.outputs["Bundle"], sep.inputs[0])
    sets = {}
    for old in olds:
        for hs, (items, hands) in handle_sets(old).items():
            sets[hs] = (old, items, hands)
    hsep = g.nodes.new("NodeSeparateBundle")
    hsep.name = hsep.label = "handles"
    hsep.location = (-250, -150)
    hsep.bundle_items.clear()
    keys = {}
    for hs in RIGS:
        for key, (_, _, _, typ) in sets[hs][2].items():
            keys.setdefault(key, typ)
    for key, typ in keys.items():
        hsep.bundle_items.new(typ, key)
    g.links.new(gi.outputs["handles"], hsep.inputs[0])
    # the math, copied once from the armature with the most values
    ref = max(RIGS, key=lambda h: len(sets[h][1]))
    old, items, hands = sets[ref]
    by_node = {n.as_pointer(): hsep.outputs[key] for key, (n, k, _, _) in hands.items() if k is None}
    by_input = {(n.as_pointer(), k): hsep.outputs[key] for key, (n, k, _, _) in hands.items() if k is not None}
    driven = {n.as_pointer() for n, k, fcs, _ in hands.values() if fcs}
    mc = MathCopy(g, old, sep, gi, None, by_node, by_input)
    out = g.nodes.new("NodeCombineBundle")
    out.name = out.label = "rig values"
    out.bundle_items.clear()
    kept = []
    for key, typ, src in items:
        seen = {}
        _upstream(src, seen)
        if not driven & set(seen):
            print(f"  {part} rig: {key} has no handle, left out")
            continue
        kept.append((key, typ, src))
        out.bundle_items.new(typ, key)
    for i, (key, typ, src) in enumerate(kept):
        mc.link_in(out.inputs[i], src)
    nodes = [n for n in g.nodes if n.as_pointer() in {m.as_pointer() for m in mc.memo.values()}]
    for i, n in enumerate(nodes):
        n.location = (0 + 220 * (i // 5), -140 * (i % 5))
    out.location = (60 + 220 * (len(nodes) // 5 + 1), 0)
    j = g.nodes.new("NodeJoinBundle")
    j.label = "handles win"
    j.location = (out.location.x + 280, 0)
    g.links.new(gi.outputs["Bundle"], j.inputs[0])
    g.links.new(out.outputs[0], j.inputs[0])
    o = g.nodes.new("NodeGroupOutput")
    o.location = (j.location.x + 220, 0)
    g.links.new(j.outputs[0], o.inputs[0])
    return g, {hs: sets[hs][2] for hs in RIGS}


def handles_group(parts):
    """handles: every value the rig bones drive, per armature (case rig / case rig X xbox / case rig X dualsense),
    one Combine per part. `variant index` from global outputs (0 GripV, 1 GripX, 2 GripD)
    picks the armature. All rig drivers live here."""
    g = new_group("handles")
    glob = g.nodes.new("GeometryNodeGroup")
    glob.node_tree = bpy.data.node_groups["global outputs"]
    glob.location = (600, 300)
    pick = g.nodes.new("GeometryNodeIndexSwitch")
    pick.data_type = "BUNDLE"
    pick.label = "armature"
    pick.location = (850, 0)
    while len(pick.index_switch_items) < len(RIGS):
        pick.index_switch_items.new()
    g.links.new(glob.outputs["variant index"], pick.inputs[0])
    y0 = 0
    for i, hs in enumerate(RIGS):
        fr = g.nodes.new("NodeFrame")
        fr.name = fr.label = RIG_LABEL[hs]
        arm = g.nodes.new("NodeCombineBundle")
        arm.name = arm.label = RIG_LABEL[hs]
        arm.bundle_items.clear()
        arm.parent = fr
        y = y0
        for part, sets in parts.items():
            cb = g.nodes.new("NodeCombineBundle")
            cb.name = cb.label = f"{RIG_LABEL[hs]}: {part}"
            cb.bundle_items.clear()
            cb.parent = fr
            cb.location = (100, y)
            hands = sets[hs]
            for j, (key, (n, k, fcs, typ)) in enumerate(hands.items()):
                if typ == "VECTOR":
                    v = g.nodes.new("FunctionNodeInputVector")
                    v.vector = n.inputs[k].default_value
                    path = "vector"
                else:
                    v = g.nodes.new("ShaderNodeValue")
                    v.outputs[0].default_value = n.outputs[0].default_value if k is None else n.inputs[k].default_value
                    path = "outputs[0].default_value"
                v.name = v.label = f"{RIG_LABEL[hs]}: {part} {key}"
                v.parent = fr
                v.hide = True
                v.location = (-150, y - 40 * j)
                for fc in fcs:
                    _copy_fc(fc, g, f'nodes["{v.name}"].{path}', fc.array_index if typ == "VECTOR" else -1)
                cb.bundle_items.new(typ, key)
                g.links.new(v.outputs[0], cb.inputs[key])
            arm.bundle_items.new("BUNDLE", part)
            g.links.new(cb.outputs[0], arm.inputs[part])
            y -= max(40 * len(hands), 120) + 40
        arm.location = (400, y0)
        g.links.new(arm.outputs[0], pick.inputs[i + 1])
        y0 = y - 120
    o = g.nodes.new("NodeGroupOutput")
    o.location = (1100, 0)
    g.links.new(pick.outputs[0], o.inputs[0])
    return g


def rig_group_all(rigs, handles):
    """rig: drives part values from the handles (not a variant layer). Part name + the part's values in; with
    `use rig` on, a part that has handles gets the values they drive on top, from the chosen variant's
    armature. Switches only run the branch they pass on, so only the asked part's rig is evaluated."""
    g = new_group("rig")
    g.interface.new_socket("Bundle", in_out="INPUT", socket_type="NodeSocketBundle")
    g.interface.new_socket("part", in_out="INPUT", socket_type="NodeSocketString")
    gi = g.nodes.new("NodeGroupInput")
    gi.location = (-900, 0)
    glob = g.nodes.new("GeometryNodeGroup")
    glob.node_tree = bpy.data.node_groups["global outputs"]
    glob.location = (-900, 400)
    hn = g.nodes.new("GeometryNodeGroup")
    hn.node_tree = handles
    hn.location = (-450, 400)
    out = gi.outputs["Bundle"]
    for i, (part, rg) in enumerate(rigs.items()):
        y = -200 * i
        cmp = g.nodes.new("FunctionNodeCompare")
        cmp.data_type = "STRING"
        cmp.operation = "EQUAL"
        cmp.label = f"part is {part}"
        cmp.location = (-250, y + 60)
        g.links.new(gi.outputs["part"], next(x for x in cmp.inputs if x.name == "A" and x.enabled))
        next(x for x in cmp.inputs if x.name == "B" and x.enabled).default_value = part
        get = g.nodes.new("NodeGetBundleItem")
        get.socket_type = "BUNDLE"
        get.label = f"{part} handles"
        get.location = (-250, y - 60)
        g.links.new(hn.outputs[0], get.inputs["Bundle"])
        get.inputs["Path"].default_value = part
        n = g.nodes.new("GeometryNodeGroup")
        n.node_tree = rg
        n.location = (0, y - 60)
        g.links.new(gi.outputs["Bundle"], n.inputs["Bundle"])
        g.links.new(get.outputs["Item"], n.inputs["handles"])
        sw = g.nodes.new("GeometryNodeSwitch")
        sw.input_type = "BUNDLE"
        sw.label = part
        sw.location = (250 + 200 * i, 0)
        g.links.new(cmp.outputs[0], sw.inputs["Switch"])
        g.links.new(out, sw.inputs["False"])
        g.links.new(n.outputs[0], sw.inputs["True"])
        out = sw.outputs[0]
    use = g.nodes.new("GeometryNodeSwitch")
    use.input_type = "BUNDLE"
    use.label = "use rig"
    use.location = (300 + 200 * len(rigs), 0)
    g.links.new(glob.outputs["use rig"], use.inputs["Switch"])
    g.links.new(gi.outputs["Bundle"], use.inputs["False"])
    g.links.new(out, use.inputs["True"])
    o = g.nodes.new("NodeGroupOutput")
    o.location = (550 + 200 * len(rigs), 0)
    g.links.new(use.outputs[0], o.inputs[0])
    return g


def rewire_widgets(rig_parts):
    """WGT arch widgets read their part from the selector now (old preset + (rig) wrapper out)."""
    sel = bpy.data.node_groups["selector"]
    for g in bpy.data.node_groups:
        if not g.name.startswith("WGT"):
            continue
        for n in [n for n in g.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name in rig_parts]:
            s = g.nodes.new("GeometryNodeGroup")
            s.node_tree = sel
            s.location = n.location
            s.inputs["part"].default_value = rig_parts[n.node_tree.name]
            for l in list(n.outputs[0].links):
                g.links.new(s.outputs[0], l.to_socket)
            f = _from(n.inputs[0])
            g.nodes.remove(n)
            if f is not None and f.node.bl_idname == "GeometryNodeGroup" and not f.node.outputs[0].is_linked:
                g.nodes.remove(f.node)


# ---------------------------------------------------------------- controls
def update_controls(V, X, layers, rigs, layer_groups):
    """`controls` shows every part group: GripV / GripX controls point at the new part groups, new
    dualsense controls and rig controls sit beside them."""
    ctl = bpy.data.node_groups["controls"]
    made = {}
    for layer, cname, src in (("GripV", "GripV controls", V), ("GripX", "GripX controls", X)):
        g = bpy.data.node_groups[cname]
        old_to_part = {}
        for part in layers["GripV"]:
            for pre in ("GripV ", "GripX "):
                old_to_part[f"old {pre}{part}"] = part
        for part, f in src.items():
            if f.node.bl_idname == "GeometryNodeGroup":
                old_to_part[f.node.node_tree.name] = part
        for n in list(g.nodes):
            if n.bl_idname != "GeometryNodeGroup":
                continue
            name = n.node_tree.name
            part = old_to_part.get(name)
            if part is None:
                for p in layers["GripV"]:
                    if name.startswith("old ") and name.endswith(" " + p + " parameters") or name == f"old {layer} {p}":
                        part = p
            if part is None:
                if "fill controls" in name:          # fill values live in the part groups now: keep its spot
                    FILL_SPOT[g.name] = (n.parent, tuple(n.location))
                    g.nodes.remove(n)
                continue
            if part in layers[layer]:
                n.node_tree = layers[layer][part]
                n.name = n.label = layers[layer][part].name
                made.setdefault(layer, {})[part] = n
            else:
                g.nodes.remove(n)
        missing = [p for p in layers[layer] if p not in made.get(layer, {})]
        if missing:
            fr = g.nodes.get("more") or g.nodes.new("NodeFrame")
            fr.name = fr.label = "more"
            fr.location = (-440, 2200)
            for i, p in enumerate(missing):
                n = g.nodes.new("GeometryNodeGroup")
                n.node_tree = layers[layer][p]
                n.name = n.label = n.node_tree.name
                n.parent = fr
                n.location = (30, -40 - 40 * i)
                made.setdefault(layer, {})[p] = n
    # dualsense controls: same frames as GripX controls
    gx = bpy.data.node_groups["GripX controls"]
    d = bpy.data.node_groups.get("GripD controls") or bpy.data.node_groups.new("GripD controls", "GeometryNodeTree")
    d.nodes.clear()
    frames = {}
    for part, pg in layers["GripD"].items():
        xn = made.get("GripX", {}).get(part)
        fx = xn.parent if xn is not None else None
        key = fx.name if fx is not None else "more"
        if key not in frames:
            fr = d.nodes.new("NodeFrame")
            fr.label = fx.label if fx is not None else "more"
            fr.location = fx.location if fx is not None else (-440, 2200)
            frames[key] = fr
        n = d.nodes.new("GeometryNodeGroup")
        n.node_tree = pg
        n.name = n.label = pg.name
        n.parent = frames[key]
        n.location = xn.location if xn is not None else (30, -40 - 40 * len(frames))
    r = bpy.data.node_groups.get("rig controls") or bpy.data.node_groups.new("rig controls", "GeometryNodeTree")
    r.nodes.clear()
    for i, rg in enumerate([bpy.data.node_groups["handles"]] + list(rigs.values())):
        n = r.nodes.new("GeometryNodeGroup")
        n.node_tree = rg
        n.name = n.label = rg.name
        n.location = (0, -60 * i)
    # OSUMGP: same frames as GripV controls, only its parts
    gv = bpy.data.node_groups["GripV controls"]
    o = bpy.data.node_groups.get("OSUMGP controls") or bpy.data.node_groups.new("OSUMGP controls", "GeometryNodeTree")
    o.nodes.clear()
    # fill parts (where the old `fill controls` node sat)
    for cname, layer in (("GripV controls", "GripV"), ("GripX controls", "GripX")):
        spot = FILL_SPOT.get(cname)
        if spot is None:
            continue
        g = bpy.data.node_groups[cname]
        i = 0
        for part in layers[layer]:
            n = made.get(layer, {}).get(part)
            if n is not None and n.parent is not None and n.parent.name == "more" and any(w in part for w in FILL_WORDS):
                n.parent = spot[0]
                n.location = (spot[1][0], spot[1][1] - 40 * i)
                i += 1
        more = g.nodes.get("more")
        if more is not None and not [n for n in g.nodes if n.parent == more]:
            g.nodes.remove(more)
    gx = bpy.data.node_groups["GripX controls"]
    # every layer's controls get GripV's layout: the same frames, each part where GripV has it; a part the
    # layer does not change leaves its frame empty, so it shows at a glance what the layer holds
    tidy_grid(gv)
    vspots = {p: n for p, n in made.get("GripV", {}).items()}
    for grp, layer in ((gx, "GripX"), (d, "GripD"), (o, "OSUMGP")):
        same_layout(grp, gv, vspots, layers[layer])
    # the organizer groups (not connected: they only gather the part groups): `<layer> layer controls`
    for layer, grp in (("GripV", gv), ("GripX", gx), ("GripD", d), ("OSUMGP", o)):
        grp.name = f"{layer} layer controls"
        for n in grp.nodes:
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree in layers[layer].values():
                n.hide = True
                n.width = max(n.width, 180)
    # `controls` is `layers`: GripV, GripX, GripD, the board, then the rig, collapsed like before
    row = next(n for n in ctl.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == gv)
    frame = row.parent
    for n in [n for n in ctl.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree in (d, o, r)]:
        ctl.nodes.remove(n)
    rows = [row, next(n for n in ctl.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree == gx)]
    for grp in (d, o, r):
        n = ctl.nodes.new("GeometryNodeGroup")
        n.node_tree = grp
        rows.append(n)
    for i, n in enumerate(rows):
        n.name = n.label = n.node_tree.name
        n.parent = frame
        n.location = (30, -40 - 40 * i)
        n.hide, n.width = row.hide, row.width
    frame.label = "LAYERS"
    ctl.name = "layers"
    c = ctl.nodes.new("NodeComment")
    c.name = "how it works"
    c.text = LAYERS_NOTE
    c.width, c.height = 460, 460
    c.location = (frame.location.x + 300, frame.location.y)


NODE_W, PAD, HEAD, ROW, GAP = 200, 20, 50, 36, 40   # node width, frame margin, label room, row step, gap


def tidy_grid(g):
    """Frames of g in columns (frames that start near the same x), all one width, stacked with even gaps;
    the nodes in each frame collapsed, one width, one row each in their current top-to-bottom order."""
    frames = [n for n in g.nodes if n.bl_idname == "NodeFrame"]
    kids = {f.name: sorted([n for n in g.nodes if n.parent == f], key=lambda n: -n.location_absolute.y)
            for f in frames}
    cols = []
    for f in sorted(frames, key=lambda f: f.location_absolute.x):
        if cols and abs(f.location_absolute.x - cols[-1][0].location_absolute.x) < 150:
            cols[-1].append(f)
        else:
            cols.append([f])
    top = max(f.location_absolute.y for f in frames)
    left = min(f.location_absolute.x for f in frames)
    width = NODE_W + 2 * PAD
    for c, col in enumerate(cols):
        y = top
        for f in sorted(col, key=lambda f: -f.location_absolute.y):
            ks = kids[f.name]
            for i, n in enumerate(ks):
                n.hide, n.width = True, NODE_W
                n.location = (PAD, -HEAD - ROW * i)
            f.shrink = False
            f.location = (left + c * (width + GAP), y)
            f.width, f.height = width, HEAD + ROW * max(len(ks), 1) + PAD / 2
            y -= f.height + GAP


def same_layout(dst, tmpl, spots, parts):
    """dst gets every frame of tmpl (label, place, look, size) and, in them, `parts` at the spots their part has
    in tmpl (spots: part -> node there). The `global` node comes along."""
    dst.nodes.clear()
    frames = {}
    for f in [n for n in tmpl.nodes if n.bl_idname == "NodeFrame"]:
        fr = dst.nodes.new("NodeFrame")
        fr.name, fr.label = f.name, f.label
        for attr in ("location", "label_size", "use_custom_color", "color", "text", "hide"):
            setattr(fr, attr, getattr(f, attr))
        kids = [n for n in tmpl.nodes if n.parent == f]
        fr.shrink = False                      # keeps its size when empty
        fr.width, fr.height = f.width, f.height
        frames[f.name] = fr
    for n in tmpl.nodes:
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == "global":
            c = dst.nodes.new("GeometryNodeGroup")
            c.node_tree = n.node_tree
            c.name = c.label = "global"
            c.location, c.hide, c.width = n.location, n.hide, n.width
    order = list(spots)
    rows = {}
    loose = 0
    for part, pg in sorted(parts.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 1e9):
        t = spots.get(part)
        n = dst.nodes.new("GeometryNodeGroup")
        n.node_tree = pg
        n.name = n.label = pg.name
        n.hide, n.width = True, NODE_W
        if t is not None and t.parent is not None:
            fr = frames[t.parent.name]
            i = rows.get(fr.name, 0)
            rows[fr.name] = i + 1
            n.parent = fr
            n.location = (PAD, -HEAD - ROW * i)       # stacked evenly from the top, in GripV's order
        else:
            n.location = (-440, 2100 - ROW * loose)
            loose += 1


def copy_frames(dst, spots, parts):
    """Part groups `parts` in dst, in the frames and spots their part has in another organizer (part -> node)."""
    frames = {}
    for i, (part, pg) in enumerate(parts.items()):
        t = spots.get(part)
        tf = t.parent if t is not None else None
        key = tf.name if tf is not None else "more"
        if key not in frames:
            fr = dst.nodes.new("NodeFrame")
            fr.label = tf.label if tf is not None else "more"
            fr.location = tf.location if tf is not None else (-440, 2200)
            frames[key] = fr
        n = dst.nodes.new("GeometryNodeGroup")
        n.node_tree = pg
        n.name = n.label = pg.name
        n.parent = frames[key]
        n.location = t.location if t is not None else (30, -40 - 40 * i)
        n.hide, n.width = True, (t.width if t is not None else 180)


LAYERS_NOTE = """Each part's parameters come from layers, top one wins:

  OSUMGP   board = osumgp       (front buttons)
  GripD    variant = GripD
  GripX    variant = GripX or GripD
  GripV    always: holds EVERY value

The `<layer> layer controls` groups here are not connected:
they only gather that layer's part groups to edit them.
A part group ("<layer> <part> parameters") is a plain
Combine Bundle with only the values that layer changes;
marks values sit in their own Combine, joined in.

selector (part name) -> part layers: from each
`<layer> layer`, Get Bundle Item of the part (a layer
whose flag in global outputs is off gives nothing),
one Join Bundle, the most specific layer on top wins.
Then `rig` (use rig).

To change a value only for GripD: add it to the GripD
part group. To stop overriding: delete it there.
New variant: a `variant` menu item + its layer.
"""


FILL_SPOT = {}       # controls group -> (frame, location) its `fill controls` node had
FILL_WORDS = ("indent", "hollow array", "lattice", "cubic", "gyroid", "fill")


STICK_MENUS = (("top shape", "top type", ("circle", "square")),
               ("top curvature", "texture type", ("concave", "convex", "flat")),
               ("texture type", "flat texture type", ("grid", "icosahedron")))


def stick_menus():
    """The stick top menus (top shape, top curvature, texture type) as Menu Switches into the part Combines, so the
    export presets can pick them again: GripV stick L / R, and the GripX stick R `normal` option's curvature."""
    def add(g, cb, menu, key, items, x, y):
        ms = g.nodes.new("GeometryNodeMenuSwitch")
        ms.data_type = "INT"
        ms.enum_items.clear()
        for k, it in enumerate(items):
            ms.enum_items.new(it)
            ms.inputs[it].default_value = k
        if key not in cb.inputs:
            cb.bundle_items.new("INT", key)
        cur = cb.inputs[key].default_value
        ms.inputs[0].default_value = items[cur]
        ms.name = menu
        ms.label = menu if cb.name == g.name else f"{cb.name.split(': ')[-1]}: {menu}"
        ms.location = (x, y)
        g.links.new(ms.outputs[0], cb.inputs[key])
    for side in ("L", "R"):
        g = bpy.data.node_groups[f"GripV stick {side} parameters"]
        cb = g.nodes[g.name]
        for k, (menu, key, items) in enumerate(STICK_MENUS):
            add(g, cb, menu, key, items, cb.location.x - 300, cb.location.y - 200 * k)
    g = bpy.data.node_groups["GripX stick R parameters"]
    cb = g.nodes["GripX stick R parameters: normal"]
    # normal inherits GripV stick R's curvature (convex): give it its own
    if "texture type" not in cb.inputs:
        cb.bundle_items.new("INT", "texture type")
        cb.inputs["texture type"].default_value = 1
    add(g, cb, *STICK_MENUS[1], cb.location.x - 300, cb.location.y)


def stick_holes():
    """The GripX case cuts both stick holes with one subdivision (circle 128 / hexagon 8): one Combine in a small
    `GripX stick holes` group, read by GripX stick L and R, so one export override sets both."""
    g = bpy.data.node_groups.new("GripX stick holes", "GeometryNodeTree")
    g.interface.new_socket("Bundle", in_out="OUTPUT", socket_type="NodeSocketBundle")
    cb = g.nodes.new("NodeCombineBundle")
    cb.name = cb.label = "GripX stick holes"
    cb.bundle_items.new("INT", "stick hole subdivision")
    out = g.nodes.new("NodeGroupOutput")
    out.location = (250, 0)
    g.links.new(cb.outputs[0], out.inputs[0])
    for side in ("L", "R"):
        t = bpy.data.node_groups[f"GripX stick {side} parameters"]
        tgt = t.nodes[t.name].inputs["stick hole subdivision"]
        cb.inputs["stick hole subdivision"].default_value = tgt.default_value
        inst = t.nodes.new("GeometryNodeGroup")
        inst.node_tree = g
        sep = t.nodes.new("NodeSeparateBundle")
        sep.bundle_items.new("INT", "stick hole subdivision")
        inst.location = (tgt.node.location.x - 500, tgt.node.location.y + 250)
        sep.location = (tgt.node.location.x - 250, tgt.node.location.y + 250)
        t.links.new(inst.outputs[0], sep.inputs[0])
        t.links.new(sep.outputs["stick hole subdivision"], tgt)


def main(path, parts):
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    V, X = slot_sources("GripV parameters"), slot_sources("GripX parameters")
    # the old preset groups carry the names the new part groups take ("GripV abxy"): move them aside
    for f in list(V.values()) + list(X.values()):
        n = f.node
        if n.bl_idname == "GeometryNodeGroup" and not n.node_tree.name.startswith("old "):
            n.node_tree.name = "old " + n.node_tree.name
    if not parts:
        parts = list(V)
    by_layer = {l: {} for l in LAYERS}
    for part in parts:
        try:
            for layer, g in build_part(part, V, X).items():
                by_layer[layer][part] = g
        except Exception as e:
            import traceback
            traceback.print_exc()
            print("FAILED", part, e)
    variant_menu()
    stick_menus()
    stick_holes()
    board_layer(by_layer)
    bumper_smd_height(by_layer)
    layer_groups = {l: layer_group(l, by_layer[l]) for l in LAYERS}
    RV, RX = rig_sources("GripV parameters"), rig_sources("GripX parameters")
    rigs, hands = {}, {}
    for part in [p for p in RV if p in by_layer["GripV"]]:
        rigs[part], hands[part] = rig_group(part, [t for t in (RV.get(part), RX.get(part)) if t is not None])
    rebuild_selector(part_layers(layer_groups), rig_group_all(rigs, handles_group(hands)))
    rewire_widgets({t.name: p for p in rigs for t in (RV.get(p), RX.get(p)) if t is not None})
    update_controls(V, X, by_layer, rigs, layer_groups)
    plain_labels(by_layer, layer_groups)
    bpy.ops.wm.save_mainfile(filepath=path)
    print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    main(argv[0], argv[1:])
