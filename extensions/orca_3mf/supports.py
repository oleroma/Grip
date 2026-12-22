"""Marked faces to OrcaSlicer support painting.

The faces of an object carry a mark: none, support or blocker. The object is the one a part is exported from, or a
helper lying on the part's surface. SupportPainter gives every spot of the STL the mark of the object's nearest face
that looks the same way, and writes it in the format Orca stores in a 3MF: one paint_supports string per triangle
(the strings seams.py describes).

All faces take part, not only the marked ones, so a mark ends where its face ends, also on an STL whose surface lies
a little off the object's (another tolerance). At the outer edge of an open mesh (a helper) the mark ends too.

Only the Python standard library is used, so this runs inside and outside Blender.
"""

import math

try:
    from .seams import BLOCKER, ENFORCER, NONE, _dist2, _dot, _sub, closest_point_on_triangle, encode
except ImportError:  # run outside the add-on
    from seams import BLOCKER, ENFORCER, NONE, _dist2, _dot, _sub, closest_point_on_triangle, encode

# A triangle holding the border of a marked area is split until its longest edge is this long (mm), or to this depth.
LEAF = 0.4
MAX_DEPTH = 8
# A face counts for a triangle when their directions are at most 60 degrees apart (the cosine): the other side of a
# thin wall and the walls around a marked face are not it.
SAME_WAY = 0.5
ASIDE = 1e-3  # mm past an open edge, along the surface, that still counts as on the face
CORNER_DIGITS = 3  # corners equal to this many decimals (mm) are the same corner


class SupportResult:
    """paint_supports strings by triangle index, their trees, and how many triangles have support and blocker
    painting."""

    def __init__(self, trees):
        self.trees = trees
        self.strings = {t: encode(tree) for t, tree in trees.items()}
        self.supports, self.blockers = (sum("%X" % (state << 2) in text for text in self.strings.values())
                                        for state in (ENFORCER, BLOCKER))

    def note(self, name):
        what = ["%s on %d triangles" % (text, count)
                for text, count in (("support", self.supports), ("support blocker", self.blockers)) if count]
        return "%s from %s" % (", ".join(what), name)


def combine(over, under):
    """SupportResult of two on the same mesh: over's marks, and under's where over has none."""
    trees = dict(under.trees)
    for t, tree in over.trees.items():
        trees[t] = _over(tree, trees.get(t, NONE))
    return SupportResult(trees)


def _over(top, below):
    if isinstance(top, int):
        return below if top == NONE else top
    parts = below if isinstance(below, tuple) else (below,) * 4
    kids = tuple(_over(a, b) for a, b in zip(top, parts))
    return kids[0] if isinstance(kids[0], int) and all(k == kids[0] for k in kids) else kids


class _Face:
    """One triangle of the object."""
    __slots__ = ("a", "b", "c", "normal", "state", "lo", "hi", "open")

    def __init__(self, a, b, c, normal, state):
        self.a, self.b, self.c = a, b, c
        self.normal = normal
        self.state = state
        self.lo = tuple(map(min, a, b, c))
        self.hi = tuple(map(max, a, b, c))
        self.open = ()  # its edges no other face shares, as pairs of points


class _Tree:
    """Boxes in boxes over faces, for finding the ones near a box."""
    __slots__ = ("lo", "hi", "faces", "kids")

    def __init__(self, faces):
        self.lo = tuple(min(f.lo[k] for f in faces) for k in range(3))
        self.hi = tuple(max(f.hi[k] for f in faces) for k in range(3))
        self.faces = faces
        self.kids = ()
        if len(faces) > 8:
            axis = max(range(3), key=lambda k: self.hi[k] - self.lo[k])
            faces = sorted(faces, key=lambda f: f.lo[axis] + f.hi[axis])
            half = len(faces) // 2
            self.faces = ()
            self.kids = (_Tree(faces[:half]), _Tree(faces[half:]))

    def near(self, lo, hi):
        found, todo = [], [self]
        while todo:
            node = todo.pop()
            if _apart(node, lo, hi):
                continue
            todo += node.kids
            found += [f for f in node.faces if not _apart(f, lo, hi)]
        return found


def _apart(box, lo, hi):
    return (box.lo[0] > hi[0] or box.lo[1] > hi[1] or box.lo[2] > hi[2]
            or box.hi[0] < lo[0] or box.hi[1] < lo[1] or box.hi[2] < lo[2])


def _normal(a, b, c):
    """Unit normal of triangle abc, or None when it has no area."""
    u, v = _sub(b, a), _sub(c, a)
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    size = math.sqrt(_dot(n, n))
    return (n[0] / size, n[1] / size, n[2] / size) if size > 0.0 else None


def _corner(p):
    return tuple(round(c, CORNER_DIGITS) for c in p)


def _on_segment(p, a, b):
    """Closest point to p on segment ab."""
    d = _sub(b, a)
    size = _dot(d, d)
    t = min(max(_dot(_sub(p, a), d) / size, 0.0), 1.0) if size > 0.0 else 0.0
    return (a[0] + t * d[0], a[1] + t * d[1], a[2] + t * d[2])


def _past_edge(p, face):
    """True when p lies beside the face, past one of its open edges, and not over it."""
    q = closest_point_on_triangle(p, face.a, face.b, face.c)
    off = _sub(p, q)
    up = _dot(off, face.normal)
    if _dot(off, off) - up * up <= ASIDE * ASIDE:
        return False
    return any(_dist2(q, _on_segment(q, a, b)) <= ASIDE * ASIDE for a, b in face.open)


class SupportPainter:
    """Paints the marks of an object's faces onto the meshes exported from it.

    faces: (corners, triangles, state) per face, in the STL's coordinates: its corner points in order, its triangles
        as triples of points, and its mark (NONE, ENFORCER or BLOCKER).
    snap: how far a spot of the STL may be from the object's surface and still take its mark.
    """

    def __init__(self, faces, snap=1.0):
        if snap < 0:
            raise ValueError("snap must be 0 or more")
        self.snap = snap
        self.corners = {}  # corner -> the faces it belongs to: {face number}
        self.faces = []  # by face number: (state, normal of its first triangle)
        triangles = []
        for corners, tris, state in faces:
            made = [_Face(a, b, c, normal, state) for a, b, c in tris
                    for normal in (_normal(a, b, c),) if normal is not None]
            if not made:
                continue
            for p in corners:
                self.corners.setdefault(_corner(p), set()).add(len(self.faces))
            self.faces.append((state, made[0].normal))
            triangles += made
        shared = {}  # edge -> how many triangles have it
        for f in triangles:
            for p, q in ((f.a, f.b), (f.b, f.c), (f.c, f.a)):
                key = frozenset((_corner(p), _corner(q)))
                shared[key] = shared.get(key, 0) + 1
        for f in triangles:
            f.open = tuple((p, q) for p, q in ((f.a, f.b), (f.b, f.c), (f.c, f.a))
                           if shared[frozenset((_corner(p), _corner(q)))] == 1)
        # An open mesh is a sheet laid on the part: which way its faces look says nothing
        self.sheet = any(f.open for f in triangles)
        marked = [f for f in triangles if f.state != NONE]
        self.all = _Tree(triangles) if triangles else None
        self.marked = _Tree(marked) if marked else None

    def _same_way(self, n, m):
        d = _dot(n, m)
        return (abs(d) if self.sheet else d) >= SAME_WAY

    def paint(self, verts, tris):
        """Support painting for an indexed mesh (flat x, y, z list and flat triangle index list).

        Returns a SupportResult, or None when no marked face lies on this mesh."""
        if self.marked is None:
            return None
        trees = {}
        pad = self.snap + 1e-4
        for t in range(len(tris) // 3):
            a, b, c = (tuple(verts[3 * i:3 * i + 3]) for i in tris[3 * t:3 * t + 3])
            lo = tuple(v - pad for v in map(min, a, b, c))
            hi = tuple(v + pad for v in map(max, a, b, c))
            if _apart(self.marked, lo, hi):
                continue
            normal = _normal(a, b, c)
            if normal is None or not any(self._same_way(f.normal, normal) for f in self.marked.near(lo, hi)):
                continue
            tree = self._same_face(a, b, c, normal)
            if tree is None:
                near = [f for f in self.all.near(lo, hi) if self._same_way(f.normal, normal)]
                tree = self._node(a, b, c, near, 0)
            if tree != NONE:
                trees[t] = tree
        return SupportResult(trees) if trees else None

    def _same_face(self, a, b, c, normal):
        """The state of the one face with these three corners, or None: the usual case, an STL exported from the
        object as it is."""
        none = frozenset()
        shared = (self.corners.get(_corner(a), none) & self.corners.get(_corner(b), none)
                  & self.corners.get(_corner(c), none))
        states = {self.faces[i][0] for i in shared if self._same_way(self.faces[i][1], normal)}
        return states.pop() if len(states) == 1 else None

    def _node(self, a, b, c, faces, depth):
        cen = ((a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0, (a[2] + b[2] + c[2]) / 3.0)
        radius = math.sqrt(max(_dist2(cen, a), _dist2(cen, b), _dist2(cen, c)))
        away = [(math.sqrt(_dist2(cen, closest_point_on_triangle(cen, f.a, f.b, f.c))), f) for f in faces]
        nearest = min((d for d, _ in away), default=math.inf)
        # Only a face at most 2 radii further than the nearest one can be the nearest to some spot of the triangle
        reach = min(nearest + 2.0 * radius, self.snap + radius) + 1e-9
        away = [(d, f) for d, f in away if d <= reach]
        states = {f.state for _, f in away}
        if not states - {NONE}:
            return NONE
        if (len(states) == 1 and nearest + radius <= self.snap
                and not any(_dist2(cen, _on_segment(cen, p, q)) <= reach * reach
                            for _, f in away for p, q in f.open)):
            return states.pop()
        if depth >= MAX_DEPTH or max(_dist2(a, b), _dist2(b, c), _dist2(c, a)) <= LEAF * LEAF:
            if nearest > self.snap:
                return NONE
            face = min(away, key=lambda item: item[0])[1]
            return NONE if face.state != NONE and _past_edge(cen, face) else face.state
        near = [f for _, f in away]
        m01, m12, m20 = (tuple((p[k] + q[k]) * 0.5 for k in range(3)) for p, q in ((a, b), (b, c), (c, a)))
        kids = tuple(self._node(*tri, near, depth + 1)
                     for tri in ((a, m01, m20), (m01, b, m12), (m12, c, m20), (m01, m12, m20)))
        if isinstance(kids[0], int) and all(k == kids[0] for k in kids):
            return kids[0]
        return kids
