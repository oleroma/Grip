"""Make the pattern of the case (indent, lattice) a global setting of its own, `pattern fill`.

    blender -b --python scripts/parameters/pattern_fill.py -- blender/Grip.blend

`body type` was one menu: standard, indent, hollow, lattice. Now `body type` is standard or hollow, and
`pattern fill` is none, indent or lattice, so a hollow case can have the indent too. Lattice needs the hollow body:
a standard body ignores it. The flags in the `global` bundle now mean:

    solid    body type is standard, with or without a pattern
    hollow   body type is hollow, with or without a pattern
    indent   pattern fill is indent
    lattice  pattern fill is lattice, and the body is hollow

Groups that told the four body types apart by these flags are rewired so every old body type builds the same case:
old indent = standard + indent, old lattice = hollow + lattice. The combi_export presets get the new setting and keep
their file names. Saving the file writes tracking.json and the preset JSON files again (the add-ons' save handlers).
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
GLOBAL_NODE = "global parameters"
BODY, PATTERN = "body type", "pattern fill"
PATTERNS = ("none", "indent", "lattice")
NODE_GAP = 180


def tree(name):
    return bpy.data.node_groups[name]


def link(t, out, inp):
    for old in list(inp.links):
        t.links.remove(old)
    t.links.new(out, inp)


def bool_node(t, operation, a, b, label, beside, dy=-NODE_GAP):
    """A Boolean Math node next to `beside`; NIMPLY is "a and not b"."""
    n = t.nodes.new("FunctionNodeBooleanMath")
    n.operation, n.label = operation, label
    n.parent = beside.parent
    n.location = (beside.location.x - NODE_GAP, beside.location.y + dy)
    t.links.new(a, n.inputs[0])
    t.links.new(b, n.inputs[1])
    return n


def global_parameters():
    t = tree(GLOBAL_NODE)
    nodes = t.nodes
    interface = t.interface
    fill = next(i for i in interface.items_tree if i.name == "fill type")
    sock = interface.new_socket(PATTERN, in_out="INPUT", socket_type="NodeSocketMenu")
    interface.move(sock, fill.position)

    body = nodes["Menu Switch"]
    bundle = nodes["Combine Bundle"].inputs
    pattern = nodes.new("GeometryNodeMenuSwitch")
    pattern.name = pattern.label = PATTERN
    pattern.data_type = "BOOLEAN"
    pattern.enum_items.clear()
    for name in PATTERNS:
        pattern.enum_items.new(name)
    pattern.location = (body.location.x, body.location.y - 2 * NODE_GAP)
    reader = nodes["Group Input.003"]
    t.links.new(reader.outputs[PATTERN], pattern.inputs[0])

    is_lattice = bool_node(t, "AND", body.outputs["hollow"], pattern.outputs["lattice"], "lattice needs hollow", pattern)
    is_lattice.location.x = pattern.location.x + NODE_GAP
    has_pattern = bool_node(t, "OR", pattern.outputs["indent"], is_lattice.outputs[0], "has a pattern", is_lattice)
    has_pattern.location.x = is_lattice.location.x + NODE_GAP
    link(t, pattern.outputs["indent"], bundle["indent"])
    link(t, is_lattice.outputs[0], bundle["lattice"])
    link(t, has_pattern.outputs[0], nodes["Switch"].inputs[0])                      # fill type, else cubic
    link(t, body.outputs["standard"], nodes["Boolean Math.003"].inputs[1])          # hollow top
    link(t, body.outputs["hollow"], nodes["Switch.001"].inputs[0])                  # screws or screws hollow
    nodes.remove(nodes["Boolean Math"])
    nodes.remove(nodes["Boolean Math.001"])
    for name in ("indent", "lattice"):
        body.enum_items.remove(next(i for i in body.enum_items if i.name == name))
    values = tree("global").nodes[GLOBAL_NODE].inputs
    values[BODY].default_value = "standard"
    values[PATTERN].default_value = "none"


def case_base():
    t = tree("case base")
    n = t.nodes
    body = n["Switch.003"]              # was: solid ? plain half : indented half
    plain, indented = body.inputs[2].links[0].from_socket, body.inputs[1].links[0].from_socket
    link(t, n["global outputs"].outputs["indent"], body.inputs[0])
    link(t, plain, body.inputs[1])
    link(t, indented, body.inputs[2])
    link(t, n["global outputs.001"].outputs["hollow"], n["Boolean Math.003"].inputs[0])
    n.remove(n["Boolean Math.002"])


def shells():
    t = tree("shell structure")         # was: solid or indent, for the GripV hollow top on a solid bottom
    n = t.nodes
    link(t, n["global outputs.002"].outputs["solid"], n["Boolean Math.001"].inputs[0])
    link(t, n["global outputs.003"].outputs["solid"], n["Boolean Math.002"].inputs[0])
    n.remove(n["Boolean Math"])
    n.remove(n["Boolean Math.003"])

    t = tree("inner rim")
    n = t.nodes
    link(t, n["global outputs"].outputs["solid"], n["Switch"].inputs[0])
    n.remove(n["Boolean Math"])
    # The supports under the ledge are only used in a hollow body, so they never met the indent. Its grid is a plain
    # field, positive inside, which SDF Grid Offset can't grow: without this they show through the pockets.
    grow = n["SDF Grid Offset.001"]
    mesh = n["Grid to Mesh.001"]
    add = t.nodes.new("ShaderNodeMath")
    add.operation, add.label = "ADD", "grow the indented grid"
    add.location = (grow.location.x, grow.location.y - NODE_GAP)
    link(t, n["Math.001"].outputs[0], add.inputs[0])
    add.inputs[1].default_value = grow.inputs["Distance"].default_value
    pick = t.nodes.new("GeometryNodeSwitch")
    pick.input_type, pick.label = "FLOAT", "indent"
    pick.location = (mesh.location.x - NODE_GAP, mesh.location.y - NODE_GAP)
    link(t, n["global outputs.001"].outputs["indent"], pick.inputs[0])
    link(t, grow.outputs[0], pick.inputs[1])
    link(t, add.outputs[0], pick.inputs[2])
    link(t, pick.outputs[0], mesh.inputs["Grid"])


def lattice_exceptions():
    """Lattice keeps the pin holes and pillars that the plain hollow case leaves out."""
    for name, node in (("common bools", "Boolean Math"), ("bottom bools", "Boolean Math.001")):
        t = tree(name)
        n = t.nodes[node]
        switched_off = n.inputs[0].links[0].from_node if name == "common bools" else n.inputs[1].links[0].from_node
        flags = switched_off.inputs[0].links[0].from_node
        n.operation, n.label = "NIMPLY", "hollow, not lattice"
        link(t, flags.outputs["hollow"], n.inputs[0])
        link(t, flags.outputs["lattice"], n.inputs[1])
        t.nodes.remove(switched_off)
    t = tree("bottom bools")
    n = t.nodes
    for switch in ("Switch.002", "Switch.007"):
        link(t, n["global outputs.004"].outputs["hollow"], n[switch].inputs[0])
    n.remove(n["Boolean Math.003"])


def bumpers():
    """The bumper cutters keep their size in the indented and the lattice case."""
    t = tree("lever R1L1 base")
    n = t.nodes
    flags, flex_flags = n["global outputs"], n["global outputs.002"]
    hollow = bool_node(t, "NIMPLY", flags.outputs["hollow"], flags.outputs["lattice"], "hollow, not lattice",
                       n["Boolean Math.024"])
    link(t, hollow.outputs[0], n["Boolean Math.024"].inputs[0])
    for out, node in ((flags, "Boolean Math.025"), (flex_flags, "Boolean Math.001")):
        plain = bool_node(t, "NIMPLY", out.outputs["solid"], out.outputs["indent"], "standard, not indent", n[node])
        link(t, plain.outputs[0], n[node].inputs[0])


def case_bake():
    """The baked cases have no pattern: grip_render.py builds the group from variants/*.json."""
    sys.path.insert(0, os.path.join(REPO, "tools", "render"))
    import grip_render
    grip_render.build_case_bake(bpy.data)


def tooltips():
    sys.path.insert(0, os.path.join(REPO, "scripts"))
    from apply_tooltips import TOOLTIPS
    for item in tree(GLOBAL_NODE).interface.items_tree:
        if item.item_type == "SOCKET" and item.name in TOOLTIPS[GLOBAL_NODE]:
            item.description = TOOLTIPS[GLOBAL_NODE][item.name]


def split_body_override(node):
    """Give an override of `body type` in a preset the matching override of `pattern fill`, with the same file names."""
    index = next((i for i, inp in enumerate(node["inputs"]) if inp["name"] == BODY), None)
    if index is None:
        return
    body = node["inputs"][index]
    old = {v["value_menu"]: v for v in body["values"]}
    untagged = dict(use_tag=False, tag="", use_dir=False, dir_tag="")
    if "indent" not in old:             # the hollow preset: no pattern, whatever the file is set to
        value = dict(body["values"][0], value_menu="none", **untagged)
        node["inputs"].insert(index + 1, dict(body, name=PATTERN, values=[value]))
        return
    if set(old) != {"standard", "indent"}:
        raise SystemExit(f"Unexpected body types in a preset: {sorted(old)}")
    none = dict(old["standard"], value_menu="none")
    if none["use_tag"]:
        none["tag"] = none["tag"].replace("*", "standard")
    node["inputs"].insert(index + 1, dict(body, name=PATTERN, values=[none, old["indent"]]))
    body["values"] = [dict(old["standard"], **untagged)]


def presets(data, raw_edits):
    for scene in bpy.data.scenes:
        if not scene.batch_stl_presets:
            continue
        setup = data.copy_setup_to_dict(scene)
        for preset in setup["presets"]:
            holders = [preset] + preset["collections"] + [o for c in preset["collections"] for o in c["objects"]]
            for node in (n for h in holders for g in h["nodegroups"] for n in g["nodes"]):
                split_body_override(node)
        uids = [p.uid for p in scene.batch_stl_presets]
        with raw_edits():
            scene.batch_stl_presets.clear()
            for preset, uid in zip(setup["presets"], uids):
                new = scene.batch_stl_presets.add()
                data.paste_preset_from_dict(new, preset)
                new.uid = uid
        print(scene.name, "presets:", [p.name for p in scene.batch_stl_presets])


def main():
    path = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    if PATTERN in tree("global").nodes[GLOBAL_NODE].inputs:
        raise SystemExit(f"{path} already has {PATTERN!r}.")
    from bl_ext.extensions.combi_export import data
    from bl_ext.extensions.combi_export.common import raw_edits
    global_parameters()
    case_base()
    shells()
    lattice_exceptions()
    bumpers()
    case_bake()
    tooltips()
    presets(data, raw_edits)
    bpy.ops.wm.save_mainfile(filepath=path)
    print("saved", path)


if __name__ == "__main__":
    main()
