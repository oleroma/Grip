"""Stick variants as overrides (Olex, 2026-12-20): in `GripX stick L parameters` the menu's stick variants were full
copies of each other. Now the group's main Combine is the shared base of all variants, and each variant Combine
holds only what differs from it, the way layers do (Join Bundle: the menu's variant wins over the base).

A value moves into the base when most variants share it. A variant without that key used to fall through to
GripV's layer; if GripV's value differs, that variant now holds GripV's value itself (done only when it saves
copies). Every variant ends up with exactly the values it had.

    python stick_variant_base.py <Grip.blend> [part group, default "GripX stick L parameters"]
"""
import sys
from collections import Counter

import bpy

BELOW = "GripV stick L parameters"  # what a key missing from GripX falls through to


def key(value):
    return tuple(value) if hasattr(value, "__len__") and not isinstance(value, str) else value


def items(node):
    """name -> (bundle item, socket) of a Combine Bundle."""
    return {it.name: (it, s) for it, s in zip(node.bundle_items, node.inputs)}


def plain(node):
    """name -> value of the Combine's unlinked inputs (linked ones are left out)."""
    return {n: key(s.default_value) for n, (it, s) in items(node).items() if not s.is_linked}


def effective(below, base, variant):
    return {**below, **base, **variant}


def main(blend, group):
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=True)
    tree = bpy.data.node_groups[group]
    base = tree.nodes[tree.name]
    menu = tree.nodes["stick menu"]
    variants = {s.name: s.links[0].from_node for s in menu.inputs[1:] if s.is_linked}
    below_node = bpy.data.node_groups[BELOW].nodes[BELOW]
    below = plain(below_node)
    linked_below = {n for n, (it, s) in items(below_node).items() if s.is_linked}
    before = {v: effective(below, plain(base), plain(n)) for v, n in variants.items()}

    base_items = items(base)
    moved = {}
    names = list(dict.fromkeys(k for n in variants.values() for k in items(n)))
    for name in names:
        if name in base_items or name in linked_below:
            continue
        per_variant = {v: plain(n).get(name, below.get(name)) for v, n in variants.items()}
        if any(name in items(n) and items(n)[name][1].is_linked for n in variants.values()):
            continue
        value, count = Counter(per_variant.values()).most_common(1)[0]
        if count < 2 or value is None:
            continue
        # a variant without the key that reads another value below must now hold that value itself
        needs = [n for v, n in variants.items() if name not in items(n) and per_variant[v] != value]
        if needs and (name not in below or count - 1 <= len(needs)):  # no gain, or no value to give
            continue
        holders = [items(n)[name] for n in variants.values()
                   if name in items(n) and key(items(n)[name][1].default_value) == value]
        if len(holders) < 2:  # nothing to share
            continue
        src_item, src_socket = holders[0]
        base.bundle_items.new(src_item.socket_type, name)
        items(base)[name][1].default_value = src_socket.default_value
        moved[name] = value
        for n in needs:
            n.bundle_items.new(src_item.socket_type, name)
            items(n)[name][1].default_value = items(below_node)[name][1].default_value
        for v, n in variants.items():
            entry = items(n).get(name)
            if entry and key(entry[1].default_value) == value:
                n.bundle_items.remove(entry[0])

    after = {v: effective(below, plain(base), plain(n)) for v, n in variants.items()}
    bad = {v: {k for k in before[v] if before[v][k] != after[v].get(k)} for v in variants}
    bad = {v: k for v, k in bad.items() if k}
    print("moved into the base:", moved)
    print("left per variant:", {v: sorted(plain(n)) for v, n in variants.items()})
    if bad:
        raise SystemExit(f"values changed, not saved: {bad}")
    bpy.ops.wm.save_mainfile(filepath=blend)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0], argv[1] if len(argv) > 1 else "GripX stick L parameters")
