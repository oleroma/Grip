"""add_arch_floor.py: the trigger arch centre never goes lower than the switch.

Olex, 2026-12-18: "make sure that when we change it, center of it never goes lower than button". The arch axis
of every rigged trigger now stays at or above the switch contact (shift z >= 0), whatever the 'button top' and
'arch' handles do: where they would put it lower, the solve uses the smallest radius that keeps it level with
the contact instead (trigger_nodes.build_solve, 'arch floor'). The arch handle shows the radius really used.

This rebuilds the node groups 'trigger top solve' and 'trigger top control' from trigger_nodes.py and swaps them
in for the old ones everywhere (every 'button top control' node keeps its values, links and drivers). Where
nothing hits the floor, nothing changes (max(R, floor) = R exactly).

    python tools/case_rig/add_arch_floor.py [--blend blender/Grip.blend]
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy  # noqa: E402
import addon_utils  # noqa: E402

import trigger_nodes as tn  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))


def snapshot(tree_name):
    """Every node that uses the group: its unlinked input values and its links, by socket name."""
    snap = []
    for ng in bpy.data.node_groups:
        for n in ng.nodes:
            if getattr(n, "node_tree", None) is not None and n.node_tree.name == tree_name:
                vals = {s.name: (tuple(s.default_value) if hasattr(s.default_value, "__len__") else s.default_value)
                        for s in n.inputs if hasattr(s, "default_value") and not s.is_linked}
                ins = [(l.from_node.name, l.from_socket.identifier, l.to_socket.name) for l in ng.links if l.to_node == n]
                outs = [(l.from_socket.name, l.to_node.name, l.to_socket.identifier) for l in ng.links if l.from_node == n]
                snap.append((ng, n.name, vals, ins, outs))
    return snap


def restore(snap):
    bad = 0
    for ng, name, vals, ins, outs in snap:
        n = ng.nodes[name]
        for k, v in vals.items():
            s = n.inputs.get(k)
            if s is None:
                raise RuntimeError(f"{ng.name} > {name}: input '{k}' is gone")
            cur = tuple(s.default_value) if hasattr(s.default_value, "__len__") else s.default_value
            if cur != v:
                s.default_value = v
                bad += 1
        have_in = {(l.from_node.name, l.from_socket.identifier, l.to_socket.name) for l in ng.links if l.to_node == n}
        for fn, fs, ts in ins:
            if (fn, fs, ts) not in have_in:
                src = next(o for o in ng.nodes[fn].outputs if o.identifier == fs)
                ng.links.new(src, n.inputs[ts])
                bad += 1
        have_out = {(l.from_socket.name, l.to_node.name, l.to_socket.identifier) for l in ng.links if l.from_node == n}
        for fs, tn_, ts in outs:
            if (fs, tn_, ts) not in have_out:
                dst = next(i for i in ng.nodes[tn_].inputs if i.identifier == ts)
                ng.links.new(n.outputs[fs], dst)
                bad += 1
    return bad


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=os.path.join(REPO, "blender", "Grip.blend"))
    a = ap.parse_args(argv)
    repos = bpy.context.preferences.extensions.repos
    if "grip_repo" not in {r.module for r in repos}:
        repos.new(name="grip_repo", module="grip_repo", custom_directory=os.path.join(REPO, "extensions"),
                  source="USER")
    for mod in ("combi_export", "blender_tracking", "grip_controls", "orca_3mf"):
        addon_utils.enable("bl_ext.grip_repo." + mod, default_set=True)
    bpy.ops.wm.open_mainfile(filepath=a.blend)
    old_s = bpy.data.node_groups["trigger top solve"]
    old_c = bpy.data.node_groups["trigger top control"]
    if "arch radius" in old_s.interface.items_tree and old_s.interface.items_tree["arch radius"].in_out == "OUTPUT":
        print("already has the arch floor")
        return
    snap = snapshot(old_c.name)
    old_s.name, old_c.name = "trigger top solve (old)", "trigger top control (old)"
    new_s = tn.build_solve()
    new_c = tn.build_control(new_s)
    old_ins = [(i.name, i.socket_type) for i in old_c.interface.items_tree if i.item_type == "SOCKET"]
    new_ins = [(i.name, i.socket_type) for i in new_c.interface.items_tree if i.item_type == "SOCKET"]
    if old_ins != new_ins:
        raise RuntimeError(f"control interface differs:\n{old_ins}\n{new_ins}")
    old_c.user_remap(new_c)
    old_s.user_remap(new_s)
    fixed = restore(snap)
    bpy.data.node_groups.remove(old_c)
    bpy.data.node_groups.remove(old_s)
    print(f"swapped in the arch floor: {len(snap)} control nodes, {fixed} values / links restored")
    bpy.ops.wm.save_as_mainfile(filepath=a.blend, compress=True)
    print("saved", a.blend)


if __name__ == "__main__":
    main()
