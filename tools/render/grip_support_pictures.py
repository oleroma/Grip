"""Pictures of the support and blocker areas, for people who print from the STLs.

Reads built 3MF projects (build/3mf_builds, or the grip-parts zip of a CI build): how each part lies on the plate, the
areas painted as support or blocker, and the support settings. One picture a part: on the left as it lies on the
plate, on the right seen from straight below, with support in green and blocked areas in red. --quarter adds
a 3/4 view from below, for areas that the part itself hides from straight below. The background is transparent.

    blender -b --python tools/render/grip_support_pictures.py -- --out build/supports [--quarter] <project.3mf> [<name part> ...]

A name part picks the STLs whose name contains it, "=<name>" the one with exactly that name. Without one, every
marked part of the project is rendered.
"""

import json
import math
import os
import re
import sys
import zipfile

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

SUPPORT, BLOCKED = 1, 2
MODELLED = "scrollwheel_holder"  # has a support in its model: a loose piece on the plate, snapped off after printing
COLOURS = ((0.36, 0.37, 0.39), (0.0, 0.42, 0.10), (0.75, 0.02, 0.015))
PLATE = (0.035, 0.04, 0.05)
VIEW = 35  # degrees above the plate of the left view
QUARTER = 38, 30  # degrees below the plate and to the side of the 3/4 view
SAMPLES = 32
WIDTH = 1600


def parts(path):
    """Name, vertices as the part lies on the plate, triangles, paint and settings of each part of a project."""
    with zipfile.ZipFile(path) as z:
        root = z.read("3D/3dmodel.model").decode()
        config = z.read("Metadata/model_settings.config").decode()
        project = json.loads(z.read("Metadata/project_settings.config"))
        where = {m[1]: re.findall(r'p:path="/([^"]+)" objectid="(\d+)"', m[2])
                 for m in re.finditer(r'<object id="(\d+)"[^>]*>(.*?)</object>', root, re.S)}
        turned = dict(re.findall(r'<item objectid="(\d+)"[^>]*?transform="([^"]+)"', root))
        for number, body in re.findall(r'\n  <object id="(\d+)">(.*?)</object>', config, re.S):
            own = dict(re.findall(r'key="([^"]+)" value="([^"]*)"', body.split("<part")[0]))
            name = os.path.splitext(own["name"])[0]

            def read(number=number, own=own):
                file, mesh = where[number][0]  # the first part is the printed one, the others are modifiers
                text = re.search(r'<object id="%s".*?</object>' % mesh, z.read(file).decode(), re.S)[0]
                verts = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', text), float)
                rows = re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"([^>]*)', text)
                paint = [re.search(r'paint_supports="(\w+)"', row[3]) for row in rows]
                if any(p and p[1] not in "48" for p in paint):
                    raise SystemExit("%s: an area ends inside a triangle, which is not read yet" % own["name"])
                verts = verts @ np.array(turned[number].split()[:9], float).reshape(3, 3)
                verts -= [*(verts.min(0) + verts.max(0))[:2] / 2, verts[:, 2].min()]
                return (verts, np.array([row[:3] for row in rows], int),
                        np.array([int(p[1]) // 4 if p else 0 for p in paint]), {**project, **own})
            yield name, read


def areas(verts, tris, paint, settings):
    """What Orca does with the paint: 0, SUPPORT or BLOCKED for each triangle.

    Only faces that look down can be supported. With automatic supports the flat overhangs count too, when they are
    flatter than the threshold angle and, if supports stand on the plate only, have nothing below them.
    """
    a, b, c = (verts[tris[:, i]] for i in range(3))
    normal = np.cross(b - a, c - a)
    down = -normal[:, 2] / np.maximum(np.linalg.norm(normal, axis=1), 1e-12)
    marks = np.where(down > 0.01, paint, 0)
    if settings.get("enable_support") == "0":
        return marks * 0
    if "auto" in settings["support_type"]:
        centre = (a + b + c) / 3
        flat = np.flatnonzero((marks == 0) & (centre[:, 2] > 0.35)
                              & (down > math.cos(math.radians(float(settings["support_threshold_angle"])))))
        if settings.get("support_on_build_plate_only") == "1":
            tree = BVHTree.FromPolygons(verts.tolist(), tris.tolist())
            flat = [i for i in flat if tree.ray_cast(centre[i] - (0, 0, 0.02), (0, 0, -1))[0] is None]
        marks[flat] = SUPPORT
    return marks


def modelled_support(verts, tris):
    """The triangles of the loose pieces that stand on the plate, without the biggest one, the part itself."""
    same = np.unique(np.round(verts, 3), axis=0, return_inverse=True)[1].ravel()[tris]
    piece = np.arange(same.max() + 1)
    while True:  # every corner takes the lowest number among its triangles, until nothing changes
        lowest = piece[same].min(axis=1)
        new = piece.copy()
        np.minimum.at(new, same, lowest[:, None])
        if (new == piece).all():
            break
        piece = new
    number = piece[same[:, 0]]
    standing = [n for n in np.unique(number) if verts[tris[number == n]][:, :, 2].min() < 0.05]
    part = max(standing, key=lambda n: np.ptp(verts[tris[number == n]].reshape(-1, 3), axis=0).prod())
    return np.isin(number, [n for n in standing if n != part])


def material(colour, rough=0.75):
    m = bpy.data.materials.new("colour")
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1)
    shader.inputs["Roughness"].default_value = rough
    return m


def picture(verts, tris, marks, path, quarter=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    mesh = bpy.data.meshes.new("part")
    mesh.vertices.add(len(verts))
    mesh.vertices.foreach_set("co", verts.ravel())
    mesh.loops.add(tris.size)
    mesh.loops.foreach_set("vertex_index", tris.ravel())
    mesh.polygons.add(len(tris))
    mesh.polygons.foreach_set("loop_start", np.arange(0, tris.size, 3))
    mesh.polygons.foreach_set("material_index", marks.astype(np.int32))
    for colour in COLOURS:
        mesh.materials.append(material(colour))
    mesh.update()
    mesh.shade_flat()

    size = np.ptp(verts, axis=0)
    margin = 0.06 * max(size)
    w, d, t = size[0] / 2 + margin, size[1] / 2 + margin, 0.015 * max(size)
    slab = bpy.data.meshes.new("plate")
    slab.from_pydata([(x, y, z) for z in (-t, -0.01) for x, y in ((-w, -d), (w, -d), (w, d), (-w, d))], [],
                     [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    slab.materials.append(material(PLATE, 0.9))

    # The camera looks along -Z; each copy is turned towards it, side by side on the same height
    middle = Matrix.Translation((0, 0, -size[2] / 2))
    views = [((mesh, slab), Matrix.Rotation(math.radians(VIEW - 90), 4, "X") @ middle),
             ((mesh,), Matrix.Rotation(math.pi, 4, "Y") @ middle)]
    if quarter:
        views.append(((mesh,), Matrix.Rotation(math.radians(-90 - QUARTER[0]), 4, "X")
                      @ Matrix.Rotation(math.radians(QUARTER[1]), 4, "Z") @ middle))
    edge, low, high = 0.0, 0.0, 0.0
    for datas, turn in views:
        points = np.array([turn @ v.co for data in datas for v in data.vertices])
        lo, hi = points.min(0), points.max(0)
        shift = Matrix.Translation((edge - lo[0], -(lo[1] + hi[1]) / 2, 0))
        edge += hi[0] - lo[0] + margin
        low, high = min(low, (lo[1] - hi[1]) / 2), max(high, (hi[1] - lo[1]) / 2)
        for data in datas:
            thing = bpy.data.objects.new(data.name, data)
            thing.matrix_world = shift @ turn
            scene.collection.objects.link(thing)
    wide, tall = edge - margin, high - low

    camera = bpy.data.cameras.new("camera")
    camera.type = "ORTHO"
    camera.ortho_scale = wide * 1.02
    camera.clip_end = 5000
    scene.camera = bpy.data.objects.new("camera", camera)
    scene.camera.location = (wide / 2, 0, 1000)
    scene.collection.objects.link(scene.camera)
    for direction, strength in (((-0.5, 0.7, 1), 2.2), ((0.8, -0.2, 1), 0.7)):
        sun = bpy.data.lights.new("sun", "SUN")
        sun.energy, sun.angle = strength, 0.3
        light = bpy.data.objects.new("sun", sun)
        light.rotation_euler = Vector(direction).to_track_quat("Z", "Y").to_euler()
        scene.collection.objects.link(light)
    scene.world = bpy.data.worlds.new("world")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes["Background"].inputs
    background[0].default_value, background[1].default_value = (1, 1, 1, 1), 0.9

    render = scene.render
    render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = True
    render.film_transparent = True
    render.resolution_x = WIDTH
    render.resolution_y = math.ceil(WIDTH * (tall / wide / 1.02 + 0.02))
    scene.view_settings.view_transform = "Standard"
    render.image_settings.file_format = "WEBP"
    render.image_settings.color_mode = "RGBA"
    render.image_settings.quality = 85
    render.filepath = os.path.abspath(path)
    bpy.ops.render.render(write_still=True)


def main(args):
    out = args.pop(args.index("--out") + 1) if "--out" in args else "build/supports"
    quarter = "--quarter" in args
    args = [a for a in args if a not in ("--out", "--quarter")]
    project, wanted = args[0], args[1:]
    controller = os.path.basename(project).split("_")[0]
    os.makedirs(out, exist_ok=True)
    for name, read in parts(project):
        if wanted and not any(name == w[1:] if w.startswith("=") else w in name for w in wanted):
            continue
        verts, tris, paint, settings = read()
        if not wanted and not paint.any():
            continue
        marks = areas(verts, tris, paint, settings)
        if name == MODELLED:
            marks[modelled_support(verts, tris)] = SUPPORT
        path = os.path.join(out, "%s_%s.webp" % (controller, re.sub(r"[^\w-]+", "_", name).strip("_")))
        picture(verts, tris, marks, path, quarter)
        print("PICTURE", path)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
