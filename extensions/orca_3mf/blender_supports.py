"""Support marks from Blender objects, in world space (the STL files' coordinates).

The marks are the face attribute "orca_support" of a mesh: 0 nothing, 1 support, 2 support blocker. The tab's Support,
Blocker and Clear buttons write it in Edit Mode; Geometry Nodes can write it too (Store Named Attribute, on faces).
It is read from the evaluated mesh, after the modifiers, which is what Combi Export writes to the STL.

The marks come from the object a part is exported from, and from a helper: a mesh lying on the part's surface, picked
in the part's Support field. A helper without any marks is support all over.
"""
import bmesh
import bpy  # noqa: F401  (the add-on runs in Blender)
import numpy as np

from .blender_seams import made_visible
from .supports import Faces

FACE_ATTRIBUTE = "orca_support"
VALUE_TYPES = {'INT', 'INT8', 'BOOLEAN', 'FLOAT'}


def _attribute_problem(attribute):
    if attribute.domain != 'FACE':
        return "has the attribute %s, but not on faces" % FACE_ATTRIBUTE
    if attribute.data_type not in VALUE_TYPES:
        return "has the attribute %s, but it does not hold numbers" % FACE_ATTRIBUTE
    return None


def _states(attribute):
    """The marks of an attribute's faces: 0, 1 or 2 each."""
    kind = {'FLOAT': np.float32, 'BOOLEAN': bool}.get(attribute.data_type, np.int32)
    values = np.zeros(len(attribute.data), dtype=kind)
    attribute.data.foreach_get("value", values)
    values = np.rint(values.astype(np.float64))
    return np.where((values == 1) | (values == 2), values, 0).astype(np.int8)


def _read(items, name, width, kind):
    """A property of every item of a mesh collection, as rows."""
    values = np.empty(len(items) * width, dtype=kind)
    items.foreach_get(name, values)
    return values.reshape(-1, width)


def support_faces(obj, context, helper=False):
    """(supports.Faces, None) of an object, or (None, problem text). No faces: nothing marked.
    helper: without marks, every face is support."""
    if obj.type not in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}:
        return None, None
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    with made_visible(obj, context.view_layer):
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
            states = _states(attribute) if attribute is not None else np.zeros(0, dtype=np.int8)
            if not states.any():
                if not helper:
                    return None, None
                if mesh is None or not len(mesh.polygons):
                    return None, "has no faces"
                states = np.ones(len(mesh.polygons), dtype=np.int8)
            mw = np.array(ob.matrix_world, dtype=np.float64)
            points = _read(mesh.vertices, "co", 3, np.float32) @ mw[:3, :3].T + mw[:3, 3]
            mesh.calc_loop_triangles()
            triangles = _read(mesh.loop_triangles, "vertices", 3, np.int32)
            if np.linalg.det(mw[:3, :3]) < 0.0:
                triangles = triangles[:, ::-1]  # a mirrored object turns its faces inside out: turn them back
            owners = _read(mesh.loop_triangles, "polygon_index", 1, np.int32).reshape(-1)
            return Faces(points, triangles, owners, states), None
        finally:
            ob.to_mesh_clear()


def markable():
    """The objects whose marks may come from somewhere: the names (name_full) of those that use, directly or through
    other objects, collections and node groups, a mesh with the attribute or a node or modifier that names it. All
    others have no marks in any version, so nobody has to look."""
    for obj in bpy.data.objects:
        if obj.type == 'MESH' and obj.mode == 'EDIT':
            obj.update_from_editmode()
    found = [m for m in bpy.data.meshes if FACE_ATTRIBUTE in m.attributes]
    found += [tree for tree in bpy.data.node_groups if _names_attribute(tree)]
    found += [obj for obj in bpy.data.objects if any(
        FACE_ATTRIBUTE in value for m in obj.modifiers if m.type == 'NODES' for value in _strings(m))]
    users = bpy.data.user_map()
    seen = set(found)
    while found:
        for user in users.get(found.pop(), ()):
            if user not in seen and not isinstance(user, (bpy.types.Scene, bpy.types.WindowManager)):
                seen.add(user)
                found.append(user)
    return {i.name_full for i in seen if isinstance(i, bpy.types.Object)}


def _strings(modifier):
    """The texts a Geometry Nodes modifier gives its node group."""
    tree = modifier.node_group
    for item in tree.interface.items_tree if tree is not None else ():
        if item.item_type == 'SOCKET' and item.in_out == 'INPUT' and item.socket_type == 'NodeSocketString':
            socket = getattr(modifier.properties.inputs, item.identifier, None)
            yield getattr(socket, "value", "")


def _names_attribute(tree):
    texts = [getattr(node, "string", "") for node in tree.nodes]
    texts += [s.default_value for node in tree.nodes for s in node.inputs if s.type == 'STRING']
    texts += [getattr(item, "default_value", "") for item in tree.interface.items_tree]
    return any(isinstance(text, str) and FACE_ATTRIBUTE in text for text in texts)


def _any_marked(mesh):
    attribute = mesh.attributes[FACE_ATTRIBUTE]
    return attribute.data_type in VALUE_TYPES and bool(_states(attribute).any())


def edit_layer(obj, create=False):
    """(BMesh, its layer of marks or None, problem text or None) of an object in Edit Mode."""
    bm = bmesh.from_edit_mesh(obj.data)
    layer = bm.faces.layers.int.get(FACE_ATTRIBUTE)
    if layer is None and FACE_ATTRIBUTE in obj.data.attributes:
        return bm, None, "%s already has another attribute called %s" % (obj.name, FACE_ATTRIBUTE)
    if layer is None and create:
        layer = bm.faces.layers.int.new(FACE_ATTRIBUTE)
    return bm, layer, None
