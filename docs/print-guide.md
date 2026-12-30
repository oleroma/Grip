# Printing guide (draft)

> **Draft.** This is the first written version, based on the development notes. It covers print settings that matter for fit. Cleaning and assembly: guide for [GripV](assembly-guide-gripv.md) or for [GripX and GripD](assembly-guide-gripx-gripd.md). Hardware: [bill of materials](bom.md). Settings below were tested on FDM printers with PLA unless stated otherwise.

## What to print

Exported files live in `orca_slicer/`, each as `.stl` and, where available, as an OrcaSlicer `.3mf`. The [print list](../orca_slicer/README.md) says which files to print for each shape and how many of each.

| Folder | Contents |
| --- | --- |
| `orca_slicer/GripV/case_standard/` | Case bottom and tops (capacitive `knob` or `plate`, with or without the D-pad stick) |
| `orca_slicer/GripV/parts/` | Buttons and caps, sticks, triggers, bumpers, D-pad stick, battery cover, cable holder, pins, scroll wheel |
| `orca_slicer/GripX/`, `orca_slicer/GripD/` | The two classic shapes (Xbox-like, DualSense-like): case parts, bumpers and triggers |
| `orca_slicer/GripX/parts/`, `orca_slicer/GripD/parts/` | Buttons and caps, sticks, D-pad stick, battery cover, cable holder, pins (the same in both) |

Parts that depend on fit come in a tolerance set. The folders are named for the setting: `tight`, `default` and `loose`, for example `buttons/default/cap_tight` (default button tolerance, tight caps) and `triggers/loose/press_default`. Start with `default`. If a part is too tight or too loose, print the neighbouring variant of that part only; you do not need to reprint the case. The [print list](../orca_slicer/README.md#tolerances) has a table of which folder to try for each problem.

## Solid case

The solid version is held together with screws. M2.5 DIN912 screws and nuts are used; the nut pockets are reinforced on all sides, because PLA can twist or bend while a nut is pressed in. Take your time when installing the nuts.

## Supports

The OrcaSlicer projects (`.3mf`) have the supports set up. If you print from the `.stl` files, set them yourself with your slicer's support painting. In each picture, the left side shows how the part lies on the plate, the right side shows it from below:

- 🟩 **green** needs support
- 🟥 **red** must stay without support: block it
- grey needs none

Parts without a picture print without supports. The `indent` cases have the same areas as the normal ones.

### GripV case

The case tops lie face down and need no supports, in every version.

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Case bottom, stock bumpers</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripv_case_bottom.webp" alt="GripV case bottom on the plate and from below, support areas in green" width="100%"></td>
    <td><img src="../media/supports/gripv_case_bottom_stock_bumpers.webp" alt="GripV case bottom for stock bumpers on the plate and from below, support areas in green" width="100%"></td>
  </tr>
  <tr>
    <th width="50%">Case top</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripv_case_top.webp" alt="GripV case top on the plate and from below, no supports" width="100%"></td>
  </tr>
</table>

### Hollow GripV case

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Middle plate</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripv_hollow_case_bottom.webp" alt="Hollow GripV case bottom on the plate and from below, support areas in green" width="100%"></td>
    <td><img src="../media/supports/gripv_hollow_middle_plate.webp" alt="Hollow GripV middle plate on the plate and from below, support areas in green" width="100%"></td>
  </tr>
  <tr>
    <th width="50%">Case top</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripv_hollow_case_top.webp" alt="Hollow GripV case top on the plate and from below, no supports" width="100%"></td>
  </tr>
</table>

### GripX case

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Case top</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripx_case_bottom.webp" alt="GripX case bottom on the plate and from below, support areas in green" width="100%"></td>
    <td><img src="../media/supports/gripx_case_top.webp" alt="GripX case top on the plate and from below, support areas in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <th width="50%">Case top, <code>dpad_stick</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripx_case_top_dpad_stick.webp" alt="GripX case top for the D-pad stick on the plate and from below, support areas in green, blocked areas in red" width="100%"></td>
  </tr>
</table>

### GripD case

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Case top</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripd_case_bottom.webp" alt="GripD case bottom on the plate and from below, support areas in green" width="100%"></td>
    <td><img src="../media/supports/gripd_case_top.webp" alt="GripD case top on the plate and from below, support areas in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <th width="50%">Case top, <code>dpad_stick</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripd_case_top_dpad_stick.webp" alt="GripD case top for the D-pad stick on the plate and from below, support areas in green, blocked areas in red" width="100%"></td>
  </tr>
</table>

### Other parts

All sticks have the same areas on the underside. The Xbox cap stick also needs support under its rim.

<table>
  <tr>
    <th width="50%">Sticks</th>
    <th width="50%"><code>StickL_Xbox_cap</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/stick.webp" alt="Stick on the plate and from below, support areas in green, blocked areas in red" width="100%"></td>
    <td><img src="../media/supports/stick_xbox_cap.webp" alt="Xbox cap stick on the plate and from below, support areas in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <th width="50%">Scroll wheel holder</th>
    <th width="50%">Cable holder, GripV only</th>
  </tr>
  <tr>
    <td><img src="../media/supports/scrollwheel_holder.webp" alt="Scroll wheel holder on the plate and from below, support areas in green" width="100%"></td>
    <td><img src="../media/supports/gripv_cable_holder.webp" alt="GripV cable holder on the plate and from below, support areas in green" width="100%"></td>
  </tr>
</table>

## PCB slot

The PCB sits on a 1 mm edge around its perimeter.

- Reduce the **XY distance between supports and the part** to about **0.2 mm**, so the edge is properly supported.
- Use a **solid support interface** with no gaps. It greatly improves the surface quality of the PCB slot and the supports come off as one piece.

## Tolerances and printer calibration

Every printer is a little different. If a `default` part does not fit, print its `tight` or `loose` version.

## Still missing

- Photos and a video guide for cleaning and assembly. The written [assembly guide](assembly-guide.md) is a draft that has not been checked step by step on a build yet.
- Recommended slicer profiles
- A tolerance test print
