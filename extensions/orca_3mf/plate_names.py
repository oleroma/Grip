"""Plate names in the 3MF while "Plate names are folders" is on: "/case_standard (indent top_grid)", the plate's folder
and, when several plates use that folder, a label made of the words that tell its STLs apart. Plain Python, no Blender.
"""
import os
import re

_LABELLED = re.compile(r"^(.*\S) \([^()]*\)$")


def words(text):
    """The words of a name or path, split at _, spaces, brackets and slashes."""
    return [w for w in re.split(r"[\s_()\[\]\\/]+", text) if w]


def _stem(path):
    return os.path.splitext(re.split(r"[\\/]", path)[-1])[0]


def folder(name):
    """A plate name without the / at its start (and end): the folder below the project's STL folder."""
    return name.strip().strip("/\\")


def _cut_runs(stem, known):
    """Marks (True) the words of stem that stand in known in the same order, two or more in a row: cap_plate in
    GripV_case_cap_plate, but not the plate of middle_plate."""
    pairs = set(zip(known, known[1:]))
    cut = [False] * len(stem)
    for i, pair in enumerate(zip(stem, stem[1:])):
        if pair in pairs:
            cut[i] = cut[i + 1] = True
    return cut


def _telling(stls, folder_words, project_words):
    """[(place in the first STL's name, word)] of the words all the STLs of a plate have that neither the folder nor
    the project says."""
    names = [words(_stem(path)) for path in stls]
    if not names:
        return []
    others = [{w.lower() for w in name} for name in names[1:]]
    cut = _cut_runs([w.lower() for w in names[0]], project_words)
    return [(i, w) for i, w in enumerate(names[0]) if w.lower() not in folder_words and not cut[i]
            and all(w.lower() in other for other in others)]


def _common_start(rows):
    """How many words all the rows start with."""
    return len(os.path.commonprefix([[w.lower() for _, w in row] for row in rows]))


def _text(row):
    """The label of the words left. A word that comes twice is kept once, the last time (top ... top_grid: top_grid).
    Words that stood next to each other in the STL's name keep their _."""
    last = {w.lower(): i for i, w in row}
    out, before = "", None
    for i, w in row:
        if last[w.lower()] == i:
            out += ("" if before is None else "_" if i == before + 1 else " ") + w
            before = i
    return out


def labels(plates, project=""):
    """A label for each plate, "" for one that needs none. plates: [(plate name, [STL paths of its parts])]. project:
    the project's name. It knows no names: a label is what is left of the STL's name without the words of the folder,
    the pieces of the project's name, and the start and end that all plates of the folder have in common."""
    out = [""] * len(plates)
    sharing = {}
    for i, (name, _) in enumerate(plates):
        if folder(name):
            sharing.setdefault(folder(name).replace("\\", "/").lower(), []).append(i)
    project_words = [w.lower() for w in words(project)]
    for key, group in sharing.items():
        if len(group) < 2:
            continue
        rows = [_telling(plates[i][1], set(words(key)), project_words) for i in group]
        start = _common_start(rows)
        rows = [row[start:] for row in rows]
        end = _common_start([row[::-1] for row in rows])
        same = {}
        for i, row in zip(group, rows):
            out[i] = _text(row[:len(row) - end])
            same.setdefault(out[i].lower(), []).append(i)
        for twins in same.values():
            if len(twins) > 1:
                for number, i in enumerate(twins, 1):
                    out[i] = ("%s %d" % (out[i], number)).strip()
    return out


def written(name, label=""):
    """The name Build writes for a plate: "/folder (label)"."""
    if not folder(name):
        return name
    return "/" + folder(name) + (" (%s)" % label if label else "")


def read(name, is_folder):
    """The folder a 3MF's plate name stands for. Only a name starting with / can have a label; a folder that really
    ends in brackets (is_folder(name)) keeps them."""
    plain = folder(name)
    if not name.strip().startswith("/") or is_folder(plain):
        return plain if name.strip().startswith("/") else name
    labelled = _LABELLED.match(plain)
    return labelled.group(1) if labelled else plain
