"""Marked faces to OrcaSlicer support painting.

The faces of an object carry a mark: none, support or blocker. The object is the one a part is exported from, or a
helper lying on the part's surface. SupportPainter gives every spot of the STL the mark of the object's nearest face
that looks the same way, and writes it in the format Orca stores in a 3MF: one paint_supports string per triangle
(the strings seams.py describes).

All faces take part, not only the marked ones, so a mark ends where its face ends, also on an STL whose surface lies
a little off the object's (another tolerance). At the outer edge of an open mesh (a helper) the mark ends too.

An STL exported from the object as it is has the same triangles, and those take their marks by their corners, all at
once. Only a triangle near a mark that has no such twin (another tolerance, a helper) is measured against the faces
around it. Both look only at what lies near a marked face, so the size of the rest of the part hardly counts.

Needs numpy, which Blender brings along; Blender itself is not needed.
"""

import math

import numpy as np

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
CORNER_SCALE = 1000.0  # corners in the same thousandth of a mm are the same corner
CORNER_SHIFT = 0.318  # moves the limits between those steps off the round numbers that coordinates sit on
NEAR_CELLS = 2000000  # size of the grid that tells what is near a marked face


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


STL_WITH_MARKS = b"Batch STL Fast Export orca_support"  # how the header of an STL with marks from Combi Export starts


class SavedMarks:
    """The marks Combi Export saved in an STL. Painted like a SupportPainter, only on the mesh of that STL."""

    snap = None

    def __init__(self, trees):
        self.trees = trees

    def paint(self, verts, tris):
        return SupportResult(self.trees)


def saved_marks(path):
    """SavedMarks of an STL file (none marked: its trees are empty), or None when no marks were saved in it."""
    try:
        with open(path, "rb") as f:
            head = f.read(84)
            if not head.startswith(STL_WITH_MARKS) or len(head) < 84:
                return None
            data = f.read()
    except OSError:
        return None  # the build reports it
    if len(data) != 50 * int.from_bytes(head[80:], "little"):
        return None
    rows = np.frombuffer(data, dtype=np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("mark", "<u2")]))
    a, b, c = (rows["corners"][:, i] for i in range(3))
    # Reading the STL drops the triangles with two equal corners, so they do not count in the numbers
    kept = ~((a == b).all(axis=1) | (b == c).all(axis=1) | (a == c).all(axis=1))
    marks = rows["mark"][kept]
    numbers = np.flatnonzero((marks == ENFORCER) | (marks == BLOCKER))
    return SavedMarks(dict(zip(numbers.tolist(), marks[numbers].tolist())))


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


class Faces:
    """The faces of an object, in the STL's coordinates: points (n x 3), their triangles (point numbers, n x 3), the
    face each triangle belongs to, and each face's mark (NONE, ENFORCER or BLOCKER)."""

    def __init__(self, points, triangles, owners, states):
        self.points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        self.triangles = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
        self.owners = np.asarray(owners, dtype=np.int64)
        self.states = np.asarray(states, dtype=np.int8)


def _normal(a, b, c):
    """Unit normal of triangle abc, or None when it has no area."""
    u, v = _sub(b, a), _sub(c, a)
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    size = math.sqrt(_dot(n, n))
    return (n[0] / size, n[1] / size, n[2] / size) if size > 0.0 else None


def _normals(corners):
    """Unit normals of triangles (n x 3 corners x 3), and which of them have an area."""
    n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.sqrt((n * n).sum(axis=1))
    solid = size > 0.0
    n[solid] /= size[solid, None]
    return n, solid


def _corner(p):
    return tuple(math.floor(c * CORNER_SCALE + CORNER_SHIFT) for c in p)


def _mixed(n):
    """Whole numbers scattered over 64 bits (splitmix64), so that sums of them tell their parts."""
    n = (n ^ (n >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    n = (n ^ (n >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    return n ^ (n >> np.uint64(31))


def _corner_keys(points):
    """One number per point, the same for points on the same corner."""
    steps = np.floor(points * CORNER_SCALE + CORNER_SHIFT).astype(np.int64).astype(np.uint64)
    key = np.zeros(len(points), dtype=np.uint64)
    for k in range(3):
        key = _mixed(key + steps[:, k] + np.uint64(0x9E3779B97F4A7C15))
    return key


def _set_keys(keys):
    """One number per row of corner keys, whatever their order."""
    total = np.zeros(len(keys), dtype=np.uint64)
    for k in range(keys.shape[1]):
        total = total + _mixed(keys[:, k])
    return total


class _Near:
    """Tells which boxes may come within reach of some given boxes: a grid of cells, those near them filled."""

    def __init__(self, lo, hi, reach):
        lo, hi = lo - reach, hi + reach
        self.lo, self.hi = lo.min(axis=0), hi.max(axis=0)
        size = np.maximum(self.hi - self.lo, 1e-6)
        self.cell = max(reach, float(np.prod(size) / NEAR_CELLS) ** (1.0 / 3.0), float(size.max()) / 2000.0)
        shape = (size // self.cell).astype(np.int64) + 1
        self.last = shape - 1
        filled = np.zeros(shape, dtype=bool)
        boxes = np.unique(np.hstack((self._cells(lo), self._cells(hi))), axis=0)
        for x0, y0, z0, x1, y1, z1 in boxes.tolist():
            filled[x0:x1 + 1, y0:y1 + 1, z0:z1 + 1] = True
        # Filled cells before each cell along all three axes: the count in any box is then eight lookups
        self.before = np.zeros(shape + 1, dtype=np.int32)
        self.before[1:, 1:, 1:] = filled.cumsum(axis=0, dtype=np.int32).cumsum(axis=1).cumsum(axis=2)

    def _cells(self, p):
        return np.clip((p - self.lo) // self.cell, 0, self.last).astype(np.int64)

    def test(self, lo, hi):
        """For each box, whether it may be near (never no for one that is)."""
        near = ((lo <= self.hi) & (hi >= self.lo)).all(axis=1)
        a, b = self._cells(lo[near]), self._cells(hi[near]) + 1
        n = self.before
        near[near] = (n[b[:, 0], b[:, 1], b[:, 2]] - n[a[:, 0], b[:, 1], b[:, 2]] - n[b[:, 0], a[:, 1], b[:, 2]]
                      - n[b[:, 0], b[:, 1], a[:, 2]] + n[a[:, 0], a[:, 1], b[:, 2]] + n[a[:, 0], b[:, 1], a[:, 2]]
                      + n[b[:, 0], a[:, 1], a[:, 2]] - n[a[:, 0], a[:, 1], a[:, 2]]) > 0
        return near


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
    """Paints the marks of an object's faces (Faces) onto the meshes exported from it.

    snap: how far a spot of the STL may be from the object's surface and still take its mark.

    Only the faces near a marked one are kept: a face further than twice snap from every marked one can not be the
    nearest one to a spot that a marked face reaches.
    """

    def __init__(self, faces, snap=1.0):
        if snap < 0:
            raise ValueError("snap must be 0 or more")
        self.snap = snap
        self.near = None  # no marked face
        self._slow = None  # what _prepare makes
        corners = faces.points[faces.triangles]
        normals, solid = _normals(corners)
        states = faces.states[faces.owners]
        marked = (states != NONE) & solid
        if not marked.any():
            return
        triangles, owners = faces.triangles[solid], faces.owners[solid]
        corners, normals, states, marked = corners[solid], normals[solid], states[solid], marked[solid]
        keys = _corner_keys(faces.points)[triangles]
        # Edges that only one triangle has are the outer edge of an open mesh
        edges = _set_keys(np.stack((keys, np.roll(keys, -1, axis=1)), axis=2).reshape(-1, 2))
        _, where, count = np.unique(edges, return_inverse=True, return_counts=True)
        is_open = (count[where.reshape(-1)] == 1).reshape(-1, 3)
        # An open mesh is a sheet laid on the part: which way its faces look says nothing
        self.sheet = bool(is_open.any())
        lo, hi = corners.min(axis=1), corners.max(axis=1)
        self.near = _Near(lo[marked], hi[marked], 2.0 * snap + 1e-3)
        keep = np.zeros(len(faces.states), dtype=bool)
        keep[owners[self.near.test(lo, hi)]] = True
        keep = keep[owners]  # whole faces
        self.corners, self.normals, self.open = corners[keep], normals[keep], is_open[keep]
        self.states, self.owners = states[keep], owners[keep]
        # Corners -> mark, for the triangles that have one; two on the same corners with other marks have none
        keys = _set_keys(keys[keep])
        order = np.argsort(keys, kind="stable")
        self.keys, first, count = np.unique(keys[order], return_index=True, return_counts=True)
        low, high = (f.reduceat(self.states[order], first) for f in (np.minimum, np.maximum))
        self.key_states = np.where(low == high, low, -1)
        self.key_normals = self.normals[order][first]
        self.key_one = count == 1

    def _same_way(self, n, m):
        d = _dot(n, m)
        return (abs(d) if self.sheet else d) >= SAME_WAY

    def _twins(self, corners, normals):
        """The mark of the object's triangle with the same corners for each triangle, -1 without one."""
        keys = _set_keys(_corner_keys(corners.reshape(-1, 3)).reshape(-1, 3))
        at = np.minimum(np.searchsorted(self.keys, keys), len(self.keys) - 1)
        same = (normals * self.key_normals[at]).sum(axis=1)
        same = (np.abs(same) if self.sheet else same) >= SAME_WAY
        return np.where((self.keys[at] == keys) & self.key_one[at] & same, self.key_states[at], -1)

    def _prepare(self):
        """The kept faces for the triangles that have to be measured, made when the first one comes."""
        faces, by_corner, ways = [], {}, {}
        rows = zip(self.corners.tolist(), self.normals.tolist(), self.states.tolist(), self.open.tolist(),
                   self.owners.tolist())
        for (a, b, c), normal, state, is_open, owner in rows:
            face = _Face(tuple(a), tuple(b), tuple(c), tuple(normal), state)
            if any(is_open):
                sides = ((face.a, face.b), (face.b, face.c), (face.c, face.a))
                face.open = tuple(side for side, alone in zip(sides, is_open) if alone)
            faces.append(face)
            for p in (a, b, c):
                by_corner.setdefault(_corner(p), set()).add(owner)
            ways.setdefault(owner, (state, face.normal))
        self._slow = (_Tree(faces), _Tree([f for f in faces if f.state != NONE]), by_corner, ways)

    def paint(self, verts, tris):
        """Support painting for an indexed mesh (flat x, y, z list and flat triangle index list).

        Returns a SupportResult, or None when no marked face lies on this mesh."""
        if self.near is None:
            return None
        points = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
        corners = points[np.asarray(tris, dtype=np.int64).reshape(-1, 3)]
        numbers = np.flatnonzero(self.near.test(corners.min(axis=1), corners.max(axis=1)))
        corners = corners[numbers]
        normals, solid = _normals(corners)
        states = np.where(solid, self._twins(corners, normals), NONE)
        painted = states > NONE
        trees = dict(zip(numbers[painted].tolist(), states[painted].tolist()))
        rest = states < NONE
        if rest.any() and self._slow is None:
            self._prepare()
        pad = self.snap + 1e-4
        for t, (a, b, c), normal in zip(numbers[rest].tolist(), corners[rest].tolist(), normals[rest].tolist()):
            every, marked, _, _ = self._slow
            lo = tuple(v - pad for v in map(min, a, b, c))
            hi = tuple(v + pad for v in map(max, a, b, c))
            if not any(self._same_way(f.normal, normal) for f in marked.near(lo, hi)):
                continue
            tree = self._same_face(a, b, c, normal)
            if tree is None:
                near = [f for f in every.near(lo, hi) if self._same_way(f.normal, normal)]
                tree = self._node(a, b, c, near, 0)
            if tree != NONE:
                trees[t] = tree
        return SupportResult(dict(sorted(trees.items()))) if trees else None

    def _same_face(self, a, b, c, normal):
        """The state of the one face with these three corners, or None: a face cut into other triangles."""
        _, _, by_corner, ways = self._slow
        none = frozenset()
        shared = by_corner.get(_corner(a), none) & by_corner.get(_corner(b), none) & by_corner.get(_corner(c), none)
        states = {ways[i][0] for i in shared if self._same_way(ways[i][1], normal)}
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
