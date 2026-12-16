"""The Release panel: runs the Grip repository's tools/release/rebuild.py for the scene shown (export the STLs,
rebuild the changed Orca 3MFs and the release zips, and optionally rebake) in a background Blender, so this
Blender stays usable. It never publishes: that stays build_release.py --publish, run by hand. The output goes to the text block "Grip rebuild log" and its last line to the panel.

rebuild.py reads Grip.blend as saved, so the file must be saved first. The script itself lives in the repository,
not in this add-on: the panel finds it next to the open file (blender/../tools/release/rebuild.py).
"""
import os
import subprocess

import bpy

SCRIPT = ("tools", "release", "rebuild.py")
LOG_TEXT = "Grip rebuild log"
SCENES = ("GripV", "GripX")

_run = {"process": None, "lines": [], "status": "", "file": None, "baked": False, "list": False}


def script_path():
    """rebuild.py of the repository the open .blend belongs to, or None."""
    if not bpy.data.filepath:
        return None
    path = os.path.join(os.path.dirname(os.path.dirname(bpy.data.filepath)), *SCRIPT)
    return path if os.path.isfile(path) else None


def command(blend, script, scene, words, list_only=False, bake=False):
    """The command line that runs rebuild.py in a background Blender."""
    args = [scene] + words.split()
    if list_only:
        args.append("--list")
    elif bake:
        args.append("--bake")
    return [bpy.app.binary_path, "-b", blend, "--python-exit-code", "1", "--python", script, "--"] + args


def running():
    return _run["process"] is not None and _run["process"].poll() is None


def _log_text():
    text = bpy.data.texts.get(LOG_TEXT) or bpy.data.texts.new(LOG_TEXT)
    return text


def _poll_output():
    """Timer: moves new output lines into the log text block; stops when the process ended."""
    f = _run["file"]
    if f is None:
        return None
    chunk = f.read()
    if chunk:
        lines = chunk.splitlines()
        _run["lines"] += lines
        text = _log_text()
        text.write(chunk if chunk.endswith("\n") else chunk + "\n")
        last = [l for l in lines if l.strip()]
        if last:
            _run["status"] = last[-1].strip()[:120]
    if running():
        _redraw()
        return 0.5
    code = _run["process"].returncode
    f.close()
    _run["file"] = None
    if code == 0 and _run["list"]:
        n = sum(1 for l in _run["lines"] if l.startswith("  + "))
        _run["status"] = "%d parts picked" % n
    elif code == 0:
        _run["status"] = "Done" + (": Grip.blend was saved by the bake, File > Revert to load it"
                                   if _run["baked"] else "")
    else:
        _run["status"] = "Failed (exit %s): see the text block %s" % (code, LOG_TEXT)
    _redraw()
    return None


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class GRIP_OT_rebuild(bpy.types.Operator):
    """Run tools/release/rebuild.py for this scene in a background Blender"""
    bl_idname = "grip.rebuild"
    bl_label = "Rebuild"
    list_only: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.list_only:
            return "Only list the parts the words pick (nothing is exported)"
        return ("Export the parts the words pick (all with no words), rebuild the Orca 3MFs whose STLs changed "
                "and the release zips (never published from here); with Bake, rebake the changed case bakes. "
                "Reads Grip.blend as saved")

    @classmethod
    def poll(cls, context):
        return not running() and context.scene.name in SCENES and script_path() is not None

    def execute(self, context):
        if bpy.data.is_dirty:
            self.report({'ERROR'}, "Save Grip.blend first: the rebuild reads the saved file")
            return {'CANCELLED'}
        settings = context.window_manager.grip_rebuild
        script = script_path()
        cmd = command(bpy.data.filepath, script, context.scene.name, settings.words, self.list_only,
                      settings.bake)
        repo = os.path.dirname(os.path.dirname(os.path.dirname(script)))
        log_dir = os.path.join(repo, "build")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "rebuild.log")
        log = open(log_path, "w", encoding="utf-8")
        _run["process"] = subprocess.Popen(cmd, cwd=repo, stdout=log, stderr=subprocess.STDOUT)
        log.close()
        _run["file"] = open(log_path, encoding="utf-8", errors="replace")
        _run["lines"], _run["status"] = [], "Starting..."
        _run["baked"] = settings.bake and not self.list_only
        _run["list"] = self.list_only
        text = _log_text()
        text.clear()
        text.write(" ".join(cmd[cmd.index("--") + 1:]) + "\n\n")
        bpy.app.timers.register(_poll_output, first_interval=0.5)
        return {'FINISHED'}


class GRIP_OT_rebuild_stop(bpy.types.Operator):
    """Stop the running rebuild (files already written stay)"""
    bl_idname = "grip.rebuild_stop"
    bl_label = "Stop"

    @classmethod
    def poll(cls, context):
        return running()

    def execute(self, context):
        _run["process"].terminate()
        return {'FINISHED'}


class GripRebuildSettings(bpy.types.PropertyGroup):
    words: bpy.props.StringProperty(
        name="Parts",
        description="Words of the parts to export, separated by spaces: a word matches any part of an object's "
                    "name (case ignored), =name the whole name (=cap). Empty: every part")
    bake: bpy.props.BoolProperty(
        name="Bake", description="Rebake the render case bakes whose case STLs changed (saves Grip.blend)")


def draw(layout, context):
    """The Release panel's content."""
    settings = context.window_manager.grip_rebuild
    if context.scene.name not in SCENES:
        layout.label(text="Switch to the GripV or GripX scene.", icon='INFO')
        return
    if script_path() is None:
        layout.label(text="tools/release/rebuild.py not found next to this file.", icon='ERROR')
        return
    col = layout.column(align=True)
    col.prop(settings, "words")
    col.prop(settings, "bake", toggle=True)
    row = layout.row(align=True)
    row.operator(GRIP_OT_rebuild.bl_idname, text="List parts", icon='VIEWZOOM').list_only = True
    row.operator(GRIP_OT_rebuild.bl_idname, text="Rebuild " + context.scene.name, icon='FILE_REFRESH')
    if running():
        layout.operator(GRIP_OT_rebuild_stop.bl_idname, icon='CANCEL')
    if bpy.data.is_dirty and not running():
        layout.label(text="Save first: the rebuild reads the saved file.", icon='ERROR')
    if _run["status"]:
        layout.label(text=_run["status"])
        if _run["list"] and not running():
            box = layout.box().column(align=True)
            for line in _run["lines"]:
                if line.startswith("=== "):
                    box.label(text=line[4:], icon='PRESET')
                elif line.startswith("  + "):
                    box.label(text="    " + line[4:])
        layout.label(text="Full output: text block " + LOG_TEXT)


classes = (GripRebuildSettings, GRIP_OT_rebuild, GRIP_OT_rebuild_stop)


def register():
    bpy.types.WindowManager.grip_rebuild = bpy.props.PointerProperty(type=GripRebuildSettings)


def unregister():
    if running():
        _run["process"].terminate()
    if bpy.app.timers.is_registered(_poll_output):
        bpy.app.timers.unregister(_poll_output)
    del bpy.types.WindowManager.grip_rebuild
