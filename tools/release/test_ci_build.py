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


class ShapeTest(unittest.TestCase):
    def test_measures(self):
        low_high, volume, area = ci.measures(stl(box(0, 0, 0, 2, 3, 4)))
        self.assertEqual(low_high, [0, 0, 0, 2, 3, 4])
        self.assertAlmostEqual(volume, 24)
        self.assertAlmostEqual(area, 52)

    def test_rounding_and_order_are_the_same_shape(self):
        part = holes(5)
        self.assertTrue(ci.same_shape(stl(part), stl(part[::-1], shift=0.00003)))

    def test_another_size_is_not(self):
        self.assertFalse(ci.same_shape(stl(box(0, 0, 0, 2, 3, 4)), stl(box(0, 0, 0, 2, 3, 4.1))))

    def test_moved_holes_are_not(self):   # same box, volume and area
        self.assertFalse(ci.same_shape(stl(holes(5)), stl(holes(5.2))))


class GetTest(unittest.TestCase):
    def test_place(self):
        self.assertEqual(ci.place("GripV-cap_knob-dev.zip", "GripV-cap_knob-dev/case/top.stl"), Path("orca_slicer/GripV/case/top.stl"))
        self.assertEqual(ci.place("GripV-cap_knob-dev.zip", "GripV-cap_knob-dev/tolerance_grids/GripV_a_tol.3mf"),
                         Path("3mf_builds/GripV/GripV_a_tol.3mf"))
        self.assertEqual(ci.place("grip-parts-0.1.5.zip", "orca_slicer/GripX/L1.stl"), Path("orca_slicer/GripX/L1.stl"))
        self.assertIsNone(ci.place("GripV-cap_knob-dev.zip", "GripV-cap_knob-dev/LICENSE"))
        self.assertIsNone(ci.place("GripV-cap_knob-dev.zip", "GripV-cap_knob-dev/../../x.stl"))

    def test_each_file_is_unpacked_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = set()
            for variant, data in (("a", "first"), ("b", "second")):
                path = Path(tmp, "GripV-%s-dev.zip" % variant)
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("GripV-%s-dev/case/top.stl" % variant, data)
                    z.writestr("GripV-%s-dev/%s.3mf" % (variant, variant), data)
                ci.unpack(path, Path(tmp, "out"), seen)
            files = {p.relative_to(Path(tmp, "out")).as_posix(): p.read_text() for p in Path(tmp, "out").rglob("*.*")}
        self.assertEqual(files, {"orca_slicer/GripV/case/top.stl": "first", "3mf_builds/GripV/a.3mf": "first",
                                 "3mf_builds/GripV/b.3mf": "second"})


class KeepTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.write("blender/Grip.blend", b"1")
        self.write("orca_slicer/GripV/same.stl", stl(holes(5)))
        self.write("orca_slicer/GripV/other.stl", stl(holes(5)))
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

    def test_only_changed_shapes(self):
        self.keep()
        self.assertEqual(sorted(self.git("status", "--porcelain", "-uall").splitlines()),
                         [" M orca_slicer/GripV/other.stl", "?? orca_slicer/GripV/new.stl"])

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
