# Printing guide (draft)

> **Draft.** This is the first written version, based on the development notes. It covers print settings that matter for fit. Cleaning and assembly: [assembly guide](assembly-guide.md). Hardware: [bill of materials](bom.md). Settings below were tested on FDM printers with PLA unless stated otherwise.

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

## PCB slot

The PCB sits on a 1 mm edge around its perimeter.

- Reduce the **XY distance between supports and the part** to about **0.2 mm**, so the edge is properly supported.
- Use a **solid support interface** with no gaps. It greatly improves the surface quality of the PCB slot and the supports come off as one piece.

If the PCB sits slightly shifted in Y (for example sticks that look misaligned), enable the **pillars** option in the global parameters.

## Tolerances and printer calibration

Every printer is a little different. The global parameters in `Grip.blend` have three presets for `tolerance`, `cap tolerance` and `press tolerance`: `tight`, `default` and `loose`. If the default exports do not fit, change the preset and re-export, or print a different variant from `orca_slicer/`.

## Still missing

- Photos and a video guide for cleaning and assembly. The written [assembly guide](assembly-guide.md) is a draft that has not been checked step by step on a build yet.
- A few files are not confirmed yet (see [Known gaps](../orca_slicer/README.md#known-gaps)).
- Recommended slicer profiles
- A tolerance test print
