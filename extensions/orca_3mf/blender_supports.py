"""Support marks from Blender objects, in world space (the STL files' coordinates).

The marks are the face attribute "orca_support" of a mesh: 0 nothing, 1 support, 2 support blocker. The tab's Support,
Blocker and Clear buttons write it in Edit Mode; Geometry Nodes can write it too (Store Named Attribute, on faces).
It is read from the evaluated mesh, after the modifiers, which is what Combi Export writes to the STL.

The marks come from the object a part is exported from, and from a helper: a mesh lying on the part's surface, picked
in the part's Support field. A helper without any marks is support all over.
"""
import bmesh
import bpy  # noqa: F401  (the add-on runs in Blender)

from .blender_seams import eye_unhidden

FACE_ATTRIBUTE = "orca_support"
VALUE_TYPES = {'INT', 'INT8', 'BOOLEAN', 'FLOAT'}


def _attribute_problem(attribute):
    if attribute.domain != 'FACE':
        return "has the attribute %s, but not on faces" % FACE_ATTRIBUTE
    if attribute.data_type not in VALUE_TYPES:
        return "has the attribute %s, but it does not hold numbers" % FACE_ATTRIBUTE
    return None


def _state(value):
    value = int(round(value))
    return value if value in (1, 2) else 0


def support_faces(obj, context, helper=False):
    """(faces for supports.SupportPainter, None) of an object, or (None, problem text). No faces: nothing marked.
    helper: without marks, every face is support."""
    if obj.type not in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}:
        return None, None
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    with eye_unhidden(obj, context.view_layer):
        ob = obj.evaluated_get(context.evaluated_depsgraph_get())
        mesh = ob.to_mesh()
        try:
            attribute = mesh.attributes.get(FACE_ATTRIBUTE) if mesh is not None else None
            if attribute is None:
                if obj.type == 'MESH' and FACE_ATTRIBUTE in obj.data.attributes and _any_marked(obj.data):
                    return None, "loses its support marks in its modifiers"
                if not helper:
                    return None, None
            problem = _attribute_problem(attribute) if attribute is not None else None
            if problem:
                return None, problem
            states = [_state(item.value) for item in attribute.data] if attribute is not None else []
            if not any(states):
                if not helper:
                    return None, None
                if mesh is None or not len(mesh.polygons):
                    return None, "has no faces"
                states = [1] * len(mesh.polygons)
            mw = ob.matrix_world
            co = [tuple(mw @ v.co) for v in mesh.vertices]
            # A mirrored object (negative scale) turns its faces inside out: turn them back
            order = (0, 2, 1) if mw.is_negative else (0, 1, 2)
            tris = [[] for _ in states]
            mesh.calc_loop_triangles()
            for tri in mesh.loop_triangles:
                tris[tri.polygon_index].append(tuple(co[tri.vertices[k]] for k in order))
            return [([co[v] for v in p.vertices], tris[p.index], states[p.index]) for p in mesh.polygons], None
        finally:
            ob.to_mesh_clear()


def _any_marked(mesh):
    attribute = mesh.attributes[FACE_ATTRIBUTE]
    return attribute.data_type in VALUE_TYPES and any(_state(item.value) for item in attribute.data)


def edit_layer(obj, create=False):
    """(BMesh, its layer of marks or None, problem text or None) of an object in Edit Mode."""
    bm = bmesh.from_edit_mesh(obj.data)
    layer = bm.faces.layers.int.get(FACE_ATTRIBUTE)
    if layer is None and FACE_ATTRIBUTE in obj.data.attributes:
        return bm, None, "%s already has another attribute called %s" % (obj.name, FACE_ATTRIBUTE)
    if layer is None and create:
        layer = bm.faces.layers.int.new(FACE_ATTRIBUTE)
    return bm, layer, None
