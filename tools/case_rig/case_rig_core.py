"""case_rig_core.py: numpy-only pieces of the GripV case rig (no bpy, no scipy).

The case rig bends the basemesh GripV *cage* (half mesh, X >= 0) with an armature. Everything
downstream (MirrorX, subdivision surface, every case part that reads 'basemesh variant') follows it.

What lives here:
  * the exception zone (exception_zone.stl, +X half, basemesh frame) and an inside test
  * pinned cage vertices (exception zone, cage vertices whose subdivision reaches into the zone,
    battery guard) and per-axis masks (mirror seam, flat top)
  * smooth, low-frequency skin weights around the bone end points (gripv_rig_points.json)
"""
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ZONE_STL = os.path.join(HERE, "exception_zone.stl")
TOP_Z = 59.04          # flat top of the case (must stay exact)

ROOT = "grip root"
PALM = "palm swell"
FINS = ("fin middle", "fin ring", "fin pinky")
STAND = "stand"
THENAR = "thenar surface"
TOP_EDGE = "top back edge"
DEFORM = (PALM,) + FINS + (STAND, THENAR, TOP_EDGE)

PARAMS = {
    "sigma_mm": {PALM: 20.0, "fin middle": 13.0, "fin ring": 14.0, "fin pinky": 14.0,
                 STAND: 15.0, THENAR: 16.0},
    "pin_ramp_mm": 26.0,      # weights rise from 0 at a pinned cage vertex to full over this distance
    "trigger_keep_mm": 4.0,   # cage vertices this close to the R2/R4 trigger parts are pinned ...
    "trigger_ramp_mm": 16.0,  # ... and weights reach full strength this far from them
    "battery_margin_mm": 6.0,  # battery box (battery bool) grown by this much is pinned
    "share_q": 3.0,           # bones share a vertex in proportion to (gaussian)^q
    "saturate": 3.0,          # rigged amount = 1 - exp(-saturate * sum of gaussians)
    "palm_tail_mm": 15.0,     # palm swell bone points this far out along the surface normal
}


def smoothstep(e0, e1, x):
    t = np.clip((np.asarray(x, float) - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def read_stl(path=ZONE_STL):
    """ASCII or binary STL -> (V, F) with merged vertices."""
    raw = open(path, "rb").read()
    if raw[:5].lower() == b"solid" and b"facet" in raw[:400]:
        pts = [list(map(float, ln.split()[1:4])) for ln in raw.decode("ascii", "ignore").splitlines()
               if ln.strip().startswith("vertex")]
        tris = np.array(pts).reshape(-1, 3, 3)
    else:
        n = int(np.frombuffer(raw[80:84], "<u4")[0])
        rec = np.frombuffer(raw[84:84 + 50 * n], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
        tris = rec["v"].astype(float)
    P = tris.reshape(-1, 3)
    V, inv = np.unique(np.round(P, 4), axis=0, return_inverse=True)
    return V, inv.reshape(-1, 3)


def zone_mesh(path=ZONE_STL):
    """The zone STL is the +X half (open at X=0); a mirrored copy closes it."""
    V, F = read_stl(path)
    Vm = V * [-1.0, 1.0, 1.0]
    return np.vstack([V, Vm]), np.vstack([F, F[:, ::-1] + len(V)])


def winding(V, F, P, chunk=3000):
    """Generalised winding number of the closed triangle mesh (V, F) at points P (|w| ~ 1 inside)."""
    P = np.asarray(P, float)
    out = np.zeros(len(P))
    A, B, C = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    for s in range(0, len(P), chunk):
        p = P[s:s + chunk, None, :]
        a, b, c = A[None] - p, B[None] - p, C[None] - p
        la, lb, lc = (np.linalg.norm(x, axis=2) for x in (a, b, c))
        num = np.einsum("ijk,ijk->ij", a, np.cross(b, c))
        den = (la * lb * lc + np.einsum("ijk,ijk->ij", a, b) * lc + np.einsum("ijk,ijk->ij", b, c) * la
               + np.einsum("ijk,ijk->ij", c, a) * lb)
        out[s:s + chunk] = 2.0 * np.arctan2(num, den).sum(1) / (4.0 * np.pi)
    return out


def in_zone(P, zone):
    return np.abs(winding(zone[0], zone[1], P)) > 0.5


def zone_pins(co, A, S, zone):
    """Cage vertices that must not move so the subdivided surface inside the zone stays exact:
    those inside the zone plus every cage vertex whose subdivision weight reaches an output vertex
    inside the zone. A: (n_out, n_cage) subdivision matrix, S: rest outputs."""
    cz = in_zone(co, zone)
    oz = in_zone(S, zone)
    infl = (np.abs(A[oz]) > 1e-4).any(0)
    return cz, infl & ~cz, oz


def battery_pins(co, box_min, box_max, margin):
    lo, hi = np.asarray(box_min) - margin, np.asarray(box_max) + margin
    c = np.abs(co) * [1, 0, 0] + co * [0, 1, 1]          # |x|: the battery box is symmetric
    return np.all((c >= lo) & (c <= hi), axis=1)


def top_face(co, eps=0.005):
    return np.abs(co[:, 2] - TOP_Z) < eps


def nearest_dist(P, Q, chunk=2000):
    P, Q = np.asarray(P, float), np.asarray(Q, float)
    if not len(Q):
        return np.full(len(P), 1e9)
    out = np.empty(len(P))
    for s in range(0, len(P), chunk):
        out[s:s + chunk] = np.sqrt(((P[s:s + chunk, None, :] - Q[None]) ** 2).sum(2)).min(1)
    return out


def compute_weights(co, marks, pinned, trig_pts, top_edge, params=PARAMS):
    """Skin weights of the cage. Gaussian of the distance to each bone's region centre (palm swell:
    its head; the others: their tip), times a freedom field that is 0 on every pinned vertex and
    rises smoothly away from pinned vertices and from the triggers, softly normalised.
    The top back edge vertices belong to 'top back edge' alone."""
    sig = params["sigma_mm"]
    free = smoothstep(0.0, params["pin_ramp_mm"], nearest_dist(co, co[pinned]))
    free *= smoothstep(params["trigger_keep_mm"], params["trigger_ramp_mm"], nearest_dist(co, trig_pts))
    free[pinned] = 0.0
    raw = {}
    for name, s in sig.items():
        d = np.linalg.norm(co - np.asarray(marks[name]["p"], float), axis=1)
        r = np.exp(-0.5 * (d / s) ** 2)
        r[d > 3.5 * s] = 0.0
        raw[name] = r
    tot = sum(raw.values())
    rq = {n: r ** params["share_q"] for n, r in raw.items()}
    sq = np.maximum(sum(rq.values()), 1e-30)
    amount = free * (1.0 - np.exp(-params["saturate"] * tot))
    W = {n: amount * rq[n] / sq for n in raw}
    W[TOP_EDGE] = top_edge.astype(float)
    for n in sig:
        W[n][top_edge] = 0.0
    W[ROOT] = np.clip(1.0 - sum(W[n] for n in DEFORM), 0.0, 1.0)
    return W, free


def axis_mask(co, pinned, top_edge, seam_eps=1e-4):
    """Per-vertex, per-axis freedom applied after the armature: pinned (0,0,0); mirror seam X locked;
    flat top: Z locked everywhere, top back edge only Y."""
    m = np.ones((len(co), 3))
    m[np.abs(co[:, 0]) < seam_eps, 0] = 0.0
    m[top_face(co), 2] = 0.0
    m[top_edge] = (0.0, 1.0, 0.0)
    m[pinned] = 0.0
    return m
