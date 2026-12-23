"""The Grip tab in the 3D Viewport sidebar: panels, the match operator and the preferences.

Panels draw the real node input sockets, so an edit is a node edit: undo works and blender_tracking records it.
Drawing never writes and never raises; anything that cannot be found is shown as a greyed row.
"""
import functools

import bpy

from . import layers, release, resolve, rig, sync
from .resolve import Field, Selector

HINT_PREVIEW = "Keep both low while editing; the export presets raise them."


def safe_draw(draw):
    """Wraps a draw method so an unexpected error becomes a line in the panel instead of a traceback."""
    @functools.wraps(draw)
    def wrapper(self, context):
        try:
            draw(self, context)
        except Exception as e:
            self.layout.label(text=f"Could not draw: {e}", icon='ERROR')
    return wrapper


def safe_poll(test):
    try:
        return bool(test())
    except Exception:
        return False


def greyed(layout, text, icon='NONE'):
    row = layout.row()
    row.enabled = False
    row.label(text=text, icon=icon)


def split_row(layout):
    """A label column and a value column, like property split. Returns (label row, value layout)."""
    split = layout.split(factor=0.4, align=True)
    split.use_property_split = False
    label = split.row()
    label.alignment = 'RIGHT'
    return label, split


def draw_field(layout, field):
    """One input: an editable socket, or a greyed line when it is linked or missing.

    The label is a flat button whose tooltip is the input's description, so the tooltips written into the file
    show here too.
    """
    if field.socket is None:
        greyed(layout, f"{field.label}: {field.problem}")
    elif field.source:
        greyed(layout, f"{field.label}: set by {field.source}", 'LINKED')
    else:
        socket = field.socket
        label, value = split_row(layout)
        info = label.operator(GRIP_OT_input_info.bl_idname, text=field.label, emboss=False)
        info.tree, info.node, info.socket = socket.id_data.name, socket.node.name, socket.identifier
        info.tip = field.tip
        value.prop(socket, "default_value", text="")


def draw_selector(layout, selector):
    if selector.data is None:
        greyed(layout, f"{selector.label}: {selector.problem}")
    else:
        label, value = split_row(layout)
        label.label(text=selector.label)
        value.prop(selector.data, selector.prop, text="")


def draw_global(layout, name, label=None):
    draw_field(layout, resolve.global_field(name, label))


def draw_block(layout, resolved):
    box = layout.box()
    box.label(text=resolved.title)
    col = box.column()
    for row in resolved.rows:
        if isinstance(row, Selector):
            draw_selector(col, row)
        elif isinstance(row, Field):
            draw_field(col, row)
    if resolved.where:
        greyed(box, resolved.where, 'NODETREE')


def draw_section(layout, section, variant):
    for text, alert in resolve.section_notes(section.key, variant):
        row = layout.row()
        row.alert = alert
        row.label(text=text, icon='ERROR' if alert else 'INFO')
    for block in section.blocks:
        draw_block(layout, resolve.resolve_block(block))
    greyed(layout, f"More: {variant} layer controls > {section.frame}")


class GripPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Grip"


class GripFilePanel(GripPanel):
    """A panel that only shows in Grip.blend."""

    @classmethod
    def poll(cls, context):
        return safe_poll(resolve.is_grip_file)


class VIEW3D_PT_grip_controller(GripPanel, bpy.types.Panel):
    bl_label = "Controller"

    @safe_draw
    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        if not resolve.is_grip_file():
            col = layout.column(align=True)
            col.label(text="This tab is meant for Grip.blend.", icon='INFO')
            col.label(text="Open blender/Grip.blend from the Grip repository.")
            return

        variant = resolve.current_variant()
        draw_global(layout, "variant")
        draw_global(layout, "board")

        draw_global(layout, "body type")
        body = layout.column()
        for name in resolve.body_inputs(variant, resolve.global_value("body type"), resolve.global_value("hollow top")):
            draw_global(body, name)

        layout.separator()
        target = resolve.variant_for_scene(context.scene.name) if context.scene else None
        col = layout.column()
        if target and variant and not resolve.shows(context.scene.name, variant):
            col.alert = True
            col.label(text=f"variant is not {target}, the scene shown", icon='ERROR')
        col.operator(GRIP_OT_match_variant.bl_idname, icon='FILE_REFRESH')
        prefs = sync.addon_prefs(context)
        if prefs is not None:
            layout.prop(prefs, "sync_variant")
        rig.draw_workspace_buttons(layout, context)


class VIEW3D_PT_grip_preview(GripFilePanel, bpy.types.Panel):
    bl_label = "Preview quality"

    @safe_draw
    def draw(self, context):
        layout = self.layout
        for name in resolve.PREVIEW_INPUTS:
            draw_global(layout, name)
        greyed(layout, HINT_PREVIEW, 'INFO')
        body = resolve.global_value("body type")
        if body in ("hollow", "lattice") or (body == "standard" and resolve.global_value("hollow top")):
            greyed(layout, "Shell bodies take seconds to update.", 'TIME')


class VIEW3D_PT_grip_fit(GripFilePanel, bpy.types.Panel):
    bl_label = "Fit"

    @safe_draw
    def draw(self, context):
        layout = self.layout
        for name in resolve.FIT_INPUTS:
            draw_global(layout, name)
        greyed(layout, "Each part decides what tight, default and loose mean.", 'INFO')


class VIEW3D_PT_grip_features(GripFilePanel, bpy.types.Panel):
    bl_label = "Features"
    bl_options = {'DEFAULT_CLOSED'}

    @safe_draw
    def draw(self, context):
        layout = self.layout
        for name in resolve.FEATURE_INPUTS:
            row = layout.row()
            row.alert = name == "horizontal buttons" and resolve.global_value(name) is False
            draw_global(row, name)


class VIEW3D_PT_grip_parts(GripFilePanel, bpy.types.Panel):
    bl_label = "Parts"

    @safe_draw
    def draw(self, context):
        on = resolve.layers_on()
        if not on:
            greyed(self.layout, "No parameter layers in this file.")
            return
        self.layout.label(text="Layers on: " + " > ".join(on), icon='PRESET')


class GripSectionPanel(GripPanel):
    bl_parent_id = "VIEW3D_PT_grip_parts"
    bl_options = {'DEFAULT_CLOSED'}
    section = ""

    @classmethod
    def poll(cls, context):
        return safe_poll(lambda: resolve.is_grip_file() and bool(resolve.layers_on()))

    @safe_draw
    def draw(self, context):
        section = resolve.SECTIONS_BY_KEY[self.section]
        draw_section(self.layout, section, resolve.current_variant())


class VIEW3D_PT_grip_triggers(GripSectionPanel, bpy.types.Panel):
    bl_label = "Triggers"
    section = "triggers"


class VIEW3D_PT_grip_bumpers(GripSectionPanel, bpy.types.Panel):
    bl_label = "Bumpers"
    section = "bumpers"


class VIEW3D_PT_grip_sticks(GripSectionPanel, bpy.types.Panel):
    bl_label = "Sticks"
    section = "sticks"


class VIEW3D_PT_grip_buttons(GripSectionPanel, bpy.types.Panel):
    bl_label = "Buttons"
    section = "buttons"


class VIEW3D_PT_grip_battery(GripSectionPanel, bpy.types.Panel):
    bl_label = "Battery"
    section = "battery"


_ENUM_ITEMS = {}   # every item list a menu has shown: Blender keeps pointers to its strings, so they must stay


def _enum_items(names, empty):
    names = tuple(names)
    if (names, empty) not in _ENUM_ITEMS:
        _ENUM_ITEMS[names, empty] = [(n, n, "") for n in names] or [("", empty, "")]
    return _ENUM_ITEMS[names, empty]


def _layer_items(self, context):
    return _enum_items(layers.stack(), "(no layers)")


# The layer menus use SKIP_SAVE: Blender remembers a menu's position, which is another layer once the list changes
PICK_LAYER = "(pick a layer)"


def _pick_layer_items(self, context):
    """The layers, after a first item that is none of them: nothing is picked when the dialog opens."""
    return _enum_items([PICK_LAYER] + layers.stack(), "(no layers)")


def _variant_items(self, context):
    return _enum_items(layers.variant_items(), "(no variants)")


class LayerOperator:
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return safe_poll(layers.is_layer_file)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=360)

    def done(self, problem, report):
        if problem:
            self.report({'ERROR'}, problem)
            return {'CANCELLED'}
        self.report({'INFO'}, report)
        return {'FINISHED'}


class GRIP_OT_layer_new(LayerOperator, bpy.types.Operator):
    """Make a new layer from any layer: single-user copies of its part groups under a new name, its own flag, a
    variant menu item and layer controls, on top of the variant layers"""
    bl_idname = "grip.layer_new"
    bl_label = "New layer"

    source: bpy.props.EnumProperty(name="Copy", description="The layer whose part groups are copied",
                                   items=_layer_items, options={'SKIP_SAVE'})
    name: bpy.props.StringProperty(name="Name", description="Name of the new layer and its variant menu item",
                                   default="GripNew")
    based_on: bpy.props.EnumProperty(
        name="On top of", items=_variant_items, options={'SKIP_SAVE'},
        description="The new variant turns on the layers this variant turns on, and gives its variant index, so "
                    "everything that switches on the variant (case, rig, bakes) builds it the same way")

    def invoke(self, context, event):
        current = resolve.current_variant()
        if current in layers.variant_items():
            self.based_on = current
        return super().invoke(context, event)

    def execute(self, context):
        return self.done(*layers.new_layer(self.source, self.name.strip(), self.based_on))


class GRIP_OT_layer_purge(LayerOperator, bpy.types.Operator):
    """Remove from a layer every value that equals what a layer under it gives, so the layer keeps only its real
    overrides. A value that another variant or board needs stays"""
    bl_idname = "grip.layer_purge"
    bl_label = "Purge same values"

    layer: bpy.props.EnumProperty(name="Layer", items=_pick_layer_items, options={'SKIP_SAVE'})
    base: bpy.props.EnumProperty(name="Compare with", items=_pick_layer_items, options={'SKIP_SAVE'},
                                 description="A layer under the one to purge (and the layers under that)")
    drop_empty: bpy.props.BoolProperty(name="Remove parts left empty", default=True,
                                       description="A part with no values left leaves the layer (its frame in "
                                                   "the layer controls stays empty)")

    @safe_draw
    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        for name in ("layer", "base", "drop_empty"):
            layout.prop(self, name)
        problem = layers.purge_problem(self.layer, self.base)
        if problem:
            row = layout.row()
            row.alert = PICK_LAYER not in (self.layer, self.base)
            row.label(text=problem, icon='ERROR' if row.alert else 'INFO')

    def execute(self, context):
        return self.done(*layers.purge(self.layer, self.base, self.drop_empty))


class GRIP_OT_layer_delete(LayerOperator, bpy.types.Operator):
    """Delete a layer: its part groups, layer group, layer controls, flag and variant menu item"""
    bl_idname = "grip.layer_delete"
    bl_label = "Delete layer"

    layer: bpy.props.EnumProperty(name="Layer", items=_layer_items, options={'SKIP_SAVE'})

    def execute(self, context):
        return self.done(*layers.delete_layer(self.layer))


class VIEW3D_PT_grip_layers(GripFilePanel, bpy.types.Panel):
    bl_label = "Layers"
    bl_options = {'DEFAULT_CLOSED'}

    @safe_draw
    def draw(self, context):
        layout = self.layout
        if not layers.is_layer_file():
            greyed(layout, "No parameter layers in this file.")
            return
        on = set(resolve.layers_on())
        col = layout.column(align=True)
        for layer in layers.stack():
            row = col.row()
            row.enabled = layer in on
            row.label(text=f"{layer}  ({len(layers.layer_parts(layer))} parts)",
                      icon='CHECKBOX_HLT' if layer in on else 'CHECKBOX_DEHLT')
        greyed(layout, "Top wins. Greyed: off for the current settings.", 'INFO')
        col = layout.column(align=True)
        col.operator(GRIP_OT_layer_new.bl_idname, icon='DUPLICATE')
        col.operator(GRIP_OT_layer_purge.bl_idname, icon='BRUSH_DATA')
        col.operator(GRIP_OT_layer_delete.bl_idname, icon='TRASH')


class VIEW3D_PT_grip_release(GripFilePanel, bpy.types.Panel):
    bl_label = "Release"
    bl_options = {'DEFAULT_CLOSED'}

    @safe_draw
    def draw(self, context):
        release.draw(self.layout, context)


class GRIP_OT_match_variant(bpy.types.Operator):
    """Set the global variant to the scene you are looking at (GripV or GripX)"""
    bl_idname = "grip.match_variant"
    bl_label = "Match variant to scene"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        def test():
            target = resolve.variant_for_scene(context.scene.name)
            variant = resolve.current_variant()
            return target is not None and variant is not None and not resolve.shows(context.scene.name, variant)
        return safe_poll(test)

    def execute(self, context):
        if not sync.sync_scene(context.scene):
            self.report({'WARNING'}, "variant not changed")
            return {'CANCELLED'}
        self.report({'INFO'}, f"variant set to {resolve.current_variant()}")
        return {'FINISHED'}


class GRIP_OT_input_info(bpy.types.Operator):
    """What this setting does"""
    bl_idname = "grip.input_info"
    bl_label = "About this setting"
    bl_options = {'INTERNAL'}

    tree: bpy.props.StringProperty()
    node: bpy.props.StringProperty()
    socket: bpy.props.StringProperty()
    tip: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        socket = resolve.find_socket(properties.tree, properties.node, properties.socket)
        text = properties.tip or (resolve.socket_description(socket) if socket is not None else "")
        return text or f"{properties.node} > {socket.name if socket else properties.socket}"

    def execute(self, context):
        socket = resolve.find_socket(self.tree, self.node, self.socket)
        text = self.tip or (resolve.socket_description(socket) if socket is not None else "")
        if text:
            self.report({'INFO'}, text)
        return {'FINISHED'}


def sync_toggled(prefs, context):
    """Turning the sync on matches the variant right away (a property update, never a draw)."""
    if prefs.sync_variant:
        try:
            sync.sync_scene(context.scene)
        except Exception as e:
            print(f"Grip Controls: variant sync failed: {e}")


class GripControlsPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    sync_variant: bpy.props.BoolProperty(
        name="Keep variant in step with the scene",
        description="When you switch to the GripV or GripX scene, set the global variant to match",
        default=True,
        update=sync_toggled,
    )

    pick_rig: bpy.props.BoolProperty(
        name="Pick the rig in rig workspaces",
        description="When you switch to a rig workspace (GripV rig, GripX rig, GripD rig) and another "
                    "object is active there, make the case rig active in Pose Mode, so the handles can be dragged",
        default=True,
    )

    def draw(self, context):
        self.layout.prop(self, "sync_variant")
        self.layout.prop(self, "pick_rig")


classes = (
    GripControlsPreferences,
    GRIP_OT_match_variant,
    GRIP_OT_input_info,
    VIEW3D_PT_grip_controller,
    VIEW3D_PT_grip_preview,
    VIEW3D_PT_grip_fit,
    VIEW3D_PT_grip_features,
    VIEW3D_PT_grip_parts,
    VIEW3D_PT_grip_triggers,
    VIEW3D_PT_grip_bumpers,
    VIEW3D_PT_grip_sticks,
    VIEW3D_PT_grip_buttons,
    VIEW3D_PT_grip_battery,
    GRIP_OT_layer_new,
    GRIP_OT_layer_purge,
    GRIP_OT_layer_delete,
    VIEW3D_PT_grip_layers,
    VIEW3D_PT_grip_release,
) + release.classes
