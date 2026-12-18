# 6. Case rig: shape the grip with handles

The case rig lets you reshape the grip by dragging handles in the viewport instead of typing numbers. It changes the handle shape of the case, the triggers (R2/R4), the sticks and the bumpers. You don't need a hand scan.

The rig is **off by default**. With **use rig** off, every part and every export is exactly the controller as modelled, whatever the handles say.

## Where it is

Each controller has its own rig scene with its own armature:

| Scene | Controller | Armature | Basemesh it bends |
|---|---|---|---|
| `GripV rig` | GripV | `case rig` | `basemesh GripV` |
| `GripX dualsense rig` | GripX, dualsense style | `case rig X dualsense` | `basemesh_D_style` |
| `GripX xbox rig` | GripX, xbox style | `case rig X xbox` | `basemesh_X_style` |

A rig scene shows the grip with its stick holes cut (`… grip with stick holes`, so you can see what the stick hole handles do), the buttons, triggers, bumpers, sticks, D-pad stick and scroll wheel, and the rig. The heavy case parts are left out, so it stays fast. The parts are the same objects as in `GripV` / `GripX`, not copies.

## Using it

1. Click the rig's workspace tab: **GripV rig**, **GripX dualsense rig** or **GripX xbox rig** (each sits after its controller's tab). It opens that rig scene in Pose Mode with the rig picked, the sidebar open and the node editors on that controller's `global` and R2 parameters. With the Grip Controls add-on on, `variant` (and for GripX `style`) follow, like in the normal scenes, and the add-on picks the rig again if you clicked another object in the rig scene.
2. Open the **Grip** tab in the sidebar (**N**) › **Case rig** and tick **Use rig**.
3. Select a handle and drag it with **G**, turn it with **R** (triggers) or scale it with **S** (radius circles). Each handle only moves the way it is meant to. The other directions are locked.
4. **Alt+G**, **Alt+R** or **Alt+S** puts the selected handle back to the original. **Back to original** in the panel puts every handle back.
5. To move several handles together, select them all (Shift+click or **B**) and drag.
6. **Save shape** / **Load shape** write and read every handle's position as a `.json` file. **Export mock-up STLs** (GripV rig) writes `mockup_top.stl` and `mockup_bottom.stl`: the grip with all its buttons as one solid, split like the case, to print and test in your hand.
7. To print the reshaped grip, leave **Use rig** on and export from the `GripV` or `GripX` scene as usual.

The panel has no sliders on purpose: the handles are for shaping, and exact numbers belong in the parameter nodes. It does show the R2/R4 press angle and warns when it gets steeper than `max press angle`.

Every stick, bumper and stopper handle shows the value it sets next to it (for example `stick height 9.00 mm`). These labels are made with Geometry Nodes, so they work without scripts. All labels of a rig sit in one collection inside the rig's collection: `handle labels` (GripV rig), `handle labels (dualsense)`, `handle labels (xbox)`. Hide it (eye in the Outliner) to hide every label.

## The handles

### Grip shape (GripV)

| Handle | What it moves |
|---|---|
| `palm swell` | the palm swell on its own (the fins stretch from it to their handles) |
| `fin middle handle`, `fin ring handle`, `fin pinky handle` | the lobe each finger curls round |
| `stand handle` | the low end of the handle, which it stands on together with the pinky fin |
| `thenar surface` | the surface under the thumb base |

The arrows point along the grip surface's normal at each handle. The flat top, the area around the buttons (the hidden `exception zone (never changes)`), the battery box and the mirror seam never move. Each handle can move at most 15 mm from its rest position (triggers 10 mm).

### Grip shape (GripX)

| Handle | What it moves |
|---|---|
| `handle tip` | the ball where the handle's axis leaves the handle end. The handle swings about a pivot on that axis, level with the right stick: left/right splays it, up/down swings it, along the axis makes it longer or shorter. The left handle mirrors. |
| `handle front` | the front face under the triggers. **R** tilts it forward or back about its top. |
| `handle width` | the ball on the outer side. Drag it out or in to make the handle wider or narrower. |

The handle bends evenly along its axis, so swinging it up doesn't fold it under the top shell. The flat top and the middle of the body (the battery) never move.

### Triggers (all rigs)

| Handle | What it does |
|---|---|
| `R2 button top`, `R4 button top` | the ball is the centre of the trigger's press face. **G** moves it, **R** turns the face. The trigger's face always points where the handle points. L2/L4 mirror. |
| `R2 arch`, `R4 arch` | an arc of the trigger's real arch, about 35 mm each way from the press face. It is drawn from the same values as the trigger, so it sits on the arch and follows the trigger: it moves with `button top` and turns with the trigger round the switch. Click the arc and drag it with **G** along its arrow: out makes the arch bigger, in makes it smaller, 1 mm of drag = 1 mm of arch radius (`arch radius` = manual trigger radius + drag); the arc shows the arch you get. Alt+G resets. Range R2 15 to 80 mm, R4 40 to 200 mm (GripX 15 to 200). The label shows the arch radius. |
| `R2 stopper`, `R4 stopper` | two-sided arrow at the end of the stopper (the ridge on the inside of the trigger arch). **G** along the arch: `stopper length`, the end of the stopper stays under the handle. Range: 6 mm up to 10 mm longer (and 4 mm short of the press face). The label shows the length. It marks the stopper of the trigger as modelled; after moving `button top` the move still applies, but the arrow no longer sits exactly on the end. |

Moving a trigger handle never bends the grip. The arch centre never goes below the switch: where `button top` or `arch` would put it lower, the trigger takes the smallest arch that keeps the centre level with the switch contact (the arch handle shows the arch really used; the arch label still shows what the handle asks for).

### Sticks and bumpers (all rigs)

| Handle | Shape | What it sets |
|---|---|---|
| `StickR top`, `StickL top` | arrow pointing up | **G** up/down: `stick height` |
| `StickR top radius`, `StickL top radius` | circle on the stick top's edge, moves up and down with the height handle | **S**: `stick top radius` |
| `StickR hole radius`, `StickL hole radius` | circle on the edge of the stick hole in the case | **S**: `hole radius` |
| `R1 button X` | two-sided arrow on the middle of the bumper's face | **G** left/right: `button front shift X` |
| `R1 button height` | arrow up, same place | **G** up/down: `button height` |

L1 mirrors R1.

### Case width (all rigs)

| Handle | Shape | What it sets |
|---|---|---|
| `case width` | two-sided arrow on the outer edge of the flat top, right side | **G** left/right: moves each side of the controller straight out (or in) by that much; the label shows how much wider the whole controller gets (twice the move). Range -5 to +15 mm per side. |

The controller stretches only in the crease beside the battery section (GripV X 21 to 27 mm, GripX X 24.6 to 28.2 mm, after the battery section's slope), so the handles and the battery section keep their shape. The middle stays as it is, everything outside the lines (handles included) moves out whole, and the case top and bottom simply get wider. Only the shell changes: sticks, buttons, D-pad, bumpers and triggers stay where the board puts them. The grip handles on the moving side are drawn moved with it. The line and band are the Value nodes `stretch at X` and `stretch zone` in the group `case width (<rig>)`.

## What the rig changes in the file

Each rigged part has a `(rig)` group right after its parameter group:

- `GripV R2 parameters`, `GripV stick R parameters`, `GripV lever R1L1` and the others hold **only your manual values**. Edit them as before, with the rig on or off.
- `GripV R2 parameters (rig)` and the other `(rig)` groups take your group's values as they are. With **use rig** off they pass them straight on. With it on, they change only what the handles change: your value plus the handle's move (radii: your value times the handle's scale).
- In `GripV parameters` / `GripX parameters` they are chained: `GripV R2 parameters` → `GripV R2 parameters (rig)` → the parts bundle.

So a handle at rest always gives exactly your manual value, and a change you make in the manual group shows with the rig on too. If you change a value a handle moves (say `stick height`), the handle keeps its offset on top of your new value.

How it is built: [Case rig in the contributor guide](../develop/08-case-rig.md).
