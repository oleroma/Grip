"""Get a build that GitHub CI made, and keep its STLs in git.

    python tools/release/ci_build.py get 7      download build 7 and unpack it into ci/7/
    python tools/release/ci_build.py get        the newest build
    python tools/release/ci_build.py keep 7     put its STLs whose shape changed into orca_slicer/

A CI build (.github/workflows/fallback.yml) is a draft release named build/<n>. Its zips hold the same STL
many times, once per variant. get puts them where a build on the PC leaves them, but in ci/<n>/:

    orca_slicer/<controller>/...     each STL once
    3mf_builds/<controller>/...      each 3MF once
    release/<controller>/...         the zips

keep gets the build first. It only changes files in orca_slicer/ and lists them; it commits nothing. The STLs
have to come from the Grip.blend that is checked out, so it stops when that one is another than the build's. Blender
on Linux rounds a little differently than on Windows, which changes the bytes of most STLs: keep compares
the shapes, and leaves an STL alone when its shape is the same.

It needs gh, signed in to an account that can write to the repo: GitHub shows drafts to nobody else.
"""
import argparse
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from itertools import product
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_release import REPO_URL  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SLUG = REPO_URL.split("github.com/")[1]
MADE_FROM = ("blender/Grip.blend", "blender/boards", "blender/fonts")   # what the shape of an STL depends on
STLS = "orca_slicer"
PROJECTS = "3mf_builds"
ZIPS = "release"
BUILDS = "ci"       # not in build/, so that a CI build is never taken for one made on the PC
DONE = "build.json"   # in the folder of a build once all of it is unpacked: {"commit": ...}
DOWNLOADS = 4         # at the same time

# How far two exports of one shape may be apart. The same part exported on Windows and on Linux differs by up to
# 0.00004 mm, 0.012 mm3, 0.12 mm2 and 11 vertices; one engraved letter changes 0.06 mm3 or 1 mm2.
SAME_BOX = 0.001      # mm
SAME_VOLUME = 0.03    # mm3
SAME_AREA = 0.3       # mm2
VERTEX_GRID = 0.01    # mm: a vertex this close to one of the other STL is the same one
SAME_VERTICES = 30    # vertices the other STL doesn't have

TRIANGLE = struct.Struct("<12x9f2x")
STL_HEADER = 84
LFS_POINTER = b"version https://git-lfs"


# ---------------------------------------------------------------------------
# Shapes

def triangles(data):
    count = int.from_bytes(data[80:STL_HEADER], "little")
    if len(data) != STL_HEADER + count * TRIANGLE.size:
        raise SystemExit("Not a binary STL")
    return TRIANGLE.iter_unpack(memoryview(data)[STL_HEADER:])


def measures(data):
    """(box, volume, area) of an STL; box is its smallest and largest x, y and z."""
    volume = area = 0.0
    low, high = [math.inf] * 3, [-math.inf] * 3
    for ax, ay, az, bx, by, bz, cx, cy, cz in triangles(data):
        ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        volume += ax * nx + ay * ny + az * nz
        area += math.sqrt(nx * nx + ny * ny + nz * nz)
        for axis, values in enumerate(((ax, bx, cx), (ay, by, cy), (az, bz, cz))):
            low[axis], high[axis] = min(low[axis], *values), max(high[axis], *values)
    return low + high, volume / 6, area / 2


def vertices(data):
    grid = 1 / VERTEX_GRID
    cells = set()
    for t in triangles(data):
        q = [round(v * grid) for v in t]
        cells.update(((q[0], q[1], q[2]), (q[3], q[4], q[5]), (q[6], q[7], q[8])))
    return cells


def missing(cells, others):
    """How many of the vertices have none of the others in their cell or one next to it."""
    return sum(not any((x + i, y + j, z + k) in others for i, j, k in product((-1, 0, 1), repeat=3))
               for x, y, z in cells - others)


def same_shape(old, new):
    """Whether two binary STLs (bytes) are the same part, exported on another computer."""
    if old == new:
        return True
    (old_box, old_volume, old_area), (new_box, new_volume, new_area) = measures(old), measures(new)
    if (any(abs(a - b) > SAME_BOX for a, b in zip(old_box, new_box))
            or abs(old_volume - new_volume) > SAME_VOLUME or abs(old_area - new_area) > SAME_AREA):
        return False
    # A hole that moved leaves all of that as it was, but not the vertices.
    a, b = vertices(old), vertices(new)
    return max(missing(a, b), missing(b, a)) <= SAME_VERTICES


# ---------------------------------------------------------------------------
# get

def gh(*args, **options):
    r = subprocess.run(["gh", "api", *args], stderr=subprocess.PIPE, **options)
    if r.returncode:
        raise SystemExit("GitHub: %s" % r.stderr.decode("utf-8", "replace").strip())
    return r.stdout


def find_build(number):
    """The draft release of a build, or of the newest one for None."""
    releases = json.loads(gh("repos/%s/releases?per_page=100" % SLUG, stdout=subprocess.PIPE))
    builds = {int(r["tag_name"][6:]): r for r in releases
              if r["tag_name"].startswith("build/") and r["tag_name"][6:].isdigit()}
    if not builds:
        raise SystemExit("No CI builds on GitHub")
    if number is None:
        number = max(builds)
    if number not in builds:
        raise SystemExit("No build %d on GitHub, only %s. Only the newest builds are kept."
                         % (number, ", ".join(map(str, sorted(builds)))))
    return number, builds[number]


def place(zip_name, member):
    """Where a file of a build's zip goes in the build's folder, or None for one that isn't an STL or 3MF. A 3MF is
    in the zip's top folder or its tolerance_grids/.
    GripV-cap_knob-dev.zip has GripV-cap_knob-dev/case/x.stl; the zip of chosen parts has orca_slicer/GripV/case/x.stl."""
    path = PurePosixPath(member)
    if path.suffix not in (".stl", ".3mf") or ".." in path.parts or path.is_absolute():
        return None
    if path.parts[0] == STLS:
        return Path(*path.parts)
    controller = zip_name.split("-")[0]
    return Path(PROJECTS, controller, path.name) if path.suffix == ".3mf" else Path(STLS, controller, *path.parts[1:])


def unpack(path, folder, seen):
    with zipfile.ZipFile(path) as z:
        for member in z.infolist():
            target = place(path.name, member.filename)
            if target is None or target in seen:
                continue
            seen.add(target)
            (folder / target).parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as src, open(folder / target, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)


def download(asset, folder):
    path = folder / asset["name"]
    with open(path, "wb") as out:
        gh("-H", "Accept: application/octet-stream", "repos/%s/releases/assets/%d" % (SLUG, asset["id"]), stdout=out)
    if path.stat().st_size != asset["size"]:
        raise SystemExit("%s came incomplete: run it again" % asset["name"])
    print("  " + asset["name"], flush=True)
    return path


def get(number):
    """Downloads and unpacks a build. Returns (its number, its folder, the commit it was made from)."""
    if number is not None and (REPO / BUILDS / str(number) / DONE).is_file():
        folder = REPO / BUILDS / str(number)
        print("Build %d is in %s" % (number, folder))
        return number, folder, json.loads((folder / DONE).read_text(encoding="utf-8"))["commit"]
    number, release = find_build(number)
    folder = REPO / BUILDS / str(number)
    if (folder / DONE).is_file():
        return get(number)
    folder.mkdir(parents=True, exist_ok=True)
    # Ignores all of ci/ itself: the .gitignore of an older branch wouldn't.
    (REPO / BUILDS / ".gitignore").write_text("*\n", encoding="utf-8")
    zips = [a for a in release["assets"] if a["name"].endswith(".zip")]
    print("Build %d: %d zips, %d MB" % (number, len(zips), sum(a["size"] for a in zips) / 1e6), flush=True)
    with ThreadPoolExecutor(DOWNLOADS) as pool:
        paths = list(pool.map(lambda asset: download(asset, folder), zips))
    seen = set()
    for path in paths:
        unpack(path, folder, seen)
        if path.name.startswith("Grip"):   # not the zip of chosen parts, which a PC build doesn't make
            (folder / ZIPS / path.name.split("-")[0]).mkdir(parents=True, exist_ok=True)
            path.replace(folder / ZIPS / path.name.split("-")[0] / path.name)
        else:
            path.unlink()
    commit = release["target_commitish"]
    (folder / DONE).write_text(json.dumps({"commit": commit}), encoding="utf-8")
    print("%d STLs and %d 3MFs are in %s" % (sum(p.suffix == ".stl" for p in seen),
                                             sum(p.suffix == ".3mf" for p in seen), folder))
    return number, folder, commit


# ---------------------------------------------------------------------------
# keep

def git(*args, check=True):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, encoding="utf-8", check=check)


def check_source(number, commit):
    """Stops when the build was made from another Grip.blend than the one that is checked out."""
    if git("cat-file", "-e", commit + "^{commit}", check=False).returncode:
        git("fetch", "-q", "origin", commit, check=False)
    changed = git("diff", "--name-only", commit, "--", *MADE_FROM, check=False)
    if changed.returncode:
        raise SystemExit("Can't compare with the commit of build %d (%s): %s" % (number, commit[:7], changed.stderr.strip()))
    if changed.stdout.strip():
        raise SystemExit("Build %d was made from another version of %s than the one here. Build again, or check out %s."
                         % (number, ", ".join(changed.stdout.split("\n")[:-1]), commit[:7]))


def is_pointer(path):
    with open(path, "rb") as f:
        return f.read(len(LFS_POINTER)) == LFS_POINTER


def shape_changed(paths):
    new, old = paths
    return not same_shape(old.read_bytes(), new.read_bytes())


def keep(number):
    number, folder, commit = get(number)
    check_source(number, commit)
    pairs = [(new, REPO / new.relative_to(folder)) for new in sorted((folder / STLS).rglob("*.stl"))]
    dirty = {line[3:].strip('"') for line in git("status", "--porcelain", "-uall", "--", STLS).stdout.splitlines()}
    touched = [old.relative_to(REPO).as_posix() for _, old in pairs if old.relative_to(REPO).as_posix() in dirty]
    if touched:
        raise SystemExit("%d of these STLs have changes that aren't committed: %s. Commit or undo them first."
                         % (len(touched), ", ".join(touched[:5])))
    added = [(new, old) for new, old in pairs if not old.is_file()]
    known = [(new, old) for new, old in pairs if old.is_file()]
    # The pointer of an STL that git LFS hasn't downloaded has its SHA-256: the same file needs no download.
    same = {old for new, old in known if is_pointer(old)
            and hashlib.sha256(new.read_bytes()).hexdigest() in old.read_text(encoding="utf-8")}
    known = [(new, old) for new, old in known if old not in same]
    absent = [old.relative_to(REPO).as_posix() for _, old in known if is_pointer(old)]
    if absent:
        print("Getting %d STLs from git LFS to compare with" % len(absent), flush=True)
        for start in range(0, len(absent), 100):   # Windows allows about 32,000 characters
            git("lfs", "pull", "-I", ",".join(absent[start:start + 100]))
    with ProcessPoolExecutor() as pool:
        changed = [pair for pair, other in zip(known, pool.map(shape_changed, known, chunksize=2)) if other]
    for new, old in added + changed:
        old.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(new, old)
        print("%s %s" % ("new    " if (new, old) in added else "changed", old.relative_to(REPO).as_posix()))
    print("%d of %d STLs of build %d are new or have another shape%s" % (
        len(added) + len(changed), len(pairs), number,
        ": look at them, then commit them" if added or changed else ", so there is nothing to commit"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("get", "keep"))
    parser.add_argument("build", nargs="?", type=lambda text: int(text.removeprefix("build/")),
                        help="its number (default: the newest)")
    args = parser.parse_args()
    {"get": get, "keep": keep}[args.command](args.build)


if __name__ == "__main__":
    main()
