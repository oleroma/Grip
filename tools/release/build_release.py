#!/usr/bin/env python3
"""Build the release zips of Grip's printed parts, or check that they can be built.

A scene folder (orca_slicer/GripV/) is released when it holds a release.json.
The choices its variants differ in come from its variants file
(variants/GripV.json, see variants/README.md), as groups of words (their
overrides are for other tools and not read here):

    "variants": {"body": {"standard": {...}, "hollow": {...}},
                 "dpad": {"": {...}, "dpad_stick": {...}},
                 "cap":  {"cap_plate": {...}, "cap_knob": {...}}}

Every combination is one zip (2 x 2 x 2 = 8), named after the scene and its
words: GripV-hollow-dpad_stick-cap_knob. "" is the plain choice (see
plain_files). release.json holds the rules: "skip": [["hollow"], ["stock_bumpers", "dpad_stick"]] leaves
out every combination that holds all words of one entry. "drop":
{"dpad_stick": ["dpad_*"]} leaves the files whose name matches a pattern out
of the zips with that word, unless the file carries the word itself
(dpad_stick_cap.stl stays, dpad_D_CD.stl goes). "belongs":
{"stock_bumpers": ["l1_stock.stl"]} gives the files whose name matches a pattern
to the zips with that word only, as if the name had the word. The files are picked
by name alone:
a file in a subfolder of the scene folder goes into a zip when every choice
word in its path is one of that zip's words. A file with no choice word goes
into every zip, in every tolerance (tolerance folders default/, tight/,
loose/, cap_default/, press_loose/ ...), so the tolerance grid projects can
be re-sliced. Files keep their folders in the zip. Files right in the scene folder are never packed.
The OrcaSlicer projects are not taken from the scene folder but from
build/3mf_builds/ (gitignored): every .3mf there whose name starts with the
scene name and _ (GripV_parts_cap_knob.3mf) is picked by the same name rules
and goes to the top folder of the zip; tolerance grids (names ending in
_tol_grid.3mf or _tol.3mf) go to its tolerance_grids/ folder.

Usage:
    python build_release.py --check
    python build_release.py [SCENE ...] [VERSION]       (default: all scenes, patch)
    python build_release.py --publish [--regular] SCENE ... [VERSION]
    python build_release.py --publish --replace SCENE ... [VERSION]   (default: current)
    python build_release.py [--release ID ...] [--tag TEXT] [--out DIR] [--no-zip]
    python build_release.py --list
    python build_release.py --print-list ID

VERSION is a number (0.2.0) or a step from the scene's last published version:
patch, minor or major (the last version comes from the git tags <scene>-v1.2.3 on
GitHub; the first is 0.1.0), or current: the last published version itself (0.1.0 when there
is none). Building with a version puts v0.2.0 in the zip
names. --publish uploads those already built zips (it refuses them when the
STLs or 3MFs changed since) as a GitHub release
<scene>-v0.2.0 (one per scene) with the gh tool, as a pre-release unless --regular.
--publish --replace uploads them into the existing pre-release of that version
instead: zips of the same name are overwritten, zips that are no longer built
are removed, the tag stays where it is. Build them first with the same version
(build_release.py GripV current).

--check works on Git LFS pointer files too. Building needs the real files.
Only the Python standard library is needed (Python 3.8+). See README.md.
"""

import argparse
import fnmatch
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REPO = os.path.dirname(os.path.dirname(HERE))

ROOT = "orca_slicer"            # the scene folders are in here
PROJECTS = "build/3mf_builds"   # the OrcaSlicer projects (.3mf), named <scene>_..., in any subfolder
CONFIG = "release.json"         # in a scene folder: its release rules (only, skip, drop, belongs)
VARIANTS = "variants"           # variants/<scene>.json: the variants (see variants/README.md); its groups are the choices
GROUPS = "variants"             # its key: {group: {word: {overrides}}}
ONLY = "only"                   # release.json key: {name pattern: [the only file names taken of those]}
SKIP = "skip"                   # release.json key: [[words]]: a combination holding all words of one is not built
DROP = "drop"                   # release.json key: {word: [name patterns]}: files left out of that word's zips
BELONGS = "belongs"             # release.json key: {word: [name patterns]}: files that go only into that word's zips
RULES = (ONLY, SKIP, DROP, BELONGS)
PRINT_LISTS = ROOT + "/README.md"  # holds a "## Print list: ..." section per scene

LEVELS = ("tight", "default", "loose")
DEFAULT_LEVEL = "default"
TOL_DIR = re.compile(r"^(?:([A-Za-z]+)_)?(%s)$" % "|".join(LEVELS))

REPO_URL = "https://github.com/oleroma/Grip"
BRANCH = "main"
LICENSE = "LICENSE"
LICENSE_NAME = "Creative Commons BY-NC-SA 4.0"
CREDITS = "Oleroma, Milwud"
NOTICE = ("Grip is an independent project, not affiliated with or endorsed by Microsoft or Sony. Xbox and "
          "DualSense are trademarks of their owners; the names only describe the case shapes.")
GUIDES = [
    ("Printing guide", "docs/print-guide-%s.md"),         # by case, see guide_name
    ("Assembly guide", "docs/assembly-guide-%s.md"),
    ("Print list and tolerances", PRINT_LISTS),
    ("Bill of materials", "docs/bom.md"),
    ("Report how your print fit", REPO_URL + "/issues/new?template=fit-report.yml"),
]

LFS_PREFIX = b"version https://git-lfs.github.com/spec/"
LFS_MAX = 1024  # pointer files are always smaller than this
WORD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_]*$")
ZIP_DATE = (1980, 1, 1, 0, 0, 0)  # fixed, so the same files give the same zip
MARKER = "PRINT_LIST.md"  # a folder holding this was made by this script

EXIT_OK = 0
EXIT_ERROR = 1


class BuildError(Exception):
    pass


# --------------------------------------------------------------------------
# Files


def scan(root):
    """Every file under root as a sorted list of '/'-separated relative paths,
    without hidden files and folders."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        for name in filenames:
            if not name.startswith("."):
                out.append(name if rel_dir == "." else rel_dir + "/" + name)
    return sorted(out)


def native(root, rel):
    return os.path.join(root, *rel.split("/"))


def is_pointer(path):
    with open(path, "rb") as f:
        head = f.read(LFS_MAX)
    return head.startswith(LFS_PREFIX) and len(head) < LFS_MAX


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


# --------------------------------------------------------------------------
# Scenes and their choices


class Scene:
    """A scene folder with a release.json: folder is its name below ROOT
    (GripV), groups the choices [(group, [words])], files every file in its
    subfolders."""

    def __init__(self, folder, groups, files, only=None, sources=None, skip=None, drop=None, belongs=None):
        self.folder = folder
        self.sources = sources or {}  # rel -> full path, for files not in the scene folder
        self.groups = groups
        self.only = only or {}
        self.skip = skip or []  # [set of words]: a combination holding all of one is not released
        self.drop = drop or {}  # {word: [name patterns]}: files left out of that word's zips
        self.belongs = belongs or {}  # {word: [name patterns]}: files only for that word's zips
        self.files = [rel for rel in files if self.allowed(rel)]
        self.words = [w for _, words in groups for w in words if w]
        self.plain = plain_files(self.files, groups, self.words)

    def path(self, repo, rel):
        """The full path of a file of this scene."""
        return self.sources.get(rel) or native(os.path.join(repo, ROOT, self.folder), rel)

    def allowed(self, rel):
        """False for a file whose name matches an "only" pattern but is not one
        of the names listed for it."""
        name = rel.rsplit("/", 1)[-1].lower()
        for pattern, names in self.only.items():
            if fnmatch.fnmatchcase(name, pattern):
                return name in names
        return True


def config_path(repo, scene):
    return os.path.join(repo, VARIANTS, scene + ".json")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise BuildError("%s is not valid JSON: %s" % (path, e))


def load_config(path, variants):
    """(groups [(group, [words])], only, skip, drop, belongs): the groups from the variants file, the rest
    from the release.json at path. Raises BuildError."""
    full = read_json(variants)
    if not isinstance(full, dict) or not isinstance(full.get(GROUPS), dict):
        raise BuildError("%s must hold %r: {group: {word: {overrides}}}" % (variants, GROUPS))
    rules = read_json(path)
    if not isinstance(rules, dict):
        raise BuildError("%s must be an object" % path)
    unknown = sorted(k for k in rules if k not in RULES)
    if unknown:
        raise BuildError("%s: unknown keys %s (the variants are in %s)" % (path, ", ".join(unknown), variants))
    data = {}
    for group, words in full[GROUPS].items():
        if group in RULES:
            raise BuildError("%s: %r cannot be a group name" % (variants, group))
        data[group] = list(words) if isinstance(words, dict) else words
    data.update(rules)
    if not isinstance(data, dict) or not data:
        raise BuildError("%s must hold the choices, for example {\"body\": [\"standard\", \"hollow\"]}" % path)
    groups, seen, only, skip, by_word = [], set(), {}, [], {DROP: {}, BELONGS: {}}
    for group, words in data.items():
        if group == ONLY:
            if not isinstance(words, dict) or not all(
                    isinstance(k, str) and isinstance(v, list) and all(isinstance(n, str) for n in v)
                    for k, v in words.items()):
                raise BuildError("%s: %r must map name patterns to the file names to take of them, for example "
                                 "{\"stick_*\": [\"stick_a.stl\"]}" % (path, ONLY))
            only = {k.lower(): set(n.lower() for n in v) for k, v in words.items()}
            continue
        if group == SKIP:
            if not isinstance(words, list) or not all(
                    isinstance(e, list) and e and all(isinstance(w, str) and w for w in e) for e in words):
                raise BuildError("%s: %r must be a list of word lists, for example [[\"hollow\"], "
                                 "[\"stock_bumpers\", \"dpad_stick\"]]" % (path, SKIP))
            skip = [set(w.lower() for w in e) for e in words]
            continue
        if group in by_word:
            if not isinstance(words, dict) or not all(
                    isinstance(k, str) and k and isinstance(v, list) and v and all(isinstance(n, str) and n for n in v)
                    for k, v in words.items()):
                raise BuildError("%s: %r must map a choice word to name patterns, "
                                 "for example {\"dpad_stick\": [\"dpad_*\"]}" % (path, group))
            by_word[group] = {k.lower(): [n.lower() for n in v] for k, v in words.items()}
            continue
        if not isinstance(words, list) or not words or not all(
                isinstance(w, str) and (WORD.match(w) or w == "") for w in words):
            raise BuildError("%s: %r must be a list of words (letters, digits and _), or \"\" for the plain "
                             "choice" % (path, group))
        if words.count("") > 1:
            raise BuildError("%s: %r lists \"\" twice" % (path, group))
        for w in filter(None, words):
            if w.lower() in seen:
                raise BuildError("%s: the word %r is listed twice" % (path, w))
            seen.add(w.lower())
        groups.append((group, list(words)))
    if not groups:
        raise BuildError("%s lists no choices" % path)
    unknown = sorted(w for e in skip for w in e if w not in seen)
    if unknown:
        raise BuildError("%s: %r names words that are not choices: %s" % (path, SKIP, ", ".join(unknown)))
    for rule, patterns in by_word.items():
        unknown = sorted(w for w in patterns if w not in seen)
        if unknown:
            raise BuildError("%s: %r names words that are not choices: %s" % (path, rule, ", ".join(unknown)))
    return groups, only, skip, by_word[DROP], by_word[BELONGS]


def load_scenes(repo):
    """Every scene folder with a release.json. Raises BuildError."""
    root = os.path.join(repo, ROOT)
    if not os.path.isdir(root):
        raise BuildError("folder not found: %s" % root)
    scenes = []
    for name in sorted(os.listdir(root)):
        config = os.path.join(root, name, CONFIG)
        if os.path.isfile(config):
            files = [rel for rel in scan(os.path.join(root, name)) if "/" in rel and not is_project(rel)]
            sources = projects(repo, name)
            files += sorted(sources)
            variants = config_path(repo, name)
            if not os.path.isfile(variants):
                raise BuildError("%s has no variants file %s" % (config, variants))
            groups, only, skip, drop, belongs = load_config(config, variants)
            scene = Scene(name, groups, files, only, sources, skip, drop, belongs)
            have = set(rel.rsplit("/", 1)[-1].lower() for rel in files)
            for pattern, names in only.items():
                lost = sorted(n for n in names if n not in have or not fnmatch.fnmatchcase(n, pattern))
                if lost:
                    raise BuildError("%s: %r lists files that are not there or do not match %s: %s"
                                     % (config, ONLY, pattern, ", ".join(lost)))
            scenes.append(scene)
    if not scenes:
        raise BuildError("no %s/<scene>/%s: nothing to release" % (ROOT, CONFIG))
    return scenes


def is_project(rel):
    return rel.lower().endswith(".3mf")


def projects(repo, scene):
    """{rel: full path} of the scene's OrcaSlicer projects in PROJECTS: every .3mf
    whose name starts with '<scene>_'. rel is '3mf_builds/<name>'."""
    folder = os.path.join(repo, *PROJECTS.split("/"))
    out = {}
    if os.path.isdir(folder):
        for rel in scan(folder):
            name = rel.rsplit("/", 1)[-1]
            if is_project(name) and name.lower().startswith(scene.lower() + "_"):
                key = "3mf_builds/" + name
                if key in out:
                    raise BuildError("%s/%s and %s are both named %s" % (PROJECTS, rel, out[key], name))
                out[key] = native(folder, rel)
    return out


def words_in(path, words):
    """The choice words in a path, as whole name pieces: pieces are split by
    / _ - . and a word may span several (dpad_stick). Longer words win, so
    dpad_stick is not also read as dpad."""
    stem = path.lower()
    found = []
    for word in sorted(words, key=len, reverse=True):
        pattern = re.compile(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(word.lower()))
        hit = False
        for m in pattern.finditer(stem):
            if not m.group(0).strip("#"):
                continue
            hit = True
            stem = stem[:m.start()] + "#" * len(m.group(0)) + stem[m.end():]
        if hit:
            found.append(word)
    return found


def without_word(path, word):
    """path with one occurrence of word taken out, with one separator next to
    it: case_top_dpad_stick_cap_knob.stl -> case_top_cap_knob.stl. None when
    word is not in path."""
    low = path.lower()
    m = re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(word.lower()), low)
    if not m:
        return None
    start, end = m.start(), m.end()
    if end < len(path) and path[end] in "_-":
        end += 1
    elif start > 0 and path[start - 1] in "_-":
        start -= 1
    return path[:start] + path[end:]


def plain_files(files, groups, words):
    """{file: set of groups} for the files that are the plain choice ("") of a
    group: a file with no word of the group whose name, with one of the
    group's words added, is another file. case_top_hollow_cap_knob.stl is the
    plain one of case_top_hollow_dpad_stick_cap_knob.stl; parts/rocker.stl
    with no such sibling stays shared."""
    by_lower = set(rel.lower() for rel in files)
    out = {}
    for group, choices in groups:
        if "" not in choices:
            continue
        stripped = set()
        for rel in files:
            for word in filter(None, choices):
                if word in words_in(rel, words):
                    rest = without_word(rel, word)
                    if rest:
                        stripped.add(rest.lower())
        for rel in files:
            if rel.lower() in stripped and rel.lower() in by_lower and \
                    not any(w in words_in(rel, words) for w in choices if w):
                out.setdefault(rel, set()).add(group)
    return out


class Release:
    """One zip: a scene and one word from each of its groups."""

    def __init__(self, scene, choice):
        self.scene = scene
        self.choice = choice  # [(group, word)]
        self.id = "-".join([scene.folder] + [w for _, w in choice if w])
        self.title = " ".join([scene.folder] + [w for _, w in choice if w])
        picked = set(w.lower() for _, w in choice)
        plain = set(g for g, w in choice if w == "")
        self.files = [rel for rel in scene.files
                      if all(w.lower() in picked for w in words_in(rel, scene.words))
                      and scene.plain.get(rel, set()) <= plain
                      and not self.dropped(rel) and self.owns(rel, picked)]

    def dropped(self, rel):
        """Whether a "drop" pattern of one of this zip's words leaves the file out."""
        name = rel.rsplit("/", 1)[-1].lower()
        found = words_in(rel, self.scene.words)
        for _, word in self.choice:
            if word and word not in found and any(
                    fnmatch.fnmatchcase(name, p) for p in self.scene.drop.get(word.lower(), ())):
                return True
        return False

    def owns(self, rel, picked):
        """False for a file that a "belongs" pattern gives to a word this zip doesn't have."""
        name = rel.rsplit("/", 1)[-1].lower()
        return all(word in picked for word, patterns in self.scene.belongs.items()
                   if any(fnmatch.fnmatchcase(name, p) for p in patterns))


def releases(scenes):
    out = []
    for scene in scenes:
        for combo in itertools.product(*[[(g, w) for w in words] for g, words in scene.groups]):
            picked = set(w.lower() for _, w in combo if w)
            if not any(e <= picked for e in scene.skip):
                out.append(Release(scene, list(combo)))
    return out


def find_release(rels, release_id):
    for release in rels:
        if release.id.lower() == release_id.lower():
            return release
    raise BuildError("unknown release %r; known: %s" % (release_id, ", ".join(r.id for r in rels)))


GRIDS = "tolerance_grids"   # zip folder for the tolerance grid projects
GRID_NAME = re.compile(r"(?<![a-z0-9])tol(?:_grid)?\.3mf$")


def zip_path(rel):
    """Where a file goes in the zip: OrcaSlicer projects (.3mf) to the top
    folder, tolerance grids (..._tol_grid.3mf, ..._tol.3mf) to tolerance_grids/,
    every other file to the same path as below orca_slicer/<scene>/."""
    if not is_project(rel):
        return rel
    name = rel.rsplit("/", 1)[-1]
    return GRIDS + "/" + name if GRID_NAME.search(name.lower()) else name


def layout(release):
    """{file below the scene folder: its path in the zip}, see zip_path."""
    return {rel: zip_path(rel) for rel in release.files}


def clashes(paths):
    """[(zip path, [files])] where several files would land on one path."""
    by_dest = {}
    for src, dest in paths.items():
        by_dest.setdefault(dest.lower(), []).append(src)
    return [(paths[srcs[0]], srcs) for srcs in by_dest.values() if len(srcs) > 1]


# --------------------------------------------------------------------------
# PRINT_LIST.md


def link(path):
    """A repository path or a full URL as a link that works outside the repository."""
    return path if "://" in path else "%s/blob/%s/%s" % (REPO_URL, BRANCH, path)


MD_LINK = re.compile(r"(\]\()([^)\s]+)(\))")


def absolute_links(text, base):
    """Markdown links of the file at `base` (a repository path) as full URLs."""
    folder = base.rpartition("/")[0]

    def fix(m):
        target = m.group(2)
        if "://" in target or target.startswith("mailto:"):
            return m.group(0)
        if target.startswith("#"):
            return m.group(1) + link(base) + target + m.group(3)
        path, _, anchor = target.partition("#")
        full = os.path.normpath(os.path.join(folder, path)).replace(os.sep, "/")
        return m.group(1) + link(full) + ("#" + anchor if anchor else "") + m.group(3)
    return MD_LINK.sub(fix, text)


def print_section(repo, scene):
    """The first "## Print list" section of orca_slicer/README.md whose heading
    names the scene, up to the next "## " heading; None if there is none."""
    try:
        with open(os.path.join(repo, *PRINT_LISTS.split("/")), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    name = re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(scene.folder), re.I)
    start = next((i for i, l in enumerate(lines) if l.startswith("## Print list") and name.search(l)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return "\n".join(lines[start + 1:end]).strip("\n")


def file_lines(paths):
    """The zip paths grouped by folder: - `parts/buttons/`: `button.stl`"""
    by_dir = {}
    for path in sorted(paths):
        folder, _, name = path.rpartition("/")
        by_dir.setdefault(folder, []).append(name)
    return ["- %s: %s" % ("`%s/`" % d if d else "top folder", ", ".join("`%s`" % n for n in names))
            for d, names in sorted(by_dir.items())]


def guide_name(release):
    """The case a zip's guides are named for: gripv, gripv-hollow or gripx-gripd; None for a shape without guides."""
    name = SHAPE_GUIDES.get(release.scene.folder)
    return name and name + ("-hollow" if ("body", "hollow") in release.choice else "")


def print_list(release, paths, section=None, source=None):
    guide = guide_name(release)
    out = ["# %s: print list" % release.title, ""]
    out += ["This zip holds:", ""] + ["- %s: %s" % (GROUP_TITLES.get(g, g), word_label(g, w)) for g, w in release.choice]
    out += ["", "**Don't print every plate of the projects.** Some hold the same part in another look or shape: print one "
                "bottom, one top and one of each other choice. The printing guide below lists them.", ""]
    out.append("Fit parts come in every tolerance; print the `%s` ones unless a tolerance grid "
               "showed that another fits better." % DEFAULT_LEVEL)
    if source:
        out.append("Built from %s." % source)
    out += ["", "If a part does not fit, print its `tight` or `loose` version from this zip, or first print "
                "the tolerance grid projects (`*_tol_grid.3mf`) to find the best fit; the case stays. "
                "See [tolerances](%s#tolerances)." % link(PRINT_LISTS)]
    out += ["", "## Files in this zip", ""] + file_lines(paths.values())
    if section:
        out += ["", "## What to print", "",
                "From the print list in the repository. It covers every %s variant; print the parts this zip "
                "holds." % release.scene.folder, "", absolute_links(section, PRINT_LISTS)]
    out += ["", "## Guides", ""] + ["- [%s](%s)" % (title, link(path % guide if "%s" in path else path))
                                       for title, path in GUIDES if guide or "%s" not in path]
    out += ["", "## License", "", "Licensed under %s, see `LICENSE`. Credits: %s." % (LICENSE_NAME, CREDITS),
            "", NOTICE]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# --check


def check(repo):
    """Check that the releases can be built. Returns (exit code, report text)."""
    lines, errors, warnings = [], [], []

    def error(text):
        errors.append(text)
        lines.append("  ERROR    " + text)

    def warn(text):
        warnings.append(text)
        lines.append("  warning  " + text)

    lines.append("Checking the releases in %s/" % ROOT)
    try:
        scenes = load_scenes(repo)
    except BuildError as e:
        error(str(e))
        scenes = []
    rels = releases(scenes)
    for scene in scenes:
        lines += ["", "%s (%s)" % (scene.folder, ", ".join("%s: %s" % (g, " / ".join(w)) for g, w in scene.groups))]
        mine = [r for r in rels if r.scene is scene]
        for release in mine:
            paths = layout(release)
            lines.append("  %-40s %s" % (release.id, plural(len(paths), "file")))
            for dest, srcs in clashes(paths):
                error("%s: %s land on the same path %s" % (release.id, " and ".join(srcs), dest))
            for group, word in release.choice:
                if word and not any(word in words_in(rel, scene.words) for rel in release.files):
                    warn("%s: no file names %s `%s`" % (release.id, group, word))
        for word in scene.words:
            if not any(word in words_in(rel, scene.words) for rel in scene.files):
                warn("%s: no file or folder name has the word `%s`" % (scene.folder, word))
        packed = set(rel for r in mine for rel in r.files)
        for rel in scene.files:
            if rel not in packed:
                warn("%s/%s: in no zip (its words %s are never chosen together)"
                     % (scene.folder, rel, ", ".join(words_in(rel, scene.words))))
        for rel in scene.files:
            if " " in rel:
                error("%s/%s: space in name" % (scene.folder, rel))
        pointers = sum(1 for rel in packed if is_pointer(scene.path(repo, rel)))
        if pointers:
            lines.append("  %d of %d packed files are Git LFS pointers; run git lfs pull before building."
                         % (pointers, len(packed)))
    if not os.path.isfile(os.path.join(repo, LICENSE)):
        error("missing %s (copied into every zip)" % LICENSE)
    lines += ["", "Result: %s, %s." % (plural(len(errors), "error"), plural(len(warnings), "warning"))]
    return (EXIT_ERROR if errors else EXIT_OK), "\n".join(lines)


# --------------------------------------------------------------------------
# Building


def source_label(repo):
    """'commit `abc1234`', noting uncommitted changes in orca_slicer/; None without git. CI_BUILD: the number of the
    CI build that release_zips.py put there, whose STLs git doesn't have."""
    try:
        commit = subprocess.run(["git", "-C", repo, "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", repo, "status", "--porcelain", "--", ROOT],
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    if not commit:
        return None
    if os.environ.get("CI_BUILD"):
        return "commit `%s`, CI build %s" % (commit, os.environ["CI_BUILD"])
    return "commit `%s`%s" % (commit, " with uncommitted changes in `%s/`" % ROOT if dirty else "")


def prepare_folder(path):
    """Remove the folder and zip of an earlier build, refusing any other folder."""
    if os.path.exists(path):
        if not os.path.isfile(os.path.join(path, MARKER)):
            raise BuildError("%s exists and was not made by this script; remove it or use --out" % path)
        shutil.rmtree(path)
    if os.path.isfile(path + ".zip"):
        os.remove(path + ".zip")
    os.makedirs(path)


def write_zip(folder, zip_path, sources=None, cache=None):
    """Zip folder with its own name as the top folder, the same bytes for the same files. sources: {path in the folder:
    the file it is a copy of}, so that with a cache the zips that share a file compress it once."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import fast_zip
    base = os.path.basename(folder)
    tmp = zip_path + ".tmp"
    entries = [(base + "/" + rel, (sources or {}).get(rel) or native(folder, rel)) for rel in scan(folder)]
    fast_zip.write(tmp, entries, 9, ZIP_DATE, cache)
    os.replace(tmp, zip_path)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def crc32_file(path):
    crc = 0
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            crc = zlib.crc32(chunk, crc)
    return crc


def zip_problem(repo, release, zip_file):
    """Why a built zip isn't what a build would make now from the STLs and 3MFs on the disk, or None."""
    now = {to: release.scene.path(repo, rel) for rel, to in layout(release).items()}
    if not any(is_project(rel) for rel in release.files):
        return "there are no OrcaSlicer projects for it in %s/" % PROJECTS
    try:
        with zipfile.ZipFile(zip_file) as z:
            packed = {info.filename.partition("/")[2]: info for info in z.infolist()}
    except (OSError, zipfile.BadZipFile) as e:
        return "the zip can't be read (%s)" % e
    for name in (MARKER, LICENSE):
        packed.pop(name, None)
    added, gone = sorted(set(now) - set(packed)), sorted(set(packed) - set(now))
    changed = sorted(to for to in set(now) & set(packed) if packed[to].file_size != os.path.getsize(now[to])
                     or packed[to].CRC != crc32_file(now[to]))
    found = ["%s %s%s" % (what, ", ".join(names[:3]), ", ..." if len(names) > 3 else "")
             for what, names in (("changed since:", changed), ("not in it:", added), ("no longer there:", gone)) if names]
    return "; ".join(found) or None


def old_projects(repo):
    """The built 3MFs that hold older STLs than orca_slicer/ does now (rebuild.py's records say which)."""
    import pathlib
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import pipeline
    return pipeline.stale_projects(pathlib.Path(repo))


def update_sums(out_dir):
    zips = sorted(n for n in os.listdir(out_dir) if n.endswith(".zip"))
    with open(os.path.join(out_dir, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as f:
        for name in zips:
            f.write("%s  %s\n" % (sha256_file(os.path.join(out_dir, name)), name))


def build(repo, chosen, out_dir, tag=None, make_zip=True, allow_pointers=False, log=print):
    """Build a folder (and zip) per release. Returns the exit code."""
    plans, problems = [], []
    for release in chosen:
        paths = layout(release)
        if not paths:
            problems.append("%s: no files" % release.id)
        for dest, srcs in clashes(paths):
            problems.append("%s: %s land on the same path %s" % (release.id, " and ".join(srcs), dest))
        if not allow_pointers:
            pointers = [rel for rel in paths if is_pointer(release.scene.path(repo, rel))]
            if pointers:
                problems.append("%s: %s Git LFS pointers, not models (run git lfs pull): %s%s" % (
                    release.id, plural(len(pointers), "file is" if len(pointers) == 1 else "file") +
                    ("" if len(pointers) == 1 else " are"), ", ".join(pointers[:3]),
                    ", ..." if len(pointers) > 3 else ""))
        plans.append((release, paths))
    license_path = os.path.join(repo, LICENSE)
    if not os.path.isfile(license_path):
        problems.append("missing %s" % LICENSE)
    if problems:
        for text in problems:
            log("ERROR  %s" % text)
        return EXIT_ERROR

    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    source, cache = source_label(repo), {}
    for release, paths in plans:
        name = "-".join(p for p in (release.id, tag) if p)
        dest = os.path.join(out_dir, name)
        prepare_folder(dest)
        # First, so the folder of a build that stopped half way is known as ours and the next one replaces it.
        with open(os.path.join(dest, MARKER), "w", encoding="utf-8", newline="\n") as f:
            f.write(print_list(release, paths, print_section(repo, release.scene), source))
        for rel, to in paths.items():
            target = native(dest, to)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(release.scene.path(repo, rel), target)
        shutil.copyfile(license_path, os.path.join(dest, "LICENSE"))
        size = sum(os.path.getsize(native(dest, to)) for to in paths.values())
        line = "%-44s %4d files, %6.1f MB" % (name, len(paths), size / 1e6)
        if make_zip:
            write_zip(dest, dest + ".zip", {to: release.scene.path(repo, rel) for rel, to in paths.items()}, cache)
            line += " -> %s.zip" % name
        log(line)
    if make_zip:
        update_sums(out_dir)
    log("Output: %s" % out_dir)
    return EXIT_OK


# --------------------------------------------------------------------------
# Command line


# --------------------------------------------------------------------------
# Versions and publishing

STEPS = ("patch", "minor", "major", "current")
VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
FIRST_VERSION = (0, 1, 0)


def is_version(text):
    return text.lower() in STEPS or bool(VERSION.match(text))


def zip_name(release, version):
    return "%s-v%d.%d.%d.zip" % ((release.id,) + tuple(version))


def tag_name(scene, version):
    return "%s-v%d.%d.%d" % ((scene.lower(),) + tuple(version))


def remote_tags(repo, run=subprocess.run):
    """The tag names on GitHub (origin). Raises BuildError."""
    try:
        out = run(["git", "-C", repo, "ls-remote", "--tags", "origin"],
                  capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as e:
        raise BuildError("cannot read the tags on GitHub (git ls-remote): %s" % e)
    return set(line.split("refs/tags/", 1)[1].replace("^{}", "")
               for line in out.splitlines() if "refs/tags/" in line)


def next_version(scene, spec, tags):
    """(major, minor, patch) for a scene: spec is a number or a step from the
    highest <scene>-vX.Y.Z tag; the first version is 0.1.0, also for "current"."""
    m = VERSION.match(spec)
    if m:
        return tuple(int(x) for x in m.groups())
    prefix = scene.lower() + "-"
    done = [tuple(int(x) for x in VERSION.match(t[len(prefix):]).groups())
            for t in tags if t.lower().startswith(prefix) and VERSION.match(t[len(prefix):])]
    step = spec.lower()
    if not done:
        return FIRST_VERSION
    major, minor, patch = max(done)
    if step == "current":
        return (major, minor, patch)
    if step == "major":
        return (major + 1, 0, 0)
    if step == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


# The release page text. Fixed text lives here, not in a config file.
PICTURES = "media/gallery"  # <variant>/top.webp: the gallery top views, already cropped to the controller
# GitHub sizes a Markdown table to its content; HTML cell widths keep the picture column at a third.
TABLE_COLS = ("67%", "33%")
GROUP_TITLES = {"body": "Case", "dpad": "D-pad", "cap": "Capacitive part", "bumpers": "Bumpers"}
WORD_LABELS = {"standard": "standard", "hollow": "hollow", "dpad_stick": "stick", "cap_knob": "knob",
               "cap_plate": "plate", "stock_bumpers": "stock"}
PLAIN_LABELS = {"dpad": "buttons", "bumpers": "generated"}
NOTES_EXPLAIN = [
    "The **standard** case is solid and closed with screws. The **hollow** case is a thin shell without "
    "screws: a middle plate holds the board and locks the top and bottom together.",
    "The **capacitive part** is the Alpakka's touch surface: the **knob** is a small round part next to the "
    "face buttons, the **plate** is a plate around them.",
    "**D-pad buttons** are four separate buttons; the **D-pad stick** is a rocker D-pad.",
    "**Stock bumpers** are fixed, hand-modelled L1/R1 bumpers instead of the generated ones, for when you do "
    "not want to tune bumpers.",
]
NOTES_NEEDS = [
    "4 M2.5 DIN 912 screws and 4 M2.5 nuts%s.",
    "PLA, and a little conductive PLA for the capacitive part if you want the touch function.",
]
NOTES_GUIDES = [
    ("README: what Grip is, pictures and the gallery", REPO_URL + "#readme"),
    ("Printing guide", "docs/print-guide.md"),
    ("Print list", PRINT_LISTS),
    ("Assembly guide", "docs/assembly-guide-%s.md"),      # by shape, see SHAPE_GUIDES
    ("Bill of materials", "docs/bom.md"),
]
SHAPE_GUIDES = {"GripV": "gripv", "GripX": "gripx-gripd", "GripD": "gripx-gripd"}
FIT_REPORT = REPO_URL + "/issues/new?template=fit-report.yml"


def word_label(group, word):
    if not word:
        return PLAIN_LABELS.get(group, "regular")
    return WORD_LABELS.get(word, word.replace("_", " "))


def raw(path):
    return "%s/raw/%s/%s" % (REPO_URL, BRANCH, path)


def download_url(tag, asset):
    return "%s/releases/download/%s/%s" % (REPO_URL, tag, asset)


def render_img(release, repo=None):
    """The gallery top view of a zip's variant (media/gallery/<id>/top.webp)
    as an image for the release table; empty when repo is given and it is not there."""
    path = "%s/%s/top.webp" % (PICTURES, release.id)
    if repo and not os.path.isfile(os.path.join(repo, *path.split("/"))):
        return ""
    return '<img src="%s" alt="%s" width="100%%">' % (raw(path), release.id)


def release_notes(scene, mine, zips, tag, pre=True, repo=None):
    """The text of the GitHub release <tag>: which zip to pick (each name downloads
    its zip, with a top render of each variant), what else is
    needed, the guides, a beta note and the licence. No title: GitHub shows
    the release's own above it."""
    out = []
    if pre:
        out += ["> [!CAUTION]", "> **Beta: not a final release.** Print one test part before the whole "
                "controller, and please [send a fit report](%s), good or bad." % FIT_REPORT, ""]
    out += ["## Which zip to download", "",
            "Download **one** zip. Each holds every part of one version in every tolerance, its "
            "OrcaSlicer projects, the tolerance grids and a `%s`. Print the `%s` parts unless a "
            "tolerance grid shows another fits better. Some plates of the projects hold the same part in another "
            "look or shape: the printing guide says which ones to pick." % (MARKER, DEFAULT_LEVEL), ""]
    # Only the groups whose word differs between the zips of this release.
    groups = [g for g, _ in scene.groups
              if len(set(dict(r.choice).get(g) for r in mine)) > 1]
    used = set(w for r in mine for g, w in r.choice if g in groups)
    # An HTML table: a Markdown one cannot set column widths.
    out += ['<table>', '<tr><th width="%s">Zip</th><th width="%s">Variant</th></tr>' % TABLE_COLS]
    for r, z in zip(mine, zips):
        out.append('<tr><td width="%s"><a href="%s"><code>%s</code></a></td><td width="%s">%s</td></tr>'
                   % (TABLE_COLS[0], download_url(tag, z), z, TABLE_COLS[1], render_img(r, repo)))
    out += ['</table>', ""]
    explain = [t for t, w in zip(NOTES_EXPLAIN, ("hollow", "cap_knob", "dpad_stick", "stock_bumpers")) if w in used]
    out += ["- %s" % t for t in explain]
    out += ["", "If a part does not fit, print its `tight` or `loose` version from the zip and reprint only "
                "that part.", "", "## What else you need", "",
            "For the case; the [Alpakka](https://inputlabs.io/alpakka) board and its battery are not part of this project.", ""]
    bodies = set(dict(r.choice).get("body") for r in mine)
    screws = ", for the standard case; the hollow one needs none" if "hollow" in bodies else ""     # the hollow case has none
    out += ["- %s" % (t % screws if "%s" in t else t) for t in NOTES_NEEDS if bodies != {"hollow"} or "%s" not in t]
    out += ["", "Full list in the [bill of materials](%s)." % link("docs/bom.md"), "", "## Guides", ""]
    out += ["- [%s](%s)" % (title, link(path % SHAPE_GUIDES[scene.folder] if "%s" in path else path))
            for title, path in NOTES_GUIDES if "%s" not in path or scene.folder in SHAPE_GUIDES]
    out += ["- [Report how your print fit](%s)" % FIT_REPORT,
            "", "## License", "",
            "Personal use under [%s](%s). Commercial use needs a separate licence. Credits: %s."
            % (LICENSE_NAME, link(LICENSE), CREDITS), "", NOTICE]
    return "\n".join(out) + "\n"


def release_assets(tag, run):
    """(is a pre-release, [asset names]) of a published GitHub release. Raises BuildError."""
    try:
        out = run(["gh", "release", "view", tag, "--repo", REPO_URL, "--json", "isPrerelease,assets"],
                  capture_output=True, text=True, check=True).stdout
        data = json.loads(out)
    except OSError:
        raise BuildError("the gh tool is not installed; get it from https://cli.github.com and run gh auth login")
    except (subprocess.CalledProcessError, ValueError) as e:
        raise BuildError("%s: cannot read the release (%s)" % (tag, e))
    return bool(data.get("isPrerelease")), [a["name"] for a in data.get("assets", [])]


def publish(repo, scenes, rels, versions, out_dir, pre=True, run=subprocess.run, log=print, replace=False):
    """Upload the built zips of each scene as a GitHub release, or with replace
    into its existing pre-release. Refuses zips that don't hold the STLs and 3MFs on the disk now.
    Returns the exit code."""
    tags = remote_tags(repo, run)
    plans = []
    stale = set(old_projects(repo))
    for scene in scenes:
        version = versions[scene.folder]
        tag = tag_name(scene.folder, version)
        if tag in tags and not replace:
            raise BuildError("%s is already published; pick another version, or --replace" % tag)
        if replace and tag not in tags:
            raise BuildError("%s is not published yet; --replace only updates a published release" % tag)
        mine = [r for r in rels if r.scene is scene]
        scene_dir = os.path.join(out_dir, scene.folder)
        names = [zip_name(r, version) for r in mine]
        missing = [n for n in names if not os.path.isfile(os.path.join(scene_dir, n))]
        if missing:
            raise BuildError("%s: not built yet (%s); build first: build_release.py %s %d.%d.%d"
                             % (tag, ", ".join(missing[:2]) + (", ..." if len(missing) > 2 else ""),
                                scene.folder, *version))
        old = sorted(stale & {rel.rsplit("/", 1)[-1] for r in mine for rel in r.files})
        if old:
            raise BuildError("%s: these 3MFs hold older STLs than orca_slicer/ does now: %s; build the 3MFs and zips "
                             "again" % (tag, ", ".join(old)))
        for release, name in zip(mine, names):
            problem = zip_problem(repo, release, os.path.join(scene_dir, name))
            if problem:
                raise BuildError("%s: %s is out of date (%s); build it again: build_release.py %s %d.%d.%d"
                                 % (tag, name, problem, scene.folder, *version))
        plans.append((scene, version, tag, mine, names, scene_dir))
    try:
        head = run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        on_github = run(["git", "-C", repo, "branch", "-r", "--contains", head],
                        capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as e:
        raise BuildError("cannot read the current commit: %s" % e)
    if not on_github:
        raise BuildError("the current commit is not on GitHub yet; upload it first")
    for scene, version, tag, mine, names, out_dir in plans:
        sums = {n: sha256_file(os.path.join(out_dir, n)) for n in names}
        put_on_page(repo, scene, version, mine, sums, [os.path.join(out_dir, n) for n in names], out_dir, head,
                    pre=pre, replace=replace, run=run, log=log)
    return EXIT_OK


def put_on_page(repo, scene, version, mine, sums, zips, out_dir, head, pre=True, replace=False, run=subprocess.run, log=print,
                extra=()):
    """Uploads zips to the GitHub release of a version: a new one from the commit head, or with replace the pre-release
    that is there. mine: the Release of every zip the page then has; sums: {its name: its SHA-256}. The page may have
    more zips than are uploaded (zips), but none that isn't in sums stays. extra: other files
    for the page (release_zips.py's hashes); without them those of an earlier release go."""
    tag, names = tag_name(scene.folder, version), [zip_name(r, version) for r in mine]
    sums_file = os.path.join(out_dir, "%s-SHA256SUMS.txt" % tag)
    os.makedirs(out_dir, exist_ok=True)
    with open(sums_file, "w", encoding="utf-8", newline="\n") as f:
        for n in names:
            f.write("%s  %s\n" % (sums[n], n))
    notes = os.path.join(out_dir, "%s-notes.md" % tag)
    with open(notes, "w", encoding="utf-8", newline="\n") as f:
        f.write(release_notes(scene, mine, names, tag, pre=pre or replace, repo=repo))
    files = [*zips, *extra, sums_file]
    if replace:
        is_pre, assets = release_assets(tag, run)
        if not is_pre:
            raise BuildError("%s is a regular release; --replace only updates pre-releases" % tag)
        keep = set(names) | {os.path.basename(path) for path in (sums_file, *extra)}
        steps = [(["gh", "release", "upload", tag, "--repo", REPO_URL, "--clobber"] + files, "upload"),
                 (["gh", "release", "edit", tag, "--repo", REPO_URL, "--notes-file", notes], "edit")]
        steps += [(["gh", "release", "delete-asset", tag, a, "--repo", REPO_URL, "--yes"], "delete-asset")
                  for a in assets if a not in keep]
    else:
        cmd = ["gh", "release", "create", tag, "--repo", REPO_URL, "--target", head,
               "--title", "%s v%d.%d.%d" % ((scene.folder,) + tuple(version)), "--notes-file", notes]
        if pre:
            cmd.append("--prerelease")
        steps = [(cmd + files, "create")]
    for cmd, what in steps:
        try:
            run(cmd, check=True)
        except OSError:
            raise BuildError("the gh tool is not installed; get it from https://cli.github.com and run gh auth login")
        except subprocess.CalledProcessError as e:
            raise BuildError("%s: gh release %s failed (%s)" % (tag, what, e))
    log("%s %s%s: %s/releases/tag/%s" % ("Updated" if replace else "Published", tag,
                                         " (pre-release)" if pre or replace else "", REPO_URL, tag))


def main(argv=None):
    p = argparse.ArgumentParser(description="Build the release zips of the printed parts, or check them.",
                                epilog="See README.md next to this script.")
    p.add_argument("what", nargs="*", metavar="SCENE [VERSION]",
                   help="scenes to build or publish (default: all), then a version: 0.2.0, patch, minor or major")
    p.add_argument("--publish", action="store_true", help="upload the built zips of the scenes as GitHub releases")
    p.add_argument("--regular", action="store_true",
                   help="with --publish: a regular release instead of a pre-release (the default)")
    p.add_argument("--replace", action="store_true",
                   help="with --publish: upload into the existing pre-release of that version (default: current), "
                        "overwriting zips of the same name")
    p.add_argument("--check", action="store_true", help="check the releases only; works on Git LFS pointer files")
    p.add_argument("--list", action="store_true", help="list the releases and their file counts, and exit")
    p.add_argument("--print-list", metavar="ID", help="print the PRINT_LIST.md of one release and exit")
    p.add_argument("--release", action="append", metavar="ID", help="only this release (repeatable)")
    p.add_argument("--out", metavar="DIR", help="output folder (default: build/release/ in the repository)")
    p.add_argument("--tag", metavar="TEXT", help="added to folder and zip names, for example v0.1")
    p.add_argument("--no-zip", action="store_true", help="build the folders only")
    p.add_argument("--repo", metavar="DIR", default=DEFAULT_REPO, help="repository root (default: %(default)s)")
    p.add_argument("--allow-pointers", action="store_true",
                   help="build even from Git LFS pointer files (only to try the script)")
    args = p.parse_args(argv)
    repo = os.path.abspath(args.repo)
    try:
        if args.check:
            code, text = check(repo)
            print(text)
            return code
        scenes = load_scenes(repo)
        what = list(args.what)
        spec = what.pop() if what and is_version(what[-1]) else None
        if what:
            by_name = {s.folder.lower(): s for s in scenes}
            unknown = [w for w in what if w.lower() not in by_name]
            if unknown:
                raise BuildError("no scene %s; there are: %s" % (", ".join(unknown), ", ".join(by_name)))
            scenes = [by_name[w.lower()] for w in what]
        rels = releases(scenes)
        out_dir = os.path.abspath(args.out) if args.out else os.path.join(repo, "build", "release")
        if args.publish:
            tags = remote_tags(repo)
            if args.replace and args.regular:
                raise BuildError("--replace only updates pre-releases; leave out --regular")
            default = "current" if args.replace else "patch"
            versions = {s.folder: next_version(s.folder, spec or default, tags) for s in scenes}
            return publish(repo, scenes, rels, versions, out_dir, pre=not args.regular, replace=args.replace)
        if args.list:
            for release in rels:
                print("%-44s %s" % (release.id, plural(len(release.files), "file")))
            return EXIT_OK
        if args.print_list:
            release = find_release(rels, args.print_list)
            sys.stdout.write(print_list(release, layout(release), print_section(repo, release.scene)))
            return EXIT_OK
        chosen = [find_release(rels, r) for r in args.release] if args.release else rels
        if spec and args.tag:
            raise BuildError("give either a version or --tag")
        if not spec and not args.tag:
            spec = "patch"  # the next version of each scene, as --publish takes it
        if spec:
            try:
                tags = remote_tags(repo) if spec.lower() in STEPS else set()
            except BuildError as e:
                print("warning  %s; building without a version" % e, file=sys.stderr)
                spec = None
        code = EXIT_OK
        for scene in scenes:  # each scene in its own folder: build/release/GripV/
            mine = [r for r in chosen if r.scene is scene]
            if not mine:
                continue
            tag = args.tag
            if spec:
                version = next_version(scene.folder, spec, tags)
                print("%s: version %d.%d.%d" % ((scene.folder,) + version))
                tag = "v%d.%d.%d" % version
            code = max(code, build(repo, mine, os.path.join(out_dir, scene.folder), tag, not args.no_zip,
                                   args.allow_pointers))
        return code
    except BuildError as e:
        print("ERROR  %s" % e, file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
