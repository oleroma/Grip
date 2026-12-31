import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import build_release as br
import ci_build as ci
import release_zips as rz
from test_build_release import write_config
from test_ci_build import box, holes, stl

PAGE = "GripV-standard-v0.1.0.zip"
HASHES = "gripv-v0.1.0-file-hashes.txt"


def project(tris, shift=0.0, support="", place="1 0 0"):
    """A 3MF of one part. support: the paint on its first triangle."""
    points = [[v + shift for v in point] for t in tris for point in t]
    model = "<mesh>%s%s</mesh>" % (
        "".join('<vertex x="%r" y="%r" z="%r"/>' % tuple(p) for p in points),
        "".join('<triangle v1="%d" v2="%d" v3="%d"%s/>' % (i, i + 1, i + 2, support if not i else "") for i in range(0, len(points), 3)))
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("3D/Objects/a.model", model)
        z.writestr("3D/3dmodel.model", '<item transform="%s"/>' % place)
    return data.getvalue()


class SameProjectTest(unittest.TestCase):
    def test_another_export_of_the_part(self):
        self.assertTrue(rz.same_project(project(holes(5)), project(holes(5), shift=0.00003)))

    def test_what_changes_a_project(self):
        old = project(holes(5), support=' paint_supports="4"')
        self.assertFalse(rz.same_project(old, project(holes(5.2), support=' paint_supports="4"')))
        self.assertFalse(rz.same_project(old, project(holes(5))))
        self.assertFalse(rz.same_project(old, project(holes(5), support=' paint_supports="4"', place="2 0 0")))


class ReleaseTest(unittest.TestCase):
    """GripV with a standard and a hollow case; the page has both zips of build 7."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        (self.repo / "orca_slicer/GripV").mkdir(parents=True)
        write_config(str(self.repo), {"body": ["standard", "hollow"]})
        (self.repo / "LICENSE").write_text("licence")
        self.part("case/top_standard.stl", stl(holes(5)))
        self.part("case/top_hollow.stl", stl(holes(5)))
        self.part("parts/button.stl", stl(box(0, 0, 0, 2, 3, 4)))
        path = self.repo / br.PROJECTS / "GripV_case.3mf"
        path.parent.mkdir(parents=True)
        path.write_bytes(project(holes(5)))
        self.releases, self.partial, self.calls, self.files = [], False, [], {}
        for target, name, value in (
                (ci, "releases", lambda: self.releases), (ci, "is_ancestor", lambda commit: True),
                (ci, "git", lambda *_: mock.Mock(stdout="abc\n")), (ci, "download", self.download),
                (ci, "place", lambda number, whole: (number, "abc", self.partial)), (rz, "REPO", self.repo),
                (rz, "gh", lambda *args: self.calls.append(args)), (br, "source_label", lambda _: "commit `%d`" % len(self.calls)),
                (br, "remote_tags", lambda *_: {r["tag_name"] for r in self.releases}), (br, "old_projects", lambda _: [])):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.release("build/7", True, [])
        self.make()
        self.release("gripv-v0.1.0", False, sorted((self.repo / rz.OUT / "GripV").glob("*-v0.1.0.zip")))

    def part(self, name, data):
        path = self.repo / "orca_slicer/GripV" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def release(self, tag, draft, paths):
        """Puts files on a GitHub release."""
        self.releases = [r for r in self.releases if r["tag_name"] != tag]
        self.files.update({(tag, p.name): p.read_bytes() for p in paths})
        self.releases.append({"tag_name": tag, "draft": draft, "target_commitish": "abc", "assets": [
            {"name": p.name, "tag": tag, "digest": "sha256:" + br.sha256_file(str(p))} for p in paths]})

    def download(self, asset, folder):
        (folder / asset["name"]).write_bytes(self.files[asset["tag"], asset["name"]])

    def make(self, *words, version="current"):
        with redirect_stdout(io.StringIO()):
            rz.make(7, words, version, False, True)
        self.release("build/7", True, [Path(p) for p in self.calls.pop()[6:]])
        zips = json.loads((self.repo / rz.OUT / rz.LIST).read_text())["releases"]
        return {name: about["state"] for r in zips.values() for name, about in r["zips"].items()}

    def publish(self):
        """The files that go to the release page."""
        with mock.patch.object(br.put_on_page, "__defaults__", (True, False, self.run_gh, lambda *_: None, ())), redirect_stdout(io.StringIO()):
            rz.publish(7)
        return [Path(arg).name for call in self.calls if call[2] in ("upload", "create") for arg in call if arg.endswith((".zip", ".txt"))]

    def run_gh(self, cmd, **_):
        self.calls.append(tuple(cmd))
        return mock.Mock(stdout=json.dumps({"isPrerelease": True, "assets": [
            {"name": a["name"]} for r in self.releases if r["tag_name"] == "gripv-v0.1.0" for a in r["assets"]]}))

    def test_another_export_of_the_same_shapes_changes_no_zip(self):
        self.part("case/top_hollow.stl", stl(holes(5), shift=0.00003))
        self.assertEqual(set(self.make().values()), {rz.SAME})
        self.assertEqual(self.publish(), [])

    def test_only_the_zip_with_a_changed_part_is_made_and_published(self):
        self.part("case/top_hollow.stl", stl(holes(6)))
        self.assertEqual(self.make(), {PAGE: rz.SAME, "GripV-hollow-v0.1.0.zip": rz.CHANGED})
        self.assertEqual([a["name"] for a in self.releases[-1]["assets"]], [rz.LIST, rz.CHANGES, HASHES, "GripV-hollow-v0.1.0.zip"])
        self.assertEqual(json.loads((self.repo / rz.OUT / rz.CHANGES).read_text()), {
            "title": "What a release changes", "note": "1 of 2 zips to publish.", "items": [
                {"name": "GripV-standard-v0.1.0", "state": "same", "note": ""},
                {"name": "GripV-hollow-v0.1.0", "state": "changed", "note": "case/top_hollow.stl"}]})
        self.assertEqual(self.publish(), ["GripV-hollow-v0.1.0.zip", HASHES, "gripv-v0.1.0-SHA256SUMS.txt"])
        sums = (self.repo / rz.OUT / "GripV/gripv-v0.1.0-SHA256SUMS.txt").read_text()
        self.assertIn(PAGE, sums)   # it stays on the page
        self.assertFalse([call for call in self.calls if call[2] == "delete-asset" and call[4].endswith(".zip")])

    def put_hashes_on_page(self):
        """The page gets the hashes that make wrote for the zips on it."""
        self.make()
        folder = self.repo / rz.OUT / "GripV"
        self.release("gripv-v0.1.0", False, [folder / HASHES, *sorted(folder.glob("*-v0.1.0.zip"))])

    def test_with_hashes_on_the_page_no_zip_is_downloaded(self):
        self.part("case/top_hollow.stl", stl(holes(5), shift=0.00003))   # the same shape: the zip on the page stays
        self.put_hashes_on_page()
        (self.repo / rz.PUBLISHED / PAGE).unlink()
        del self.files["gripv-v0.1.0", PAGE]
        self.part("case/top_hollow.stl", stl(holes(5)))
        self.part("case/new_hollow.stl", stl(holes(6)))
        self.assertEqual(self.make("hollow"), {"GripV-hollow-v0.1.0.zip": rz.CHANGED})
        zips = json.loads((self.repo / rz.OUT / rz.LIST).read_text())["releases"]["gripv-v0.1.0"]["zips"]
        self.assertEqual(zips["GripV-hollow-v0.1.0.zip"]["changes"], ["new: case/new_hollow.stl", br.MARKER])
        hashes = (self.repo / rz.OUT / "GripV" / HASHES).read_text()
        self.assertIn("  GripV-standard-v0.1.0/case/top_standard.stl\n", hashes)   # a zip that wasn't asked for keeps its lines
        self.assertIn("  GripV-hollow-v0.1.0/case/new_hollow.stl\n", hashes)
        self.assertEqual(self.make("standard"), {PAGE: rz.SAME})

    def test_hashes_of_a_zip_that_was_replaced_since_do_not_count(self):
        self.put_hashes_on_page()
        path = self.repo / rz.OUT / "GripV" / HASHES
        text = path.read_text()
        page = {a["name"]: a for r in self.releases if not r["draft"] for a in r["assets"]}
        self.assertEqual(set(rz.published_hashes(text, page)), {PAGE, "GripV-hollow-v0.1.0.zip"})
        page[PAGE]["digest"] = "sha256:other"
        self.assertEqual(set(rz.published_hashes(text, page)), {"GripV-hollow-v0.1.0.zip"})

    def test_words_pick_zips(self):
        self.part("parts/button.stl", stl(box(0, 0, 0, 2, 3, 5)))
        self.assertEqual(self.make("standard"), {PAGE: rz.CHANGED})
        self.assertEqual(self.make("=GripV-standard"), {PAGE: rz.CHANGED})
        self.assertEqual(len(self.make("GripV/")), 2)
        with self.assertRaisesRegex(SystemExit, "No zip has this"):
            self.make("nothing")

    def test_a_new_version_has_every_zip(self):
        self.assertEqual(set(self.make(version="patch").values()), {rz.NEW})
        with self.assertRaisesRegex(SystemExit, "needs every zip"):
            self.make("standard", version="patch")

    def test_a_page_that_changed_since_is_left_alone(self):
        self.part("case/top_hollow.stl", stl(holes(6)))
        self.make()
        self.release("gripv-v0.1.0", False, [])
        with self.assertRaisesRegex(SystemExit, "changed since"):
            self.publish()
        self.assertEqual(self.calls, [])

    def test_a_draft_without_zips(self):
        self.release("build/7", True, [])
        with self.assertRaisesRegex(SystemExit, "run its zips step first"):
            self.publish()


if __name__ == "__main__":
    unittest.main()
