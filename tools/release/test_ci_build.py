import hashlib
import io
import json
import struct
import subprocess
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

import ci_build as ci


def box(x0, y0, z0, x1, y1, z1, inside_out=False):
    c = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    tris = [t for a, b, d, e in quads for t in ((c[a], c[b], c[d]), (c[a], c[d], c[e]))]
    return [t[::-1] for t in tris] if inside_out else tris


def stl(tris, shift=0.0):
    body = b"".join(struct.pack("<12fH", 0, 0, 0, *(v + shift for p in t for v in p), 0) for t in tris)
    return b"\0" * 80 + struct.pack("<I", len(tris)) + body


def holes(at):
    """A part with ten small holes, which start at x = at."""
    return box(0, 0, 0, 50, 50, 20) + [t for i in range(10) for t in box(at, 4 * i + 2, 5, at + 1, 4 * i + 3, 6, True)]


def cut_top(first):
    """A box whose flat top is cut into 40 strips, the first one this wide."""
    xs = [0, *(first + i for i in range(40)), 50]
    strips = [t for a, b in zip(xs, xs[1:]) for t in (((a, 0, 20), (b, 0, 20), (b, 50, 20)), ((a, 0, 20), (b, 50, 20), (a, 50, 20)))]
    return [t for t in box(0, 0, 0, 50, 50, 20) if any(z != 20 for _, _, z in t)] + strips


class ShapeTest(unittest.TestCase):
    def test_measures(self):
        low_high, volume, area = ci.measures(stl(box(0, 0, 0, 2, 3, 4)))
        self.assertEqual(low_high, [0, 0, 0, 2, 3, 4])
        self.assertAlmostEqual(volume, 24)
        self.assertAlmostEqual(area, 52)

    def test_rounding_and_order_are_the_same_shape(self):
        part = holes(5)
        self.assertTrue(ci.same_shape(stl(part), stl(part[::-1], shift=0.00003)))

    def test_a_flat_face_cut_into_other_triangles_is_the_same_shape(self):   # the hollow case from Linux
        self.assertTrue(ci.same_shape(stl(cut_top(1)), stl(cut_top(1.5))))

    def test_another_size_is_not(self):
        self.assertFalse(ci.same_shape(stl(box(0, 0, 0, 2, 3, 4)), stl(box(0, 0, 0, 2, 3, 4.1))))

    def test_moved_holes_are_not(self):   # same box, volume and area
        self.assertFalse(ci.same_shape(stl(holes(5)), stl(holes(5.2))))


class PackTest(unittest.TestCase):
    def test_a_build_unpacks_what_it_made_without_the_build_folder(self):
        made = {"GripV": ["orca_slicer/GripV/case_hollow/top.stl"], "3mfs": ["build/3mf_builds/GripV/GripV_a.3mf"]}
        with tempfile.TemporaryDirectory() as tmp:
            repo, out = Path(tmp, "repo"), Path(tmp, "out")
            for name in (made["GripV"][0], made["3mfs"][0], "orca_slicer/GripV/not_built.stl"):
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text(name)
            ci.pipeline.save_state(repo, {"made": made})
            with mock.patch.object(ci, "REPO", repo), redirect_stdout(StringIO()):
                ci.pack(repo / "build/grip-parts-0.1.7.zip")
            ci.unpack(repo / "build/grip-parts-0.1.7.zip", out)
            with zipfile.ZipFile(repo / "build/grip-parts-0.1.7.zip") as z:
                self.assertEqual(z.namelist(), ["build.json", "3mf_builds/GripV/GripV_a.3mf", "orca_slicer/GripV/case_hollow/top.stl"])
            files = {p.relative_to(out).as_posix(): p.read_text() for p in out.rglob("*.*")}
        self.assertEqual(files, {name.removeprefix("build/"): name for name in made["GripV"] + made["3mfs"]})

    def test_an_older_zip_with_the_build_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "grip-parts-0.1.10.zip")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("build/3mf_builds/GripV/GripV_a.3mf", "x")
            self.assertEqual(ci.unpack(path, Path(tmp, "out")), ["3mf_builds/GripV/GripV_a.3mf"])
            self.assertTrue(Path(tmp, "out/3mf_builds/GripV/GripV_a.3mf").is_file())


class StartTest(unittest.TestCase):
    """A build that starts from build 7, which has two STLs and a 3MF."""
    A, B, PROJECT, RECORD = ("orca_slicer/GripD/a.stl", "orca_slicer/GripV/b.stl", "3mf_builds/GripV/GripV_a.3mf",
                             "3mf_builds/GripV/stl_hashes.json")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()

    def start(self, parts=False, no_3mfs=False, changed=(), about=None):
        def download(_asset, folder):
            with zipfile.ZipFile(folder / "x.zip", "w") as z:
                for name in (self.A, self.B, self.PROJECT, self.RECORD):
                    z.writestr(name, name)
                z.writestr("build.json", json.dumps(about or {}))
            return folder / "x.zip"
        with mock.patch.multiple(ci, REPO=self.repo, download=download, changed_sources=lambda *_: list(changed),
                                 find_build=lambda *_: (7, {"target_commitish": "c", "assets": [{"name": "grip-parts-0.1.7.zip"}]})), \
                redirect_stdout(StringIO()):
            ci.start(None, parts, no_3mfs)
            (self.repo / self.B).write_text("changed")
            if parts:   # A came out the same as in build 7
                for number, rel in enumerate((self.B, self.A), 1):
                    share = self.repo / ci.SHARES / ("stls-%d.json" % number)
                    share.parent.mkdir(parents=True, exist_ok=True)
                    share.write_text(json.dumps({"seconds": {rel: 1}}))
            ci.pack(self.repo / "out.zip")
        return ci.about(self.repo / "out.zip")

    def test_some_parts(self):
        self.assertEqual(self.start(parts=True), {"from": 7, "partial": True, "new": [self.B], "stls": [self.A, self.B]})
        with zipfile.ZipFile(self.repo / "out.zip") as z:
            self.assertEqual(sorted(z.namelist()), sorted(["build.json", self.A, self.B, self.PROJECT, self.RECORD]))
        state = ci.pipeline.load_state(self.repo)
        self.assertEqual(state["made"], {"GripD": [self.A], "GripV": [self.B], "3mfs": ["build/" + self.PROJECT]})
        self.assertEqual(state["stls"], {"GripD": ci.pipeline.FROM_BUILD, "GripV": ci.pipeline.FROM_BUILD})

    def place(self, names, about=None, changed=()):
        record = json.dumps({"GripV_a.3mf": {"stls": {"/runner/Grip/" + self.A: "1"}, "settings": "s"}})
        def download(_asset, folder):
            with zipfile.ZipFile(folder / "x.zip", "w") as z:
                for name in names:
                    z.writestr(name, record if name == self.RECORD else name)
                z.writestr("build.json", json.dumps(about or {}))
            return folder / "x.zip"
        with mock.patch.multiple(ci, REPO=self.repo, download=download, changed_sources=lambda *_: list(changed),
                                 find_build=lambda *_: (7, {"target_commitish": "c", "assets": [{"name": "grip-parts-0.1.7.zip"}]})), \
                redirect_stdout(StringIO()):
            ci.place(7)
        return sorted(p.relative_to(self.repo).as_posix() for p in self.repo.rglob("*.*"))

    def test_a_release_takes_only_a_full_build_of_this_blend(self):
        files = [self.A, self.PROJECT, self.RECORD]
        for refused, why in (({"about": {"partial": True}}, "Build 7 is partial"), ({"names": [self.A]}, "only STLs"),
                             ({"changed": ["blender/Grip.blend"]}, "another version of blender/Grip.blend")):
            with self.assertRaisesRegex(SystemExit, why):
                self.place(**{"names": files, **refused})
            self.assertFalse((self.repo / self.A).exists())
        (self.repo / "build/start/x.zip").unlink()
        self.assertEqual(self.place(files), sorted([self.A, "build/" + self.PROJECT, "build/" + self.RECORD]))
        record = json.loads((self.repo / "build" / self.RECORD).read_text(encoding="utf-8"))
        self.assertEqual(record["GripV_a.3mf"]["stls"], {ci.rebuild.key(self.repo / self.A): "1"})

    def test_only_stls_or_only_3mfs_take_no_old_3mfs(self):
        self.start(parts=True, no_3mfs=True)
        self.assertFalse((self.repo / "build" / self.PROJECT).exists())
        self.start()
        self.assertFalse((self.repo / "build" / self.PROJECT).exists())

    def test_only_3mfs_is_partial_when_the_stls_may_be_old(self):
        self.assertFalse(self.start()["partial"])
        self.assertTrue(self.start(changed=["blender/Grip.blend"])["partial"])
        self.assertTrue(self.start(about={"from": 6, "partial": True, "new": []})["partial"])


class HashTest(unittest.TestCase):
    def test_a_3mf_is_hashed_by_what_is_in_it(self):
        def packed(data, how):
            out = io.BytesIO()
            with zipfile.ZipFile(out, "w", how) as z:
                z.writestr("a.model", data)
            return out.getvalue()
        one, other, changed = (packed(b"1" * 99, zipfile.ZIP_STORED), packed(b"1" * 99, zipfile.ZIP_DEFLATED), packed(b"2" * 99, zipfile.ZIP_STORED))
        self.assertNotEqual(one, other)
        same, again, new = (ci.content_hash("a.3mf", io.BytesIO(data)) for data in (one, other, changed))
        self.assertEqual(same, again)
        self.assertNotEqual(same, new)
        self.assertEqual(ci.content_hash("a.stl", io.BytesIO(one)), hashlib.sha256(one).hexdigest())


class NamesTest(unittest.TestCase):
    def test_what_a_build_can_be_asked_for_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "blender").mkdir()
            projects = [{"name": "GripV_parts.3mf", "use": True}, {"name": "GripV_old.3mf", "use": False}]
            (repo / "blender/GripV_preset_3mf.json").write_text(json.dumps({"orca3mf": {"projects": projects}}))
            ci.pipeline.save_state(repo, {"made": {"GripV": ["orca_slicer/GripV/parts/a.stl"], "3mfs": ["build/3mf_builds/x.3mf"]}})
            zips = [mock.Mock(id="GripV-standard"), mock.Mock(id="GripV-hollow")]
            with mock.patch.object(ci, "REPO", repo), \
                    mock.patch.multiple(ci.build_release, load_scenes=lambda _: [], releases=lambda _: zips):
                ci.write_names()
            self.assertEqual(json.loads((repo / ci.NAMES).read_text()), {
                "stls": ["GripV/parts/a.stl"], "3mfs": ["GripV_parts"], "zips": ["GripV-hollow", "GripV-standard"]})


class KeepTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.write("blender/Grip.blend", b"1")
        self.write("orca_slicer/GripV/same.stl", stl(holes(5)))
        self.write("orca_slicer/GripV/other.stl", stl(holes(5)))
        self.write("orca_slicer/GripV/old/moved.stl", stl(holes(5)))
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.commit()
        self.write(".git/info/exclude", b"ci/\n")
        build = {"same": stl(holes(5), shift=0.00003), "other": stl(holes(6)), "new": stl(holes(5))}
        for name, data in build.items():
            self.write("ci/7/orca_slicer/GripV/%s.stl" % name, data)
        self.write("ci/7/build.json", json.dumps({"commit": self.git("rev-parse", "HEAD").strip()}).encode())
        patch = mock.patch.object(ci, "REPO", self.repo)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name, data):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                               "commit.gpgsign=false", *args], capture_output=True, text=True, check=True).stdout

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-q", "-m", "x")

    def keep(self):
        with redirect_stdout(StringIO()):
            ci.keep(7)

    def test_only_changed_shapes_and_without_the_old_files(self):
        self.write("orca_slicer/GripV/by_hand.stl", b"not in git")
        self.keep()
        self.assertEqual(sorted(self.git("status", "--porcelain", "-uall").splitlines()),
                         [" D orca_slicer/GripV/old/moved.stl", " M orca_slicer/GripV/other.stl",
                          "?? orca_slicer/GripV/by_hand.stl", "?? orca_slicer/GripV/new.stl"])

    def test_a_partial_build(self):
        """Only the STLs it exported are kept, and none is deleted."""
        about = {"commit": self.git("rev-parse", "HEAD").strip(), "partial": True}
        for listed, status in (({"new": []}, ""), ({"new": [], "stls": ["orca_slicer/GripV/new.stl"]}, "?? orca_slicer/GripV/new.stl\n"),
                               ({"new": ["orca_slicer/GripV/other.stl"]}, " M orca_slicer/GripV/other.stl\n?? orca_slicer/GripV/new.stl\n")):
            self.write("ci/7/build.json", json.dumps({**about, **listed}).encode())
            self.keep()
            self.assertEqual(self.git("status", "--porcelain", "-uall"), status)

    def test_a_partial_build_of_another_blend(self):
        self.write("ci/7/build.json", json.dumps({"commit": self.git("rev-parse", "HEAD").strip(), "partial": True, "new": []}).encode())
        self.write("blender/Grip.blend", b"2")
        self.commit()
        with self.assertRaisesRegex(SystemExit, "another version of blender/Grip.blend"):
            self.keep()

    def test_another_blend(self):
        self.write("blender/Grip.blend", b"2")
        self.commit()
        with self.assertRaisesRegex(SystemExit, "another version of blender/Grip.blend"):
            self.keep()

    def test_uncommitted_stls_are_not_overwritten(self):
        self.write("orca_slicer/GripV/same.stl", b"by hand")
        with self.assertRaisesRegex(SystemExit, "aren't committed: orca_slicer/GripV/same.stl"):
            self.keep()
        self.assertEqual((self.repo / "orca_slicer/GripV/same.stl").read_bytes(), b"by hand")


if __name__ == "__main__":
    unittest.main()
