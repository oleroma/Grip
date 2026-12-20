"""One basemesh collection per variant (Olex, 2026-12-20): no more styles.

Before: basemesh > basemesh GripX > basemesh xbox style (basemesh_X_style) + basemesh dualsense style
(basemesh_D_style). After: basemesh > basemesh GripV / GripX / GripD / GripS, each holding one object of the same
name. Scenes GripX and GripD link only their own collection (rig scenes already did). The case reads the cages by
Collection Info, so nothing else changes.

    python basemesh_per_variant.py <Grip.blend>
"""
import sys

import bpy

LC_PROPS = ("exclude", "hide_viewport", "holdout", "indirect_only")


def lc_state(scene):
    """name -> layer collection settings of the scene's top collections."""
    return {lc.name: {p: getattr(lc, p) for p in LC_PROPS} for lc in scene.view_layers[0].layer_collection.children}


def relink(parent, names):
    """Make parent's children exactly `names`, in order."""
    for c in list(parent.children):
        parent.children.unlink(c)
    for n in names:
        parent.children.link(bpy.data.collections[n])


def main(blend):
    bpy.ops.wm.open_mainfile(filepath=blend, load_ui=True)
    data = bpy.data
    group = data.collections["basemesh GripX"]
    xbox, ds = data.collections["basemesh xbox style"], data.collections["basemesh dualsense style"]
    scene_children = {s.name: [c.name for c in s.collection.children] for s in data.scenes}
    window = bpy.context.window_manager.windows[0]
    home = window.scene
    states = {}
    for s in data.scenes:  # layer collections exist only once a scene has been shown
        window.scene = s
        states[s.name] = lc_state(s)
    window.scene = home

    group.name = "basemesh GripX (styles)"
    xbox.name, ds.name = "basemesh GripX", "basemesh GripD"
    for old, new in (("basemesh_X_style", "basemesh GripX"), ("basemesh_D_style", "basemesh GripD")):
        ob = data.objects[old]
        ob.name = new
        if ob.data.users == 1:
            ob.data.name = new
    # scene children and layer states were read under the old names: map old -> new per scene
    for name, children in scene_children.items():
        scene = data.scenes[name]
        rename = {"basemesh xbox style": "basemesh GripX", "basemesh dualsense style": "basemesh GripD"}
        if name in ("GripX", "GripD"):
            rename["basemesh GripX"] = f"basemesh {name}"  # the old styles group -> the scene's own cage
        new_children = [rename.get(c, c) for c in children]
        if new_children == children and name not in ("GripX", "GripD"):  # same name, other collection there
            continue
        back = {v: k for k, v in rename.items() if k in children}
        window.scene = scene
        relink(scene.collection, new_children)
        for lc in scene.view_layers[0].layer_collection.children:
            for p, v in states[name].get(back.get(lc.name, lc.name), {}).items():
                setattr(lc, p, v)
        window.scene = home
    order = [n for n in ("basemesh GripV", "basemesh GripX", "basemesh GripD", "basemesh GripS")]
    relink(data.collections["basemesh"], order)
    data.collections.remove(group)
    for s in data.scenes:
        print(s.name, [c.name for c in s.collection.children])
    print("basemesh:", [c.name for c in data.collections["basemesh"].children])
    bpy.ops.wm.save_mainfile(filepath=blend)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    main(argv[0])
