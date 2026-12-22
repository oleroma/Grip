"""Splits the part handles out of the three case rigs into one shared 'parts rig' (run once, on the latest
Grip.blend):

    python build_parts_rig.py <Grip.blend> <grip_controls repo>

- New armature 'parts rig' (scene and collection 'parts rig'): 'grip root' plus, per part handle (sticks, R2/R4,
  R1), the handle on a socket bone '<handle> socket'. Bone names stay the same, so saved shapes still load.
- Every variant's rest spot, constraint limits and widget for each handle is stored on the rig ('sockets', by
  variant index); grip_controls' parts_rig.place() puts the sockets there, moved by the board.
- Every driver that read a part bone of a case rig reads the parts rig. R2/R4 'button top' read the handle's
  world position; they now read it relative to its socket, so a board offset doesn't move the trigger twice.
- Handle labels: one set, in the parts rig, showing the value the part really gets (selector).
- The part bones and their xbox/dualsense labels leave the case rigs.
"""
import json
import os
import re
import sys

import bpy
from mathutils import Matrix

RIGS = {"case rig": 0, "case rig X xbox": 1, "case rig X dualsense": 2}   # rig -> variant index
HANDLES = ("R2 button top", "R2 arch", "R2 stopper", "R4 button top", "R4 arch", "R4 stopper",
           "StickR top", "StickR top radius", "StickR hole radius",
           "StickL top", "StickL top radius", "StickL hole radius",
           "R1 button X", "R1 button height")
BOARD_ROWS = {"R2": "right_trigger", "R4": "right_paddle1", "StickR": "right_stick", "StickL": "left_stick",
              "R1": "right_shoulder"}
LABEL_KEYS = {"arch": "trigger radius", "stopper": "stopper length", "top": "stick heght",
              "top radius": "stick top radius", "hole radius": "hole radius",
              "button X": "button front shift X", "button height": "bumper button height"}
PART_OF = {"R2": "R2", "R4": "R4", "StickR": "stick R", "StickL": "stick L", "R1": "R1L1"}
RIG = "parts rig"
SOCKET = " socket"
MECH = "mechanics (do not touch)"
SKIP_CON = {"name", "show_expanded", "active", "mute", "enabled", "influence", "is_valid", "is_override_data_editable",
            "error_location", "error_rotation", "owner_space", "target_space", "space_object", "space_subtarget"}


def group_of(bone):
    return bone.split(" ")[0]


def flat(m):
    return [v for row in m for v in row]


def capture(rig, length0):
    """{handle: spot} for one case rig."""
    out = {}
    for name in HANDLES:
        b, pb = rig.data.bones[name], rig.pose.bones[name]
        e = {"matrix": flat(b.matrix_local)}
        if b.parent is not None and b.parent.name in HANDLES:
            e["parent"] = b.parent.name
        cons = {}
        for c in pb.constraints:
            cons[c.name] = {p.identifier: (list(getattr(c, p.identifier)) if p.type == 'FLOAT' and p.is_array
                                           else getattr(c, p.identifier))
                            for p in c.bl_rna.properties
                            if p.type in ('FLOAT', 'BOOLEAN') and not p.is_readonly and p.identifier not in SKIP_CON}
        e["constraints"] = cons
        scale = list(pb.custom_shape_scale_xyz)
        if pb.use_custom_shape_bone_size:       # drawn at bone length: keep the variant's size on the new bone
            k = b.length / length0[name]
            scale = [s * k for s in scale]
        e["shape"] = {"object": pb.custom_shape.name if pb.custom_shape else None,
                      "custom_shape_scale_xyz": scale,
                      "custom_shape_translation": list(pb.custom_shape_translation),
                      "custom_shape_rotation_euler": list(pb.custom_shape_rotation_euler),
                      "use_custom_shape_bone_size": pb.use_custom_shape_bone_size,
                      "transform": pb.custom_shape_transform.name if pb.custom_shape_transform else None}
        out[name] = e
    return out


def override(window, scene, ob):
    vl = scene.view_layers[0]
    return dict(window=window, scene=scene, view_layer=vl, active_object=ob, object=ob,
                selected_objects=[ob], selected_editable_objects=[ob])


def edit_mode(window, scene, ob):
    window.scene = scene
    vl = scene.view_layers[0]
    vl.objects.active = ob
    ob.hide_set(False, view_layer=vl)
    ob.select_set(True, view_layer=vl)
    with bpy.context.temp_override(**override(window, scene, ob)):
        bpy.ops.object.mode_set(mode='EDIT')


def object_mode(window, scene, ob):
    with bpy.context.temp_override(**override(window, scene, ob)):
        bpy.ops.object.mode_set(mode='OBJECT')


def build_rig(window, src, scene):
    """The parts rig armature: grip root, sockets and handles, posed like `src` (GripV's case rig)."""
    arm = bpy.data.armatures.new(RIG)
    rig = bpy.data.objects.new(RIG, arm)
    coll = bpy.data.collections.new(RIG)
    scene.collection.children.link(coll)
    coll.objects.link(rig)
    arm.display_type = src.data.display_type
    for bc in src.data.collections:
        if bc.name.startswith(MECH) or any(b.name in HANDLES for b in bc.bones):
            new = arm.collections.new(bc.name)
            new.is_visible = bc.is_visible
    edit_mode(window, scene, rig)
    eb = arm.edit_bones
    sb = src.data.bones
    root = eb.new("grip root")
    root.head, root.tail = sb["grip root"].head_local, sb["grip root"].tail_local
    root.roll = 0.0
    root.matrix = sb["grip root"].matrix_local
    root.length = sb["grip root"].length
    for name in HANDLES:
        s = eb.new(name + SOCKET)
        s.head, s.tail, s.roll = (0, 0, 0), (0, 1, 0), 0.0
        h = eb.new(name)
        h.head, h.tail, h.roll = (0, 0, 0), (0, sb[name].length, 0), 0.0
        h.parent = s
    for name in HANDLES:
        parent = sb[name].parent
        if parent is not None and parent.name in HANDLES:
            eb[name + SOCKET].parent = eb[parent.name]
    object_mode(window, scene, rig)
    arm.collections[MECH].assign(arm.bones["grip root"])
    for name in HANDLES:
        arm.collections[MECH].assign(arm.bones[name + SOCKET])
        for bc in sb[name].collections:
            arm.collections[bc.name].assign(arm.bones[name])
        b, pb, spb = arm.bones[name], rig.pose.bones[name], src.pose.bones[name]
        b.hide_select = sb[name].hide_select
        b.show_wire = sb[name].show_wire
        b.color.palette = sb[name].color.palette
        pb.color.palette = spb.color.palette
        pb.rotation_mode = spb.rotation_mode
        pb.lock_location, pb.lock_rotation, pb.lock_scale = spb.lock_location, spb.lock_rotation, spb.lock_scale
        pb.lock_rotation_w = spb.lock_rotation_w
        pb.custom_shape_wire_width = spb.custom_shape_wire_width
        for k in spb.keys():
            pb[k] = spb[k]
        for c in spb.constraints:
            new = pb.constraints.new(c.type)
            new.name = c.name
            for p in c.bl_rna.properties:
                if not p.is_readonly and p.identifier not in ("name", "type"):
                    try:
                        setattr(new, p.identifier, getattr(c, p.identifier))
                    except (AttributeError, TypeError, ValueError):
                        pass
    return rig


def retarget_drivers(rig, sources):
    """Every driver variable that read a part bone of a case rig reads the parts rig; 'button top' world
    positions become relative to the socket."""
    bone_path = re.compile(r'pose\.bones\["([^"]+)"\]')
    count = 0
    for coll in (bpy.data.node_groups, bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.armatures):
        for idb in coll:
            ad = getattr(idb, "animation_data", None)
            if ad is None:
                continue
            for fc in ad.drivers:
                d = fc.driver
                hit = False
                for v in list(d.variables):
                    for t in v.targets:
                        if t.id is None or t.id.name not in sources:
                            continue
                        m = bone_path.search(t.data_path or "")
                        bone = t.bone_target or (m.group(1) if m else "")
                        if bone not in HANDLES:
                            continue
                        t.id = rig
                        hit = True
                        if v.type == 'TRANSFORMS' and t.transform_space == 'WORLD_SPACE' and \
                                t.transform_type.startswith("LOC"):
                            s = d.variables.new()
                            s.name = v.name + "_socket"
                            s.type = 'TRANSFORMS'
                            st = s.targets[0]
                            st.id, st.bone_target = rig, bone + SOCKET
                            st.transform_type, st.transform_space = t.transform_type, 'WORLD_SPACE'
                            # 'rest + (top - rest)' -> 'rest + (top - top_socket)'
                            d.expression = re.sub(r"\(\s*%s\s*-\s*[-0-9.e]+\s*\)" % v.name,
                                                  f"({v.name} - {s.name})", d.expression)
                count += hit
    return count


def label_tree(tree, bone):
    """Turns a label's driven value into the value the part really gets: selector -> Get Bundle Item."""
    ad = tree.animation_data
    if ad is not None:
        for fc in list(ad.drivers):
            ad.drivers.remove(fc)
    value = tree.nodes.get("value")
    to_string = next(n for n in tree.nodes if n.bl_idname == "FunctionNodeValueToString")
    loc = value.location.copy() if value is not None else to_string.location
    if value is not None:
        tree.nodes.remove(value)
    sel = tree.nodes.new("GeometryNodeGroup")
    sel.node_tree = bpy.data.node_groups["selector"]
    sel.inputs["part"].default_value = PART_OF[group_of(bone)]
    sel.location = (loc[0] - 400, loc[1])
    get = tree.nodes.new("NodeGetBundleItem")
    get.socket_type = 'FLOAT'
    get.name = get.label = "value"
    get.inputs["Path"].default_value = LABEL_KEYS[bone.split(" ", 1)[1]]
    get.location = (loc[0] - 180, loc[1])
    tree.links.new(sel.outputs[0], get.inputs["Bundle"])
    tree.links.new(get.outputs[0], to_string.inputs["Value"])


def labels(rig, scene, sources):
    """GripV's part labels become the parts rig's (following its bones); the others go."""
    coll = bpy.data.collections.new(RIG + " labels")
    scene.collection.children.link(coll)
    for src, idx in sources.items():
        for name in HANDLES:
            ob = bpy.data.objects.get(f"{src}: {name} label")
            if ob is None:
                continue
            tree = ob.modifiers[0].node_group if ob.modifiers else None
            if idx == 0:
                ob.name = f"{RIG}: {name} label"
                for c in ob.constraints:
                    if c.type == 'CHILD_OF':
                        c.target = rig
                for uc in list(ob.users_collection):
                    uc.objects.unlink(ob)
                coll.objects.link(ob)
                if tree is not None:
                    tree.name = f"{RIG}: {name} label"
                    label_tree(tree, name)
            else:
                bpy.data.objects.remove(ob)
                if tree is not None and tree.users == 0:
                    bpy.data.node_groups.remove(tree)
    return coll


def drop_part_bones(window, src_rig):
    scene = src_rig.users_scene[0]
    edit_mode(window, scene, src_rig)
    eb = src_rig.data.edit_bones
    for name in HANDLES:
        if name in eb:
            eb.remove(eb[name])
    object_mode(window, scene, src_rig)
    for bc in list(src_rig.data.collections):
        if not bc.bones:
            src_rig.data.collections.remove(bc)
    rest = json.loads(src_rig.get("rest_pose", "{}"))
    src_rig["rest_pose"] = json.dumps({k: v for k, v in rest.items() if k not in HANDLES})
    for key in ("part radii", "trigger groups", "trigger controls", "max press angle"):
        if key in src_rig:
            del src_rig[key]


def make_scene(window, src_scene):
    """Scene 'parts rig': the parts the handles shape, as the GripV rig scene links them."""
    scene = bpy.data.scenes.new(RIG)
    scene.unit_settings.system = src_scene.unit_settings.system
    scene.unit_settings.scale_length = src_scene.unit_settings.scale_length
    scene.unit_settings.length_unit = src_scene.unit_settings.length_unit
    skip = {"case rig", "case rig mock-up", "handle labels"}
    for c in src_scene.collection.children:
        if c.name in skip or c.name.startswith("basemesh"):
            continue
        scene.collection.children.link(c)
    window.scene = scene                  # a new scene's view layer gets its collections once shown
    src_vl, vl = src_scene.view_layers[0], scene.view_layers[0]

    def copy_layer(a, b):
        for ca in a.children:
            cb = b.children.get(ca.name)
            if cb is not None:
                cb.exclude, cb.hide_viewport = ca.exclude, ca.hide_viewport
                copy_layer(ca, cb)
    copy_layer(src_vl.layer_collection, vl.layer_collection)
    return scene


def workspace(window, scene, rig):
    """Workspace 'parts rig': a copy of 'GripV rig', pinned to the parts rig scene, Pose Mode."""
    src = bpy.data.workspaces.get("GripV rig")
    if src is None or RIG in bpy.data.workspaces:
        return
    before = set(bpy.data.workspaces)
    window.workspace = src
    with bpy.context.temp_override(window=window, workspace=src):
        bpy.ops.workspace.duplicate()
    new = (set(bpy.data.workspaces) - before).pop()
    new.name = RIG
    window.workspace = new
    window.scene = scene
    new.object_mode = 'POSE'


def main(blend, grip_controls):
    sys.path.insert(0, grip_controls)
    from grip_controls import parts_rig
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=True)
    window = bpy.context.window_manager.windows[0]
    home_ws, home_scene = window.workspace, window.scene
    sources = {n: i for n, i in RIGS.items() if n in bpy.data.objects}
    src = bpy.data.objects["case rig"]
    scene = make_scene(window, bpy.data.scenes["GripV rig"])
    rig = build_rig(window, src, scene)
    length0 = {n: src.data.bones[n].length for n in HANDLES}
    rig["sockets"] = json.dumps({str(i): capture(bpy.data.objects[n], length0) for n, i in sources.items()})
    rig["board rows"] = json.dumps({n: BOARD_ROWS[group_of(n)] for n in HANDLES})
    rig["rest_pose"] = json.dumps({n: {"loc": [0.0, 0.0, 0.0], "rot": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]}
                                   for n in HANDLES})
    for key in ("trigger groups", "trigger controls", "max press angle"):
        if key in src:
            rig[key] = src[key]
    print("drivers moved:", retarget_drivers(rig, set(sources)))
    labels(rig, scene, sources)
    for n in sources:
        drop_part_bones(window, bpy.data.objects[n])
    parts_rig.place(rig)
    vl = scene.view_layers[0]
    vl.objects.active = rig
    workspace(window, scene, rig)
    window.scene, window.workspace = home_scene, home_ws
    bpy.ops.wm.save_mainfile(filepath=blend)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0], argv[1])
