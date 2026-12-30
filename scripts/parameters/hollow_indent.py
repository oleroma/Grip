"""Give the hollow case with an indent an even wall, and add its STLs and print plates.

    blender -b --python scripts/parameters/hollow_indent.py -- blender/Grip.blend

Run it after pattern_fill.py, with Combi Export, Orca 3MF and Blender Tracking enabled.

1. `indent`: its second grid, the inner wall, was the pattern field plus `shell thickness`. That field is not a real
   distance around the pockets, so the wall came out uneven. Now the outer field is trimmed to the case, and the new
   group `even offset` moves that surface inwards by `shell thickness`, measured straight through the wall.
   The old inner wall nodes stay in the group, unused.
2. GripV "Case hollow" preset: also exports `pattern fill` = indent, as case_*_hollow_indent*.stl.
3. GripV hollow case projects: a plate with the indent for every plate that has a hollow case half.

Saving the file writes tracking.json and the preset JSON files again (the add-ons' save handlers).
"""
import os
import sys

import bpy

EVEN_OFFSET = "even offset"
SCENE = "GripV"
PRESET, PATTERN = "Case hollow", "pattern fill"
PROJECT_PREFIX = "GripV_case_hollow"
PLAIN, INDENTED = "_hollow", "_hollow_indent"


def even_offset():
    """Read the grid `Distance` further out, along its gradient: 0 where the surface is exactly that far away."""
    t = bpy.data.node_groups.new(EVEN_OFFSET, "GeometryNodeTree")
    t.description = "Moves the surface of a grid inwards by Distance, also when its values are not real distances"
    grid = t.interface.new_socket("Grid", in_out="INPUT", socket_type="NodeSocketFloat")
    grid.structure_type = "GRID"
    distance = t.interface.new_socket("Distance", in_out="INPUT", socket_type="NodeSocketFloat")
    distance.subtype = "DISTANCE"
    value = t.interface.new_socket("Value", in_out="OUTPUT", socket_type="NodeSocketFloat")
    grid.description = "Grid whose surface is at 0, negative inside"
    distance.description = "How far the surface moves inwards"
    value.description = "Field that is 0 on the moved surface"

    def node(kind, x, y, label="", **settings):
        n = t.nodes.new(kind)
        n.location, n.label = (x, y), label
        for key, setting in settings.items():
            setattr(n, key, setting)
        return n

    source = node("NodeGroupInput", -900, 0)
    gradient = node("GeometryNodeGridGradient", -680, 120)
    direction = node("GeometryNodeSampleGrid", -480, 120, "way out of the wall", data_type="VECTOR")
    unit = node("ShaderNodeVectorMath", -280, 120, operation="NORMALIZE")
    step = node("ShaderNodeVectorMath", -80, 120, operation="SCALE")
    position = node("GeometryNodeInputPosition", -80, -60)
    outwards = node("ShaderNodeVectorMath", 120, 120, "step outwards", operation="ADD")
    moved = node("GeometryNodeSampleGrid", 320, 0, data_type="FLOAT")
    result = node("NodeGroupOutput", 520, 0)

    t.links.new(source.outputs["Grid"], gradient.inputs[0])
    t.links.new(gradient.outputs[0], direction.inputs["Grid"])
    t.links.new(direction.outputs[0], unit.inputs[0])
    t.links.new(unit.outputs[0], step.inputs[0])
    t.links.new(source.outputs["Distance"], step.inputs["Scale"])
    t.links.new(step.outputs[0], outwards.inputs[0])
    t.links.new(position.outputs[0], outwards.inputs[1])
    t.links.new(source.outputs["Grid"], moved.inputs["Grid"])
    t.links.new(outwards.outputs[0], moved.inputs["Position"])
    t.links.new(moved.outputs[0], result.inputs[0])
    return t


def indent():
    t = bpy.data.node_groups["indent"]
    n = t.nodes
    trim = n.new("ShaderNodeMath")
    trim.operation, trim.label = "MAXIMUM", "trim to the case"
    trim.location = (3500, -1300)
    t.links.new(n["Math"].outputs[0], trim.inputs[0])
    t.links.new(n["Sample Grid"].outputs[0], trim.inputs[1])
    offset = n.new("GeometryNodeGroup")
    offset.node_tree = even_offset()
    offset.name = EVEN_OFFSET
    offset.location = (3700, -1300)
    t.links.new(trim.outputs[0], offset.inputs["Grid"])
    t.links.new(n["shell outputs.001"].outputs["shell thickness"], offset.inputs["Distance"])
    inner_wall = n["Group Output"].inputs[2]
    t.links.remove(inner_wall.links[0])
    t.links.new(offset.outputs[0], inner_wall)
    broken = [link.to_node.name for tree in (t, offset.node_tree) for link in tree.links if not link.is_valid]
    if broken:
        raise SystemExit(f"Links that don't work, into: {broken}")


def export_preset(scene):
    from bl_ext.extensions.combi_export import data
    from bl_ext.extensions.combi_export.common import raw_edits
    setup = data.copy_setup_to_dict(scene)
    preset = next(p for p in setup["presets"] if p["name"] == PRESET)
    case = next(c for c in preset["collections"] if c["collection_name"] == "case")
    pattern = next(i for g in case["nodegroups"] for node in g["nodes"] for i in node["inputs"] if i["name"] == PATTERN)
    pattern["values"].append(dict(pattern["values"][0], value_menu="indent", use_tag=True, tag="*"))
    uids = [p.uid for p in scene.batch_stl_presets]
    with raw_edits():
        scene.batch_stl_presets.clear()
        for saved, uid in zip(setup["presets"], uids):
            new = scene.batch_stl_presets.add()
            data.paste_preset_from_dict(new, saved)
            new.uid = uid


def print_plates(scene):
    from bl_ext.extensions.orca_3mf import props
    for project in scene.orca_reload.projects:
        if not project.name.startswith(PROJECT_PREFIX):
            continue
        plates = [props.to_dict(plate) for plate in project.plates]
        for plate in plates:
            if not any(PLAIN in part["path"] for part in plate["parts"]):
                continue                # the middle plate has no pattern
            for part in plate["parts"]:
                part["path"] = part["path"].replace(PLAIN, INDENTED)
                part["name"] = part["name"].replace(PLAIN, INDENTED)
            props.from_dict(project.plates.add(), plate)
        print(project.name, [part.path for plate in project.plates for part in plate.parts])


def main():
    path = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    if EVEN_OFFSET in bpy.data.node_groups:
        raise SystemExit(f"{path} already has {EVEN_OFFSET!r}.")
    scene = bpy.data.scenes[SCENE]
    indent()
    export_preset(scene)
    print_plates(scene)
    bpy.ops.wm.save_mainfile(filepath=path)
    print("saved", path)


if __name__ == "__main__":
    main()
