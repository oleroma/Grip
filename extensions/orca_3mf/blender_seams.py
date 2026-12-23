"""Seam lines from Blender objects, in world space (the STL files' coordinates).

A part's seam is a curve or mesh object picked in the part's Seam field:
- curve: its splines (Bezier and NURBS as the smooth curve at the spline's resolution; poly by its points).
  Modifiers are ignored.
- mesh: the evaluated mesh, so Geometry Nodes output works. A mesh with faces gives the edges marked as seam
  (Edge > Mark Seam) or the edges of a boolean edge attribute named "orca_seam"; a mesh of only edges gives all.
"""
import contextlib

import bpy
from mathutils.geometry import interpolate_bezier

from .seams import SeamLine

EDGE_ATTRIBUTE = "orca_seam"


def nurbs_points(spline):
    """Local-space points along a NURBS spline, evaluated by Blender at the spline's resolution.

    The spline is copied alone into a temporary curve without bevel or extrusion, so its mesh is the bare line.
    """
    curve = bpy.data.curves.new("orca_seam_nurbs", 'CURVE')
    obj = None
    try:
        curve.dimensions = '3D'
        copy = curve.splines.new('NURBS')
        copy.points.add(len(spline.points) - 1)
        for a, b in zip(copy.points, spline.points):
            a.co = b.co
        for attr in ("order_u", "resolution_u", "use_endpoint_u", "use_bezier_u", "use_cyclic_u"):
            setattr(copy, attr, getattr(spline, attr))
        obj = bpy.data.objects.new("orca_seam_nurbs", curve)
        mesh = obj.to_mesh()
        try:
            return [v.co.copy() for v in mesh.vertices]
        finally:
            obj.to_mesh_clear()
    finally:
        if obj is not None:
            bpy.data.objects.remove(obj)
        bpy.data.curves.remove(curve)


def curve_polylines(obj):
    """World-space point lists of the object's splines."""
    mw = obj.matrix_world
    result = []
    for spline in obj.data.splines:
        if spline.type == 'BEZIER':
            pts = spline.bezier_points
            n = len(pts)
            if n < 2:
                continue
            res = max(spline.resolution_u, 1) + 1
            line = []
            for i in range(n if spline.use_cyclic_u else n - 1):
                a, b = pts[i], pts[(i + 1) % n]
                seg = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, res)
                line += seg if not line else seg[1:]
            result.append([mw @ p for p in line])
        elif spline.type == 'NURBS':
            line = nurbs_points(spline)
            if spline.use_cyclic_u and len(line) > 2:
                line.append(line[0])
            if len(line) > 1:
                result.append([mw @ p for p in line])
        else:
            line = [mw @ p.co.xyz for p in spline.points]
            if spline.use_cyclic_u and len(line) > 2:
                line.append(line[0])
            if len(line) > 1:
                result.append(line)
    return result


@contextlib.contextmanager
def made_visible(obj, view_layer):
    """Temporarily shows an object that is hidden with the eye icon, disabled in viewports, or in an excluded,
    disabled or no collection of the scene: Blender does not evaluate it (its modifiers) otherwise."""
    in_layer = view_layer.objects.get(obj.name) == obj
    if in_layer and obj.visible_get(view_layer=view_layer):
        yield
        return
    hidden = in_layer and obj.hide_get(view_layer=view_layer)
    disabled = obj.hide_viewport
    shelf = bpy.data.collections.new("orca_shown")
    try:
        shelf.objects.link(obj)
        view_layer.id_data.collection.children.link(shelf)
        if disabled:
            obj.hide_viewport = False
        view_layer.update()
        if hidden:
            obj.hide_set(False, view_layer=view_layer)
            view_layer.update()
        yield
    finally:
        if hidden:
            obj.hide_set(True, view_layer=view_layer)
        if disabled:
            obj.hide_viewport = True
        bpy.data.collections.remove(shelf)
        view_layer.update()


def mesh_segments(obj, context):
    """World-space segments of a seam mesh object, and a problem text or None."""
    with made_visible(obj, context.view_layer):
        depsgraph = context.evaluated_depsgraph_get()
        ob = obj.evaluated_get(depsgraph)
        mesh = ob.to_mesh()
        try:
            mw = ob.matrix_world
            co = [mw @ v.co for v in mesh.vertices]
            edges = [tuple(e.vertices) for e in mesh.edges]
            if len(mesh.polygons):
                flags = [False] * len(edges)
                attr = mesh.attributes.get(EDGE_ATTRIBUTE)
                if attr is not None and attr.domain == 'EDGE' and attr.data_type == 'BOOLEAN':
                    attr.data.foreach_get("value", flags)
                marked = [False] * len(edges)
                mesh.edges.foreach_get("use_seam", marked)
                edges = [e for e, a, b in zip(edges, flags, marked) if a or b]
                if not edges:
                    return [], "has faces but no edges marked as seam"
        finally:
            ob.to_mesh_clear()
    return [(tuple(co[a]), tuple(co[b])) for a, b in edges], None


def seam_line(obj, context):
    """(SeamLine, None) of a seam object, or (None, problem text)."""
    if obj.type == 'CURVE':
        segs = [(tuple(a), tuple(b)) for line in curve_polylines(obj) for a, b in zip(line, line[1:])]
        problem = None if segs else "has no spline with two points"
    elif obj.type == 'MESH':
        segs, problem = mesh_segments(obj, context)
        if not segs and not problem:
            problem = "has no edges"
    else:
        return None, "is not a curve or a mesh"
    if problem:
        return None, problem
    return SeamLine(obj.name, segs), None
