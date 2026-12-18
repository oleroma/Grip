"""add_rig_workspaces.py: one workspace per case rig scene, so a tab click opens the rig ready to drag.

Olex (2026-12-18): "now, we want to add workspaces". Grip.blend already has the workspaces GripV, GripX and source,
each pinned to its scene. This adds three more, each right after its variant's tab:

    GripV rig             -> scene 'GripV rig',           armature 'case rig'
    GripX dualsense rig   -> scene 'GripX dualsense rig', armature 'case rig X dualsense'
    GripX xbox rig        -> scene 'GripX xbox rig',      armature 'case rig X xbox'

Each one is a copy of the GripX workspace layout (outliner, two node editors, a big 3D view with the sidebar open)
with:
  * its scene pinned (like GripV / GripX), so the tab switches scene too;
  * mode Pose: the rig is the active object of its scene, so entering the tab puts it in Pose Mode and the
    handles can be dragged right away (G / R / S);
  * the node editors on that variant: top '<V> controls' > 'global' (where 'use rig' is), bottom
    '<V> controls' > '<V> R2 parameters' (the manual trigger values the rig adds to).

The Grip Controls add-on (extensions/grip_controls) keeps the variant/style in step when the tab is switched, and
picks the rig again if another object was made active in the rig scene.

Running it again replaces the three workspaces. The window keeps the workspace it had, and nothing else in the
file changes (no node group, object or scene is touched).

    python tools/case_rig/add_rig_workspaces.py [--blend blender/Grip.blend]
"""
import argparse
import ctypes
import os
import sys

import addon_utils
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TEMPLATE = "GripX"          # the workspace whose layout is copied
# workspace = scene name: (variant, rig armature)
RIG_WORKSPACES = {
    "GripV rig": ("GripV", "case rig"),
    "GripX dualsense rig": ("GripX", "case rig X dualsense"),
    "GripX xbox rig": ("GripX", "case rig X xbox"),
}
OB_MODE_POSE = 64           # eObjectMode (1 << 6)
PIN_FLAG = 4                # WORKSPACE_USE_PIN_SCENE
# node editor paths, top to bottom: the group shown inside '<V> controls'
NODE_PATHS = ("global", "{v} R2 parameters")


class WorkspaceDNA:
    """The two WorkSpace fields Python can't set: pin_scene (the scene the tab switches to) and order (tab order).

    WorkSpace in DNA_workspace_types.h: ... Scene *pin_scene; Scene *sequencer_scene; char _pad[4];
    int object_mode; int flags; int order; ... The offset of pin_scene is found in this Blender's memory, not
    hard-coded: it is the field of a pinned, inactive workspace that holds a scene pointer and is followed 24
    bytes later by flags with the pin bit and 20 bytes later by its object_mode. It is checked again on every
    workspace written (object_mode set through Python must read back at the same place)."""

    MODES = {'OBJECT': 0, 'EDIT': 1, 'SCULPT': 2, 'VERTEX_PAINT': 4, 'WEIGHT_PAINT': 8, 'TEXTURE_PAINT': 16,
             'PARTICLE_EDIT': 32, 'POSE': OB_MODE_POSE}

    def __init__(self, active):
        scenes = {s.as_pointer() for s in bpy.data.scenes}
        found = set()
        for ws in bpy.data.workspaces:
            if ws == active or not ws.use_pin_scene:
                continue
            base = ws.as_pointer()
            for off in range(0, 4096, 8):
                if ctypes.c_uint64.from_address(base + off).value not in scenes:
                    continue
                mode = ctypes.c_int32.from_address(base + off + 20).value
                flags = ctypes.c_int32.from_address(base + off + 24).value
                if flags & PIN_FLAG and mode == self.MODES.get(ws.object_mode):
                    found.add(off)
                    break
        if len(found) != 1:
            raise RuntimeError(f"could not find WorkSpace.pin_scene in this Blender build: {found}")
        self.pin = found.pop()

    def _int(self, ws, delta):
        return ctypes.c_int32.from_address(ws.as_pointer() + self.pin + delta)

    def check(self, ws):
        if self._int(ws, 20).value != self.MODES[ws.object_mode] or not self._int(ws, 24).value & PIN_FLAG:
            raise RuntimeError(f"WorkSpace layout check failed on {ws.name!r}: "
                               f"{[self._int(ws, d).value for d in (16, 20, 24, 28)]} {ws.object_mode}")

    def set_pin(self, ws, scene):
        self.check(ws)
        ctypes.c_uint64.from_address(ws.as_pointer() + self.pin).value = scene.as_pointer()

    def pin_scene(self, ws):
        p = ctypes.c_uint64.from_address(ws.as_pointer() + self.pin).value
        return next((s for s in bpy.data.scenes if s.as_pointer() == p), None)

    def get_order(self, ws):
        return self._int(ws, 28).value

    def set_order(self, ws, value):
        self.check(ws)
        self._int(ws, 28).value = value


def node_editors(screen):
    """The node editor spaces of a screen, top first."""
    areas = sorted((a for a in screen.areas if a.type == 'NODE_EDITOR'), key=lambda a: -a.y)
    return [a.spaces[0] for a in areas]


def set_path(space, variant, inner):
    controls = bpy.data.node_groups[f"{variant} controls"]
    node = next(n for n in controls.nodes if n.type == 'GROUP' and n.node_tree and n.node_tree.name == inner)
    space.path.clear()
    space.path.append(controls)
    space.path.append(node.node_tree, node=node)


def add_workspace(window, dna, name, variant, rig_name):
    """Copies the template workspace (the window's active one: a headless window can't switch workspace)."""
    old = bpy.data.workspaces.get(name)
    if old is not None:
        bpy.data.batch_remove([old])
    before = set(bpy.data.workspaces)
    with bpy.context.temp_override(window=window, workspace=window.workspace):
        bpy.ops.workspace.duplicate()
    ws = (set(bpy.data.workspaces) - before).pop()
    ws.name = name
    ws.use_pin_scene = True
    ws.object_mode = 'POSE'
    scene = bpy.data.scenes[name]
    dna.set_pin(ws, scene)            # the tab switches to this scene
    rig = bpy.data.objects[rig_name]
    vl = scene.view_layers[0]
    vl.objects.active = rig           # entering the tab puts the active object in the workspace's mode
    screen = ws.screens[0]
    for space, inner in zip(node_editors(screen), NODE_PATHS):
        set_path(space, variant, inner.format(v=variant))
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces[0].show_region_ui = True       # the sidebar with the Grip tab
            area.spaces[0].overlay.show_bones = True
    return ws


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=os.path.join(REPO, "blender", "Grip.blend"))
    a = ap.parse_args(argv)
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=os.path.join(REPO, "extensions"),
                  source="USER")
    for mod in ("combi_export", "blender_tracking", "grip_controls", "orca_3mf"):
        addon_utils.enable("bl_ext.grip_repo." + mod, default_set=True)
    bpy.ops.wm.open_mainfile(filepath=a.blend, load_ui=True)
    window = bpy.context.window_manager.windows[0]
    if window.workspace.name != TEMPLATE:
        raise SystemExit(f"Grip.blend must be saved with the {TEMPLATE} workspace open "
                         f"(it is '{window.workspace.name}'): a headless window can't switch workspace")
    dna = WorkspaceDNA(window.workspace)
    for name, (variant, rig_name) in RIG_WORKSPACES.items():
        ws = add_workspace(window, dna, name, variant, rig_name)
        print(f"workspace '{ws.name}': pinned scene '{dna.pin_scene(ws).name}', mode {ws.object_mode}, "
              f"rig '{rig_name}'")
    # Tabs follow WorkSpace.order, not the names: keep the file's order and put each rig tab after its variant's
    rigs = [bpy.data.workspaces[n] for n in RIG_WORKSPACES]
    tabs = []
    for ws in sorted((w for w in bpy.data.workspaces if w not in rigs), key=dna.get_order):
        tabs.append(ws)
        tabs += [r for r in rigs if RIG_WORKSPACES[r.name][0] == ws.name]
    tabs += [r for r in rigs if r not in tabs]
    for i, ws in enumerate(tabs):
        dna.set_order(ws, i)
    print("tabs:", [w.name for w in tabs])
    bpy.ops.wm.save_mainfile()


if __name__ == "__main__":
    main()
