"""What the Orca tab saves in the .blend file (Scene.orca_reload): the projects, each a 3MF file with plates, each
plate with the parts it holds. Paths of parts are joined from the STL root, the project's and plate's STL folders and
the part's own path, like Combi Export joins its folders."""
import math
import os
import re

import bpy

from . import combi, paths
from .paths import relative_to  # noqa: F401  (used by the operators)

DEFAULT_GAP = 5.0  # mm between parts on a plate


def _seam_poll(self, obj):
    return obj.type in {'CURVE', 'MESH'}


def _clear_mark(self, context):
    self.mark = 'NONE'
    self.mark_note = ""


MARKS = (('NONE', "None", "Nothing to check"),
         ('WARNING', "Check", "Works, but check it"),
         ('ERROR', "Not sure", "Not sure, so nothing was taken"))


class OrcaCopy(bpy.types.PropertyGroup):
    placed: bpy.props.BoolProperty(
        name="Placed", default=False,
        description="This copy has its spot. Off: the next Build nests it in free space and records where it went")
    x: bpy.props.FloatProperty(
        name="X", subtype='DISTANCE', precision=2,
        description="Where the centre of the copy's footprint stands, from the plate's front left corner")
    y: bpy.props.FloatProperty(
        name="Y", subtype='DISTANCE', precision=2,
        description="Where the centre of the copy's footprint stands, from the plate's front left corner")
    turn: bpy.props.FloatProperty(
        name="Turn", subtype='ANGLE', soft_min=-math.pi, soft_max=math.pi,
        description="Turn of this copy around the vertical, on top of the part's own Turn")


def _get_copies(self):
    n = len(self.instances)
    if n:
        return n
    try:
        return max(1, int(self.get("copies", 1)))  # saved before each copy had its spot
    except (TypeError, ValueError):
        return 1


def _set_copies(self, value):
    value = max(1, int(value))
    if not len(self.instances):
        for _ in range(_get_copies(self)):
            self.instances.add()
    while len(self.instances) < value:
        self.instances.add()
    while len(self.instances) > value:
        self.instances.remove(len(self.instances) - 1)


SETUP_KEYS = ("up", "angle", "mirror", "seam", "support", "orca_object", "orca_part")  # shared by an object's parts


class OrcaSetup(bpy.types.PropertyGroup):
    """How the parts exported from a Blender object stand and print (Object.orca_reload_setup): every linked part
    without "Own setup" uses it, on every plate of every project."""
    has: bpy.props.BoolProperty(options={'HIDDEN'})  # set once a part was linked: the values below are in use
    up: bpy.props.FloatVectorProperty(
        name="Up", size=3, subtype='XYZ', default=(0.0, 0.0, 1.0),
        description="The direction of the object (in Blender, as exported) that points up on the build plate, for "
                    "every part exported from it")
    angle: bpy.props.FloatProperty(
        name="Turn", subtype='ANGLE', default=0.0, soft_min=-math.pi, soft_max=math.pi,
        description="Turn around the up axis once the part stands on the plate")
    mirror: bpy.props.BoolProperty(name="Mirror", default=False,
                                   description="Mirror the parts across their own X axis before standing them up")
    seam: bpy.props.PointerProperty(
        name="Seam", type=bpy.types.Object, poll=_seam_poll,
        description="Curve or mesh that marks the seam of every part exported from this object. It is snapped "
                    "onto each part's surface, so one line serves every tolerance")
    support: bpy.props.PointerProperty(
        name="Support", type=bpy.types.Object, poll=_seam_poll,
        description="Helper mesh lying on the surface where every part exported from this object needs support: "
                    "all its faces, or only the ones marked Support and Blocker. It goes on top of the faces marked "
                    "on this object itself")
    orca_object: bpy.props.StringProperty(options={'HIDDEN'})  # Orca object settings (JSON pairs)
    orca_part: bpy.props.StringProperty(options={'HIDDEN'})  # Orca part settings (JSON pairs)


MODIFIER_KINDS = (('modifier_part', "Modifier", "Changes Orca settings where it overlaps the part (its own settings)"),
                  ('negative_part', "Negative part", "Cuts its shape out of the part"),
                  ('support_enforcer', "Support enforcer", "Orca puts support where it overlaps the part"),
                  ('support_blocker', "Support blocker", "Orca puts no support where it overlaps the part"))


class OrcaModifier(bpy.types.PropertyGroup):
    """An STL put inside a part's object in Orca, where it stands in Blender relative to the part (both exported in
    the same space): a modifier with its own settings, a negative part or a support enforcer or blocker."""
    use: bpy.props.BoolProperty(name="Build", default=True, description="Put this modifier in the part's object")
    name: bpy.props.StringProperty(name="Name", description="Name in Orca's object list. Empty: the STL's file name")
    path: bpy.props.StringProperty(
        name="STL", description="The modifier's STL, from the plate's folder like the part's. Use / between folders")
    kind: bpy.props.EnumProperty(name="Type", items=MODIFIER_KINDS, default='modifier_part',
                                 description="What Orca does with it")
    orca_part: bpy.props.StringProperty(
        options={'HIDDEN'}, description="The modifier's own Orca settings (JSON key, value pairs)")

    def label(self):
        return self.name or os.path.basename(self.path.replace("\\", "/")) or "modifier"


class OrcaPart(bpy.types.PropertyGroup):
    use: bpy.props.BoolProperty(name="Build", default=True, description="Put this part on its plate")
    name: bpy.props.StringProperty(
        name="Name", description="Name of the part in Orca's object list. Empty: the STL's file name")
    path: bpy.props.StringProperty(
        name="STL", description="The STL file, below the STL root and the project's and plate's STL folders. "
                                "Use / between folders", update=_clear_mark)
    mark: bpy.props.EnumProperty(name="Mark", items=MARKS, default='NONE',
                                 description="What the last Import or Build found about this part")
    mark_note: bpy.props.StringProperty(name="Why", description="Why the part is marked")
    up: bpy.props.FloatVectorProperty(
        name="Up", size=3, subtype='XYZ', default=(0.0, 0.0, 1.0),
        description="The direction of the part (in Blender, as exported) that points up on the build plate. "
                    "0, 0, -1 prints it upside down; 0, 1, 0 lays its front face on the plate")
    angle: bpy.props.FloatProperty(
        name="Turn", subtype='ANGLE', default=0.0, soft_min=-math.pi, soft_max=math.pi,
        description="Turn around the up axis once the part stands on the plate")
    instances: bpy.props.CollectionProperty(type=OrcaCopy)
    instance_index: bpy.props.IntProperty()
    copies: bpy.props.IntProperty(name="Copies", min=1, soft_max=20, get=_get_copies, set=_set_copies,
                                  description="How many of this part go on the plate. A new copy is nested by the "
                                              "next Build, which records its spot")
    orca_object: bpy.props.StringProperty(
        options={'HIDDEN'}, description="The object's own Orca settings, saved by Import (JSON key, value pairs)")
    orca_part: bpy.props.StringProperty(
        options={'HIDDEN'}, description="The part's own Orca settings, saved by Import (JSON key, value pairs)")
    mirror: bpy.props.BoolProperty(
        name="Mirror", default=False,
        description="Mirror the part across its own X axis before standing it up: a part mirrored in Orca "
                    "imports as its original shape with this ticked, and builds back mirrored")
    seam: bpy.props.PointerProperty(
        name="Seam", type=bpy.types.Object, poll=_seam_poll,
        description="Curve or mesh that marks this part's seam: a curve's splines, the edges of a mesh made of edges "
                    "only, or the edges marked as seam of a mesh with faces. Draw it on the part's surface")
    support: bpy.props.PointerProperty(
        name="Support", type=bpy.types.Object, poll=_seam_poll,
        description="Helper mesh lying on the part's surface where it needs support: all its faces, or only the ones "
                    "marked Support and Blocker. It goes on top of the faces marked on the object the part is "
                    "exported from")
    source: bpy.props.PointerProperty(
        name="Object", type=bpy.types.Object,
        description="The Blender object this part's STL is exported from (Combi Export says which). Up, Turn, "
                    "Mirror, Seam, Support and the Orca part settings are then the object's, shared by every part "
                    "exported from it, unless Own setup is ticked")
    modifiers: bpy.props.CollectionProperty(type=OrcaModifier)
    modifier_index: bpy.props.IntProperty()
    own: bpy.props.BoolProperty(
        name="Own setup", default=False,
        description="This part keeps its own Up, Turn, Mirror, Seam, Support and Orca part settings instead of its "
                    "object's")

    def label(self):
        return self.name or os.path.basename(self.path.replace("\\", "/")) or "part"


class OrcaPlate(bpy.types.PropertyGroup):
    use: bpy.props.BoolProperty(name="Build", default=True, description="Put this plate in the project")
    name: bpy.props.StringProperty(
        name="Name", default="Plate",
        description="Name of the plate in Orca. With \"Plate names are folders\" on, also its folder below the "
                    "project's STL folder (tight/cap_loose): renaming it points the plate at another folder, red "
                    "when there is no such folder")
    gap: bpy.props.FloatProperty(
        name="Gap", subtype='DISTANCE', default=DEFAULT_GAP, min=0.0, soft_max=30.0, precision=1,
        description="Space between the parts on this plate, and half of it to the plate's edge")
    stl_folder: bpy.props.StringProperty(
        name="STL folder", description="Folder of this plate's parts, below the project's STL folder. "
                                       "Use / between folders")
    orca_meta: bpy.props.StringProperty(
        options={'HIDDEN'}, description="The plate's own Orca settings, saved by Import (JSON key, value pairs)")
    parts: bpy.props.CollectionProperty(type=OrcaPart)
    part_index: bpy.props.IntProperty()


_combi_items = []  # kept alive here: Blender keeps no copy of the strings an items callback returns


def _combi_preset_items(self, context):
    scene = context.scene if context is not None else bpy.context.scene
    _combi_items[:] = [('NONE', "None", "Not linked to a Combi Export preset", 'BLANK1', 0)]
    _combi_items.extend((key, name, "Combi Export preset " + name, 'PRESET', i + 1)
                        for i, (key, name) in enumerate(combi.presets(scene)))
    if self.combi_preset and not any(item[0] == self.combi_preset for item in _combi_items):
        _combi_items.append((self.combi_preset, "missing preset", "This Combi Export preset is gone", 'ERROR',
                             len(_combi_items)))
    return _combi_items


def _get_combi_preset_pick(self):
    for key, _name, _tip, _icon, number in _combi_preset_items(self, None):
        if key == self.combi_preset:
            return number
    return 0


def _set_combi_preset_pick(self, value):
    for key, _name, _tip, _icon, number in _combi_preset_items(self, None):
        if number == value:
            self.combi_preset = "" if key == 'NONE' else key
            return


class OrcaCombiFile(bpy.types.PropertyGroup):
    """A file a Combi preset writes, in the Add from Combi window (WindowManager, not saved)."""
    pick: bpy.props.BoolProperty(name="Add", description="Add this file to the plate")
    name: bpy.props.StringProperty()  # file name
    path: bpy.props.StringProperty()  # absolute
    shown: bpy.props.StringProperty()  # its folder below Combi's root
    object: bpy.props.StringProperty()  # the Blender object it is exported from
    on_plate: bpy.props.BoolProperty()  # the plate already has it
    exists: bpy.props.BoolProperty()  # written by an export already


class OrcaProject(bpy.types.PropertyGroup):
    use: bpy.props.BoolProperty(name="Build", default=True, description="Build this project with Build all")
    name: bpy.props.StringProperty(name="Name", default="project", description="File name of the project, without .3mf")
    folder: bpy.props.StringProperty(
        name="Folder", description="Folder of the 3MF file, below the 3MF root. Use / between folders")
    stl_folder: bpy.props.StringProperty(
        name="STL folder", description="Folder of this project's parts, below the STL root. Use / between folders")
    template: bpy.props.StringProperty(
        name="Settings from",
        description="An Orca project (.3mf) whose printer, process and filament settings a new project starts "
                    "with; the bed size comes from it too. Not used once Import or Update from 3MF saved the "
                    "project's own settings. "
                    "A relative path (../printer.3mf) starts at the .blend file's folder")
    plate_paths: bpy.props.BoolProperty(
        name="Plate names are folders",
        description="Each plate's name is its folder, below the project's STL folder (tight/cap_loose), and its "
                    "parts' paths start there: renaming a plate points it at another folder. Turning it on names "
                    "each plate after the deepest folder its parts share. When Orca keeps only a part's file name, "
                    "Import takes the file from the plate's folder or a folder above it. Off: plate names are only "
                    "names, and each plate has its own STL folder",
        update=lambda self, context: plate_paths_changed(context.scene, self))
    plate_paths_was: bpy.props.BoolProperty(options={'HIDDEN'})  # what the parts' paths were written for
    overwrite: bpy.props.BoolProperty(
        name="Save in same folder",
        description="On: Build saves the project's 3MF itself, replacing it when it is there. Off: Build never "
                    "writes the project's 3MF; "
                    "each Build writes the next file into 3mf_builds in the 3MF root, below it in the project's folder "
                    "(project.3mf, then project_001.3mf, project_002.3mf, ...)")
    profiles: bpy.props.StringProperty(
        options={'HIDDEN'},
        description="The printer, process and filament settings saved by Import (JSON: file in the 3MF -> text)")
    profiles_from: bpy.props.StringProperty(
        name="Settings saved from", description="The 3MF the saved printer, process and filament settings came from")
    orca_metadata: bpy.props.StringProperty(options={'HIDDEN'})  # the Orca version that wrote them (JSON)
    combi_preset: bpy.props.StringProperty(options={'HIDDEN'})  # the Combi Export preset's uid (combi.find_preset)
    combi_preset_pick: bpy.props.EnumProperty(
        name="Combi preset", items=_combi_preset_items, get=_get_combi_preset_pick, set=_set_combi_preset_pick,
        description="The Combi Export preset this project's parts come from: Add from Combi lists its files and "
                    "Update from Combi checks the parts against them. Renaming the preset keeps the link")
    plates: bpy.props.CollectionProperty(type=OrcaPlate)
    plate_index: bpy.props.IntProperty()


class OrcaLogLine(bpy.types.PropertyGroup):
    text: bpy.props.StringProperty()
    icon: bpy.props.StringProperty(default='BLANK1')


class OrcaSettings(bpy.types.PropertyGroup):
    stl_root: bpy.props.StringProperty(
        name="STL root",
        description="Folder the parts' STL paths start from. Empty: Combi Export's root. A relative path "
                    "(../stl) starts at the .blend file's folder")
    project_root: bpy.props.StringProperty(
        name="3MF root", default="../orca_slicer",
        description="Folder the projects' 3MF files are saved in. Empty: the .blend file's folder. A relative "
                    "path (../orca_slicer) starts at the .blend file's folder")
    builds_root: bpy.props.StringProperty(
        name="Builds folder",
        description="Folder the numbered builds go to (when Save in same folder is off), each project below it in "
                    "its own folder (cap_plate). Empty: 3mf_builds in the 3MF root. A relative path (../builds) "
                    "starts at the .blend file's folder")
    save_json: bpy.props.BoolProperty(
        name="Save JSON with File", default=True,
        description="When the .blend file is saved, also write this scene's Orca3mf setup (roots, projects, plates, "
                    "parts and the setup kept on Blender objects) to <scene name>_preset_3mf.json next to it, "
                    "like Combi Export's <scene name>_preset.json")
    save_printer: bpy.props.BoolProperty(
        name="Printer", default=False,
        description="Save the projects' printer presets in print_profiles/machine with the JSON. Off: the JSON "
                    "only names the printer (everyone has their own)")
    save_process: bpy.props.BoolProperty(
        name="Process", default=True,
        description="Save the projects' process presets in print_profiles/process with the JSON. Off: the JSON "
                    "only names the process")
    save_filament: bpy.props.BoolProperty(
        name="Filament", default=False,
        description="Save the projects' filament presets in print_profiles/filament with the JSON. Off: the JSON "
                    "only names the filaments (everyone has their own)")
    projects: bpy.props.CollectionProperty(type=OrcaProject)
    project_index: bpy.props.IntProperty()
    seam_width: bpy.props.FloatProperty(
        name="Seam width", subtype='DISTANCE', default=0.6, min=0.05, soft_max=3.0, precision=2,
        description="Width of the seam strip painted along each seam line. Orca puts the seam where a "
                    "perimeter crosses the strip, in its middle; about one line width is enough")
    snap_distance: bpy.props.FloatProperty(
        name="Snap", subtype='DISTANCE', default=1.0, min=0.0, soft_max=5.0, precision=2,
        description="How far a seam line or a support face may be from its part's surface and still be painted onto "
                    "it. "
                    "Variants with other tolerances move the surface a little")


# --------------------------------------------------------------------------
# Lookups and paths


def active(collection, index):
    return collection[index] if 0 <= index < len(collection) else None


def active_project(settings):
    return active(settings.projects, settings.project_index)


def active_plate(project):
    return active(project.plates, project.plate_index) if project else None


def active_part(plate):
    return active(plate.parts, plate.part_index) if plate else None


def absolute(path):
    """A saved root or file as an absolute path: // and a relative path (../stl) start at the .blend file's folder."""
    return paths.absolute(path, os.path.dirname(bpy.data.filepath))


def blend_relative(path):
    """A picked folder or file as it is saved: from the .blend file's folder (../stl), or absolute while the .blend
    is not saved or the path is on another drive."""
    return paths.relative_form(path, os.path.dirname(bpy.data.filepath))


def stl_root(scene):
    """The STL root: ours, else Combi Export's (when it is installed), else the .blend file's folder."""
    settings = scene.orca_reload
    if settings.stl_root:
        return absolute(settings.stl_root)
    combi = getattr(scene, "batch_stl_root_dir", "")
    if combi:
        return absolute(combi)
    return absolute("//")


def set_mark(part, level, note):
    """Marks a part (MARKS) with the reason; a red mark is not lowered to yellow."""
    if part.mark == 'ERROR' and level == 'WARNING':
        return
    part.mark = level
    part.mark_note = note


def part_mark(scene, project, plate, part):
    """(level, why) of a part as the tab shows it: red when its STL is missing or the last Import was not sure.
    A file picked by hand is never marked: Update from 3MF keeps the tab's links."""
    path = part_path(scene, project, plate, part) if part.path else ""
    if not path or not os.path.isfile(path):
        return 'ERROR', part.mark_note or ("no STL file" if not path else "STL not found")
    if part.mark != 'NONE':
        return part.mark, part.mark_note
    return 'NONE', ""


def in_plate_folders(scene, project, plate, path):
    """Whether path is in the plate's folder or a folder above it, up to the project's STL folder."""
    rel = paths.relative_form(os.path.dirname(path), plate_folder(scene, project, plate)).replace("\\", "/")
    if rel != "." and any(p != ".." for p in rel.split("/")):
        return False
    top = os.path.normcase(os.path.abspath(project_stl_folder(scene, project)))
    folder = os.path.normcase(os.path.abspath(os.path.dirname(path)))
    return folder == top or folder.startswith(top.rstrip(os.sep) + os.sep)


def project_stl_folder(scene, project):
    """The project's STL folder: the STL root joined with the project's STL folder."""
    return paths.join(stl_root(scene), project.stl_folder)


def plate_folder(scene, project, plate, by_name=None):
    """The plate's folder: its name below the project's STL folder while "Plate names are folders" is on (by_name),
    else its own STL folder."""
    by_name = project.plate_paths if by_name is None else by_name
    if by_name and plate is not None and plate.name:
        from . import build3mf
        return build3mf.plate_dir(project_stl_folder(scene, project), plate.name)
    sub = (plate.name if by_name else plate.stl_folder) if plate else ""
    return paths.join(stl_root(scene), project.stl_folder, sub)


def folder_name(scene, project, folder):
    """The plate name for a folder below (or at) the project's STL folder: its path from there, or the STL
    folder's own name for the STL folder itself."""
    top = project_stl_folder(scene, project)
    rel = paths.relative_form(folder, top)
    if rel == ".":
        return os.path.basename(os.path.normpath(top))
    return rel


def deepest_line_folder(folders):
    """The deepest of the folders when every other one is it or a folder above it, else None."""
    folders = [os.path.normpath(os.path.abspath(f)) for f in folders]
    if not folders:
        return None
    leaf = max(folders, key=len)
    key = os.path.normcase(leaf)
    for f in folders:
        k = os.path.normcase(f)
        if not (key == k or key.startswith(k.rstrip(os.sep) + os.sep)):
            return None
    return leaf


def move_plate(scene, project, plate, folder=None, name=None):
    """Points the plate at another folder (or, with the switch on, gives it another name), keeping the file of
    every part that is there: their paths are written again from the new folder. Marks stay."""
    stls = [part_path(scene, project, plate, p) if p.path else "" for p in plate.parts]
    marks = [(p.mark, p.mark_note) for p in plate.parts]
    modifier_stls = [(m, part_path(scene, project, plate, m)) for p in plate.parts for m in p.modifiers if m.path]
    if name is not None:
        plate.name = name
    if folder is not None:
        if project.plate_paths:
            plate.name = folder_name(scene, project, folder)
        else:
            rel = paths.relative_form(folder, project_stl_folder(scene, project))
            plate.stl_folder = "" if rel == "." else rel
    for part, stl, (mark, note) in zip(plate.parts, stls, marks):
        if stl and os.path.isfile(stl):  # a missing part keeps what Orca stored (often only its name)
            part.path = part_relative(scene, project, plate, stl)
            part.mark, part.mark_note = mark, note  # changing the path clears them
    for modifier, stl in modifier_stls:
        if os.path.isfile(stl):
            modifier.path = part_relative(scene, project, plate, stl)


def name_plate_from_parts(scene, project, plate, fallback=None, whole=False):
    """With "Plate names are folders" on: names the plate after the deepest folder its found parts share, when they
    sit in one line of folders below the project's STL folder (else after fallback, a folder, when given). whole:
    only when none of its parts is missing. Every part keeps its file. True when it was named."""
    if not project.plate_paths:
        return False
    stls = [part_path(scene, project, plate, p) if p.path else "" for p in plate.parts]
    found = [s for s in stls if s and os.path.isfile(s)]
    if not found or (whole and len(found) != len(stls)):
        return False
    leaf = deepest_line_folder([os.path.dirname(s) for s in found])
    top = os.path.normcase(os.path.abspath(project_stl_folder(scene, project)))
    if leaf is not None and (os.path.normcase(leaf) == top
                             or os.path.normcase(leaf).startswith(top.rstrip(os.sep) + os.sep)):
        move_plate(scene, project, plate, folder=leaf)
        return True
    if fallback:
        move_plate(scene, project, plate, folder=fallback)
        return True
    return False


def setup(part):
    """Where the part's Up, Turn, Mirror, Seam, Support and Orca part settings live: its object's setup when it is
    linked to one and not set to Own setup, else the part itself (both have the SETUP_KEYS)."""
    if part.source is not None and not part.own:
        return part.source.orca_reload_setup
    return part


def _setup_values(item):
    return {"up": tuple(round(v, 6) for v in item.up), "angle": round(item.angle, 6), "mirror": item.mirror,
            "seam": item.seam, "support": item.support, "orca_object": item.orca_object, "orca_part": item.orca_part}


def copy_setup(source, target):
    for key in SETUP_KEYS:
        setattr(target, key, getattr(source, key))


def link_part(part, obj, fresh=False):
    """Links the part to obj, the Blender object its STL is exported from. An object without a setup yet takes the
    part's values. A fresh part (just added) follows the object's setup; an existing part whose values differ
    from it keeps them as its Own setup and is marked, so nothing it had is lost. Returns True when marked."""
    part.source = obj
    shared = obj.orca_reload_setup
    if not shared.has:
        copy_setup(part, shared)
        shared.has = True
        part.own = False
        return False
    if fresh or _setup_values(part) == _setup_values(shared):
        part.own = False
        return False
    part.own = True
    set_mark(part, 'WARNING', "set up differently from its object %s: kept as its own setup (untick Own setup "
                              "to take the object's)" % obj.name)
    return True


def set_own_setup(part, own):
    """Own setup ticked: the part starts from its object's values. Unticked: it follows the object again."""
    if own and part.source is not None and not part.own:
        copy_setup(part.source.orca_reload_setup, part)
    part.own = own


def sharing(scene, obj):
    """How many parts of the scene's projects follow obj's setup."""
    return sum(1 for project in scene.orca_reload.projects for plate in project.plates for part in plate.parts
               if part.source == obj and not part.own)


def name_untitled_plates(project):
    """Plates without a name get one, Plate 3 for the third plate Build writes (the next free number when that name
    is taken), so Update from 3MF can tell them apart. With "Plate names are folders" on, a name is a folder: left
    alone."""
    if project.plate_paths:
        return
    names = {p.name for p in project.plates}
    number = 0
    for plate in project.plates:
        if not plate.use:
            continue
        number += 1
        if plate.name.strip():
            continue
        n = number
        while "Plate %d" % n in names:
            n += 1
        plate.name = "Plate %d" % n
        names.add(plate.name)


def plate_paths_changed(scene, project):
    """"Plate names are folders" was turned on or off: every part keeps its file. Turned on, each plate is named
    after the deepest folder its parts share, when they all sit in one line of folders below the project's STL
    folder; turned off, each plate's STL folder becomes the folder its name pointed at."""
    on = project.plate_paths
    if on == project.plate_paths_was:  # set to what it was: nothing to move
        return
    project.plate_paths_was = on
    top = project_stl_folder(scene, project)
    for plate in project.plates:
        stls_before = {}
        for part in _items(plate):  # where each part (and modifier) was, read the old way
            if part.path:
                stls_before[part.as_pointer()] = paths.join(plate_folder(scene, project, plate, by_name=not on),
                                                            part.path) if not part.path.startswith("//") else \
                    absolute(part.path)
        found = [part_path_before for part in plate.parts
                 for part_path_before in [stls_before.get(part.as_pointer(), "")] if os.path.isfile(part_path_before)]
        marks = [(p.mark, p.mark_note) for p in plate.parts]
        if on:
            leaf = deepest_line_folder([os.path.dirname(s) for s in found])
            inside = leaf is not None and (os.path.normcase(leaf) == os.path.normcase(os.path.abspath(top)) or
                                           os.path.normcase(leaf).startswith(
                                               os.path.normcase(os.path.abspath(top)).rstrip(os.sep) + os.sep))
            if inside:
                plate.name = folder_name(scene, project, leaf)
        else:
            old = plate_folder(scene, project, plate, by_name=True)
            rel = paths.relative_form(old, top)
            plate.stl_folder = "" if rel == "." else rel
        for part, (mark, note) in zip(plate.parts, marks):
            stl = stls_before.get(part.as_pointer())
            if stl and os.path.isfile(stl):
                part.path = part_relative(scene, project, plate, stl)
                part.mark, part.mark_note = mark, note
        for part in plate.parts:
            for modifier in part.modifiers:
                stl = stls_before.get(modifier.as_pointer())
                if stl and os.path.isfile(stl):
                    modifier.path = part_relative(scene, project, plate, stl)


def part_path(scene, project, plate, part):
    """The STL of a part, or of a part's modifier (from the same plate folder)."""
    if part.path.startswith("//"):
        return absolute(part.path)
    return paths.join(plate_folder(scene, project, plate), part.path)


def _items(plate):
    """The plate's parts and their modifiers: everything with an STL path from the plate's folder."""
    return [x for part in plate.parts for x in [part] + list(part.modifiers)]


def part_relative(scene, project, plate, path):
    """A part's STL as it is saved: from its plate's folder (../shared/box.stl when outside it), or absolute when there
    is no way there from that folder (the .blend is not saved and the STL root is relative, or another drive)."""
    return paths.relative_form(path, plate_folder(scene, project, plate))


def roots(scene):
    """(3MF root, STL root, .blend file's folder), as paths.shown takes them."""
    return project_root(scene), stl_root(scene), os.path.dirname(bpy.data.filepath)


def shown(scene, path):
    """A path as the tab shows it (paths.shown)."""
    return paths.shown(path, *roots(scene))


def project_root(scene):
    """The 3MF root; empty is the .blend file's folder."""
    return absolute(scene.orca_reload.project_root or "//")


def project_path(scene, project):
    name = project.name if project.name.lower().endswith(".3mf") else project.name + ".3mf"
    return paths.join(project_root(scene), project.folder, name)


def load_json(text, default):
    import json
    try:
        value = json.loads(text) if text else default
    except (ValueError, TypeError):
        return default
    return value if isinstance(value, type(default)) else default


def dump_json(value):
    import json
    return json.dumps(value, separators=(",", ":"))


def pairs(text):
    """[(key, value)] saved as JSON."""
    return [tuple(p) for p in load_json(text, []) if isinstance(p, list) and len(p) == 2]


def spots(part):
    """(x, y, turn) of each copy of the part, None for a copy without its spot."""
    if not len(part.instances):
        return [None] * part.copies
    return [(c.x, c.y, c.turn) if c.placed else None for c in part.instances]


def set_spots(part, values):
    """Records where each copy stands (None: not placed)."""
    part.copies = max(1, len(values))
    for c, spot in zip(part.instances, values):
        c.placed = spot is not None
        if spot is not None:
            c.x, c.y, c.turn = spot


BUILDS_FOLDER = "3mf_builds"


def builds_root(scene):
    """The Builds folder; empty is 3mf_builds in the 3MF root."""
    chosen = scene.orca_reload.builds_root
    return os.path.normpath(absolute(chosen)) if chosen else os.path.join(project_root(scene), BUILDS_FOLDER)


def builds_dir(scene, project):
    """The folder of a project's numbered builds: the Builds folder, then the project's folder below the 3MF root
    (3mf_builds/cap_plate for root/cap_plate/x.3mf). A project outside the 3MF root: right in the chosen Builds
    folder, or with none chosen, 3mf_builds next to the project."""
    root = os.path.normpath(project_root(scene))
    folder = os.path.dirname(project_path(scene, project))
    try:
        rel = os.path.relpath(folder, root)
    except ValueError:  # another drive
        rel = os.pardir
    if rel == os.pardir or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel):
        if scene.orca_reload.builds_root:
            return builds_root(scene)
        return os.path.join(folder, BUILDS_FOLDER)
    return os.path.normpath(os.path.join(builds_root(scene), rel))


def build_path(scene, project):
    """Where Build writes the project: the 3MF itself when Save in same folder is on, else its next numbered build in
    builds_dir (also when the 3MF does not exist yet)."""
    from . import build3mf
    path = project_path(scene, project)
    if project.overwrite:
        return path
    return build3mf.next_build_path(path, builds_dir(scene, project))


# --------------------------------------------------------------------------
# Copy and paste between list items


def to_dict(item):
    data = {}
    for prop in item.bl_rna.properties:
        key = prop.identifier
        if key in {"rna_type"}:
            continue
        if prop.type == 'COLLECTION':
            data[key] = [to_dict(sub) for sub in getattr(item, key)]
        elif prop.type == 'POINTER':
            data[key] = getattr(item, key)
        elif getattr(prop, "is_array", False):
            data[key] = tuple(getattr(item, key))
        else:
            data[key] = getattr(item, key)
    return data


def from_dict(item, data):
    for key, value in data.items():
        if isinstance(value, list):
            coll = getattr(item, key)
            coll.clear()
            for sub in value:
                from_dict(coll.add(), sub)
        else:
            try:
                setattr(item, key, value)
            except (AttributeError, TypeError, ReferenceError):
                pass


# --------------------------------------------------------------------------
# The JSON saved with the file, next to Combi Export's <scene>_preset.json

SAVED_JSON_SUFFIX = "_preset_3mf.json"
PROFILES_FOLDER = "print_profiles"  # next to the .blend: the printer, process and filament settings, one file a set
PAIR_PROPS = {"orca_object", "orca_part", "orca_meta"}  # per-object, per-part and per-plate Orca settings


def _file_name(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text.strip(" .")).strip() or "settings"


class ProfileFiles:
    """The presets of a save, the way Orca keeps them: one file per base preset in print_profiles/machine, process
    and filament, shared by every project built on it, holding the base values; each project keeps only its own
    changes to it (overrides, from Orca's different_settings_to_system). A base whose values differ between projects
    (another Orca version) gets _2, _3, ... What belongs to no preset stays with the project (project_settings)."""
    KINDS = ("machine", "process", "filament")
    ID_KEYS = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}

    def __init__(self, kinds=KINDS):
        self.kinds = set(kinds)  # the kinds whose presets are saved; the others are only named
        self.bases = {}  # (kind, base name) -> [values of each variant]

    def _base(self, kind, name, values):
        """The path of the base file that takes these values (merged into a variant that agrees with them)."""
        if kind not in self.kinds:
            return None
        variants = self.bases.setdefault((kind, name), [])
        for i, known in enumerate(variants):
            if all(known[k] == v for k, v in values.items() if k in known):
                known.update(values)
                break
        else:
            variants.append(dict(values))
            i = len(variants) - 1
        stem = kind + "/" + _file_name(name or kind)
        return PROFILES_FOLDER + "/" + stem + (".json" if i == 0 else "_%d.json" % (i + 1))

    def _entry(self, kind, preset, changed):
        """{preset, base, file, overrides} of one preset: changed is the setting names Orca lists as differing from
        the system preset it inherits (None: unknown, so all of it is the base)."""
        header = {"name", "type", "from", "inherits", self.ID_KEYS[kind]}
        values = {k: v for k, v in preset.items() if k not in header}
        name = preset["name"]
        base = preset["inherits"] if changed is not None and preset["inherits"] else name
        changed = set(changed or ())
        overrides = {k: v for k, v in values.items() if k in changed}
        path = self._base(kind, base, {k: v for k, v in values.items() if k not in changed})
        return {"preset": name, "base": base, "file": path, "overrides": overrides}

    def add(self, profiles):
        """The project's entry for its saved profiles: each preset's base file and overrides, the project's own
        settings."""
        import json
        from . import build3mf
        try:
            settings = json.loads(profiles.get(build3mf.SETTINGS, "{}"))
        except ValueError:
            settings = None
        if not isinstance(settings, dict):
            return {"files": dict(profiles)}
        printer, process, filaments, project = build3mf.split_settings(settings)
        diffs = project.pop("different_settings_to_system", None)
        diffs = [d.split(";") if d else [] for d in diffs] if isinstance(diffs, list) and \
            len(diffs) == len(filaments) + 2 else None
        project.pop("inherits_group", None)  # each preset's base says it
        entry = {"printer": self._entry("machine", printer, diffs[-1] if diffs else None),
                 "process": self._entry("process", process, diffs[0] if diffs else None),
                 "filaments": [self._entry("filament", f, diffs[1 + i] if diffs else None)
                               for i, f in enumerate(filaments)],
                 "project_settings": project}
        others = {k: v for k, v in profiles.items() if k != build3mf.SETTINGS}
        if others:
            entry["other_files"] = others
        return entry

    @property
    def files(self):
        """{path below print_profiles: text} of every base file."""
        import json
        out = {}
        for (kind, name), variants in self.bases.items():
            stem = kind + "/" + _file_name(name or kind)
            for i, values in enumerate(variants):
                ident = [name] if kind == "filament" else name
                preset = {"name": name, "type": kind, "from": "system", self.ID_KEYS[kind]: ident}
                preset.update(sorted(values.items()))
                out[stem + (".json" if i == 0 else "_%d.json" % (i + 1))] = json.dumps(preset, indent=4) + "\n"
        return out


def json_dict(item, profile_files=None):
    """item's properties as plain JSON values: a Blender object (or other data-block) by its name, Orca settings
    pairs as {key: value}, a project's printer, process and filament settings by their names and their file in
    print_profiles (profile_files collects them)."""
    data = {}
    for prop in item.bl_rna.properties:
        key = prop.identifier
        if key == "rna_type":
            continue
        value = getattr(item, key)
        if key in PAIR_PROPS:
            value = dict(pairs(value))
        elif key == "orca_metadata":
            value = load_json(value, {})
        elif key == "profiles" and isinstance(item, OrcaProject):
            profiles = load_json(value, {})
            value = profile_files.add(profiles) if profiles and profile_files is not None else {}
        elif prop.type == 'COLLECTION':
            value = [json_dict(sub, profile_files) for sub in value]
        elif prop.type == 'POINTER':
            value = None if value is None else value.name if isinstance(value, bpy.types.ID) else \
                json_dict(value, profile_files)
        elif isinstance(value, set):
            value = sorted(value)
        elif getattr(prop, "is_array", False):
            value = list(value)
        data[key] = value
    return data


def saves_json(scene):
    settings = scene.orca_reload
    return settings.save_json and bool(settings.projects)


def saved_json_path(scene, blend_path):
    """Next to the .blend file, named after the scene: GripV_preset_3mf.json for the scene GripV."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", scene.name.strip(" .")) or "scene"
    return os.path.join(os.path.dirname(os.path.abspath(blend_path)), name + SAVED_JSON_SUFFIX)


def saved_setup_dict(scene, profile_files):
    objects = {obj.name: json_dict(obj.orca_reload_setup) for obj in scene.objects if obj.orca_reload_setup.has}
    return {"orca3mf": json_dict(scene.orca_reload, profile_files), "objects": objects}


def _write_text(path, text):
    """Writes text to path unless it already holds it. Returns whether it wrote."""
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except (OSError, ValueError):
        pass
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(temp, path)
    return True


def write_saved_json(scene, blend_path):
    """Writes the JSON of scene next to blend_path, and the projects' printer, process and filament settings into
    print_profiles there. Returns the paths written (files that already held the same text are left untouched)."""
    import json
    path = saved_json_path(scene, blend_path)
    settings = scene.orca_reload
    profile_files = ProfileFiles([kind for kind, on in (("machine", settings.save_printer),
                                                        ("process", settings.save_process),
                                                        ("filament", settings.save_filament)) if on])
    text = json.dumps(saved_setup_dict(scene, profile_files), indent=4) + "\n"
    written = []
    folder = os.path.join(os.path.dirname(path), PROFILES_FOLDER)
    for name, profile_text in profile_files.files.items():
        target = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if _write_text(target, profile_text):
            written.append(target)
    if _write_text(path, text):
        written.append(path)
    return written


# --------------------------------------------------------------------------
# Loading that JSON back


def _base_values(kind, entry, folder, fallback):
    """The settings of a saved preset's base: its file in print_profiles, else the same kind of preset of the 3MF
    the project's settings were saved from (fallback, split_settings of it). None when neither is there."""
    import json
    header = {"name", "type", "from", "inherits", ProfileFiles.ID_KEYS[kind]}
    for where in ([folder] if isinstance(folder, str) else folder) if entry.get("file") else ():
        try:
            with open(os.path.join(where, *entry["file"].split("/")), encoding="utf-8") as f:
                preset = json.load(f)
            return {k: v for k, v in preset.items() if k not in header}
        except (OSError, ValueError):
            pass
    if fallback is None:
        return None
    return {k: v for k, v in fallback.items() if k not in header}


def join_profiles(entry, folder, fallback_profiles=None):
    """A project's settings ({file in the 3MF: text}, as Import saves them) back from its entry in the saved JSON
    (ProfileFiles.add): each preset is its base (from print_profiles in folder, or the first of folders that has it,
    else from fallback_profiles, the settings of the 3MF they were saved from) with the project's own changes on top.
    Returns (profiles, missing): missing names the presets whose base was found nowhere (then profiles is None)."""
    import json
    from . import build3mf
    if not entry:
        return {}, []
    if "files" in entry:  # saved as they were
        return dict(entry["files"]), []
    fallback = (None, None, [], {})
    if fallback_profiles:
        try:
            fallback = build3mf.split_settings(json.loads(fallback_profiles.get(build3mf.SETTINGS, "{}")))
        except ValueError:
            pass
    printer_fb, process_fb, filaments_fb, _ = fallback
    filaments = entry.get("filaments") or []
    presets = [("process", entry.get("process") or {}, process_fb)] + \
        [("filament", f, filaments_fb[i] if i < len(filaments_fb) else (filaments_fb[0] if filaments_fb else None))
         for i, f in enumerate(filaments)] + [("machine", entry.get("printer") or {}, printer_fb)]
    values, missing = [], []
    for kind, item, fb in presets:
        base = _base_values(kind, item, folder, fb)
        if base is None:
            missing.append(item.get("preset") or kind)
            continue
        base.update(item.get("overrides") or {})
        values.append(base)
    if missing:
        return None, missing
    process, printer, filament_values = values[0], values[-1], values[1:-1]
    settings = dict(entry.get("project_settings") or {})
    settings.update(printer)
    settings.update(process)
    count = len(filament_values)
    for f in filament_values:
        for key, value in f.items():
            if count == 1:
                settings[key] = value
            else:
                settings.setdefault(key, [])
                settings[key] = list(settings[key]) + (list(value) if isinstance(value, list) else [value])
    settings["printer_settings_id"] = (entry.get("printer") or {}).get("preset", "")
    settings["print_settings_id"] = (entry.get("process") or {}).get("preset", "")
    settings["filament_settings_id"] = [f.get("preset", "") for f in filaments]

    def inherits(item):
        return item.get("base", "") if item.get("base") and item.get("base") != item.get("preset") else ""
    items = [item for _kind, item, _fb in presets]
    group = [inherits(item) for item in items]
    if any(group):  # Orca leaves it out when nothing builds on a system preset
        settings["inherits_group"] = group
    settings["different_settings_to_system"] = [";".join(sorted(item.get("overrides") or {})) for item in items]
    profiles = {build3mf.SETTINGS: json.dumps(settings)}
    profiles.update(entry.get("other_files") or {})
    return profiles, []


def _fill(item, data, missing_objects):
    """Sets item's properties from json_dict's form of them (names of Blender objects not in the file go to
    missing_objects)."""
    for prop in item.bl_rna.properties:
        key = prop.identifier
        if key not in data or key == "rna_type" or prop.is_readonly and prop.type != 'COLLECTION':
            continue
        if key in {"copies", "combi_preset_pick", "profiles"}:  # copies: the instances; the pick: combi_preset
            continue
        value = data[key]
        if key in PAIR_PROPS:
            setattr(item, key, dump_json([[k, v] for k, v in value.items()]) if isinstance(value, dict) and value
                    else "")
        elif key == "orca_metadata":
            setattr(item, key, dump_json(value) if isinstance(value, dict) and value else "")
        elif key == "plate_paths":
            item[key] = bool(value)  # as saved: no moving the parts
        elif prop.type == 'COLLECTION':
            coll = getattr(item, key)
            coll.clear()
            for sub in value or []:
                _fill(coll.add(), sub, missing_objects)
        elif prop.type == 'POINTER':
            if prop.fixed_type.identifier == "Object":
                obj = bpy.data.objects.get(value) if value else None
                if value and obj is None:
                    missing_objects.add(value)
                setattr(item, key, obj)
            elif isinstance(value, dict):
                _fill(getattr(item, key), value, missing_objects)
        else:
            try:
                setattr(item, key, tuple(value) if isinstance(value, list) else value)
            except (AttributeError, TypeError, ValueError):
                pass


def load_saved_json(scene, path):
    """Loads a saved JSON (write_saved_json) into scene: its roots and switches, and its projects. A project
    replaces the one of the same name, others are added; projects not in the JSON stay, after the JSON's ones,
    which take its order. Each project's printer,
    process and filament settings are put back from print_profiles (next to the JSON, else next to the .blend) and
    the 3MF they were saved from. Returns lines for the log."""
    import json
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("orca3mf"), dict):
        raise ValueError("%s is not an Orca3mf JSON" % os.path.basename(path))
    saved = data["orca3mf"]
    folders = [os.path.dirname(os.path.abspath(path))]  # print_profiles next to the JSON, else next to the .blend
    if bpy.data.filepath:
        folders.append(os.path.dirname(os.path.abspath(bpy.data.filepath)))
    settings = scene.orca_reload
    missing_objects = set()
    _fill(settings, {k: v for k, v in saved.items() if k not in {"projects", "project_index"}}, missing_objects)
    lines = []
    fallbacks = {}
    for project_data in saved.get("projects") or []:
        name = project_data.get("name", "")
        project = next((p for p in settings.projects if p.name == name), None)
        if project is None:
            project = settings.projects.add()
            lines.append("Added %s" % name)
        else:
            project.plates.clear()
            lines.append("Replaced %s" % name)
        _fill(project, project_data, missing_objects)
        entry = project_data.get("profiles") or {}
        source = project_data.get("profiles_from") or project_data.get("template") or ""
        source_path = absolute(source) if source else ""  # saved from the .blend file's folder
        if source_path not in fallbacks:
            fallbacks[source_path] = None
            if source_path and os.path.isfile(source_path):
                from . import build3mf
                try:
                    fallbacks[source_path] = build3mf.read_profiles_file(source_path)[0]
                except Exception:  # noqa: BLE001  (a broken 3MF is only a missing fallback)
                    pass
        profiles, missing = join_profiles(entry, folders, fallbacks[source_path])
        if profiles is None:
            project.profiles = ""
            lines.append("  no settings for %s (%s): Build takes them from Settings from" % (
                name, ", ".join(missing)))
            if not project.template and source:
                project.template = source
        else:
            project.profiles = dump_json(profiles) if profiles else ""
    for obj_name, setup_data in (data.get("objects") or {}).items():
        obj = bpy.data.objects.get(obj_name)
        if obj is None:
            missing_objects.add(obj_name)
            continue
        _fill(obj.orca_reload_setup, setup_data, missing_objects)
    order = [p.get("name", "") for p in saved.get("projects") or []]  # the JSON's projects first, in its order
    for i, name in enumerate(order):
        j = next((k for k in range(i, len(settings.projects)) if settings.projects[k].name == name), None)
        if j is not None and j != i:
            settings.projects.move(j, i)
    settings.project_index = min(max(0, saved.get("project_index", 0)), len(settings.projects) - 1)
    if missing_objects:
        lines.append("Objects not in this file: " + ", ".join(sorted(missing_objects)))
    return lines


@bpy.app.handlers.persistent
def saved_handler(filepath="", *args):
    """After the .blend is saved, writes the JSON of every scene that saves one. A copy (File > Save Copy) leaves
    bpy.data.filepath at the open file and writes none. Never fails the save: a problem goes to the console."""
    blend = bpy.data.filepath
    if not filepath or not blend or os.path.normcase(os.path.abspath(filepath)) != os.path.normcase(
            os.path.abspath(blend)):
        return
    for scene in bpy.data.scenes:
        if scene.library or not saves_json(scene):
            continue
        try:
            for path in write_saved_json(scene, blend):
                print("Orca3mf: saved the setup of scene '%s' to %s" % (scene.name, path))
        except Exception as e:  # noqa: BLE001
            print("Orca3mf: could not save the setup of scene '%s' to JSON: %s" % (scene.name, e))


classes = (OrcaCopy, OrcaSetup, OrcaModifier, OrcaPart, OrcaPlate, OrcaCombiFile, OrcaProject, OrcaLogLine, OrcaSettings)


BUILD_IDLE, BUILD_ALL = -2, -1  # building(): no build, Build all, else the project's index
_building = {"which": BUILD_IDLE, "cancel": False}  # here, not in the .blend: a restart starts with no build


def building():
    """Which build runs now: BUILD_IDLE, BUILD_ALL or the index of the project."""
    return _building["which"]


def set_building(which):
    _building.update(which=which, cancel=False)


def request_cancel():
    _building["cancel"] = True


def cancel_requested():
    return _building["cancel"]


def register_properties():
    bpy.types.Scene.orca_reload = bpy.props.PointerProperty(type=OrcaSettings)
    bpy.types.Object.orca_reload_setup = bpy.props.PointerProperty(type=OrcaSetup)
    wm = bpy.types.WindowManager
    wm.orca_reload_log = bpy.props.CollectionProperty(type=OrcaLogLine)
    wm.orca_reload_log_index = bpy.props.IntProperty()
    wm.orca_reload_tips = bpy.props.BoolProperty(name="Guide", default=False)
    wm.orca_reload_copies = bpy.props.BoolProperty(name="Show copies", default=False,
                                                   description="Show where each copy of the part stands")
    # How far the build in progress is, and what it does now
    wm.orca_reload_progress = bpy.props.FloatProperty(name="Progress", default=0.0, min=0.0, max=1.0)
    wm.orca_reload_status = bpy.props.StringProperty(default="")
    wm.orca_reload_combi_files = bpy.props.CollectionProperty(type=OrcaCombiFile)
    wm.orca_reload_combi_index = bpy.props.IntProperty()
    if saved_handler not in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.append(saved_handler)


def unregister_properties():
    for handler in list(bpy.app.handlers.save_post):
        if getattr(handler, "__name__", "") == "saved_handler" and handler.__module__ == __name__:
            bpy.app.handlers.save_post.remove(handler)
    wm = bpy.types.WindowManager
    del wm.orca_reload_combi_index
    del wm.orca_reload_combi_files
    del wm.orca_reload_status
    del wm.orca_reload_progress
    del wm.orca_reload_tips
    del wm.orca_reload_copies
    del wm.orca_reload_log_index
    del wm.orca_reload_log
    del bpy.types.Scene.orca_reload
    del bpy.types.Object.orca_reload_setup
