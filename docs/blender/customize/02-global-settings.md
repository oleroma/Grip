# 2. Global settings

The node `global parameters` inside the group `global` holds the switches that apply to the whole controller. You find it at the top of the controls panel. The export presets override several of them while they export (variant, subdivision, voxel resolution, body type, tolerances), so what you set here mostly matters for what you see while editing.

## Which controller

| Setting | What it decides |
|---|---|
| `variant` | GripV, GripX (Xbox style), GripD (DualSense style) or GripS (SNES style). It picks the basemesh and the preset of every part. It must match the scene you are in; see [Getting started](01-getting-started.md#choose-the-controller). |
| `board` | the controller board the case is made for: `alpakka` or `osumgp`. The parts move to that board's buttons, sticks and triggers. The export presets always use `alpakka`. |

## How the case is built

| Setting | What it decides |
|---|---|
| `body type` | the inside of the case: `standard` (solid) or `hollow` (a thin shell with ribs and bosses, clipped onto a middle plate). See [Case and body types](04-case.md). |
| `pattern fill` | a pattern on the outer wall, for either body: `none`, `indent` (pockets pressed into the surface) or `lattice` (the wall is replaced by strips). `lattice` needs the `hollow` body; a `standard` body ignores it. |
| `hollow top` | GripV with a `standard` body only: makes the top half a shell while the bottom stays solid. This is a lighter top on a solid bottom. The GripV "Case standard" export turns it on, so the released GripV standard tops are shells. |
| `fill type` | which pattern `pattern fill` uses: Gyroid, FischerKoch S, FischerKoch CY, Voronoi, Diamond, Primitive or cubic. `manual` is unfinished and destroys the case; do not use it. Ignored without a pattern fill, and it changes nothing for `lattice`, which follows its own curves. |
| `ribs` | shells (`hollow` body, `hollow top`): adds stiffening ribs inside the top half. |
| `pillars` | adds support pillars inside the case bottom. Not used by the `hollow` body, unless it has the `lattice`. |
| `screws` | `standard` body: cuts the screw holes and nut pockets. Turn it off only if you hold the case together another way. |
| `screws hollow` | `hollow` body: adds solid bosses around the screws so the screws have something to bite into. |
| `subdivision level` | how smooth the case surface is (low to very high). Keep it low while editing; the case exports use very high. |
| `voxel resolution` | how fine the shell of `hollow` and `hollow top` bodies and the `indent` pattern are (low, medium or high voxel size). Higher is smoother but much slower. The case exports use high. |

## Features

| Setting | What it decides |
|---|---|
| `cable holder` | which USB opening is cut. On: a wider opening that takes the printed [cable holder](parts/pcb-and-cable.md#cable-holder), which clamps the cable inside the case. Off: a plain USB opening. |
| `stock bumpers` | replaces the generated L1/R1 bumpers and their case openings with fixed, hand-modelled bumpers. Use it if you do not want to tune bumpers. |
| `top wire cutouts` | cuts wire channels into the case top. |
| `R4 wire cutouts` | cuts a wire channel into both halves, probably for the back-paddle (R4/L4) switch wiring. |
| `horizontal buttons` | which button shaft design is used. On (as saved and released) is the current design, probably made to be printed lying down. Off is an older design that gives unstable results; leave it on. |
| `button logo` | engraves the symbols on the ABXY caps and the Home cap. |
| `marks` | engraves an identification letter on the button shafts and triggers (the bumpers have their own switch). See [Marks and logos](parts/marks-and-logos.md). |

## Fit

| Setting | What it decides |
|---|---|
| `tolerance` | tight, default or loose fit of the button shafts in the case and of the triggers in their openings |
| `press tolerance` | tight, default or loose press travel of the triggers and the GripV bumpers |
| `cap tolerance` | tight, default or loose fit of the caps on the button shafts (GripV; GripX has the same value for all three) |

Each part decides what "tight", "default" and "loose" mean for itself. See [Fit and tolerances](03-fit-and-tolerances.md).
