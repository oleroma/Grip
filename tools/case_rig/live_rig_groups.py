"""live_rig_groups.py: make every '(rig)' parameter group read the manual group live.

Before, '<Variant> R2 parameters (rig)' was a copy of the manual group with rig copies of its constructors, so a
value that no handle drives kept what it had when the rig was built (Known issues C12).

After, each '(rig)' group is:

    <manual group> ─────────────────────────── Store Bundle Item ─ Store Bundle Item ─ … ─ Group Output
         └─ Separate Bundle (the items the handles change) ─┐        ↑ (one per item the handles change)
                       handle moves (Value nodes, drivers) ─┴────────┘

Store Bundle Item replaces one item of the manual bundle, so the handle-driven items replace the manual ones and
every other item (and every other part of the manual group: marks, tolerances, style and stick type switches)
comes straight from the manual group. (A Join Bundle would do the same but warns about the duplicate items.)
The handles now add a move to the manual value (sticks and bumpers: manual + move, radii:
manual x scale; triggers: 'button top control' solves the trigger from the manual values plus the handle), so at
rest every value is the manual one exactly, whatever you type into the manual group.

GripX has two rigs: each style gets its own chain of stores, and a Switch on 'gripD' picks the one of the
style in use (True = dualsense).

Run on a Grip.blend with '(rig)' groups (Grip main since PR 32):

    python tools/case_rig/live_rig_groups.py [--blend blender/Grip.blend]
"""
import argparse
import json
import os
import re
import sys

import bpy
import addon_utils  # noqa: E402  (bpy first: it puts Blender's modules on the path)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
VARIANTS = ("GripV", "GripX")
PARTS = ("R2 parameters", "R4 parameters", "stick R parameters", "stick L parameters", "lever R1L1")
STYLE_OF_RIG = {"case rig": None, "case rig X dualsense": "dualsense", "case rig X xbox": "xbox"}
CONTROL_TREE = "trigger top control"
# 'button top control' socket -> bundle item of 'trigger parameters' (same name unless listed)
CONTROL_KEYS = {"top bevel": "trigger top bevel", "height": "trigger height"}
CONTROL_OUT = ("trigger radius", "button rotation", "shift z", "trigger length", "top bevel", "height",
               "button radius offset", "button pressed height", "x offset", "tip angle offset", "tip shear")
CONTROL_PARAM_IN = ("top bevel", "height", "button radius offset", "button pressed height", "x offset",
                    "tip angle offset", "tip shear")
CONTROL_ORIGINAL_IN = ("button rotation", "shift z", "trigger length") + CONTROL_PARAM_IN


# ------------------------------------------------------------------------------------------------ helpers
def bundle_key(tree, socket_name):
    """The Combine Bundle item a constructor group's input goes into unchanged (through reroutes only)."""
    for gi in (n for n in tree.nodes if n.bl_idname == "NodeGroupInput"):
        sock = gi.outputs.get(socket_name)
        stack = list(sock.links) if sock else []
        while stack:
            link = stack.pop()
            n = link.to_node
            if n.bl_idname == "NodeReroute":
                stack += list(n.outputs[0].links)
            elif n.bl_idname == "NodeCombineBundle":
                return link.to_socket.name
    raise RuntimeError(f"{tree.name}: '{socket_name}' is not a plain bundle item")


TARGET_KEYS = ("id_type", "id", "data_path", "bone_target", "transform_type", "transform_space", "rotation_mode")


def save_vars(driver):
    """A driver's variables as plain data (the driver itself may go away with its node)."""
    return [(v.name, v.type, [{k: getattr(t, k) for k in TARGET_KEYS} for t in v.targets]) for v in driver.variables]


def driver_on(owner, path, expr, saved=(), variables=()):
    fc = owner.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    d.expression = expr
    for name, kind, targets in saved:
        w = d.variables.new()
        w.name, w.type = name, kind
        for t, spec in zip(w.targets, targets):
            for k in TARGET_KEYS:
                if k == "id_type" and kind != "SINGLE_PROP":
                    continue
                setattr(t, k, spec[k])
    for name, setup in variables:
        v = d.variables.new()
        v.name, v.type = name, "SINGLE_PROP"
        setup(v.targets[0])
    return d


EXPR = re.compile(r"^\s*(-?[0-9.eE+-]+)\s*([-+*])\s*(\w+)\s*$")


def as_move(expr):
    """'7.0 + d' -> ('add', 'd'), '18.0 - d' -> ('add', '-d'), '8.6 * s' -> ('mul', 's')."""
    m = EXPR.match(expr)
    if not m:
        raise RuntimeError(f"unexpected handle driver: {expr!r}")
    op, var = m.group(2), m.group(3)
    return ("mul", var) if op == "*" else ("add", var if op == "+" else f"-{var}")


def style_of(driver):
    for v in driver.variables:
        for t in v.targets:
            if t.id is not None and t.id.name in STYLE_OF_RIG:
                return STYLE_OF_RIG[t.id.name]
    raise RuntimeError("driver reads no case rig")


def node(tree, kind, name, x, y):
    n = tree.nodes.new(kind)
    n.name = n.label = name
    n.location = (x, y)
    return n


# ------------------------------------------------------------------------------------------------ collect
def collect(rig):
    """What the old '(rig)' group drives, per style: [(item, kind, var expression, driver)] for constructors,
    and the 'button top control' nodes."""
    sets = {}
    controls = {}
    for n in rig.nodes:
        if getattr(n, "node_tree", None) is not None and n.node_tree.name == CONTROL_TREE:
            d = next(fc.driver for fc in rig.animation_data.drivers if fc.data_path.startswith(f'nodes["{n.name}"]'))
            controls[style_of(d)] = n
    for fc in rig.animation_data.drivers:
        name = fc.data_path.split('"')[1]
        n = rig.nodes[name]
        if getattr(n, "node_tree", None) is None or n.node_tree.name == CONTROL_TREE:
            continue
        idx = int(fc.data_path.split(".inputs[")[1].split("]")[0])
        sock = n.inputs[idx]
        kind, var = as_move(fc.driver.expression)
        sets.setdefault(style_of(fc.driver), []).append(
            dict(item=bundle_key(n.node_tree, sock.name), kind=kind, var=var, vars=save_vars(fc.driver),
                 node=name, socket=sock.name))
    return sets, controls


# ------------------------------------------------------------------------------------------------ rebuild
def rebuild(variant, part):
    manual = bpy.data.node_groups[f"{variant} {part}"]
    rig = bpy.data.node_groups[f"{variant} {part} (rig)"]
    if any(n.bl_idname == "NodeStoreBundleItem" for n in rig.nodes):
        print("already live:", rig.name)
        return []
    sets, controls = collect(rig)
    labels = []

    # keep the controls, drop everything else and its drivers
    keep = set(n.name for n in controls.values()) | {n.name for n in rig.nodes if n.bl_idname == "NodeGroupOutput"}
    for fc in list(rig.animation_data.drivers):
        if fc.data_path.split('"')[1] not in keep:
            rig.animation_data.drivers.remove(fc)
    for n in [n for n in rig.nodes if n.name not in keep]:
        rig.nodes.remove(n)
    out = next(n for n in rig.nodes if n.bl_idname == "NodeGroupOutput")
    out.location = (3400, 0)

    # the manual bundle comes in through the group input
    for item in list(rig.interface.items_tree):
        if item.item_type == "SOCKET" and item.in_out == "INPUT":
            rig.interface.remove(item)
    rig.interface.new_socket("Bundle", in_out="INPUT", socket_type="NodeSocketBundle",
                             description=f"the bundle of '{manual.name}'")
    m = node(rig, "NodeGroupInput", "manual bundle", -900, 200)
    styles = sorted(set(sets) | set(controls), key=lambda s: s or "")
    items = sorted({e["item"] for es in sets.values() for e in es} | (set(
        CONTROL_KEYS.get(k, k) for k in CONTROL_OUT) | {"trigger radius"} if controls else set()))
    sep = node(rig, "NodeSeparateBundle", "manual values", -650, 0)
    for it in items:
        sep.bundle_items.new("FLOAT", it)
    rig.links.new(m.outputs[0], sep.inputs[0])

    combines = {}
    y = 0
    for st in styles:
        tag = f" {st}" if st else ""
        stores = {}                                 # item -> the socket that gives its rig value
        combines[st] = stores

        def item_in(it, stores=stores, y=y, tag=tag):
            n = node(rig, "NodeStoreBundleItem", f"rig value{tag}: {it}", 850 + 200 * len(stores), y + 300)
            n.socket_type = "FLOAT"
            n.inputs["Path"].default_value = it
            stores[it] = n
            return n.inputs["Item"]
        x0 = -350
        for k, e in enumerate(sets.get(st, [])):
            val = node(rig, "ShaderNodeValue", f"move{tag}: {e['item']}", x0, y - 120 * k)
            val.outputs[0].default_value = 1.0 if e["kind"] == "mul" else 0.0
            driver_on(val.outputs[0], "default_value", e["var"], e["vars"])
            mth = node(rig, "ShaderNodeMath", f"apply{tag}: {e['item']}", x0 + 250, y - 120 * k)
            mth.operation = "MULTIPLY" if e["kind"] == "mul" else "ADD"
            rig.links.new(sep.outputs[e["item"]], mth.inputs[0])
            rig.links.new(val.outputs[0], mth.inputs[1])
            rig.links.new(mth.outputs[0], item_in(e["item"]))
            labels.append(dict(e, style=st, manual=manual.name))
        ctl = controls.get(st)
        if ctl is not None:
            ctl.location = (300, y - 400)
            for s in CONTROL_PARAM_IN:
                rig.links.new(sep.outputs[CONTROL_KEYS.get(s, s)], ctl.inputs[s])
            for s in CONTROL_ORIGINAL_IN:
                rig.links.new(sep.outputs[CONTROL_KEYS.get(s, s)], ctl.inputs["original " + s])
            # arch radius: manual trigger radius + the handle's change of 'arch radius'
            fc = next(f for f in rig.animation_data.drivers
                      if f.data_path == f'nodes["{ctl.name}"].inputs[1].default_value')
            r0 = float(ctl.inputs["arch radius"].default_value)
            val = node(rig, "ShaderNodeValue", f"move{tag}: arch radius", -350, y - 520)
            driver_on(val.outputs[0], "default_value", f"radius - {r0!r}", save_vars(fc.driver))
            rig.animation_data.drivers.remove(fc)
            mth = node(rig, "ShaderNodeMath", f"apply{tag}: arch radius", -100, y - 520)
            mth.operation = "ADD"
            rig.links.new(sep.outputs["trigger radius"], mth.inputs[0])
            rig.links.new(val.outputs[0], mth.inputs[1])
            rig.links.new(mth.outputs[0], ctl.inputs["arch radius"])
            rig.links.new(sep.outputs["trigger radius"], ctl.inputs["original arch radius"])
            for s in CONTROL_OUT:
                rig.links.new(ctl.outputs[s], item_in(CONTROL_KEYS.get(s, s)))
        y -= 900

    glob = node(rig, "GeometryNodeGroup", "global outputs", 3000, 500)
    glob.node_tree = bpy.data.node_groups["global outputs"]
    ends = {}
    for st, stores in combines.items():                             # manual bundle -> store -> store -> ...
        prev = m.outputs[0]
        for n in stores.values():
            rig.links.new(prev, n.inputs["Bundle"])
            prev = n.outputs["Bundle"]
        ends[st] = prev
    if len(styles) == 1:
        rig_out = ends[styles[0]]
    else:
        sw = node(rig, "GeometryNodeSwitch", "style: rig values", 3200, 0)
        sw.input_type = "BUNDLE"
        rig.links.new(glob.outputs["gripD"], sw.inputs["Switch"])
        rig.links.new(ends["dualsense"], sw.inputs["True"])
        rig.links.new(ends["xbox"], sw.inputs["False"])
        rig_out = sw.outputs[0]
    use = node(rig, "GeometryNodeSwitch", "use rig", 3400, 100)       # off: the manual bundle straight through
    use.input_type = "BUNDLE"
    rig.links.new(glob.outputs["use rig"], use.inputs["Switch"])
    rig.links.new(m.outputs[0], use.inputs["False"])
    rig.links.new(rig_out, use.inputs["True"])
    rig.links.new(use.outputs[0], out.inputs[0])
    out.location = (3600, 0)

    # the selector: manual group -> rig group -> parts bundle (no switch there any more)
    sel = bpy.data.node_groups[f"{variant} parameters"]
    sw_sel = next(n for n in sel.nodes if n.bl_idname == "GeometryNodeSwitch" and n.name.startswith("use rig: ")
                  and getattr(n.inputs["True"].links[0].from_node, "node_tree", None) == rig)
    mnode = sw_sel.inputs["False"].links[0].from_node
    rnode = sw_sel.inputs["True"].links[0].from_node
    for link in list(sw_sel.outputs[0].links):
        sel.links.new(rnode.outputs[0], link.to_socket)
    sel.links.new(mnode.outputs[0], rnode.inputs[0])
    rnode.location = (mnode.location.x + 200, mnode.location.y)
    sel.nodes.remove(sw_sel)
    print(f"{rig.name}: reads '{manual.name}' live; handles change {items}")
    return labels


def fix_labels(labels):
    """Value labels read the manual node's value with the same handle move on top."""
    for e in labels:
        manual = bpy.data.node_groups[e["manual"]]
        mnode = re.sub(r" \(rig[^)]*\)$", "", e["node"])
        if mnode not in manual.nodes:
            print("  label: no manual node", mnode)
            continue
        for ng in bpy.data.node_groups:
            if not ng.name.endswith(" label") or not ng.animation_data:
                continue
            for fc in list(ng.animation_data.drivers):
                t = fc.driver.variables[0].targets[0] if fc.driver.variables else None
                if t is None or t.id is None or not t.id.name.startswith(e["manual"]):
                    continue
                if f'nodes["{e["node"]}"]' not in t.data_path or f'inputs["{e["socket"]}"]' not in t.data_path:
                    continue
                path, owner = fc.data_path, ng.nodes["value"].outputs[0]
                ng.animation_data.drivers.remove(fc)
                op = "*" if e["kind"] == "mul" else "+"

                def tgt(t2, manual=manual, mnode=mnode, sock=e["socket"]):
                    t2.id_type = "NODETREE"
                    t2.id = manual
                    t2.data_path = f'nodes["{mnode}"].inputs["{sock}"].default_value'
                driver_on(owner, "default_value", f"m {op} ({e['var']})", e["vars"], [("m", tgt)])
    for ob in bpy.data.objects:
        if ob.type == "ARMATURE":
            for pb in ob.pose.bones:
                if "show" in pb:
                    show = json.loads(pb["show"])
                    pb["show"] = json.dumps([[re.sub(r" \(rig\)$", "", g), re.sub(r" \(rig[^)]*\)$", "", n), *r]
                                             for g, n, *r in show])


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=os.path.join(REPO, "blender", "Grip.blend"))
    a = ap.parse_args(argv)
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=os.path.join(REPO, "extensions"), source="USER")
    for mod in ("combi_export", "blender_tracking", "grip_controls", "orca_3mf"):
        addon_utils.enable("bl_ext.grip_repo." + mod, default_set=True)
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    labels = []
    for variant in VARIANTS:
        for part in PARTS:
            labels += rebuild(variant, part)
    fix_labels(labels)
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


main()
