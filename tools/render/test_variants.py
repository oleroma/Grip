"""Checks that every setting variants/*.json overrides exists in Grip.blend, read from blender/tracking.json (no
Blender): a wrong path stops every render of that controller.

    python -m unittest discover tools/render
"""
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def tracked_paths(tracking):
    """Every tracked input as "node group / node / input", for the parts of all layers and for `global`."""
    paths = set()
    for presets in tracking["tracked_inputs"].values():
        for group, entry in presets.items():
            for node, values in entry.get("nodes", {}).items():
                names = {node.split(" (")[0], node.split(" (")[-1].rstrip(")")}
                for name in names:
                    paths |= {"%s / %s / %s" % (group.split(" (")[0], name, i) for i in values.get("inputs", {})}
    return paths


class VariantPaths(unittest.TestCase):
    def test_overrides_exist(self):
        tracking = json.loads((REPO / "blender/tracking.json").read_text(encoding="utf-8"))
        tracked = tracked_paths(tracking)
        for file in sorted((REPO / "variants").glob("*.json")):
            data = json.loads(file.read_text(encoding="utf-8"))
            words = [data["base"]] + [word for group in data["variants"].values() for word in group.values()]
            for path in [path for word in words for path in word]:
                with self.subTest(file=file.name, path=path):
                    if path.count(" / ") == 2:
                        self.assertIn(path, tracked)
                    elif not path.startswith("show / "):   # two parts: the output of a value node
                        group, node = path.split(" / ")
                        links = tracking["all_node_trees"].get(group, [])
                        self.assertTrue(any("[%s (" % node in link and "] Value ->" in link for link in links), path)


if __name__ == "__main__":
    unittest.main()
