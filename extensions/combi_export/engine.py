"""Combination engine: the override stack flattened into MockOverrides and resolved (most specific level wins), its
parameter pools, and the branch walker that generates every variant with its folders and filename tokens
(ARCHITECTURE.md, Scoping & Inheritance, Branching & Merging)."""
import math

import bpy

from .common import COUNT_LIMIT, MAX_SWEEP_STEPS
from .nodes import clean_node_name, get_menu_switch_items
from .naming import (LIFT, SCOPE_KINDS, VALUE_SLOT, folder_setting_parts, segment_tags, split_path_parts, split_tag_parts,
    value_field_anchors, value_parts)
from .fields import parse_number, string_sweep_values, sweep_numbers

def get_input_value(inp):
    if inp.override_type == 'BOOLEAN': return inp.value_menu.lower() == 'true'
    elif inp.override_type == 'INT':
        try: return int(inp.value_string)
        except ValueError: return 0
    elif inp.override_type == 'FLOAT':
        try: return float(inp.value_string)
        except ValueError: return 0.0
    elif inp.override_type == 'STRING': return inp.value_string
    elif inp.override_type == 'MENU': return inp.value_menu
    return None

# More specific levels win: an Object override replaces the Collection/Preset/Global value of the same socket.
LEVEL_RANK = {"NONE": -1, "GLOBAL": 0, "PRESET": 1, "COLLECTION": 2, "OBJECT": 3}

def override_param_key(ovr, input_name):
    """Identity of one overridden socket, independent of the hierarchy level that defines it."""
    pg_name = ovr.parent_group_ptr.name if ovr.parent_group_ptr else ""
    node = clean_node_name(ovr.node_name) if ovr.override_target == 'NODE' else ""
    return (ovr.override_target, pg_name, node, input_name)

def resolve_overrides(overrides):
    """Drop inherited values of a socket whenever a more specific level also defines that socket."""
    best_rank = {}
    for ovr in overrides:
        rank = LEVEL_RANK.get(ovr.level, -1)
        for inp in ovr.inputs:
            key = override_param_key(ovr, inp.input_name)
            best_rank[key] = max(best_rank.get(key, rank), rank)

    resolved = []
    for ovr in overrides:
        rank = LEVEL_RANK.get(ovr.level, -1)
        kept = [inp for inp in ovr.inputs if best_rank[override_param_key(ovr, inp.input_name)] == rank]
        naming = tuple(getattr(ovr, k, "") for k in ("ng_sub_path", "node_sub_path", "ng_tag", "node_tag"))
        # A block whose values are all replaced keeps its sub-folder and tag, like a block without inputs: they name
        # what the stack puts below them, wherever its values come from (a Global '\G' over Size keeps G/ when an
        # object sets its own Size)
        if kept or not ovr.inputs or any(naming): resolved.append(MockOverride(ovr.override_target, ovr.parent_group_ptr, ovr.node_name, kept, ovr.level, *naming, getattr(ovr, "group_uid", None)))
    return resolved

def get_override_signature(overrides):
    """Hashable fingerprint of everything that decides which variants an object gets and how they are named."""
    sig = []
    for ovr in overrides:
        inputs_sig = tuple(
            (inp.input_name, inp.override_type, get_input_value(inp), inp.use_sweep, inp.sweep_range,
             inp.sweep_start, inp.sweep_step, inp.sweep_count,
             inp.use_tag, inp.tag, inp.use_dir, inp.dir_tag)
            for inp in ovr.inputs
        )
        block_sig = tuple(getattr(ovr, k, "") for k in ("ng_sub_path", "node_sub_path", "ng_tag", "node_tag"))
        sig.append((ovr.level, override_param_key(ovr, ""), block_sig, inputs_sig, ovr.folders))
    return tuple(sig)

class MockInput:
    def __init__(self, base_inp, override_val, is_temp=False):
        self.input_name = getattr(base_inp, 'input_name', getattr(base_inp, 'name', ''))
        self.name = self.input_name
        self.override_type = base_inp.override_type
        source = override_val if is_temp else base_inp
        self.use_tag = getattr(source, "use_tag", False)
        self.tag = getattr(source, "tag", "")
        self.use_dir = getattr(source, "use_dir", False)
        self.dir_tag = getattr(source, "dir_tag", "")
        self.use_sweep = getattr(source, "use_sweep", False)
        self.sweep_range = getattr(source, "sweep_range", "")
        self.sweep_start = getattr(source, "sweep_start", "0")
        self.sweep_step = getattr(source, "sweep_step", "1")
        self.sweep_count = getattr(source, "sweep_count", "2")
        self._val = override_val
        self._is_temp = is_temp

    @property
    def value_string(self): return self._val.value_string if self._is_temp else str(self._val)
    @property
    def value_menu(self): return self._val.value_menu if self._is_temp else str(self._val)

class MockOverride:
    def __init__(self, target, ptr, node_name, inputs, level="NONE", ng_sub_path="", node_sub_path="", ng_tag="", node_tag="", group_uid=None):
        self.override_target = target
        self.parent_group_ptr = ptr
        self.node_name = node_name
        self.inputs = inputs
        self.level = level
        self.ng_sub_path = ng_sub_path
        self.node_sub_path = node_sub_path
        self.ng_tag = ng_tag
        self.node_tag = node_tag
        self.group_uid = group_uid  # the override-table node group this node belongs to (see _known_branch_dirs)
        self.folders = ()  # the plain folder settings above it, when the stack names one (see attach_folders)

def get_sorted_values(ng_ptr, node_obj, inp, values):
    menu_order = {}
    if inp and getattr(inp, "override_type", "") == 'MENU':
        items = get_menu_switch_items(ng_ptr, getattr(node_obj, "name", ""), getattr(inp, "name", "")) if ng_ptr else []
        menu_order = {val: idx for idx, val in enumerate(items)}

    def value_sort_key(x):
        idx, val = x
        if val is None:
            return (float('-inf'), idx)
        if getattr(val, "use_sweep", False):
            if inp.override_type in ('FLOAT', 'INT'):
                try: return (float(val.sweep_start), idx)
                except ValueError: return (float('-inf'), idx)
            return ("", idx) if getattr(inp, "override_type", "") == 'STRING' else (0, idx)
        else:
            if inp.override_type in ('FLOAT', 'INT'):
                try:
                    return (float(val.value_string), idx)
                except ValueError:
                    return (float('-inf'), idx)
            if inp.override_type == 'STRING': return (val.value_string, idx)
            if inp.override_type in ('MENU', 'BOOLEAN'): return (menu_order.get(val.value_menu, float('inf')), idx)
            return (0, idx)

    indexed_values = list(enumerate(values))
    indexed_values.sort(key=value_sort_key)
    return indexed_values

def get_flat_overrides(nodegroups, level="NONE"):
    overrides = []
    if not nodegroups: return overrides
    for ng in nodegroups:
        ng_ptr = bpy.data.node_groups.get(ng.group_name)
        if not ng_ptr: continue
        for node in ng.nodes:
            target = 'MODIFIER' if not node.name or node.name == "<Modifier Interface>" else 'NODE'

            temp_inputs = []
            for inp in node.inputs:
                for _, val in get_sorted_values(ng_ptr, node, inp, inp.values):
                    temp_inputs.append(MockInput(inp, val, is_temp=True))

            block_fields = (getattr(ng, "sub_path", ""), getattr(node, "sub_path", ""), getattr(ng, "tag", ""), getattr(node, "tag", ""))
            if temp_inputs or any(block_fields):
                overrides.append(MockOverride(target, ng_ptr, node.name, temp_inputs, level, *block_fields, ng.as_pointer()))
    return overrides

def parse_sweep_values(ovr, inp):
    if inp.override_type == 'BOOLEAN':
        return [True, False]
    elif inp.override_type == 'STRING':
        return string_sweep_values(inp.sweep_range) or [""]
    elif inp.override_type in ['INT', 'FLOAT']:
        # Validation flags every fallback below (see number_sweep_values); they only keep imported data drawable
        is_float = (inp.override_type == 'FLOAT')
        try: start = parse_number(getattr(inp, "sweep_start", "0"), inp.override_type)
        except ValueError: start = 0.0 if is_float else 0
        try: step = parse_number(getattr(inp, "sweep_step", "1"), inp.override_type)
        except ValueError: step = 1.0 if is_float else 1
        try: count = int(getattr(inp, "sweep_count", "2"))
        except ValueError: count = 2
        return sweep_numbers(start, step, min(max(count, 1), MAX_SWEEP_STEPS), inp.override_type)
    elif inp.override_type == 'MENU':
        items = get_menu_switch_items(ovr.parent_group_ptr, ovr.node_name, inp.input_name)
        return items if items else [""]
    return []

def _build_override_pools(overrides):
    grouped_inputs = {}
    for ovr in overrides:
        for inp in ovr.inputs:
            grouped_inputs.setdefault(override_param_key(ovr, inp.input_name), []).append((ovr, inp))

    pools = []
    for pairs in grouped_inputs.values():
        value_groups = {}
        for ovr, inp in pairs:
            vals_to_process = parse_sweep_values(ovr, inp) if getattr(inp, "use_sweep", False) else [get_input_value(inp)]
            for val in vals_to_process:
                # A value given twice with another naming (2 in folder A, and a sweep 1 to 3 in folder B) is two steps
                naming = tuple((getattr(inp, field) or VALUE_SLOT) if getattr(inp, use) else None for use, field in (("use_dir", "dir_tag"), ("use_tag", "tag")))
                value_groups.setdefault((val, naming), []).append((ovr, MockInput(inp, val)))
        if value_groups: pools.append(list(value_groups.values()))
    return pools

def count_override_combinations(overrides, cache=None, limit=COUNT_LIMIT):
    """Number of variants. When no value can fall outside a branch, every combination of values is a variant and the
    count is the product of the parameter pool sizes. Otherwise the variants are enumerated, which stops above `limit`
    (the result is then limit + 1; None counts them all). With `cache` (a dict), objects with the same overrides are
    counted once."""
    sig = None
    if cache is not None:
        sig = get_override_signature(overrides)
        if sig in cache: return cache[sig]
    known_before = _known_branch_dirs(overrides)
    if _has_branch_anchors(overrides, known_before):
        count = 0
        for _ in generate_named_combinations(overrides, known_before):
            count += 1
            if limit is not None and count > limit: break
    else:
        count = math.prod(len(pool) for pool in _build_override_pools(overrides))
    if cache is not None: cache[sig] = count
    return count

def count_and_keep_combinations(overrides, keep):
    """(number of variants, the variants or None), for a caller that needs the number before it goes through them (the
    worker's progress total). With branch anchors only enumerating counts them, so up to `keep` variants are kept from
    that pass instead of being generated twice (None when there are more). Without anchors the count is a product and
    nothing is kept: generating costs little more than reading a list would."""
    known_before = _known_branch_dirs(overrides)
    if not _has_branch_anchors(overrides, known_before):
        return math.prod(len(pool) for pool in _build_override_pools(overrides)), None
    count, kept = 0, []
    for variant in generate_named_combinations(overrides, known_before):
        count += 1
        if kept is not None:
            if count > keep: kept = None
            else: kept.append(variant)
    return count, kept

def _has_branch_anchors(overrides, known_before):
    """Whether a block or an explicitly named value names a branch name created above it, or a plain folder setting.
    Only then can a value be inactive in some branches (see walk_override_branch)."""
    if known_before["lifts"]: return True
    for ovr in overrides:
        known = known_before.get(id(ovr), frozenset())
        for is_group, block_dirs, block_tags in _block_name_parts(ovr):
            b_known = known_before.get(("group", id(ovr)), known) if is_group else known
            block_tags = segment_tags(block_tags, lambda n: ("tag", n) in b_known)
            if any(("dir", n) in b_known for n in block_dirs) or any(("tag", n) in b_known for n in block_tags): return True
        for inp in ovr.inputs:
            known_inp = known_before.get((id(ovr), inp.input_name), known)
            for kind, anchors in value_field_anchors(inp).items():
                if kind == "tag": anchors = segment_tags(anchors, lambda n: ("tag", n) in known_inp)
                if any((kind, n) in known_inp for n in anchors): return True
    return False

# The walker runs once or more per variant, so what it derives from an override or a pool value (which never change
# during a generation) is cached on the MockOverride / MockInput.
def _cached(obj, attr, compute):
    value = obj.__dict__.get(attr)
    if value is None: value = obj.__dict__[attr] = compute()
    return value

def _block_name_parts(ovr):
    """[(is_group, folder names, filename tokens)] of an override's blocks that name any: its node group's sub-folder
    and tag, then its node's. Each block is placed on its own (like the UI's BranchScope.enter_block), so a node
    folder / tag can merge into its group's."""
    return _cached(ovr, "_block_parts", lambda: [parts for parts in (
        (True, split_path_parts(ovr.ng_sub_path), split_tag_parts(ovr.ng_tag)),
        (False, split_path_parts(ovr.node_sub_path), split_tag_parts(ovr.node_tag))) if parts[1] or parts[2]])

def _input_names(ovr):
    return _cached(ovr, "_input_names", lambda: list(dict.fromkeys(i.input_name for i in ovr.inputs)))

def _param_key(ovr, input_name):
    keys = _cached(ovr, "_param_keys", dict)
    key = keys.get(input_name)
    if key is None: key = keys[input_name] = override_param_key(ovr, input_name)
    return key

def _value_name_parts(inp):
    """{kind: (anchors, names)} one pool value contributes (see value_name_parts)."""
    return _cached(inp, "_name_parts", lambda: value_parts(inp, get_input_value(inp)))

def value_branch_names(ovr, inp, kind, known=frozenset(), chain=None):
    """Folder names (kind "dir") or filename tokens (kind "tag") one override value can generate (every sweep step
    included), anchors first, in order. Tag chains are split against the names `known` before the value. `chain`
    replaces the typed folder names (see _lift_chain)."""
    vals = parse_sweep_values(ovr, inp) if getattr(inp, "use_sweep", False) else [get_input_value(inp)]
    names = []
    for val in vals:
        anchors, new = value_parts(inp, val)[kind]
        if kind == "tag": anchors = segment_tags(anchors, lambda n: (kind, n) in known)
        elif chain is not None: anchors = chain
        names.extend(n for n in anchors + new if n not in names)
    return names

# --- Folders of the plain settings ------------------------------------------------------------------------------------
# A value or block that names a folder of the preset root directory or of the collection / object sub-folder above it
# is lifted into that folder: the file goes there, and every other setting that makes folders below it does not apply
# (its parameter stays at its default). With several, the highest folder wins and those that name a lower one do not
# apply either. Settings lifted into the same folder combine as usual, and so does what is placed inside one: the values
# of a lifted block, and settings that merge into a folder a lifted setting made.
# A lift only adds its own files: each folder lifted into is a branch of its own, and the other branches are exported as
# if the lifted setting was not there (is_left_out in generate_named_combinations). A lifted block without any value
# has nothing to add and moves the files instead.

def attach_folders(overrides, preset_prefix, col_sub_path, obj_sub_path):
    """Give the overrides of one object (fresh from resolve_overrides) the plain folder settings above them, as
    ((folder step, LEVEL_RANK), ...) in MockOverride.folders. Only when one of them names such a folder: objects that
    differ in their sub-folder alone keep sharing their variants otherwise (get_override_signature)."""
    steps = [(name, LEVEL_RANK[level]) for level, text in (("PRESET", preset_prefix), ("COLLECTION", col_sub_path), ("OBJECT", obj_sub_path))
             for name in folder_setting_parts(text)]
    if not steps: return
    above = [tuple(s for s in steps if s[1] <= LEVEL_RANK.get(ovr.level, -1)) for ovr in overrides]
    def typed(ovr):
        for _is_group, dirs, _tags in _block_name_parts(ovr): yield from dirs
        for inp in ovr.inputs: yield from value_field_anchors(inp)["dir"]
    if not any(n in {name for name, _rank in folders} for ovr, folders in zip(overrides, above) if folders for n in typed(ovr)): return
    for ovr, folders in zip(overrides, above): ovr.folders = folders

def _lift_chain(parts, folders, taken, known):
    """(names, new names, step) of the typed folder names `parts`, or None when they never apply. `names` are placed as
    usual (_place_dir_parts), without those of the plain settings `folders`; `new names` never merge. `step` is the index
    of the setting's folder the chain ends in before its new names, None when it is not lifted.

    The names must follow the order of the path. A name the overrides above make (`taken`: {name: (first, last) rank of
    the levels that do}; `known`: those of values) means theirs: preset folder A, values A and B, then 'A' is the
    value's folder."""
    names, new, step, after, level = [], [], None, 0, 0
    for i, p in enumerate(parts):
        above = p in taken and after and taken[p][1] < folders[after - 1][1]  # only above the setting's folder
        if above and ("dir", p) in known: return None
        if p in taken and not above:
            names.append(p)
            if not new: step, level = None, max(level, taken[p][0])
            continue
        at = None if new or above else next((n for n in range(after, len(folders)) if folders[n][0] == p and folders[n][1] > level), None)
        if at is None: new.append(p)
        else: step, after = at, at + 1
    return names, new, step

def _known_branch_dirs(overrides):
    """Branch names that values *earlier* in the stack can generate, as ("dir", folder) / ("tag", token) keys.

    Keyed by id(ovr) for the override's own sub-paths and tags and by (id(ovr), input_name) for its values.
    A sub-path, tag or value naming one of these is an anchor into an existing branch, not a new folder / token.
    ("group", id(ovr)) holds what was known before the override's node group: the group's sub-folder and tag are
    placed once, before its first node (walk_override_branch), and mean the same for all of its nodes (a value of the
    first node merging into the group's folder must not turn that folder into a branch name for the next node).
    "lifts" holds the _lift_chain of every chain that names a folder of the plain settings, by _block_key / _value_key."""
    lifts = {}
    known_before = {"lifts": lifts}
    known = set()
    taken, group_taken = {}, {}
    def lift(key, ovr, parts, above, above_known):
        """The names the chain can give, for the overrides below it."""
        if not ovr.folders: return parts
        chain = _lift_chain(parts, ovr.folders, above, above_known)
        settings = {name for name, _rank in ovr.folders}
        if chain is None or chain[2] is not None or any(p in settings for p in parts): lifts[key] = chain
        return parts if chain is None else chain[0] + chain[1]
    def take(names, rank):
        for n in names: taken[n] = taken.get(n, (rank,))[0], rank
    group, group_known = None, frozenset()
    for ovr in overrides:
        uid = getattr(ovr, "group_uid", None)
        if uid is None or uid != group: group, group_known, group_taken = uid, frozenset(known), dict(taken)
        known_before[("group", id(ovr))] = group_known
        known_before[id(ovr)] = frozenset(known)
        rank = LEVEL_RANK.get(ovr.level, -1)
        for is_group, dirs, _tags in _block_name_parts(ovr):
            above = (group_taken, group_known) if is_group else (taken, known)
            take(lift(_block_key(ovr, is_group), ovr, dirs, *above), rank)
        for input_name in dict.fromkeys(getattr(i, "input_name", "") for i in ovr.inputs):
            known_inp = known_before[(id(ovr), input_name)] = frozenset(known)
            made = []
            for inp in ovr.inputs:
                if getattr(inp, "input_name", "") == input_name:
                    chain = None
                    if ovr.folders:
                        anchors = value_field_anchors(inp)["dir"]
                        chain = lift(_value_key(ovr, inp, anchors), ovr, anchors, taken, known_inp)
                    names = value_branch_names(ovr, inp, "dir", known_inp, chain)
                    made += names
                    known.update(("dir", n) for n in names)
                    known.update(("tag", n) for n in value_branch_names(ovr, inp, "tag", known_inp))
            take(made, rank)  # not before: values of one input do not see each other's names
    return known_before

def _block_key(ovr, is_group): return id(ovr), is_group
def _value_key(ovr, inp, anchors): return id(ovr), inp.input_name, tuple(anchors)

def _place_dir_parts(parts, branch, known, kind="dir"):
    """Resolve requested folder names (kind "dir") or filename tokens (kind "tag") against the ones this
    permutation branch already has.

    - A name already in the branch (any ancestor / any earlier token, not only the last one) merges into it;
      several anchors ("C/2") must appear in that order.
    - A token is a chain split at '_' (segment_tag): 'B_2' merges into B, then into 2; tokens already in the branch
      (else known upstream) keep their '_'.
    - A branch name (generated by an earlier value) missing from this branch means the override belongs to another
      branch: returns None (inactive here).
    - Any other name is new: a folder below the branch's deepest folder, or a token at the end of the filename.
    Returns the list of new names to append."""
    if kind == "tag":
        # Read the chain the way this branch spells it; only a name it cannot place falls back to the known names
        # (which then decide whether the override belongs to another branch).
        local = segment_tags(parts, lambda n: n in branch)
        parts = local if all(n in branch for n in local) else segment_tags(parts, lambda n: n in branch or (kind, n) in known)
    new_parts = []
    search_from = 0
    for p in parts:
        try:
            search_from = branch.index(p, search_from) + 1
            continue
        except ValueError:
            pass
        if (kind, p) in known: return None
        new_parts.append(p)
    return new_parts

def _place_dirs(parts, key, branch, known, lifts):
    """_place_dir_parts of the typed folder names of a block or value (`key`), which may name a plain setting's folder."""
    if key not in lifts: return _place_dir_parts(parts, branch, known, "dir")
    if lifts[key] is None: return None
    names, new, _step = lifts[key]
    placed = _place_dir_parts(names, branch, known, "dir")
    return None if placed is None else placed + new

def _place_block(ovr, is_group, dir_branch, tag_branch, known, lifts):
    """(new folders, new tokens) of an override's node group block (`is_group`) or node block, or None when it belongs
    to another branch. A block without a sub-folder or tag adds nothing."""
    block = next(((dirs, tags) for g, dirs, tags in _block_name_parts(ovr) if g == is_group), None)
    if block is None: return [], []
    b_dirs = _place_dirs(block[0], _block_key(ovr, is_group), dir_branch, known, lifts)
    b_tags = _place_dir_parts(block[1], tag_branch, known, "tag")
    if b_dirs is None or b_tags is None: return None
    return b_dirs, b_tags

def walk_override_branch(overrides, combo, known_before=None, named=None):
    """Walk overrides top-to-bottom for one (possibly partial) combo, tracking the branch's folders and filename
    tokens.

    Returns (active_input_ids, tags_by_level, paths_by_level). Both combination generation and export naming use this
    walker, so they always agree on which overrides apply to which branch. `named`: a dict to fill with {parameter:
    (input, new folders, new filename tokens)}, the names each active value adds (see named_values).

    When an active value or block is lifted into a folder of the plain settings (attach_folders), the branch is walked
    again without what makes folders below it, and paths_by_level[LIFT] is the index of that folder's step."""
    if known_before is None: known_before = _known_branch_dirs(overrides)
    if not known_before["lifts"]: return _walk_branch(overrides, combo, known_before, named)
    dead = set()
    while True:
        if named is not None: named.clear()
        found = {}
        lift = _Lifts(known_before["lifts"], dead, found)
        result = _walk_branch(overrides, combo, known_before, named, lift)
        if lift.unused:
            dead |= lift.unused
            continue
        if not found: return result
        step = min(at for at, _rank, _homes in found.values())
        top = {key: (rank, homes) for key, (at, rank, homes) in found.items() if at == step}
        rank = next(rank for rank, _homes in top.values())
        homes = set().union(*(h for _rank, h in top.values()))
        if named is not None: named.clear()
        found = {}
        lift = _Lifts(known_before["lifts"], dead, found, step, rank, homes)
        result = _walk_branch(overrides, combo, known_before, named, lift)
        if lift.unused:
            dead |= lift.unused
            continue
        if any(at == step for at, _rank, _homes in found.values()):
            result[2][LIFT] = step
            return result
        # It only applied in a branch that lies below its own folder: it never applies
        dead |= set(top)

class _Lifts:
    """The lifting rules of one _walk_branch pass. `chains`: known_before["lifts"]; `dead`: keys of the lifted settings
    that do not apply; `found`: a dict to fill with {key: (step, rank of its level, the blocks around it)} of the active
    lifted settings. With `step` the files go to that folder (its setting's level has `rank`), and what makes folders
    below it does not apply; the blocks around the settings lifted there (`homes`) only lose their folder. `unused`
    collects the lifted blocks with values of which none is active: they do not apply in this branch."""
    def __init__(self, chains, dead, found, step=None, rank=None, homes=frozenset()):
        self.chains, self.dead, self.found = chains, dead, found
        self.step, self.rank, self.homes = step, rank, homes
        self.made = set()  # folders made inside the folder of `step`
        self.unused = set()

    def place(self, key, level, dirs, chain, inside=False, home=None):
        """(folders to add, whether it is inside a lifted setting) of a block or value that would add `dirs`, or None
        when it does not apply. `chain`: its typed names. `inside`: the block around it is."""
        if key in self.dead: return None
        at = None
        if self.chains.get(key): chain, _new, at = self.chains[key]
        if self.step is None: return dirs, False
        if at is None:
            inside = inside or any(n in self.made and n not in dirs for n in chain)
            if not inside:
                if LEVEL_RANK.get(level, -1) < self.rank or not dirs: return dirs, False
                return ([], False) if home in self.homes else None
        elif at != self.step: return ([], False) if home in self.homes else None
        self.made.update(dirs)
        return dirs, True

    def note(self, key, level_rank, homes):
        """Record an active setting when it is lifted."""
        at = self.step_of(key)
        if at is not None: self.found[key] = at, level_rank(at), homes
        self.unused.discard(key)

    def step_of(self, key): return self.chains[key][2] if self.chains.get(key) else None

    def note_block(self, key, level_rank, homes, has_values):
        """note() of a block. With values it waits for an active one."""
        if not has_values: self.note(key, level_rank, homes)
        elif self.step_of(key) is not None and key not in self.found: self.unused.add(key)

def _walk_branch(overrides, combo, known_before, named=None, lift=None):
    """One pass of walk_override_branch, with the lifting rules `lift` (_Lifts) when the stack names a folder of the
    plain settings."""
    lifts = known_before["lifts"]
    chosen = {}
    for ovr, inp in combo:
        chosen.setdefault(id(ovr), {})[getattr(inp, "input_name", "")] = inp

    dir_branch, tag_branch = [], []
    paths_by_level = {"GLOBAL": [], "PRESET": [], "COLLECTION": [], "OBJECT": [], "NONE": []}
    tags_by_level = {"GLOBAL": [], "PRESET": [], "COLLECTION": [], "OBJECT": [], "NONE": []}
    active = set()
    processed_params = set()
    group, group_new = None, None
    group_key, group_inside, inside = None, False, False

    for ovr in overrides:
        level = getattr(ovr, "level", "NONE")
        known = known_before.get(id(ovr), frozenset())

        uid = getattr(ovr, "group_uid", None)
        home = uid if uid is not None else ("group", id(ovr))
        if uid is None or uid != group:
            # A node group's sub-folder and tag are placed once, before its first node, so they mean the same for
            # every node (like the UI's BranchScope.enter_block). Placed again after a node added them, a chain 'Y/2'
            # (Y new, 2 upstream) would find Y behind 2 and drop the later nodes. They go in with the first node that
            # applies, so a branch where none of its nodes applies never gets them (BranchScope.close_group mirrors it).
            group = uid
            group_new = _place_block(ovr, True, dir_branch, tag_branch, known_before.get(("group", id(ovr)), known), lifts)
            if lift and group_new is not None:
                group_key = _block_key(ovr, True)
                placed = lift.place(group_key, level, group_new[0], _typed_dirs(ovr, True), home=home)
                if placed is None: group_new = None
                else: group_new, group_inside = (placed[0], group_new[1]), placed[1]
        if group_new is None: continue
        new_dirs, new_tags = list(group_new[0]), list(group_new[1])
        placed = _place_block(ovr, False, dir_branch + new_dirs, tag_branch + new_tags, known, lifts)
        if placed is None: continue
        if lift:
            node_key = _block_key(ovr, False)
            lifted = lift.place(node_key, level, placed[0], _typed_dirs(ovr, False), group_inside, id(ovr))
            if lifted is None: continue
            placed, inside = (lifted[0], placed[1]), lifted[1]
            level_rank = lambda at: ovr.folders[at][1]
            lift.note_block(group_key, level_rank, set(), any(o.inputs for o in overrides if o is ovr or uid is not None and o.group_uid == uid))
            lift.note_block(node_key, level_rank, {home}, bool(ovr.inputs))
        new_dirs += placed[0]; new_tags += placed[1]
        group_new = [], []
        dir_branch.extend(new_dirs); paths_by_level[level].extend(new_dirs)
        tag_branch.extend(new_tags); tags_by_level[level].extend(new_tags)

        ovr_chosen = chosen.get(id(ovr))
        if not ovr_chosen: continue
        for input_name in _input_names(ovr):
            inp = ovr_chosen.get(input_name)
            if inp is None: continue
            known_inp = known_before.get((id(ovr), input_name), known)
            parts = _value_name_parts(inp)
            anchors = parts["dir"][0]
            key = _value_key(ovr, inp, anchors) if lift else None
            # Only the anchors typed in a field are placed; names derived from the value are always new
            new_dirs = _place_dirs(anchors, key, dir_branch, known_inp, lifts)
            new_tags = _place_dir_parts(parts["tag"][0], tag_branch, known_inp, "tag")
            if new_dirs is None or new_tags is None: continue
            new_dirs, new_tags = new_dirs + parts["dir"][1], new_tags + parts["tag"][1]
            if lift:
                if lift.place(key, level, new_dirs, anchors, inside) is None: continue
                lift.note(key, level_rank, {home, id(ovr)})
                lift.note(group_key, level_rank, set())
                lift.note(node_key, level_rank, {home})
            active.add(id(inp))

            param_key = _param_key(ovr, input_name)
            if param_key in processed_params: continue
            processed_params.add(param_key)
            if named is not None: named[param_key] = inp, new_dirs, new_tags
            dir_branch.extend(new_dirs); paths_by_level[level].extend(new_dirs)
            tag_branch.extend(new_tags); tags_by_level[level].extend(new_tags)

    return active, tags_by_level, paths_by_level

def _typed_dirs(ovr, is_group):
    return next((dirs for g, dirs, _tags in _block_name_parts(ovr) if g == is_group), [])

def named_values(overrides, combo, known_before=None):
    """{parameter (override_param_key): (value, folders, filename tokens)} of the values that apply to a variant, in the
    order they name its file. The names are the ones each value adds, none for a value without naming."""
    named = {}
    walk_override_branch(overrides, combo, known_before, named)
    return {param: (get_input_value(inp), dirs, tags) for param, (inp, dirs, tags) in named.items()}

def generate_named_combinations(overrides, known_before=None):
    """Yield (combo, tags_by_level, paths_by_level) for every variant. The naming comes from the same walk that decides
    which values are active, so it costs nothing extra."""
    if known_before is None: known_before = _known_branch_dirs(overrides)
    pools = _build_override_pools(overrides)
    if not pools:
        _, tags_by_level, paths_by_level = walk_override_branch(overrides, [], known_before)
        yield [], tags_by_level, paths_by_level
        return
    # Without anchors every value applies to every branch: no pruning walks, and every combination is unique.
    anchors = _has_branch_anchors(overrides, known_before)
    seen = set()

    lifts = known_before["lifts"]
    group_keys = {}  # {override: _block_key of its node group, which is placed with the group's first override}
    first = None
    for ovr in overrides:
        if first is None or ovr.group_uid is None or ovr.group_uid != first.group_uid: first = ovr
        group_keys[id(ovr)] = _block_key(first, True)

    def is_lifted(variation):
        """Whether a value is lifted into a folder of a plain setting, itself or with a block around it."""
        ovr, inp = variation[0]
        keys = _value_key(ovr, inp, _value_name_parts(inp)["dir"][0]), _block_key(ovr, False), group_keys[id(ovr)]
        return any(lifts.get(key) and lifts[key][2] is not None for key in keys)

    def is_left_out(combo, active, paths_by_level):
        """Whether the variant leaves a parameter at its default although one of its values applies in this branch (the
        folder the variant is lifted into, or none): that value makes the branch's variant."""
        for pool in pools:
            if any(id(i) in active for variation in pool for _o, i in variation): continue
            mine = {id(i) for variation in pool for _o, i in variation}
            rest = [(o, i) for o, i in combo if id(i) not in mine]
            for variation in pool:
                now, _tags, paths = walk_override_branch(overrides, rest + variation, known_before)
                if paths.get(LIFT) == paths_by_level.get(LIFT) and any(id(i) in now for _o, i in variation): return True
        return False

    def recurse(pool_idx, combo):
        if pool_idx == len(pools):
            active, tags_by_level, paths_by_level = walk_override_branch(overrides, combo, known_before)
            if not anchors:
                yield combo, tags_by_level, paths_by_level
                return
            final = [(o, i) for o, i in combo if id(i) in active]
            key = tuple(id(i) for _o, i in final)
            if key not in seen:
                seen.add(key)
                if lifts and is_left_out(combo, active, paths_by_level): return
                yield final, tags_by_level, paths_by_level
            return

        any_active = False
        other_branches = bool(lifts)  # only lifted values apply: the other branches go on without this parameter
        for variation in pools[pool_idx]:
            trial = combo + variation
            if not anchors or any(id(i) in walk_override_branch(overrides, trial, known_before)[0] for _, i in variation):
                any_active = True
                other_branches = other_branches and is_lifted(variation)
                yield from recurse(pool_idx + 1, trial)
        if not any_active or other_branches:
            # No value of this parameter belongs to the current branch: leave it at its default.
            yield from recurse(pool_idx + 1, combo)

    yield from recurse(0, [])
