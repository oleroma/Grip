"""Case rig: the 'Case rig' panel of the Grip tab, for the rig scenes of Grip.blend ('GripV rig',
'GripX dualsense rig', 'GripX xbox rig'), and the rig workspaces of the same names.

The handles in the viewport are the controls: drag (G), turn (R) or scale (S) them, and Alt+G / Alt+R / Alt+S put
one back. This panel only adds what handles can't do: the 'use rig' switch, putting every handle back, shape
presets (.json), the R2/R4 press angle read-out and the GripV mock-up export. No sliders: the numbers are in the
parameter nodes. Drawing never writes.

Each rig scene has a workspace of the same name (pinned to it, mode Pose). Grip.blend makes the rig the active
object of its scene, so the tab opens it in Pose Mode; if another object was made active there, pick_rig (run by
sync.py after a workspace switch) picks the rig again. The Controller panel has buttons to go to the rig
workspaces and back.
"""
import json
import math
import os

import bpy

from . import resolve

USE_RIG = "use rig"
MOCK_COLL = "case rig mock-up"
SHAPE_TAG = "case rig shape"


def rig_obj(context):
    """The case rig armature of the scene shown (it carries the rest pose), or None."""
    return scene_rig(context.scene)


def scene_rig(scene):
    """The case rig armature of a scene, or None."""
    for ob in (scene.objects if scene is not None else []):
        if ob.type == 'ARMATURE' and "rest_pose" in ob:
            return ob
    return None


# ---------------------------------------------------------------- rig workspaces
def is_rig_workspace(name):
    """A rig workspace is named after its rig scene: '<variant> ... rig' ('GripV rig', 'GripX xbox rig')."""
    variant = resolve.variant_for_scene(name)
    return variant is not None and name != variant


def rig_workspaces(variant):
    """The rig workspaces of a variant that are in the file, sorted by name."""
    return sorted((ws for ws in bpy.data.workspaces
                   if is_rig_workspace(ws.name) and resolve.variant_for_scene(ws.name) == variant),
                  key=lambda ws: ws.name)


def rig_workspace_label(ws):
    """'GripX xbox rig' -> 'xbox rig', 'GripV rig' -> 'GripV rig': short enough for a row of buttons."""
    words = ws.name.split(" ")
    return " ".join(words[1:]) if len(words) > 2 else ws.name


def pick_rig(window):
    """In a rig workspace with mode Pose, makes the scene's rig the active object and puts it in Pose Mode, when
    another object was left active (Blender then can't enter the workspace's mode). Returns True when it changed
    something. Never raises."""
    try:
        ws, scene, vl = window.workspace, window.scene, window.view_layer
        if ws is None or ws.object_mode != 'POSE' or not is_rig_workspace(ws.name) or not resolve.is_grip_file():
            return False
        rig = scene_rig(scene)
        if rig is None or vl is None or rig.name not in vl.objects or not rig.visible_get(view_layer=vl):
            return False
        active = vl.objects.active
        if active == rig and rig.mode == 'POSE':
            return False
        override = {"scene": scene, "view_layer": vl}
        if isinstance(window, bpy.types.Window):
            override["window"] = window
        if active is not None and active != rig and active.mode != 'OBJECT':
            with bpy.context.temp_override(**override, active_object=active, object=active):
                bpy.ops.object.mode_set(mode='OBJECT')
        rig.select_set(True, view_layer=vl)
        vl.objects.active = rig
        with bpy.context.temp_override(**override, active_object=rig, object=rig):
            bpy.ops.object.mode_set(mode='POSE')
        return True
    except Exception as e:
        print(f"Grip Controls: could not pick the case rig: {e}")
        return False


def rest_pose(rig):
    return json.loads(rig.get("rest_pose", "{}"))


def apply_pose(rig, pose):
    for pb in rig.pose.bones:
        e = pose.get(pb.name)
        if e is None:
            continue
        pb.location = e["loc"]
        pb.rotation_euler = e["rot"]
        if "scale" in e:
            pb.scale = e["scale"]
        for k, v in e.items():
            if k not in ("loc", "rot", "scale") and k in pb:
                pb[k] = v
    rig.update_tag()


def current_pose(rig):
    pose = {}
    for pb in rig.pose.bones:
        if pb.bone.collections and pb.bone.collections[0].name.startswith("mechanics"):
            continue
        e = {"loc": list(pb.location), "rot": list(pb.rotation_euler), "scale": list(pb.scale)}
        for k in pb.keys():
            if isinstance(pb[k], float):
                e[k] = float(pb[k])
        pose[pb.name] = e
    return pose


# ---------------------------------------------------------------- press angle (read-out only)
def _control(rig, part):
    groups = json.loads(rig.get("trigger groups", "{}"))
    ctrls = json.loads(rig.get("trigger controls", "{}"))
    tree = bpy.data.node_groups.get(groups.get(part, f"GripV {part} parameters"))
    return tree.nodes.get(ctrls.get(part, "button top control")) if tree is not None else None


# 'trigger parameters' bundle item -> constructor input, where the names differ
_TRIGGER_INPUT = {"trigger top bevel": "top bevel", "trigger height": "height"}


def _value(socket, style=None, depth=0):
    """What a 'button top control' input really gets. Since the '(rig)' groups read the manual group live, most
    inputs are linked: from 'manual values' (a Separate Bundle on the manual bundle: read the manual
    'trigger parameters' node), from a handle move (Value node) or from a Math node adding the two. None when it
    can't tell (say a short / long menu picks the trigger)."""
    if not socket.is_linked:
        return socket.default_value
    if depth > 8:
        return None
    src = socket.links[0].from_node
    out = socket.links[0].from_socket
    if src.bl_idname == "ShaderNodeValue":
        return src.outputs[0].default_value
    if src.bl_idname == "ShaderNodeMath" and src.operation in ("ADD", "MULTIPLY"):
        a, b = (_value(i, style, depth + 1) for i in src.inputs[:2])
        if a is None or b is None:
            return None
        return a + b if src.operation == "ADD" else a * b
    if src.bl_idname == "NodeSeparateBundle":
        feed = src.inputs[0].links[0].from_node if src.inputs[0].is_linked else None
        tree = getattr(feed, "node_tree", None)
        if feed is not None and feed.bl_idname == "NodeGroupInput":   # '<group> (rig)' gets '<group>'s bundle
            name = socket.node.id_data.name
            tree = bpy.data.node_groups.get(name[:-len(" (rig)")]) if name.endswith(" (rig)") else None
        if tree is not None:
            node, _problem = resolve.find_constructor(tree, "trigger parameters", style)
            name = _TRIGGER_INPUT.get(out.name, out.name)
            if node is not None and name in node.inputs:
                return _value(node.inputs[name], style, depth + 1)
    return None


def press_angle(rig, part):
    """Angle (deg) between the press face normal and the way the face travels when pressed (the arch tangent at
    the face). Same arch fit as the node group 'trigger top solve'. None when the trigger has no rig control."""
    node = _control(rig, part)
    if node is None:
        return None
    style = rig.get("style")

    def g(n):
        v = _value(node.inputs[n], style)      # the live value; else the value stored on the control
        return float(node.inputs[n].default_value if v is None else v)
    R, tb, h, bro, ph, xo = g("arch radius"), g("top bevel"), g("height"), g("button radius offset"), \
        g("button pressed height"), g("x offset")
    N = node.inputs["face normal"].default_value
    ln = math.sqrt(sum(c * c for c in N)) or 1.0
    N = [c / ln for c in N]
    smd_ob = node.inputs["SMD button"].default_value
    if smd_ob is None:
        return None
    smd = smd_ob.matrix_world.translation
    top = node.inputs["button top"].default_value
    d = [top[0] - smd[0], top[1] - smd[1], top[2] - (smd[2] - 1.6 - ph)]
    dxy2 = d[0] ** 2 + d[1] ** 2
    phi = math.atan2(d[1], d[0])
    rho = R - h / 2
    rot = phi - math.atan2(math.sqrt(max(dxy2 - xo * xo, 0.0)), xo)
    a = 0.0
    for _ in range(8):
        c, s_ = math.cos(rot), math.sin(rot)
        n = (c * N[0] + s_ * N[1], -s_ * N[0] + c * N[1], N[2])        # rz(-rot) N, trigger frame
        qx = xo + tb * n[0]
        qy = math.sqrt(max(dxy2 - qx ** 2, 0.0))
        U = qy - tb * n[1] + bro
        V = d[2] - tb * n[2]
        W = max(math.hypot(U, V), 1e-6)
        xx = (R * R - rho * rho + W * W) / (2 * W)
        yy = math.sqrt(max(R * R - xx * xx, 0.0))
        cy = (xx * U - yy * V) / W
        cz = (xx * V + yy * U) / W
        a = math.atan2(U - cy, cz - V)
        rot = phi - math.atan2(qy, qx)
    c, s_ = math.cos(rot), math.sin(rot)
    n = (c * N[0] + s_ * N[1], -s_ * N[0] + c * N[1], N[2])
    cosang = n[1] * math.cos(a) + n[2] * math.sin(a)                   # . the arch tangent rx(a) Y
    return math.degrees(math.acos(max(-1.0, min(1.0, cosang))))


# ---------------------------------------------------------------- operators
class GRIP_OT_open_workspace(bpy.types.Operator):
    bl_idname = "grip.open_workspace"
    bl_label = "Open workspace"
    bl_description = "Switch to this workspace (a rig workspace opens its rig scene in Pose Mode)"
    bl_options = {'INTERNAL'}
    workspace: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        if is_rig_workspace(properties.workspace):
            return f"Open the {properties.workspace} workspace: its rig scene in Pose Mode, ready to drag handles"
        return f"Back to the {properties.workspace} workspace"

    def execute(self, context):
        ws = bpy.data.workspaces.get(self.workspace)
        if ws is None or context.window is None:
            self.report({'WARNING'}, f"No workspace '{self.workspace}' in this file")
            return {'CANCELLED'}
        context.window.workspace = ws
        return {'FINISHED'}


class GRIP_OT_rig_reset_all(bpy.types.Operator):
    bl_idname = "grip.rig_reset_all"
    bl_label = "Back to original"
    bl_description = "Put every handle of this scene's case rig back to rest: the grip, triggers, sticks and bumpers become the original"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return rig_obj(context) is not None

    def execute(self, context):
        rig = rig_obj(context)
        apply_pose(rig, rest_pose(rig))
        return {'FINISHED'}


class GRIP_OT_rig_save_shape(bpy.types.Operator):
    bl_idname = "grip.rig_save_shape"
    bl_label = "Save shape"
    bl_description = "Write every handle's position to a .json file (a shape preset)"
    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return rig_obj(context) is not None

    def invoke(self, context, event):
        self.filepath = bpy.path.abspath("//grip_shape.json") if bpy.data.filepath else "grip_shape.json"
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        rig = rig_obj(context)
        with open(self.filepath, "w") as f:
            json.dump({SHAPE_TAG: 1, "rig": rig.name, "handles": current_pose(rig)}, f, indent=1)
        self.report({'INFO'}, "Saved " + self.filepath)
        return {'FINISHED'}


class GRIP_OT_rig_load_shape(bpy.types.Operator):
    bl_idname = "grip.rig_load_shape"
    bl_label = "Load shape"
    bl_description = "Put the handles where a saved shape preset (.json) says"
    bl_options = {'REGISTER', 'UNDO'}
    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.json", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return rig_obj(context) is not None

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            with open(self.filepath) as f:
                data = json.load(f)
            pose = data["handles"]
        except (OSError, ValueError, KeyError) as e:
            self.report({'ERROR'}, f"Not a shape preset: {e}")
            return {'CANCELLED'}
        apply_pose(rig_obj(context), pose)
        return {'FINISHED'}


class GRIP_OT_rig_export_mockup(bpy.types.Operator):
    bl_idname = "grip.rig_export_mockup"
    bl_label = "Export mock-up STLs"
    bl_description = "Write mockup_top.stl and mockup_bottom.stl (the grip as one solid, split like the case)"
    directory: bpy.props.StringProperty(subtype='DIR_PATH')

    @classmethod
    def poll(cls, context):
        return bpy.data.collections.get(MOCK_COLL) is not None

    def invoke(self, context, event):
        self.directory = bpy.path.abspath("//mockup/") if bpy.data.filepath else ""
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        coll = bpy.data.collections[MOCK_COLL]
        was = coll.hide_viewport
        coll.hide_viewport = False
        os.makedirs(self.directory, exist_ok=True)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        written = []
        try:
            for name in ("mock-up top", "mock-up bottom"):
                ob = bpy.data.objects[name]
                for o in context.view_layer.objects:
                    o.select_set(False)
                ob.hide_set(False)
                ob.select_set(True)
                context.view_layer.objects.active = ob
                path = os.path.join(self.directory, name.replace("mock-up ", "mockup_") + ".stl")
                bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, apply_modifiers=True)
                written.append(path)
        finally:
            coll.hide_viewport = was
        self.report({'INFO'}, "Wrote " + ", ".join(written))
        return {'FINISHED'}


# ---------------------------------------------------------------- panel
class VIEW3D_PT_grip_case_rig(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Grip"
    bl_label = "Case rig"

    @classmethod
    def poll(cls, context):
        try:
            return resolve.is_grip_file() and rig_obj(context) is not None
        except Exception:
            return False

    def draw(self, context):
        layout = self.layout
        try:
            rig = rig_obj(context)
            socket = resolve.global_socket(USE_RIG)
            box = layout.box()
            if socket is None:
                box.label(text="This Grip.blend has no 'use rig' switch", icon='ERROR')
            else:
                on = bool(socket.default_value)
                box.prop(socket, "default_value", text="Use rig", toggle=True,
                         icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT')
                box.label(text="On: the grip follows the handles" if on else "Off: exactly as modelled", icon='INFO')
            col = layout.column(align=True)
            col.label(text="Drag the handles: G move, R turn, S scale")
            col.label(text="Alt+G / Alt+R / Alt+S put one back")
            layout.operator(GRIP_OT_rig_reset_all.bl_idname, icon='LOOP_BACK')
            row = layout.row(align=True)
            row.operator(GRIP_OT_rig_save_shape.bl_idname, icon='EXPORT')
            row.operator(GRIP_OT_rig_load_shape.bl_idname, icon='IMPORT')

            if "R2 button top" in rig.pose.bones:
                lim = float(rig.get("max press angle", 30.0))
                box = layout.box()
                box.label(text="Press angle (face vs the way the button moves)")
                for part in ("R2", "R4"):
                    ang = press_angle(rig, part)
                    if ang is None:
                        continue
                    row = box.row()
                    row.alert = ang > lim
                    row.label(text=f"{part}: {ang:.0f} deg" + ("  too steep" if ang > lim else ""),
                              icon='ERROR' if ang > lim else 'CHECKMARK')
                box.prop(rig, '["max press angle"]', text="Warn above (deg)")

            coll = bpy.data.collections.get(MOCK_COLL)
            if coll is not None and coll.name in {c.name for c in rig.users_collection[0].children}:
                box = layout.box()
                box.label(text="Mock-up print")
                box.prop(coll, "hide_viewport", text="Hide mock-up (faster posing)", toggle=True)
                box.operator(GRIP_OT_rig_export_mockup.bl_idname, icon='EXPORT')
        except Exception as e:
            layout.label(text=f"Could not draw: {e}", icon='ERROR')


def draw_workspace_buttons(layout, context):
    """Controller panel: buttons to the variant's rig workspaces, or back from one. Draws nothing when the file
    has no rig workspaces."""
    ws = getattr(context, "workspace", None)
    if ws is None or context.scene is None:
        return
    if is_rig_workspace(ws.name):
        variant = resolve.variant_for_scene(ws.name)
        if variant in bpy.data.workspaces:
            op = layout.operator(GRIP_OT_open_workspace.bl_idname, text=f"Back to {variant}", icon='BACK')
            op.workspace = variant
        return
    variant = resolve.variant_for_scene(context.scene.name)
    rigs = rig_workspaces(variant) if variant else []
    if not rigs:
        return
    row = layout.row(align=True)
    for rws in rigs:
        op = row.operator(GRIP_OT_open_workspace.bl_idname, text=rig_workspace_label(rws), icon='ARMATURE_DATA')
        op.workspace = rws.name


classes = (GRIP_OT_open_workspace, GRIP_OT_rig_reset_all, GRIP_OT_rig_save_shape, GRIP_OT_rig_load_shape, GRIP_OT_rig_export_mockup,
           VIEW3D_PT_grip_case_rig)
