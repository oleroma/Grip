r"""The showcase clip of Grip: 20 seconds with every shape and version, dramatic light, and behind the controllers a thin
film of soap that reacts to how they move. The words are solid letters of matte glass or chrome, or stand in the film itself
(environment variable LETTERS: glass, chrome or film).

  python tools/render/grip_showcase.py -prepare [-fps 30] [-frames 1-120]
  python tools/render/grip_showcase.py [-fps 30] [-quality low|medium|high] [-frames 1-60] [-out name]
      -prepare  makes what all frames share, in build/render/showcase/: the models (grip_showcase_models.py, several
                minutes; only those that are missing), the film's pictures (grip_showcase_film.py) and the soundtrack.
                Needs numba, scipy and opencv in the Python of Blender.
      -quality  low (default): 640x360, few samples. medium: 1280x720. high: 1920x1080.
      -frames   only these output frames, or 1-600/15 for every fifteenth.
      Writes build/render/animation/<name>/frame_####.png.

What happens when is in grip_showcase_story.py. finish() turns the frames into the clip: glow, flashes, the end title
and the soundtrack (grip_showcase_post.py, grip_showcase_sound.py).
"""
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import bpy
except ImportError:     # plain Python: start Blender headless with this script, like grip_render.py
    if "-help" in sys.argv[1:]:
        sys.exit(print(__doc__))
    import shutil
    import subprocess
    blender = os.environ.get("BLENDER") or shutil.which("blender")
    if not blender:
        sys.exit("Blender not found: put it on PATH or set BLENDER to blender.exe")
    sys.exit(subprocess.call([blender, "-b", "--python-exit-code", "1", "--python", os.path.abspath(__file__), "--"] + sys.argv[1:]))

import grip_expansion_animation as expansion
import grip_render as R
import grip_showcase_letters as letters
import grip_showcase_models as models
import grip_showcase_story as story
import numpy as np
from grip_showcase_story import SECONDS
from mathutils import Matrix, Vector

FILM = os.path.join(models.FOLDER, "film" if story.LETTERS == "film" else story.LIQUID)
OUT = os.path.join(R.REPO, "build", "render", "animation")
FPS = 30

# ---------------------------------------------------------------- the models on the stage

INSIDE = {"PCB", "front buttons", "stick smds", "R1L1 smds", "R2R4 smds", "scrollwheel smd", "jst2p", "marmota", "smds",
          "home", "abxy", "select", "dpad", "board", "shaft"}       # not part of the outline of a closed controller
OUTLINE_MM = 1.2


class Part:
    def __init__(self, o):
        self.object = o
        self.leaf = o.get("leaf", o.get("kind", ""))
        self.name = o["part"]
        self.pivot = Vector(o["pivot"])
        self.legs = None

    def geometry(self):
        """(points, triangles) as numpy arrays, with points nearer than OUTLINE_MM melted together: enough for an outline."""
        me = self.object.data
        points = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", points)
        me.calc_loop_triangles()
        triangles = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", triangles)
        points, triangles = points.reshape(-1, 3), triangles.reshape(-1, 3)
        _, first, which = np.unique(np.round(points / OUTLINE_MM).astype(np.int32), axis=0, return_index=True, return_inverse=True)
        triangles = np.sort(which.ravel()[triangles], axis=1)
        whole = (triangles[:, 0] != triangles[:, 1]) & (triangles[:, 1] != triangles[:, 2])
        return points[first], np.unique(triangles[whole], axis=0).astype(np.int32)


class Models:
    """The models, each read from its file when it is first needed."""

    def __init__(self):
        self.parts = {}
        self.outlines = {}

    @staticmethod
    def name_of(model):
        return model if isinstance(model, str) else models.shape_name(model[1])

    def load(self, model):
        name = self.name_of(model)
        if name not in self.parts:
            path = models.model_file(name)
            with bpy.data.libraries.load(path) as (there, wanted):
                if name == models.EXPLODED:
                    wanted.objects = [o for o in there.objects if o.startswith("expansion ")]
                else:
                    wanted.collections = [name]
            objects = wanted.objects if name == models.EXPLODED else wanted.collections[0].objects
            self.parts[name] = [Part(o) for o in objects if o.type == "MESH"]
            if name == models.EXPLODED:
                for p in self.parts[name]:
                    p.legs = expansion.legs_of(p.leaf, p.name, p.pivot, Vector(p.object.get("slot", (0, 0, 0))))
        return self.parts[name]

    def places(self, actor, t):
        """[(part, its matrix on the stage)] of an actor at t."""
        parts = self.load(actor.model)
        if actor.parts is not None:
            return [(p, actor.place @ np.array(expansion.pose(p.leaf, p.legs, p.pivot, actor.parts))) for p in parts]
        return [(p, actor.place @ story.part_matrix(p.leaf, p.name, p.pivot, t)) for p in parts]

    def meshes(self, actor, t):
        """The outline of an actor for the fluid: [(points, triangles, matrix)]."""
        exploded = actor.parts is not None
        out = []
        for part, place in self.places(actor, t):
            if part.leaf in INSIDE and not exploded:
                continue
            key = part.object.name
            if key not in self.outlines:
                self.outlines[key] = part.geometry()
            out.append((*self.outlines[key], place))
        return out


# ---------------------------------------------------------------- the look

ORANGE = (0.95, 0.19, 0.012)
PAINTS = {      # case, buttons, dark parts (linear RGB); the board keeps the colours of grip_render.py
    "blue": ((0.022, 0.055, 0.17), ORANGE, (0.014, 0.014, 0.017)),
    "bone": ((0.60, 0.56, 0.49), ORANGE, (0.014, 0.014, 0.017)),
    "graphite": ((0.016, 0.017, 0.021), ORANGE, (0.012, 0.012, 0.014)),
}
COAT = 0.45                     # a silky shine over the plastic, in which the film shows
LINE_STRENGTH = 0.55            # of the print lines, seen from near
LINES_NEAR, LINES_FAR = 130.0, 215.0    # mm from the camera where they are full, and gone (from further away they would flicker)


WIPE_LINE, WIPE_GLOW, WIPE_COLOUR = 1.5, 30.0, (1.0, 0.42, 0.12)      # mm wide, how bright, and what colour a cut glows


def plastic(paint, wipe=False):
    """Printed plastic in the colours of a paint. Its lines belong to each part, so they move along with it.
    wipe: only there between the x of the object's properties "wipe from" and "wipe to"."""
    mat = bpy.data.materials.new(f"showcase {paint}")
    mat.use_nodes = True
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    N.clear()

    def math_node(operation, *values):
        n = N.new("ShaderNodeMath")
        n.operation = operation
        for sock, v in zip(n.inputs, values):
            if isinstance(v, (int, float)):
                sock.default_value = v
            else:
                L.new(v, sock)
        return n.outputs[0]

    colours = list(PAINTS[paint]) + [rgb for _, rgb in R.COLOURS[3:]]
    index = N.new("ShaderNodeAttribute")
    index.attribute_name = "grip_color"
    ramp = N.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    steps = ramp.color_ramp.elements
    while len(steps) < len(colours):
        steps.new(1.0)
    for i in range(len(colours)):
        steps[i].position = i / len(colours)
    for i, rgb in enumerate(colours):
        steps[i].color = (*rgb, 1)
    L.new(math_node("MULTIPLY_ADD", index.outputs["Fac"], 1 / len(colours), 0.5 / len(colours)), ramp.inputs["Fac"])
    shader = N.new("ShaderNodeBsdfPrincipled")
    L.new(ramp.outputs["Color"], shader.inputs["Base Color"])

    place = N.new("ShaderNodeTexCoord").outputs["Object"]
    smudge = N.new("ShaderNodeTexNoise")
    smudge.inputs["Scale"].default_value, smudge.inputs["Detail"].default_value = 0.05, 3.0
    L.new(place, smudge.inputs["Vector"])
    L.new(math_node("ADD", 0.22, math_node("MULTIPLY", smudge.outputs["Fac"], 0.26)), shader.inputs["Roughness"])
    shader.inputs["Specular IOR Level"].default_value = 0.55
    shader.inputs["Coat Weight"].default_value, shader.inputs["Coat Roughness"].default_value = COAT, 0.16

    # lines: layers up the print, and the diagonal lines of flat tops
    way = N.new("ShaderNodeAttribute")
    way.attribute_name = "grip_layer_dir"

    def dot(a, b):
        n = N.new("ShaderNodeVectorMath")
        n.operation = "DOT_PRODUCT"
        L.new(a, n.inputs[0])
        if isinstance(b, tuple):
            n.inputs[1].default_value = b
        else:
            L.new(b, n.inputs[1])
        return n.outputs["Value"]

    def beads(along, width):
        return math_node("ABSOLUTE", math_node("SINE", math_node("MULTIPLY", along, math.pi / width)))
    normal = N.new("ShaderNodeVectorTransform")
    normal.vector_type, normal.convert_from, normal.convert_to = "NORMAL", "WORLD", "OBJECT"
    L.new(N.new("ShaderNodeNewGeometry").outputs["True Normal"], normal.inputs[0])
    flat = math_node("GREATER_THAN", math_node("ABSOLUTE", dot(normal.outputs[0], way.outputs["Vector"])), 0.97)
    height = N.new("ShaderNodeMix")
    L.new(flat, height.inputs["Factor"])
    L.new(beads(dot(place, way.outputs["Vector"]), R.LAYER_HEIGHT), height.inputs["A"])
    L.new(beads(dot(place, (0.7071, 0.7071, 0.0)), R.TOP_LINE_WIDTH), height.inputs["B"])
    away = N.new("ShaderNodeCameraData").outputs["View Distance"]
    near = N.new("ShaderNodeMapRange")
    near.inputs["From Min"].default_value, near.inputs["From Max"].default_value = LINES_FAR, LINES_NEAR
    L.new(away, near.inputs["Value"])
    bump = N.new("ShaderNodeBump")
    bump.inputs["Distance"].default_value = 0.05
    printed = math_node("LESS_THAN", index.outputs["Fac"], 2.5)
    L.new(math_node("MULTIPLY", math_node("MULTIPLY", near.outputs["Result"], LINE_STRENGTH), printed), bump.inputs["Strength"])
    L.new(height.outputs["Result"], bump.inputs["Height"])
    L.new(bump.outputs["Normal"], shader.inputs["Normal"])

    glow = math_node("GREATER_THAN", index.outputs["Fac"], 5.5)
    L.new(math_node("MULTIPLY", glow, 25.0), shader.inputs["Emission Strength"])
    shader.inputs["Emission Color"].default_value = (*R.COLOURS[6][1], 1)
    surface = shader.outputs[0]
    if wipe:
        x = N.new("ShaderNodeSeparateXYZ")
        L.new(place, x.inputs[0])
        inside = []
        for name, sign in (("wipe from", 1), ("wipe to", -1)):      # mm from each cut, positive where the part is there
            cut = N.new("ShaderNodeAttribute")
            cut.attribute_type, cut.attribute_name = "OBJECT", name
            inside.append(math_node("MULTIPLY", math_node("SUBTRACT", x.outputs["X"], cut.outputs["Fac"]), sign))
        near_cut = math_node("MINIMUM", *inside)
        line, there = N.new("ShaderNodeEmission"), N.new("ShaderNodeMixShader")
        line.inputs["Color"].default_value = (*WIPE_COLOUR, 1)
        line.inputs["Strength"].default_value = WIPE_GLOW
        lit = N.new("ShaderNodeMixShader")
        L.new(math_node("LESS_THAN", near_cut, WIPE_LINE), lit.inputs[0])
        L.new(surface, lit.inputs[1])
        L.new(line.outputs[0], lit.inputs[2])
        L.new(math_node("GREATER_THAN", near_cut, 0.0), there.inputs[0])
        L.new(N.new("ShaderNodeBsdfTransparent").outputs[0], there.inputs[1])
        L.new(lit.outputs[0], there.inputs[2])
        surface = there.outputs[0]
    L.new(surface, N.new("ShaderNodeOutputMaterial").inputs["Surface"])
    return mat


# name: (place, width and height in mm, radiance at strength 1, colour). All look at the middle of the stage.
LAMPS = {
    "key": ((-330, -330, 330), (170, 170), 9.0, (1.0, 0.95, 0.90)),
    "rim left": ((-300, 130, 70), (46, 420), 60.0, (0.45, 0.72, 1.0)),
    "rim right": ((300, 130, 40), (46, 420), 52.0, (1.0, 0.55, 0.26)),
    "top": ((0, 90, 330), (420, 60), 42.0, (0.92, 0.95, 1.0)),
    "low": ((60, -300, -300), (520, 70), 13.0, (0.62, 0.55, 1.0)),
    "sweep": ((0, -290, 120), (16, 460), 60.0, (1.0, 1.0, 1.0)),
}
SWEEP_REACH = 330.0                             # mm the strip goes to each side
FILM_BEHIND = 290.0                             # mm from the middle of the stage to the film
INSIDE_LAMPS = [(-40, -52, 50), (-34, -22, 50), (0, -36, 50), (28, -24, 50), (57, -50, 50), (0, -40, 30)]     # above and
                                                # under the board of the hollow case, in its own mm
INSIDE_WATTS, INSIDE_COLOUR = 1.6e5, (1.0, 0.24, 0.30)
RAY_PLACE, RAY_SIZE, RAY_SPREAD = (0, -42, 46), (124, 60), 3.5       # a lamp right under the grid that shines straight out of it
RAY_WATTS, RAY_COLOUR = 3.0e6, (1.0, 0.43, 0.11)
HAZE, HAZE_PER_MM = ((-260, 260), (-230, 260), (-170, 170)), 0.0011
RAYS_WIDE, RAYS_SAMPLES = 0.5, 160               # the haze is a picture of its own, smaller and with many samples
GLOSS = 3.0                                     # the film in the gloss of the plastic is this much brighter
FLASH = 0.8                                     # how much a flash adds to all lamps


def look_at(o, target=(0, 0, 0)):
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()


class Stage:
    def __init__(self, sc):
        self.sc = sc
        D = bpy.data
        world = D.worlds.new("showcase")
        world.use_nodes = True
        world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.005, 0.008, 1)
        sc.world = world
        data = D.cameras.new("showcase")
        data.lens, data.sensor_width, data.clip_start, data.clip_end = story.LENS, story.SENSOR, 1, 5000
        self.camera = self.add(D.objects.new("showcase camera", data))
        self.camera.location = (0, -story.CAMERA_AWAY, 0)
        self.camera.rotation_euler = (math.pi / 2, 0, 0)
        sc.camera = self.camera
        self.lamps = {}
        for name, (place, (w, h), radiance, colour) in LAMPS.items():
            lamp = D.lights.new(name, "AREA")
            lamp.shape, lamp.size, lamp.size_y, lamp.color = "RECTANGLE", w, h, colour
            o = self.add(D.objects.new(name, lamp))
            o.location = place
            look_at(o)
            o.visible_camera = False
            self.lamps[name] = (o, math.pi * w * h * radiance)
        self.inside = []
        for i, place in enumerate(INSIDE_LAMPS):
            lamp = D.lights.new(f"inside {i}", "POINT")
            lamp.shadow_soft_size, lamp.color = 3, INSIDE_COLOUR
            o = self.add(D.objects.new(f"inside {i}", lamp))
            o.visible_camera = False
            self.inside.append((o, Vector(place)))
        lamp = D.lights.new("rays", "AREA")
        lamp.shape, lamp.color, lamp.spread = "ELLIPSE", RAY_COLOUR, math.radians(RAY_SPREAD)
        lamp.size, lamp.size_y = RAY_SIZE
        self.rays = self.add(D.objects.new("rays", lamp))
        self.rays.visible_camera = False
        for o in [o for o, _ in self.lamps.values()] + [o for o, _ in self.inside]:
            o.visible_volume_scatter = False
        self.haze = self.haze_box()
        self.haze.hide_render = True
        self.black = D.materials.new("black")
        self.black.use_nodes = True
        self.black.node_tree.nodes.clear()
        nothing = self.black.node_tree.nodes.new("ShaderNodeBsdfDiffuse")
        nothing.inputs["Color"].default_value = (0, 0, 0, 1)
        self.black.node_tree.links.new(nothing.outputs[0], self.black.node_tree.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
        self.glows = [(*self.glow_material(), 1.0), (*self.glow_material(), GLOSS)]    # of the film, and of its image in the gloss
        wide = (story.CAMERA_AWAY + FILM_BEHIND) * story.SENSOR / story.LENS
        self.film = self.screen("film", self.glows[0], wide, (0, FILM_BEHIND, 0), (math.pi / 2, 0, 0))
        # The same film above and before the stage, only seen in the gloss of the plastic.
        self.mirror = self.screen("film in the gloss", self.glows[1], 900, (0, -240, 420), (math.radians(150), 0, 0))
        for o in (self.film, self.mirror):
            o.visible_shadow = o.visible_volume_scatter = False
        self.mirror.visible_camera = self.mirror.visible_diffuse = False

    def add(self, o):
        self.sc.collection.objects.link(o)
        return o

    def add_rays(self, path, actors, others):
        """Lay the rays over the finished frame at `path`: the haze alone, with all else black. Rendered together with the
        rest they would need far more samples there."""
        sc = self.sc
        hidden = [self.film, self.mirror, *(o for o, _ in self.lamps.values()), *(o for o, _ in self.inside), *others]
        hidden = [o for o in hidden if not o.hide_render]
        cy, form = sc.cycles, sc.render.image_settings
        settings = [(cy, "samples", RAYS_SAMPLES), (cy, "use_adaptive_sampling", False), (cy, "max_bounces", 0),
                    (sc.render, "resolution_percentage", round(100 * RAYS_WIDE)), (sc.render, "filepath", path[:-4] + "_rays.exr"),
                    (form, "file_format", "OPEN_EXR"), (self.haze, "hide_render", False),
                    (sc.world.node_tree.nodes["Background"].inputs["Strength"], "default_value", 0.0),
                    *((o, "hide_render", True) for o in hidden)]
        before = [(thing, name, getattr(thing, name)) for thing, name, _ in settings]
        for thing, name, value in settings:
            setattr(thing, name, value)
        meshes = {o.data for o in actors}
        clothes = {me: list(me.materials) for me in meshes}
        for me in meshes:
            for i in range(len(me.materials)):
                me.materials[i] = self.black
        bpy.ops.render.render(write_still=True)
        for me, materials in clothes.items():
            for i, material in enumerate(materials):
                me.materials[i] = material
        for thing, name, value in before:
            setattr(thing, name, value)
        w, h = sc.render.resolution_x, sc.render.resolution_y
        frame, rays = (bpy.data.images.load(f) for f in (path, path[:-4] + "_rays.exr"))
        frame.colorspace_settings.name = "Non-Color"
        rays.colorspace_settings.name = "Non-Color"
        rays.scale(w, h)
        x, light = (np.empty(w * h * 4, np.float32) for _ in range(2))
        frame.pixels.foreach_get(x)
        rays.pixels.foreach_get(light)
        x, light = x.reshape(-1, 4), np.maximum(light.reshape(-1, 4)[:, :3], 0)
        light = 1 - np.exp(-light)                              # it closes in on white and never reaches it
        x[:, :3] = (1 - (1 - x[:, :3] ** 2.2) * (1 - light)) ** (1 / 2.2)
        frame.pixels.foreach_set(x.ravel())
        frame.filepath_raw, frame.file_format = path, "PNG"
        frame.save()
        bpy.data.images.remove(frame)
        bpy.data.images.remove(rays)
        os.remove(path[:-4] + "_rays.exr")

    def haze_box(self):
        mat = bpy.data.materials.new("haze")
        mat.use_nodes = True
        N, L = mat.node_tree.nodes, mat.node_tree.links
        N.clear()
        scatter = N.new("ShaderNodeVolumeScatter")
        scatter.inputs["Density"].default_value, scatter.inputs["Anisotropy"].default_value = HAZE_PER_MM, 0.2
        L.new(scatter.outputs[0], N.new("ShaderNodeOutputMaterial").inputs["Volume"])
        me = bpy.data.meshes.new("haze")
        xs, ys, zs = HAZE
        me.from_pydata([(x, y, z) for x in xs for y in ys for z in zs], [],
                       [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
        me.materials.append(mat)
        return self.add(bpy.data.objects.new("haze", me))

    def glow_material(self):
        mat = bpy.data.materials.new("showcase film")
        mat.use_nodes = True
        N, L = mat.node_tree.nodes, mat.node_tree.links
        N.clear()
        image, glow = N.new("ShaderNodeTexImage"), N.new("ShaderNodeEmission")
        image.extension = "EXTEND"
        L.new(image.outputs["Color"], glow.inputs["Color"])
        L.new(glow.outputs[0], N.new("ShaderNodeOutputMaterial").inputs["Surface"])
        return mat, image, glow.inputs["Strength"]

    def screen(self, name, glow, width, place, turn):
        me = bpy.data.meshes.new(name)
        w, h = width / 2, width / 2 / story.ASPECT
        me.from_pydata([(-w, -h, 0), (w, -h, 0), (w, h, 0), (-w, h, 0)], [], [(0, 1, 2, 3)])
        uv = me.uv_layers.new()
        for corner, at in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
            corner.uv = at
        me.materials.append(glow[0])
        o = self.add(bpy.data.objects.new(name, me))
        o.location, o.rotation_euler = place, turn
        return o

    def show(self, n, t, actors):
        """Light and film for the frame n at the time t."""
        light = story.light_at(t)
        flash = 1 + FLASH * sum(size * story.hit(t, at, 0.18) for at, size in story.FLASHES)
        strengths = {"key": light.key, "rim left": light.rim, "rim right": light.rim, "top": light.top, "low": light.low, "sweep": light.sweep}
        for name, (o, watts) in self.lamps.items():
            o.data.energy = watts * strengths[name] * flash
        sweep = self.lamps["sweep"][0]
        sweep.location.x = SWEEP_REACH * light.sweep_x
        look_at(sweep)
        for o, place in self.inside:
            o.data.energy = INSIDE_WATTS * light.inside
            o.hide_render = light.inside <= 0
            if actors:
                o.location = Matrix(actors[0].place) @ place
        self.rays.data.energy = RAY_WATTS * light.rays
        self.rays.hide_render = light.rays <= 0
        if actors:
            self.rays.matrix_world = Matrix(actors[0].place) @ Matrix.Translation(RAY_PLACE) @ Matrix.Rotation(math.pi, 4, "X")
        path = film_file(n)
        image = bpy.data.images.load(path) if os.path.exists(path) else None
        if image:
            image.colorspace_settings.name = "Linear Rec.709"
        old = self.glows[0][1].image
        for _, node, strength, share in self.glows:
            node.image = image
            strength.default_value = share * light.film * (1 + 0.5 * (flash - 1))
        if old:
            bpy.data.images.remove(old)


class Cast:
    """The controllers in the scene, moved with motion blur."""

    def __init__(self, sc):
        self.sc, self.models, self.paints, self.dressed, self.on = sc, Models(), {}, {}, []

    def dress(self, actor):
        name = self.models.name_of(actor.model)
        parts = self.models.load(actor.model)
        look = (actor.paint, actor.wipe is not None)
        if self.dressed.get(name) == look:
            return parts
        fresh = name not in self.dressed
        self.dressed[name] = look
        paint = self.paints.get(look) or self.paints.setdefault(look, plastic(*look))
        for p in parts:
            slots = p.object.data.materials
            metal = bool(slots) and slots[0] is not None and slots[0].name.startswith(expansion.METAL)
            if not metal:
                slots.clear()
                slots.append(paint)
            if fresh:
                p.object.rotation_mode = "QUATERNION"
                self.sc.collection.objects.link(p.object)
            p.object.hide_render = True
        return parts

    def show(self, n, fps):
        t = (n - 1) / fps
        actors = story.scene_at(t)
        half = shutter(fps) / 2
        moments = [(n + d, t + d / fps) for d in (-half, 0.0, half)]
        moments = [(f, u if story.same_take(min(t, u), max(t, u)) and u >= 0 else t) for f, u in moments]
        for o in self.on:
            o.hide_render = True
            o.animation_data_clear()
        self.on = []
        for a in actors:
            self.dress(a)
        for i, now in enumerate(actors):
            for frame, u in moments:
                actor = story.scene_at(u)[i] if len(story.scene_at(u)) == len(actors) else now
                actor = actor._replace(model=now.model)
                for part, place in self.models.places(actor, u):
                    o = part.object
                    place = Matrix(place)
                    turn = place.to_quaternion()
                    if frame > moments[0][0] and turn.dot(o.rotation_quaternion) < 0:
                        turn.negate()
                    o.location, o.rotation_quaternion = place.translation, turn
                    o.keyframe_insert("location", frame=frame)
                    o.keyframe_insert("rotation_quaternion", frame=frame)
            for part in self.models.load(now.model):
                part.object.hide_render = False
                if now.wipe:
                    part.object["wipe from"], part.object["wipe to"] = now.wipe
                    part.object.update_tag()
                self.on.append(part.object)
        return actors


# ---------------------------------------------------------------- frames

SHUTTER = 0.5 / 30               # s


def shutter(fps):
    """In frames. The blur is as long at any frame rate."""
    return SHUTTER * fps


QUALITIES = {"low": (640, 14, 0.08), "medium": (1280, 24, 0.05), "high": (1920, 40, 0.03)}      # width, samples, noise


def film_file(n):
    return os.path.join(FILM, f"film_{n:04d}.exr")


def render_settings(sc, quality, fps):
    R.render_settings(sc)
    width, samples, noise = QUALITIES[quality]
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = width, round(width / story.ASPECT), 100
    sc.render.film_transparent = False
    sc.render.image_settings.color_mode = "RGB"
    cy = sc.cycles
    cy.samples, cy.adaptive_min_samples, cy.adaptive_threshold = samples, min(samples, 12), noise
    cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces, cy.transmission_bounces = 6, 2, 3, 6
    if not R.enable_gpu():
        cy.device, cy.denoiser = "CPU", "OPENIMAGEDENOISE"
    sc.render.use_motion_blur, sc.render.motion_blur_shutter = True, shutter(fps)
    sc.view_settings.view_transform = "Khronos PBR Neutral"     # keeps the colours of the film pure where they are bright
    sc.view_settings.look = "None"


def save_film(picture, path, sc):
    h, w, _ = picture.shape
    image = bpy.data.images.new("film", w, h, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = picture[::-1]
    image.pixels.foreach_set(rgba.ravel())
    image.save_render(path, scene=sc)
    bpy.data.images.remove(image)


def prepare(opt):
    import grip_showcase_sound
    os.makedirs(FILM, exist_ok=True)
    grip_showcase_sound.make(os.path.join(models.FOLDER, "sound.wav"))
    missing = [m for m in needed_models(opt) if not os.path.exists(models.model_file(m))]
    if missing:
        models.make_models(missing)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.view_settings.view_transform = "Raw"
    form = sc.render.image_settings
    form.file_format, form.color_mode, form.color_depth, form.exr_codec = "OPEN_EXR", "RGB", "16", "DWAA"
    start = time.time()
    wanted = opt["frames"]
    if story.LIQUID != "film" and story.SOLID:
        import grip_showcase_ink as liquid
    else:
        import grip_showcase_film as liquid
    for n, picture in liquid.simulate(Models().meshes, opt["fps"], wanted[-1], seconds=(wanted[0] - 1) / opt["fps"],
                                                        letters=letters.Letters().meshes if story.SOLID else None):
        if picture is not None:
            save_film(picture, film_file(n), sc)
        if n % 20 == 0:
            print("FILM", n, f"{time.time() - start:.0f} s", flush=True)


def needed_models(opt):
    times = [(n - 1) / opt["fps"] for n in range(1, opt["frames"][-1] + 1)]
    found = {a.model for t in times for a in story.scene_at(t)}
    shapes = {models.shape_name(s) for s in models.SHAPE_STEPS}         # the fluid also looks between the frames
    names = {m if isinstance(m, str) else "V" for m in found} | (shapes if any(not isinstance(m, str) for m in found) else set())
    return sorted(names)


def options():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    opt = {"fps": str(FPS), "quality": "low", "frames": "", "out": time.strftime("showcase-%Y%m%d-%H%M")}
    for name in opt:
        if f"-{name}" in raw:
            opt[name] = raw[raw.index(f"-{name}") + 1]
    opt["fps"] = int(opt["fps"])
    span, _, step = (opt["frames"] or f"1-{round(SECONDS * opt['fps'])}").partition("/")
    first, _, last = span.partition("-")
    return dict(opt, frames=range(int(first), int(last or first) + 1, int(step or 1)), prepare="-prepare" in raw)


def main():
    opt = options()
    if opt["prepare"]:
        prepare(opt)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    render_settings(sc, opt["quality"], opt["fps"])
    sc.render.fps = opt["fps"]
    stage, cast, words = Stage(sc), Cast(sc), letters.Letters(sc)
    if words.film:
        stage.glows.append(words.film)
    out = os.path.join(OUT, opt["out"])
    os.makedirs(out, exist_ok=True)
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    start = time.time()
    print(f"PLAN: {len(opt['frames'])} frames at {opt['fps']} fps, quality {opt['quality']} -> {out}", flush=True)
    for n in opt["frames"]:
        stage.show(n, (n - 1) / opt["fps"], cast.show(n, opt["fps"]))
        words.show(n, opt["fps"], shutter(opt["fps"]))
        sc.frame_set(n)
        sc.render.filepath = os.path.join(out, f"frame_{n:04d}.png")
        bpy.ops.render.render(write_still=True)
        if story.light_at((n - 1) / opt["fps"]).rays > 0:
            stage.add_rays(sc.render.filepath, cast.on, words.on.values())
        print("RENDERED", n, f"{time.time() - start:.0f} s", flush=True)


def finish(out, fps):
    import grip_showcase_post
    grip_showcase_post.finish(out, fps)


if __name__ == "__main__":
    main()
