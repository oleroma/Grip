r"""Render every GripV, GripX and GripD variant with a 3D-printed plastic look.

Three steps. Run it with plain Python: it starts Blender 5.3 headless by itself (BLENDER, else
blender on PATH, else the newest one in C:\Program Files\Blender Foundation). Inside Blender it
also works: blender -b --python tools/render/grip_render.py -- <options>.

  python tools/render/grip_render.py -setup
      Builds (or rebuilds) two scenes in blender/Grip.blend and saves the file with its UI kept:
        "render"           the assembled controller, one camera per view, lights
        "render exploded"  the same parts pulled apart, with its own camera
      Both scenes are made of collection instances of the existing collections, so the
      GripV/GripX scenes and their objects are not changed. Each empty carries two modifiers:
        "render tags"       colour index and layer-line direction for the render material
        "Smooth by Angle"   24 degrees, Ignore Sharpness on
      Everything is meant to be adjusted by hand afterwards: move cameras and lights, change the
      colours in the "render printed plastic" material (labelled colour nodes), move the empties
      in "render exploded". Running setup again rebuilds both scenes and throws those edits away
      (the case Bake nodes and their bakes are kept).

  python tools/render/grip_render.py -bake [GripV|GripX|GripD] [variant ...] [-missing]
      Bakes the case top and bottom of every variant (the heavy part, at subdivision "very high") with the Bake nodes that setup
      puts in the node group "case bake", and saves Grip.blend (only the bake state changes; the variant
      switches are put back as they were). The bakes
      are files in build/render/bakes/case/, never inside the .blend. -missing bakes only variants that have
      no bake yet. Run it again after changing the case model.

      In Blender: tick "case bake" in the global parameters (node group "global"). The case then comes
      from the bake of whatever variant the file is set to, instantly, in the viewport and in renders:
      the group matches the current values against each variant's overrides, and shows the case live
      when none matches or the variant has no bake. Untick it to edit the case live as before.

  Variants come from variants/<controller>.json (see variants/README.md), the same files the release
  builder reads: every combination of one word per group, named GripV-standard-dpad_stick-cap_knob.
  SKIP below leaves some out of renders and bakes (stock bumpers) unless they are named. COSMETIC
  below adds looks that are not variants (indent): add the word to a name, GripV-standard-cap_knob-indent. After
  changing the variants, run -setup: it adds Bake nodes for new variants and removes those of gone ones.

  python tools/render/grip_render.py [-render] [GripV|GripX|GripD] [variant ...] [view ...] [-live] [-resume]
      e.g.  standard-cap_plate detail top hollow-cap_knob front      -detail GripX standard-cap_plate
            -top      -bake hollow-cap_knob
      render is the default: no command renders everything. Names pick what to
      render: each variant (with or without GripV-/GripX-/GripD-) or controller takes the views that follow it,
      and all views when none follow. A view as an option, -detail, goes to every variant named after it
      (up to the next -view after a variant), or to every variant when none follows. The plan is printed first.
      -info shows the state (variants, views, gallery, last render time, bakes); -help prints this text.
      -resume skips images that already exist (to continue a stopped run). Opens Grip.blend, never
      saves it, switches the variant parameters the same way the release presets do, renders every
      view with the cameras as they are in the file and writes
      build/render/renders/<controller>/<variant>/<view>.png (transparent) and build/render/renders/index.html.
      Never bakes: uses a variant's case bake when there is one (make them with -bake), otherwise
      renders its case live. -live renders every case live, bakes or not.
      A run that names anything is a test: it writes
      build/render/tests/<date-time>/<controller>/<variant>/<view>.png and leaves the gallery alone.
"""
import os
import sys
import math
import itertools
import json
import re
import time


def find_blender():
    """Blender to run this script in: BLENDER if set, else blender on PATH, else the newest install."""
    import glob, shutil
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"]
    if shutil.which("blender"):
        return shutil.which("blender")
    found = glob.glob(r"C:\Program Files\Blender Foundation\Blender *\blender.exe")
    found.sort(key=lambda p: [int(n) for n in os.path.basename(os.path.dirname(p)).split()[-1].split(".") if n.isdigit()])
    return found[-1] if found else None


try:
    import bpy
except ImportError:     # run with plain Python: start Blender headless with this script and the same options
    if any(a.lstrip("-") == "help" for a in sys.argv[1:]):
        sys.exit(print(__doc__))
    blender = find_blender()
    if not blender:
        sys.exit("Blender not found: put it on PATH or set BLENDER to blender.exe")
    import subprocess
    sys.exit(subprocess.call([blender, "-b", "--python", os.path.abspath(__file__), "--"] + sys.argv[1:]))

from mathutils import Vector

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLEND = os.path.join(REPO, "blender", "Grip.blend")
BAKE_RECORD = os.path.join(REPO, "build", "render", "bakes", "case", "bakes.json")   # what -bake made, for -info
RENDER_RECORD = "render.json"     # in each output folder: when a render ran, how long, which images
OUT = os.path.join(REPO, "build", "render", "renders")   # everything this script makes lives in build/render/

SCENE = "render"
EXPLODED = "render exploded"
STAGE = "render stage"              # lights, shared by both scenes
PARTS = "render parts"              # collection instances of the assembled controller
EXPLODED_PARTS = "render exploded parts"
TAGS = "render tags"                # node group: colour index and layer direction as attributes
SMOOTH = "Smooth by Angle"
SMOOTH_ANGLE = 24.0                 # degrees, as on the export objects
MATERIAL = "render printed plastic"

# Colour index: 0 case, 1 buttons, 2 dark accents, 4 PCB, 5 black SMD parts, 6 LEDs (glow).
# Layer direction: the axis the layers stack along (normal of the print bed), world space.
# Triggers: direction = normal of each trigger's biggest flat face (the face it is printed on),
# measured per variant. Each trigger is linked into an extra "render trigger <name>" collection
# (the object itself is not changed) so it can get its own instance and direction.
Z, X = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)
# Exploded layers, bottom to top: battery cover, bottom case with triggers,
# PCB with middle plate, sticks, scrollwheel and bumpers, top case with buttons and D-pad stick, caps.
LEAVES = [  # collection, colour, layer direction, exploded offset in mm
    ("case top", 0, Z, (0, 0, 75)),
    ("case bottom", 0, Z, (0, 0, -55)),
    ("case middle plate", 0, Z, (0, 0, 0)),
    ("battery cover", 0, Z, (0, 0, -100)),
    ("home cap", 1, Z, (0, 0, 120)),
    ("abxy caps", 1, Z, (0, 0, 120)),
    ("select caps", 1, Z, (0, 0, 120)),
    ("dpad caps", 1, Z, (0, 0, 120)),
    ("home", 1, Z, (0, 0, 75)),
    ("abxy", 1, Z, (0, 0, 75)),
    ("select", 1, Z, (0, 0, 75)),
    ("dpad", 1, Z, (0, 0, 75)),
    ("dpad stick", 1, Z, (0, 0, 75)),
    ("render trigger L2", 1, None, (0, 0, -55)),   # triggers print on their side: own collections
    ("render trigger R2", 1, None, (0, 0, -55)),   # so each gets its own layer direction
    ("render trigger L4", 1, None, (0, 0, -55)),
    ("render trigger R4", 1, None, (0, 0, -55)),
    ("bumpers", 1, Z, (0, 0, 0)),
    ("capacitive", 2, Z, (0, 0, 120)),
    ("sticks", 2, Z, (0, 0, 0)),
    ("scrollwheel", 2, X, (0, 0, 0)),     # printed on its side
    ("PCB", 4, Z, (0, 0, 0)),
    ("front buttons", -1, Z, (0, 0, 0)),   # -1: colour from the part's material (board parts)
    ("stick smds", -1, Z, (0, 0, 0)),
    ("R1L1 smds", -1, Z, (0, 0, 0)),
    ("R2R4 smds", -1, Z, (0, 0, 0)),
    ("scrollwheel smd", -1, Z, (0, 0, 0)),
    ("jst2p", -1, Z, (0, 0, 0)),
    ("marmota", -1, Z, (0, 0, 0)),         # Marmota module on the board
    ("smds", -1, Z, (0, 0, 0)),
]
TRIGGERS = ["L2", "R2", "L4", "R4"]
COLOURS = [  # label, linear RGB
    ("case colour", (0.07, 0.13, 0.30)),
    ("button colour", (0.90, 0.22, 0.02)),
    ("accent colour", (0.02, 0.02, 0.024)),
    ("unused", (0.5, 0.5, 0.5)),
    ("PCB colour", (0.004, 0.12, 0.028)),   # deep green solder mask
    ("SMD colour", (0.02, 0.02, 0.022)),
    ("LED colour", (1.0, 0.95, 0.88)),
]
BOARD_REFLECTION_CUT = 0.55   # PCB and chips reflect this much less than printed plastic
LED_STRENGTH = 250.0      # the LED surface glow (400 looked a bit too bright)
LED_LIGHT_POWER = 0.0     # >0: small point light in each LED that fills its shaft (off: subtle in real life)
LED_LIGHT_RADIUS = 0.6    # mm
LAYER_HEIGHT = 0.16       # mm, 1 Blender unit = 1 mm in Grip.blend
TOP_LINE_WIDTH = 0.42     # mm, top skin extrusion width: diagonal lines on flat tops
TOP_LINE_STRENGTH = 1.5   # bump height of those lines (layer lines are 0.7-1.3)
TOP_CHOSEN = False
TOP_PATTERN = "lines"     # top infill inside the walls: "lines" (diagonal) or "hilbert" (slicer Hilbert curve);
                          # pick per run with -fill lines|hilbert (render rebuilds the material, setup saves it)
HILBERT_ORDER = 9         # curve covers 2^order line widths square (9: 215 mm), centred on the origin
TOP_WALLS = 2             # perimeter walls around every top skin (and its holes) before the diagonal infill; 0 = off
TOP_WALL_RAYS = 16        # sideways rays per shading point that measure the distance to the outline
EDGE_ROUNDING = 0.3       # mm, shading-only rounded edges (Bevel node); 0 = off
LINE_IRREGULARITY = 1.0   # scales the small print flaws below; 0 = perfectly even lines
LINE_WANDER = 0.012       # mm a line drifts sideways over a fraction of a mm (nozzle and filament jitter)
LINE_SWELL = 0.35         # how much a line's thickness changes along its length (over-/under-extrusion)
LAYER_WOBBLE = 0.02    # mm of slow layer wander, so the print is not perfect
PARTING_GAP = 0.08     # mm the case top is lifted, so a faint parting line shows
SUBDIVISION = "high"   # render quality; set only while rendering, never saved
VOXEL_RESOLUTION = "high"

# Controller faces +Z, the player holds it from -Y, shoulder buttons point to +Y.
VIEWS = {
    "three_quarter": Vector((-0.75, -1.0, 0.95)),
    "top": Vector((0.0, -0.0001, 1.0)),
    "bottom": Vector((0.0, -0.0001, -1.0)),
    "front": Vector((0.0, -1.0, 0.0)),   # straight along Y+, no tilt
    "back": Vector((0.0, 1.0, 0.0)),     # straight along Y-, no tilt
    "side": Vector((-1.0, 0.0, 0.0)),    # straight along X+, from the left
    "detail": None,                       # close-up of the top face, left half
    "exploded": Vector((-0.75, -1.0, 0.75)),
    "front_above": Vector((0.75, 1.0, 0.95)),    # 3/4 from the front (trigger side), above; only when named
    "front_below": Vector((0.75, 1.0, -0.95)),   # 3/4 from the front (trigger side), below; only when named
}
ON_REQUEST = {"front_above", "front_below"}   # views a full run leaves out: render them by naming them (-below)
# Studio lighting: (name, direction from the controller to the light, distance mm, width, height,
# radiance, colour). Warm key, cool fill and rims; all soft area lights, unseen by the camera.
LIGHTS = [
    ("render key", (-1.0, -0.45, 1.05), 700, 450, 450, 6.0, (1.0, 0.93, 0.84)),
    ("render fill", (1.0, -0.8, 0.35), 800, 750, 750, 0.9, (0.86, 0.92, 1.0)),
    ("render rim left", (-0.85, 1.0, 0.45), 650, 70, 520, 30.0, (0.88, 0.93, 1.0)),
    ("render rim right", (0.9, 1.0, 0.45), 650, 70, 520, 24.0, (0.88, 0.93, 1.0)),
]
# Suns: a low grazing light that skims the surfaces so layer lines and top lines cast tiny shadows,
# and the under light for the bottom view only.
SUNS = [
    ("render graze", (0.75, -0.9, 0.16), 1.6, 1.0, (1.0, 0.95, 0.88)),
    ("render under", (0.3, 0.15, -1.0), 3.0, 25, (1.0, 1.0, 1.0)),
]
WORLD_STRENGTH = 0.3   # soft ambient from the grey studio sky; lower = more contrast

IMAGE_TURN = {"top"}   # images turned 180 degrees after rendering (the camera stays as it is)

# The variants come from variants/<controller>.json (see variants/README.md), the same files the
# release builder reads. SKIP leaves variants out of renders and bakes, like release.json's skip:
# a variant holding all words of one entry is left out unless it is named on the command line.
VARIANTS_DIR = os.path.join(REPO, "variants")
SCENE_OF = {"GripD": "GripX"}   # a controller with no scene of its own is set up in this one
SKIP = [["stock_bumpers"]]
# Cosmetic looks of a variant, for renders only (not in variants/, so releases do not see them): name a
# variant with the word added, GripV-standard-cap_knob-indent, to render it that way. Never in a plain
# run, never baked: always rendered with the case live.
COSMETIC = {
    "indent": {"global / global parameters / pattern fill": "indent"},
}


def load_variants():
    """{controller: [{"name", "words", "overrides"}]}: every combination of one word per group.
    Overrides: base first, then each word's; two words setting one thing differently is an error."""
    out = {}
    GROUPS.clear()
    for fname in sorted(os.listdir(VARIANTS_DIR)):
        if not fname.endswith(".json"):
            continue
        controller = fname[:-5]
        path = os.path.join(VARIANTS_DIR, fname)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        groups = list(data["variants"].values())
        GROUPS[controller] = (data.get("base", {}), [list(g.items()) for g in groups])
        out[controller] = []
        for combo in itertools.product(*[list(g.items()) for g in groups]):
            over, by = dict(data.get("base", {})), {}
            for word, sets in combo:
                for key, value in sets.items():
                    if key in by and over[key] != value:
                        sys.exit(f"{path}: {by[key]!r} and {word!r} both set {key!r}, differently")
                    over[key], by[key] = value, word
            words = [w for w, _ in combo if w]
            out[controller].append(dict(name="-".join([controller] + words), words=words, overrides=over))
    return out


GROUPS = {}    # controller -> (base overrides, [[(word, overrides)] per group]), for the case bake index
VARIANTS = load_variants()


def with_cosmetic(controller):
    """The variants of a controller plus each one's cosmetic looks (named, live, never baked)."""
    out = list(VARIANTS[controller])
    for word, sets in COSMETIC.items():
        out += [dict(v, name=f"{v['name']}-{word}", words=v["words"] + [word],
                     overrides={**v["overrides"], **sets}, cosmetic=True) for v in VARIANTS[controller]]
    return out


def variant_name(controller, v):
    return v["name"]


def skipped(v):
    return v.get("cosmetic") or any(set(e) <= set(v["words"]) for e in SKIP)


# ---------------------------------------------------------------- setup

def get_scene(name):
    D = bpy.data
    old = D.scenes.get(name)
    if old:
        D.scenes.remove(old)
    sc = D.scenes.new(name)
    ref = D.scenes["GripV"]
    for k in ("system", "scale_length", "length_unit"):
        setattr(sc.unit_settings, k, getattr(ref.unit_settings, k))
    return sc


def clear_collection(name):
    """Remove a collection this script made, with its own objects and their data."""
    D = bpy.data
    coll = D.collections.get(name)
    if not coll:
        return
    for o in list(coll.objects):
        if len(o.users_collection) > 1 or not o.name.startswith("render"):
            coll.objects.unlink(o)     # a real part linked in: only unlink
            continue
        data = o.data
        D.objects.remove(o)
        if data is not None and data.users == 0:
            for lib in (D.meshes, D.lights, D.cameras):
                if data.name in lib and lib[data.name] == data:
                    lib.remove(data)
                    break
    D.collections.remove(coll)


def smooth_group():
    """Blender's own "Smooth by Angle" node group (Essentials asset)."""
    D = bpy.data
    ng = D.node_groups.get(SMOOTH)
    if ng:
        return ng
    lib = os.path.join(bpy.utils.resource_path("LOCAL"), "datafiles", "assets", "nodes", "geometry_nodes_essentials.blend")
    with D.libraries.load(lib, assets_only=True) as (src, dst):
        dst.node_groups = [SMOOTH]
    ng = D.node_groups[SMOOTH]
    ng.asset_clear()
    return ng


def tags_group():
    """Realize the instanced collection and store grip_color (face) and grip_layer_dir (point)."""
    D = bpy.data
    ng = D.node_groups.get(TAGS)
    if ng:
        D.node_groups.remove(ng)
    ng = D.node_groups.new(TAGS, "GeometryNodeTree")
    it = ng.interface
    it.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s = it.new_socket("Colour", in_out="INPUT", socket_type="NodeSocketFloat")
    s.default_value = 0.0
    s.description = "Colour index for the render material (0 case, 1 buttons, 2 accents, 4 PCB, 5 SMD, 6 LED). -1: from the part's own material (board)"
    s = it.new_socket("Layer direction", in_out="INPUT", socket_type="NodeSocketVector")
    s.default_value = Z
    s.description = "Axis the print layers stack along, in world space"
    it.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-900, 0)
    go = N.new("NodeGroupOutput"); go.location = (700, 0)
    real = N.new("GeometryNodeRealizeInstances"); real.location = (-650, 100)
    L.new(gi.outputs["Geometry"], real.inputs["Geometry"])

    # board parts: LED material -> 6, PCB material -> 4, anything else -> 5
    sel = {}
    for i, name in enumerate(("led", "pcb")):
        m = N.new("GeometryNodeMaterialSelection"); m.location = (-650, -150 - 120 * i)
        m.inputs["Material"].default_value = D.materials.get(name)
        sel[name] = m.outputs["Selection"]
    add = N.new("ShaderNodeMath"); add.operation = "ADD"; add.location = (-450, -150)
    add.inputs[0].default_value = 5.0
    L.new(sel["led"], add.inputs[1])
    sub = N.new("ShaderNodeMath"); sub.operation = "SUBTRACT"; sub.location = (-300, -150)
    L.new(add.outputs[0], sub.inputs[0]); L.new(sel["pcb"], sub.inputs[1])
    neg = N.new("ShaderNodeMath"); neg.operation = "LESS_THAN"; neg.location = (-450, -350)
    L.new(gi.outputs["Colour"], neg.inputs[0]); neg.inputs[1].default_value = 0.0
    pick = N.new("GeometryNodeSwitch"); pick.input_type = "FLOAT"; pick.location = (-150, -200)
    L.new(neg.outputs[0], pick.inputs["Switch"])
    L.new(gi.outputs["Colour"], pick.inputs["False"])
    L.new(sub.outputs[0], pick.inputs["True"])

    col = N.new("GeometryNodeStoreNamedAttribute"); col.location = (100, 100)
    col.data_type = "FLOAT"; col.domain = "FACE"
    col.inputs["Name"].default_value = "grip_color"
    L.new(real.outputs["Geometry"], col.inputs["Geometry"]); L.new(pick.outputs[0], col.inputs["Value"])
    lay = N.new("GeometryNodeStoreNamedAttribute"); lay.location = (400, 100)
    lay.data_type = "FLOAT_VECTOR"; lay.domain = "POINT"
    lay.inputs["Name"].default_value = "grip_layer_dir"
    L.new(col.outputs["Geometry"], lay.inputs["Geometry"]); L.new(gi.outputs["Layer direction"], lay.inputs["Value"])
    L.new(lay.outputs["Geometry"], go.inputs["Geometry"])
    return ng


def set_input(mod, name, value):
    for item in mod.node_group.interface.items_tree:
        if item.item_type == "SOCKET" and item.in_out == "INPUT" and item.name == name:
            getattr(mod.properties.inputs, item.identifier).value = value
            return
    raise KeyError(name)


def add_instance(coll, leaf, colour, direction, offset, tags, smooth):
    D = bpy.data
    e = D.objects.new(f"render {leaf}" if not leaf.startswith("render") else leaf.replace("render ", "render ", 1), None)
    e.instance_type = "COLLECTION"
    e.instance_collection = D.collections[leaf]
    e.empty_display_size = 5
    e.location = offset
    e["grip_leaf"] = leaf
    m = e.modifiers.new(TAGS, "NODES"); m.node_group = tags
    set_input(m, "Colour", float(colour))
    set_input(m, "Layer direction", direction or Z)
    m = e.modifiers.new(SMOOTH, "NODES"); m.node_group = smooth
    set_input(m, "Angle", math.radians(SMOOTH_ANGLE))
    set_input(m, "Ignore Sharpness", True)
    coll.objects.link(e)
    return e


def build_material():
    """Override material for both render scenes. Colours are labelled RGB nodes, everything else
    (layer lines, wear, dirt, gloss variation) is procedural and can be tuned in the node tree."""
    D = bpy.data
    mat = D.materials.get(MATERIAL) or D.materials.new(MATERIAL)
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    for n in list(N):
        N.remove(n)

    def node(kind, x, y, label=None, **kw):
        n = N.new(kind); n.location = (x, y)
        if label:
            n.label = label
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def op(o, a, b=None, x=0, y=0, label=None):
        n = node("ShaderNodeMath", x, y, label, operation=o)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]

    def mix_col(fac, a, b, x, y, blend="MIX", label=None):
        n = node("ShaderNodeMix", x, y, label, data_type="RGBA", blend_type=blend)
        L.new(fac, n.inputs["Factor"]) if not isinstance(fac, float) else setattr(n.inputs["Factor"], "default_value", fac)
        for sock, v in (("A", a), ("B", b)):
            s = n.inputs[sock] if sock not in ("A", "B") else [i for i in n.inputs if i.name == sock and i.type == "RGBA"][0]
            if isinstance(v, tuple):
                s.default_value = v
            else:
                L.new(v, s)
        return [o for o in n.outputs if o.type == "RGBA"][0]

    out = node("ShaderNodeOutputMaterial", 1700, 0)
    bsdf = node("ShaderNodeBsdfPrincipled", 1400, 0)
    L.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Specular IOR Level"].default_value = 0.5
    bsdf.inputs["Coat Weight"].default_value = 0.0

    idx = node("ShaderNodeAttribute", -1500, 400, attribute_type="GEOMETRY", attribute_name="grip_color").outputs["Fac"]

    # base colour: one labelled RGB node per colour index, picked by thresholds
    col = None
    for i, (label, rgb) in enumerate(COLOURS):
        if label == "unused":
            continue
        rgbn = node("ShaderNodeRGB", -1300, 700 - 110 * i, label)
        rgbn.outputs[0].default_value = (*rgb, 1.0)
        if col is None:
            col = rgbn.outputs[0]
        else:
            col = mix_col(op("GREATER_THAN", idx, i - 0.5, -1100, 700 - 110 * i), col, rgbn.outputs[0], -900, 700 - 110 * i)

    printed = op("LESS_THAN", idx, 2.5, -1100, -100, "printed parts")

    # dirt: darker in crevices (AO) plus faint blotchy grime, printed parts only
    ao = node("ShaderNodeAmbientOcclusion", -1100, 250, "dirt: crevices")
    ao.samples = 8; ao.inputs["Distance"].default_value = 2.0
    pos = node("ShaderNodeNewGeometry", -1400, 0, "maps in mm (world position)")
    grime = node("ShaderNodeTexNoise", -1100, 50, "dirt: grime")
    L.new(pos.outputs["Position"], grime.inputs["Vector"])
    grime.inputs["Scale"].default_value = 0.025; grime.inputs["Detail"].default_value = 2.0
    grime.inputs["Distortion"].default_value = 0.6
    grime_m = op("MULTIPLY", op("SUBTRACT", 1.0, ao.outputs["AO"], -900, 250), 0.6, -750, 250)
    grime.inputs["Roughness"].default_value = 0.5
    # smudges on open flat faces too (AO alone leaves big flat tops clean)
    grime_n = op("MULTIPLY", op("SUBTRACT", grime.outputs["Fac"], 0.45, -900, 50), 0.5, -750, 50)
    dirt = op("MINIMUM", op("ADD", grime_m, op("MAXIMUM", grime_n, 0.0, -600, 50), -450, 150), 0.55, -300, 150, "dirt amount")
    dirt = op("MULTIPLY", dirt, printed, -150, 150)
    dirty = mix_col(dirt, col, (0.035, 0.03, 0.025, 1.0), -100, 450, "MULTIPLY", "dirt tint")
    L.new(dirty, bsdf.inputs["Base Color"])

    # roughness map: printed plastic 0.38-0.5 with smudges, board parts smoother
    rmap = node("ShaderNodeTexNoise", -1100, -300, "gloss variation")
    L.new(pos.outputs["Position"], rmap.inputs["Vector"])
    rmap.inputs["Scale"].default_value = 0.04; rmap.inputs["Detail"].default_value = 3.0
    rmap.inputs["Roughness"].default_value = 0.5; rmap.inputs["Distortion"].default_value = 0.8
    rough = op("ADD", 0.1, op("MULTIPLY", rmap.outputs["Fac"], 0.4, -900, -300), -750, -300)
    # handled patches: small glossy rubbed spots and duller dusty spots on top of that
    wear = node("ShaderNodeTexNoise", -1100, -520, "reflection map: rubbed / dusty spots")
    L.new(pos.outputs["Position"], wear.inputs["Vector"])
    wear.inputs["Scale"].default_value = 0.012; wear.inputs["Detail"].default_value = 2.0
    wear.inputs["Roughness"].default_value = 0.5
    rough = op("ADD", rough, op("MULTIPLY", op("SUBTRACT", wear.outputs["Fac"], 0.5, -900, -520), 0.3, -750, -520), -600, -420)
    rough = op("ADD", rough, op("MULTIPLY", dirt, 0.25, -600, -250), -450, -300)   # dirt is duller
    board = op("GREATER_THAN", idx, 3.5, -600, -420)
    rough = op("SUBTRACT", rough, op("MULTIPLY", board, 0.12, -450, -420), -300, -300)
    rough = op("MAXIMUM", rough, 0.12, -150, -300)
    L.new(rough, bsdf.inputs["Roughness"])
    # reflection strength follows the same map: glossy spots reflect more
    # board parts reflect less: in shadow their dark green/black otherwise turns into a grey sky reflection
    spec = op("SUBTRACT", 0.9, op("MULTIPLY", rough, 0.8, -150, -450), 0, -450, "reflection strength")
    spec = op("MULTIPLY", spec, op("SUBTRACT", 1.0, op("MULTIPLY", board, BOARD_REFLECTION_CUT, -150, -550), 0, -550), 150, -450)
    L.new(spec, bsdf.inputs["Specular IOR Level"])

    # LEDs glow
    glow = op("GREATER_THAN", idx, 5.5, 900, -150)
    L.new(op("MULTIPLY", glow, LED_STRENGTH, 1100, -150, "LED strength"), bsdf.inputs["Emission Strength"])
    bsdf.inputs["Emission Color"].default_value = (*COLOURS[6][1], 1.0)

    # layer lines: rounded beads every LAYER_HEIGHT along grip_layer_dir, with slow wander and
    # per-layer strength jitter so the print looks real
    geo = node("ShaderNodeNewGeometry", -1500, -700)
    ldir = node("ShaderNodeAttribute", -1500, -900, attribute_type="GEOMETRY", attribute_name="grip_layer_dir")
    dot = node("ShaderNodeVectorMath", -1300, -750, operation="DOT_PRODUCT")
    L.new(geo.outputs["Position"], dot.inputs[0]); L.new(ldir.outputs["Vector"], dot.inputs[1])
    wob = node("ShaderNodeTexNoise", -1300, -950, "layer wander")
    wob.inputs["Scale"].default_value = 0.08; wob.inputs["Detail"].default_value = 3.0
    L.new(geo.outputs["Position"], wob.inputs["Vector"])
    coord = op("ADD", dot.outputs["Value"], op("MULTIPLY", op("SUBTRACT", wob.outputs["Fac"], 0.5, -1100, -950), LAYER_WOBBLE, -950, -950), -800, -750)
    def lines(c, width, x, y, name, wander_scale, wander_mm, swell_scale):
        """Rounded extrusion lines every `width` along coordinate c. Each line is numbered and seeds its own
        4D noise, so every line drifts sideways, swells/thins and has its own strength on its own."""
        k = op("FLOOR", op("DIVIDE", c, width, x, y), None, x + 150, y, name + " line number")
        seed = op("MULTIPLY", k, 7.31, x + 300, y)
        def noise4(scale, offset, yy, label):
            n = node("ShaderNodeTexNoise", x + 450, yy, label, noise_dimensions="4D")
            n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = 1.5
            L.new(geo.outputs["Position"], n.inputs["Vector"])
            L.new(op("ADD", seed, offset, x + 300, yy), n.inputs["W"])
            return op("SUBTRACT", n.outputs["Fac"], 0.5, x + 600, yy)
        drift = op("MULTIPLY", noise4(wander_scale, 0.0, y - 150, name + " line wander"), 2 * wander_mm * LINE_IRREGULARITY, x + 750, y - 150)
        cc = op("ADD", c, drift, x + 900, y - 150)
        bead = op("SQRT", op("ABSOLUTE", op("SINE", op("MULTIPLY", cc, math.pi / width, x + 1050, y), None, x + 1200, y),
                             None, x + 1350, y), None, x + 1500, y)
        swell = op("ADD", 1.0, op("MULTIPLY", noise4(swell_scale, 50.0, y - 300, name + " line swell"),
                                  2 * LINE_SWELL * LINE_IRREGULARITY, x + 750, y - 300), x + 900, y - 300)
        wn = node("ShaderNodeTexWhiteNoise", x + 450, y - 450, name + " line strength", noise_dimensions="1D")
        L.new(seed, wn.inputs["W"])
        strength = op("ADD", 1.0 - 0.25 * LINE_IRREGULARITY, op("MULTIPLY", wn.outputs["Value"], 0.5 * LINE_IRREGULARITY, x + 600, y - 450), x + 750, y - 450)
        return op("MULTIPLY", op("MULTIPLY", bead, swell, x + 1650, y), strength, x + 1800, y, name + " lines")

    bead = lines(coord, LAYER_HEIGHT, -2400, -300, "layer", 3.0, LINE_WANDER, 1.3)
    jit = node("ShaderNodeTexNoise", -500, -950, "layer jitter", noise_dimensions="1D")
    jit.inputs["Scale"].default_value = 1.6
    L.new(coord, jit.inputs["W"])
    amp = op("ADD", 0.8, op("MULTIPLY", jit.outputs["Fac"], 0.4, -300, -950), -150, -950)
    height = op("MULTIPLY", bead, amp, 0, -800)
    # top skin: faces that look along the layer direction show the diagonal top-infill lines
    tn = node("ShaderNodeVectorMath", -1300, -1150, operation="DOT_PRODUCT")
    L.new(geo.outputs["True Normal"], tn.inputs[0]); L.new(ldir.outputs["Vector"], tn.inputs[1])
    top = op("GREATER_THAN", op("ABSOLUTE", tn.outputs["Value"], None, -1100, -1150), 0.985, -950, -1150, "top skin faces")
    diag = node("ShaderNodeVectorMath", -1300, -1350, operation="CROSS_PRODUCT")
    L.new(ldir.outputs["Vector"], diag.inputs[0]); diag.inputs[1].default_value = (0.7071, 0.7071, 0.0)
    dn = node("ShaderNodeVectorMath", -1100, -1350, operation="NORMALIZE")
    L.new(diag.outputs["Vector"], dn.inputs[0])
    dd = node("ShaderNodeVectorMath", -950, -1350, operation="DOT_PRODUCT")
    L.new(geo.outputs["Position"], dd.inputs[0]); L.new(dn.outputs["Vector"], dd.inputs[1])
    if TOP_PATTERN == "hilbert":
        skin = hilbert_infill(node, op, L, geo, ldir)
    else:
        skin = lines(dd.outputs["Value"], TOP_LINE_WIDTH, -2400, -1500, "top", 1.2, 1.5 * LINE_WANDER, 0.8)
    if TOP_WALLS > 0:
        skin = mix_walls(node, op, L, geo, ldir, top, skin,
                         lambda d, x, y: lines(d, TOP_LINE_WIDTH, x, y, "wall", 1.2, 1.5 * LINE_WANDER, 0.8))
    skin = op("MULTIPLY", skin, TOP_LINE_STRENGTH, -200, -1350, "top skin strength")
    height = op("ADD", op("MULTIPLY", height, op("SUBTRACT", 1.0, top, -200, -1150), 150, -900),
                op("MULTIPLY", skin, top, 0, -1250), 300, -900)
    bump = node("ShaderNodeBump", 900, -600, "layer lines")
    bump.inputs["Distance"].default_value = 0.035
    L.new(printed, bump.inputs["Strength"])
    L.new(height, bump.inputs["Height"])
    L.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    add_edge_rounding(mat)
    return mat


def hilbert_infill(node, op, L, geo, ldir):
    """Top infill as a Hilbert curve, like the slicers' "Hilbert curve" top pattern. The top plane is cut
    into cells of one line width; each cell's place on the curve (d) is worked out with the classic bit
    loop, unrolled into math nodes, and so are the cells before and after it. The line runs from the
    cell centre towards those two neighbours, and the distance to it draws a rounded bead."""
    X0, Y0, k = -9000, -2600, [0]
    def o(oper, a, b=None, label=None):
        k[0] += 1
        return op(oper, a, b, X0 + (k[0] % 48) * 150, Y0 - (k[0] // 48) * 110, label)
    def vnode(oper, a, b, label=None):
        k[0] += 1
        n = node("ShaderNodeVectorMath", X0 + (k[0] % 48) * 150, Y0 - (k[0] // 48) * 110, label, operation=oper)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, tuple):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n
    n_cells = 2 ** HILBERT_ORDER
    w = TOP_LINE_WIDTH
    # two axes in the top plane, a little noise so the lines are not ruler straight
    u = vnode("NORMALIZE", vnode("CROSS_PRODUCT", ldir.outputs["Vector"], (0.0, 1.0, 0.0)).outputs["Vector"], None)
    v = vnode("CROSS_PRODUCT", ldir.outputs["Vector"], u.outputs["Vector"])
    warp = node("ShaderNodeTexNoise", X0 - 300, Y0, "hilbert wander")
    warp.inputs["Scale"].default_value = 1.2; warp.inputs["Detail"].default_value = 1.5
    L.new(geo.outputs["Position"], warp.inputs["Vector"])
    sep = node("ShaderNodeSeparateColor", X0 - 150, Y0); L.new(warp.outputs["Color"], sep.inputs[0])
    wander = 1.5 * LINE_WANDER * LINE_IRREGULARITY * 2 / w
    fx = o("ADD", o("ADD", o("DIVIDE", vnode("DOT_PRODUCT", geo.outputs["Position"], u.outputs["Vector"]).outputs["Value"], w),
                    o("MULTIPLY", o("SUBTRACT", sep.outputs[0], 0.5), wander)), n_cells / 2, "hilbert x (cells)")
    fy = o("ADD", o("ADD", o("DIVIDE", vnode("DOT_PRODUCT", geo.outputs["Position"], v.outputs["Vector"]).outputs["Value"], w),
                    o("MULTIPLY", o("SUBTRACT", sep.outputs[1], 0.5), wander)), n_cells / 2, "hilbert y (cells)")
    ix = o("FLOORED_MODULO", o("FLOOR", fx), n_cells)
    iy = o("FLOORED_MODULO", o("FLOOR", fy), n_cells)
    def bit(a, s):
        return o("FLOORED_MODULO", o("FLOOR", o("DIVIDE", a, s)), 2)
    def xor(a, b):
        return o("SUBTRACT", o("ADD", a, b), o("MULTIPLY", o("MULTIPLY", a, b), 2))
    def rot(size, x, y, rx, ry):
        """if ry == 0: (if rx == 1: mirror both) then swap x and y."""
        f = o("SUBTRACT", 1.0, ry)
        g = o("MULTIPLY", f, rx)
        x1 = o("ADD", x, o("MULTIPLY", g, o("SUBTRACT", size - 1, o("MULTIPLY", x, 2))))
        y1 = o("ADD", y, o("MULTIPLY", g, o("SUBTRACT", size - 1, o("MULTIPLY", y, 2))))
        return o("ADD", x1, o("MULTIPLY", f, o("SUBTRACT", y1, x1))), o("ADD", y1, o("MULTIPLY", f, o("SUBTRACT", x1, y1)))
    # cell -> place on the curve
    x, y, d = ix, iy, None
    s = n_cells // 2
    while s >= 1:
        rx, ry = bit(x, s), bit(y, s)
        term = o("MULTIPLY", o("SUBTRACT", o("ADD", o("MULTIPLY", rx, 3), ry), o("MULTIPLY", o("MULTIPLY", rx, ry), 2)), s * s)
        d = term if d is None else o("ADD", d, term)
        if s > 1:
            x, y = rot(n_cells, x, y, rx, ry)
        s //= 2
    # place on the curve -> cell, for the cells before and after this one
    def d2xy(t):
        x = y = 0.0
        s = 1
        while s < n_cells:
            rx = bit(t, 2)
            ry = xor(o("FLOORED_MODULO", t, 2), rx)
            if s > 1:
                x, y = rot(s, x, y, rx, ry)
            x = o("ADD", x, o("MULTIPLY", rx, s)) if s > 1 else o("MULTIPLY", rx, s)
            y = o("ADD", y, o("MULTIPLY", ry, s)) if s > 1 else o("MULTIPLY", ry, s)
            t = o("FLOOR", o("DIVIDE", t, 4))
            s *= 2
        return x, y
    lx = o("SUBTRACT", o("FRACT", fx), 0.5)    # position inside the cell, centre = 0
    ly = o("SUBTRACT", o("FRACT", fy), 0.5)
    dist = None
    for nd in (o("MAXIMUM", o("SUBTRACT", d, 1), 0), o("MINIMUM", o("ADD", d, 1), n_cells * n_cells - 1)):
        nx, ny = d2xy(nd)
        ex = o("MULTIPLY", o("SUBTRACT", nx, ix), 0.5)   # half step towards the neighbour cell
        ey = o("MULTIPLY", o("SUBTRACT", ny, iy), 0.5)
        t = o("MULTIPLY", o("ADD", o("MULTIPLY", lx, ex), o("MULTIPLY", ly, ey)), 4.0)
        t = o("MINIMUM", o("MAXIMUM", t, 0.0), 1.0)
        dx = o("SUBTRACT", lx, o("MULTIPLY", t, ex))
        dy = o("SUBTRACT", ly, o("MULTIPLY", t, ey))
        di = o("SQRT", o("ADD", o("MULTIPLY", dx, dx), o("MULTIPLY", dy, dy)))
        dist = di if dist is None else o("MINIMUM", dist, di)
    bead = o("SQRT", o("ABSOLUTE", o("COSINE", o("MULTIPLY", o("MINIMUM", dist, 0.5), math.pi))))
    # each stretch of 16 cells along the curve gets its own strength, like real lines do
    wn = node("ShaderNodeTexWhiteNoise", X0 + 7200, Y0, "hilbert line strength", noise_dimensions="1D")
    L.new(o("FLOOR", o("DIVIDE", d, 16)), wn.inputs["W"])
    strength = o("ADD", 1.0 - 0.25 * LINE_IRREGULARITY, o("MULTIPLY", wn.outputs["Value"], 0.5 * LINE_IRREGULARITY))
    return o("MULTIPLY", bead, strength, "hilbert top fill")


def mix_walls(node, op, L, geo, ldir, top, infill, wall_lines):
    """Perimeter walls on top skins, without extra geometry or stored data: from just under the top
    surface, TOP_WALL_RAYS short sideways Raycasts (same object only) find the distance to the nearest
    outline or hole. Within TOP_WALLS line widths that distance draws lines that follow the outline,
    further in the diagonal infill stays. Rays get zero length off the top skins, so they cost nothing there."""
    reach = (TOP_WALLS + 0.6) * TOP_LINE_WIDTH
    x, y = -1500, -1700
    inside = node("ShaderNodeVectorMath", x, y, operation="SCALE")       # step 0.1 mm into the part
    L.new(geo.outputs["True Normal"], inside.inputs[0]); inside.inputs["Scale"].default_value = -0.1
    start = node("ShaderNodeVectorMath", x + 150, y, operation="ADD")
    L.new(geo.outputs["Position"], start.inputs[0]); L.new(inside.outputs["Vector"], start.inputs[1])
    u = node("ShaderNodeVectorMath", x, y - 150, operation="CROSS_PRODUCT")  # two axes in the layer plane
    L.new(ldir.outputs["Vector"], u.inputs[0]); u.inputs[1].default_value = (0.267, 0.535, 0.802)
    un = node("ShaderNodeVectorMath", x + 150, y - 150, operation="NORMALIZE"); L.new(u.outputs["Vector"], un.inputs[0])
    v = node("ShaderNodeVectorMath", x + 300, y - 150, operation="CROSS_PRODUCT")
    L.new(ldir.outputs["Vector"], v.inputs[0]); L.new(un.outputs["Vector"], v.inputs[1])
    length = op("MULTIPLY", top, reach, x + 300, y, "wall ray length")
    dist = None
    for i in range(TOP_WALL_RAYS):
        a = 2 * math.pi * i / TOP_WALL_RAYS
        yy = y - 350 - i * 200
        cu = node("ShaderNodeVectorMath", x + 450, yy, operation="SCALE"); L.new(un.outputs["Vector"], cu.inputs[0])
        cu.inputs["Scale"].default_value = math.cos(a)
        sv = node("ShaderNodeVectorMath", x + 450, yy - 100, operation="SCALE"); L.new(v.outputs["Vector"], sv.inputs[0])
        sv.inputs["Scale"].default_value = math.sin(a)
        d = node("ShaderNodeVectorMath", x + 600, yy, operation="ADD")
        L.new(cu.outputs["Vector"], d.inputs[0]); L.new(sv.outputs["Vector"], d.inputs[1])
        ray = node("ShaderNodeRaycast", x + 750, yy, only_local=True)
        L.new(start.outputs["Vector"], ray.inputs["Position"]); L.new(d.outputs["Vector"], ray.inputs["Direction"])
        L.new(length, ray.inputs["Length"])
        miss = op("SUBTRACT", 1.0, ray.outputs["Is Hit"], x + 950, yy - 100)
        di = op("ADD", op("MULTIPLY", ray.outputs["Hit Distance"], ray.outputs["Is Hit"], x + 950, yy),
                op("MULTIPLY", miss, reach, x + 1100, yy - 100), x + 1250, yy)
        dist = di if dist is None else op("MINIMUM", dist, di, x + 1400, yy)
    walls = wall_lines(dist, x + 1550, y - 300)
    in_wall = op("LESS_THAN", dist, TOP_WALLS * TOP_LINE_WIDTH, x + 1700, y - 450, "inside walls")
    return op("ADD", op("MULTIPLY", walls, in_wall, x + 2150, y - 300),
              op("MULTIPLY", infill, op("SUBTRACT", 1.0, in_wall, x + 2000, y - 450), x + 2150, y - 450), x + 2300, y - 350, "walls + infill")


def add_edge_rounding(mat):
    """Printed parts have no knife-sharp edges: a Bevel node rounds the shading of every edge by
    EDGE_ROUNDING mm (the mesh is not changed, the silhouette stays as it is). It feeds the layer-line
    bump, so the lines sit on the rounded surface. Safe to run again."""
    N, L = mat.node_tree.nodes, mat.node_tree.links
    bump = next(n for n in N if n.bl_idname == "ShaderNodeBump" and n.label == "layer lines")
    old = N.get("edge rounding")
    if old:
        N.remove(old)
    if EDGE_ROUNDING <= 0:
        return
    bev = N.new("ShaderNodeBevel"); bev.name = bev.label = "edge rounding"
    bev.location = (bump.location.x - 250, bump.location.y - 250)
    bev.samples = 8
    bev.inputs["Radius"].default_value = EDGE_ROUNDING
    L.new(bev.outputs["Normal"], bump.inputs["Normal"])


def leaf_bounds(D, names):
    """Bounding box of the evaluated objects in the given collections."""
    dg = bpy.context.evaluated_depsgraph_get()
    lo = Vector((1e9, 1e9, 1e9)); hi = -lo
    for n in names:
        for o in D.collections[n].all_objects:
            if o.type != "MESH":
                continue
            ev = o.evaluated_get(dg)
            for c in ev.bound_box:
                p = ev.matrix_world @ Vector(c)
                lo = Vector(map(min, lo, p)); hi = Vector(map(max, hi, p))
    return lo, hi


def frame(cam, sc, lo, hi, direction, margin=1.12):
    direction = direction.normalized()
    center = (lo + hi) / 2
    rot = (-direction).to_track_quat("-Z", "Y")
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = rot
    aspect = sc.render.resolution_x / sc.render.resolution_y
    tan_x = (cam.data.sensor_width / 2) / cam.data.lens
    tan_y = tan_x / aspect
    inv = rot.to_matrix().transposed()
    dist = 0.0
    for c in itertools.product(*zip(lo, hi)):
        p = inv @ (Vector(c) - center)
        dist = max(dist, p.z + abs(p.x) * margin / tan_x, p.z + abs(p.y) * margin / tan_y)
    cam.location = center + direction * dist
    cam.rotation_mode = "XYZ"


def render_settings(sc):
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    cy.device = "GPU"
    cy.samples = 160
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.015
    cy.adaptive_min_samples = 24
    cy.use_denoising = True
    try:
        cy.denoiser = "OPTIX"            # NVIDIA GPU denoiser; OpenImageDenoise where OptiX is missing
    except TypeError:
        cy.denoiser = "OPENIMAGEDENOISE"
    cy.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    cy.denoising_prefilter = "ACCURATE"
    cy.max_bounces = 8
    cy.diffuse_bounces = 3
    cy.glossy_bounces = 3
    cy.transmission_bounces = 4
    cy.transparent_max_bounces = 8
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.blur_glossy = 1.0
    cy.use_light_tree = True
    sc.render.use_persistent_data = True     # keep the scene on the GPU between views
    sc.render.resolution_x, sc.render.resolution_y = 1600, 1200
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = True        # PNG with alpha; the gallery adds the backdrop
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "AgX"
    looks = [i.identifier for i in sc.view_settings.bl_rna.properties["look"].enum_items]
    for want in ("AgX - Punchy", "AgX - Medium High Contrast", "AgX - Base Contrast"):
        if want in looks:
            sc.view_settings.look = want
            break
    sc.view_settings.exposure = 0.0


def light_center(D):
    """Controller centre, from the top and front cameras setup made (world origin before that)."""
    top, front = D.objects.get("render cam top"), D.objects.get("render cam front")
    if top and front:
        return Vector((top.location.x, top.location.y, front.location.z))
    return Vector((0, 0, 0))


def rebuild_stage(D):
    """Rebuild lights and world in an already set-up file (both render scenes)."""
    stage, world = build_stage(D)
    for name in (SCENE, EXPLODED):
        sc = D.scenes.get(name)
        if sc:
            sc.world = world
            if stage.name not in sc.collection.children:
                sc.collection.children.link(stage)
    return stage, world


def build_stage(D):
    """Lights and world (no floor), shared by both render scenes."""
    clear_collection(STAGE)
    stage = D.collections.new(STAGE)
    world = D.worlds.get("render world") or D.worlds.new("render world")
    world.use_nodes = True
    nt = world.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    bg = nt.nodes.new("ShaderNodeBackground"); bg.location = (0, 0)
    sky = nt.nodes.new("ShaderNodeTexGradient"); sky.location = (-500, 0); sky.label = "soft studio: bright top, darker below"
    coord = nt.nodes.new("ShaderNodeTexCoord"); coord.location = (-900, 0)
    sep = nt.nodes.new("ShaderNodeMapping"); sep.location = (-700, 0)
    sep.inputs["Rotation"].default_value = (0, math.radians(-90), 0)   # gradient along Z
    ramp = nt.nodes.new("ShaderNodeValToRGB"); ramp.location = (-300, 0)
    ramp.color_ramp.elements[0].color = (0.35, 0.36, 0.38, 1)
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1)
    out = nt.nodes.new("ShaderNodeOutputWorld"); out.location = (250, 0)
    nt.links.new(coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Vector"], sky.inputs["Vector"])
    nt.links.new(sky.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = WORLD_STRENGTH
    nt.links.new(bg.outputs[0], out.inputs["Surface"])

    # studio lights: big soft area lights give the curved grips smooth light-to-dark gradients
    c = light_center(D)
    def area(name, direction, dist, w, h, radiance, color, spin=0.0):
        d = Vector(direction).normalized()
        ld = D.lights.new(name, "AREA")
        ld.shape = "RECTANGLE"; ld.size = w; ld.size_y = h
        ld.energy = 2.0 * radiance * math.pi * w * h      # same scale as the softboxes below
        ld.color = color
        lo = D.objects.new(name, ld)
        lo.location = c + d * dist
        q = (-d).to_track_quat("-Z", "Y")
        lo.rotation_euler = q.to_euler()
        lo.rotation_euler.rotate_axis("Z", math.radians(spin))
        lo.visible_camera = False
        stage.objects.link(lo)
        return lo
    for name, direction, dist, w, h, radiance, color in LIGHTS:
        area(name, direction, dist, w, h, radiance, color)
    for name, direction, energy, angle, color in SUNS:
        ld = D.lights.new(name, "SUN")
        ld.energy = energy; ld.angle = math.radians(angle); ld.color = color
        lo = D.objects.new(name, ld)
        lo.rotation_euler = (-Vector(direction).normalized()).to_track_quat("-Z", "Y").to_euler()
        stage.objects.link(lo)
    # softboxes: seen only in reflections, so flat faces show a gloss gradient instead of a flat colour
    # placed where the views' mirror rays off the top face go (behind and above), aimed at the controller
    for name, loc, w, h in [
        ("render softbox back", (260, 360, 420), 500, 160),
        ("render softbox top", (110, 0, 600), 140, 600),
        ("render softbox side", (700, 100, 250), 200, 500),
    ]:
        ld = D.lights.new(name, "AREA")
        ld.shape = "RECTANGLE"; ld.size = w; ld.size_y = h
        ld.energy = 5.0 * math.pi * w * h       # about radiance 2.5: a bright strip in reflections
        lo = D.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        lo.visible_camera = False; lo.visible_diffuse = False
        lo.visible_transmission = False; lo.visible_volume_scatter = False
        stage.objects.link(lo)
    D.objects["render under"].hide_render = True
    return stage, world


def led_lights(D):
    """One small point light in each LED, so its light shaft glows like a real one.
    Rebuilt per variant (the board can move between controllers)."""
    name = "render led lights"
    coll = D.collections.get(name)
    if coll is None:
        coll = D.collections.new(name)
        D.collections[STAGE].children.link(coll)
    for o in list(coll.objects):
        ld = o.data
        D.objects.remove(o)
        if ld.users == 0:
            D.lights.remove(ld)
    if LED_LIGHT_POWER <= 0:
        return 0
    dg = bpy.context.evaluated_depsgraph_get()
    centres = []
    for leaf, colour, *_ in LEAVES:
        if colour >= 0:
            continue
        for o in D.collections[leaf].all_objects:
            if o.type != "MESH":
                continue
            ev = o.evaluated_get(dg)
            me = ev.to_mesh()
            mats = [m.name.lower() if m else "" for m in me.materials]
            for poly in me.polygons:
                if poly.material_index < len(mats) and mats[poly.material_index].startswith("led"):
                    centres.append(ev.matrix_world @ poly.center)
            ev.to_mesh_clear()
    clusters = []   # [sum, count]
    for c in centres:
        for cl in clusters:
            if (cl[0] / cl[1] - c).length < 2.0:
                cl[0] += c; cl[1] += 1
                break
        else:
            clusters.append([c.copy(), 1])
    for i, (total, n) in enumerate(clusters):
        ld = D.lights.new(f"render led {i}", "POINT")
        ld.energy = LED_LIGHT_POWER; ld.shadow_soft_size = LED_LIGHT_RADIUS
        ld.color = COLOURS[6][1]
        lo = D.objects.new(f"render led {i}", ld)
        lo.location = total / n + Vector((0, 0, 0.5))
        lo.visible_camera = False
        coll.objects.link(lo)
    return len(clusters)


def setup():
    bpy.ops.wm.open_mainfile(filepath=BLEND, load_ui=True)
    D = bpy.data
    # fonts by relative path, so other machines and headless runs find them
    for f in D.fonts:
        for fname in ("Rubik-Bold.ttf", "Amiri-Bold.ttf"):
            if f.filepath.replace("\\\\", "/").endswith(fname):
                f.filepath = "//fonts/" + fname

    for name in (SCENE, EXPLODED):
        if name in D.scenes:
            D.scenes.remove(D.scenes[name])
    for name in (PARTS, EXPLODED_PARTS):
        clear_collection(name)
    # old cameras: without this every setup adds "render cam <view>.001" and the render keeps
    # using the first, stale "render cam <view>"
    for o in [o for o in D.objects if o.name.startswith("render cam ")]:
        D.objects.remove(o)
    for c in [c for c in D.cameras if c.name.startswith("render cam ") and c.users == 0]:
        D.cameras.remove(c)
    for t in TRIGGERS:
        c = D.collections.get(f"render trigger {t}") or D.collections.new(f"render trigger {t}")
        if D.objects[t].name not in c.objects:
            c.objects.link(D.objects[t])
    stage, world = build_stage(D)
    tags, smooth = tags_group(), smooth_group()
    mat = build_material()

    scenes = {}
    for name, coll_name, exploded in ((SCENE, PARTS, False), (EXPLODED, EXPLODED_PARTS, True)):
        sc = get_scene(name)
        render_settings(sc)
        sc.world = world
        sc.collection.children.link(stage)
        coll = D.collections.new(coll_name)
        sc.collection.children.link(coll)
        for leaf, colour, direction, offset in LEAVES:
            off = offset if exploded else (0, 0, PARTING_GAP if leaf == "case top" else 0)
            add_instance(coll, leaf, colour, direction, off, tags, smooth)
        sc.view_layers[0].material_override = mat
        scenes[name] = sc

    print("LED lights:", led_lights(D), flush=True)
    # cameras, framed on the controller as it is in the file now; move them freely afterwards
    lo, hi = leaf_bounds(D, [l[0] for l in LEAVES])
    for view in VIEWS:
        make_camera(D, scenes[EXPLODED] if view == "exploded" else scenes[SCENE], view, lo, hi)
    build_case_bake(D)
    bpy.ops.wm.save_mainfile(filepath=BLEND)
    print("SETUP DONE: scenes", SCENE, "and", EXPLODED, "saved in", BLEND, flush=True)


def make_camera(D, sc, view, lo, hi):
        d = VIEWS[view]
        cd = D.cameras.new(f"render cam {view}")
        cd.lens = 70; cd.sensor_width = 36; cd.clip_start = 1; cd.clip_end = 20000
        cam = D.objects.new(f"render cam {view}", cd)
        stage_cams = D.collections.get(f"{sc.name} cameras") or D.collections.new(f"{sc.name} cameras")
        if stage_cams.name not in sc.collection.children:
            sc.collection.children.link(stage_cams)
        stage_cams.objects.link(cam)
        if view == "detail":
            target = Vector((lo.x + 0.3 * (hi.x - lo.x), lo.y + 0.45 * (hi.y - lo.y), hi.z - 0.15 * (hi.z - lo.z)))
            dd = Vector((-0.55, -0.6, 1.0)).normalized()
            cam.rotation_euler = (-dd).to_track_quat("-Z", "Y").to_euler()
            cam.location = target + dd * 230
        elif view == "exploded":
            # frame the real pulled-apart layout: each part's own bounds moved by its offset
            elo = Vector((1e9, 1e9, 1e9)); ehi = -elo
            for leaf, _, _, off in LEAVES:
                if not any(o.type == "MESH" for o in D.collections[leaf].all_objects):
                    continue
                plo, phi = leaf_bounds(D, [leaf])
                elo = Vector(map(min, elo, plo + Vector(off))); ehi = Vector(map(max, ehi, phi + Vector(off)))
            frame(cam, sc, elo, ehi, d, margin=1.08)
        else:
            frame(cam, sc, lo, hi, d)
        if view == "three_quarter" or view == "exploded":
            sc.camera = cam


def turn_image(path):
    """Turn a rendered PNG 180 degrees in place."""
    import numpy as np
    img = bpy.data.images.load(path)
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    img.pixels.foreach_set(px.reshape(h, w, 4)[::-1, ::-1].ravel())
    img.save()
    bpy.data.images.remove(img)


# ---------------------------------------------------------------- render

def largest_flat_normal(o):
    """World normal of the biggest flat area of a part: the face it is printed on."""
    dg = bpy.context.evaluated_depsgraph_get()
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    bins = {}
    m3 = ev.matrix_world.to_3x3()
    for poly in me.polygons:
        n = (m3 @ poly.normal).normalized()
        k = tuple(round(c * 25) for c in n)
        a, v = bins.get(k, (0.0, Vector()))
        bins[k] = (a + poly.area, v + n * poly.area)
    ev.to_mesh_clear()
    if not bins:
        return Vector(Z)
    return max(bins.values(), key=lambda t: t[0])[1].normalized()


def enable_gpu():
    prefs = bpy.context.preferences
    prefs.use_preferences_save = False
    cp = prefs.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            cp.compute_device_type = kind
        except TypeError:
            continue
        cp.get_devices()
        devs = [d for d in cp.devices if d.type == kind]
        if devs:
            for d in cp.devices:
                d.use = d.type == kind
            print("GPU:", kind, [d.name for d in devs], flush=True)
            return kind
    return None


SHOW = "show"           # override "show / <part>": true shows that part in the render scenes
ORIGINAL = {}           # override path -> its value in Grip.blend, to put back before saving


def override_target(D, key):
    """(object, attribute) an override path names: "group / node / input" or "group / node" (a value node)."""
    parts = [p.strip() for p in key.split("/")]
    try:
        node = D.node_groups[parts[0]].nodes[parts[1]]
        if len(parts) == 3:
            return node.inputs[parts[2]], "default_value"
        if len(parts) == 2:
            attr = next(a for a in ("boolean", "integer", "string", "vector", "value") if hasattr(node, a))
            return node, attr
    except (KeyError, StopIteration):
        pass
    sys.exit(f"override {key!r}: not found in Grip.blend (node group / node / input)")


def set_override(D, key, value):
    if key.split("/")[0].strip() == SHOW:
        part = key.split("/", 1)[1].strip()
        for coll in (PARTS, EXPLODED_PARTS):
            for e in D.collections[coll].objects:
                if e.instance_collection and leaf_of(e) == part:
                    e.hide_render = e.hide_viewport = not value
        return
    obj, attr = override_target(D, key)
    ORIGINAL.setdefault(key, getattr(obj, attr))
    setattr(obj, attr, value)


def restore_overrides(D):
    """Put every value an override changed back to what Grip.blend had."""
    for key, value in ORIGINAL.items():
        obj, attr = override_target(D, key)
        setattr(obj, attr, value)
    ORIGINAL.clear()


def apply_variant(controller, v):
    D = bpy.data
    gp = D.node_groups["global"].nodes["global parameters"]
    gp.inputs["subdivision level"].default_value = SUBDIVISION
    gp.inputs["voxel resolution"].default_value = VOXEL_RESOLUTION
    for key, value in v["overrides"].items():
        set_override(D, key, value)


# ---------------------------------------------------------------- case bake
#
# Only the case top and bottom are heavy (booleans, hollow shell, lattice), so only they are baked,
# with Blender's own Bake nodes in the node group "case bake" (used once in "case"): one per variant, picked by
# an Index Switch from the global parameters, behind a "case bake" tick in the global parameters.
# Tick off: everything is live, as before. Tick on: the case comes from the bake of the variant the
# global parameters select (instant), or stays live where that bake does not exist yet. The bakes
# are files on disk (build/render/bakes/case/<object>/), never in Grip.blend.

CASE_TREE = "case"
CASE_MODIFIER = "bools"
CASE_OBJECTS = ("case_top", "case_bottom")
CASE_BAKE = "case bake"          # the tick, in the global parameters
CASE_FRAME = "CASE BAKE"        # the old layout (frame in "case"), removed by setup
CASE_GROUP = "case bake"         # node group with all the bake logic, and its node in "case"
CASE_BAKE_DIR = "//../build/render/bakes/case/"   # relative to blender/Grip.blend
CASE_SUBDIVISION = "very high"   # the case is baked once, so it gets the finest subdivision


def leaf_of(e):
    """The part collection an empty stands for (older files kept it while a bake replaced it)."""
    return e.get("grip_leaf") or e.instance_collection.name


def part_empties(D):
    for name in (PARTS, EXPLODED_PARTS):
        for e in D.collections[name].objects:
            if e.instance_collection:
                yield e


# How the case bake group reads an override in nodes, to show the bake of the variant the file is set to.
# path (any controller for dpad/abxy: the GripV / GripX / GripD in it is left out) -> {value: [(reader, output,
# expected bool)]}; a bool override reads the output as it is. Overrides with no reader (hollow top, top grid,
# show ...) are not matched.
GLOBALS = "global / global parameters / "
READERS = {
    GLOBALS + "variant": {"GripV": [("globals", "GripX layer", False), ("globals", "GripS layer", False)],
                          "GripX": [("globals", "GripX layer", True), ("globals", "GripD layer", False)],
                          "GripD": [("globals", "GripD layer", True)]},
    GLOBALS + "board": {"alpakka": [("globals", "OSUMGP layer", False)], "osumgp": [("globals", "OSUMGP layer", True)]},
    GLOBALS + "body type": {"standard": [("globals", "solid", True)], "hollow": [("globals", "hollow", True)]},
    GLOBALS + "pattern fill": {"none": [("globals", "indent", False), ("globals", "lattice", False)],
                               "indent": [("globals", "indent", True)], "lattice": [("globals", "lattice", True)]},
    GLOBALS + "stock bumpers": ("globals", "stock R1L1"),
    "dpad stick parameters / dpad stick parameters / dpad stick": ("dpad", "dpad stick"),
    "abxy parameters / abxy parameters / knob": ("cap", "knob"),
}
LAYER_WORD = re.compile(r"\bGrip[VXD] ")
NOT_MATCHED = (GLOBALS + "hollow top", "hollow parameters / top grid", "top face parameters / ", SHOW + " /")


def match_conditions(v):
    """[(reader, output, expected)] that pick this variant in nodes, and the override paths with no reader."""
    conds, unread = [], []
    for key, value in v["overrides"].items():
        reader = READERS.get(key) or READERS.get(LAYER_WORD.sub("", key))
        if isinstance(reader, tuple) and isinstance(value, bool):
            conds.append((*reader, value))
        elif isinstance(reader, dict) and value in reader:
            conds += reader[value]
        elif not any(n in key for n in NOT_MATCHED):
            unread.append(key)
    return conds, unread


def add_bool_global(D, name, description):
    """A tick in 'global parameters', passed through its bundle to 'global outputs'."""
    gp = D.node_groups["global parameters"]
    if name not in [i.name for i in gp.interface.items_tree if i.item_type == "SOCKET"]:
        sock = gp.interface.new_socket(name, in_out="INPUT", socket_type="NodeSocketBool")
        sock.default_value = False
        sock.description = description
    cb = next(n for n in gp.nodes if n.bl_idname == "NodeCombineBundle")
    if name not in cb.inputs:
        cb.bundle_items.new("BOOLEAN", name)
    if not cb.inputs[name].links:
        gi = next(n for n in gp.nodes if n.bl_idname == "NodeGroupInput")
        gp.links.new(gi.outputs[name], cb.inputs[name])
    go = D.node_groups["global outputs"]
    if name not in [i.name for i in go.interface.items_tree if i.item_type == "SOCKET"]:
        go.interface.new_socket(name, in_out="OUTPUT", socket_type="NodeSocketBool")
    sb = next(n for n in go.nodes if n.bl_idname == "NodeSeparateBundle")
    if name not in sb.outputs:
        sb.bundle_items.new("BOOLEAN", name)
    out = next(n for n in go.nodes if n.bl_idname == "NodeGroupOutput")
    if not out.inputs[name].links:
        go.links.new(sb.outputs[name], out.inputs[name])
    for n in D.node_groups["global"].nodes:    # the value the file starts with: off (live)
        if n.name == "global parameters":
            n.inputs[name].default_value = False


def build_case_bake(D):
    """All the case bake logic lives in one node group, "case bake" (geometry in, geometry out): one Bake
    node per variant in the variants files in one Index Switch, its index worked out from the file's current
    values (word position per group, like the variants are numbered), and the "case bake" tick that picks baked or live. The node group "case" only
    gets one group node in front of its Group Output. Run again after changing the variants: Bake nodes
    of new variants are added, those of variants that are gone removed, the others kept with their bakes."""
    add_bool_global(D, CASE_BAKE, "Use the baked case top and bottom (instant). Bake them with "
                    "tools/render/grip_render.py -bake. Off: live geometry nodes")
    t = D.node_groups[CASE_TREE]
    out = next(n for n in t.nodes if n.bl_idname == "NodeGroupOutput")
    use = t.nodes.get(CASE_GROUP)
    if not (use and use.bl_idname == "GeometryNodeGroup" and use.node_tree):
        # the live geometry: what feeds the output, past an older bake layout if there is one
        live = out.inputs[0].links[0].from_socket
        old = [n for n in t.nodes if n.name.startswith("case bake") or n.label == CASE_FRAME
               or (n.parent and n.parent.label == CASE_FRAME)]
        if live.node in old:                   # the old layout: live input of its "use" switch
            live = live.node.inputs[1].links[0].from_socket if live.node.inputs[1].links else live
        x0, y0 = out.location.x, out.location.y
        for n in old:
            t.nodes.remove(n)
        if CASE_GROUP in D.node_groups:
            D.node_groups.remove(D.node_groups[CASE_GROUP])
        T = D.node_groups.new(CASE_GROUP, "GeometryNodeTree")
        T.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        T.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        use = t.nodes.new("GeometryNodeGroup"); use.node_tree = T
        use.name = use.label = CASE_GROUP; use.location = (x0, y0)
        out.location = (x0 + 250, y0)
        t.links.new(live, use.inputs[0]); t.links.new(use.outputs[0], out.inputs[0])
    T = use.node_tree
    T.description = ("Baked case per variant (render). Bake: tools/render/grip_render.py -bake. Tick 'case bake' "
                     "in the global parameters to use the bakes: the variant whose values the file is set to is "
                     "shown, live when none matches. Off passes the live case")

    names = ["case bake " + v["name"] for c in VARIANTS for v in VARIANTS[c]]
    bakes = {n.name: n for n in T.nodes if n.bl_idname == "GeometryNodeBake"}
    for n in list(T.nodes):                    # everything but the Bake nodes that still have a variant
        if n.name not in names or n.bl_idname != "GeometryNodeBake":
            T.nodes.remove(n)

    W, H = 200, 160                            # grid: one column / row per node

    def node(kind, name, x, y, tree=None, frame=None):
        n = T.nodes.new(kind); n.name = n.label = name
        if frame:
            n.parent = frame
        n.location_absolute = (x, y)
        if tree:
            n.node_tree = D.node_groups[tree]
        return n

    def frame(label, x, y):
        f = T.nodes.new("NodeFrame"); f.name = f.label = label
        f.location = (x, y); f.label_size = 24; f.shrink = True
        return f

    # 1. what the file is set to: the readable outputs the variants are matched against
    fr = frame("READ THE FILE", -1100, 800)
    g = node("GeometryNodeGroup", "globals", -850, 750, "global outputs", fr)
    sel_d = node("GeometryNodeGroup", "selector dpad", -1050, 450, "selector", fr)
    sel_d.inputs["part"].default_value = "dpad stick"
    dpad = node("GeometryNodeGroup", "dpad", -850, 450, "dpad stick outputs", fr)
    T.links.new(sel_d.outputs[0], dpad.inputs[0])
    sel_c = node("GeometryNodeGroup", "selector abxy", -1050, 250, "selector", fr)
    sel_c.inputs["part"].default_value = "abxy"
    cap = node("GeometryNodeGroup", "cap", -850, 250, "cap plate outputs", fr)
    T.links.new(sel_c.outputs[0], cap.inputs[0])
    readers = {"globals": g, "dpad": dpad, "cap": cap}

    # 2. which variant that is. Per controller one frame, one column pair per group (left: the checks of
    # its words, right: what they add up to), in the order the variants are numbered: each group adds
    # (word position x stride), a controller adds its offset. A value no word of a group has (a pattern
    # fill) leaves the case live. Only nodes that are used are made.
    def bool_of(conds, label, x, y, f):
        """One boolean socket: the AND of the conditions (None when there are none). Nodes go down from y."""
        acc = None
        for reader, output, expected in conds:
            bit = readers[reader].outputs[output]
            if not expected:
                n = node("FunctionNodeBooleanMath", f"{label}: not {output}", x, y, frame=f); y -= H
                n.operation = "NOT"; T.links.new(bit, n.inputs[0]); bit = n.outputs[0]
            if acc is not None:
                n = node("FunctionNodeBooleanMath", f"{label}: and", x, y, frame=f); y -= H
                n.operation = "AND"; T.links.new(acc, n.inputs[0]); T.links.new(bit, n.inputs[1]); bit = n.outputs[0]
            acc = bit
        return acc, y

    def add(acc, bit, k, label, x, y, f):
        """acc + bit * k as a float socket (acc None: start from 0)."""
        n = node("ShaderNodeMath", label, x, y, frame=f)
        n.operation = "MULTIPLY_ADD"
        T.links.new(bit, n.inputs[0]); n.inputs[1].default_value = float(k)
        if acc is None:
            n.inputs[2].default_value = 0.0
        else:
            T.links.new(acc, n.inputs[2])
        return n.outputs[0]

    X0, Y = -500, 800
    picks = []                                 # per controller: (is it, index, known)
    offset, right = 0, X0
    for controller in VARIANTS:
        base, groups = GROUPS[controller]
        f = frame(f"{controller}: WHICH VARIANT", X0 - 50, Y + 50)
        here, low = bool_of(match_conditions({"overrides": base})[0], controller, X0, Y, f)
        local, ok = None, here
        strides = [1] * len(groups)
        for gi in range(len(groups) - 2, -1, -1):
            strides[gi] = strides[gi + 1] * len(groups[gi + 1])
        x = X0 + W if low != Y else X0         # no base checks: no empty column
        for gi, words in enumerate(groups):
            matches = []
            for pos, (word, sets) in enumerate(words):
                conds, unread = match_conditions({"overrides": sets})
                if unread:
                    print(f"CASE BAKE {controller} {word or '(plain)'}: not read in nodes: " + ", ".join(unread))
                matches.append((pos, word, conds))
            # two words that are one bool on and off need no check that one of them matches
            flip = (len(words) == 2 and len(matches[0][2]) == len(matches[1][2]) == 1
                    and matches[0][2][0][:2] == matches[1][2][0][:2] and matches[0][2][0][2] != matches[1][2][0][2])
            yl, bits = Y, []
            for pos, word, conds in matches:
                if flip and not pos:
                    continue                   # its bit is never used
                bit, yl = bool_of(conds, f"{controller} {word or 'plain'}", x, yl, f)
                if bit is not None:
                    bits.append((pos, word, bit))
            xr = x + W if yl != Y else x       # the right column moves left when no checks were needed
            yr, anyone = Y, None
            for pos, word, bit in bits:
                if pos:
                    local = add(local, bit, pos * strides[gi], f"{controller} {word} x{pos * strides[gi]}", xr, yr, f)
                    yr -= H + 40
                if not flip:
                    if anyone is None:
                        anyone = bit
                    else:
                        n = node("FunctionNodeBooleanMath", f"{controller} group {gi + 1}: or", xr, yr, frame=f); yr -= H
                        n.operation = "OR"; T.links.new(anyone, n.inputs[0]); T.links.new(bit, n.inputs[1])
                        anyone = n.outputs[0]
            if anyone is not None:
                if ok is None:
                    ok = anyone
                else:
                    n = node("FunctionNodeBooleanMath", f"{controller} group {gi + 1}: known", xr, yr, frame=f); yr -= H
                    n.operation = "AND"; T.links.new(ok, n.inputs[0]); T.links.new(anyone, n.inputs[1])
                    ok = n.outputs[0]
            low = min(low, yl, yr)
            x = xr + W
        if local is None:
            local = add(None, here, 0, f"{controller} index", x, Y, f); x += W
        if offset:
            n = node("ShaderNodeMath", f"{controller} offset {offset}", x, Y, frame=f); x += W
            n.operation = "ADD"; T.links.new(local, n.inputs[0]); n.inputs[1].default_value = float(offset)
            local = n.outputs[0]
        picks.append((here, local, ok))
        right = max(right, x)
        offset += len(VARIANTS[controller])
        Y = low - 150

    # 3. one index and one "known" for the controller that is set
    x = right + 100
    f = frame("PICK CONTROLLER", x - 50, 850)
    index, valid = picks[0][1], picks[0][2]
    for i, (here, local, ok) in enumerate(picks[1:]):
        controller = list(VARIANTS)[i + 1]
        pick = node("GeometryNodeSwitch", f"{controller} index", x, 800, frame=f)
        pick.input_type = "FLOAT"
        T.links.new(here, pick.inputs["Switch"]); T.links.new(index, pick.inputs["False"]); T.links.new(local, pick.inputs["True"])
        index = pick.outputs[0]
        pv = node("GeometryNodeSwitch", f"{controller} known", x, 550, frame=f)
        pv.input_type = "BOOLEAN"
        T.links.new(here, pv.inputs["Switch"]); T.links.new(valid, pv.inputs["False"]); T.links.new(ok, pv.inputs["True"])
        valid = pv.outputs[0]
        x += W

    # 4. one Bake node per variant, in VARIANTS order, in one Index Switch
    xb = x + 150
    gi_node = node("NodeGroupInput", "Group Input", xb - 300, 0)
    live_in = gi_node.outputs[0]
    f = frame("BAKES: ONE PER VARIANT", xb - 50, 850)
    variants = [(c, v) for c in VARIANTS for v in VARIANTS[c]]
    for i, (controller, v) in enumerate(variants):
        name = "case bake " + v["name"]
        b = bakes.get(name)
        if not b:
            b = node("GeometryNodeBake", name, 0, 0)
            b.bake_items.new("GEOMETRY", "Geometry")
        b.parent = f; b.width = 330
        b.location_absolute = (xb, 800 - 150 * i)
        T.links.new(live_in, b.inputs[0])
    sw = node("GeometryNodeIndexSwitch", "variant switch", xb + 420, 800)
    sw.data_type = "GEOMETRY"
    while len(sw.index_switch_items) < len(variants):
        sw.index_switch_items.new()
    while len(sw.index_switch_items) > len(variants):
        sw.index_switch_items.remove(sw.index_switch_items[-1])
    for i, (controller, v) in enumerate(variants):
        T.links.new(T.nodes["case bake " + v["name"]].outputs[0], sw.inputs[i + 1])
    T.links.new(index, sw.inputs["Index"])

    # 5. the bake when the file is set to a variant and "case bake" is ticked, else live
    known = node("GeometryNodeSwitch", "known variant", xb + 640, 800)
    known.input_type = "GEOMETRY"
    T.links.new(valid, known.inputs["Switch"]); T.links.new(live_in, known.inputs["False"])
    T.links.new(sw.outputs[0], known.inputs["True"])
    use_sw = node("GeometryNodeSwitch", "baked or live", xb + 840, 800)
    use_sw.input_type = "GEOMETRY"
    T.links.new(g.outputs[CASE_BAKE], use_sw.inputs["Switch"])
    T.links.new(live_in, use_sw.inputs["False"]); T.links.new(known.outputs[0], use_sw.inputs["True"])
    go = node("NodeGroupOutput", "Group Output", xb + 1040, 800)
    T.links.new(use_sw.outputs[0], go.inputs[0])
    for n in readers.values():                 # show only the outputs that are read
        for o in n.outputs:
            o.hide = not o.is_linked
    set_bake_dirs(D)
    print(f"CASE BAKE GROUP: {len(variants)} variants ({sum(n in names for n in bakes)} Bake nodes kept with their bakes)", flush=True)


def set_bake_dirs(D):
    """Point the case modifiers at CASE_BAKE_DIR (also fixes files saved with an older folder)."""
    for name in CASE_OBJECTS:
        mod = D.objects[name].modifiers[CASE_MODIFIER]
        mod.bake_target = "DISK"
        mod.bake_directory = CASE_BAKE_DIR + name + "/"


def case_bakes(D, name):
    """The modifier bake entries of one variant's Bake node, one per case object."""
    for oname in CASE_OBJECTS:
        o = D.objects[oname]
        mod = o.modifiers[CASE_MODIFIER]
        for b in mod.bakes:
            if b.node and b.node.name == name:
                yield o, mod, b


def bake_folder(D, mod, b):
    base = b.directory if b.use_custom_path else mod.bake_directory
    return os.path.join(bpy.path.abspath(base), str(b.bake_id))


def case_baked(D, controller, v):
    name = "case bake " + variant_name(controller, v)
    found = list(case_bakes(D, name))
    return bool(found) and all(os.path.isdir(bake_folder(D, m, b)) and os.listdir(bake_folder(D, m, b))
                               for _, m, b in found)


def bake_case(D, controller, v):
    """Bake the case top and bottom of one variant (the parameters are set here)."""
    apply_variant(controller, v)
    gp = D.node_groups["global"].nodes["global parameters"]
    gp.inputs["subdivision level"].default_value = CASE_SUBDIVISION
    gp.inputs[CASE_BAKE].default_value = True      # so the switch asks this variant's Bake node
    bpy.context.window.scene = D.scenes.get(controller) or D.scenes[SCENE_OF[controller]]
    name = "case bake " + variant_name(controller, v)
    for o, mod, b in case_bakes(D, name):
        b.bake_mode = "STILL"
        with bpy.context.temp_override(object=o, active_object=o):
            bpy.ops.object.geometry_node_bake_single(session_uid=o.session_uid, modifier_name=mod.name,
                                                     bake_id=b.bake_id)
    if not case_baked(D, controller, v):
        sys.exit(f"{name}: nothing was baked, see the messages above. Grip.blend is not saved")
    print("BAKED", name, flush=True)


def bake(picks=None, missing_only=False):
    """Bake every variant's case and save Grip.blend (only the bake settings change in the file)."""
    bpy.ops.wm.open_mainfile(filepath=BLEND, load_ui=True)
    D = bpy.data
    set_bake_dirs(D)
    gp = D.node_groups["global"].nodes["global parameters"]
    if CASE_BAKE not in gp.inputs:
        sys.exit("No case bake nodes yet: run  -setup  first")
    todo = [(c, v) for c in VARIANTS for v in VARIANTS[c] if views_for(c, v, picks) is not None
            and not (missing_only and case_baked(D, c, v))]
    no_node = [variant_name(c, v) for c, v in todo
               if len(list(case_bakes(D, "case bake " + variant_name(c, v)))) != len(CASE_OBJECTS)]
    if no_node:
        sys.exit("No case bake node for " + ", ".join(no_node) + ": run  -setup  first")
    keep = {k: gp.inputs[k].default_value for k in ("subdivision level", "voxel resolution", CASE_BAKE)}
    record = read_json(BAKE_RECORD)
    for controller, v in todo:
        t = time.time()
        bake_case(D, controller, v)
        name = variant_name(controller, v)
        record[name] = {"baked": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t),
                        "folders": [bake_folder(D, m, b) for _, m, b in case_bakes(D, "case bake " + name)]}
        write_json(BAKE_RECORD, record)
    for k, val in keep.items():
        gp.inputs[k].default_value = val
    restore_overrides(D)      # the file keeps the variant it was set to
    bpy.ops.wm.save_mainfile(filepath=BLEND)


def set_trigger_dirs(D):
    """Triggers print on their side: their layer lines follow their print face."""
    for t in TRIGGERS:
        d = largest_flat_normal(D.objects[t])
        for e in part_empties(D):
            if leaf_of(e) == f"render trigger {t}":
                set_input(e.modifiers[TAGS], "Layer direction", d)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def folder_size(path):
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(path) for f in fs)


def minutes(sec):
    return f"{sec / 60:.1f} min" if sec >= 60 else f"{sec} s"


def info():
    """-info: what there is, without opening Grip.blend."""
    names = [variant_name(c, v) for c in VARIANTS for v in VARIANTS[c] if not skipped(v)]
    print("Commands: -setup | -bake | -render (default). -help prints the full help.")
    print(f"Variants: {len(names)} ({', '.join(f'{c} {sum(not skipped(v) for v in VARIANTS[c])}' for c in VARIANTS)}),"
          f" from {VARIANTS_DIR}")
    print("  " + ", ".join(names))
    left = [variant_name(c, v) for c in VARIANTS for v in VARIANTS[c] if skipped(v)]
    if left:
        print(f"  skipped (SKIP {SKIP}, render them by name): " + ", ".join(left))
    full = [w for w in VIEWS if w not in ON_REQUEST]
    print(f"Views: {len(full)}: " + ", ".join(full) + "; only when named: " + ", ".join(sorted(ON_REQUEST)))
    print(f"Pictures in a full render: {len(names) * len(full)}")
    have = sum(os.path.isfile(os.path.join(OUT, n.split("-")[0], n, f"{w}.png")) for n in names for w in full)
    print(f"Gallery: {have} of {len(names) * len(full)} pictures in {OUT}")
    last = read_json(os.path.join(OUT, RENDER_RECORD))
    if last:
        live = sum(i["case"] == "live" for i in last["images"])
        print(f"  last gallery render: {last['finished']}, {len(last['images'])} pictures in {minutes(last['seconds'])}"
              + (f" ({live} with the case live)" if live else ""))
    record = read_json(BAKE_RECORD)
    ok = {n: r for n, r in record.items() if r.get("folders") and all(os.path.isdir(f) and os.listdir(f) for f in r["folders"])}
    print(f"Case bakes: {len(ok)} of {len(names)} variants" + (" (none: renders use the live case)" if not ok else ""))
    for n in names:
        if n in ok:
            print(f"  {n}: {ok[n]['baked']}, {minutes(ok[n]['seconds'])}")
    missing = [n for n in names if n not in ok]
    if ok and missing:
        print("  not baked: " + ", ".join(missing))
    bake_dir = os.path.dirname(BAKE_RECORD)
    if os.path.isdir(bake_dir):
        print(f"  on disk: {folder_size(bake_dir) / 1e6:.0f} MB in {bake_dir}")
    tests = os.path.join(REPO, "build", "render", "tests")
    runs = sorted(d for d in (os.listdir(tests) if os.path.isdir(tests) else []) if os.path.isfile(os.path.join(tests, d, RENDER_RECORD)))
    if runs:
        t = read_json(os.path.join(tests, runs[-1], RENDER_RECORD))
        print(f"Test renders: {len(runs)} runs in {tests}; last {runs[-1]}: {len(t['images'])} pictures in {minutes(t['seconds'])}")


def views_for(controller, v, picks):
    """The views to render of one variant, or None when picks leave it out. picks: [(who, [views])] where
    who is a variant name (with or without the controller), a controller or "*" (everything), and an
    empty view list means every view. No picks: every variant, every view."""
    name = variant_name(controller, v)
    if not picks:
        return None if skipped(v) else [w for w in VIEWS if w not in ON_REQUEST]
    chosen = None
    for who, views in picks:
        if who in ("*", controller) and skipped(v):
            continue                                          # SKIP: only when named
        if who in ("*", controller, name, name[len(controller) + 1:]):
            chosen = (chosen or []) + [w for w in (views or [w for w in VIEWS if w not in ON_REQUEST]) if w not in (chosen or [])]
    return chosen and [w for w in VIEWS if w in chosen]      # in the usual view order


def parse_picks(words):
    """Names in order. A variant or controller takes the plain views that follow it (none: all views).
    A view in brackets, [detail], goes to every variant named after it, up to the next bracketed view;
    with no variant after it, to every variant. Views before any variant apply to every variant."""
    known = {variant_name(c, v) for c in VARIANTS for v in with_cosmetic(c)}
    picks, shared, shared_used = [], [], True
    def close_shared():
        if shared and not shared_used:           # [view] with no variant after it: every variant
            picks.append(("*", list(shared)))
    for w in words:
        if w.startswith("[") and w.endswith("]") and w[1:-1] in VIEWS:
            if shared_used:                       # a new bracket group after variants: start over
                close_shared()
                shared, shared_used = [], False
            shared.append(w[1:-1])
        elif w in VIEWS:
            if not picks:
                picks.append(("*", []))
            picks[-1][1].append(w)
        elif w in VARIANTS or w in known or any(f"{c}-{w}" in known for c in VARIANTS):
            picks.append((w, list(shared)))
            shared_used = True if shared else shared_used
        else:
            sys.exit(f"unknown name {w!r}. Variants: " + ", ".join(sorted(known)) + ". Views: " + ", ".join(VIEWS)
                     + " (-detail gives the detail view to every variant after it)")
    close_shared()
    return picks


def render(picks=None, resume=False, live=False, out=None):
    """Never saves Grip.blend and never bakes: a variant with a case bake uses it, one without renders the
    case live (so does every variant with live=True). picks: what to render (see views_for). out: folder for a test run (None: the gallery)."""
    bpy.ops.wm.open_mainfile(filepath=BLEND)
    D = bpy.data
    set_bake_dirs(D)
    if TOP_CHOSEN:
        build_material()    # -fill given: this run uses that top fill (Grip.blend is not saved)
    gp = D.node_groups["global"].nodes["global parameters"]
    if CASE_BAKE not in gp.inputs:
        sys.exit("No case bake nodes yet: run  -setup  first")
    sc, ex = D.scenes[SCENE], D.scenes[EXPLODED]
    gpu = enable_gpu()
    for s in (sc, ex):
        if not gpu:
            s.cycles.device = "CPU"
            s.cycles.denoiser = "OPENIMAGEDENOISE"
        else:
            try:
                s.cycles.denoiser = "OPTIX"
            except TypeError:
                pass
    under = D.objects["render under"]
    under.hide_render = False
    base = out or OUT
    start, images = time.time(), []
    for controller in VARIANTS:
        for v in with_cosmetic(controller):
            name = variant_name(controller, v)
            views = views_for(controller, v, picks)
            if not views:
                continue
            folder = os.path.join(base, controller, name)
            todo = [w for w in views if not (resume and os.path.exists(os.path.join(folder, f"{w}.png")))]
            if not todo:
                continue
            apply_variant(controller, v)
            led_lights(D)
            baked = not live and not v.get("cosmetic") and case_baked(D, controller, v)   # rendering never bakes: no bake, live case
            gp.inputs[CASE_BAKE].default_value = baked
            print("CASE", name, "baked" if baked else "live", flush=True)
            set_trigger_dirs(D)
            bpy.context.window.scene = sc
            os.makedirs(folder, exist_ok=True)
            for view in todo:
                s = ex if view == "exploded" else sc
                bpy.context.window.scene = s
                if f"render cam {view}" not in D.objects:   # view added after setup: frame it now
                    make_camera(D, s, view, *leaf_bounds(D, [l[0] for l in LEAVES if not l[0].startswith("render")]))
                s.camera = D.objects[f"render cam {view}"]
                # dim the under light instead of hiding it: visibility changes rebuild the scene
                under.data.energy = 3.0 if view in ("bottom", "front_below") else 0.0
                s.render.filepath = os.path.join(folder, f"{view}.png")
                t_img = time.time()
                bpy.ops.render.render(write_still=True, scene=s.name)
                if view in IMAGE_TURN:
                    turn_image(s.render.filepath)
                images.append({"image": f"{controller}/{name}/{view}.png", "case": "baked" if baked else "live",
                               "seconds": round(time.time() - t_img, 1)})
                print("RENDERED", controller, name, view, flush=True)
    write_json(os.path.join(base, RENDER_RECORD), {
        "finished": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - start),
        "picks": picks, "live": live, "images": images})
    if out:
        print("TEST RENDERS in", out, "(gallery unchanged)", flush=True)
    else:
        write_gallery(list(VIEWS))

GALLERY_CSS = """body{margin:0;font:15px/1.4 system-ui,sans-serif;background:#1e1f22;color:#e6e6e6;display:flex}
nav{position:sticky;top:0;height:100vh;overflow:auto;min-width:230px;padding:16px;background:#26282c;box-sizing:border-box}
nav a{display:block;color:#f08a3c;text-decoration:none;padding:3px 0;font-weight:600}nav a.sub{color:#cfd2d6;font-weight:400;padding-left:12px;font-size:13px}
main{padding:16px 24px;flex:1}h2{border-bottom:1px solid #444;padding-bottom:4px;margin-top:32px}h3{margin:20px 0 8px;font-weight:500}p{color:#9aa0a6}
.row{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px}figure{margin:0}img{width:100%;border-radius:6px;display:block;cursor:zoom-in}
img{background:radial-gradient(#a3a5a9,#7f8286)}body.clear img{background:repeating-conic-gradient(#2a2c30 0 25%,#34363b 0 50%) 0 0/20px 20px}
#bg{position:fixed;top:12px;right:16px;z-index:10;background:#f08a3c;color:#111;border:0;border-radius:6px;padding:8px 12px;font-weight:600;cursor:pointer}
figcaption{font-size:12px;color:#9aa0a6;margin-top:3px}@media(max-width:700px){nav{display:none}}
#lb{position:fixed;inset:0;background:rgba(10,10,12,.96);display:none;flex-direction:column;align-items:center;justify-content:center;z-index:9}
#lb.on{display:flex}#lb img{max-width:96vw;max-height:84vh;width:auto;cursor:default}#cap{margin-top:10px;color:#ddd}#cap b{color:#f08a3c}
.b{position:fixed;background:none;border:0;color:#bbb;font-size:42px;cursor:pointer;padding:10px 18px}.b:hover{color:#fff}
#bl{left:0;top:45%}#br{right:0;top:45%}#bu{top:0;left:50%}#bd{bottom:0;left:50%}#bx{top:0;right:0}"""

GALLERY_JS = """const secs=[...document.querySelectorAll('section')].map(s=>({t:s.dataset.c+' · '+s.querySelector('h3').textContent,
 i:[...s.querySelectorAll('figure')].map(f=>({src:f.querySelector('img').src,c:f.querySelector('figcaption').textContent}))}));
let a=0,b=0;const lb=document.getElementById('lb'),im=document.getElementById('im'),cap=document.getElementById('cap');
function show(){const s=secs[a],v=s.i[b];im.src=v.src;cap.innerHTML='<b>'+s.t+'</b> · '+v.c+' ('+(b+1)+'/'+s.i.length+', variant '+(a+1)+'/'+secs.length+')';}
function view(d){const n=secs[a].i.length;b=(b+d+n)%n;show();}function vari(d){a=(a+d+secs.length)%secs.length;b=Math.min(b,secs[a].i.length-1);show();}
function close_(){lb.classList.remove('on');document.querySelectorAll('section')[a].scrollIntoView({block:'center'});}
document.querySelectorAll('section').forEach((s,x)=>s.querySelectorAll('img').forEach((el,y)=>el.onclick=()=>{a=x;b=y;lb.classList.add('on');show();}));
document.addEventListener('keydown',e=>{if(!lb.classList.contains('on'))return;const k={ArrowLeft:()=>view(-1),ArrowRight:()=>view(1),ArrowUp:()=>vari(-1),ArrowDown:()=>vari(1),Escape:close_}[e.key];if(k){e.preventDefault();k();}});
bl.onclick=()=>view(-1);br.onclick=()=>view(1);bu.onclick=()=>vari(-1);bd.onclick=()=>vari(1);bx.onclick=close_;lb.onclick=e=>{if(e.target===lb)close_();};
bg.onclick=()=>{document.body.classList.toggle('clear');bg.textContent=document.body.classList.contains('clear')?'Background: off':'Background: on';};
let tx,ty;lb.addEventListener('touchstart',e=>{tx=e.touches[0].clientX;ty=e.touches[0].clientY;},{passive:true});
lb.addEventListener('touchend',e=>{const dx=e.changedTouches[0].clientX-tx,dy=e.changedTouches[0].clientY-ty;if(Math.max(Math.abs(dx),Math.abs(dy))<40)return;Math.abs(dx)>Math.abs(dy)?view(dx<0?1:-1):vari(dy<0?1:-1);});"""

VIEW_LABELS = {"exploded": "Exploded", "three_quarter": "3/4", "top": "Top", "bottom": "Bottom", "front": "Front", "back": "Back", "side": "Side", "detail": "Close-up", "front_above": "3/4 front", "front_below": "3/4 front below"}


def write_gallery(views):
    """build/render/renders/index.html: every render on disk, with a viewer (left/right views, up/down variants)."""
    import html
    order = ["three_quarter"] + [v for v in views if v != "three_quarter"]
    nav, body = [], []
    for controller in VARIANTS:
        folder = os.path.join(OUT, controller)
        if not os.path.isdir(folder):
            continue
        nav.append(f'<a href="#{controller}">{controller}</a>')
        body.append(f'<h2 id="{controller}">{controller}</h2>')
        for v in with_cosmetic(controller):
            name = variant_name(controller, v)
            shots = [w for w in order if os.path.exists(os.path.join(folder, name, f"{w}.png"))]
            if not shots:
                continue
            nice = html.escape(" · ".join(w.replace("_style", "").replace("dpad_stick", "D-pad stick")
                                          .replace("cap_", "cap ").replace("_", " ") for w in v["words"]))
            nav.append(f'<a class="sub" href="#{name}">{nice}</a>')
            figs = "".join(f'<figure><img loading="lazy" src="{controller}/{name}/{w}.png" alt="{name} {w}">'
                           f'<figcaption>{VIEW_LABELS.get(w, w)}</figcaption></figure>' for w in shots)
            body.append(f'<section id="{name}" data-c="{controller}"><h3>{nice}</h3><div class="row">{figs}</div></section>')
    page = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Grip renders</title><style>{GALLERY_CSS}</style></head><body><nav><strong>Grip renders</strong>{"".join(nav)}</nav>'
            f'<button id="bg">Background: on</button><main><h1>Grip renders</h1><p>Click an image: ← → switch views, ↑ ↓ switch variants, Esc closes.</p>{"".join(body)}</main>'
            '<div id="lb"><button class="b" id="bx">×</button><button class="b" id="bu">▲</button><button class="b" id="bl">◀</button>'
            '<img id="im" alt=""><button class="b" id="br">▶</button><div id="cap"></div><button class="b" id="bd">▼</button></div>'
            f'<script>{GALLERY_JS}</script></body></html>')
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("GALLERY", os.path.join(OUT, "index.html"), flush=True)


if __name__ == "__main__":
    # Blender passes only what comes after its own "--" to the script. Options take one dash (two work too):
    # -bake -setup -render -live -resume -missing -fill hilbert -info -help, and -<view> (e.g. -detail) is a
    # view for every variant named after it. Everything else is a name: a variant, a controller or a view.
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args, words = [], []
    for i, a in enumerate(raw):
        if a.startswith("-"):
            a = "-" + a.lstrip("-")
            args.append(a)
            if a[1:] in VIEWS:
                words.append("[" + a[1:] + "]")    # -detail: for every variant after it
            elif a[1:] in ("setup", "bake", "render"):
                words.append(a[1:])
            elif a not in ("-live", "-resume", "-missing", "-fill", "-info", "-help"):
                sys.exit(f"unknown option {a}; options: -setup -bake -render -live -resume -missing -fill hilbert "
                         "-info -help, or -<view> (" + " ".join("-" + v for v in VIEWS) + ")")
        elif not (i and raw[i - 1].lstrip("-") == "fill"):
            words += [w for w in a.split(",") if w]
    if "-help" in args:
        print(__doc__)
        sys.exit(0)
    if "-info" in args:                        # the state: variants, views, gallery, last render, bakes
        info()
        sys.exit(0)
    TOP_CHOSEN = "-fill" in args
    if TOP_CHOSEN:
        TOP_PATTERN = raw[[r.lstrip("-") for r in raw].index("fill") + 1]
    command = next((w for w in words if w in ("setup", "bake", "render")), "render")
    picks = parse_picks([w for w in words if w not in ("setup", "bake", "render")])
    if command == "setup":
        setup()
    elif command == "bake":
        bake(picks, missing_only="-missing" in args)
    else:
        plan = [(variant_name(c, v), views_for(c, v, picks)) for c in VARIANTS for v in with_cosmetic(c)]
        plan = [(n, w) for n, w in plan if w]
        print(f"PLAN: {sum(len(w) for _, w in plan)} pictures", flush=True)
        for n, w in plan:
            print(f"  {n}: {', '.join(w)}", flush=True)
        out = os.path.join(REPO, "build", "render", "tests", time.strftime("%Y%m%d-%H%M")) if picks else None
        render(picks, resume="-resume" in args, live="-live" in args, out=out)   # picks: a test run
