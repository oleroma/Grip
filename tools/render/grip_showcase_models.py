r"""The controllers of the showcase clip (grip_showcase.py) as plain meshes, copied once out of Grip.blend.

Every model is a collection named after it, in a file of its own. Its objects stay where they are in Grip.blend, one per moving part, with
the attributes the render material reads ("grip_color", "grip_layer_dir") and the custom properties "leaf" (its
collection in Grip.blend), "part" (its name there) and "pivot" (its middle). Grip.blend is only read, never saved.
"""
import math
import os
import time

import bpy
import grip_case_rig_animation as case_rig
import grip_expansion_animation as expansion
import grip_render as R
from mathutils import Matrix, Vector

FOLDER = os.path.join(R.REPO, "build", "render", "showcase")
EXPLODED = "exploded"           # the model of the expansion clip, with its screws, nuts and pins

# model: (variant of grip_render.py, handles of the case rig pulled by so many mm)
MODELS = {
    "V": ("GripV-standard-cap_plate", {}),
    "V hollow": ("GripV-hollow-cap_knob", {}),
    "D": ("GripD-cap_plate", {}),
    "D stick": ("GripD-dpad_stick-cap_knob", {}),
    "D fill": ("GripD-cap_plate-indent", {}),
    "X": ("GripX-cap_plate", {}),
    "X fill": ("GripX-cap_knob-indent", {}),
}
# The shapes the case rig goes through, as shares of these two (negative: the small hand). Small steps, as real hands need
# them; where the fins shrink, the triggers behind them would stand out of the case, so they shrink least.
BIG_HAND = {("fin middle handle", 1): 3.5, ("fin ring handle", 1): 2.5, ("fin pinky handle", 1): 4.5, ("stand handle", 1): 6,
            ("palm swell", 1): 4.5, ("thenar surface", 1): 3, ("case width", 0): -3}
SMALL_HAND = {("fin middle handle", 1): -1.5, ("fin ring handle", 1): -1.5, ("fin pinky handle", 1): -3, ("stand handle", 1): -3,
              ("palm swell", 1): -2.5, ("thenar surface", 1): -3, ("case width", 0): 1.5}
TOP_ANGLE = 12                  # degrees: see sharpen_top()
SHAPE_STEPS = (-1.0, -0.8, -0.6, -0.4, -0.2, 0.2, 0.4, 0.6, 0.8, 1.0)


def shape_name(share):
    """The model of a share of the rig's way from the small hand (-1) to the big one (1); 0 is the plain case."""
    nearest = min(SHAPE_STEPS + (0.0,), key=lambda s: abs(s - share))
    return "V" if nearest == 0 else f"V shape {nearest:+.1f}"


def all_models():
    shapes = {shape_name(s): ("GripV-standard-cap_plate",
                              {k: v * abs(s) for k, v in (BIG_HAND if s > 0 else SMALL_HAND).items()}) for s in SHAPE_STEPS}
    return {**MODELS, **shapes}


def controller_of(variant):
    return variant.split("-")[0]


def sharpen_top(me):
    """A crisp edge all around the flat top face, also where the handles meet it at less than R.SMOOTH_ANGLE."""
    level = [p.normal.z > 0.9995 for p in me.polygons]
    faces = {}
    for p in me.polygons:
        for key in p.edge_keys:
            faces.setdefault(key, []).append(p)
    for edge in me.edges:
        pair = faces.get(tuple(sorted(edge.vertices)), ())
        if len(pair) == 2 and level[pair[0].index] != level[pair[1].index] \
                and pair[0].normal.angle(pair[1].normal, 0) > math.radians(TOP_ANGLE):
            edge.use_edge_sharp = True


def bake_model(D, work, name, variant, pulls):
    controller = controller_of(variant)
    v = next(v for v in R.with_cosmetic(controller) if v["name"] == variant)
    R.apply_variant(controller, v)
    gp = D.node_groups["global"].nodes["global parameters"]
    gp.inputs[R.CASE_BAKE].default_value = False
    gp.inputs["use rig"].default_value = bool(pulls)
    rig, parts_rig = D.objects[case_rig.GripV.rig], D.objects[case_rig.PARTS_RIG]
    for bone, axis in BIG_HAND:
        case_rig.pull_handle(rig, bone, axis, pulls.get((bone, axis), 0.0))
    for bone in case_rig.TRIGGER_BONES:
        parts_rig.pose.bones[bone].location.x = -pulls.get(("case width", 0), 0.0)

    hidden = {key.partition(" / ")[2] for key, shown in v["overrides"].items()
              if key.startswith(R.SHOW + " /") and not shown}
    for o in list(work.collection.objects):
        work.collection.objects.unlink(o)
    for o in (rig, parts_rig):
        work.collection.objects.link(o)
    found = {}
    for leaf, colour, direction, _ in R.LEAVES:
        if leaf in hidden:
            continue
        for o in list(D.collections[leaf].all_objects):
            if o.type == "MESH" and o.name not in found:
                found[o.name] = (leaf, colour, direction)
                o.hide_viewport = False
                work.collection.objects.link(o)
    bpy.context.window.scene = work
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    model = D.collections.new(name)
    for part, (leaf, colour, direction) in found.items():
        me = expansion.evaluated_mesh(D.objects[part], dg)
        if not me.polygons:
            continue
        expansion.tag(me, colour, direction or R.largest_flat_normal(D.objects[part]))
        if leaf == "case top":
            sharpen_top(me)
            me.transform(Matrix.Translation((0, 0, R.PARTING_GAP)))
        me.materials.clear()
        o = D.objects.new(f"{name}: {part}", me)
        o["leaf"], o["part"], o["pivot"] = leaf, part, expansion.centre(me)
        if leaf in ("case top", "case bottom"):
            flat = o.modifiers.new("Weighted Normal", "WEIGHTED_NORMAL")
            flat.keep_sharp, flat.weight = True, 100
        model.objects.link(o)
    return model


def model_file(name):
    return expansion.PARTS_FILE if name == EXPLODED else os.path.join(FOLDER, f"{name}.blend")


def make_models(names=None):
    """Bake every model into its own file. names: only these."""
    if names is None or EXPLODED in names:
        expansion.make_parts()
    os.makedirs(FOLDER, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    bpy.context.window.scene = bpy.data.scenes.new("empty")     # not the file's: Blender would work out its live case
    D = bpy.data
    work = D.scenes.new("showcase work")
    rig = D.objects[case_rig.GripV.rig]
    rig.animation_data_create()
    rig.animation_data.action = None
    for name, (variant, pulls) in all_models().items():
        if names and name not in names:
            continue
        start = time.time()
        model = bake_model(D, work, name, variant, pulls)
        D.libraries.write(model_file(name), {model}, fake_user=True, compress=True)
        print("MODEL", name, len(model.objects), "parts", sum(len(o.data.polygons) for o in model.objects), "faces",
              f"{time.time() - start:.0f} s", flush=True)
