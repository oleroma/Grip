"""Case rig controls: 3D view sidebar (N) > Case rig tab (scene 'GripV rig').

Lives in Grip.blend as the text block 'case_rig_ui.py' (registers on load when Python is allowed for the
file; otherwise open it in the Text Editor and press Run Script). The handles and their drivers work
without it; the panel only adds sliders, resets, shape presets, the press-angle readout and the mock-up.
"""
import json
import math
import os

import bpy

RIG = "case rig"
MOCK_COLL = "case rig mock-up"
USE_RIG = "use rig"

# (bone, title, [(kind, index, label), ...])  kind: loc = pose location (mm), rot = rotation, prop = custom property
GRIP = [
    ("palm swell", "Palm swell", [("loc", 1, "out / in"), ("loc", 0, "along A"), ("loc", 2, "along B")]),
    ("fin middle handle", "Middle finger fin", [("loc", 1, "out / in"), ("loc", 0, "sideways")]),
    ("fin ring handle", "Ring finger fin", [("loc", 1, "out / in"), ("loc", 0, "sideways")]),
    ("fin pinky handle", "Pinky fin", [("loc", 1, "out / in"), ("loc", 0, "sideways")]),
    ("stand handle", "Handle end (stand)", [("loc", 1, "out / in"), ("loc", 0, "sideways")]),
    ("thenar surface", "Thumb base (thenar)", [("loc", 2, "out / in"), ("loc", 0, "along A"), ("loc", 1, "along B")]),
    # GripX (DualSense style)
    ("handle tip", "Handle end", [("loc", 0, "splay out / in"), ("loc", 2, "swing forward / back"),
                                  ("loc", 1, "longer / shorter")]),
    ("handle front", "Handle front face", [("rot", 0, "tilt forward / back")]),
    ("handle width", "Handle width", [("loc", 2, "wider / narrower")]),
]
BUTTONS = [
    (p + " button top", p + " trigger", [("loc", 0, "across the face"), ("loc", 1, "out toward the finger"),
                                          ("loc", 2, "up toward the face buttons"), ("prop", "arch radius", "arch radius"),
                                          ("rot", 0, "tilt change"), ("rot", 2, "sideways tilt change")])
    for p in ("R2", "R4")
]


PARTS = [(n, n.replace("StickR", "Right stick").replace("StickL", "Left stick"), [("ui", None, "")])
         for n in ("StickR top", "StickR top edge", "StickR hole edge", "StickL top", "StickL top edge",
                   "StickL hole edge", "R1 button")]


def rig_obj():
    """The case rig of the scene you are in ('case rig' in GripV rig, 'case rig X dualsense' / 'case rig X xbox' in the GripX rigs)."""
    sc = bpy.context.scene
    for o in (sc.objects if sc else []):
        if o.type == "ARMATURE" and "rest_pose" in o:
            return o
    return bpy.data.objects.get(RIG)


def use_rig_socket():
    g = bpy.data.node_groups.get("global")
    n = g.nodes.get("global parameters") if g else None
    return n.inputs.get(USE_RIG) if n else None


def rest_pose(rig):
    return json.loads(rig.get("rest_pose", "{}"))


def apply_pose(rig, P):
    for pb in rig.pose.bones:
        e = P.get(pb.name)
        if e is None:
            continue
        pb.location = e["loc"]
        pb.rotation_euler = e["rot"]
        for k, v in e.items():
            if k not in ("loc", "rot") and k in pb:
                pb[k] = v
    rig.update_tag()


def current_pose(rig):
    P = {}
    for pb in rig.pose.bones:
        if pb.bone.collections and pb.bone.collections[0].name.startswith("mechanics"):
            continue
        e = {"loc": list(pb.location), "rot": list(pb.rotation_euler)}
        for k in pb.keys():
            if isinstance(pb[k], float):
                e[k] = float(pb[k])
        P[pb.name] = e
    return P


# ---------------------------------------------------------------- press angle (read-out only)
def _control(part):
    groups = json.loads(rig_obj().get("trigger groups", "{}"))
    ctrls = json.loads(rig_obj().get("trigger controls", "{}"))
    return bpy.data.node_groups[groups.get(part, f"GripV {part} parameters")].nodes[
        ctrls.get(part, "button top control")]


def press_angle(part):
    """Angle (deg) between the press face normal and the direction the face travels when pressed (the
    arch tangent at the face). Same arch fit as the 'trigger top solve' node group."""
    node = _control(part)
    g = lambda n: float(node.inputs[n].default_value)  # noqa: E731
    R, tb, h, bro, ph, xo = g("arch radius"), g("top bevel"), g("height"), g("button radius offset"), \
        g("button pressed height"), g("x offset")
    N = node.inputs["face normal"].default_value
    ln = math.sqrt(sum(c * c for c in N)) or 1.0
    N = [c / ln for c in N]
    smd = node.inputs["SMD button"].default_value.matrix_world.translation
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
class CASERIG_OT_reset_all(bpy.types.Operator):
    bl_idname = "caserig.reset_all"
    bl_label = "Back to original GripV"
    bl_description = "Put every handle back to rest: the grip and the R2/R4 triggers become the original GripV"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        rig = rig_obj()
        apply_pose(rig, rest_pose(rig))
        return {"FINISHED"}


class CASERIG_OT_reset_one(bpy.types.Operator):
    bl_idname = "caserig.reset_one"
    bl_label = "Reset"
    bl_description = "Put this handle back to rest (original GripV)"
    bl_options = {"REGISTER", "UNDO"}
    bone: bpy.props.StringProperty()

    def execute(self, context):
        rig = rig_obj()
        apply_pose(rig, {self.bone: rest_pose(rig)[self.bone]})
        return {"FINISHED"}


class CASERIG_OT_select(bpy.types.Operator):
    bl_idname = "caserig.select"
    bl_label = "Select"
    bl_description = "Select this handle in the viewport (then G to drag it)"
    bone: bpy.props.StringProperty()

    def execute(self, context):
        rig = rig_obj()
        if context.mode != "POSE":
            for o in context.view_layer.objects:
                o.select_set(False)
            rig.hide_set(False)
            rig.select_set(True)
            context.view_layer.objects.active = rig
            bpy.ops.object.mode_set(mode="POSE")
        for pb in rig.pose.bones:
            pb.select = False
        pb = rig.pose.bones[self.bone]
        pb.select = True
        rig.data.bones.active = pb.bone
        return {"FINISHED"}


class CASERIG_OT_save_shape(bpy.types.Operator):
    bl_idname = "caserig.save_shape"
    bl_label = "Save shape"
    bl_description = "Write every handle's position to a .json file (a shape preset)"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def invoke(self, context, event):
        self.filepath = bpy.path.abspath("//grip_shape.json") if bpy.data.filepath else "grip_shape.json"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        with open(self.filepath, "w") as f:
            json.dump({"case rig shape": 1, "handles": current_pose(rig_obj())}, f, indent=1)
        self.report({"INFO"}, "saved " + self.filepath)
        return {"FINISHED"}


class CASERIG_OT_load_shape(bpy.types.Operator):
    bl_idname = "caserig.load_shape"
    bl_label = "Load shape"
    bl_description = "Put the handles where a saved shape preset (.json) says"
    bl_options = {"REGISTER", "UNDO"}
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        with open(self.filepath) as f:
            P = json.load(f)["handles"]
        apply_pose(rig_obj(), P)
        return {"FINISHED"}


class CASERIG_OT_export_mockup(bpy.types.Operator):
    bl_idname = "caserig.export_mockup"
    bl_label = "Export mock-up STLs"
    bl_description = "Write mockup_top.stl and mockup_bottom.stl (the grip as one solid, split like the case)"
    directory: bpy.props.StringProperty(subtype="DIR_PATH")

    def invoke(self, context, event):
        self.directory = bpy.path.abspath("//mockup/") if bpy.data.filepath else ""
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        coll = bpy.data.collections[MOCK_COLL]
        was = coll.hide_viewport
        coll.hide_viewport = False
        os.makedirs(self.directory, exist_ok=True)
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        written = []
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
        coll.hide_viewport = was
        self.report({"INFO"}, "wrote " + ", ".join(written))
        return {"FINISHED"}


# ---------------------------------------------------------------- panels
def draw_bones(layout, rig, spec):
    for bone, title, rows in spec:
        pb = rig.pose.bones.get(bone)
        if pb is None:
            continue
        box = layout.box()
        head = box.row(align=True)
        head.label(text=title)
        head.operator("caserig.select", text="", icon="RESTRICT_SELECT_OFF").bone = bone
        head.operator("caserig.reset_one", text="", icon="LOOP_BACK").bone = bone
        col = box.column(align=True)
        for kind, idx, label in rows:
            if kind == "loc":
                col.prop(pb, "location", index=idx, text=label + " (mm)")
            elif kind == "ui":                              # labels stored on the bone: {axis: parameter}
                for i, lab in json.loads(pb.get("ui", "{}")).items():
                    col.prop(pb, "location", index=int(i), text=lab + " change (mm)")
            elif kind == "rot":
                col.prop(pb, "rotation_euler", index=idx, text=label)
            else:
                col.prop(pb, f'["{idx}"]', text=label + " (mm)")


class CASERIG_PT_controls(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Case rig"
    bl_label = "Case rig"

    @classmethod
    def poll(cls, context):
        return rig_obj() is not None

    def draw(self, context):
        lay = self.layout
        s = use_rig_socket()
        if s is not None:
            box = lay.box()
            v = rig_obj().get("variant", "GripV")
            box.prop(s, "default_value", text=f"Use rig ({v} follows the handles)", toggle=True,
                     icon="CHECKBOX_HLT" if s.default_value else "CHECKBOX_DEHLT")
            if not s.default_value:
                box.label(text=f"Off: {v} is exactly as modelled", icon="INFO")
        lay.label(text="Drag a handle with G, or use the sliders.")
        lay.operator("caserig.reset_all", icon="LOOP_BACK")
        row = lay.row(align=True)
        row.operator("caserig.save_shape", icon="EXPORT")
        row.operator("caserig.load_shape", icon="IMPORT")


class CASERIG_PT_shape(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Case rig"
    bl_label = "Grip shape"
    bl_parent_id = "CASERIG_PT_controls"

    def draw(self, context):
        draw_bones(self.layout, rig_obj(), GRIP)


class CASERIG_PT_buttons(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Case rig"
    bl_label = "R2 / R4 triggers"
    bl_parent_id = "CASERIG_PT_controls"

    def draw(self, context):
        lay = self.layout
        lay.label(text="Handle = centre of the press face, arrow = where it faces")
        lay.label(text="G moves the ball, R rotates it (R X X / R Z Z); Alt+G / Alt+R = original")
        rig = rig_obj()
        lim = float(rig.get("max press angle", 30.0))
        box = lay.box()
        box.label(text="Press angle = face vs the way the button moves")
        for part in ("R2", "R4"):
            try:
                ang = press_angle(part)
            except Exception:
                continue
            row = box.row()
            row.alert = ang > lim
            row.label(text=f"{part}: {ang:.0f} deg" + ("  TOO STEEP" if ang > lim else "  ok"),
                      icon="ERROR" if ang > lim else "CHECKMARK")
        box.prop(rig, '["max press angle"]', text="max press angle (deg)")
        draw_bones(lay, rig, BUTTONS)


class CASERIG_PT_parts(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Case rig"
    bl_label = "Sticks and bumpers"
    bl_parent_id = "CASERIG_PT_controls"

    @classmethod
    def poll(cls, context):
        r = rig_obj()
        return r is not None and "StickR top" in r.pose.bones

    def draw(self, context):
        draw_bones(self.layout, rig_obj(), PARTS)


class CASERIG_PT_mockup(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Case rig"
    bl_label = "Mock-up print"
    bl_parent_id = "CASERIG_PT_controls"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):            # the mock-up is GripV's for now
        r = rig_obj()
        return r is not None and r.get("variant", "GripV") == "GripV"

    def draw(self, context):
        c = bpy.data.collections.get(MOCK_COLL)
        if c is not None:
            self.layout.prop(c, "hide_viewport", text="Hide mock-up (faster posing)", toggle=True)
        self.layout.operator("caserig.export_mockup", icon="EXPORT")


CLASSES = (CASERIG_OT_reset_all, CASERIG_OT_reset_one, CASERIG_OT_select, CASERIG_OT_save_shape,
           CASERIG_OT_load_shape, CASERIG_OT_export_mockup, CASERIG_PT_controls, CASERIG_PT_shape,
           CASERIG_PT_buttons, CASERIG_PT_parts, CASERIG_PT_mockup)


def register():
    for c in CLASSES:
        old = getattr(bpy.types, c.__name__, None)
        if old is not None:
            try:
                bpy.utils.unregister_class(old)
            except Exception:
                pass
        bpy.utils.register_class(c)


register()
