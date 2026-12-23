"""What runs in the headless worker process: the job manifest, applying and reverting overrides on the scene, and the
export loop (run_headless_export). The worker starts with WORKER_SCRIPT (headless_main.py)."""
import os
import json
import time
import sys

import bpy

from .nodes import (cached_menu_items, clean_node_name, find_interface_input, get_modifier_input,
    get_modifier_socket_identifier, set_modifier_input)
from .paths import resolve_path
from .engine import MockOverride, count_and_keep_combinations, generate_named_combinations, get_input_value
from .targets import (EDITING_MODES, branch_batches, branch_files, branch_matcher, group_by_signature, is_direct, iter_export_objects,
    live_collections)
from .stl import collect_instance_arrays, export_object_stl

# Variants the worker keeps from counting for the export (about 2 KB each); past this many they are generated again
KEEP_VARIANTS = 20000

def reconstruct_overrides_for_combo(combo):
    grouped = {}
    for ovr, inp in combo:
        target_key = (ovr.override_target, ovr.parent_group_ptr, ovr.node_name, getattr(ovr, "level", "NONE"))
        grouped.setdefault(target_key, []).append(inp)
    return [MockOverride(tgt, ptr, name, inputs, lvl) for (tgt, ptr, name, lvl), inputs in grouped.items()]

def capture_baseline_states(overrides, target_objects):
    global_states, mod_states = [], []
    processed_node_sockets, processed_mod_sockets = set(), set()

    for ovr in overrides:
        if ovr.override_target == 'NODE' and ovr.parent_group_ptr and ovr.node_name:
            parent_tree = ovr.parent_group_ptr
            target_node = parent_tree.nodes.get(clean_node_name(ovr.node_name))
            if not target_node: continue
            for inp in ovr.inputs:
                socket = target_node.inputs.get(inp.input_name)
                if not socket: continue
                key = (parent_tree.name, target_node.name, inp.input_name)
                if key not in processed_node_sockets:
                    link = socket.links[0] if socket.is_linked else None
                    link_from = (link.from_socket, link.is_muted) if link else None
                    default_v = socket.default_value.copy() if hasattr(socket.default_value, "copy") else socket.default_value
                    global_states.append(('SOCKET', socket, default_v, link_from, parent_tree))
                    processed_node_sockets.add(key)

        elif ovr.override_target == 'MODIFIER' and ovr.parent_group_ptr:
            for inp in ovr.inputs:
                ident = get_modifier_socket_identifier(ovr.parent_group_ptr, inp.input_name)
                if not ident: continue
                for obj in target_objects:
                    for mod in obj.modifiers:
                        if mod.type == 'NODES' and mod.node_group == ovr.parent_group_ptr:
                            key = (obj.name, mod.name, ident)
                            orig_val = get_modifier_input(mod, ident)
                            if key not in processed_mod_sockets and orig_val is not None:
                                mod_states.append((mod, ident, orig_val))
                                processed_mod_sockets.add(key)
    return global_states, mod_states

def link_missing_collections(scene, collections):
    """Link the mapped collections that are not in `scene` at all (e.g. only in another scene) into its master
    collection, so that its view layers can evaluate them. One inside another of them comes in with that one. Only ever
    in the worker's copy. Returns the names of the linked ones."""
    in_scene = set(scene.collection.children_recursive)
    missing = sorted((col for col in collections if col not in in_scene), key=lambda col: col.name)
    nested = {child for col in missing for child in col.children_recursive}
    linked = []
    for col in missing:
        if col in nested: continue
        scene.collection.children.link(col)
        linked.append(col.name)
    return linked

def layer_collection_tree(view_layer):
    """[(layer collection, parent collection name)] of the view layer in tree order (parents before their children),
    without the master collection, which cannot be excluded."""
    out = []
    def walk(lc, parent):
        for child in lc.children:
            out.append((child, parent))
            walk(child, child.collection.name)
    walk(view_layer.layer_collection, None)
    return out

def batch_collections(tree, batch_objects):
    """Names of the collections a batch needs switched on: those of its objects and their parents (in `tree`, see
    layer_collection_tree)."""
    parents = {lc.collection.name: parent for lc, parent in tree}
    keep = set()
    for obj in batch_objects:
        for col in obj.users_collection:
            name = col.name
            while name in parents and name not in keep:
                keep.add(name)
                name = parents[name]
    return keep

def isolate_batch(tree, batch_objects):
    """Switch on what a batch exports, in the worker's copy, and exclude everything else: the collections of its objects
    and their parents are included and enabled in viewports, and so are the objects. The view layer as saved does not
    matter, so an excluded or disabled collection is exported like any other. Collections that only a node or modifier
    reads (a basemesh, cutters) stay excluded: Blender evaluates what is referenced all the same. Every batch sets every
    layer collection, so exclusion needs nothing restored.

    Returns the collections and objects it enabled in viewports, for restore_disabled after the batch: unlike exclusion,
    that flag belongs to the collection or object itself, and a collection instance of a later batch reading them
    leaves out what is disabled in viewports.

    Tree order matters: setting `exclude` on a layer collection sets it on its children too (and including it again
    restores what they had), so a parent is set before its children."""
    keep = batch_collections(tree, batch_objects)
    enabled = []
    for lc, _parent in tree:
        on = lc.collection.name in keep
        if lc.exclude == on: lc.exclude = not on
        if on and lc.collection.hide_viewport:
            lc.collection.hide_viewport = False
            enabled.append(lc.collection)
    for obj in batch_objects:
        if obj.hide_viewport:
            obj.hide_viewport = False
            enabled.append(obj)
    return enabled

def restore_disabled(enabled):
    """Disable in viewports again what isolate_batch enabled."""
    for id_data in enabled: id_data.hide_viewport = True

def leave_edit_modes():
    """Put the objects the snapshot was saved with in Edit or Sculpt Mode back in Object Mode: in these modes Blender
    leaves out the modifiers that are not shown in the mode. The edits so far are kept."""
    for obj in [ob for ob in bpy.data.objects if ob.mode in EDITING_MODES]:
        # The scene it was edited in may be another one than the exported one, which can still use the object
        scene, view_layer = next(((s, vl) for s in bpy.data.scenes for vl in s.view_layers if vl.objects.get(obj.name) == obj), (None, None))
        if scene is None: continue
        view_layer.objects.active = obj
        try:
            with bpy.context.temp_override(scene=scene, view_layer=view_layer, object=obj, active_object=obj):
                bpy.ops.object.mode_set(mode='OBJECT')
        except RuntimeError as e: print(f"WARNING: could not leave {obj.mode.title()} Mode of '{obj.name}', some of its modifiers may be missing: {e}", flush=True)

_reported_failures = set()

def report_apply_failure(target, input_name, value, error):
    """Log a value Blender rejects (e.g. a menu item that no longer exists) once instead of exporting silently."""
    msg = f"WARNING: could not set {target} > {input_name} to {value!r} ({error}); the file has the value set in the scene"
    if msg not in _reported_failures:
        _reported_failures.add(msg)
        print(msg, flush=True)

def file_path_value(value, socket, base_dir):
    """A string for `socket` (a node's socket or a group's interface socket). A `//` path in a file path socket starts
    at the folder of the .blend file (`base_dir`), not at the worker's copy: Blender remaps the paths stored in the copy
    when it saves it, but not the text of an override."""
    if not base_dir or not isinstance(value, str) or not value.startswith("//"): return value
    subtype = socket.subtype if hasattr(socket, "subtype") else socket.bl_rna.properties["default_value"].subtype
    return resolve_path(value, base_dir) if subtype == 'FILE_PATH' else value

def apply_overrides(overrides, target_objects, base_dir=""):
    """Write the values of a variant to the sockets and modifiers. `base_dir`: see file_path_value. Returns the
    override_targets() keys of the values Blender rejected: their sockets may still hold the previous variant's value."""
    rejected = set()
    trees_to_update, objects_to_update = set(), set()
    for override in overrides:
        if override.override_target == 'NODE' and override.parent_group_ptr and override.node_name:
            parent_tree = override.parent_group_ptr
            target_node = parent_tree.nodes.get(clean_node_name(override.node_name))
            if not target_node: continue
            for inp in override.inputs:
                socket = target_node.inputs.get(inp.input_name)
                if not socket: continue
                if socket.is_linked: parent_tree.links.remove(socket.links[0])
                val = file_path_value(get_input_value(inp), socket, base_dir)
                if val is not None:
                    try:
                        if socket.default_value != val:
                            socket.default_value = val
                            trees_to_update.add(parent_tree)
                    except (TypeError, ValueError) as e:
                        report_apply_failure(f"{parent_tree.name} > {target_node.name}", inp.input_name, val, e)
                        rejected.add(('NODE', parent_tree.name, target_node.name, inp.input_name))

        elif override.override_target == 'MODIFIER' and override.parent_group_ptr:
            for inp in override.inputs:
                item = find_interface_input(override.parent_group_ptr, inp.input_name)
                val = get_input_value(inp)
                if not item or val is None: continue
                ident, val = item.identifier, file_path_value(val, item, base_dir)
                for obj in target_objects:
                    for mod in obj.modifiers:
                        if mod.type == 'NODES' and mod.node_group == override.parent_group_ptr and get_modifier_input(mod, ident) != val:
                            try: set_modifier_input(mod, ident, val)
                            except (TypeError, ValueError) as e:
                                report_apply_failure(f"{obj.name} > {mod.name}", inp.input_name, val, e)
                                rejected.add(('MODIFIER', override.parent_group_ptr.name, ident))
                                continue
                            objects_to_update.add(obj)
    for tree in trees_to_update: tree.update_tag()
    # Setting modifier inputs from Python does not reliably re-evaluate the object, so tag it explicitly.
    for obj in objects_to_update: obj.update_tag()
    return rejected

def override_targets(overrides):
    """Keys of the sockets an override list writes, matching the baseline states revert_overrides() restores."""
    keys = set()
    for ovr in overrides:
        if not ovr.parent_group_ptr: continue
        for inp in ovr.inputs:
            if ovr.override_target == 'NODE':
                keys.add(('NODE', ovr.parent_group_ptr.name, clean_node_name(ovr.node_name), inp.input_name))
            else:
                keys.add(('MODIFIER', ovr.parent_group_ptr.name, get_modifier_socket_identifier(ovr.parent_group_ptr, inp.input_name)))
    return keys

def revert_overrides(global_states, mod_states, target_objects, skip=frozenset()):
    """Restore the baseline values and links; sockets whose override_targets() key is in `skip` are left alone."""
    objects_to_update = set()
    for mod, ident, orig_val in mod_states:
        try:
            if skip and ('MODIFIER', mod.node_group.name, ident) in skip: continue
            if get_modifier_input(mod, ident) != orig_val:
                set_modifier_input(mod, ident, orig_val)
                objects_to_update.add(mod.id_data)
        except Exception: pass
    for obj in objects_to_update:
        try: obj.update_tag()
        except Exception: pass

    trees_to_update = set()
    for state in global_states:
        if state[0] == 'SOCKET':
            _, socket, original_val, link_from, parent_tree = state
            try:
                if skip and ('NODE', parent_tree.name, socket.node.name, socket.name) in skip: continue
                is_diff = (socket.default_value != original_val)
                if hasattr(is_diff, "__iter__"): is_diff = any(is_diff)
                if is_diff:
                    socket.default_value = original_val
                    trees_to_update.add(parent_tree)
                if link_from and not any(l.from_socket == link_from[0] for l in socket.links):
                    parent_tree.links.new(link_from[0], socket).is_muted = link_from[1]
                    trees_to_update.add(parent_tree)
            except Exception: pass

    for tree in trees_to_update:
        try: tree.update_tag()
        except Exception: pass

# The script the worker process starts with: it loads this package and calls run_headless_export
WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "headless_main.py")

def write_job_file(path, scene, view_layer, preset, root_dir, base_dir, skip_direct, branch=None, branch_kind='FOLDER'):
    """The job manifest run_headless_export reads: the preset (by uid) of `scene` to export, evaluated in `view_layer`
    (one of the scene's), to `root_dir` (absolute). `base_dir` is the folder `//` sub-folders start at, the .blend file's:
    the worker opens a copy saved elsewhere. skip_direct: the objects without overrides were already written. branch:
    only the files of this branch of the tree view (targets.branch_matcher), or None for all of them."""
    with open(path, 'w', encoding="utf-8") as f:
        json.dump({"scene": scene.name, "view_layer": view_layer.name, "preset_uid": preset.uid, "root_dir": root_dir,
                   "base_dir": base_dir, "start_time": time.time(), "skip_direct": skip_direct,
                   "branch": list(branch) if branch else None, "branch_kind": branch_kind}, f)

def run_headless_export(job_file_path):
    try:
        with open(job_file_path, 'r', encoding="utf-8") as f: job_data = json.load(f)
        scene_name, view_layer_name, preset_uid = job_data["scene"], job_data["view_layer"], job_data["preset_uid"]
        root_dir, start_time_unix, skip_direct = job_data["root_dir"], job_data["start_time"], job_data["skip_direct"]
        base_dir = job_data["base_dir"]
        in_branch = branch_matcher(job_data.get("branch"), job_data.get("branch_kind", 'FOLDER'))
    except Exception as e:
        print(f"ERROR: Failed to load job manifest: {e}", flush=True)
        sys.exit(1)

    # The scene and view layer the export was started from. A background load opens the scene of the saved file's
    # first window, which may be another one (e.g. a second window showing another scene).
    scene = bpy.data.scenes.get(scene_name)
    view_layer = scene.view_layers.get(view_layer_name) if scene else None
    if view_layer is None:
        print(f"ERROR: View layer '{view_layer_name}' of scene '{scene_name}' not found", flush=True)
        sys.exit(1)
    preset = next((p for p in scene.batch_stl_presets if p.uid == preset_uid), None) if preset_uid else None
    if preset is None:
        print("ERROR: Preset not found", flush=True)
        sys.exit(1)
    # Show them in the window too, so that the context (e.g. scripted drivers) matches. The scene first: switching
    # scenes resets the window's view layer.
    window = bpy.context.window
    if window:
        window.scene = scene
        window.view_layer = view_layer

    leave_edit_modes()

    print("\n  [Phase 0] Evaluating Targets and Building Depsgraph Culling Maps...", flush=True)
    t_phase0_start = time.perf_counter()

    # Objects whose effective overrides are identical share one batch (one set of variants, one depsgraph pass). The
    # main process already wrote the objects without overrides that the job's view layer evaluates (skip_direct): the
    # same test, on the view layer as saved at the click, before isolate_batch changes it.
    live = live_collections(view_layer)
    targets = list(iter_export_objects(scene, preset))
    batches = group_by_signature(t for t in targets if not (skip_direct and is_direct(t[3], t[4], live)))
    if in_branch:
        with cached_menu_items(): batches, branch_counts = branch_batches(preset, batches, root_dir, base_dir, in_branch)

    if not batches:
        print("  └─ No active objects to export.\nBATCH_STL_DONE", flush=True)
        sys.exit(0)

    mapped = {bpy.data.collections[c.collection_name] for _ovrs, items in batches.values() for c, _obj_prop, _bl_obj in items}
    linked = link_missing_collections(scene, mapped)
    for name in linked:
        print(f"    ├─ Linked '{name}' into scene '{scene.name}' to export it (it is not in the scene)", flush=True)
    tree = layer_collection_tree(view_layer)
    needed = set().union(*(batch_collections(tree, [item[2] for item in items]) for _ovrs, items in batches.values()))
    linked_tree = {c.name for name in linked for c in (bpy.data.collections[name], *bpy.data.collections[name].children_recursive)}
    switched_on = sorted(needed - {c.name for c in live} - linked_tree)
    if switched_on:
        print(f"    ├─ Exporting collections the view layer excludes or disables: {', '.join(switched_on)}", flush=True)

    print(f"    ├─ Mapped {len(tree)} collections for depsgraph culling in {time.perf_counter() - t_phase0_start:.4f}s", flush=True)

    # The progress total needs every batch's count first. Variants that only enumerating counts are kept from that pass
    # (up to KEEP_VARIANTS in all) for the export below.
    batch_variants, keep = {}, KEEP_VARIANTS
    with cached_menu_items():
        for sig, (ovrs, _items) in batches.items():
            batch_variants[sig] = count_and_keep_combinations(ovrs, keep)
            keep -= len(batch_variants[sig][1] or ())
    if in_branch: total_ops = sum(branch_counts.values())
    else: total_ops = sum(len(items) * batch_variants[sig][0] for sig, (_ovrs, items) in batches.items())
    print(f"BATCH_STL_TOTAL:{total_ops}", flush=True)

    current_op_step, batch_counter, first_export_started = 0, 1, False

    for signature, (all_overrides, batch_items) in batches.items():
        num_combinations, variants = batch_variants.pop(signature)
        if variants is None: variants = generate_named_combinations(all_overrides)
        batch_objects = {item[2] for item in batch_items}
        enabled = isolate_batch(tree, batch_objects)

        baseline_global_states, baseline_mod_states = capture_baseline_states(all_overrides, batch_objects)

        try:
            for combo_idx, (combo, tags_by_level, paths_by_level) in enumerate(variants):
                # The paths come from the names alone: a variant with no file in the branch is skipped before it is built
                files = branch_files(preset, batch_items, tags_by_level, paths_by_level, root_dir, base_dir, in_branch)
                if not files: continue
                t_perm_start = time.perf_counter()
                if not first_export_started:
                    print(f"=== Headless init took {time.time() - start_time_unix:.2f} s to start first export ===", flush=True)
                    first_export_started = True

                # A parameter left out of this variant (no value applies to its branch) must be back at its baseline,
                # not keep what the previous variant set.
                combo_overrides = reconstruct_overrides_for_combo(combo)
                written = override_targets(combo_overrides)
                revert_overrides(baseline_global_states, baseline_mod_states, batch_objects, skip=written)
                rejected = apply_overrides(combo_overrides, batch_objects, base_dir)
                if rejected: revert_overrides(baseline_global_states, baseline_mod_states, batch_objects, skip=written - rejected)
                view_layer.update()
                depsgraph = view_layer.depsgraph
                instance_arrays = collect_instance_arrays(depsgraph, batch_objects)

                for c, obj_prop, bl_obj, filepath in files:
                    result_text = export_object_stl(filepath, bl_obj, depsgraph, instance_arrays.get(bl_obj.name_full, ()))

                    print(f"{preset.name} | {c.collection_name} | {bl_obj.name} | Permutation {combo_idx + 1}/{num_combinations} | Batch {batch_counter}/{len(batches)}\n  └─ {result_text} | {time.perf_counter() - t_perm_start:.2f} s", flush=True)
                    current_op_step += 1
                    print(f"BATCH_STL_PROGRESS:{current_op_step}", flush=True)

        finally:
            revert_overrides(baseline_global_states, baseline_mod_states, batch_objects)
            restore_disabled(enabled)
            view_layer.update()

        batch_counter += 1

    print("BATCH_STL_DONE", flush=True)
    sys.exit(0)
