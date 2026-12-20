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
- **GripX:** `case rig rest` › `case rig width (<rig>)` (Geometry Nodes, vertex group `rig_width`, driven by the `handle width` bone) › `case rig` (Armature) › `case rig pins`. The handle bends evenly along its axis, from just in front of the pivot over about 42 mm. Above Z 57 and the middle of the body (|X| < 28) never move. DualSense: the axis is the main direction of the handle solid. Xbox: the line through the middles of the handle's cross sections (its handle leans out).

- **All rigs:** `case width` (Geometry Nodes, group `case width (<rig>)`) sits after `case rig pins` and before MirrorX, so the pins never undo it. Each cage vertex moves along X by `side move` × smoothstep(X over `stretch at X` ± `stretch zone`/2) (GripV 21 .. 27 mm, GripX 24.6 .. 28.2 mm: between the last cage column of the battery section and the first of the handle, so only the crease stretches); `side move` is driven by the `case width` bone and is 0 when `use rig` is off. The flat top only slides sideways and the seam (X = 0) never moves. The grip handle bones on the moving part keep their place; only their custom shape offset (`custom_shape_translation`) is driven by the same move, so nothing deforms twice. Made by `add_case_width.py`.

Weights, pins and axes are computed by `case_rig_core.py` (numpy) when the rig is built.

## Part parameters: `(rig)` groups and switches in the selector

The parts read the rig through the normal [parameter system](02-parameter-system.md). For every rigged part (R2, R4, stick R, stick L, lever R1L1, in GripV and GripX):

```mermaid
flowchart LR
  M["GripV R2 parameters<br/>(manual nodes only)"] --> R["GripV R2 parameters (rig)"] --> P["parts bundle › R2"]
  subgraph "GripV parameters (variant selector)"
    M
    R
    P
  end
```

- **`<part group>`** (for example `GripV R2 parameters`) holds only the manual constructors, as before the rig. Edit it as usual. `GripV controls` / `GripX controls` show these.
- **`<part group> (rig)`** sits right after it in the variant selector. It holds no parameters of its own: it takes the manual bundle as its input and, with `use rig` on, replaces only the items the handles drive:

  ```mermaid
  flowchart LR
    I["Group Input<br/>'manual bundle'"] -->|False| U{"Switch 'use rig'"}
    I --> SB["Separate Bundle<br/>'manual values'"]
    SB --> A["Math: manual + move<br/>(radii: manual × scale)"]
    V["Value 'move: …'<br/>(driver on a handle)"] --> A
    I --> S1["Store Bundle Item<br/>'rig value: …'"] --> S2["Store Bundle Item …"]
    A --> S1
    S2 -->|True| U
    G["global outputs › use rig"] --> U
    U --> O["Group Output"]
  ```

  Each *Store Bundle Item* replaces one item, so everything else (other items, marks, tolerance sets, the GripX style switch, the stick type menu) comes straight from the manual group. (A *Join Bundle* would do the same but warns about duplicate items.)
  - sticks and bumpers: one `move: <item>` Value node per item, with a driver that reads the handle (`d` for a move, `s` for a scale), and an `apply: <item>` Math node (Add, or Multiply for radii).
  - triggers: `button top control` (group `trigger top control`, which uses `trigger top solve`) takes the press-face centre (`button top`), `face normal` and `arch radius` from the handle, and every other input and every `original …` input from `manual values`. `arch radius` is the manual `trigger radius` plus `move: arch radius` (rho·(s − 1) from the scale s of the `R2/R4 arch` handle). The control outputs "original + solve(now) − solve(rest)", so at rest it gives the manual values exactly, and it solves the trigger's rotation, `shift z` and length on the arch so the face points where the handle points. Its outputs feed the stores.
  - Since the variant layers (scripts/parameters/variant_layers.py) the parameter side is one `handles` group (every driven value, per armature `case rig` / `case rig X xbox` / `case rig X dualsense` one Combine per part, picked by `variant index` 0 GripV / 1 GripX / 2 GripD) and one `<part> rig` group per part holding only the math. The `rig` group runs after the part layers, only for the part asked for, when `use rig` is on.

Because the moves are added to the live manual values, a handle at rest gives exactly the manual value even after you edit the manual group, and with any GripX stick type or trigger length menu choice. Only the items a handle drives are stored, and each must be a plain bundle item of its constructor (an input copied unchanged into the constructor's *Combine Bundle*); `live_rig_groups.py` checks that.

Bundle items the handles drive: triggers `trigger radius`, `stopper length` (the `R2/R4 stopper` handle: manual + R·atan(d / r), d = move along the arch at the ridge top, r = R − height − stopper height, so the radial cut at the stopper's end passes through the handle; added by `add_stopper_handles.py`), `button rotation`, `shift z`, `trigger length`, `trigger top bevel`, `trigger height`, `button radius offset`, `button pressed height`, `x offset`, `tip angle offset`, `tip shear`; sticks `stick heght` (sic), `stick top radius`, `hole radius`; bumpers `button front shift X`, `bumper button height`.

## Handle shapes and value labels

- Handle shapes are mesh objects named `WGT …` used as bone custom shapes: arrows for moves, a circle drawn at the real radius for the stick top and hole radius (so scaling it shows the new size), a two-sided X arrow and a separate up arrow for the bumper, balls for the grip handles.
- Value labels (`<rig>: <bone> label`) are mesh objects with a Geometry Nodes group of the same name: a Value node `value` (a driver computes the parameter the handle sets: the manual node's input plus the handle's move, or times its scale) › *Value to String* › *Join Strings* › *String to Curves* › *Fill Curve*. Each label has a Child Of constraint to its bone with scale off, so it follows the handle without scaling with a radius circle. They draw in front and never render. Each bone's custom property `show` lists the manual value its labels start from (group, node, input, unit). On GripX sticks that is the node of the stick type the rig was built on. All labels of a rig are in one collection, `handle labels` / `handle labels (dualsense)` / `handle labels (xbox)`, a child of the rig's collection, so one eye click hides them.

## Stick hole preview

Each rig scene has `<variant> grip with stick holes` (group `case rig stick hole preview`): the rigged basemesh variant minus the case's own `sticks cutouts` (Manifold boolean), so the stick hole handles show their effect. The plain basemesh collection is hidden (eye) in rig scenes. Nothing reads the preview, so exports do not change.

## The Grip Controls panel

`Grip` tab › **Case rig** comes from the [Grip Controls](05-add-ons.md#grip_controls-the-grip-tab) add-on (`rig.py`). It finds the rig as the armature with a `rest_pose` property in the current scene, toggles `use rig`, resets handles to `rest_pose`, saves and loads handle poses as JSON, reads the R2/R4 press angle from the `button top control` node named in the rig's `trigger groups` / `trigger controls` properties (following its links back to the manual `trigger parameters` node and the handle moves; where a menu picks the trigger, it uses the values stored on the control), and exports the mock-up. Rig scenes (`… rig`) set `variant` and `style` like the normal scenes. The Parts sections of the tab skip rig copies, so they always edit the manual nodes.

## Scripts and checks

| Script | What it does |
|---|---|
| `build_case_rig.py -- --in-place` | builds all three rigs on a Grip.blend without a rig (GripV in itself, GripX through `build_case_rig_x.py`, sticks and bumpers through `build_case_rig_parts.py`). It still makes the older layout (rig copies and `use rig` switches inside the part groups). |
| `split_rig_groups.py` | moves the rig copies into `(rig)` groups and puts the switches in the variant selector (the layout above). Run it after a build. It saves with the repo's add-ons on, so `tracking.json` is written. |
| `live_rig_groups.py` | turns the `(rig)` groups that `split_rig_groups.py` makes (copies, switched in the selector) into the layout above: manual bundle in, stores, `use rig` switch inside, chained after the manual group. Run it after `split_rig_groups.py`. |
| `add_case_width.py` | adds the `case width` handle, its modifier, label and shape offsets to all three rigs (2026-12-18). |
| `add_arch_floor.py` | rebuilds `trigger top solve` / `trigger top control` from `trigger_nodes.py` with the arch floor (radius used = max(arch radius, (U² + V² − h²/4)/(2U − h)), so `shift z` ≥ 0: the axis never below the switch contact) and swaps them in (control nodes keep values, links, drivers). Same clamp in `trigger_model.inverse`. |
| `add_arch_follow.py` | makes the `R2/R4 arch` bone shape follow the trigger: widget `WGT <rig>: R2/R4 arch` gets a Geometry Nodes group of the same name that runs the manual and `(rig)` parameter groups, Separate Bundle, and draws trigger_model.py's outer arch (axis from `button rotation`, `shift z`, `button radius offset`, `x offset` over the switch position from `board part`) 35 mm each way from the press face, moved into `grip root` rest space; the bone draws it with `custom_shape_transform` = `grip root`. Removes the swing driver (it made a dependency cycle). Switches the handle from S to G: scale locked, location Y (out of the arch at the press face) limited to the arch radius range, and the `move: arch radius` and label drivers read `location[1]`: arch radius = manual + clamp(y). Run after `add_arch_handles.py`. |
| `add_arch_handles.py` | adds the `R2 arch` / `R4 arch` handles (child of `button top`, arc shape through the press face, S = arch radius: manual + rho·(s − 1), rho = distance of the press face centre from the arch axis; a driver on its custom shape rotation turns the arc about the arch axis by β(R′) − β(R0), the circle-intersection angle at the press face between the switch contact and the axis, so it follows the solve's swing) to all three rigs; the `move: arch radius` drivers read their scale and the old `arch radius` custom property is removed (2026-12-18). Run after `add_stopper_handles.py`. |
| `add_rig_workspaces.py` | adds the workspaces `GripV rig`, `GripX dualsense rig`, `GripX xbox rig`: copies of the GripX workspace layout, each pinned to its rig scene, mode Pose (the rig is the active object of its scene), node editors on `<V> controls` › `global` and › `<V> R2 parameters`, sidebar open; each tab sits after its controller's. Python can't set a workspace's pinned scene or tab order, so it writes those two `WorkSpace` fields directly, after finding and checking their place in memory. Run on a file saved with the GripX workspace open (2026-12-18). |
| `add_stopper_handles.py` | adds the `R2 stopper` / `R4 stopper` handles (stores in the `(rig)` groups, labels) to all three rigs and moves every rig's labels into its `handle labels` collection (2026-12-18). Run after `add_case_width.py`. |
| `check_case_rig.py BLEND OUT.json [--scene GripX --variant GripX --style xbox] [--use-rig on/off] [--pose test] [--edit manual]` | fingerprints every part's evaluated mesh in a scene. `--compare A B` lists what differs. `--pose test` moves and scales a set of handles on the scene's rig. `--edit manual` changes a few values in the manual groups first, so rig on and rig off must still agree. |

Before committing a rig change, compare against main for all three rigs with `use rig` off, on, and with `--pose test`: every part must be identical (or differ only where you meant it to). With `--edit manual`, rig on and rig off must be identical. Then run the Grip Controls tests with `GRIP_REPO` pointing at your clone.

Main's `Grip.blend` already contains the rig, so a change to it is made as a script that edits that file (like `split_rig_groups.py`), not by rebuilding from scratch.
