"""The export operator: objects without overrides are written directly, the others by a headless worker process
(headless_main.py). Both are driven by a modal timer, so Blender stays usable (ARCHITECTURE.md, Execution Pipelines)."""
import collections
import json
import os
import time
import tempfile
import shutil
import traceback

import bpy

from .common import blend_dir, redraw_sidebars, root_dir
from .nodes import cached_menu_items
from .targets import (BRANCH_KINDS, EDITING_MODES, branch_files, branch_matcher, find_export_clashes, is_any_in_branch,
    is_any_object_edited, is_direct, iter_export_objects, live_collections, object_variants, sync_collection_objects)
from .stl import collect_instance_arrays, export_object_stl
from .data import ensure_preset_uids, find_job, find_preset, get_job, log_to_console
from .validation import is_preset_setup_valid
from .headless import WORKER_SCRIPT, write_job_file
from .standby import TEMP_PREFIX, WorkerOutput, ensure_standby, scripts_allowed, start_process, take_standby, worker_args

# Temp folders of a crashed export are removed at startup once they are this old; a younger one may belong to an
# export running in another Blender instance.
STALE_TEMP_AGE = 24 * 3600

# Seconds of direct writing per timer poll: the UI redraws between the polls, and the timer's other work (reading the
# worker's output) is not held up by a long queue of objects.
DIRECT_SLICE = 0.05

# Shortest pause between two polls of an export. Every timer event reaches every running export, so without a pause two
# exports would poll twice as often as their timers ask for and leave the UI no time.
POLL_PAUSE = 0.05

# Problem lines repeated at the end of the log, which keeps only its last lines
PROBLEMS_SHOWN = 20

def is_problem_line(line):
    """Whether a line the worker printed says that a file was not written, or not with the values it is named after."""
    return line.startswith(("  └─ FAILED", "  └─ SKIPPED", "WARNING: could not set", "WARNING: could not leave"))

def is_tree_path(path):
    """Whether `path` is a list of names (targets.tree_path)."""
    return isinstance(path, list) and bool(path) and all(isinstance(name, str) for name in path)

def find_direct_object(collection_name, object_name):
    """The object a direct export entry was queued for, found the way iter_export_objects finds it; None when it is gone.
    Pointers do not survive the undo steps that can happen between two polls, names do."""
    collection = bpy.data.collections.get(collection_name)
    return collection.all_objects.get(object_name) if collection else None

class BATCH_STL_OT_cancel_export(bpy.types.Operator):
    bl_idname = "batch_stl.cancel_export"
    bl_label = "Cancel Export"
    bl_description = "Cancel the active batch export"
    preset_uid: bpy.props.StringProperty(options={'HIDDEN'})
    def execute(self, context):
        job = find_job(context.scene.session_uid, self.preset_uid)
        if job and job.is_exporting:
            job.cancel_export = True
            log_to_console(job, "[!] Export cancelled manually.")
        return {'FINISHED'}

class EXPORT_OT_batch_stl_multi(bpy.types.Operator):
    """The export button starts the worker, then writes the objects without overrides a few at a time while following the
    worker, both with a modal timer, so Blender stays usable (invoke). Called from a script,
    bpy.ops.export_scene.batch_stl_multi(preset_index=...) writes them all and waits for the worker and returns once
    every file is written, with the worker's output printed as it comes (execute). An error is reported as such: bpy.ops
    raises it."""
    bl_idname = "export_scene.batch_stl_multi"
    bl_label = "Export"
    bl_description = "Start batch STL export"
    bl_options = {"REGISTER"}
    preset_index: bpy.props.IntProperty(name="Preset Index", description="Preset to export; -1 exports the active preset", default=-1, options={'SKIP_SAVE'})
    # The tree view's export buttons: one branch of the tree (targets.branch_matcher), as a JSON list of the names from
    # the top of the tree down to it. Empty exports the whole preset. Shift exports every folder of that name at that
    # depth; on a file it opens BATCH_STL_OT_export_matching, which exports the files picked there ('FILES': a list of
    # such lists).
    branch: bpy.props.StringProperty(name="Branch", description="Names from the top of the tree to the folder or file to export (JSON list)", options={'SKIP_SAVE', 'HIDDEN'})
    branch_kind: bpy.props.EnumProperty(name="Branch Kind", items=[(k, k.replace('_', ' ').title(), "") for k in BRANCH_KINDS], default='FOLDER', options={'SKIP_SAVE', 'HIDDEN'})
    # Set by a repeat (see execute): the branch kind is final, Shift+R must not count as a Shift click
    is_repeat: bpy.props.BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})
    echo = False  # print the log lines too (a scripted export, see execute)
    direct_budget = DIRECT_SLICE  # seconds of direct writing per poll; None writes everything queued at once (see execute)
    # Run state, set by _start; these are what an operator that did not start a worker or queue anything has.
    process = output = worker_dir = instance_arrays = None
    direct_queue = ()
    direct_total = direct_done = 0
    worker_done = False
    crash_code = None  # the exit code of a worker that ended before it was done
    problems = ()  # log lines about files that were not written, or not as set up
    poll_pause = POLL_PAUSE
    last_poll = 0.0

    @classmethod
    def poll(cls, context): return len(context.scene.batch_stl_presets) > 0

    @classmethod
    def description(cls, context, properties):
        if not properties.branch: return cls.bl_description
        try: name = json.loads(properties.branch)[-1]
        except (ValueError, IndexError, TypeError): name = "?"
        if properties.branch_kind == 'FILE': return f"Export only {name}.\nShift: choose which of its values to export the files of"
        return f"Export only the files in {name}.\nShift: also every other folder named {name} at this depth"

    def invoke(self, context, event):
        if self.branch and not self.is_repeat and getattr(event, "shift", False):
            if self.branch_kind == 'FILE':
                bpy.ops.batch_stl.export_matching('INVOKE_DEFAULT', preset_index=self.preset_index, branch=self.branch)
                return {'CANCELLED'}  # the export the popup starts is the one that finishes
            if self.branch_kind == 'FOLDER': self.branch_kind = 'SAME_NAME'
        result = self._start(context)
        if result == {'RUNNING_MODAL'}:
            self._timer = context.window_manager.event_timer_add(0.1, window=context.window)
            context.window_manager.modal_handler_add(self)
        return result

    def execute(self, context):
        if not bpy.app.background and (self.options.is_repeat or self.options.is_repeat_last):
            # Shift+R and the Repeat History call execute, which would block the UI until the last file is written
            try: bpy.ops.export_scene.batch_stl_multi('INVOKE_DEFAULT', preset_index=self.preset_index, branch=self.branch,
                                                      branch_kind=self.branch_kind, is_repeat=True)
            except RuntimeError as e: self.report({'ERROR'}, str(e).removeprefix("Error: ").strip())  # what it reported
            return {'CANCELLED'}  # the export it started is the one that finishes
        self.echo, self.direct_budget = True, None
        result = self._start(context)
        while result == {'RUNNING_MODAL'}:
            time.sleep(0.1)
            result = self._poll(context)
        return result

    def _log(self, job, text):
        """A line of the export log; a scripted export prints it too."""
        log_to_console(job, text)
        if self.echo: print(text, flush=True)

    def _log_problem(self, job, text):
        """A log line about a file that was not written, or not as set up. The export goes on, and its end reports them."""
        self.problems.append(text.strip())
        self._log(job, text)

    def _finish(self, context, job, elapsed):
        """End an export that got through: log and report how it went, problems included."""
        self.cleanup(context)
        preset = self._preset()
        if preset: preset.last_export_time = elapsed
        count = len(self.problems)
        problems = f"{count} problem{'s' if count > 1 else ''}"
        if count:
            self._log(job, f"=== {problems.upper()} ===")
            for text in self.problems[:PROBLEMS_SHOWN]: self._log(job, text)
            if count > PROBLEMS_SHOWN: self._log(job, f"... and {count - PROBLEMS_SHOWN} more")
        self._log(job, f"=== BATCH EXPORT COMPLETE ({elapsed:.4f}s){f' WITH {problems.upper()}' if count else ''} ===")
        if count: self.report({'WARNING'}, f"Batch Export {self.preset_name} finished in {elapsed:.2f}s with {problems}, see the Console Log.")
        else: self.report({'INFO'}, f"Batch Export {self.preset_name} Complete in {elapsed:.2f}s.")
        redraw_sidebars(context)
        return {'FINISHED'}

    def _start(self, context):
        """Check the preset, start the worker for the objects with overrides and queue the others for direct writing.
        Only the work that has to happen at the click is done here (the checks, the snapshot the worker opens, its
        start); _poll does the rest. Returns {'RUNNING_MODAL'} while the worker runs or objects are queued."""
        self._timer = self.process = self.output = self.worker_dir = self.instance_arrays = None
        self.direct_queue, self.direct_total, self.direct_done, self.worker_done = collections.deque(), 0, 0, True
        self.total_operations, self.current_op = 1, 0
        self.crash_code, self.problems, self.last_poll = None, [], 0.0
        self.export_start_time = time.perf_counter()
        scene = context.scene

        preset_idx = self.preset_index if self.preset_index >= 0 else scene.batch_stl_preset_index
        if preset_idx < 0 or preset_idx >= len(scene.batch_stl_presets):
            self.report({'ERROR'}, f"No preset at index {preset_idx}")
            return {"CANCELLED"}
        scene.batch_stl_preset_index = preset_idx
        ensure_preset_uids(scene)
        preset = scene.batch_stl_presets[preset_idx]
        # Undo, reordering and scene switches invalidate pointers and indices: modal() and cleanup() find the preset
        # and its job again by these, and _export_direct the view layer whatever the window shows by then.
        self.scene_uid, self.preset_uid, self.preset_name = scene.session_uid, preset.uid, preset.name
        self.view_layer_name = context.view_layer.name
        job = get_job(preset, create=True)

        if job.is_exporting:
            self.report({'ERROR'}, f"{preset.name} is already exporting")
            return {'CANCELLED'}
        if not scene.batch_stl_root_dir:
            self.report({'ERROR'}, "Missing Root Directory")
            return {"CANCELLED"}
        if not is_preset_setup_valid(scene, preset):
            self.report({'ERROR'}, "Improper setup: One or more override fields are missing or invalid.")
            return {"CANCELLED"}

        try: branch = json.loads(self.branch) if self.branch else None
        except ValueError: branch = None
        paths = branch if self.branch_kind == 'FILES' else [branch]
        if self.branch and not (isinstance(paths, list) and paths and all(is_tree_path(path) for path in paths)):
            self.report({'ERROR'}, f"Invalid branch: {self.branch}")
            return {"CANCELLED"}

        for c in preset.collections: sync_collection_objects(c)
        preset_root = root_dir(scene)
        with cached_menu_items():
            clashes = find_export_clashes(scene, preset, preset_root)
            targets = list(iter_export_objects(scene, preset))
        if clashes:
            self.report({'ERROR'}, f"Export aborted: {len(clashes)} files would be written more than once (e.g. {next(iter(clashes.values()))}). Check the tree view.")
            return {"CANCELLED"}

        job.console_logs.clear()

        for c in preset.collections:
            # e.g. the collection was renamed or deleted: say so instead of reporting a complete export
            if c.export and c.collection_name and not bpy.data.collections.get(c.collection_name):
                self._log_problem(job, f"SKIPPED (collection not found): {c.collection_name}")

        # This process writes the objects without overrides that the view layer evaluates; the worker writes the rest,
        # in its copy, with their collections switched on. It tells them apart with the same test (is_direct) in the
        # job's view layer, which is this one: context.view_layer, as for the job file. While an object is edited the
        # worker writes everything (is_any_object_edited).
        editing = is_any_object_edited()
        live = set() if editing else live_collections(context.view_layer)
        objects_to_export_directly = [(c, obj_prop, bl_obj) for _c_idx, c, obj_prop, bl_obj, ovrs in targets if is_direct(bl_obj, ovrs, live)]
        needs_headless = len(objects_to_export_directly) < len(targets)
        base = blend_dir()
        in_branch = branch_matcher(branch, self.branch_kind)
        if in_branch:
            # The worker starts only when one of its files is in the branch
            direct_files = branch_files(preset, objects_to_export_directly, None, None, preset_root, base, in_branch)
            if needs_headless:
                with cached_menu_items():
                    worker_targets = [t for t in targets if not is_direct(t[3], t[4], live)]
                    needs_headless = is_any_in_branch(preset, worker_targets, preset_root, base, in_branch)
            if not direct_files and not needs_headless:
                self.report({'WARNING'}, f"Nothing to export in {'/'.join(paths[0][1:]) or paths[0][0]}")
                return {"CANCELLED"}
            what = '/'.join(paths[0][1:]) or paths[0][0]
            if self.branch_kind == 'SAME_NAME': what = f"every folder named {branch[-1]} at its depth"
            elif len(paths) > 1: what += f" and {len(paths) - 1} more"
            self._log(job, f"=== EXPORTING ONLY {what} ===")
        else:
            direct_files = branch_files(preset, objects_to_export_directly, None, None, preset_root, base)

        # The worker goes first: it takes a second or more to boot, while the direct objects are written meanwhile.
        # Its snapshot is taken before the direct export touches the scene (it unhides eye-hidden objects for a moment).
        if needs_headless and not self._start_worker(context, scene, preset, job, preset_root, branch, self.branch_kind, skip_direct=not editing):
            return {'CANCELLED'}

        # The paths are resolved already (the settings are the ones at the click); _export_direct finds the objects again by name.
        for c, obj_prop, bl_obj, filepath in direct_files:
            label = f"{preset.name} | {c.collection_name} | {bl_obj.name} | Permutation 1/1 | Batch 1/1"
            self.direct_queue.append((c.collection_name, bl_obj.name, filepath, label))
        self.direct_total = len(self.direct_queue)

        if not self.direct_queue and not needs_headless:
            return self._finish(context, job, time.perf_counter() - self.export_start_time)

        job.is_exporting, job.cancel_export, job.export_progress = True, False, 0.0
        return {'RUNNING_MODAL'}

    def _start_worker(self, context, scene, preset, job, preset_root, branch=None, branch_kind='FOLDER', skip_direct=True):
        """Save the snapshot the worker opens, write its job file and start it. False (reported, with nothing left behind)
        when it did not start, e.g. because the temp folder's disk is full."""
        job.export_status = "Spawning Worker... (0.0s)"
        t_spawn_start = time.perf_counter()
        try:
            autoexec = scripts_allowed()
            self.temp_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX)
            self.temp_blend = os.path.join(self.temp_dir, "batch_stl_export_temp.blend")
            self.job_json = os.path.join(self.temp_dir, "job.json")
            bpy.ops.wm.save_as_mainfile(filepath=self.temp_blend, copy=True, compress=False)
            # context.view_layer, as for `live` in _start: the worker skips the objects written directly by the same test
            # The worker opens a copy saved elsewhere: it gets the folders that relative paths start at from here.
            write_job_file(self.job_json, scene, context.view_layer, preset, preset_root, blend_dir(), skip_direct=skip_direct,
                           branch=branch, branch_kind=branch_kind)

            # The standby worker (when the preference keeps one ready) opens the snapshot as soon as it gets the job, so
            # Blender's boot is not part of the export. Otherwise a worker starts with WORKER_SCRIPT, which loads this
            # package from its folder and runs the job. Either way the worker writes its output to a file that _poll reads.
            standby = take_standby()
            if standby is not None and standby.send(self.temp_blend, self.job_json, autoexec):
                self.process, self.output, self.worker_dir = standby.process, standby.output, standby.folder
                how = f"standby worker, {time.perf_counter() - t_spawn_start:.4f}s"
            else:
                if standby is not None: standby.stop()
                self.output = WorkerOutput(os.path.join(self.temp_dir, "worker.log"))
                self.process = start_process(worker_args(autoexec, "-b", self.temp_blend, "-P", WORKER_SCRIPT, "--", "--batch-stl-headless", self.job_json), self.output.path)
                how = f"{time.perf_counter() - t_spawn_start:.4f}s Boot"
        except Exception as e:
            self.report({'ERROR'}, f"Failed to spawn headless Blender: {e}")
            self.cleanup(context)
            return False
        self._log(job, f"=== INITIATING HEADLESS EXPORT '{preset.name}' [{how}] ===")
        self.worker_done = False
        return True

    def _view_layer(self):
        """The view layer the export was started in, or None when it is gone. Not the context's: a window can switch to
        another scene while the export runs."""
        scene = next((s for s in bpy.data.scenes if s.session_uid == self.scene_uid), None)
        return scene.view_layers.get(self.view_layer_name) if scene else None

    def _export_direct(self, context, job, budget):
        """Write the queued objects without overrides, for about `budget` seconds (None: all of them), but at least one.
        The first call also collects the instances of all of them in one pass over the depsgraph."""
        t_start = time.perf_counter()
        view_layer = self._view_layer()
        if view_layer:
            view_layer.update()
            depsgraph = view_layer.depsgraph
        if self.instance_arrays is None:
            self._log(job, f"=== STARTING NATIVE DIRECT EXPORT ({self.direct_total} Objects) ===")
            objects = (find_direct_object(entry[0], entry[1]) for entry in self.direct_queue)
            self.instance_arrays = collect_instance_arrays(depsgraph, [ob for ob in objects if ob]) if view_layer else {}
        while self.direct_queue:
            collection_name, object_name, filepath, label = self.direct_queue.popleft()
            t_object = time.perf_counter()
            bl_obj = find_direct_object(collection_name, object_name)
            if view_layer is None: result_text = f"SKIPPED (the scene or view layer is gone): {filepath}"
            elif bl_obj and bl_obj.mode in EDITING_MODES:  # entered after the click: its modifiers may be missing now
                result_text = f"SKIPPED (in {bl_obj.mode.title()} Mode since the export started): {filepath}"
            elif bl_obj:
                result_text = export_object_stl(filepath, bl_obj, depsgraph, self.instance_arrays.get(bl_obj.name_full, ()))
            else:
                result_text = f"SKIPPED (object no longer in the collection): {filepath}"
            self.direct_done += 1
            result_line = f"  └─ {result_text} | {time.perf_counter() - t_object:.2f} s"
            self._log(job, label)
            (self._log if result_text == filepath else self._log_problem)(job, result_line)
            if budget is not None and time.perf_counter() - t_start >= budget: break
        if self.process is None: job.export_progress = self.direct_done / max(1, self.direct_total)

    def _preset(self):
        """The preset being exported, or None when an undo removed it (the export carries on regardless)."""
        return find_preset(self.scene_uid, self.preset_uid)

    def _job(self):
        return find_job(getattr(self, "scene_uid", 0), getattr(self, "preset_uid", ""))

    def _drain_output(self, job):
        """Process the lines the worker printed since the last poll. Returns True once it reported BATCH_STL_DONE."""
        for line in self.output.read_lines(stop="BATCH_STL_DONE"):
            if line.startswith("BATCH_STL_TOTAL:"):
                try: self.total_operations = int(line.split(":")[1])
                except Exception: pass
            elif line.startswith("BATCH_STL_PROGRESS:"):
                try:
                    self.current_op = int(line.split(":")[1])
                    job.export_progress = self.current_op / max(1, self.total_operations)
                except Exception: pass
            elif line.startswith("BATCH_STL_DONE"):
                return True
            elif line:
                (self._log_problem if is_problem_line(line) else self._log)(job, line)
        return False

    def modal(self, context, event):
        is_timer = event.type == 'TIMER' and time.perf_counter() - self.last_poll >= self.poll_pause
        result = self._poll(context, read_output=is_timer)
        if is_timer: self.last_poll = time.perf_counter()
        return {'PASS_THROUGH'} if result == {'RUNNING_MODAL'} else result

    def _poll(self, context, read_output=True):
        """One step of the export: stop on a cancel, write the next queued objects without overrides, process the worker's
        output, and finish once the queue is empty and the worker is done or gone. Returns {'RUNNING_MODAL'} until then."""
        try:
            job = self._job()
            if job is None:  # a file load cleared the jobs: this export belonged to a file that is gone
                self.cleanup(context)
                return {'CANCELLED'}

            if job.cancel_export:
                self.cleanup(context)
                self.report({'WARNING'}, f"Export cancelled for {self.preset_name}.")
                return {'CANCELLED'}

            if read_output:
                if self.direct_queue:
                    # Exports that run at the same time share the slice, so that together they leave the UI its time
                    running = sum(j.is_exporting for j in context.window_manager.batch_stl_jobs)
                    self._export_direct(context, job, None if self.direct_budget is None else self.direct_budget / max(1, running))
                elapsed = time.perf_counter() - self.export_start_time
                if not self.worker_done:
                    self.worker_done = self._drain_output(job)
                    if not self.worker_done and self.process.poll() is not None:
                        # The worker prints BATCH_STL_DONE right before exiting: read what it wrote after the first read
                        # (all of its output is in the file once it exited) before judging.
                        self.worker_done = self._drain_output(job)
                        # The objects without overrides do not depend on a worker that crashed: the queue is written
                        # all the same, before the crash is reported.
                        if not self.worker_done: self.worker_done, self.crash_code = True, self.process.returncode

                # worker_done is kept: the worker's DONE line is read once, and it may finish before the queue does.
                if self.worker_done and not self.direct_queue and self.crash_code is not None:
                    self.cleanup(context)
                    self._log(job, f"[!] CRASH DETECTED: Worker exited with code {self.crash_code} before finishing.")
                    self.report({'ERROR'}, f"Background worker crashed for preset {self.preset_name}.")
                    redraw_sidebars(context)
                    return {'CANCELLED'}
                if self.worker_done and not self.direct_queue: return self._finish(context, job, elapsed)

                if self.direct_queue: job.export_status = f"Direct {self.direct_done}/{self.direct_total} | {elapsed:.1f}s"
                elif self.total_operations > 1 or self.current_op > 0: job.export_status = f"Obj {self.current_op}/{self.total_operations} | {elapsed:.1f}s"
                else: job.export_status = f"Spawning Worker... ({elapsed:.1f}s)"
                redraw_sidebars(context)
        except Exception:
            traceback.print_exc()
            self.cleanup(context)
            self.report({'ERROR'}, "Unexpected error during batch export.")
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        # Called by Blender when the modal is torn down from outside (e.g. loading another file).
        self.cleanup(context)

    def cleanup(self, context=None):
        if context and getattr(self, '_timer', None):
            try: context.window_manager.event_timer_remove(self._timer)
            except Exception: pass
            self._timer = None
        try:
            job = self._job()
            if job: job.is_exporting, job.cancel_export, job.export_progress, job.export_status = False, False, 0.0, ""
        except Exception: pass
        if getattr(self, 'process', None):
            try:
                if self.process.poll() is None:
                    self.process.kill()
                    self.process.wait(timeout=1.0)
            except Exception: pass
        # The export's own folder, and the standby worker's (its output file) when it ran the export
        for folder in (getattr(self, 'temp_dir', None), getattr(self, 'worker_dir', None)):
            if folder and os.path.exists(folder): shutil.rmtree(folder, ignore_errors=True)
        # The next export's worker: started once this one is done, so it does not compete with it
        ensure_standby()

def remove_stale_temp_dirs():
    """Remove the temp folders of exports that crashed. A recent one may belong to an export running in another Blender
    instance (its worker reads the folder after loading the file), so only old ones go."""
    try:
        tmp = tempfile.gettempdir()
        for f in os.listdir(tmp):
            path = os.path.join(tmp, f)
            if f.startswith(TEMP_PREFIX) and time.time() - os.path.getmtime(path) > STALE_TEMP_AGE:
                shutil.rmtree(path, ignore_errors=True)
    except Exception: pass

def match_key(param, value):
    """A parameter (engine.override_param_key) and its value as text."""
    return json.dumps([*param, repr(value)])

class BatchSTLMatchValue(bpy.types.PropertyGroup):
    """One value of the file the popup was opened on. `name` is what the popup shows."""
    key: bpy.props.StringProperty()  # match_key
    use: bpy.props.BoolProperty(name="Must Match", description="Export only files with this value. Off: files with any value of this input")

class BATCH_STL_OT_export_matching(bpy.types.Operator):
    """The popup of Shift + a file's export button: the values the file is made with, each with a tick. It exports the
    files of the same object that have every ticked value, whatever they are called and in any folder."""
    bl_idname = "batch_stl.export_matching"
    bl_label = "Export Matching Files"
    bl_description = "Choose which values of this file to export the files of"
    bl_options = {'INTERNAL'}
    preset_index: bpy.props.IntProperty(default=-1, options={'SKIP_SAVE', 'HIDDEN'})
    branch: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})  # the file, as for the export operator
    values: bpy.props.CollectionProperty(type=BatchSTLMatchValue, options={'SKIP_SAVE'})
    object_name = ""
    files = ()  # (tree path, match keys) of every file of the object

    def invoke(self, context, event):
        if not self._load(context): return {'CANCELLED'}
        if not self.values: return self.execute(context)  # the object's only file: nothing to choose
        return context.window_manager.invoke_props_dialog(self, width=300, confirm_text="Export")

    def _load(self, context):
        """Read the file's values and the object's other files. False (reported) when the preset does not write it."""
        scene = context.scene
        preset = scene.batch_stl_presets[self.preset_index if self.preset_index >= 0 else scene.batch_stl_preset_index]
        if not is_preset_setup_valid(scene, preset):
            self.report({'ERROR'}, "Improper setup: One or more override fields are missing or invalid.")
            return False
        path = json.loads(self.branch)
        for c in preset.collections: sync_collection_objects(c)
        with cached_menu_items():
            found = object_variants(preset, list(iter_export_objects(scene, preset)), root_dir(scene), blend_dir(), path)
        if not found:
            self.report({'WARNING'}, f"Nothing to export in {'/'.join(path[1:])}")
            return False
        bl_obj, values, files = found
        self.object_name = bl_obj.name
        self.files = [(file_path, {match_key(*item) for item in file_values.items()}) for file_path, file_values in files]

        self.values.clear()
        last, last_is_tag = None, False  # the value of the last part of the filename, or of the last folder without one
        for param, (value, dirs, tags) in values.items():
            key = match_key(param, value)
            if all(key in keys for _path, keys in self.files): continue  # the same in every file
            item = self.values.add()
            item.key, item.name = key, f"{param[-1]}: {'_'.join(tags) or '/'.join(dirs) or value}"
            if tags or (dirs and not last_is_tag): last, last_is_tag = key, bool(tags)
        # The ticks of the last export come back on a file that has all of those values
        try: ticked = set(json.loads(context.window_manager.batch_stl_match_values))
        except (ValueError, TypeError): ticked = set()
        if not ticked or not ticked <= {item.key for item in self.values}: ticked = {last}
        for item in self.values: item.use = item.key in ticked
        return True

    def matching(self):
        """The tree paths of the files with every ticked value."""
        ticked = {item.key for item in self.values if item.use}
        return [file_path for file_path, keys in self.files if ticked <= keys]

    def check(self, context): return True  # redraw after a tick: the count follows it

    def draw(self, context):
        layout = self.layout
        layout.label(text=self.object_name, icon='FILE_3D')
        col = layout.column(align=True)
        for item in self.values: col.prop(item, "use", text=item.name)
        layout.label(text=f"Exports {len(self.matching())} of {len(self.files)} files")

    def execute(self, context):
        if not self.files and not self._load(context): return {'CANCELLED'}
        if self.values: context.window_manager.batch_stl_match_values = json.dumps([item.key for item in self.values if item.use])
        try:  # is_repeat: Shift may still be held
            bpy.ops.export_scene.batch_stl_multi('INVOKE_DEFAULT', preset_index=self.preset_index, branch=json.dumps(self.matching()),
                                                 branch_kind='FILES', is_repeat=True)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e).removeprefix("Error: ").strip())
            return {'CANCELLED'}
        return {'FINISHED'}

classes = (BATCH_STL_OT_cancel_export, EXPORT_OT_batch_stl_multi, BatchSTLMatchValue, BATCH_STL_OT_export_matching)
