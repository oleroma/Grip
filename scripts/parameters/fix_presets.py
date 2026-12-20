"""Point the combi_export presets at the variant layers, after variant_layers.py.

    blender -b --python scripts/parameters/fix_presets.py -- blender/Grip.blend

The old presets overrode inputs of the old part groups (dpad stick parameters, capacitive plate parameters, the
stick and R4 menu switches) and swept the old `style` menu. Now:
  - an override names the layer group that holds the value (GripV / GripX / GripD <part> parameters)
  - GripX scene: every preset sweeps `variant` GripX / GripD (Triggers: one each), each into its own folder
    orca_slicer/GripX and orca_slicer/GripD; nothing in the file names says xbox / dualsense / style any more
  - GripV scene: unchanged folders and names
The stick top menus are Menu Switches in the stick part groups (variant_layers.stick_menus).
Saving the file writes blender/<scene>_preset.json again (combi_export's save handler).
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "extensions")))


def node_key(group, node):
    n = bpy.data.node_groups[group].nodes[node]
    return f"{n.name} [{n.node_tree.name if n.type == 'GROUP' and n.node_tree else n.type}]"


def value(menu="", string="", tag=None, dir=None):
    return {"value_string": string, "value_menu": menu, "use_tag": tag is not None, "tag": tag or "",
            "use_dir": dir is not None, "dir_tag": dir or "", "use_sweep": False, "sweep_range": "",
            "sweep_start": "0", "sweep_step": "1", "sweep_count": "2"}


def remap_input(scene, group, node, inp):
    """New (group, node, input, values function) for an old override, or None to drop it; False keeps it."""
    V = scene  # GripV or GripX: the layer that holds the scene's own value
    if group == "dpad stick parameters":
        g = f"{V} dpad stick parameters"
        return g, node_key(g, g), "dpad stick", None
    if group == "capacitive plate parameters" or (group.endswith(" abxy") and inp == "capacitive"):
        g = f"{V} abxy parameters"
        literal = group == "capacitive plate parameters"   # case: cap_plate / cap_knob, part: plate / knob

        def knob(vals):
            out = []
            for v in vals:
                k = v["value_menu"] == "knob"
                word = ("cap_" if literal else "") + ("knob" if k else "plate")
                nv = dict(v, override_type=None, value_menu=str(k))
                nv.pop("override_type")
                if nv["use_tag"]: nv["tag"] = word
                if nv["use_dir"]: nv["dir_tag"] = word
                out.append(nv)
            return out
        return g, node_key(g, g), "knob", (knob, "BOOLEAN")
    if group == "GripX stick L parameters" and node.startswith("Menu Switch"):
        return group, node_key(group, "stick menu"), "Menu", None
    if group == "GripX stick R parameters" and node.startswith("Menu Switch"):
        return group, node_key(group, "Menu"), "Menu", None
    if group == "GripX stick R parameters" and inp == "top curvature":
        return group, node_key(group, "top curvature"), "Menu", None
    if group == "GripX R4 parameters" and node.startswith("Menu Switch"):
        return "GripD R4 parameters", node_key("GripD R4 parameters", "Menu Switch"), "Menu", None
    if group == "GripV stick L parameters":
        if inp in ("top shape", "top curvature", "texture type"):
            return group, node_key(group, inp), "Menu", None
        return group, node_key(group, group), inp, None
    if group == "global" and inp == "style":
        return None
    return False


def fix_nodegroups(scene, ngs):
    out = []
    for ng in ngs:
        for n in ng["nodes"]:
            for i in n["inputs"]:
                r = remap_input(scene, ng["group"], n["name"], i["name"])
                if r is False:
                    tgt = (ng["group"], n["name"])
                elif r is None:
                    continue
                else:
                    g, nk, name, fn = r
                    i = dict(i, name=name)
                    if fn:
                        f, typ = fn
                        i["values"] = f([dict(v) for v in i["values"]])
                        if typ: i["override_type"] = typ
                    tgt = (g, nk)
                gd = next((x for x in out if x["group"] == tgt[0]), None)
                if gd is None:
                    gd = {"group": tgt[0], "sub_path": ng["sub_path"] if tgt[0] == ng["group"] else "", "tag": ng["tag"] if tgt[0] == ng["group"] else "", "nodes": []}
                    out.append(gd)
                nd = next((x for x in gd["nodes"] if x["name"] == tgt[1]), None)
                if nd is None:
                    nd = {"name": tgt[1], "sub_path": n["sub_path"], "tag": n["tag"], "inputs": []}
                    gd["nodes"].append(nd)
                if not any(x["name"] == i["name"] for x in nd["inputs"]):
                    nd["inputs"].append(i)
    return out


def walk(scene, d):
    d["global_nodegroups"] = fix_nodegroups(scene, d["global_nodegroups"])
    for p in d["presets"]:
        p["nodegroups"] = fix_nodegroups(scene, p["nodegroups"])
        for c in p["collections"]:
            c["nodegroups"] = fix_nodegroups(scene, c["nodegroups"])
            for o in c["objects"]:
                o["nodegroups"] = fix_nodegroups(scene, o["nodegroups"])


def variant_folders(d):
    """GripX scene: root orca_slicer; each preset sweeps variant into GripX/ and GripD/ (Triggers split by variant).
    A preset-level folder comes after the preset prefix, so the prefix moves into the collection sub-folders."""
    d["root_dir"] = "//../orca_slicer"
    for ng in d["global_nodegroups"]:
        for n in ng["nodes"]:
            n["inputs"] = [i for i in n["inputs"] if i["name"] != "variant"]
        ng["nodes"] = [n for n in ng["nodes"] if n["inputs"]]
    d["global_nodegroups"] = [ng for ng in d["global_nodegroups"] if ng["nodes"]]
    gkey = node_key("global", "global parameters")
    for p in d["presets"]:
        if p["name"] == "Triggers Xbox":
            p["name"], variants = "Triggers GripX", ["GripX"]
        elif p["name"] == "Triggers DualSense":
            p["name"], variants = "Triggers GripD", ["GripD"]
        else:
            variants = ["GripX", "GripD"]
        prefix = p["preset_prefix"].strip("/\\")
        if prefix:
            for c in p["collections"]:
                c["sub_path"] = prefix + ("/" + c["sub_path"] if c["sub_path"] else "")
            p["preset_prefix"] = ""
        ng = next((x for x in p["nodegroups"] if x["group"] == "global"), None)
        if ng is None:
            ng = {"group": "global", "sub_path": "", "tag": "", "nodes": []}
            p["nodegroups"].insert(0, ng)
        nd = next((x for x in ng["nodes"] if x["name"] == gkey), None)
        if nd is None:
            nd = {"name": gkey, "sub_path": "", "tag": "", "inputs": []}
            ng["nodes"].insert(0, nd)
        nd["inputs"].insert(0, {"name": "variant", "override_type": "MENU",
                                "values": [value(menu=v, dir="*") for v in variants]})


def main():
    path = sys.argv[sys.argv.index("--") + 1]
    bpy.ops.wm.open_mainfile(filepath=path, load_ui=True)
    import combi_export
    from combi_export import data
    from combi_export.common import raw_edits
    if not hasattr(bpy.types.Scene, "batch_stl_root_dir"):
        combi_export.register()
    for name in ("GripV", "GripX"):
        sc = bpy.data.scenes[name]
        d = data.copy_setup_to_dict(sc)
        walk(name, d)
        if name == "GripX":
            variant_folders(d)
        with raw_edits():
            sc.batch_stl_presets.clear()
            sc.batch_stl_global_nodegroups.clear()
            sc.batch_stl_root_dir = d["root_dir"]
            for ngd in d["global_nodegroups"]:
                data.paste_ng_from_dict(sc.batch_stl_global_nodegroups, ngd)
            for pd in d["presets"]:
                data.paste_preset_from_dict(sc.batch_stl_presets.add(), pd)
        data.ensure_preset_uids(sc)
        print(name, "presets:", [p.name for p in sc.batch_stl_presets])
    bpy.ops.wm.save_mainfile(filepath=path)
    print("saved", path)


if __name__ == "__main__":
    main()
