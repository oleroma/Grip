"""Finds the node inputs the Grip tab shows. No drawing and no writing here, except set_variant.

Every lookup is by name, as the names are spelled in Grip.blend (typos included), and every function returns
None or a problem text instead of raising, so the panels can show a greyed row when the file differs.

Part values live in parameter layers (see layers.py): a field shows the value from the top layer that is on for
the current variant and sets it, so editing it edits that layer's part group.
"""
import re
from collections import namedtuple

import bpy

from . import layers

GLOBAL_GROUP = "global"
GLOBAL_NODE = "global parameters"
BASE_VARIANTS = ("GripV", "GripX")   # the variants others are built on (GripD on GripX); a variant without a
                                     # scene of its own shows in its base variant's scene

# Global settings on 'global' > 'global parameters', grouped as the panels show them
CONTROLLER_INPUTS = ("variant", "board", "body type")
PREVIEW_INPUTS = ("subdivision level", "voxel resolution")
FIT_INPUTS = ("tolerance", "press tolerance", "cap tolerance")
FEATURE_INPUTS = ("cable holder", "stock bumpers", "top wire cutouts", "R4 wire cutouts", "horizontal buttons",
                  "button logo", "marks")
BODY_INPUTS = ("fill type", "hollow top", "ribs", "pillars", "screws", "screws hollow")
GLOBAL_INPUTS = CONTROLLER_INPUTS + BODY_INPUTS + PREVIEW_INPUTS + FIT_INPUTS + FEATURE_INPUTS

FieldSpec = namedtuple("FieldSpec", "slot keys label")
Block = namedtuple("Block", "title fields")
Section = namedtuple("Section", "key title frame blocks")


def fields(slot, keys):
    """FieldSpecs for several values of one part. A key is a bundle item name, or a tuple of the names it has had
    (typos included), first match wins; the label is the first name."""
    out = []
    for key in keys:
        names = key if isinstance(key, tuple) else (key,)
        out.append(FieldSpec(slot, names, names[0]))
    return tuple(out)


TRIGGER_KEYS = ("trigger length", "width", "shift z", "x offset", "button radius offset")
STICK_KEYS = (("stick height", "stick heght"), "range degrees", "stick top radius", "top type", "texture type")

SECTIONS = (
    Section("triggers", "Triggers", "R2R4", (
        Block("R2 trigger", fields("R2", TRIGGER_KEYS)),
        Block("R4 back paddle", fields("R4", TRIGGER_KEYS)),
    )),
    Section("bumpers", "Bumpers", "R1L1 LEVER", (
        Block("L1 and R1", fields("R1L1", (("width", "wdith"), "height", "shaft offset"))),
    )),
    Section("sticks", "Sticks", "STICKS", (
        Block("Left stick", fields("stick L", STICK_KEYS)),
        Block("Right stick", fields("stick R", STICK_KEYS)),
    )),
    Section("buttons", "Buttons", "BUTTONS", (
        Block("Base width", tuple(FieldSpec(slot, ("base width",), slot) for slot in ("abxy", "dpad", "select", "home"))),
    )),
    Section("battery", "Battery", "PCB AND BATTERY", (
        Block("Battery compartment", fields("cover", ("battery length", "battery width", "battery height"))),
    )),
)
# Tooltips of the values under Parts, by label: a layer's part group is plain Combine Bundles, whose inputs can't
# hold a description. The texts follow Grip's scripts/apply_tooltips.py.
BUTTON_TIP = "Size of the {} buttons. Shaft, cap and case hole grow together."
PART_TIPS = {
    "triggers": {
        "trigger length": "Length of the trigger, measured along the arc.",
        "width": "Width of the trigger bar, left to right. The case opening follows.",
        "shift z": "Slides the trigger along its arc. The case opening follows.",
        "x offset": "Moves the trigger sideways. The case opening follows.",
        "button radius offset": "Moves the trigger away from its switch, outward from the arc centre. The case "
                                "opening follows.",
    },
    "bumpers": {
        "width": "Length of the bumper along the case edge.",
        "height": "Height of the bumper.",
        "shaft offset": "Where the bumper shaft sits from the right shoulder switch on the board: X sideways, Y front to "
                        "back, Z up. L1 mirrors it.",
    },
    "sticks": {
        "stick height": "Height of the stick above the top surface of the case.",
        "range degrees": "Tilt the stick must reach. The neck is shaped so it touches the case hole exactly at this "
                         "angle.",
        "stick top radius": "Size of the thumb surface.",
        "top type": "Circle or square thumb surface.",
        "texture type": "Concave, convex or flat thumb surface.",
    },
    "buttons": {
        "abxy": BUTTON_TIP.format("ABXY"),
        "dpad": BUTTON_TIP.format("D-pad"),
        "select": BUTTON_TIP.format("select and start"),
        "home": "Size of the home button. Shaft, cap and case hole grow together.",
    },
    "battery": {
        "battery length": "Length of the battery the compartment is made for. Set it for your battery.",
        "battery width": "Width of the battery the compartment is made for. Set it for your battery.",
        "battery height": "Height of the battery the compartment is made for. Set it for your battery.",
    },
}
TIP_OF = {spec: PART_TIPS[section.key].get(spec.label, "")
          for section in SECTIONS for block in section.blocks for spec in block.fields}

SECTIONS_BY_KEY = {section.key: section for section in SECTIONS}

# Problem texts shown in greyed rows
NO_GROUP = "not in this file"
NO_NODE = "node not found"
NOT_CONNECTED = "node not connected"
AMBIGUOUS = "several nodes, use the controls panel"
NO_INPUT = "input not found"
NO_PRESET = "preset not resolved, use the controls panel"
NO_LAYER = "no layer sets this value"

# socket: the input to draw, or None. source: name of the node that feeds it when it is linked
# tip: the tooltip, for a value whose input has no description of its own
Field = namedtuple("Field", "label socket source problem node tip", defaults=("",))
# data, prop: what to draw for the preset menu. item: the selected preset
Selector = namedtuple("Selector", "label data prop item problem")
ResolvedBlock = namedtuple("ResolvedBlock", "title rows where")
Preset = namedtuple("Preset", "data prop item members problem")


# ------------------------------------------------------------------------------------------------ global settings

def global_node():
    """The node 'global parameters' inside the group 'global', or None outside Grip.blend."""
    tree = bpy.data.node_groups.get(GLOBAL_GROUP)
    if tree is None or not hasattr(tree, "nodes"):
        return None
    return tree.nodes.get(GLOBAL_NODE)


def is_grip_file():
    return global_node() is not None


def global_socket(name):
    node = global_node()
    return node.inputs.get(name) if node is not None else None


def global_value(name, default=None):
    socket = global_socket(name)
    return getattr(socket, "default_value", default) if socket is not None else default


def current_variant():
    return global_value("variant")


def variant_value(variant):
    """The variant index a variant menu item gives (variants that share it build the same geometry family)."""
    ms = layers.variant_switch()
    socket = ms.inputs.get(variant) if ms is not None and variant else None
    return getattr(socket, "default_value", None)


def family(variant):
    """The base variant (GripV or GripX) a variant is built on: the most specific base variant whose layer it
    turns on (GripD turns on the GripX layer -> GripX), else the one it shares its variant index with."""
    if variant in BASE_VARIANTS or variant is None:
        return variant
    if layers.variant_switch() is not None:
        on = layers_on(variant)
        for base in reversed(BASE_VARIANTS):
            if base in on:
                return base
    value = variant_value(variant)
    return next((b for b in BASE_VARIANTS if value is not None and variant_value(b) == value), None)


def variants():
    return layers.variant_items() if layers.variant_switch() is not None else list(BASE_VARIANTS)


def variant_for_scene(scene_name):
    """The variant a scene shows: a scene named after a variant ('GripV', 'GripD') or its rig scene ('GripD rig')."""
    if scene_name in variants():
        return scene_name
    return variant_for_rig_scene(scene_name)


def variant_for_rig_scene(scene_name):
    """The variant a rig scene shows ('GripV rig' -> 'GripV', 'GripD rig' -> 'GripD'), or None."""
    words = scene_name.split(" ")
    if len(words) == 2 and words[1] == "rig" and words[0] in variants():
        return words[0]
    return None


def shows(scene_name, variant):
    """The scene can show this variant as it is: its own variant, or, in a variant's main scene, a variant built on
    it that has no scene of its own (a new layer 'GripK' on top of GripX shows in GripX)."""
    target = variant_for_scene(scene_name)
    if target is None or variant == target:
        return True
    if variant is None or variant in bpy.data.scenes or scene_name != target:
        return False
    return family(variant) == target


def set_variant(value):
    """Writes the global variant. Only writes when the value differs; returns True when it wrote."""
    return set_global("variant", value)


def set_global(name, value):
    """Writes a global menu input. Only writes when the value differs; returns True when it wrote."""
    socket = global_socket(name)
    if socket is None or value is None or socket.is_linked or socket.default_value == value:
        return False
    try:
        socket.default_value = value
    except (TypeError, ValueError):
        return False  # not an item of the menu
    return True


def body_inputs(variant, body_type, hollow_top):
    """The global switches that matter for this body type (see docs/blender/develop/03-case-pipeline.md)."""
    variant = family(variant)
    shell_top = variant == "GripV" and body_type == "standard" and bool(hollow_top)
    shell = body_type in ("hollow", "lattice")
    names = []
    if body_type == "indent":
        names.append("fill type")
    if variant == "GripV" and body_type == "standard":
        names.append("hollow top")
    if shell or shell_top:
        names.append("ribs")
    if body_type != "hollow":
        names.append("pillars")
    if body_type in ("standard", "indent"):
        names.append("screws")
    if shell or shell_top:
        names.append("screws hollow")
    return names


def section_notes(key, variant):
    """Short (text, alert) notes for a part section, from the global settings."""
    notes = []
    if key == "bumpers" and global_value("stock bumpers"):
        notes.append(("stock bumpers is on: these values are not used", True))
    if key == "buttons" and global_value("horizontal buttons") is False:
        notes.append(("horizontal buttons is off: the old, unstable design", True))
    if key == "bumpers" and family(variant) == "GripX":
        notes.append(("GripX bumpers ignore press tolerance", False))
    return notes


# ------------------------------------------------------------------------------------------------ node graph

def base_name(name):
    """A name without Blender's numeric suffix: 'trigger parameters.001' -> 'trigger parameters'."""
    return re.sub(r"\.\d+$", "", name)


def upstream_node(socket):
    """The node that feeds an input socket, skipping reroutes, or None when nothing real is linked."""
    for _ in range(64):
        if socket is None or not socket.is_linked:
            return None
        links = socket.links
        if not links:
            return None
        node = links[0].from_node
        if node.bl_idname != "NodeReroute":
            return node
        socket = node.inputs[0] if node.inputs else None
    return None


def flag_on(socket):
    """Is a Boolean flag input in global parameters on for the current global settings. None when it can't tell."""
    return layers.flag_state(socket, global_value)


def layers_on(variant=None):
    """The layers on now, top (wins) first. With a variant, as if the global variant were that one."""
    gp = bpy.data.node_groups.get(layers.GP)
    cb = layers._combine(gp) if gp is not None else None
    if cb is None:
        return []
    out = []
    for layer in layers.stack():
        flag = layers.layer_flag(layer)
        if flag is None:
            out.append(layer)
            continue
        if variant is not None and flag in (table := layers.flag_table()):
            on = variant in table[flag]
        else:
            on = flag_on(cb.inputs.get(flag))
        if on:
            out.append(layer)
    return out


def preset_combines(tree):
    """(chosen, others): the Combines a preset Menu Switch in a part group picks from (GripX stick menus): the
    one the menu picks now, and the rest. (None, []) when the group has no preset menu."""
    for switch in tree.nodes:
        if switch.bl_idname != "GeometryNodeMenuSwitch" or getattr(switch, "data_type", "") != "BUNDLE":
            continue
        menu = switch.inputs[0]
        item = getattr(menu, "default_value", None) if not menu.is_linked else None
        chosen, others = None, []
        for s in list(switch.inputs)[1:]:
            node = upstream_node(s)
            if node is None or node.bl_idname != "NodeCombineBundle":
                continue
            if s.name == item:
                chosen = node
            else:
                others.append(node)
        return chosen, others, switch
    return None, [], None


def part_sockets(tree, names):
    """The input that sets a value in a part group (the chosen preset's Combine first), or None."""
    chosen, others, _switch = preset_combines(tree)
    nodes = ([chosen] if chosen is not None else []) + [n for n in layers.combines(tree)
                                                        if n is not chosen and n not in others]
    for name in names:
        for node in nodes:
            for key, socket in layers.items(node):
                if key == name:
                    return socket
    return None


def editable(socket):
    """A value linked from a Menu Switch whose menu is not linked (stick top shape...) is edited on that menu."""
    if socket is not None and socket.is_linked:
        node = upstream_node(socket)
        if node is not None and node.bl_idname == "GeometryNodeMenuSwitch" and not node.inputs[0].is_linked:
            return node.inputs[0]
    return socket


def layer_field(spec, variant=None):
    """Field for one part value: from the top layer that is on and sets it."""
    on = layers_on(variant)
    for layer in on:
        tree = layers.layer_parts(layer).get(spec.slot)
        if tree is None:
            continue
        socket = part_sockets(tree, spec.keys)
        if socket is None:
            continue
        socket = editable(socket)
        label = spec.label if layer == (on[0] if on else None) or layer == variant else f"{spec.label} ({layer})"
        tip = TIP_OF.get(spec, "")
        if socket.is_linked:
            source = upstream_node(socket)
            return Field(label, socket, source.label or source.name if source else "a link", None, socket.node.name,
                         tip)
        return Field(label, socket, None, None, socket.node.name, tip)
    return Field(spec.label, None, None, NO_LAYER, None)


def socket_description(socket):
    """The tooltip of a group node input: the description of its group's interface socket (apply_tooltips.py)."""
    tree = getattr(socket.node, "node_tree", None)
    if tree is None:
        return ""
    for item in tree.interface.items_tree:
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.identifier == socket.identifier:
            return item.description
    return ""


def find_socket(tree_name, node_name, identifier):
    """An input socket by node group, node and socket identifier, or None."""
    tree = bpy.data.node_groups.get(tree_name)
    node = tree.nodes.get(node_name) if tree is not None and hasattr(tree, "nodes") else None
    if node is None:
        return None
    return next((s for s in node.inputs if s.identifier == identifier), None)


def resolve_field(owner, name, label, problem=None):
    """A Field for one input of a node: editable, linked, or missing with the reason."""
    if owner is None:
        return Field(label, None, None, problem or NO_NODE, None)
    socket = owner.inputs.get(name)
    if socket is None or not hasattr(socket, "default_value"):
        return Field(label, None, None, NO_INPUT, owner.name)
    if socket.is_linked:
        source = upstream_node(socket)
        return Field(label, socket, source.label or source.name if source else "a link", None, owner.name)
    return Field(label, socket, None, None, owner.name)


def global_field(name, label=None):
    return resolve_field(global_node(), name, label or name, NO_GROUP)


def resolve_block(block, variant=None):
    """Resolves a Block for the current settings (or as if the variant were `variant`): a preset menu row for
    each part group with one (GripX sticks), then one Field per value."""
    rows, where, seen = [], [], set()
    for spec in block.fields:
        for layer in layers_on(variant):
            tree = layers.layer_parts(layer).get(spec.slot)
            if tree is None or tree.name in seen:
                continue
            seen.add(tree.name)
            _chosen, _others, switch = preset_combines(tree)
            if switch is not None:
                menu = switch.inputs[0]
                if menu.is_linked:
                    rows.append(Selector(f"preset ({layer})", None, None, None, NO_PRESET))
                else:
                    rows.append(Selector(f"preset ({layer})", menu, "default_value", menu.default_value, None))
        field = layer_field(spec, variant)
        rows.append(field)
        if field.socket is not None and field.socket.id_data.name not in where:
            where.append(field.socket.id_data.name)
    return ResolvedBlock(block.title, rows, " | ".join(where))


def tracked_paths():
    """Every (group, node, input) the tab reads now, to check against blender/tracking.json."""
    paths = [(GLOBAL_GROUP, GLOBAL_NODE, name) for name in GLOBAL_INPUTS]
    for section in SECTIONS:
        for block in section.blocks:
            for spec in block.fields:
                field = layer_field(spec)
                if field.socket is not None:
                    paths.append((field.socket.id_data.name, field.socket.node.name, field.socket.name))
    return paths
