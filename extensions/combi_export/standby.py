"""The standby worker: with the "Keep Worker Ready" preference on, a background Blender is started ahead of time. It
boots, imports this package and waits; an export hands it the snapshot and the job file instead of starting a worker,
which saves Blender's boot (2-3 s) at the click (ARCHITECTURE.md, Standby Worker)."""
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile

import bpy

from .headless import WORKER_SCRIPT

# The worker prints this once it is ready for a job; what it printed before (Blender's banner) is not part of any export
READY_LINE = "BATCH_STL_READY"

# Prefix of the temp folders of exports and standby workers (remove_stale_temp_dirs removes old ones)
TEMP_PREFIX = "fast_batch_stl_"

_standby = None  # the StandbyWorker waiting for a job, if any

def worker_args(autoexec, *args):
    """Command line of a worker. --factory-startup disables Python auto-run: `autoexec` enables it, for a file that may
    run its scripts here too (scripts_allowed). --python-exit-code: a Python error in the worker exits with code 1
    instead of 0. `args` go after the blend file and script options."""
    return [bpy.app.binary_path, "--factory-startup", "--python-exit-code", "1", *(["--enable-autoexec"] if autoexec else []), *args]

def has_scripts():
    """Whether the open file holds anything that needs the permission to run Python: a text block that is run on load,
    or a scripted driver beyond the simple expressions Blender works out by itself."""
    if any(text.use_module for text in bpy.data.texts): return True
    for prop in bpy.data.bl_rna.properties:
        if prop.type != 'COLLECTION': continue
        for id_data in getattr(bpy.data, prop.identifier):
            for owner in (id_data, getattr(id_data, "node_tree", None)):
                animation = getattr(owner, "animation_data", None)
                if animation and any(d.driver.type == 'SCRIPTED' and not d.driver.is_simple_expression for d in animation.drivers): return True
    return False

def scripts_allowed():
    """Whether this Blender runs the scripts of the open file, so that the worker does the same with its copy: scripts of
    a file that is not trusted here must not run there either. The preference does not tell: the file may have been
    opened with its scripts allowed or not, or from an excluded folder. Blender has no property for it, so a scripted
    driver on a temporary scene is asked. A blocked one shows Blender's warning about the file's scripts, so a file
    without any is not asked."""
    if not has_scripts(): return False
    scene = bpy.data.scenes.new("Combi Export Script Check")
    try:
        scene["allowed"] = 0.0
        driver = scene.driver_add('["allowed"]').driver
        driver.type = 'SCRIPTED'
        driver.expression = "float(bool(bpy.app.version))"  # reading an attribute needs the permission
        view_layer = scene.view_layers[0]
        view_layer.update()
        return scene.evaluated_get(view_layer.depsgraph)["allowed"] == 1.0
    finally: bpy.data.scenes.remove(scene)

class WorkerOutput:
    """What a worker prints (stdout and stderr), which start_process sends to the file `path`. The export's modal timer
    reads it a poll at a time (read_lines), so nothing has to wait on the worker's output."""
    def __init__(self, path):
        self.path, self.pos = path, 0

    def read_lines(self, stop=None):
        """The lines the worker completed since the last read, up to the first one that starts with `stop` (the lines
        after it stay for the next read). A line still being written is left for the next read too."""
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError: return []
        lines = []
        for raw in data.split(b"\n")[:-1]:
            self.pos += len(raw) + 1
            text = raw.decode("utf-8", errors="replace")
            lines.extend(text.removesuffix("\r").split("\r"))
            if stop and text.startswith(stop): break
        return lines

def start_process(args, output_path):
    """Start a worker with its input piped and its output (stdout and stderr) written to `output_path`."""
    # blender.exe is a console program: without this flag Windows opens a console window for the worker.
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    with open(output_path, "wb") as output:
        return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUNBUFFERED="1"), creationflags=flags)

class StandbyWorker:
    """A worker started without a job. It boots without Python auto-run; the job says whether the scripts of the file it
    opens may run (send). It writes its output to a file in its own temp folder (`folder`); `output` reads
    the lines after READY_LINE (is_ready)."""
    def __init__(self):
        self.ready = False
        self.folder = tempfile.mkdtemp(prefix=TEMP_PREFIX)
        self.output = WorkerOutput(os.path.join(self.folder, "worker.log"))
        try: self.process = start_process(worker_args(False, "-b", "-P", WORKER_SCRIPT, "--", "--batch-stl-headless", "--standby"), self.output.path)
        except Exception:
            shutil.rmtree(self.folder, ignore_errors=True)
            raise

    def is_ready(self):
        """Whether the worker printed READY_LINE; what it printed before (Blender's banner) is read past and dropped."""
        if not self.ready: self.ready = any(line.startswith(READY_LINE) for line in self.output.read_lines(stop=READY_LINE))
        return self.ready

    def alive(self): return self.process.poll() is None

    def send(self, blend_path, job_path, autoexec):
        """Hand the worker its job: it opens `blend_path`, with its scripts allowed to run or not (`autoexec`), and runs
        `job_path`. False when it is gone."""
        try:
            self.process.stdin.write(json.dumps([blend_path, job_path, autoexec]) + "\n")
            self.process.stdin.flush()
            return True
        except OSError:
            return False

    def stop(self):
        try:
            if self.alive():
                self.process.kill()
                self.process.wait(timeout=1.0)
        except Exception: pass
        shutil.rmtree(self.folder, ignore_errors=True)

def get_preferences():
    """The add-on's preferences; None when the package is not enabled as an add-on (e.g. loaded by the tests)."""
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None

def standby_enabled():
    """The "Keep Worker Ready" preference, off in background Blender (scripts, the tests, workers)."""
    prefs = get_preferences()
    return bool(prefs and prefs.keep_worker_ready) and not bpy.app.background

def ensure_standby():
    """Start the standby worker when the preference is on and none is running (or the last one died)."""
    global _standby
    if not standby_enabled(): return
    if _standby is not None:
        if _standby.alive(): return
        stop_standby()  # it died: its temp folder goes
    try: _standby = StandbyWorker()
    except Exception as e:
        _standby = None
        print(f"Combi Export: could not start the standby worker: {e}")

def take_standby():
    """The standby worker for an export, once it is ready; None otherwise (the export starts its own worker). The caller
    owns what it returns (and its folder); a standby that cannot be used is stopped (a new one starts when the export
    ends): a dead one, or one whose output file is gone (another Blender removed its folder as stale), as its export
    could not be followed."""
    global _standby
    worker, _standby = _standby, None
    if worker is None: return None
    if worker.alive() and os.path.exists(worker.output.path):
        if worker.is_ready(): return worker
        _standby = worker  # still booting: keep it for the next export
        return None
    worker.stop()
    return None

def stop_standby():
    global _standby
    if _standby is not None: _standby.stop()
    _standby = None

def on_keep_worker_ready_update(self, context):
    if self.keep_worker_ready: ensure_standby()
    else: stop_standby()

def _start_after_register():
    ensure_standby()
    return None

def schedule_standby():
    """Start the standby worker shortly after the add-on is enabled (not during Blender's start itself)."""
    if not bpy.app.timers.is_registered(_start_after_register):
        bpy.app.timers.register(_start_after_register, first_interval=2.0)

def unschedule_standby():
    if bpy.app.timers.is_registered(_start_after_register): bpy.app.timers.unregister(_start_after_register)

# The worker also exits on its own once Blender is gone (its stdin closes); this stops one that is still booting.
atexit.register(stop_standby)

class BatchSTLPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    keep_worker_ready: bpy.props.BoolProperty(
        name="Keep Worker Ready", default=False, update=on_keep_worker_ready_update,
        description=("Keep a background Blender started and waiting for the next export, so exports with overrides "
                     "start at once instead of after Blender's boot (2-3 s). It holds about 250 MB of memory while idle"))

    def draw(self, context):
        self.layout.prop(self, "keep_worker_ready")

classes = (BatchSTLPreferences,)
