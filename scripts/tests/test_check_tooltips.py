"""Tests of check_tooltips.py's reading of tracking.json (no Blender):

    python scripts/tests/test_check_tooltips.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import check_tooltips  # noqa: E402


class ReadTracking(unittest.TestCase):
    def test_only_node_groups_can_have_tooltips(self):
        data = {"all_node_trees": {"GripV R2 parameters": [], "tolerance set": []}, "tracked_inputs": {"GripV layer controls": {
            "GripV pin parameters": {"inputs": {"part index": 0}},  # no nodes in it are tracked
            "GripV R2 parameters": {"nodes": {
                "Group Output": {"properties": {"is_active_output": True}},
                "GripV R2 parameters": {"inputs": {"trigger length": 20}, "properties": {"define_signature": False}},
                "tolerance set.001 (button tolerance)": {"inputs": {"tight": 0.1}}}}}}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "tracking.json")
            path.write_text(json.dumps(data), encoding="utf-8")
            tracked, _linked, unknown = check_tooltips.read_tracking(path)
        self.assertEqual({group: list(inputs) for group, inputs in tracked.items()},
                         {"GripV pin parameters": ["part index"], "tolerance set": ["tight"]})
        self.assertEqual(unknown, [])


if __name__ == "__main__":
    unittest.main()
