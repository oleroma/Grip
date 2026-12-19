"""Turn a KiCad board into the board file Grip reads: blender/boards/<board>.csv.

    python tools/board/kicad_board.py alpakka path/to/alpakka.kicad_pcb

Each part the controller needs is named by SDL's gamepad button names
(south, east, west, north, back, guide, start, left_stick, ..., misc1..misc6),
plus left_trigger, right_trigger and usb. A part gets its name from:

1. its `Gamepad` field in KiCad, if the board maker added one, or
2. the board's translation below (KiCad reference -> name).

Parts that need room in the case top (SMDs that stick up) are marked `cutout`
the same way, optionally with a height and a margin in mm:
`cutout`, `cutout 2.6` or `cutout 2.6 0.5`. A part that is both a button and
a cutout gets both, split by `;` (e.g. `misc3; cutout`). Those go to a second
file, blender/boards/<board>_smds.csv, one row per part:
x, y (middle of the part's footprint, same frame as above), rot,
width, length (the footprint's size along its own x and y: the courtyard, or
the pads and body outline when it has none), height (from the tag, else the
top of its STEP model when the file is there, else -1 = Blender's
`smd height`), margin (from the tag, else -1 = Blender's `smd margin`).

The board's edge (Edge.Cuts) goes to blender/boards/<board>_outline.csv:
x, y (same frame), loop (0 = the outer edge, counter-clockwise seen from the
top; 1, 2, ... = cut-outs inside the board, clockwise). One row per corner, in
order, arcs in short straight pieces; each loop closes back to its first row.

The CSV has one row per name, always in the order of NAMES, so row N is
always the same part (rows 0-25 follow SDL3's button numbers). Columns:
x, y (mm, from the middle of the board's top edge; y up), rot (degrees),
bottom (1 = on the back), present (0 = the board has no such part),
thickness (board thickness, mm, same on every row).
Blender's Import CSV node reads it; `place on board` looks parts up by row.
"""
import argparse
import csv
import math
import os
import re
import sys

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

# SDL3 gamepad buttons in SDL's order (SDL_GAMEPAD_BUTTON_*), then the two triggers (SDL axes).
NAMES = [
    "south", "east", "west", "north",
    "back", "guide", "start",
    "left_stick", "right_stick",
    "left_shoulder", "right_shoulder",
    "dpad_up", "dpad_down", "dpad_left", "dpad_right",
    "misc1",
    "right_paddle1", "left_paddle1", "right_paddle2", "left_paddle2",
    "touchpad",
    "misc2", "misc3", "misc4", "misc5", "misc6",
    "left_trigger", "right_trigger",
    "usb",
]

# Boards whose KiCad files carry no Gamepad fields: KiCad reference -> name.
TRANSLATIONS = {
    # inputlabs/alpakka_pcb, tag 1.0.0, projects/alpakka/alpakka.kicad_pcb
    "alpakka": {
        "S8": "north", "S5": "south", "S7": "west", "S6": "east",    # Y A X B
        "S4": "dpad_up", "S1": "dpad_down", "S3": "dpad_left", "S2": "dpad_right",
        "S9": "back", "S10": "start",                                 # select_1, start_1
        "S11": "misc1", "S12": "misc2",                               # select_2, start_2
        "S14": "guide",                                               # home
        "U1": "left_stick", "U2": "right_stick",
        "S15": "left_shoulder", "S16": "right_shoulder",             # L1 R1
        "S17": "left_trigger", "S18": "right_trigger",               # L2 R2
        "S19": "left_paddle1", "S20": "right_paddle1",               # L4 R4
        "U3": "misc3",                                                # scroll wheel (EC10E)
        "P4": "misc4",                                                # capacitive touch contact
        # SMDs that need room in the case top (heights keep the old hand-made cutters)
        "R6": "cutout",                                               # 0402 next to start_2
        "P6": "cutout 3.35",                                          # battery JST pins (part on the back)
        "C1": "cutout 2.62", "C2": "cutout 2.62", "U6": "cutout 2.62", "U10": "cutout 2.62",   # left corner
        "C3": "cutout 2.62", "C4": "cutout 2.62", "U8": "cutout 2.62", "U12": "cutout 2.62",   # right corner
    },
    # NickGuyver/OSUMGP-RP2040 (KiCad 10), osumgp-rp2040.kicad_pcb: Alpakka's switch refs, no scroll wheel or touch
    "osumgp": {
        "S8": "north", "S5": "south", "S7": "west", "S6": "east",
        "S4": "dpad_up", "S1": "dpad_down", "S3": "dpad_left", "S2": "dpad_right",
        "S9": "back", "S10": "start", "S11": "misc1", "S12": "misc2", "S14": "guide",
        "SW3": "left_stick", "SW4": "right_stick",
        "S15": "left_shoulder", "S16": "right_shoulder",
        "S17": "left_trigger", "S18": "right_trigger",
        "S19": "left_paddle1", "S20": "right_paddle1",
        "J1": "usb",                                                  # USB-C, on the back
        # top-side parts that stick up
        "J3": "cutout 4.3", "J4": "cutout 4.3",                       # vertical JST-GH (USB, I2C)
        "SW1": "cutout", "SW2": "cutout", "U8": "cutout", "D1": "cutout",
        **{ref: "cutout" for ref in ("C1", "C19", "C20", "C21", "C22", "C23", "C24", "C25", "C26", "C27",
                                     "R2", "R14", "R15", "R16", "R17")},
    },
}

# Parts that are not on the board itself (on a module plugged into it): name -> (x, y, rot, bottom),
# in the same frame as the CSV (mm from the middle of the top edge, y up).
OFF_BOARD = {
    "alpakka": {"usb": (0.0, 0.0, 0.0, 1)},   # USB-C on the Marmota module, in the top-edge notch
}

FIELD = "Gamepad"


def parse(text):
    tok = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')
    stack = [[]]
    for m in tok.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append([])
        elif t == ")":
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(t[1:-1] if t.startswith('"') else t)
    return stack[0][0]


def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None


def nums(node):
    return [float(v) for v in node[1:] if isinstance(v, str) and re.match(r"^-?[\d.]+(e-?\d+)?$", v)]


def arc_points(s, m, e, n=32):
    (x1, y1), (x2, y2), (x3, y3) = s, m, e
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / d
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1, a2, a3 = (math.atan2(p[1] - uy, p[0] - ux) for p in (s, m, e))
    sweep = (a3 - a1) % (2 * math.pi)
    if (a2 - a1) % (2 * math.pi) > sweep:
        sweep -= 2 * math.pi
    return [(ux + r * math.cos(a1 + sweep * i / n), uy + r * math.sin(a1 + sweep * i / n)) for i in range(n + 1)]


def outline_pieces(pcb):
    lines = []
    for c in pcb:
        if not isinstance(c, list) or c[0] not in ("gr_line", "gr_arc", "gr_circle", "gr_rect", "gr_poly"):
            continue
        if kid(c, "layer")[1] != "Edge.Cuts":
            continue
        if c[0] == "gr_line":
            lines.append(LineString([nums(kid(c, "start")), nums(kid(c, "end"))]))
        elif c[0] == "gr_arc":
            lines.append(LineString(arc_points(nums(kid(c, "start")), nums(kid(c, "mid")), nums(kid(c, "end")))))
        elif c[0] == "gr_circle":
            cx, cy = nums(kid(c, "center"))
            ex, ey = nums(kid(c, "end"))
            lines.append(Point(cx, cy).buffer(math.hypot(ex - cx, ey - cy), 64).exterior)
        elif c[0] == "gr_rect":
            (x1, y1), (x2, y2) = nums(kid(c, "start")), nums(kid(c, "end"))
            lines.append(LineString([(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]))
        else:
            pts = [nums(p) for p in kids(kid(c, "pts"), "xy")]
            lines.append(LineString(pts + [pts[0]]))
    from shapely import set_precision
    return list(polygonize(unary_union([set_precision(l, 0.01) for l in lines])))


def footprint_box(fp, rot):
    """Bounding box of a footprint in its own frame (KiCad, y down): courtyard, else pads + body outline."""
    def shape_points(layers):
        pts = []
        for g in fp:
            if not isinstance(g, list) or not g or g[0] not in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
                continue
            if (kid(g, "layer") or [None, None])[1] not in layers:
                continue
            if g[0] == "fp_circle":
                (cx, cy), (ex, ey) = nums(kid(g, "center")), nums(kid(g, "end"))
                r = math.hypot(ex - cx, ey - cy)
                pts += [(cx - r, cy - r), (cx + r, cy + r)]
            elif g[0] == "fp_poly":
                pts += [nums(q) for q in kids(kid(g, "pts"), "xy")]
            else:
                pts += [nums(kid(g, k)) for k in ("start", "mid", "end") if kid(g, k)]
        return pts

    pts = shape_points(("F.CrtYd", "B.CrtYd"))
    if not pts:
        for pad in kids(fp, "pad"):
            at, size = nums(kid(pad, "at")), nums(kid(pad, "size"))
            # a pad's angle in the file already includes the footprint's rotation
            a = math.radians((at[2] if len(at) > 2 else 0.0) - rot)
            hw, hh = size[0] / 2, size[1] / 2
            ex, ey = abs(hw * math.cos(a)) + abs(hh * math.sin(a)), abs(hw * math.sin(a)) + abs(hh * math.cos(a))
            pts += [(at[0] - ex, at[1] - ey), (at[0] + ex, at[1] + ey)]
        pts += shape_points(("F.Fab", "B.Fab"))
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


_step_tops = {}


def step_top(fp, pcb_dir):
    """Height of the footprint's STEP model above the board (mm), or None when the file or OCP is missing."""
    for m in kids(fp, "model"):
        path = m[1].replace("${KIPRJMOD}", pcb_dir)
        if not path.lower().endswith((".step", ".stp")) or not os.path.isfile(path):
            continue
        if path not in _step_tops:
            try:
                from OCP.Bnd import Bnd_Box
                from OCP.BRepBndLib import BRepBndLib
                from OCP.STEPControl import STEPControl_Reader
            except ImportError:
                return None
            r = STEPControl_Reader()
            r.ReadFile(path)
            r.TransferRoots()
            box = Bnd_Box()
            BRepBndLib.Add_s(r.OneShape(), box)
            _step_tops[path] = box.Get()[5]
        off = nums(kid(kid(m, "offset"), "xyz")) if kid(m, "offset") else [0, 0, 0]
        scale = nums(kid(kid(m, "scale"), "xyz")) if kid(m, "scale") else [1, 1, 1]
        return _step_tops[path] * scale[2] + off[2]
    return None


def footprints(pcb, pcb_dir):
    for fp in kids(pcb, "footprint"):
        at = nums(kid(fp, "at"))
        rot = at[2] if len(at) > 2 else 0.0
        props = {p[1]: p[2] for p in kids(fp, "property") if len(p) > 2}
        f = {
            "ref": props.get("Reference", ""),
            "value": props.get("Value", ""),
            "tag": props.get(FIELD, "").strip(),
            "x": at[0], "y": at[1], "rot": rot,
            "bottom": kid(fp, "layer")[1] == "B.Cu",
        }
        f["box"] = lambda fp=fp, rot=rot: footprint_box(fp, rot)
        f["step_top"] = lambda fp=fp: step_top(fp, pcb_dir)
        yield f


def split_tag(tag):
    """`name`, `cutout [height] [margin]` or both split by `;` -> (name, cutout values or None)."""
    name, cut = "", None
    for part in (p.strip() for p in tag.split(";")):
        words = part.split()
        if words and words[0] == "cutout":
            cut = [float(w) for w in words[1:3]]
        elif part:
            name = part
    return name, cut


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", help="board name: output is blender/boards/<board>.csv; also picks the translation")
    ap.add_argument("kicad_pcb")
    ap.add_argument("-o", "--output", help="output CSV (default blender/boards/<board>.csv)")
    a = ap.parse_args()

    pcb = parse(open(a.kicad_pcb, encoding="utf-8").read())
    g = kid(pcb, "general")
    thickness = float(kid(g, "thickness")[1]) if g is not None and kid(g, "thickness") else 1.6
    fps = list(footprints(pcb, os.path.dirname(os.path.abspath(a.kicad_pcb))))

    # The board is the outline region holding the most footprints (panel rails hold none).
    regions = outline_pieces(pcb)
    if not regions:
        sys.exit("no closed board outline on Edge.Cuts")
    board = max(regions, key=lambda r: sum(r.contains(Point(f["x"], f["y"])) for f in fps))
    minx, miny, maxx, _ = board.bounds
    ox, oy = (minx + maxx) / 2, miny  # middle of the top edge

    translation = TRANSLATIONS.get(a.board, {})
    found, problems, cutouts = {}, [], []
    for f in fps:
        if not board.contains(Point(f["x"], f["y"])):
            continue
        name, cut = split_tag(f["tag"] or translation.get(f["ref"], ""))
        if cut is not None:
            cutouts.append((f, cut))
        if not name:
            continue
        if name not in NAMES:
            problems.append(f"{f['ref']}: unknown name {name!r}")
            continue
        if name in found:
            problems.append(f"{f['ref']}: {name} already given to {found[name]['ref']}")
            continue
        found[name] = f
    for ref in translation:
        if not any(f["ref"] == ref for f in fps):
            problems.append(f"translation names {ref}, which the board does not have")

    for name, (x, y, rot, bottom) in OFF_BOARD.get(a.board, {}).items():
        found[name] = {"ref": "-", "value": "off board", "x": x + ox, "y": oy - y, "rot": rot, "bottom": bottom}

    out = a.output or os.path.join(os.path.dirname(__file__), "..", "..", "blender", "boards", f"{a.board}.csv")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["x", "y", "rot", "bottom", "present", "thickness"])
        for name in NAMES:
            f = found.get(name)
            if f:
                w.writerow([f"{f['x'] - ox:.4f}", f"{oy - f['y']:.4f}", f"{f['rot']:.4f}", int(f["bottom"]), 1, thickness])
            else:
                w.writerow([0, 0, 0, 0, 0, thickness])
    print(f"{a.board}: board {maxx - minx:.2f} x {board.bounds[3] - miny:.2f} mm, {thickness} mm thick")
    for i, name in enumerate(NAMES):
        f = found.get(name)
        print(f"  {i:2d} {name:15s} " + (f"{f['ref']:5s} {f['value']:18s} x {f['x'] - ox:8.3f}  y {oy - f['y']:8.3f}  rot {f['rot']:7.2f}{'  back' if f['bottom'] else ''}" if f else "-"))
    for p in problems:
        print("  WARNING", p)
    print("wrote", os.path.normpath(out))

    outline_out = os.path.splitext(out)[0] + "_outline.csv"
    with open(outline_out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["x", "y", "loop"])
        # Grip's frame has y up, KiCad's y down: a ring that is clockwise in KiCad is counter-clockwise here.
        rings = [(board.exterior, False)] + [(r, True) for r in board.interiors]
        for loop, (ring, inner) in enumerate(rings):
            pts = list(Polygon(ring).simplify(0.001).exterior.coords)[:-1]
            if Polygon(pts).exterior.is_ccw != inner:   # outer ccw in Grip = cw in KiCad
                pts.reverse()
            for x, y in pts:
                w.writerow([f"{x - ox:.4f}", f"{oy - y:.4f}", loop])
        print(f"outline: {len(board.interiors) + 1} loops, {len(board.exterior.coords) - 1} corners on the edge")
    print("wrote", os.path.normpath(outline_out))

    smd_out = os.path.splitext(out)[0] + "_smds.csv"
    with open(smd_out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["x", "y", "rot", "width", "length", "height", "margin"])
        print(f"cutouts ({len(cutouts)}):")
        for f, cut in cutouts:
            box = f["box"]()
            if box is None:
                print("  WARNING", f["ref"], "has no courtyard, pads or body outline: skipped")
                continue
            u0, v0, u1, v1 = box
            cu, cv = (u0 + u1) / 2, (v0 + v1) / 2
            th = math.radians(f["rot"])
            cx = f["x"] + cu * math.cos(th) + cv * math.sin(th)   # footprint frame -> board (KiCad, y down)
            cy = f["y"] - cu * math.sin(th) + cv * math.cos(th)
            height = cut[0] if len(cut) > 0 else (f["step_top"]() if not f["bottom"] else None)
            margin = cut[1] if len(cut) > 1 else -1
            height = -1 if height is None else height
            w.writerow([f"{cx - ox:.4f}", f"{oy - cy:.4f}", f"{f['rot']:.4f}", f"{u1 - u0:.4f}", f"{v1 - v0:.4f}",
                        f"{height:.4f}", f"{margin:.4f}"])
            print(f"  {f['ref']:5s} {f['value']:18s} x {cx - ox:8.3f}  y {oy - cy:8.3f}  rot {f['rot']:7.2f}"
                  f"  {u1 - u0:5.2f} x {v1 - v0:5.2f}  height {height:5.2f}  margin {margin:5.2f}")
    print("wrote", os.path.normpath(smd_out))


if __name__ == "__main__":
    main()
