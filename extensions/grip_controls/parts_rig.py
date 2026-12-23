"""Parts rig: one armature, 'parts rig', with the handles of the parts every variant shares: sticks, R2/R4 and
R1. The case rigs keep only the grip shape.

Each handle hangs on a socket bone ('<handle> socket', in 'mechanics (do not touch)'). place() puts every socket
where the current variant has that part: the variant's spot is stored on the rig ('sockets': variant index ->
handle -> matrix, constraint limits and widget), and the board moves it by how far the board's footprint for that
part ('board rows') sits from the reference board's. A handle's move is shared by all variants: the 'handles'
group reads the same bones for every variant, each variant with its own driver ranges.

place() runs when the variant or the board changes (message bus), after a file loads, and from the Case rig
panel. It only writes what differs.
"""
import csv
import json
import os

import bpy
from mathutils import Matrix, Vector

from . import resolve

RIG = "parts rig"
SOCKET = " socket"
REFERENCE_BOARD = "alpakka"

# The rows of blender/boards/<board>.csv, in order (tools/board/kicad_board.py NAMES)
BOARD_NAMES = (
    "south", "east", "west", "north", "back", "guide", "start", "left_stick", "right_stick",
    "left_shoulder", "right_shoulder", "dpad_up", "dpad_down", "dpad_left", "dpad_right", "misc1",
    "right_paddle1", "left_paddle1", "right_paddle2", "left_paddle2", "touchpad",
    "misc2", "misc3", "misc4", "misc5", "misc6", "left_trigger", "right_trigger", "usb",
)

_OWNER = object()   # message bus owner
_rows_cache = {}


def rig_object():
    """The parts rig armature, or None in a file without one."""
    ob = bpy.data.objects.get(RIG)
    return ob if ob is not None and ob.type == 'ARMATURE' and "sockets" in ob else None


def spots(rig):
    return json.loads(rig.get("sockets", "{}"))


def board_csv(board):
    if not board or not bpy.data.filepath:
        return None
    return bpy.path.abspath(f"//boards/{board}.csv")


def board_rows(board):
    """{row name: (x, y, present)} of a board CSV, or {} when it can't be read."""
    path = board_csv(board)
    if path is None or not os.path.isfile(path):
        return {}
    key = (path, os.path.getmtime(path))
    if key not in _rows_cache:
        rows = {}
        with open(path, newline="") as f:
            for name, row in zip(BOARD_NAMES, csv.DictReader(f)):
                try:
                    rows[name] = (float(row["x"]), float(row["y"]), row.get("present", "1") != "0")
                except (KeyError, ValueError):
                    continue
        _rows_cache[key] = rows
    return _rows_cache[key]


def board_offset(board, row):
    """How far a part's footprint on `board` sits from the reference board's (Grip X/Y, mm)."""
    if not row or not board or board == REFERENCE_BOARD:
        return Vector((0.0, 0.0, 0.0))
    here, ref = board_rows(board).get(row), board_rows(REFERENCE_BOARD).get(row)
    if here is None or ref is None or not here[2] or not ref[2]:
        return Vector((0.0, 0.0, 0.0))
    return Vector((here[0] - ref[0], here[1] - ref[1], 0.0))


def variant_spots(rig, variant):
    """The spots of a variant: by its variant index (GripD -> 2), else GripV's (index 0)."""
    table = spots(rig)
    value = resolve.variant_value(variant)
    return table.get(str(value)) or table.get("0") or {}


def _matrix(flat):
    return Matrix([flat[i * 4:(i + 1) * 4] for i in range(4)])


def _close(a, b, eps=1e-6):
    return all(abs(x - y) < eps for ra, rb in zip(a, b) for x, y in zip(ra, rb))


def _set(owner, attr, value):
    """Sets an attribute when it differs; returns True when it wrote."""
    old = getattr(owner, attr)
    if hasattr(old, "__len__") and not isinstance(old, str):
        if all(abs(x - y) < 1e-7 for x, y in zip(old, value)):
            return False
    elif old == value:
        return False
    setattr(owner, attr, value)
    return True


def socket_basis(table, name, board, rows):
    """A socket's pose (its matrix_basis): the handle's spot, moved by the board, or for a handle that hangs on
    another handle (R2 arch on R2 button top), its spot as seen from that handle's spot."""
    e = table[name]
    m = _matrix(e["matrix"])
    parent = e.get("parent")
    if parent and parent in table:
        return _matrix(table[parent]["matrix"]).inverted() @ m
    return Matrix.Translation(board_offset(board, rows.get(name))) @ m


def place(rig=None, variant=None, board=None):
    """Puts the sockets, limits and widgets of the parts rig where `variant` on `board` has the parts (default:
    the current ones). Returns True when it changed something; False when nothing differs or there's no rig."""
    rig = rig or rig_object()
    if rig is None or not resolve.is_grip_file():
        return False
    variant = variant or resolve.current_variant()
    board = board or resolve.global_value("board")
    table = variant_spots(rig, variant)
    rows = json.loads(rig.get("board rows", "{}"))
    changed = False
    for name, e in table.items():
        pb, sock = rig.pose.bones.get(name), rig.pose.bones.get(name + SOCKET)
        if pb is None or sock is None:
            continue
        basis = socket_basis(table, name, board, rows)
        if not _close(sock.matrix_basis, basis):
            sock.matrix_basis = basis
            changed = True
        for cname, props in e.get("constraints", {}).items():
            con = pb.constraints.get(cname)
            if con is not None:
                for attr, value in props.items():
                    changed = _set(con, attr, value) or changed
        shape = e.get("shape")
        if shape is not None:
            ob = bpy.data.objects.get(shape["object"]) if shape.get("object") else None
            if pb.custom_shape != ob:
                pb.custom_shape = ob
                changed = True
            for attr in ("custom_shape_scale_xyz", "custom_shape_translation", "custom_shape_rotation_euler",
                         "use_custom_shape_bone_size"):
                if attr in shape:
                    changed = _set(pb, attr, shape[attr]) or changed
            target = rig.pose.bones.get(shape.get("transform") or "")
            if pb.custom_shape_transform != target:
                pb.custom_shape_transform = target
                changed = True
    placed = f"{variant} on {board}"
    if rig.get("placed") != placed:
        rig["placed"] = placed
        changed = True
    if changed:
        rig.update_tag()
    return changed


def place_safely(*_args):
    try:
        place()
    except Exception as e:  # a callback must not raise into Blender's event loop
        print(f"Grip Controls: could not place the parts rig: {e}")


def subscribe():
    """Places the parts rig whenever the global variant or board changes. Loading a file clears this."""
    bpy.msgbus.clear_by_owner(_OWNER)
    for name in ("variant", "board"):
        socket = resolve.global_socket(name)
        if socket is not None:
            bpy.msgbus.subscribe_rna(key=socket.path_resolve("default_value", False), owner=_OWNER, args=(),
                                     notify=place_safely)


def unsubscribe():
    bpy.msgbus.clear_by_owner(_OWNER)


class GRIP_OT_parts_rig_place(bpy.types.Operator):
    bl_idname = "grip.parts_rig_place"
    bl_label = "Place handles"
    bl_description = "Put the part handles where the current variant and board have the parts"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return rig_object() is not None

    def execute(self, context):
        place()
        rig = rig_object()
        self.report({'INFO'}, f"Part handles placed for {rig.get('placed', '?')}")
        return {'FINISHED'}


classes = (GRIP_OT_parts_rig_place,)
