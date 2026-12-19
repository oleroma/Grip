"""Turn a KiCad board into the board file Grip reads: blender/boards/<board>.csv.

    python tools/board/kicad_board.py alpakka path/to/alpakka.kicad_pcb

Each part the controller needs is named by SDL's gamepad button names
(south, east, west, north, back, guide, start, left_stick, ..., misc1..misc6),
plus left_trigger and right_trigger. A part gets its name from:

1. its `Gamepad` field in KiCad, if the board maker added one, or
2. the board's translation below (KiCad reference -> name).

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

from shapely.geometry import LineString, Point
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
    },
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


def footprints(pcb):
    for fp in kids(pcb, "footprint"):
        at = nums(kid(fp, "at"))
        props = {p[1]: p[2] for p in kids(fp, "property") if len(p) > 2}
        yield {
            "ref": props.get("Reference", ""),
            "value": props.get("Value", ""),
            "tag": props.get(FIELD, "").strip(),
            "x": at[0], "y": at[1], "rot": at[2] if len(at) > 2 else 0.0,
            "bottom": kid(fp, "layer")[1] == "B.Cu",
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", help="board name: output is blender/boards/<board>.csv; also picks the translation")
    ap.add_argument("kicad_pcb")
    ap.add_argument("-o", "--output", help="output CSV (default blender/boards/<board>.csv)")
    a = ap.parse_args()

    pcb = parse(open(a.kicad_pcb, encoding="utf-8").read())
    g = kid(pcb, "general")
    thickness = float(kid(g, "thickness")[1]) if g is not None and kid(g, "thickness") else 1.6
    fps = list(footprints(pcb))

    # The board is the outline region holding the most footprints (panel rails hold none).
    regions = outline_pieces(pcb)
    if not regions:
        sys.exit("no closed board outline on Edge.Cuts")
    board = max(regions, key=lambda r: sum(r.contains(Point(f["x"], f["y"])) for f in fps))
    minx, miny, maxx, _ = board.bounds
    ox, oy = (minx + maxx) / 2, miny  # middle of the top edge

    translation = TRANSLATIONS.get(a.board, {})
    found, problems = {}, []
    for f in fps:
        name = f["tag"] or translation.get(f["ref"], "")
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


if __name__ == "__main__":
    main()
