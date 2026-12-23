"""Parameter layers in Grip.blend: make a new layer from any layer, purge the values a layer repeats, delete one.

How Grip.blend holds layers (built by Grip's scripts/parameters/variant_layers.py):
- `<layer> <part> parameters`: a part group. Plain Combine Bundles with only the values that layer sets (marks
  values in their own `... marks` Combine, joined in).
- `<layer> layer`: part name in, that part's bundle out. A top Combine named after the layer gathers the part
  groups; a Switch passes it only while the layer's flag (a `global outputs` output) is on. The root layer
  (GripV) has no flag: it is always on and holds every value.
- `part layers`: one Join Bundle of every `<layer> layer`. The first link (shown on top) wins.
- `global parameters`: the `variant` Menu Switch. Each layer flag is a Combine Bundle item fed from the menu's
  item outputs (or, for a board layer such as OSUMGP, from the `board` menu). `global outputs` passes them on.
- `<layer> layer controls`: unconnected organizer groups with GripV's frames, gathered in the group `layers`.

Everything is found by name. Each function returns a short problem text (or None) instead of raising, so the
operators can report it.
"""
import itertools

import bpy

GP = "global parameters"
GO = "global outputs"
PART_LAYERS = "part layers"
LAYERS_GROUP = "layers"
TEMPLATE = "GripV layer controls"
VARIANT = "variant"
NODE_W, PAD, HEAD, ROW = 200, 20, 50, 36

BOOL_OPS = {
    "AND": lambda a, b: a and b, "OR": lambda a, b: a or b, "NOT": lambda a, b: not a,
    "NAND": lambda a, b: not (a and b), "NOR": lambda a, b: not (a or b), "XNOR": lambda a, b: a == b,
    "XOR": lambda a, b: a != b, "IMPLY": lambda a, b: (not a) or b, "NIMPLY": lambda a, b: a and not b,
}


# ------------------------------------------------------------------------------------------------ reading

def groups():
    return bpy.data.node_groups


def _combine(tree):
    return next((n for n in tree.nodes if n.bl_idname == "NodeCombineBundle"), None)


def _separate(tree):
    return next((n for n in tree.nodes if n.bl_idname == "NodeSeparateBundle"), None)


def _output(tree):
    return next((n for n in tree.nodes if n.bl_idname == "NodeGroupOutput"), None)


def _from(socket):
    return socket.links[0].from_socket if socket.is_linked and socket.links else None


def join_node():
    pl = groups().get(PART_LAYERS)
    return next((n for n in pl.nodes if n.bl_idname == "NodeJoinBundle"), None) if pl else None


def is_layer_file():
    return all(groups().get(n) for n in (GP, GO, PART_LAYERS)) and join_node() is not None and variant_switch()


def stack():
    """Layer names, top (wins) first, as `part layers` joins them."""
    j = join_node()
    if j is None:
        return []
    out = []
    for link in j.inputs[0].links:
        tree = getattr(link.from_node, "node_tree", None)
        if tree is not None and tree.name.endswith(" layer"):
            out.append(tree.name[:-len(" layer")])
    return out


def layer_tree(layer):
    return groups().get(f"{layer} layer")


def layer_top(layer):
    """The Combine named after the layer, inside `<layer> layer`."""
    tree = layer_tree(layer)
    if tree is None:
        return None
    return next((n for n in tree.nodes if n.bl_idname == "NodeCombineBundle" and n.name == layer), None) \
        or _combine(tree)


def layer_parts(layer):
    """{part name: part group} of a layer, in its Combine's order."""
    top = layer_top(layer)
    if top is None:
        return {}
    parts = {}
    for item, socket in zip(top.bundle_items, top.inputs):
        node = socket.links[0].from_node if socket.is_linked else None
        tree = getattr(node, "node_tree", None)
        if tree is not None:
            parts[item.name] = tree
    return parts


def layer_flag(layer):
    """The `global outputs` output that switches the layer on, or None for the root layer (always on)."""
    tree = layer_tree(layer)
    if tree is None:
        return None
    for n in tree.nodes:
        if n.bl_idname == "GeometryNodeSwitch" and n.inputs[0].is_linked:
            src = _from(n.inputs[0])
            if getattr(src.node, "node_tree", None) is not None and src.node.node_tree.name == GO:
                return src.name
    return None


def variant_switch():
    gp = groups().get(GP)
    return gp.nodes.get(VARIANT) if gp is not None else None


def variant_items():
    ms = variant_switch()
    return [e.name for e in ms.enum_items] if ms is not None else []


def _flag_expr(socket, item, depth=0):
    """True/False: is this Boolean socket on when the variant menu is `item`; None when it doesn't come from the
    variant menu alone (a board flag, a constant...)."""
    src = _from(socket)
    if src is None or depth > 16:
        return None
    node = src.node
    if node == variant_switch():
        return src.name == item if src.name in variant_items() else None
    if node.bl_idname == "FunctionNodeBooleanMath":
        ins = [i for i in node.inputs if i.enabled]
        vals = []
        for i in ins[:2]:
            v = _flag_expr(i, item, depth + 1) if i.is_linked else bool(i.default_value)
            if v is None:
                return None
            vals.append(v)
        while len(vals) < 2:
            vals.append(False)
        return BOOL_OPS[node.operation](*vals)
    if node.bl_idname == "NodeReroute":
        return _flag_expr(node.inputs[0], item, depth + 1)
    return None


def _flag_menu(node):
    """(name, item) of a Menu Switch in global parameters: the group input that picks its item (None when the menu
    isn't linked), and the item picked on the node itself."""
    feed = _from(node.inputs[0])
    if feed is not None and feed.node.bl_idname == "NodeGroupInput":
        return feed.name, None
    if node == variant_switch():
        return VARIANT, None
    return None, getattr(node.inputs[0], "default_value", None) if feed is None else None


def flag_state(socket, pick, depth=0):
    """Is a Boolean flag input in global parameters on when each menu is at `pick(menu name)`: follows Boolean Math
    and Menu Switches. None when it can't tell."""
    if socket is None or depth > 16:
        return None
    src = _from(socket)
    if src is None:
        return bool(getattr(socket, "default_value", False))
    node = src.node
    if node.bl_idname == "GeometryNodeMenuSwitch":
        name, item = _flag_menu(node)
        item = pick(name) if name is not None else item
        return None if item is None else src.name == item
    if node.bl_idname == "FunctionNodeBooleanMath":
        vals = [flag_state(i, pick, depth + 1) for i in [i for i in node.inputs if i.enabled][:2]]
        if any(v is None for v in vals):
            return None
        while len(vals) < 2:
            vals.append(False)
        return BOOL_OPS[node.operation](*vals)
    if node.bl_idname == "NodeReroute":
        return flag_state(node.inputs[0], pick, depth + 1)
    return None


def _flag_menus(socket, menus, depth=0):
    """Adds {menu name: its items} of every menu a flag input depends on to `menus`."""
    src = _from(socket) if socket is not None and depth <= 16 else None
    if src is None:
        return
    if src.node.bl_idname == "GeometryNodeMenuSwitch":
        name, _item = _flag_menu(src.node)
        if name is not None:
            menus[name] = [e.name for e in src.node.enum_items]
    elif src.node.bl_idname in ("FunctionNodeBooleanMath", "NodeReroute"):
        for i in src.node.inputs:
            _flag_menus(i, menus, depth + 1)


def layers_under(layer):
    """The layers on under `layer`, top first, for every variant and board it is on with (each different list
    once). A flag that can't be read counts both as on and as off."""
    cb = _combine(groups()[GP])
    order = stack()
    flags = {l: layer_flag(l) for l in order}
    menus = {}
    for flag in flags.values():
        if flag is not None:
            _flag_menus(cb.inputs.get(flag), menus)
    found = []
    for combo in itertools.product(*menus.values()):
        pick = dict(zip(menus, combo)).get
        on = [(True,) if flag is None else (s,) if (s := flag_state(cb.inputs.get(flag), pick)) is not None
              else (True, False) for flag in flags.values()]
        for states in itertools.product(*on):
            active = [l for l, state in zip(order, states) if state]
            if layer in active:
                under = active[active.index(layer) + 1:]
                if under not in found:
                    found.append(under)
    return found


def flag_table():
    """{flag: set of variant items it is on for} for every layer flag that only the variant menu drives."""
    cb = _combine(groups()[GP])
    table = {}
    for item, socket in zip(cb.bundle_items, cb.inputs):
        if not item.name.endswith(" layer"):
            continue
        on = set()
        for v in variant_items():
            r = _flag_expr(socket, v)
            if r is None:
                on = None
                break
            if r:
                on.add(v)
        if on is not None:
            table[item.name] = on
    return table


def kind(layer):
    """'root' (no flag), 'variant' (flag from the variant menu) or 'other' (board and the like)."""
    flag = layer_flag(layer)
    if flag is None:
        return "root"
    return "variant" if flag in flag_table() else "other"


def active_layers(variant, board_on=None):
    """Layers on for a variant, top first. Flags not driven by the variant menu count as on when board_on says
    so (a set of flag names), else off."""
    table = flag_table()
    out = []
    for layer in stack():
        flag = layer_flag(layer)
        if flag is None or variant in table.get(flag, ()) or (flag not in table and board_on and flag in board_on):
            out.append(layer)
    return out


# ------------------------------------------------------------------------------------------------ values

def _same_socket_value(a, b):
    va, vb = getattr(a, "default_value", None), getattr(b, "default_value", None)
    if isinstance(va, float) or isinstance(vb, float):
        try:
            return abs(float(va) - float(vb)) < 1e-6
        except (TypeError, ValueError):
            return False
    if hasattr(va, "__len__") and not isinstance(va, str) and hasattr(vb, "__len__"):
        try:
            return len(va) == len(vb) and all(abs(float(x) - float(y)) < 1e-6 for x, y in zip(va, vb))
        except (TypeError, ValueError):
            return list(va) == list(vb)
    return va == vb


def same_input(a, b, depth=0):
    """Two input sockets give the same value: same default, or linked from equal nodes (same group, same
    unlinked inputs) through the same output name."""
    if a.is_linked != b.is_linked:
        return False
    if not a.is_linked:
        return _same_socket_value(a, b)
    if depth > 6:
        return False
    fa, fb = _from(a), _from(b)
    na, nb = fa.node, fb.node
    if fa.name != fb.name or na.bl_idname != nb.bl_idname:
        return False
    if na.bl_idname in ("NodeGroupInput",):
        return True
    if getattr(na, "node_tree", None) != getattr(nb, "node_tree", None):
        return False
    for attr in ("operation", "data_type", "input_type", "value", "boolean", "integer", "string"):
        if getattr(na, attr, None) != getattr(nb, attr, None):
            return False
    for attr in ("vector", "color"):
        va, vb = getattr(na, attr, None), getattr(nb, attr, None)
        if (va is None) != (vb is None) or (va is not None and list(va) != list(vb)):
            return False
    if na.bl_idname == "ShaderNodeValue" and not _same_socket_value(fa, fb):      # its value is on its output
        return False
    ia, ib = [i for i in na.inputs if i.enabled], [i for i in nb.inputs if i.enabled]
    return len(ia) == len(ib) and all(same_input(x, y, depth + 1) for x, y in zip(ia, ib))


def combines(tree):
    return [n for n in tree.nodes if n.bl_idname == "NodeCombineBundle"]


def _suffix(node, tree):
    """'GripX stick L parameters: Xbox cap' -> ': Xbox cap'; the main Combine -> ''; marks -> ' marks'."""
    return node.name[len(tree.name):] if node.name.startswith(tree.name) else node.name


def items(node):
    """[(item name, input socket)] of a Combine Bundle."""
    return [(it.name, s) for it, s in zip(node.bundle_items, node.inputs)]


def giving(tree):
    """The Combines whose values a part group gives now, the one that wins first: only the Combine a preset menu
    picks. None stands for a source that can't be read (a linked menu, a nested group)."""
    def walk(socket, depth=0):
        out = []
        for link in socket.links if depth <= 16 else ():
            node = link.from_node
            if node.bl_idname == "NodeCombineBundle":
                out.append(node)
            elif node.bl_idname in ("NodeReroute", "NodeJoinBundle"):
                out += walk(node.inputs[0], depth + 1)
            elif node.bl_idname == "GeometryNodeMenuSwitch" and not node.inputs[0].is_linked:
                picked = node.inputs.get(node.inputs[0].default_value)
                out += walk(picked, depth + 1) if picked is not None else []
            else:
                out.append(None)
        return out
    out = _output(tree)
    return walk(out.inputs[0]) if out is not None else []


UNREADABLE = object()


def given_value(tree, key, without=()):
    """The input that gives `key` now in a part group, as if the Combines named in `without` didn't have it. None
    when nothing gives it, UNREADABLE when that can't be told."""
    for node in giving(tree):
        if node is None:
            return UNREADABLE
        if node.name not in without:
            socket = next((s for name, s in items(node) if name == key), None)
            if socket is not None:
                return socket
    return None


def base_value(part, key, suffix, chain):
    """The input that gives `key` of `part` in the first layer of `chain` ([{part: part group}]) that has it: the
    Combine with the same suffix (the same preset), else the value the layer gives now. None when there is none."""
    for parts in chain:
        tree = parts.get(part)
        if tree is None:
            continue
        for n in [n for n in combines(tree) if _suffix(n, tree) == suffix] + [n for n in giving(tree) if n]:
            for name, socket in items(n):
                if name == key:
                    return socket
    return None


def keeps_value(tree, part, key, without, unders):
    """Does `part` still get the value it gets now when the Combines named in `without` lose `key`, over every
    list of layers in `unders`?"""
    now = given_value(tree, key)
    if now is None:                       # only in presets that aren't picked
        return True
    own = given_value(tree, key, without)
    if now is UNREADABLE or own is UNREADABLE:
        return False
    if own is not None:
        return same_input(now, own)
    for under in unders:
        below = next((v for v in (given_value(parts[part], key) for parts in under if part in parts)
                      if v is not None), None)
        if below is None or below is UNREADABLE or not same_input(now, below):
            return False
    return True


# ------------------------------------------------------------------------------------------------ writing helpers

def rename_inside(tree, old, new):
    for n in tree.nodes:
        for attr in ("name", "label"):
            v = getattr(n, attr)
            if v == old or v.startswith(old + " ") or v.startswith(old + ":"):
                setattr(n, attr, new + v[len(old):])


def link_join(order):
    """Relinks `part layers`' Join so `order` (top first) is how it joins: the link made last comes first."""
    pl = groups()[PART_LAYERS]
    j = join_node()
    nodes = {}
    for link in list(j.inputs[0].links):
        tree = getattr(link.from_node, "node_tree", None)
        if tree is not None:
            nodes[tree.name[:-len(" layer")]] = link.from_node
        pl.links.remove(link)
    for layer in reversed(order):
        if layer in nodes:
            pl.links.new(nodes[layer].outputs[0], j.inputs[0])


def set_flag_items(table):
    """Rebuilds each variant-driven flag in `table` ({flag: items}) as an OR of the variant menu's items."""
    gp = groups()[GP]
    cb = _combine(gp)
    ms = variant_switch()
    for flag, on in table.items():
        socket = cb.inputs.get(flag)
        if socket is None:
            continue
        old = socket.links[0].from_node if socket.is_linked else None
        for link in list(socket.links):
            gp.links.remove(link)
        _drop_dead(gp, old)
        on = [v for v in variant_items() if v in on]
        if not on:
            continue
        out = ms.outputs[on[0]]
        x, y = ms.location.x + 250, ms.location.y - 120 * list(cb.inputs).index(socket) / 8
        for v in on[1:]:
            orr = gp.nodes.new("FunctionNodeBooleanMath")
            orr.operation = "OR"
            orr.parent = ms.parent
            orr.location = (x, y)
            x += 160
            gp.links.new(out, orr.inputs[0])
            gp.links.new(ms.outputs[v], orr.inputs[1])
            out = orr.outputs[0]
        if out.node != ms:
            out.node.label = f"{flag} = " + " or ".join(on)
        gp.links.new(out, socket)


def _drop_dead(tree, node, depth=0):
    """Removes Boolean Math nodes left feeding nothing (the old flag expression)."""
    if node is None or depth > 16 or node.bl_idname != "FunctionNodeBooleanMath":
        return
    if any(s.is_linked for s in node.outputs):
        return
    feeds = [l.from_node for s in node.inputs for l in s.links]
    tree.nodes.remove(node)
    for f in feeds:
        _drop_dead(tree, f, depth + 1)


def alias_item(name, based_on):
    """Every reader of the variant menu's `based_on` output (inside global parameters) also gets `name`: an OR
    of the two, so whatever global parameters decides for `based_on` it decides for `name` too."""
    gp = groups()[GP]
    ms = variant_switch()
    src, new = ms.outputs[based_on], ms.outputs[name]
    for link in list(src.links):
        to = link.to_socket
        gp.links.remove(link)
        orr = gp.nodes.new("FunctionNodeBooleanMath")
        orr.operation = "OR"
        orr.label = f"{based_on} or {name}"
        orr.parent = ms.parent
        orr.location = (ms.location.x + 200, ms.location.y + 60)
        gp.links.new(src, orr.inputs[0])
        gp.links.new(new, orr.inputs[1])
        gp.links.new(orr.outputs[0], to)


def unalias_item(name):
    """Undoes alias_item: each `X or name` OR node is bypassed (X goes straight to its readers)."""
    gp = groups()[GP]
    ms = variant_switch()
    out = ms.outputs.get(name)
    if out is None:
        return
    for link in list(out.links):
        node = link.to_node
        if node.bl_idname != "FunctionNodeBooleanMath" or node.operation != "OR":
            continue
        other = next((s for s in node.inputs[:2] if s != link.to_socket), None)
        keep = _from(other) if other is not None else None
        readers = [l.to_socket for l in node.outputs[0].links]
        gp.nodes.remove(node)
        if keep is not None:
            for to in readers:
                gp.links.new(keep, to)


def add_flag(flag):
    gp, go = groups()[GP], groups()[GO]
    cb, sep = _combine(gp), _separate(go)
    for node in (cb, sep):
        if flag not in [i.name for i in node.bundle_items]:
            node.bundle_items.new("BOOLEAN", flag)
    if flag not in [i.name for i in go.interface.items_tree if getattr(i, "in_out", "") == "OUTPUT"]:
        go.interface.new_socket(flag, in_out="OUTPUT", socket_type="NodeSocketBool")
    go.links.new(sep.outputs[flag], _output(go).inputs[flag])


def remove_flag(flag):
    gp, go = groups()[GP], groups()[GO]
    cb, sep = _combine(gp), _separate(go)
    socket = cb.inputs.get(flag)
    old = socket.links[0].from_node if socket is not None and socket.is_linked else None
    for node in (cb, sep):
        for i, it in enumerate(node.bundle_items):
            if it.name == flag:
                node.bundle_items.remove(it)
                break
    _drop_dead(gp, old)
    item = next((i for i in go.interface.items_tree if getattr(i, "in_out", "") == "OUTPUT" and i.name == flag), None)
    if item is not None:
        go.interface.remove(item)


def flag_readers(flag, skip=()):
    """Groups other than `skip` that read the global outputs `flag`."""
    out = []
    for t in groups():
        if t.name in skip:
            continue
        for n in t.nodes:
            if getattr(n, "node_tree", None) is not None and n.node_tree.name == GO:
                s = n.outputs.get(flag)
                if s is not None and s.is_linked:
                    out.append(t.name)
                    break
    return out


def build_layer_group(layer, parts, flag):
    """`<layer> layer`: the part groups in one Combine, the part picked by name, passed while `flag` is on."""
    g = groups().new(f"{layer} layer", "GeometryNodeTree")
    g.interface.new_socket("Bundle", in_out="OUTPUT", socket_type="NodeSocketBundle")
    g.interface.new_socket("part", in_out="INPUT", socket_type="NodeSocketString")
    needs_index = any("part index" in [s.name for s in pg.interface.items_tree if getattr(s, "in_out", "") == "INPUT"]
                      for pg in parts.values())
    if needs_index:
        g.interface.new_socket("part index", in_out="INPUT", socket_type="NodeSocketInt")
    gi = g.nodes.new("NodeGroupInput")
    gi.location = (-600, 300)
    top = g.nodes.new("NodeCombineBundle")
    top.name = layer                       # no label: a copied layer needs no renaming inside
    top.bundle_items.clear()
    for i, (part, pg) in enumerate(parts.items()):
        n = g.nodes.new("GeometryNodeGroup")
        n.node_tree = pg
        n.location = (-300, -150 * i)
        top.bundle_items.new("BUNDLE", part)
        g.links.new(n.outputs[0], top.inputs[part])
        if "part index" in n.inputs:
            g.links.new(gi.outputs["part index"], n.inputs["part index"])
    get = g.nodes.new("NodeGetBundleItem")
    get.socket_type = "BUNDLE"
    get.label = "this part"
    get.location = (250, 0)
    g.links.new(top.outputs[0], get.inputs["Bundle"])
    g.links.new(gi.outputs["part"], get.inputs["Path"])
    glob = g.nodes.new("GeometryNodeGroup")
    glob.node_tree = groups()[GO]
    glob.location = (250, 250)
    sw = g.nodes.new("GeometryNodeSwitch")
    sw.input_type = "BUNDLE"
    sw.label = f"{layer} on"
    sw.location = (500, 0)
    g.links.new(glob.outputs[flag], sw.inputs["Switch"])
    g.links.new(get.outputs["Item"], sw.inputs["True"])
    o = g.nodes.new("NodeGroupOutput")
    o.location = (750, 0)
    g.links.new(sw.outputs[0], o.inputs[0])
    return g


def part_spots():
    """{part: node} of the template layer controls (GripV), to place parts the same way in every layer."""
    tmpl = groups().get(TEMPLATE)
    spots = {}
    if tmpl is None:
        return spots
    for n in tmpl.nodes:
        tree = getattr(n, "node_tree", None)
        if tree is not None and tree.name.startswith("GripV ") and tree.name.endswith(" parameters"):
            spots[tree.name[len("GripV "):-len(" parameters")]] = n
    return spots


def build_controls(layer, parts):
    """`<layer> layer controls`: GripV's frames, each part where GripV has it, stacked evenly; empty frames
    where the layer has no part."""
    tmpl = groups().get(TEMPLATE)
    dst = groups().get(f"{layer} layer controls") or groups().new(f"{layer} layer controls", "GeometryNodeTree")
    dst.nodes.clear()
    frames = {}
    if tmpl is not None:
        for f in [n for n in tmpl.nodes if n.bl_idname == "NodeFrame"]:
            fr = dst.nodes.new("NodeFrame")
            fr.name, fr.label = f.name, f.label
            for attr in ("location", "label_size", "use_custom_color", "color", "text", "hide"):
                setattr(fr, attr, getattr(f, attr))
            fr.shrink = False
            fr.width, fr.height = f.width, f.height
            frames[f.name] = fr
        for n in tmpl.nodes:
            if getattr(n, "node_tree", None) is not None and n.node_tree.name == "global":
                c = dst.nodes.new("GeometryNodeGroup")
                c.node_tree = n.node_tree
                c.name = c.label = "global"
                c.location, c.hide, c.width = n.location, n.hide, n.width
    spots = part_spots()
    order = list(spots)
    rows, loose = {}, 0
    for part, pg in sorted(parts.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 1e9):
        t = spots.get(part)
        n = dst.nodes.new("GeometryNodeGroup")
        n.node_tree = pg
        n.name = pg.name                  # no label: the node shows its group
        n.hide, n.width = True, NODE_W
        if t is not None and t.parent is not None and t.parent.name in frames:
            fr = frames[t.parent.name]
            i = rows.get(fr.name, 0)
            rows[fr.name] = i + 1
            n.parent = fr
            n.location = (PAD, -HEAD - ROW * i)
        else:
            n.location = (-440, 2100 - ROW * loose)
            loose += 1
    return dst


def controls_rows():
    """The `layers` group's rows (group nodes in the LAYERS frame), top first."""
    g = groups().get(LAYERS_GROUP)
    if g is None:
        return None, []
    rows = [n for n in g.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree is not None
            and n.node_tree.name != "global" and n.parent is not None]
    return g, sorted(rows, key=lambda n: -n.location.y)


def relayout_rows(rows):
    for i, n in enumerate(rows):
        n.location = (30, -40 - 40 * i)


def add_controls_row(controls):
    g, rows = controls_rows()
    if g is None:
        return
    ref = rows[0]
    n = g.nodes.new("GeometryNodeGroup")
    n.node_tree = controls
    n.name = controls.name            # no label: the node shows its group
    n.parent = ref.parent
    n.hide, n.width = ref.hide, ref.width
    rig = [r for r in rows if not r.node_tree.name.endswith(" layer controls")]
    lay = [r for r in rows if r.node_tree.name.endswith(" layer controls")]
    relayout_rows(lay + [n] + rig)


def remove_part_from_layer(layer, part):
    tree = layer_tree(layer)
    top = layer_top(layer)
    pg = layer_parts(layer).get(part)
    for item, socket in zip(list(top.bundle_items), list(top.inputs)):
        if item.name == part:
            node = socket.links[0].from_node if socket.is_linked else None
            top.bundle_items.remove(item)
            if node is not None:
                tree.nodes.remove(node)
            break
    ctl = groups().get(f"{layer} layer controls")
    if ctl is not None and pg is not None:
        for n in [n for n in ctl.nodes if getattr(n, "node_tree", None) == pg]:
            ctl.nodes.remove(n)
    if pg is not None and pg.users == 0:
        groups().remove(pg)


# ------------------------------------------------------------------------------------------------ operations

def check_name(name):
    if not name or not name.strip():
        return "give the new layer a name"
    if name != name.strip() or "/" in name:
        return "no spaces around the name and no '/'"
    if layer_tree(name) is not None or name in variant_items():
        return f"{name} exists already"
    if any(t.name.startswith(name + " ") and t.name.endswith(" parameters") for t in groups()):
        return f"part groups named '{name} ...' exist already"
    return None


def new_layer(source, name, based_on):
    """A new layer `name`: single-user copies of every part group of `source`, renamed `<name> <part> parameters`,
    its `<name> layer` group with the flag `<name> layer`, a `variant` menu item `name` that gives the same
    `variant index` as `based_on` and turns on the layers `based_on` turns on plus the new one, the new layer on
    top of the variant layers in `part layers`, and `<name> layer controls` in `layers`.
    Returns (problem, report)."""
    if not is_layer_file():
        return "this file has no parameter layers", None
    if source not in stack():
        return f"no layer {source}", None
    if based_on not in variant_items():
        return f"no variant {based_on}", None
    problem = check_name(name)
    if problem:
        return problem, None
    table = flag_table()
    parts = {}
    for part, pg in layer_parts(source).items():
        g = pg.copy()
        g.name = f"{name} {part} parameters"
        rename_inside(g, f"{source} {part} parameters", f"{name} {part} parameters")
        parts[part] = g
    flag = f"{name} layer"
    add_flag(flag)
    ms = variant_switch()
    ms.enum_items.new(name)
    try:
        ms.inputs[name].default_value = ms.inputs[based_on].default_value
    except (KeyError, TypeError, AttributeError):
        pass
    alias_item(name, based_on)
    for f, on in table.items():
        if based_on in on:
            on.add(name)
    table[flag] = {name}
    set_flag_items(table)
    lt = build_layer_group(name, parts, flag)
    pl = groups()[PART_LAYERS]
    gi = next(n for n in pl.nodes if n.bl_idname == "NodeGroupInput")
    node = pl.nodes.new("GeometryNodeGroup")
    node.node_tree = lt
    node.warning_propagation = "ERRORS"   # a part the layer doesn't change is missing there: no warning for that
    old = stack()
    above = [l for l in old if kind(l) == "other"]
    node.location = (-250, 200 + 180 * (len(old) - len(above)))
    for s in node.inputs:
        if s.name in gi.outputs:
            pl.links.new(gi.outputs[s.name], s)
    pl.links.new(node.outputs[0], join_node().inputs[0])
    order = above + [name] + [l for l in old if l not in above]
    link_join(order)
    controls = build_controls(name, parts)
    add_controls_row(controls)
    readers = [t.name for t in groups() if any(
        getattr(n, "node_tree", None) is not None and n.node_tree.name == GO and n.outputs.get("variant index")
        and n.outputs["variant index"].is_linked for n in t.nodes)]
    report = (f"{name}: {len(parts)} part groups from {source}, on top of {based_on}'s layers; "
              f"variant index = {based_on}'s")
    if readers:
        report += f" ({len(readers)} groups switch on variant index, they treat {name} as {based_on})"
    return None, report


def purge_problem(layer, base):
    """Why `layer` can't be purged against `base`, or None."""
    if not is_layer_file():
        return "this file has no parameter layers"
    order = stack()
    if layer not in order or base not in order:
        return "pick two layers"
    if layer == base:
        return "pick another layer to compare with"
    if kind(layer) == "root":
        return f"{layer} is the root layer: it holds every value"
    if order.index(base) < order.index(layer):
        return f"{base} is above {layer}: compare with a layer under it"
    return None


def purge(layer, base, drop_empty=True):
    """Removes from `layer`'s part groups every value that equals what `base` gives (`base`, then the layers
    under it, as `part layers` stacks them), as long as every variant and board the layer is on with still gets
    the same value without it. Returns (problem, report)."""
    problem = purge_problem(layer, base)
    if problem:
        return problem, None
    order = stack()
    parts = {l: layer_parts(l) for l in order}
    chain = [parts[l] for l in order[order.index(base):] if kind(l) != "other" or l == base]
    unders = [[parts[l] for l in under] for under in layers_under(layer)]
    removed, needed, emptied = 0, 0, []
    for part, tree in parts[layer].items():
        same = {}                         # key: the Combines that repeat it
        for node in combines(tree):
            suffix = _suffix(node, tree)
            for key, mine in items(node):
                other = base_value(part, key, suffix, chain)
                if other is None or not same_input(mine, other):
                    continue
                below = [base_value(part, key, suffix, under) for under in unders]
                if all(b is not None and same_input(mine, b) for b in below):
                    same.setdefault(key, []).append(node.name)
                else:
                    needed += 1
        drop = {key: names for key, names in same.items() if keeps_value(tree, part, key, names, unders)}
        needed += sum(len(names) for key, names in same.items() if key not in drop)
        for key, names in drop.items():
            for name in names:
                bundle = tree.nodes[name].bundle_items
                bundle.remove(next(i for i in bundle if i.name == key))
                removed += 1
        if drop_empty and all(len(n.bundle_items) == 0 for n in combines(tree)):
            emptied.append(part)
    for part in emptied:
        remove_part_from_layer(layer, part)
    report = f"{layer}: removed {removed} values equal to {base}"
    if needed:
        report += f"; kept {needed} equal ones that another variant, board or preset choice needs"
    if emptied:
        report += f"; parts left with nothing removed: {', '.join(emptied)}"
    return None, report


def delete_layer(layer):
    """Removes a layer: its groups, part groups, controls, flag and variant menu item. Refuses the root layer
    and a layer whose flag or menu item other groups read. Returns (problem, report)."""
    if not is_layer_file():
        return "this file has no parameter layers", None
    if layer not in stack():
        return f"no layer {layer}", None
    if kind(layer) == "root":
        return f"{layer} is the root layer", None
    flag = layer_flag(layer)
    readers = flag_readers(flag, skip={f"{layer} layer"})
    if readers:
        return f"{flag} is read in {', '.join(readers[:4])}: change those first", None
    ms = variant_switch()
    table = flag_table()
    is_item = layer in variant_items()
    if is_item:
        out = ms.outputs.get(layer)
        users = [l.to_node for l in out.links] if out is not None else []
        cb = _combine(groups()[GP])
        if any(u != cb and u.bl_idname != "FunctionNodeBooleanMath" for u in users):
            return f"the variant item {layer} is read outside the layer flags", None
        if any(layer in on and len(on) == 1 for f, on in table.items() if f != flag):
            return f"another layer is on only for {layer}: delete that one first", None
    parts = layer_parts(layer)
    pl = groups()[PART_LAYERS]
    for n in [n for n in pl.nodes if getattr(n, "node_tree", None) == layer_tree(layer)]:
        pl.nodes.remove(n)
    ctl = groups().get(f"{layer} layer controls")
    g, rows = controls_rows()
    if g is not None and ctl is not None:
        for n in [n for n in g.nodes if getattr(n, "node_tree", None) == ctl]:
            g.nodes.remove(n)
        relayout_rows([r for r in rows if r.node_tree != ctl])
    if ctl is not None:
        groups().remove(ctl)
    groups().remove(layer_tree(layer))
    for pg in parts.values():
        if pg.users == 0:
            groups().remove(pg)
    table.pop(flag, None)
    remove_flag(flag)
    if is_item:
        for on in table.values():
            on.discard(layer)
        for node in [n for t in groups() for n in t.nodes if getattr(n, "node_tree", None) is not None
                     and n.node_tree.name == GP]:
            s = node.inputs.get(VARIANT)
            if s is not None and getattr(s, "default_value", None) == layer:
                s.default_value = variant_items()[0]
        unalias_item(layer)
        idx = next(i for i, e in enumerate(ms.enum_items) if e.name == layer)
        ms.enum_items.remove(ms.enum_items[idx])
        set_flag_items(table)
    return None, f"{layer} deleted ({len(parts)} part groups)"
