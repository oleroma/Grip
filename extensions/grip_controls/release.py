"""The Release panel: runs the Grip repository's tools/release/rebuild.py for the scene shown (export the STLs,
rebuild the changed Orca 3MFs and the release zips, and optionally rebake) in a background Blender, so this
Blender stays usable. It never publishes: that stays build_release.py --publish, run by hand. The output goes to the text block "Grip rebuild log" and its last line to the panel.

rebuild.py reads Grip.blend as saved, so the file must be saved first. The script itself lives in the repository,
not in this add-on: the panel finds it next to the open file (blender/../tools/release/rebuild.py).
"""
import os
import shlex
import signal
import subprocess
import sys

import bpy

SCRIPT = ("tools", "release", "rebuild.py")
LOG_TEXT = "Grip rebuild log"
SCENES = ("GripV", "GripX")

_run = {"process": None, "lines": [], "status": "", "file": None, "baked": False, "list": False, "stopped": False}


def script_path():
    """rebuild.py of the repository the open .blend belongs to, or None."""
    if not bpy.data.filepath:
        return None
    path = os.path.join(os.path.dirname(os.path.dirname(bpy.data.filepath)), *SCRIPT)
    return path if os.path.isfile(path) else None


def part_names(scene):
    """Every ticked object of the scene's Combi Export presets, each name once, sorted."""
    names = []
    for preset in getattr(scene, "batch_stl_presets", ()):
        for coll in preset.collections:
            if coll.export:
                names += [o.name for o in coll.objects if o.export and o.name not in names]
    return sorted(names, key=str.lower)


def matches(name, words):
    """As rebuild.py matches: a word anywhere in the name (case ignored), =word the whole name."""
    low = name.lower()
    for w in words:
        w = w.lower()
        if (w[1:] == low) if w.startswith("=") else (w in low):
            return True
    return False


def search_words(self, context, edit_text):
    """Suggestions while typing: the text so far plus each part name the last word matches."""
    if edit_text.count('"') % 2:  # inside a quoted name: the last word starts at the open quote
        cut = edit_text.rindex('"')
    else:
        cut = edit_text.rfind(" ") + 1
    prefix, last = edit_text[:cut], edit_text[cut:].strip('"')
    exact = last.startswith("=")
    word = last[1:] if exact else last
    for name in part_names(context.scene):
        if word.lower() in name.lower():
            if " " in name:  # a name with spaces goes in quotes, as one word
                yield prefix.rstrip('"') + '"' + ("=" if exact else "") + name + '"'
            else:
                yield prefix + ("=" if exact else "") + name


def split_words(text):
    """The words of the field, split like a command line: "=abxy cap up" in quotes keeps its spaces."""
    try:
        return shlex.split(text)
    except ValueError:  # an unclosed quote while typing
        return text.replace('"', " ").split()


def command(blend, script, scene, words, list_only=False, bake=False):
    """The command line that runs rebuild.py in a background Blender."""
    args = [scene] + split_words(words)
    if list_only:
        args.append("--list")
    elif bake:
        args.append("--bake")
    return [bpy.app.binary_path, "-b", blend, "--python-exit-code", "1", "--python", script, "--"] + args


def running():
    return _run["process"] is not None and _run["process"].poll() is None


def start(cmd, cwd, log):
    """Starts the rebuild. On Linux and macOS it leads a process group of its own, so stop can end all of it."""
    return subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                            start_new_session=sys.platform != "win32")


def stop(process):
    """Ends the rebuild and every process it started: the bake runs in a Blender of its own, which would carry on
    and save Grip.blend."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        if process.poll() is None:        # taskkill missing or refused: at least the rebuild itself
            process.terminate()
    else:
        os.killpg(process.pid, signal.SIGTERM)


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
    if _run["stopped"]:
        _run["status"] = "Stopped: files already written stay"
    elif code == 0 and _run["list"]:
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
        _run["process"] = start(cmd, repo, log)
        log.close()
        _run["file"] = open(log_path, encoding="utf-8", errors="replace")
        _run["lines"], _run["status"] = [], "Starting..."
        _run["baked"] = settings.bake and not self.list_only
        _run["list"] = self.list_only
        _run["stopped"] = False
        text = _log_text()
        text.clear()
        text.write(" ".join(cmd[cmd.index("--") + 1:]) + "\n\n")
        bpy.app.timers.register(_poll_output, first_interval=0.5)
        return {'FINISHED'}


class GRIP_OT_rebuild_stop(bpy.types.Operator):
    """Stop the running rebuild, its bake too (files already written stay)"""
    bl_idname = "grip.rebuild_stop"
    bl_label = "Stop"

    @classmethod
    def poll(cls, context):
        return running()

    def execute(self, context):
        _run["stopped"] = True
        stop(_run["process"])
        return {'FINISHED'}


class GripRebuildSettings(bpy.types.PropertyGroup):
    words: bpy.props.StringProperty(
        name="Parts", search=search_words, search_options={'SUGGESTION'},
        description="Words of the parts to export, separated by spaces: a word matches any part of an object's "
                    "name (case ignored), =name the whole name (=cap), a name with spaces in quotes "
                    "(\"=abxy cap up\"). Empty: every part. Suggestions show while typing")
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
    words = split_words(settings.words)
    picked = [n for n in part_names(context.scene) if matches(n, words)] if words else []
    if words:
        col.label(text=("Picks: " + ", ".join(picked)) if picked else "Picks nothing",
                  icon='CHECKMARK' if picked else 'ERROR')
    else:
        col.label(text="Empty: all parts")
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
        stop(_run["process"])
    if bpy.app.timers.is_registered(_poll_output):
        bpy.app.timers.unregister(_poll_output)
    del bpy.types.WindowManager.grip_rebuild
