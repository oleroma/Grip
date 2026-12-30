"""The last two steps of a build in CI (.github/workflows/fallback.yml): the release zips, and the release.

    python tools/release/release_zips.py make 37                      the zips of build 37 that changed
    python tools/release/release_zips.py make 37 GripV-hollow         only of these zips (words as in pipeline.py)
    python tools/release/release_zips.py make 37 --version patch      every zip, for a new version
    python tools/release/release_zips.py publish 37                   publishes what make put into the draft of build 37

make puts the files of the build in place (ci_build.py place) and compares every zip with the published one of the same
name, by the hashes of its files. They are in <tag>-file-hashes.txt on the release page, which make writes and publish
puts there. A zip that has none there yet is downloaded and compared by the shape of its STLs and of the parts in its 3MFs.
Only the zips where something changed are made, by build_release.py. With --upload they go into the draft of the build,
with zips.json, which says for every zip whether it changed, and why, and build-changes.json, the same for Pipe to show.
Nothing on the release pages changes.

publish builds nothing: it takes exactly the zips of that list. The others stay on their release page as they are. It
stops when a release page changed since the list was made, because the list would no longer say what changes.

A build of some parts may hold parts that are older than Grip.blend. Its zips are only published after Olex saw the
list: the workflow doesn't go from make to publish by itself then (--whole stops such a build).
"""
import argparse
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from itertools import zip_longest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_release as br  # noqa: E402
import ci_build as ci  # noqa: E402
import rebuild  # noqa: E402

REPO = ci.REPO
OUT = "build/release"
PUBLISHED = "build/published"   # the zips of the release pages, to compare with
LIST = "zips.json"   # {"build", "commit", "partial", "releases": {tag: {"scene", "version", "zips": {name: about}, "gone", "hashes"}}}
HASHES = "%s-file-hashes.txt"   # % tag: "<hash>  <zip>" and "<hash>  <zip without .zip>/<file in it>" for each
CHANGES = "build-changes.json"   # for Pipe: {"title", "note", "items": [{"name", "state", "note"}]}
CHANGED, NEW, SAME = "changed", "new", "same"   # what a zip is
PARTIAL = "Only some parts of this build are new. The others come from an earlier build."
ADDED, GONE = "new: ", "gone: "   # before a file in the changes of a zip

VERTEX = re.compile(rb"<vertex ([^>]*?)/?>")
FACE = re.compile(rb"<triangle ([^>]*?)/?>")
ATTRIBUTE = re.compile(rb'([\w:]+)="([^"]*)"')
MADE_FROM_LINE = re.compile(r"^Built from .*\n", re.M)   # in PRINT_LIST.md: the commit


# ---------------------------------------------------------------------------
# What changed

def mesh(model):
    """(the triangles of a 3MF's model file as an STL, {paint: such an STL of the painted ones})."""
    points = []
    for m in VERTEX.finditer(model):
        at = dict(ATTRIBUTE.findall(m[1]))
        points.append((float(at[b"x"]), float(at[b"y"]), float(at[b"z"])))
    every, painted = [], {}
    for m in FACE.finditer(model):
        at = dict(ATTRIBUTE.findall(m[1]))
        corners = [v for key in (b"v1", b"v2", b"v3") for v in points[int(at.pop(key))]]
        every.append(corners)
        if at:
            painted.setdefault(tuple(sorted(at.items())), []).append(corners)
    return stl(every), {paint: stl(faces) for paint, faces in painted.items()}


def stl(faces):
    return b"\0" * 80 + struct.pack("<I", len(faces)) + b"".join(struct.pack("<12x9fH", *corners, 0) for corners in faces)


def same_model(old, new):
    if any(a != b for a, b in zip_longest(*(FACE.sub(b"", VERTEX.sub(b"", model)).split() for model in (old, new)))):
        return False
    (old_all, old_paint), (new_all, new_paint) = mesh(old), mesh(new)
    return (old_paint.keys() == new_paint.keys() and ci.same_shape(old_all, new_all)
            and all(ci.same_shape(old_paint[paint], new_paint[paint]) for paint in old_paint))


def same_project(old, new):
    """Whether two 3MFs (bytes) have the same settings, and parts of the same shape."""
    with zipfile.ZipFile(io.BytesIO(old)) as a, zipfile.ZipFile(io.BytesIO(new)) as b:
        was, now = ({info.filename: (info.CRC, info.file_size) for info in z.infolist()} for z in (a, b))
        if was.keys() != now.keys():
            return False
        # The smallest first: they say where the parts lie, and need no comparing of shapes
        other = sorted((name for name in was if was[name] != now[name]), key=lambda name: was[name][1])
        return all(name.endswith(".model") and same_model(a.read(name), b.read(name)) for name in other)


def same_file(pair):
    """pair: (a zip, the name of a file in it, the path of the file now)."""
    zip_file, member, path = pair
    with zipfile.ZipFile(zip_file) as z:
        old, new = z.read(member), Path(path).read_bytes()
    if path.endswith(".stl"):
        return ci.same_shape(old, new)
    return path.endswith(".3mf") and same_project(old, new)


def compare(repo, pairs):
    """{zip name: [what changed]}. pairs: [(a Release, the published zip of it)]."""
    out, asked = {}, {}
    for release, zip_file in pairs:
        now = {to: release.scene.path(str(repo), rel) for rel, to in br.layout(release).items()}
        now[br.LICENSE] = str(repo / br.LICENSE)
        changes = out[zip_file.name] = []
        with zipfile.ZipFile(zip_file) as z:
            was = {info.filename.partition("/")[2]: info for info in z.infolist()}
            listed = was.pop(br.MARKER, None)
            text = br.print_list(release, br.layout(release), br.print_section(str(repo), release.scene))
            if listed is None or text_hash(z.read(listed).decode("utf-8")) != text_hash(text):
                changes.append(br.MARKER)
        changes += [ADDED + name for name in sorted(now.keys() - was.keys())]
        changes += [GONE + name for name in sorted(was.keys() - now.keys())]
        for name in sorted(now.keys() & was.keys()):
            crc = br.crc32_file(now[name])
            if was[name].CRC != crc or was[name].file_size != os.path.getsize(now[name]):
                # Many zips share a file: it is compared once
                job = asked.setdefault((was[name].CRC, crc, Path(name).suffix), ((str(zip_file), was[name].filename, now[name]), []))
                job[1].append((zip_file.name, name))
    with ProcessPoolExecutor() as pool:
        jobs = list(asked.values())
        for (_, places), same in zip(jobs, pool.map(same_file, [pair for pair, _ in jobs])):
            for zip_name, name in places if not same else ():
                out[zip_name].append(name)
    return out


# ---------------------------------------------------------------------------
# The hashes of the files in a zip: {path in the zip: hash}

def text_hash(text):
    return hashlib.sha256(MADE_FROM_LINE.sub("", text.replace("\r\n", "\n")).encode("utf-8")).hexdigest()


def hashes_now(repo, release, cache):
    """Of the zip a build makes now. cache: {path: hash}, as many zips share a file."""
    files = {to: release.scene.path(str(repo), rel) for rel, to in br.layout(release).items()}
    files[br.LICENSE] = str(repo / br.LICENSE)
    for path in files.values():
        if path not in cache:
            with open(path, "rb") as f:
                cache[path] = ci.content_hash(path, f)
    text = br.print_list(release, br.layout(release), br.print_section(str(repo), release.scene))
    return {**{to: cache[path] for to, path in files.items()}, br.MARKER: text_hash(text)}


def hashes_in(zip_file):
    """Of a zip that is there."""
    out = {}
    with zipfile.ZipFile(zip_file) as z:
        for info in z.infolist():
            name, data = info.filename.partition("/")[2], z.read(info)
            out[name] = text_hash(data.decode("utf-8")) if name == br.MARKER else ci.content_hash(name, io.BytesIO(data))
    return out


def differences(was, now):
    """What changed, as compare says it."""
    return ([ADDED + name for name in sorted(now.keys() - was.keys())] + [GONE + name for name in sorted(was.keys() - now.keys())]
            + [name for name in sorted(now.keys() & was.keys()) if was[name] != now[name]])


def hash_lines(zips):
    """The text of HASHES. zips: {name: (its own SHA-256, the hashes of its files)}."""
    return "".join("%s  %s\n" % line for name, (sha, files) in sorted(zips.items())
                   for line in [(sha, name), *((h, "%s/%s" % (name.removesuffix(".zip"), file)) for file, h in sorted(files.items()))])


def published_hashes(text, page):
    """{zip: (its SHA-256, the hashes of its files)} from the text of HASHES. Without zips that were replaced since."""
    lines = [line.split("  ", 1) for line in text.splitlines()]
    zips = {name: (sha, {}) for sha, name in lines if "/" not in name and name in page and digest(page[name]) == sha}
    for sha, name in lines:
        folder, slash, file = name.partition("/")
        if slash and folder + ".zip" in zips:
            zips[folder + ".zip"][1][file] = sha
    return zips


# ---------------------------------------------------------------------------
# GitHub

def published(releases):
    """{tag: {asset name: asset}} of the release pages."""
    return {r["tag_name"]: {a["name"]: a for a in r["assets"]} for r in releases if not r["draft"]}


def digest(asset):
    return (asset.get("digest") or "").removeprefix("sha256:")


def fetch(asset, folder):
    """An asset's file, downloaded unless it is there."""
    path = folder / asset["name"]
    if not (path.is_file() and digest(asset) and br.sha256_file(str(path)) == digest(asset)):
        folder.mkdir(parents=True, exist_ok=True)
        ci.download(asset, folder)
    return path


# ---------------------------------------------------------------------------
# make

def picked(rels, words):
    """The zips whose name the words pick: all of them without words."""
    lost = rebuild.unused(words, [rebuild.own_names(r.scene.folder, r.id) for r in rels])
    if lost:
        raise SystemExit("No zip has this in its name: %s. There are: %s" % (", ".join(lost), ", ".join(r.id for r in rels)))
    return [r for r in rels if rebuild.matches(rebuild.own_names(r.scene.folder, r.id), words)]


def make(number, words, version, whole, upload):
    number, commit, partial = ci.place(number, whole)
    os.environ["CI_BUILD"] = str(number)   # for the print lists
    old = br.old_projects(str(REPO))
    if old:
        raise SystemExit("These 3MFs of build %d hold older STLs than the build does: %s. Build the 3MFs again."
                         % (number, ", ".join(old)))
    rels = br.releases(br.load_scenes(str(REPO)))
    chosen = picked(rels, words)
    pages, tags = published(ci.releases()), br.remote_tags(str(REPO))
    listed = {"build": number, "commit": ci.git("rev-parse", "HEAD").stdout.strip(), "partial": partial, "releases": {}}
    cache = {}
    for scene in dict.fromkeys(r.scene for r in chosen):
        numbers = br.next_version(scene.folder, version, tags)
        tag, page = br.tag_name(scene.folder, numbers), pages.get(br.tag_name(scene.folder, numbers), {})
        names = {br.zip_name(r, numbers): r for r in rels if r.scene is scene}
        mine = {name: r for name, r in names.items() if r in chosen}
        if not page and len(mine) < len(names):
            raise SystemExit("%s is a new version: it needs every zip of %s" % (tag, scene.folder))
        hash_file = HASHES % tag
        hashes = published_hashes(fetch(page[hash_file], REPO / PUBLISHED).read_text(encoding="utf-8"), page) if hash_file in page else {}
        now = {name: hashes_now(REPO, r, cache) for name, r in mine.items()}
        fetched = {name: fetch(page[name], REPO / PUBLISHED) for name in mine if name in page and name not in hashes}
        changes = {**compare(REPO, [(mine[name], path) for name, path in fetched.items()]),
                   **{name: differences(hashes[name][1], now[name]) for name in mine if name in hashes}}
        zips = {name: {"state": NEW if name not in page else CHANGED if changes[name] else SAME,
                       "changes": changes.get(name, [])} for name in mine}
        todo = [r for name, r in mine.items() if zips[name]["state"] != SAME]
        out = REPO / OUT / scene.folder
        if todo and br.build(str(REPO), todo, str(out), "v%d.%d.%d" % numbers):
            raise SystemExit("The zips of %s weren't made: the reason is above" % scene.folder)
        for name, about in zips.items():
            if about["state"] != SAME:
                about["sha256"] = br.sha256_file(str(out / name))
                hashes[name] = about["sha256"], now[name]
            elif name in fetched:
                hashes[name] = digest(page[name]), hashes_in(fetched[name])
        out.mkdir(parents=True, exist_ok=True)
        (out / hash_file).write_text(hash_lines({name: hashes[name] for name in names if name in hashes}),
                                     encoding="utf-8", newline="\n")
        listed["releases"][tag] = {
            "scene": scene.folder, "version": list(numbers), "zips": zips,
            "hashes": br.sha256_file(str(out / hash_file)),
            "page": {name: digest(asset) for name, asset in page.items()},
            "gone": sorted(name for name in page if name.endswith(".zip") and name not in names)}
    path = REPO / OUT / LIST
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(listed, indent=1), encoding="utf-8")
    changes = path.with_name(CHANGES)
    changes.write_text(json.dumps(for_pipe(listed), indent=1), encoding="utf-8")
    say(summary(listed))
    if upload:
        files = [path, changes] + [REPO / OUT / r["scene"] / name for tag, r in listed["releases"].items()
                                   for name in [HASHES % tag, *to_publish(r)]]
        gh("release", "upload", "build/%d" % number, "--repo", br.REPO_URL, "--clobber", *map(str, files))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("build=%d\n" % number)


def to_publish(release):
    return [name for name, about in release["zips"].items() if about["state"] != SAME]


def why(about):
    """What changed in a zip, in a few words."""
    files = [change for change in about["changes"] if not change.startswith((ADDED, GONE))]
    out = files[:5] + (["%d more" % (len(files) - 5)] if len(files) > 5 else [])
    for start, what in ((ADDED, "new"), (GONE, "gone")):
        count = sum(change.startswith(start) for change in about["changes"])
        out += ["%s %s" % (br.plural(count, "file"), what)] if count else []
    return ", ".join(out)


def total(listed):
    count = sum(len(to_publish(r)) for r in listed["releases"].values())
    return "%d of %d zips to publish." % (count, sum(len(r["zips"]) for r in listed["releases"].values()))


def for_pipe(listed):
    """The list as Pipe shows it on the build."""
    items = [{"name": name.removesuffix(".zip"), "state": about["state"], "note": why(about)}
             for r in listed["releases"].values() for name, about in r["zips"].items()]
    items += [{"name": name.removesuffix(".zip"), "state": "gone", "note": "nothing makes it any more"}
              for r in listed["releases"].values() for name in r["gone"]]
    return {"title": "What a release changes", "note": " ".join([total(listed)] + [PARTIAL] * listed["partial"]), "items": items}


def summary(listed):
    """The list for Olex, as Markdown."""
    out = ["### Release zips of build %d, compared with the release pages" % listed["build"], ""]
    if listed["partial"]:
        out += [PARTIAL, ""]
    out += ["| Zip | What happens | Why |", "| --- | --- | --- |"]
    for tag, release in listed["releases"].items():
        for name, about in release["zips"].items():
            out.append("| %s | %s | %s |" % (name, {NEW: "added", CHANGED: "replaced", SAME: "stays as it is"}[about["state"]],
                                             why(about)))
        out += ["| %s | removed | nothing makes it any more |" % name for name in release["gone"]]
    return "\n".join(out + ["", total(listed)])


def say(text):
    print(text, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n")


def gh(*args):
    if subprocess.run(["gh", *args]).returncode:
        raise SystemExit("gh %s failed: the reason is above" % " ".join(args[:2]))


# ---------------------------------------------------------------------------
# publish

def check_pages(listed, pages):
    """Stops when a release page isn't as it was when the list was made."""
    for tag, release in listed["releases"].items():
        if {name: digest(asset) for name, asset in pages.get(tag, {}).items()} != release["page"]:
            raise SystemExit("The release page %s changed since the zips of build %d were made: make the zips again first"
                             % (tag, listed["build"]))


def publish(number):
    releases = ci.releases()
    number, draft = ci.find_build(number)
    assets, pages = {a["name"]: a for a in draft["assets"]}, published(releases)
    if LIST not in assets:
        raise SystemExit("Build %d has no release zips yet: run its zips step first" % number)
    folder = REPO / OUT
    listed = json.loads(fetch(assets[LIST], folder).read_text(encoding="utf-8"))
    if not ci.is_ancestor(listed["commit"]):
        raise SystemExit("The zips of build %d were made from %s, which isn't merged here: merge it, or make the zips again"
                         % (number, listed["commit"][:7]))
    check_pages(listed, pages)
    todo = {tag: r for tag, r in listed["releases"].items() if to_publish(r) or r["gone"]}
    for tag, release in todo.items():   # all of them before the first page changes
        wanted = {name: release["zips"][name]["sha256"] for name in to_publish(release)}
        for name, sha in {**wanted, HASHES % tag: release.get("hashes")}.items():
            path = fetch(assets[name], folder / release["scene"]) if name in assets else None
            if path is None or br.sha256_file(str(path)) != sha:
                raise SystemExit("%s in the draft of build %d isn't the one on its list: make the zips again" % (name, number))
    scenes = {scene.folder: scene for scene in br.load_scenes(str(REPO))} if todo else {}
    head = ci.git("rev-parse", "HEAD").stdout.strip()
    for tag, release in todo.items():
        scene, numbers = scenes[release["scene"]], tuple(release["version"])
        sums = {**{name: was for name, was in release["page"].items() if name.endswith(".zip") and name not in release["gone"]},
                **{name: release["zips"][name]["sha256"] for name in to_publish(release)}}
        mine = [r for r in br.releases([scene]) if br.zip_name(r, numbers) in sums]
        br.put_on_page(str(REPO), scene, numbers, mine, sums, [str(folder / scene.folder / n) for n in to_publish(release)],
                       str(folder / scene.folder), head, replace=bool(release["page"]),
                       extra=[str(folder / scene.folder / (HASHES % tag))])
    say("Published %d zips of build %d%s" % (sum(len(to_publish(r)) for r in todo.values()), number,
                                            "" if todo else ": nothing changed"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    making = commands.add_parser("make")
    making.add_argument("build", help="its number, or newest: the newest one this commit has")
    making.add_argument("words", nargs="*", help="only the zips with one of these in their name")
    making.add_argument("--version", default="current", help="current, or for a new version patch, minor, major or a number")
    making.add_argument("--whole", action="store_true", help="stop when only some parts of the build are new")
    making.add_argument("--upload", action="store_true", help="put the zips into the draft of the build")
    commands.add_parser("publish").add_argument("build", type=int)
    args = parser.parse_args()
    try:
        if args.command == "publish":
            publish(args.build)
        else:
            make(None if args.build == "newest" else int(args.build), args.words, args.version, args.whole, args.upload)
    except br.BuildError as e:
        raise SystemExit("ERROR  %s" % e)


if __name__ == "__main__":
    main()
