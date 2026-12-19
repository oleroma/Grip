"""Turn GripX's presets into override layers on top of GripV.

Before: every GripX preset group ('GripX abxy', 'GripX cover parameters', ...) built a full record
of its slot, mostly copies of GripV's numbers.

After: each GripX preset group ends in
    Join Bundle( 'GripX overrides' (only the keys GripX sets differently), 'base: GripV <slot>' )
so a key GripX does not override comes from GripV. Change it in GripV and GripX follows.
Inside GripX presets that switch on the style, the dualsense branch becomes a layer on the xbox one:
    Join Bundle( 'dualsense overrides' (keys DualSense sets differently from Xbox), xbox record )
GripX constructor inputs that no longer reach the record are hidden, so a GripX constructor shows
only the values it overrides.

A key is "the same" when both sides produce it the same way: equal typed value, or the same
upstream nodes (tolerance sets, global switches, ...). This is checked for every branch of the
switches the record depends on (style, stick menus, part index, ...).

Run inside Blender with Grip.blend open, or: python variant_overrides.py -- Grip.blend
"""
import itertools
import sys

import bpy

SWITCHES = ("GeometryNodeSwitch", "GeometryNodeMenuSwitch", "GeometryNodeIndexSwitch")
TYPES = {"VALUE": "FLOAT"}
GRIPD = ("global", "gripD")


# ---------------------------------------------------------------- signatures
def _val(s):
    v = getattr(s, "default_value", None)
    if v is None:
        return None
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


def sig_in(s, d=0):
    links = [l for l in s.links if not l.is_muted] if s.is_linked else []
    if not links:
        return ("v", _val(s))
    return ("l",) + tuple(sig_out(l.from_socket, d) for l in links)


def sig_out(sock, d=0):
    n = sock.node
    if n.bl_idname == "NodeReroute":
        return sig_in(n.inputs[0], d)
    if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == "global outputs":
        return ("global", sock.name)
    if d > 40:
        return ("deep", n.name)
    return (n.bl_idname, n.node_tree.name if getattr(n, "node_tree", None) else "", sock.identifier, _props(n),
            tuple((i.identifier, sig_in(i, d + 1)) for i in n.inputs if i.enabled))


# ---------------------------------------------------------------- records
def _from(s):
    l = [l for l in s.links if not l.is_muted]
    return l[0].from_socket if l else None


def _gout(t):
    return next(n for n in t.nodes if n.bl_idname == "NodeGroupOutput" and n.is_active_output)


def controls(sock, ctx=(), seen=None):
    """{control signature: list of choices} of every switch a bundle depends on."""
    seen = set() if seen is None else seen
    out = {}
    n = sock.node
    key = (n.as_pointer(), sock.identifier, tuple(c.as_pointer() for c in ctx))
    if key in seen:
        return out
    seen.add(key)
    ups = []
    if n.bl_idname in SWITCHES:
        c = control_of(n, ctx)
        if c is not None:
            out[c[0]] = c[1]
        ups = [i for i in n.inputs[1:]]
    elif n.bl_idname == "GeometryNodeGroup" and n.node_tree:
        go = _gout(n.node_tree)
        s = next(x for x in go.inputs if x.identifier == sock.identifier)
        f = _from(s)
        if f:
            out.update(controls(f, ctx + (n,), seen))
        return out
    elif n.bl_idname == "NodeGroupInput" and ctx:
        outer = next(x for x in ctx[-1].inputs if x.identifier == sock.identifier)
        f = _from(outer)
        return controls(f, ctx[:-1], seen) if f else out
    else:
        ups = [i for i in n.inputs]
    for i in ups:
        if i.type == "BUNDLE" or n.bl_idname in ("NodeReroute", "NodeJoinBundle", "NodeSeparateBundle"):
            for l in i.links:
                if not l.is_muted:
                    out.update(controls(l.from_socket, ctx, seen))
    return out


def control_of(n, ctx):
    """(signature, choices) of a switch's control, or None when it is a constant."""
    s = n.inputs[0]
    f = _from(s)
    if n.bl_idname == "GeometryNodeSwitch":
        choices = [False, True]
    elif n.bl_idname == "GeometryNodeMenuSwitch":
        choices = [e.name for e in n.enum_items]
    else:
        choices = list(range(len(n.index_switch_items)))
    if f is None:
        return None
    if f.node.bl_idname == "NodeGroupInput" and ctx:
        outer = next(x for x in ctx[-1].inputs if x.identifier == f.identifier)
        if not _from(outer):
            return None
        return control_of_outer(outer, ctx[:-1], choices)
    return (sig_out(f), choices)


def control_of_outer(outer, ctx, choices):
    f = _from(outer)
    if f.node.bl_idname == "NodeGroupInput" and ctx:
        o2 = next(x for x in ctx[-1].inputs if x.identifier == f.identifier)
        return control_of_outer(o2, ctx[:-1], choices) if _from(o2) else None
    return (sig_out(f), choices)


def pick(n, ctx, assign):
    s = n.inputs[0]
    c = control_of(n, ctx)
    if c is None:
        v = s.default_value
    else:
        v = assign[c[0]]
    if n.bl_idname == "GeometryNodeSwitch":
        return n.inputs["True" if v else "False"]
    if n.bl_idname == "GeometryNodeMenuSwitch":
        return n.inputs[v]
    return n.inputs[v + 1]


def record(sock, assign, ctx=()):
    """key -> (signature, source socket chain) of the bundle `sock` makes under a choice of switches."""
    n = sock.node
    t = n.bl_idname
    if t == "NodeReroute":
        f = _from(n.inputs[0])
        return record(f, assign, ctx) if f else {}
    if t in SWITCHES:
        f = _from(pick(n, ctx, assign))
        return record(f, assign, ctx) if f else {}
    if t == "NodeJoinBundle":
        rec = {}
        for l in n.inputs[0].links:
            if not l.is_muted:
                for k, v in record(l.from_socket, assign, ctx).items():
                    rec.setdefault(k, v)
        return rec
    if t == "NodeCombineBundle":
        rec = {}
        for i, it in enumerate(n.bundle_items):
            rec[it.name] = (_deep(n.inputs[i], ctx), TYPES.get(it.socket_type, it.socket_type), n, ctx)
        return rec
    if t == "GeometryNodeGroup" and n.node_tree:
        go = _gout(n.node_tree)
        s = next(x for x in go.inputs if x.identifier == sock.identifier)
        f = _from(s)
        return record(f, assign, ctx + (n,)) if f else {}
    if t == "NodeGroupInput" and ctx:
        outer = next(x for x in ctx[-1].inputs if x.identifier == sock.identifier)
        f = _from(outer)
        return record(f, assign, ctx[:-1]) if f else {}
    raise ValueError(f"can't read a record through {n.name} ({t})")


def _deep(s, ctx):
    """signature of a Combine Bundle input, following group inputs out to the instance."""
    f = _from(s)
    if f is None:
        return ("v", _val(s))
    if f.node.bl_idname == "NodeGroupInput" and ctx:
        outer = next(x for x in ctx[-1].inputs if x.identifier == f.identifier)
        return _deep(outer, ctx[:-1])
    if f.node.bl_idname == "NodeReroute":
        return _deep(f.node.inputs[0], ctx)
    return ("l", sig_out(f), tuple(c.node_tree.name for c in ctx))


def assignments(*socks):
    cs = {}
    for s in socks:
        cs.update(controls(s))
    keys = list(cs)
    for combo in itertools.product(*(cs[k] for k in keys)):
        yield dict(zip(keys, combo))


def differing(x_sock, v_sock):
    """keys (with type) where record x differs from record v in any choice of switches."""
    keys, gained = {}, set()
    for a in assignments(x_sock, v_sock):
        rx, rv = record(x_sock, a), record(v_sock, a)
        for k, (sig, typ, *_ ) in rx.items():
            if k not in rv or rv[k][0] != sig:
                keys.setdefault(k, typ)
        gained |= set(rv) - set(rx)
    return keys, gained


# ---------------------------------------------------------------- building
def filtered(g, src, keys, label, loc):
    """Separate the `keys` of bundle `src` and pack them again: a bundle with only those keys."""
    sb = g.nodes.new("NodeSeparateBundle")
    cb = g.nodes.new("NodeCombineBundle")
    sb.label = cb.label = label
    sb.location = (loc[0], loc[1])
    cb.location = (loc[0] + 220, loc[1])
    for k, typ in keys.items():
        sb.bundle_items.new(typ, k)
        cb.bundle_items.new(typ, k)
    g.links.new(src, sb.inputs[0])
    for i in range(len(keys)):
        g.links.new(sb.outputs[i], cb.inputs[i])
    return cb.outputs[0]


def layer(g, base, over, label, loc):
    """Join: `over` wins over `base` (the link made last comes first, and the first link wins)."""
    j = g.nodes.new("NodeJoinBundle")
    j.label = label
    j.location = loc
    g.links.new(base, j.inputs[0])
    g.links.new(over, j.inputs[0])
    return j.outputs[0]


def style_layers(g, log, ds_live):
    """In a GripX preset, make the dualsense branch of each style Switch override the xbox branch."""
    for n in [n for n in g.nodes if n.bl_idname == "GeometryNodeSwitch" and n.input_type == "BUNDLE"]:
        f = _from(n.inputs[0])
        if f is None or sig_out(f) != GRIPD:
            continue
        xb, ds = _from(n.inputs["False"]), _from(n.inputs["True"])
        if xb is None or ds is None:
            continue
        keys, _ = differing(ds, xb)
        over = filtered(g, ds, keys, "dualsense overrides", (n.location.x - 500, n.location.y - 300))
        g.links.new(layer(g, xb, over, "dualsense on xbox", (n.location.x - 60, n.location.y - 300)), n.inputs["True"])
        log.append(f"  {g.name}: dualsense overrides {len(keys)} keys of xbox")
        for name in upstream(ds.node):
            ds_live.setdefault(name, set()).update(keys)


def migrate(gx, gv, log):
    go = _gout(gx)
    out = go.inputs[0]
    src = _from(out)
    ds_live = {}
    style_layers(gx, log, ds_live)
    src = _from(out)
    # base instance first, so its record can be compared inside this tree
    base = gx.nodes.new("GeometryNodeGroup")
    base.node_tree = gv
    base.name = base.label = f"base: {gv.name}"
    base.location = (go.location.x - 700, go.location.y + 300)
    gi = next((n for n in gx.nodes if n.bl_idname == "NodeGroupInput"), None)
    for s in base.inputs:
        if gi is not None and s.name in gi.outputs:
            gx.links.new(gi.outputs[s.name], s)
    keys, gained = differing(src, base.outputs[0])
    over = filtered(gx, src, keys, "GripX overrides", (go.location.x - 700, go.location.y))
    gx.links.new(layer(gx, base.outputs[0], over, "GripX on GripV", (go.location.x - 200, go.location.y)), out)
    log.append(f"{gx.name}: {len(keys)} overrides on {gv.name}" + (f"; gains from GripV {sorted(gained)}" if gained else ""))
    hide_inherited(gx, set(keys), ds_live)
    return keys


def upstream(node):
    """Names of the nodes that feed `node`, itself included."""
    seen, todo = set(), [node]
    while todo:
        n = todo.pop()
        if n.name in seen:
            continue
        seen.add(n.name)
        todo += [l.from_node for i in n.inputs for l in i.links]
    return seen


def direct_keys(n):
    """constructor instance -> {input identifier: [bundle keys it is packed under]}, or None if not a constructor."""
    t = n.node_tree
    go = _gout(t)
    f = _from(go.inputs[0]) if go.inputs else None
    if f is None or f.node.bl_idname != "NodeCombineBundle":
        return None
    cb, out = f.node, {}
    for i, it in enumerate(cb.bundle_items):
        g = _from(cb.inputs[i])
        if g is not None and g.node.bl_idname == "NodeGroupInput":
            out.setdefault(g.identifier, []).append(it.name)
    return out


def hide_inherited(g, gripx_keys, ds_live):
    """Hide constructor inputs whose keys no longer reach the record: GripX ones come from GripV, and
    dualsense ones from the xbox constructor."""
    for n in g.nodes:
        if n.bl_idname != "GeometryNodeGroup" or not n.node_tree or n.name.startswith("base: "):
            continue
        m = direct_keys(n)
        if not m:
            continue
        live = ds_live.get(n.name, gripx_keys)
        for s in n.inputs:
            if not s.is_linked and s.identifier in m and not set(m[s.identifier]) & live:
                s.hide = True


def pairs():
    """(GripX preset group, GripV preset group) for every slot, rig wrappers and indent switch unpacked."""
    def slots(name):
        g = bpy.data.node_groups[name]
        return {s.name: _from(s).node for s in g.nodes["parts bundle"].inputs if _from(s)}

    def unwrap(n):
        if n.bl_idname == "GeometryNodeGroup" and n.node_tree.name.endswith("(rig)"):
            return [_from(n.inputs[0]).node.node_tree]
        if n.bl_idname == "GeometryNodeIndexSwitch":
            return [_from(i).node.node_tree if _from(i) else None for i in n.inputs[1:]]
        return [n.node_tree]
    v, x = slots("GripV parameters"), slots("GripX parameters")
    for k in x:
        for gx, gv in zip(unwrap(x[k]), unwrap(v[k])):
            if gx and gv and gx != gv:
                yield k, gx, gv


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    log = []
    for slot, gx, gv in pairs():
        migrate(gx, gv, log)
    print("\n".join(log))
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
