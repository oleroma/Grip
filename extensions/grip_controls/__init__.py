"""Grip Controls: a "Grip" tab in the 3D Viewport sidebar with the settings of Grip.blend people change most.

resolve.py finds the node inputs (no drawing), ui.py draws them, sync.py keeps the global variant in step with the
scene shown, parts_rig.py puts the part handles where the variant and board have the parts. See README.md.
"""
import sys

_MODULES = ("layers", "resolve", "parts_rig", "sync", "release", "rig", "ui")

if "bpy" in locals():
    # Reload Scripts runs this file again but keeps the submodules: reload them too, dependencies first
    import importlib
    for _name in _MODULES:
        if f"{__name__}.{_name}" in sys.modules:
            importlib.reload(sys.modules[f"{__name__}.{_name}"])

import bpy

from . import parts_rig, release, rig, sync, ui


def register():
    for cls in ui.classes + rig.classes + parts_rig.classes:
        bpy.utils.register_class(cls)
    release.register()
    sync.register()


def unregister():
    sync.unregister()
    release.unregister()
    for cls in reversed(ui.classes + rig.classes + parts_rig.classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
