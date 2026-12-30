"""One small picture of each printable stick, for the tables in the assembly guides.

  python tools/render/grip_stick_pictures.py [-- name part ...]      only sticks with one of these in their name

Reads the exported STLs, so get them first: git lfs pull -I "orca_slicer/*/parts/sticks/**"
GripX and GripD have the same sticks, so they are read from GripX. Of GripV's tilt ranges only 10 and 20 degrees.
Writes media/sticks/<controller>/<file name>.webp (transparent), all from the same angle and at the same scale, in the
light of the scene "render". Grip.blend is only read.
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy
from mathutils import Vector

import grip_quick_look
import grip_render as R

SIZE = (720, 720)                            # pixels
VIEW = Vector((0.0, -1.0, 0.75))             # from the player's side and above, as in the 3/4 views
WIDTH = 27.0                                 # mm across a picture: the widest stick is 22, the tallest 17
SOURCES = {"gripv": ["orca_slicer/GripV/parts/sticks/**/*_10_deg.stl", "orca_slicer/GripV/parts/sticks/**/*_20_deg.stl"],
           "gripx": ["orca_slicer/GripX/parts/sticks/**/*.stl"]}


def main():
    wanted = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    bpy.ops.wm.open_mainfile(filepath=R.BLEND, load_ui=False)
    D = bpy.data
    src = D.scenes[R.SCENE]
    sc = D.scenes.new("stick pictures")
    bpy.context.window.scene = sc
    for k in ("system", "scale_length", "length_unit"):
        setattr(sc.unit_settings, k, getattr(src.unit_settings, k))
    R.render_settings(sc)
    mat = D.materials[R.MATERIAL]
    grip_quick_look.apply_medium(sc, mat)
    sc.cycles.samples = 32
    sc.render.resolution_x, sc.render.resolution_y = SIZE
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "WEBP"
    sc.render.image_settings.quality = 85
    sc.world = src.world
    sc.collection.children.link(D.collections[R.STAGE])
    cam = D.objects.new("stick camera", D.cameras.new("stick camera"))
    cam.data.type, cam.data.ortho_scale, cam.data.clip_end = "ORTHO", WIDTH, 2000
    cam.rotation_euler = VIEW.to_track_quat("Z", "Y").to_euler()
    sc.collection.objects.link(cam)
    sc.camera = cam
    for controller, patterns in SOURCES.items():
        out = os.path.join(R.REPO, "media", "sticks", controller)
        for path in sorted(p for pattern in patterns for p in glob.glob(os.path.join(R.REPO, pattern), recursive=True)):
            name = os.path.splitext(os.path.basename(path))[0].replace("(", "").replace("%)", "")
            if wanted and not any(w in name for w in wanted):
                continue
            with open(path, "rb") as f:
                if f.read(7) == b"version":
                    sys.exit(f"{path} is only a Git LFS pointer: git lfs pull -I \"orca_slicer/*/parts/sticks/**\"")
            bpy.ops.wm.stl_import(filepath=path)
            ob = bpy.context.object
            me = ob.data
            colour = me.attributes.new("grip_color", "FLOAT", "FACE")
            colour.data.foreach_set("value", [0.0] * len(me.polygons))
            me.materials.append(mat)
            me.shade_smooth()
            me.set_sharp_from_angle(angle=0.42)
            co = [v.co for v in me.vertices]
            low, high = (Vector([f(c[i] for c in co) for i in range(3)]) for f in (min, max))
            ob.location = Vector((0, 0, 45)) - (low + high) / 2
            ob.location.z = 45 - low.z                               # all stand on the same height
            cam.location = Vector((0, 0, 45 + 7.6)) + VIEW.normalized() * 300
            sc.render.filepath = os.path.join(out, name + ".webp")
            bpy.ops.render.render(write_still=True, scene=sc.name)
            D.objects.remove(ob)
            D.meshes.remove(me)
            print("STICK", controller, name, flush=True)


if __name__ == "__main__":
    main()
