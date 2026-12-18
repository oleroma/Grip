# 8. Case rig

The case rig is an armature per controller whose bones ("handles") reshape the grip and drive part parameters. How to use it: [Case rig in the customize guide](../customize/06-case-rig.md). This page explains how it is wired into `Grip.blend` and the rules every handle follows. The rig is built and changed by scripts in [`tools/case_rig/`](../../../tools/case_rig/README.md), not by hand.

## Rules every handle follows

These came from shaping sessions with the rig and keep it predictable:

1. **Off means untouched.** A global switch, `global parameters` › `use rig` (off by default, carried in the global bundle like `case bake`), decides everything. Off: every part and export is the file as modelled.
2. **Rest means original, bit for bit.** Every driver is written as "original + move" (or "original × scale" for radii), so a handle at rest gives exactly the manual value, also with `use rig` on. The checks below compare every part's mesh to make sure.
3. **One handle, one job, on its own.** Each handle is a bone parented only to the rig root, with only the axes it uses unlocked and a range limit. To move several together, select several. No hidden helper bones: anything derived (trigger tilt, shear) is computed by drivers or nodes from the handle's own transform. **Alt+G / Alt+R / Alt+S** give back the original.
4. **Native only.** Bones, constraints, simple drivers (no Python expressions) and Geometry Nodes. The file works with scripts disabled. The Grip Controls panel is a convenience, not a requirement.
5. **Manual values stay clean.** The rig never edits the groups you type into. It has its own `(rig)` groups (below).

## Where things are

| Thing | GripV | GripX dualsense | GripX xbox |
|---|---|---|---|
| scene | `GripV rig` | `GripX dualsense rig` | `GripX xbox rig` |
| armature | `case rig` | `case rig X dualsense` | `case rig X xbox` |
| basemesh it bends | `basemesh GripV` | `basemesh_D_style` | `basemesh_X_style` |
| collection | `case rig` | `case rig X dualsense` | `case rig X xbox` |

The rig scenes link the real part collections (caps, buttons, triggers, bumpers, sticks, D-pad stick, scroll wheel), not copies. They leave out the case and the fill limit. The rig collections hold the armature, the handle shapes (`WGT …`), the value labels, and in `GripV rig` the hidden `exception zone (never changes)` and the `case rig mock-up` collection.

## Grip shape: modifiers on the basemesh

The grip handles bend the basemesh cage itself, in front of its MirrorX, so every part that reads the basemesh (case, cutters, fill) follows.

- **GripV:** `case rig rest` (remembers the cage) › `case rig` (Armature) › `case rig pins` (Geometry Nodes). The pins put the exception zone, the flat top (Z 59.04), the battery box and the mirror seam back exactly, and give back the plain cage when `use rig` is off. Weights are in the cage's vertex groups, and the attribute `rig_axis_mask` limits which axes each vertex may move in.
- **GripX:** `case rig rest` › `case rig width (<style>)` (Geometry Nodes, vertex group `rig_width`, driven by the `handle width` bone) › `case rig` (Armature) › `case rig pins`. The handle bends evenly along its axis, from just in front of the pivot over about 42 mm. Above Z 57 and the middle of the body (|X| < 28) never move. DualSense: the axis is the main direction of the handle solid. Xbox: the line through the middles of the handle's cross sections (its handle leans out).

Weights, pins and axes are computed by `case_rig_core.py` (numpy) when the rig is built.

## Part parameters: `(rig)` groups and switches in the selector

The parts read the rig through the normal [parameter system](02-parameter-system.md). For every rigged part (R2, R4, stick R, stick L, lever R1L1, in GripV and GripX):

```mermaid
flowchart LR
  M["GripV R2 parameters<br/>(manual nodes only)"] -->|False| S{"use rig: R2"}
  R["GripV R2 parameters (rig)<br/>rig copy + drivers"] -->|True| S
  G["global outputs › use rig"] --> S
  S --> P["parts bundle › R2"]
  subgraph "GripV parameters (variant selector)"
    S
    P
  end
```

- **`<part group>`** (for example `GripV R2 parameters`) holds only the manual constructors, as before the rig. Edit it as usual. `GripV controls` / `GripX controls` show these.
- **`<part group> (rig)`** is a duplicate of it in which the constructor is replaced by its rig copy, and which holds the handles' drivers:
  - triggers: `trigger parameters (rig)`, fed by `button top control` (group `trigger top control`, which uses `trigger top solve`). The control takes the press-face centre (`button top`), `face normal` and `arch radius` and solves the trigger's rotation, `shift z` and length on the arch, so the face points where the handle points. GripX has a second set tagged `(xbox)` and keeps its `gripD` style `Switch`.
  - sticks: `basic stick parameters (rig)` and `advanced stick parameters (rig)`. GripX's stick nodes are shared by both styles (the stick type *Menu Switch* picks one), so it has `… (rig dualsense)` and `… (rig xbox)` copies behind a `gripD` switch `style: <node>`.
  - bumpers: `R1L1 lever parameters (rig)` (GripX: one per style).
- **`use rig: <part>`** in the variant selector (`GripV parameters` / `GripX parameters`) is a Bundle *Switch* on `use rig` between the two groups.

The rig copies were made from the manual constructors, so inputs that no handle drives hold the manual values **as they were when the rig was built**. A later change to such an input in the manual group does not reach the `(rig)` group. Change both, or rebuild the rig.

Drivers: each driver sits in the `(rig)` group's animation data and reads one bone transform channel (location along the free axis, rotation, scale X, or a custom property like `arch radius`) with an expression Blender evaluates without Python ("simple expression"), such as `18.0 - d` for the bumper or `7.0 * s` for a radius. The trigger face normal uses `sin`/`cos`/`tan` of the handle's rotation the same way.

## Handle shapes and value labels

- Handle shapes are mesh objects named `WGT …` used as bone custom shapes: arrows for moves, a circle drawn at the real radius for the stick top and hole radius (so scaling it shows the new size), a two-sided X arrow and a separate up arrow for the bumper, balls for the grip handles.
- Value labels (`<rig>: <bone> label`) are mesh objects with a Geometry Nodes group of the same name: a Value node `value` (a driver keeps it equal to the parameter the handle sets) › *Value to String* › *Join Strings* › *String to Curves* › *Fill Curve*. Each label has a Child Of constraint to its bone with scale off, so it follows the handle without scaling with a radius circle. They draw in front and never render. Each bone's custom property `show` lists what its labels read (group, node, input, unit).

## Stick hole preview

Each rig scene has `<variant> grip with stick holes` (group `case rig stick hole preview`): the rigged basemesh variant minus the case's own `sticks cutouts` (exact boolean), so the stick hole handles show their effect. The plain basemesh collection is hidden (eye) in rig scenes. Nothing reads the preview, so exports do not change.

## The Grip Controls panel

`Grip` tab › **Case rig** comes from the [Grip Controls](05-add-ons.md#grip_controls-the-grip-tab) add-on (`rig.py`). It finds the rig as the armature with a `rest_pose` property in the current scene, toggles `use rig`, resets handles to `rest_pose`, saves and loads handle poses as JSON, reads the R2/R4 press angle from the `button top control` node named in the rig's `trigger groups` / `trigger controls` properties, and exports the mock-up. Rig scenes (`… rig`) set `variant` and `style` like the normal scenes. The Parts sections of the tab skip rig copies, so they always edit the manual nodes.

## Scripts and checks

| Script | What it does |
|---|---|
| `build_case_rig.py -- --in-place` | builds all three rigs on a Grip.blend without a rig (GripV in itself, GripX through `build_case_rig_x.py`, sticks and bumpers through `build_case_rig_parts.py`). It still makes the older layout (rig copies and `use rig` switches inside the part groups). |
| `split_rig_groups.py` | moves the rig copies into `(rig)` groups and puts the switches in the variant selector (the layout above). Run it after a build. It saves with the repo's add-ons on, so `tracking.json` is written. |
| `check_case_rig.py BLEND OUT.json [--scene GripX --variant GripX --style xbox] [--use-rig on/off] [--pose test]` | fingerprints every part's evaluated mesh in a scene. `--compare A B` lists what differs. `--pose test` moves and scales a set of handles on the scene's rig. |

Before committing a rig change, compare against main for all three rigs with `use rig` off, on, and with `--pose test`: every part must be identical (or differ only where you meant it to). Then run the Grip Controls tests with `GRIP_REPO` pointing at your clone.

Main's `Grip.blend` already contains the rig, so a change to it is made as a script that edits that file (like `split_rig_groups.py`), not by rebuilding from scratch.
