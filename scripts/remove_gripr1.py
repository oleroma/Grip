"""Remove the GripR1 variant from Grip.blend.

Run once:
    python scripts/remove_gripr1.py blender/Grip.blend

- `variant` loses GripR1; `variant index` becomes GripV = 0, GripX = 1 (was
  GripR1 = 0, GripV = 1, GripX = 2). The Index Switches on it (`selector`,
  `part variant switching`, `bundle variant switching base`, `fill limit`) lose
  their first item; the two tests for GripV (`caps`, `nut pocket`) compare to 0.
- The `GripR1` socket goes from `part variant switching`, `bundle variant
  switching base` and `Combine variants`, and the `GripR1` flag from the global
  bundle and `global outputs`. Nodes that only fed those are removed.
- The GripR1 objects and collections (basemesh, fill limit pieces, middle plate
  supports, ribs, the old flex L1/R1) and every `GripR1 ...` node group go,
  then any node group left with no users.
"""
import sys

import bpy

OBJECTS = ["basemesh GripR1", "GripR1 limit geometry", "GripR1 preserve contours", "L1 GripR1", "R1 GripR1",
           "top case suppprts"]   # read nothing but the old GripR1 R1L1 flex bool
# "R1L1 flex old" holds the old GripR1 R1L1 flex parts (its bool is built on GripR1's R1 base geometry)
COLLECTIONS = ["basemesh GripR1 ", "gripR1 fill", "GripR1 middle plate supports", "ribs gripr1", "R1L1 flex old"]
VARIANT_SWITCHES = ["selector", "part variant switching", "bundle variant switching base", "fill limit"]
GRIPV_TESTS = [("caps", "Compare.001"), ("nut pocket", "Compare")]
R1_SOCKETS = ["part variant switching", "bundle variant switching base", "Combine variants"]


def prune(ng, nodes):
    """Remove nodes whose outputs feed nothing any more, walking upstream."""
    todo = list(nodes)
    while todo:
        n = todo.pop()
        if n.name not in ng.nodes or n.bl_idname in ("NodeGroupOutput", "NodeGroupInput", "NodeFrame", "GeometryNodeViewer"):
            continue
        if any(o.links for o in n.outputs):
            continue
        ups = [l.from_node for i in n.inputs for l in i.links]
        ng.nodes.remove(n)
        todo += ups


def remove_socket(ng, name):
    item = next((i for i in ng.interface.items_tree if getattr(i, "in_out", None) and i.name == name), None)
    if item is None:
        return
    # nodes outside that fed this socket
    for h in bpy.data.node_groups:
        for n in list(h.nodes):
            if n.bl_idname == "GeometryNodeGroup" and n.node_tree == ng and item.in_out == "INPUT":
                s = next(s for s in n.inputs if s.identifier == item.identifier)
                ups = [l.from_node for l in s.links]
                for l in list(s.links):
                    h.links.remove(l)
                prune(h, ups)
    ng.interface.remove(item)


def renumber_variant():
    t = bpy.data.node_groups["global parameters"]
    ms = t.nodes["Menu Switch.007"]
    gp = bpy.data.node_groups["global"].nodes["global parameters"]
    keep = gp.inputs["variant"].default_value
    cb = next(n for n in t.nodes if n.bl_idname == "NodeCombineBundle")
    k = next(i for i, e in enumerate(cb.bundle_items) if e.name == "GripR1")
    ups = [l.from_node for l in cb.inputs[k].links]
    cb.bundle_items.remove(cb.bundle_items[k])
    prune(t, ups)
    ms.enum_items.remove(next(e for e in ms.enum_items if e.name == "GripR1"))
    ms.inputs["GripV"].default_value = 0
    ms.inputs["GripX"].default_value = 1
    gp.inputs["variant"].default_value = keep if keep != "GripR1" else "GripV"

    go = bpy.data.node_groups["global outputs"]
    sb = next(n for n in go.nodes if n.bl_idname == "NodeSeparateBundle")
    sb.bundle_items.remove(next(e for e in sb.bundle_items if e.name == "GripR1"))
    go.interface.remove(next(i for i in go.interface.items_tree if getattr(i, "in_out", None) == "OUTPUT" and i.name == "GripR1"))

    for gname in VARIANT_SWITCHES:
        sw = next(n for n in bpy.data.node_groups[gname].nodes if n.bl_idname == "GeometryNodeIndexSwitch")
        ups = [l.from_node for l in sw.inputs[1].links]
        sw.index_switch_items.remove(sw.index_switch_items[0])
        prune(bpy.data.node_groups[gname], ups)
    for gname, nname in GRIPV_TESTS:
        c = bpy.data.node_groups[gname].nodes[nname]
        assert c.inputs[1].default_value == 1, (gname, nname)
        c.inputs[1].default_value = 0


def remove_data():
    for name in R1_SOCKETS:
        remove_socket(bpy.data.node_groups[name], "GripR1")
    cv = bpy.data.node_groups["Combine variants"]
    cb = next(n for n in cv.nodes if n.bl_idname == "NodeCombineBundle")
    if "default" in [e.name for e in cb.bundle_items] and not cb.inputs["default"].is_linked:
        cb.bundle_items.remove(next(e for e in cb.bundle_items if e.name == "default"))
    ctl = bpy.data.node_groups["controls"]
    for n in [n for n in ctl.nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree and n.node_tree.name == "GripR1 controls"]:
        ctl.nodes.remove(n)
    for name in OBJECTS:
        o = bpy.data.objects.get(name)
        if o:
            bpy.data.objects.remove(o)
    for name in COLLECTIONS:
        c = bpy.data.collections.get(name)
        if c:
            for o in list(c.all_objects):
                if len(o.users_collection) == 1:
                    bpy.data.objects.remove(o)
            for sub in [c] + list(c.children_recursive):
                bpy.data.collections.remove(sub)
    for g in [g for g in bpy.data.node_groups if g.name.startswith("GripR1")]:
        bpy.data.node_groups.remove(g)
    while True:   # groups only GripR1 used
        orphans = [g for g in bpy.data.node_groups if g.users == 0]
        if not orphans:
            break
        for g in orphans:
            print("  removed group", g.name)
            bpy.data.node_groups.remove(g)
    for m in [m for m in bpy.data.meshes if m.users == 0]:
        bpy.data.meshes.remove(m)


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    renumber_variant()
    remove_data()
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
