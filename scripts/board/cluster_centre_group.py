"""Move the two cluster-centre networks of `board part` into one group, `cluster centre`.

`dpad_center` and `abxy_center` were each built by hand: 4 Sample Index nodes read the
positions of 4 board rows, 3 Vector Math adds sum them and a Scale by 0.25 averages them.
`cluster centre` does that once (same operations in the same order, so the result is
bit-identical); `board part` uses it twice, rows 11-14 (D-pad) and 0-3 (ABXY).

Run inside Blender with Grip.blend open, or: python cluster_centre_group.py -- Grip.blend
"""
import sys

import bpy

ROWS = {"dpad_center": (11, 12, 13, 14), "abxy_center": (0, 1, 2, 3)}
OLD = {"dpad_center": ("Sample Index.002", "Sample Index.003", "Sample Index.004", "Sample Index.005",
                       "Vector Math", "Vector Math.001", "Vector Math.002", "Vector Math.003"),
       "abxy_center": ("Sample Index.006", "Sample Index.007", "Sample Index.008", "Sample Index.009",
                       "Vector Math.004", "Vector Math.005", "Vector Math.006", "Vector Math.007")}


def build_group():
    g = bpy.data.node_groups.get("cluster centre")
    if g:
        return g
    g = bpy.data.node_groups.new("cluster centre", "GeometryNodeTree")
    g.description = "Average position of 4 board rows (the middle of a button cluster)"
    g.interface.new_socket("parts", in_out="INPUT", socket_type="NodeSocketGeometry")
    for k in "abcd":
        s = g.interface.new_socket(f"row {k}", in_out="INPUT", socket_type="NodeSocketInt")
        s.min_value = 0
    g.interface.new_socket("centre", in_out="OUTPUT", socket_type="NodeSocketVector")
    n, L = g.nodes, g.links
    gi = n.new("NodeGroupInput"); gi.location = (-400, 0)
    go = n.new("NodeGroupOutput"); go.location = (600, 0)
    pos = n.new("GeometryNodeInputPosition"); pos.location = (-400, -250)
    samples = []
    for i, k in enumerate("abcd"):
        s = n.new("GeometryNodeSampleIndex"); s.data_type = "FLOAT_VECTOR"; s.domain = "POINT"
        s.location = (-150, 200 - 150 * i)
        L.new(gi.outputs["parts"], s.inputs["Geometry"])
        L.new(pos.outputs["Position"], s.inputs["Value"])
        L.new(gi.outputs[f"row {k}"], s.inputs["Index"])
        samples.append(s)
    acc = samples[0].outputs["Value"]
    for i, s in enumerate(samples[1:]):
        a = n.new("ShaderNodeVectorMath"); a.operation = "ADD"; a.location = (100 + 100 * i, 150 - 150 * i)
        L.new(acc, a.inputs[0]); L.new(s.outputs["Value"], a.inputs[1])
        acc = a.outputs["Vector"]
    sc = n.new("ShaderNodeVectorMath"); sc.operation = "SCALE"; sc.location = (400, 0)
    sc.inputs["Scale"].default_value = 0.25
    L.new(acc, sc.inputs[0])
    L.new(sc.outputs["Vector"], go.inputs["centre"])
    return g


def main(path=None):
    if path:
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    cc = build_group()
    bp = bpy.data.node_groups["board part"]
    parts = bp.nodes["Group.001"].outputs["parts"]
    for label, rows in ROWS.items():
        old_out = next(n for n in bp.nodes if n.label == label and n.bl_idname == "ShaderNodeVectorMath")
        targets = [l.to_socket for l in old_out.outputs["Vector"].links]
        loc = old_out.location.copy()
        for name in OLD[label]:
            bp.nodes.remove(bp.nodes[name])
        node = bp.nodes.new("GeometryNodeGroup"); node.node_tree = cc
        node.label = label; node.name = label; node.location = (loc.x - 300, loc.y)
        bp.links.new(parts, node.inputs["parts"])
        for k, r in zip("abcd", rows):
            node.inputs[f"row {k}"].default_value = r
        for t in targets:
            bp.links.new(node.outputs["centre"], t)
    if path:
        bpy.ops.wm.save_mainfile(filepath=path)
        print("saved", path)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0] if argv and argv[0].endswith(".blend") else None)
