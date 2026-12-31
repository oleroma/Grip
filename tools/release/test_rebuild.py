"""Tests of rebuild.py's plain helpers (no Blender): python -m unittest test_rebuild"""
import contextlib
import io
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import rebuild


class Rebuild(unittest.TestCase):
    def test_matches(self):
        self.assertTrue(rebuild.matches(["case_top"], []))
        self.assertTrue(rebuild.matches(["Case_Top"], ["case"]))
        self.assertTrue(rebuild.matches(["L1", "bumper_L1"], ["bumper", "case"]))
        self.assertFalse(rebuild.matches(["button_A", ""], ["case"]))
        self.assertTrue(rebuild.matches(["cap"], ["=cap"]))
        self.assertTrue(rebuild.matches(["Cap", "cap_file"], ["=CAP"]))
        self.assertFalse(rebuild.matches(["abxy cap up"], ["=cap"]))

    def test_needs_build(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.stl"), os.path.join(d, "b.stl")
            for p, text in ((a, b"a"), (b, b"b")):
                with open(p, "wb") as f:
                    f.write(text)
            stls = {a: rebuild.file_hash(a), b: rebuild.file_hash(b)}
            old = {rebuild.key(p): h for p, h in stls.items()}
            rec = {"stls": old, "settings": "s"}
            self.assertEqual(rebuild.needs_build(stls, "s", rec, True), (False, "unchanged"))
            self.assertTrue(rebuild.needs_build(stls, "s", rec, False)[0])
            self.assertTrue(rebuild.needs_build(stls, "s", None, True)[0])
            self.assertTrue(rebuild.needs_build(stls, "changed in the Orca tab", rec, True)[0])
            self.assertTrue(rebuild.needs_build(stls, "s", old, True)[0])  # a record from before the settings
            self.assertEqual(rebuild.recorded_stls(old), old)
            with open(b, "wb") as f:
                f.write(b"B")
            stls[b] = rebuild.file_hash(b)
            self.assertEqual(rebuild.needs_build(stls, "s", rec, True), (True, "changed: b.stl"))
            del stls[b]
            self.assertTrue(rebuild.needs_build(stls, "s", rec, True)[0])

    def test_not_written(self):
        with tempfile.TemporaryDirectory() as d:
            kept, new, empty = (os.path.join(d, n) for n in ("kept.stl", "new.stl", "empty.stl"))
            with open(kept, "wb") as f:
                f.write(b"old")
            os.utime(kept, (1, 1))
            before = rebuild.file_times([kept, new, empty])
            with open(new, "wb") as f:
                f.write(b"new")
            self.assertEqual(rebuild.not_written(before), [empty, kept])
            with open(kept, "wb") as f:
                f.write(b"old")  # exported again, the same as before
            self.assertEqual(rebuild.not_written(before), [empty])

    def export(self, write, words=()):
        """export_stls of a scene with the parts a and b, with a stand-in for Combi Export that writes `write`."""
        with tempfile.TemporaryDirectory() as d:
            parts = [SimpleNamespace(name=n, export_name="", export=True) for n in "ab"]
            coll = SimpleNamespace(export=True, collection_name="parts", objects=parts)
            scene = SimpleNamespace(name="GripV", view_layers=[None],
                                    batch_stl_presets=[SimpleNamespace(name="Parts", collections=[coll])])

            def files(*_):
                return {os.path.join(d, p.name + ".stl") for p in parts if p.export}

            def export(preset_index):
                for path in files():
                    if os.path.basename(path)[0] in write:
                        with open(path, "wb") as f:
                            f.write(b"x")
                return {"FINISHED"}
            bpy = SimpleNamespace(data=SimpleNamespace(collections=["parts"]),
                                  context=SimpleNamespace(temp_override=lambda **_: contextlib.nullcontext()),
                                  ops=SimpleNamespace(export_scene=SimpleNamespace(batch_stl_multi=export)))
            with mock.patch.multiple(rebuild, preset_files=files, single_files=lambda *_: {}, REPO=d), \
                    contextlib.redirect_stdout(io.StringIO()):
                return rebuild.export_stls(bpy, scene, words)

    def test_a_part_that_is_not_exported_stops_the_build(self):
        self.assertEqual(self.export("ab"), 2)
        self.assertEqual(self.export("a", ["=a"]), 1)
        self.assertEqual(self.export("ab", ["middle"]), 0)
        with self.assertRaisesRegex(SystemExit, "b.stl"):
            self.export("a")

    def test_words_pick_parts_or_single_files(self):
        parts = [("case_top", ""), ("capacitive", "")]
        self.assertEqual(rebuild.split_words(["=capacitive", "cap_plate"], "GripV", parts), (["=capacitive"], ["cap_plate"]))
        top, plate = (SimpleNamespace(name=n, export_name="") for n in ("case_top", "capacitive"))
        targets = SimpleNamespace(
            iter_export_objects=lambda *_: [], group_by_signature=lambda _: {"": ("ovrs", [(None, top, None), (None, plate, None)])},
            export_file_parts=lambda _p, _c, obj, _o, tag, _paths: ([obj.name], "%s_%s.stl" % (obj.name, tag)),
            tree_path=lambda _root, _base, folders, name: ["//", *folders, name])
        modules = {"combi_export.targets": targets,
                   "combi_export.common": SimpleNamespace(root_dir=lambda _: "r", blend_dir=lambda: "b"),
                   "combi_export.naming": SimpleNamespace(export_dir=lambda root, folders, _b: os.path.join(root, *folders)),
                   "combi_export.engine": SimpleNamespace(generate_named_combinations=lambda _: [
                       (None, tag, None) for tag in ("cap_plate", "cap_knob")])}
        with mock.patch.object(rebuild, "addon_module", modules.get):
            top_file = {os.path.join("r", "case_top", "case_top_cap_plate.stl"): ["//", "case_top", "case_top_cap_plate.stl"]}
            self.assertEqual(rebuild.single_files(None, None, ["=capacitive"], ["cap_plate"]), top_file)
            self.assertEqual(len(rebuild.single_files(None, None, [], ["cap_plate"])), 2)
            self.assertEqual(len(rebuild.single_files(None, None, [], ["=case_top"])), 2)   # its folder
            self.assertEqual(rebuild.single_files(None, None, ["case_top"], []), {})

    def picked(self, *words):
        """The STLs the words pick, of two controllers with a part L1 each, and two STLs of GripD with the same name."""
        files = {"GripV": {"L1": ["GripV/parts/L1_PD.stl", "GripV/parts/L1_PT.stl"], "case": ["GripV/case/top.stl"]},
                 "GripD": {"L1": ["GripD/parts/L1_PD.stl"], "L4": ["GripD/triggers/default/long/L4.stl", "GripD/triggers/default/short/L4.stl"]}}
        scenes = [SimpleNamespace(name=name, batch_stl_presets=[name]) for name in files]

        def tree_files(_scene, preset):
            return [(os.path.join(rebuild.REPO, "orca_slicer", *rel.split("/")), None, [part, ""], [rel.split("/")[-1][:-4], *rel.split("/")[1:-1]])
                    for part, rels in files[preset].items() for rel in rels]
        with mock.patch.multiple(rebuild, tree_files=tree_files, ticked_parts=lambda scene: [(part, "") for part in files[scene.name]]):
            rebuild.check_words(scenes, words)
            out = []
            for scene in scenes:
                split = rebuild.split_words(words, scene.name, rebuild.ticked_parts(scene))
                out += [rebuild.below_stls(path, rebuild.REPO) for path, _, part, names in tree_files(scene, scene.name)
                        if rebuild.picks(path, part, names, *split)]
        return out

    def test_names_of_one_controller_and_paths(self):
        self.assertEqual(self.picked("L1"), ["gripv/parts/l1_pd.stl", "gripv/parts/l1_pt.stl", "gripd/parts/l1_pd.stl"])
        self.assertEqual(self.picked("GripV/=L1"), ["gripv/parts/l1_pd.stl", "gripv/parts/l1_pt.stl"])
        self.assertEqual(self.picked("gripd/l1_pd"), ["gripd/parts/l1_pd.stl"])
        self.assertEqual(self.picked("GripD/triggers/default/long/L4.stl"), ["gripd/triggers/default/long/l4.stl"])   # not the rest of its part
        self.assertEqual(self.picked("orca_slicer/GripV/parts/L1_PT.stl", "GripD/triggers/"),
                         ["gripv/parts/l1_pt.stl", "gripd/triggers/default/long/l4.stl", "gripd/triggers/default/short/l4.stl"])

    def test_names_as_the_build_form_gives_them(self):
        self.assertEqual(self.picked("=GripV/parts/L1_PT.stl", "GripD/triggers/default/short/"), ["gripv/parts/l1_pt.stl", "gripd/triggers/default/short/l4.stl"])
        for name in ("GripV_case", "GripV-hollow"):   # a 3MF and a zip
            names = rebuild.own_names("GripV", name)
            for word in ("=" + name, "GripV/", "=GripV/" + name, name[:-1]):
                self.assertTrue(rebuild.matches(names, [word]), word)
            for word in ("=" + name[:-1], "GripX/"):
                self.assertFalse(rebuild.matches(names, [word]), word)

    def test_a_word_that_picks_nothing_stops_the_build(self):
        for word in ("GripV/L2", "GripX/L1", "GripV/parts/L3.stl", "GripV/part/", "L1_PD.stl", "GripV/parts/L1", "middle"):
            with self.assertRaisesRegex(SystemExit, "matches: %s$" % word):
                self.picked("L1", word)

    def test_an_old_3mf_does_not_count_as_built(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "P.3mf")
            with open(out, "wb") as f:
                f.write(b"old")
            project = SimpleNamespace(name="P", use=True, plates=[])
            scene = SimpleNamespace(name="GripV", view_layers=[None], orca_reload=SimpleNamespace(projects=[project]))
            props = SimpleNamespace(builds_root=lambda _: d, builds_dir=lambda *_: d, build_path=None,
                                    project_path=lambda *_: out)
            bpy = SimpleNamespace(data=SimpleNamespace(texts={}),
                                  context=SimpleNamespace(temp_override=lambda **_: contextlib.nullcontext()),
                                  ops=SimpleNamespace(orca_reload=SimpleNamespace(build=lambda index: {"FINISHED"})))
            with mock.patch.multiple(rebuild, addon_module=lambda _: props, settings_hash=lambda *_: "s"), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rebuild.build_3mfs(bpy, scene), ([], ["P"]))
            self.assertFalse(os.path.exists(out))

    def test_tab_values(self):
        data = {"name": "P", "plate_index": 1, "plates": [{"gap": 2, "mark": "ERROR", "mark_note": "x"}]}
        self.assertEqual(rebuild.tab_values(data), {"name": "P", "plates": [{"gap": 2}]})

    def test_record_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "x", rebuild.RECORD)
            self.assertEqual(rebuild.load_record(path), {})
            rebuild.save_record(path, {"P": {"k": "h"}})
            self.assertEqual(rebuild.load_record(path), {"P": {"k": "h"}})


if __name__ == "__main__":
    unittest.main()
