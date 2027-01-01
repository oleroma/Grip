"""Checks how the clips mark crisp edges on the parts they copy out of Grip.blend. Needs Blender's Python (bpy).

    python -m unittest discover tools/render
"""
import math
import sys
import unittest
from pathlib import Path

try:
    import bpy
except ImportError:
    bpy = None


@unittest.skipUnless(bpy, "needs bpy")
class CrispEdges(unittest.TestCase):
    def folded(self, degrees):
        """A level square and one that bends down from it, with stored normals that shade both as one."""
        y, z = math.cos(math.radians(degrees)), -math.sin(math.radians(degrees))
        me = bpy.data.meshes.new("folded")
        me.from_pydata([(0, -1, 0), (1, -1, 0), (1, 0, 0), (0, 0, 0), (1, y, z), (0, y, z)], [], [(0, 1, 2, 3), (3, 2, 4, 5)])
        me.normals_split_custom_set_from_vertices([(0, 0, 1)] * 6)
        return me

    def crisp(self, me):
        return next(e.use_edge_sharp for e in me.edges if set(e.vertices) == {2, 3})

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).parent))
        self.addCleanup(sys.path.pop, 0)

    def test_stored_normals_do_not_smooth_an_edge(self):
        import grip_expansion_animation as expansion
        me = self.folded(30)
        expansion.tag(me, 0, (0, 0, 1))
        self.assertTrue(self.crisp(me))
        self.assertFalse(me.has_custom_normals)

    def test_top_face_has_a_crisp_edge_at_small_angles(self):
        import grip_expansion_animation as expansion
        import grip_showcase_models as models
        me = self.folded(18)
        expansion.tag(me, 0, (0, 0, 1))
        self.assertFalse(self.crisp(me))
        models.sharpen_top(me)
        self.assertTrue(self.crisp(me))


if __name__ == "__main__":
    unittest.main()
