"""Get a build that GitHub CI made, and keep its STLs in git.

    python tools/release/ci_build.py get 7      download build 7 and unpack it into ci/7/
    python tools/release/ci_build.py get        the newest build
    python tools/release/ci_build.py keep 7     put its STLs whose shape changed into orca_slicer/, and delete those it
                                                has no more

The workflow runs these:

    python tools/release/ci_build.py start 7 --parts    put the files of build 7 in place, for a build of some parts
    python tools/release/ci_build.py pack x.zip         zip what the build here made, and list the names to pick from and the hashes
    python tools/release/ci_build.py times              get how long each file took in the last full build (split_build.py)
    python tools/release/ci_build.py place 7            put the files of build 7 in place, to make the release zips from

A CI build (.github/workflows/fallback.yml) is a draft release named build/<n>. Its grip-parts zip, which the
workflow makes with pack, holds every STL and 3MF the build made, under the path a build on the PC writes it to, but
without build/. get unpacks it in ci/<n>/:

    orca_slicer/<controller>/...   the STLs
    3mf_builds/<controller>/...    the 3MFs, or the Builds folder chosen in the Orca tab

A build of some parts, or of only the 3MFs, starts from an earlier build, and its zip is complete too: build.json in
it says which build that was, which files are new and which STLs it exported. A build of only STLs has no 3MFs. When
some STLs may be older than Grip.blend, the build is "partial": keep takes only the STLs it exported, and a release
refuses it.

The release zips are made by release_zips.py, from the files place puts there. They go into the draft of the build too,
where nothing here reads them.

keep gets the build first. It only changes files in orca_slicer/ and lists them; it commits nothing. The STLs
have to come from the Grip.blend that is checked out, so it stops when that one is another than the build's. Blender
on Linux rounds a little differently than on Windows, which changes the bytes of most STLs: keep compares
the shapes, and leaves an STL alone when its shape is the same. An STL in git that the build doesn't have is deleted:
its part was renamed, moved to another folder or left out, and the old file would still go into the release zips.
A partial build deletes nothing: it doesn't show which parts are gone.

It needs gh, signed in to an account that can write to the repo: GitHub shows drafts to nobody else.
"""
import argparse
import hashlib
import http.client
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from itertools import product
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fast_zip  # noqa: E402
import pipeline  # noqa: E402
import rebuild  # noqa: E402
from split_build import SHARES, TIMES  # noqa: E402
import build_release  # noqa: E402
from build_release import REPO_URL  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SLUG = REPO_URL.split("github.com/")[1]
MADE_FROM = ("blender/Grip.blend", "blender/boards", "blender/fonts")   # what the shape of an STL depends on
STLS = "orca_slicer"
BUILD = "build/"      # the folder of a PC build that git ignores; git ignores all of ci/, so it isn't needed there
RECORDS = "build/3mf_builds"   # where rebuild.py keeps them
PARTS_ZIP = "grip-parts-"   # the start of its name
BUILDS = "ci"       # not in build/, so that a CI build is never taken for one made on the PC
DONE = "build.json"   # in the folder of a build once all of it is unpacked: {"commit"}, and what pack says (about)
NAMES = "build/build-names.json"   # for the lists in Pipe's build form: {"stls", "3mfs", "zips": [name]}
HASHES = "build/file-hashes.txt"   # "<content_hash>  <path in the grip-parts zip>" for every STL and 3MF
START = "build/start.json"   # {"from": the build this one starts from, "partial", "files": {STL or 3MF: its hash there}}

# How far two exports of one shape may be apart. The same part exported on Windows and on Linux differs by up to
# 0.00004 mm, 0.012 mm3, 0.12 mm2 and 11 vertices; one engraved letter changes 0.06 mm3 or 1 mm2.
SAME_BOX = 0.001      # mm
SAME_VOLUME = 0.03    # mm3
SAME_AREA = 0.3       # mm2
VERTEX_GRID = 0.01    # mm: a vertex this close to one of the other STL is the same one
SAME_VERTICES = 30    # vertices the other STL doesn't have
# A big part, such as the hollow case, has up to 92 more of those, but on the other's surface, up to 0.006 mm off: its flat
# faces are only cut into other triangles. Those of an engraved letter are off it.
SURFACE_GRID = 0.02   # mm: a vertex this close to the other STL's surface is on it
MANY_VERTICES = 1000  # so many are another shape, without looking where they are

PIECE = 32 << 20   # bytes of a download that go over one connection
CONNECTIONS = 16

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
    """The vertices that have none of the others in their cell or one next to it."""
    return [(x, y, z) for x, y, z in cells - others
            if not any((x + i, y + j, z + k) in others for i, j, k in product((-1, 0, 1), repeat=3))]


def touches(point, t):
    """Whether a point is on a triangle, or closer to it than SURFACE_GRID."""
    corners = t[:3], t[3:6], t[6:]
    if any(not min(c) - SURFACE_GRID <= p <= max(c) + SURFACE_GRID for p, c in zip(point, zip(*corners))):
        return False

    def minus(a, b):
        return a[0] - b[0], a[1] - b[1], a[2] - b[2]

    def cross(a, b):
        return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]

    def distance(corner, normal):   # from the plane through the corner
        return sum(a * b for a, b in zip(minus(point, corner), normal)) / math.hypot(*normal)

    normal = cross(minus(corners[1], corners[0]), minus(corners[2], corners[0]))
    if not any(normal) or abs(distance(corners[0], normal)) > SURFACE_GRID:
        return False
    return all(distance(a, cross(normal, minus(b, a))) >= -SURFACE_GRID
               for a, b in zip(corners, corners[1:] + corners[:1]))


def off_surface(cells, data):
    """How many of the vertices aren't on the surface of an STL."""
    left = sorted(tuple(v * VERTEX_GRID for v in cell) for cell in cells)
    for t in triangles(data):
        # Only the points as far along x as the triangle: there are up to a million triangles.
        start = bisect_left(left, (min(t[::3]) - SURFACE_GRID,))
        end = bisect_left(left, (max(t[::3]) + SURFACE_GRID,), start)
        if start < end:
            left[start:end] = [point for point in left[start:end] if not touches(point, t)]
    return len(left)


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
    for cells, other in ((missing(a, b), new), (missing(b, a), old)):
        if len(cells) > MANY_VERTICES or len(cells) > SAME_VERTICES and off_surface(cells, other) > SAME_VERTICES:
            return False
    return True


# ---------------------------------------------------------------------------
# pack and get

def gh(*args, **options):
    r = subprocess.run(["gh", "api", *args], stderr=subprocess.PIPE, **options)
    if r.returncode:
        raise SystemExit("GitHub: %s" % r.stderr.decode("utf-8", "replace").strip())
    return r.stdout


def find_zip(number, release):
    asset = next((a for a in release["assets"] if a["name"].startswith(PARTS_ZIP)), None)
    if asset is None:
        raise SystemExit("Build %d has no %s zip: it is an old one. Build again." % (number, PARTS_ZIP.rstrip("-")))
    return asset


def releases():
    """Every release on GitHub, drafts too."""
    return json.loads(gh("repos/%s/releases?per_page=100" % SLUG, stdout=subprocess.PIPE))


def find_build(number, fits=lambda release: True):
    """The draft release of a build, or for None of the newest one that fits."""
    builds = {int(r["tag_name"][6:]): r for r in releases()
              if r["tag_name"].startswith("build/") and r["tag_name"][6:].isdigit()}
    if not builds:
        raise SystemExit("No CI builds on GitHub")
    if number is None:
        number = next((n for n in sorted(builds, reverse=True) if fits(builds[n])), None)
        if number is None:
            raise SystemExit("None of the builds on GitHub fits: %s" % ", ".join(map(str, sorted(builds))))
    if number not in builds:
        raise SystemExit("No build %d on GitHub, only %s. Only the newest builds are kept."
                         % (number, ", ".join(map(str, sorted(builds)))))
    return number, builds[number]


def pack(path):
    """Zips the STLs and 3MFs the build made, each under its path in the repo without build/, with rebuild.py's records
    of what the 3MFs were built from."""
    made = sorted({rel for files in pipeline.load_state(REPO)["made"].values() for rel in files})
    if not made:
        raise SystemExit("No build made any STL or 3MF here")
    info = {}
    if (REPO / START).is_file():
        start = json.loads((REPO / START).read_text(encoding="utf-8"))
        new = [rel.removeprefix(BUILD) for rel in made if start["files"].get(rel) != pipeline.file_hash(REPO / rel)]
        shares = (REPO / SHARES).glob("stls-*.json")
        exported = sorted({rel for path in shares for rel in json.loads(path.read_text(encoding="utf-8"))["seconds"]})
        info = {"from": start["from"], "partial": start["partial"], "new": new, "stls": exported}
        print("From build %d, with %d new files:" % (start["from"], len(new)), *new, sep="\n  ")
    records = [p.relative_to(REPO).as_posix() for p in (REPO / RECORDS).rglob(rebuild.RECORD)]
    path.parent.mkdir(parents=True, exist_ok=True)
    fast_zip.write(path, [(DONE, json.dumps(info, indent=1).encode()),
                          *((rel.removeprefix(BUILD), REPO / rel) for rel in made + records)])
    print("%d files, %d MB: %s" % (len(made), path.stat().st_size / 1e6, path))


def ticked_projects():
    """The names of the 3MFs a build makes: the ticked projects of the Orca tab, as the add-on saves them next to
    Grip.blend."""
    presets = [json.loads(path.read_text(encoding="utf-8")) for path in (REPO / "blender").glob("*_preset_3mf.json")]
    return sorted(PurePosixPath(p["name"]).stem for preset in presets for p in preset["orca3mf"]["projects"] if p["use"])


def write_names():
    """Writes what a build can be asked for by name, as the words want it (build_words.py)."""
    made = pipeline.load_state(REPO)["made"].values()
    names = {"stls": sorted({rel.removeprefix(STLS + "/") for files in made for rel in files if rel.endswith(".stl")}),
             "3mfs": ticked_projects(),
             "zips": sorted(r.id for r in build_release.releases(build_release.load_scenes(str(REPO))))}
    (REPO / NAMES).write_text(json.dumps(names, indent=1), encoding="utf-8")


def content_hash(name, file):
    """The SHA-256 of an open file. Of a 3MF, which is a zip, that of a list of what is in it: two builds of the same
    project may pack it differently."""
    sha = hashlib.sha256()
    if name.endswith(".3mf"):
        with zipfile.ZipFile(file) as z:
            sha.update("\n".join(sorted("%s %08x %d" % (i.filename, i.CRC, i.file_size) for i in z.infolist())).encode())
    else:
        for block in iter(lambda: file.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def write_hashes():
    """Writes HASHES, to see which files differ between two builds without downloading them."""
    lines = []
    for rel in sorted({rel for files in pipeline.load_state(REPO)["made"].values() for rel in files}):
        with open(REPO / rel, "rb") as f:
            lines.append("%s  %s\n" % (content_hash(rel, f), rel.removeprefix(BUILD)))
    (REPO / HASHES).write_text("".join(lines), encoding="utf-8", newline="\n")


def about(path):
    """What a build's zip says about it: {"from", "partial", "new", "stls": those it exported} when it started from another."""
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read(DONE)) if DONE in z.namelist() else {}


def is_ancestor(commit):
    """Whether the commit that is checked out has all of this one's changes. Asks GitHub: CI has only the last commit."""
    head = git("rev-parse", "HEAD").stdout.strip()
    r = subprocess.run(["gh", "api", "repos/%s/compare/%s...%s" % (SLUG, commit, head), "--jq", ".status"],
                       capture_output=True, text=True)
    return r.stdout.strip() in ("ahead", "identical")


def put(z, name):
    """Puts a file of a build's zip where a build on the PC writes it. Returns its path in the repo."""
    rel = name if name.startswith((STLS, BUILD)) else BUILD + name
    (REPO / rel).parent.mkdir(parents=True, exist_ok=True)
    with z.open(name) as src, open(REPO / rel, "wb") as out:
        shutil.copyfileobj(src, out, 1 << 20)
    return rel


def start(number, parts, no_3mfs):
    """Puts the files of an earlier build in place, for a build that makes only some again: its STLs, and with parts also
    its 3MFs. Without a number it's the newest build of a commit this branch has."""
    number, release = find_build(number, lambda r: is_ancestor(r["target_commitish"]))
    folder = REPO / "build" / "start"
    folder.mkdir(parents=True, exist_ok=True)
    path = download(find_zip(number, release), folder)
    old = changed_sources(number, release["target_commitish"])
    if old and not parts:
        print("note: Build %d was made from another version of %s: parts whose shape changed since are the old ones"
              % (number, ", ".join(old)))
    made, files = {}, {}
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        # Without the records nobody knows which STLs are in the 3MFs: then all of them are built again.
        with_3mfs = parts and not no_3mfs and any(name.endswith(rebuild.RECORD) for name in names)
        for name in names:
            is_stl, is_record = name.endswith(".stl"), name.endswith(rebuild.RECORD)
            if not (is_stl or with_3mfs and (is_record or name.endswith(".3mf"))):
                continue
            rel = put(z, name)
            if is_record:
                continue
            files[rel] = pipeline.file_hash(REPO / rel)
            made.setdefault(PurePosixPath(rel).parts[1] if is_stl else "3mfs", []).append(rel)
    partial = bool(parts or old or about(path).get("partial"))
    path.unlink()
    pipeline.save_state(REPO, {"made": made, "stls": {scene: pipeline.FROM_BUILD for scene in made if scene != "3mfs"}})
    pipeline.write_list(REPO, "stls")
    (REPO / START).write_text(json.dumps({"from": number, "partial": partial, "files": files}), encoding="utf-8")
    print("Starts from build %d: %d files" % (number, len(files)))


def move_record(path):
    """Makes one of rebuild.py's records name the STLs of this checkout instead of those of the runner that built them."""
    record = json.loads(path.read_text(encoding="utf-8"))
    for entry in record.values():
        stls = rebuild.recorded_stls(entry)
        moved = {rebuild.key(REPO / stl[stl.index(STLS + "/"):]): was for stl, was in stls.items()}
        stls.clear()
        stls.update(moved)
    path.write_text(json.dumps(record), encoding="utf-8")


def place(number, whole=True):
    """Puts the STLs and 3MFs of a build in place, with rebuild.py's records. whole: not of a build of some parts. Returns
    (its number, its commit, whether it is one)."""
    number, release = find_build(number, lambda r: is_ancestor(r["target_commitish"]))
    folder = REPO / "build" / "start"
    folder.mkdir(parents=True, exist_ok=True)
    path = download(find_zip(number, release), folder)
    info = about(path)
    check_full(number, info if whole else {}, release["target_commitish"])
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if not any(name.endswith(".3mf") for name in names):
            raise SystemExit("Build %d has only STLs: a release needs the 3MFs too" % number)
        for name in names:
            if name.endswith((".stl", ".3mf", rebuild.RECORD)):
                rel = put(z, name)
                if name.endswith(rebuild.RECORD):
                    move_record(REPO / rel)
    path.unlink()
    print("The files of build %d are in place" % number, flush=True)
    return number, release["target_commitish"], bool(info.get("partial"))


def times():
    """Puts build/times.json of the newest build that has one in place, or an empty one."""
    path = REPO / TIMES
    path.parent.mkdir(parents=True, exist_ok=True)
    with_times = [(int(r["tag_name"][6:]), asset) for r in releases() for asset in r["assets"]
                  if r["tag_name"].startswith("build/") and r["tag_name"][6:].isdigit() and asset["name"] == path.name]
    if not with_times:
        path.write_text("{}", encoding="utf-8")
        print("No build says how long its files took: guessed from their sizes")
        return
    number, asset = max(with_times, key=lambda found: found[0])
    download(asset, path.parent)
    print("The times of build %d" % number)


def unpack(path, folder):
    """Unpacks the STLs and 3MFs of a build's zip. Returns their paths."""
    with zipfile.ZipFile(path) as z:
        files = [info for info in z.infolist() if info.filename.endswith((".stl", ".3mf"))]
        for info in files:
            info.filename = info.filename.removeprefix(BUILD)   # in the zips of builds 8 and 10
            z.extract(info, folder)
    return [info.filename for info in files]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def storage_url(asset):
    """Where GitHub keeps a draft's file: a link that works for some minutes, without a sign-in."""
    token = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()
    request = urllib.request.Request("https://api.github.com/repos/%s/releases/assets/%d" % (SLUG, asset["id"]), headers={
        "Accept": "application/octet-stream", "Authorization": "Bearer " + token})
    try:
        urllib.request.build_opener(NoRedirect).open(request, timeout=60).close()
    except urllib.error.HTTPError as e:
        if e.code in (302, 307) and e.headers["Location"]:
            return e.headers["Location"]
        raise
    raise OSError("GitHub gave no link to %s" % asset["name"])


def download_piece(url, path, start, size):
    request = urllib.request.Request(url, headers={"Range": "bytes=%d-%d" % (start, start + size - 1)})
    with urllib.request.urlopen(request, timeout=60) as answer, open(path, "r+b") as out:
        if answer.status != 206:
            raise OSError("no pieces from this server")
        out.seek(start)
        shutil.copyfileobj(answer, out, 1 << 20)
        if out.tell() != start + size:
            raise OSError("a piece came incomplete")


def download(asset, folder):
    """Downloads a file of a draft, a big one in many pieces at once: GitHub limits the speed of each connection."""
    path, size = folder / asset["name"], asset["size"]
    try:
        if size <= PIECE:
            raise OSError("too small for pieces")
        url = storage_url(asset)
        with open(path, "wb") as out:
            out.truncate(size)
        with ThreadPoolExecutor(CONNECTIONS) as pool:
            list(pool.map(lambda start: download_piece(url, path, start, min(PIECE, size - start)), range(0, size, PIECE)))
    except (OSError, http.client.HTTPException, subprocess.CalledProcessError) as e:   # then in one piece
        if size > PIECE:
            print("note: %s in one piece, which is slower: %s" % (asset["name"], e))
        with open(path, "wb") as out:
            gh("-H", "Accept: application/octet-stream", "repos/%s/releases/assets/%d" % (SLUG, asset["id"]), stdout=out)
    if path.stat().st_size != size or asset.get("digest") not in (None, "sha256:" + pipeline.file_hash(path)):
        raise SystemExit("%s came incomplete: run it again" % asset["name"])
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
    asset = find_zip(number, release)
    folder.mkdir(parents=True, exist_ok=True)
    # Ignores all of ci/ itself: the .gitignore of an older branch wouldn't.
    (REPO / BUILDS / ".gitignore").write_text("*\n", encoding="utf-8")
    print("Build %d: %d MB" % (number, asset["size"] / 1e6), flush=True)
    path = download(asset, folder)
    names, info = unpack(path, folder), about(path)
    path.unlink()
    commit = release["target_commitish"]
    (folder / DONE).write_text(json.dumps({"commit": commit, **info}, indent=1), encoding="utf-8")
    if info:
        print("From build %d, with %d new files:" % (info["from"], len(info["new"])), *info["new"], sep="\n  ")
    print("%d STLs and %d 3MFs are in %s" % (sum(n.endswith(".stl") for n in names),
                                             sum(n.endswith(".3mf") for n in names), folder))
    return number, folder, commit


# ---------------------------------------------------------------------------
# keep

def git(*args, check=True):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, encoding="utf-8", check=check)


def changed_sources(number, commit):
    """The files of MADE_FROM that are others here than in the commit of the build."""
    if git("cat-file", "-e", commit + "^{commit}", check=False).returncode:
        # CI checks out one commit: without a depth it would get the whole history, which takes minutes
        shallow = git("rev-parse", "--is-shallow-repository").stdout.strip() == "true"
        git("fetch", "-q", *(["--depth=1"] if shallow else []), "origin", commit, check=False)
    changed = git("diff", "--name-only", commit, "--", *MADE_FROM, check=False)
    if changed.returncode:
        raise SystemExit("Can't compare with the commit of build %d (%s): %s" % (number, commit[:7], changed.stderr.strip()))
    return changed.stdout.splitlines()


def check_full(number, info, commit):
    """Stops when some STLs of the build may be older than the Grip.blend that is checked out. info: about its zip."""
    if info.get("partial"):
        raise SystemExit("Build %d is partial: some of its STLs may be older than Grip.blend. A release needs a "
                         "full build." % number)
    check_sources(number, commit)


def check_sources(number, commit):
    """Stops when the build was made from another Grip.blend than the one that is checked out."""
    others = changed_sources(number, commit)
    if others:
        raise SystemExit("Build %d was made from another version of %s than the one here. Build again, or check out %s."
                         % (number, ", ".join(others), commit[:7]))


def is_pointer(path):
    with open(path, "rb") as f:
        return f.read(len(LFS_POINTER)) == LFS_POINTER


def shape_changed(paths):
    new, old = paths
    return not same_shape(old.read_bytes(), new.read_bytes())


def keep(number):
    number, folder, commit = get(number)
    info = json.loads((folder / DONE).read_text(encoding="utf-8"))
    check_sources(number, commit)
    stls = sorted((folder / STLS).rglob("*.stl"))
    if info.get("partial"):
        exported = set(info.get("stls", info.get("new", ())))   # builds up to 40 have no "stls"
        stls = [path for path in stls if path.relative_to(folder).as_posix() in exported]
        print("Build %d is partial: only the %d STLs it exported count" % (number, len(stls)))
    pairs = [(new, REPO / new.relative_to(folder)) for new in stls]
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
    # Only committed ones without changes, so git can bring them back.
    built = {old.relative_to(REPO).as_posix() for _, old in pairs}
    gone = [] if info.get("partial") else [
            rel for rel in git("-c", "core.quotePath=false", "ls-files", "--", STLS).stdout.splitlines()
            if rel.endswith(".stl") and rel not in built and rel not in dirty]
    for rel in gone:
        (REPO / rel).unlink()
        print("deleted %s" % rel)
    print("%d of %d STLs of build %d are new or have another shape, %d are no longer built%s" % (
        len(added) + len(changed), len(pairs), number, len(gone),
        ": look at them, then commit them" if added or changed or gone else ", so there is nothing to commit"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("get", "keep"):
        commands.add_parser(name).add_argument("build", nargs="?", type=lambda text: int(text.removeprefix("build/")),
                                               help="its number (default: the newest)")
    starting = commands.add_parser("start")
    starting.add_argument("build", nargs="?", type=int)
    starting.add_argument("--parts", action="store_true", help="for a build of some parts: also take its 3MFs")
    starting.add_argument("--no-3mfs", action="store_true", help="for a build of only STLs")
    commands.add_parser("place").add_argument("build", type=int)
    commands.add_parser("times")
    commands.add_parser("pack").add_argument("zip", type=Path)
    args = parser.parse_args()
    if args.command == "pack":
        pack(args.zip)
        write_names()
        write_hashes()
    elif args.command == "times":
        times()
    elif args.command == "start":
        start(args.build, args.parts, args.no_3mfs)
    else:
        {"get": get, "keep": keep, "place": place}[args.command](args.build)


if __name__ == "__main__":
    main()
