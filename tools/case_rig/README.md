# Case rig (scripts)

Reshape the grip (GripV, GripX dualsense, GripX xbox) by dragging handles, no hand scan needed. Grip does not change unless you turn the rig on.

Full docs: [Case rig, customize guide](../../docs/blender/customize/06-case-rig.md) (using it) and [Case rig, contributor guide](../../docs/blender/develop/08-case-rig.md) (how it is wired). This page is the short version plus the scripts.

## Using it

1. Open `blender/Grip.blend` and click the workspace tab **GripV rig** (or `GripD rig` / `GripX rig`).
   It opens that rig scene in Pose Mode with the rig picked, so you can drag handles straight away.
2. 3D view sidebar (**N**) > **Grip** tab > **Case rig** (the Grip Controls add-on in `extensions/`). Without
   the add-on the handles still work, only the panel is missing.
3. Tick **Use rig**. Off = GripV exactly as modelled, whatever the handles say.
4. Drag a handle with **G**, turn it with **R** (R2/R4) or scale it with **S** (radius circles). **Alt+G** /
   **Alt+R** / **Alt+S** put a handle back to the original (R2/R4: the ball is the handle; the square with the
   arrow only shows the press face). The R2/R4 arch radius is the `R2/R4 arch` handle (S).
   **Back to original** puts every handle back. **Save shape / Load shape** writes or reads the handle
   positions as a `.json` preset. No sliders: the numbers are in the parameter nodes. Each stick and bumper
   handle shows the value it sets next to it (a Geometry Nodes text label, no script).
5. To export the rigged grip, leave **Use rig** on and export from the GripV scene as usual.

| handle | moves |
|---|---|
| `palm swell` | the palm swell alone (the fins stretch from it to their handles) |
| `fin middle handle`, `fin ring handle`, `fin pinky handle` | the lobe that finger curls round |
| `stand handle` | the low end of the handle (it stands on this and the pinky fins) |
| `thenar surface` | the surface under the thumb base |
| `R2 button top`, `R4 button top` | centre of the trigger's press face (G), its direction (R) |
| `R2 arch`, `R4 arch` | S: arch radius (the arc drawn through the press face is the new arch); all rigs |
| `R2 stopper`, `R4 stopper` | G along the arch: `stopper length` (end of the ridge on the inside of the trigger); all rigs |
| `case width` | G along X: both sides of the shell move straight out (stretch only in the crease beside the battery section), parts stay; all rigs |

Every handle moves on its own: to move several together (say the whole palm area), select them
(Shift+click or B) and press G.

The exception zone, the flat top (Z 59.04), the battery box and the mirror seam never move. Each handle
stays within 15 mm (triggers 10 mm) of its rest position. The panel shows the R2/R4 press angle and warns above
`max press angle`.

## What it adds to Grip.blend

* `global parameters` > **use rig** (off), carried in the global bundle like `case bake`.
* `basemesh GripV`: three modifiers in front of MirrorX: `case rig rest`, `case rig` (armature),
  `case rig pins` (pins, and the plain cage when **use rig** is off), plus the rig's vertex groups and the
  `rig_axis_mask` attribute.
* Every rigged part (R2, R4, stick R, stick L, lever R1L1; GripV and GripX): its parameter group, e.g.
  `GripV R2 parameters`, holds only your manual nodes. `GripV R2 parameters (rig)` follows it in the variant selector
  (`GripV parameters` / `GripX parameters`): it takes the manual bundle as input and, with `use rig` on, replaces
  only the items the handles drive with *Store Bundle Item* (manual value + handle move, radii x scale; triggers
  through `button top control` with node groups `trigger top control` / `trigger top solve`). It holds the
  handles' drivers. Editing the manual group works with the rig on too. (Made by
  `split_rig_groups.py` + `live_rig_groups.py`, 2026-12-18.)
* Scene **GripV rig** (a linked copy of GripV, heavy case parts excluded) with the collection `case rig`:
  armature, handle shapes, exception zone, mock-up. GripX: see below.

## Every handle works the same way

A handle is a bone in the one `case rig` armature. It reads out as plain numbers (location, rotation or a
custom property) through constraints or simple drivers (no Python drivers), its rest position gives the
original values exactly ("original + move"), it has a range limit, and it is saved with the shape presets.
What a handle does with its numbers is its own business: the grip handles bend the cage through bones, the
trigger handles go through the arch solve. New handles (top buttons, bumpers) follow the same pattern, with
a manual/rig switch where they replace a value you would otherwise type.

A hand rig (grip_scan) can plug in later from outside: it only moves these handles.

## GripV sticks and bumpers

Built by `build_case_rig_parts.py` (part of `build_case_rig.py`). Same pattern as the triggers: the handle moves
are added to the manual values in the part's `(rig)` group.

| handle | moves | parameter |
| --- | --- | --- |
| `StickR top`, `StickL top` (arrow up) | G up / down | `stick height` (basic stick parameters) |
| `StickR top radius`, `StickL top radius` (circle on the stick top's edge; follows the `top` height handle) | S | `stick top radius` = original x scale |
| `StickR hole radius`, `StickL hole radius` (circle on the hole's edge) | S | `hole radius` (advanced stick parameters, the hole in the case) |
| `R1 button X` (on the middle of the bumper's face: two-sided arrow X) | G along X | `button front shift X` (R1L1 lever parameters; L1 mirrors) |
| `R1 button height` (same place: arrow Y) | G along Y | `button height` (R1L1 lever parameters; L1 mirrors) |

## GripX (DualSense and Xbox styles)

One rig per style, built by `build_case_rig_x.py` (run as part of `build_case_rig.py`), same `use rig` switch:

| style | scene | armature | basemesh |
| --- | --- | --- | --- |
| DualSense | `GripD rig` | `case rig X dualsense` | `basemesh GripD` |
| Xbox | `GripX rig` | `case rig X xbox` | `basemesh GripX` |

Set the global `style` to the one you are shaping: each rig drives only its own style. Both have the
handles below plus the same stick and bumper handles as GripV. In each `(rig)` group, each style has
its own chain of stores (Xbox trigger controls are tagged `(xbox)`), and a switch on `gripD`,
`style: rig values`, picks the one in use. The moves apply to whatever stick type or trigger the manual group
picks.

| handle | what it does |
| --- | --- |
| `handle tip` | ball where the handle's axis (through its centre of mass) leaves the handle end. The handle swings about the pivot on that axis, level with the right stick: left / right = splay, up / down = swing, along the axis = length. The left handle mirrors. |
| `handle front` | front face of the handle under the triggers; R X tilts it forward / back about its top |
| `handle width` | ball on the outer side of the handle: G out / in makes the handle wider / narrower (most in the middle of its length, fading to the top shell and the end) |
| `R2 button top`, `R4 button top` | the same trigger handles as GripV (R4 uses the "short" trigger, the one GripX has selected) |

The handle bends evenly along its axis (from just in front of the pivot over about 42 mm), through its whole height, so swinging it up or down doesn't fold it under the top shell. The DualSense axis is the main direction of the handle solid; the Xbox axis is the line through the middles of the handle's cross sections (its handle leans out). Never moves: the flat top (everything above z = 57), and the middle of the body (|x| < 28, the battery).

## Stick hole preview

Each rig scene has `<variant> grip with stick holes`: the rigged basemesh minus the case's own stick cutouts
(group `sticks cutouts`), so the stick hole handles show their effect. The plain basemesh collection is hidden
(eye) in the rig scenes. Nothing reads the preview, so exports don't change.

## Building it

Grip main's `Grip.blend` already has the rig, so changes to it are scripts that edit that file. To build it on a Grip.blend without a rig:

```
python tools/case_rig/build_case_rig.py -- --in-place          # bpy 5.3 as a module, or:
blender -b --python tools/case_rig/build_case_rig.py -- --in-place
```

It refuses a file that already has the rig. Without `--in-place` it writes `build/case_rig/Grip.blend`.

Then `python tools/case_rig/split_rig_groups.py` moves the rig nodes into their `(rig)` groups, and
`python tools/case_rig/live_rig_groups.py` makes those groups read the manual groups live, and
`python tools/case_rig/add_case_width.py` adds the `case width` handle, and
`python tools/case_rig/add_stopper_handles.py` adds the trigger stopper handles and puts each rig's value labels in
one `handle labels` collection (hide it to hide them all), and `python tools/case_rig/add_arch_handles.py` adds the
`R2/R4 arch` handles in place of the old `arch radius` custom property, and
`python tools/case_rig/add_rig_workspaces.py` adds the three rig workspaces (save Grip.blend with the GripX workspace
open first).
`check_case_rig.py ... --use-rig on --pose test` moves and scales a few handles (on the variant's case rig and on
the parts rig) to compare posed results; `--edit manual` changes a few manual values first (rig on and off must then agree).

Check that nothing changed (every part of a scene fingerprinted):

```
python tools/case_rig/check_case_rig.py ORIGINAL.blend build/a.json --scene GripV
python tools/case_rig/check_case_rig.py blender/Grip.blend build/b.json --scene GripV --use-rig on
python tools/case_rig/check_case_rig.py --compare build/a.json build/b.json
```

Files: `build_case_rig.py` (builder), `build_case_rig_x.py` (GripX rigs), `build_case_rig_parts.py` (stick and bumper handles, value labels), `split_rig_groups.py` ((rig) groups), `live_rig_groups.py` (live (rig) groups), `add_case_width.py` (case width handle), `add_stopper_handles.py` (stopper handles, labels collection), `add_arch_handles.py` (arch handles), `add_arch_follow.py` (arch handle shape follows the trigger), `add_arch_floor.py` (arch centre never below the switch), `add_rig_workspaces.py` (rig workspaces), `check_case_rig.py` (checks), `case_rig_core.py` (pins and weights, numpy), `trigger_nodes.py`
(trigger node groups), `trigger_model.py` (same trigger math in numpy), 
`gripv_rig_points.json` (bone end points on GripV), `exception_zone.stl` (the part of GripV that never moves).
