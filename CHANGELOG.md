# Changelog

Newest first.

## Unreleased (since 0.1.0)

### GripD

- GripX's DualSense style is now its own variant, **GripD**. The `variant` menu is GripV / GripX / GripD; the `style` menu is gone.
- GripD exports to `orca_slicer/GripD/` and is released on its own (`gripd-v...`). GripX keeps `orca_slicer/GripX/`. File names no longer carry `_xbox` / `_dualsense`, and the `xbox_style/` / `dualsense_style/` folders are gone.
- Part parameters are layers: `GripV`, `GripX` and `GripD <part> parameters`, each holding only what it changes.

### Printed files

- **Hollow GripV case**: a thin shell without screws; a middle plate holds the board and locks the case.
- **Stock bumpers** for GripV: fixed, hand-modelled L1 and R1, for the standard and the hollow case.
- GripV bumpers come in every mix of press and stem tolerance: `bumpers/press_<fit>/stem_<fit>/`.
- GripD trigger folders: `triggers/<fit>/press_<fit>/` holds L2 and R2, and its `short/` and `long/` hold the two lengths of L4 and R4.
- GripX and GripD projects: more room around the left sticks, whose supports ran into each other.
- Hollow GripV zips no longer hold pins and nut locks.
- The printing guide is split by case, with the settings the projects use.
- GripV case tops with a top grid end in `_grid.stl` (were `_top_grid.stl`), so the plate names in the 3MFs read "top grid" and "top indent grid".
- The capacitive parts are now `capacitive_knob.stl` and `capacitive_plate.stl` (were `cap_knob.stl` and `cap_plate.stl`), so they are not mixed up with the button caps. Case tops and zips keep `cap_knob` / `cap_plate` in their names.
- GripX and GripD D-pad caps are 2.72 mm high like the other caps. The button caps now always export with `dpad stick` off; with it on they came out empty.
- The GripD D-pad stick project with the knob has its four Select caps back.

### Case rig

Reshape the grip by dragging handles in the viewport, no hand scan needed ([how to use it](docs/blender/customize/06-case-rig.md), [how it is wired](docs/blender/develop/08-case-rig.md)). Off by default: with the global `use rig` off, every part and export is exactly as before.

- Three rigs, each in its own scene: `GripV rig`, `GripX dualsense rig`, `GripX xbox rig`. A rig scene shows the grip with its stick holes cut, all buttons, triggers, bumpers, sticks, D-pad stick and scroll wheel, and no heavy case parts.
- GripV grip handles: palm swell, three finger fins, stand, thenar surface. GripX: handle tip (swing about a pivot on the handle's own axis), handle front (tilt) and handle width; the handle bends evenly instead of folding.
- Trigger handles (R2/R4) on every rig: one ball at the press face, G moves it, R turns it, and the face always points where the handle points. Moving a trigger never bends the grip.
- Stick handles (height arrow, top radius and hole radius circles to scale) and bumper handles (R1 button X, R1 button height) on every rig, each showing the value it sets as a Geometry Nodes text label.
- Trigger stopper handles (`R2 stopper`, `R4 stopper`) on every rig: a two-sided arrow at the end of the stopper ridge, G along the arch sets `stopper length`, with a value label.
- Trigger arch handles (`R2 arch`, `R4 arch`) on every rig: the arch drawn through the press face, drag it (G) to set the arch radius (replaces the `arch radius` custom property). The arch handle sits on the trigger's real arch and follows it (moves with the press face and turns with the trigger round the switch). The arch centre never goes below the switch.
- All value labels of a rig sit in one `handle labels` collection: hide it to hide them all.
- Every handle works on its own, Alt+G / Alt+R / Alt+S give back the original exactly, and only native Blender features are used (bones, constraints, simple drivers, Geometry Nodes): no scripts needed.
- Each rigged part's parameter group is followed by a `(rig)` group (`GripV R2 parameters (rig)`, …) in the variant selector. It takes the manual values and, with `use rig` on, changes only what the handles change, so the manual parameter groups hold only your values and editing one works with the rig on too.
- The **Grip** tab has a **Case rig** panel (Grip Controls): use rig, back to original, save/load shape, press angle read-out, mock-up export. No sliders: numbers stay in the parameter nodes. The text-block panel script is gone.
- Scripts and checks in [`tools/case_rig/`](tools/case_rig/README.md).

### Fill (indent)

- New global `pattern fill` (none / indent / lattice), split off from `body type`, which is now only standard / hollow. The indent works on both bodies, so a **hollow case can have the indent** too. The lattice needs the hollow body; a standard body ignores it. Old `indent` = standard + indent, old `lattice` = hollow + lattice, with the same result as before.
- In a shell the inner wall now follows the pockets, so the wall keeps its `shell thickness` behind them. It is measured straight through the wall (new group `even offset`), so it comes out even.
- GripV hollow case with the indent: new STLs `case_hollow/case_*_hollow_indent*.stl`, and print plates for them in the hollow case projects.
- GripX gyroid and voronoi indents use milwud's April fill values (commit 416d9b8), translated onto today's fill inputs by node logic; GripV gets Olex's last tuning before the fill refactor for all six patterns.
- New in `indent`: seam protection (`protect seam`, a band of plain material where the case halves meet, set by `protect flat surface` / `smooth flat surface`), an internal `mirror along seam` switch (off), and *Smooth Geometry* on the meshed voxels (`smooth meshed voxels`). Voronoi `randomness` is now a parameter.

### Grip Controls

- Rig scenes keep `variant` and `style` in step like the normal scenes, and the Parts sections ignore the rig's copies.
- The add-on is developed in [oleroma/grip_controls](https://github.com/oleroma/grip_controls) and synced into `extensions/`.

## 0.1.0 beta (2026-12-11)

First pre-releases: [gripv-v0.1.0](https://github.com/oleroma/Grip/releases/tag/gripv-v0.1.0) and [gripx-v0.1.0](https://github.com/oleroma/Grip/releases/tag/gripx-v0.1.0), one zip per variant.

### Printed files

- **Hollow GripV case**: a thin shell without screws; a middle plate holds the board and locks the case.
- **Stock bumpers** for GripV: fixed, hand-modelled L1 and R1.
- GripV bumpers come in every mix of press and stem tolerance: `bumpers/press_<fit>/stem_<fit>/`.
- GripD trigger folders: `triggers/<fit>/press_<fit>/` holds L2 and R2, and its `short/` and `long/` hold the two lengths of L4 and R4.
- GripX and GripD projects: more room around the left sticks, whose supports ran into each other.
- Hollow GripV zips no longer hold pins and nut locks.
- The printing guide is split by case, with the settings the projects use.
- Exported parts are sorted into tolerance folders (`tight`, `default`, `loose`, `cap_*`, `press_*`), so you can reprint only the part that does not fit.
- File names now match what the exporter writes, with underscores instead of spaces (`battery_cover.stl`, `dpad_stick_cap.stl`, …), on GripV and GripX. GripX triggers moved from `Xbox_style/` to `xbox_style/`.
- GripV and GripX export the scroll wheel (`parts/scrollwheel/`).
- Capacitive parts are `cap_knob.stl` and `cap_plate.stl`, exported per controller.
- GripX: case tops with circle or hexagonal holes, long or short triggers, OrcaSlicer projects.
- Design tuning: stick variants (including the Elite 2 stick base), triggers, face button, Select and Home caps, back screws, R4 and the GripX dualsense back case.

### Guides

- [Printing guide](docs/print-guide.md) (draft) and a [print list](orca_slicer/README.md) per shape: which files, how many and which tolerance folder.
- [Assembly guide](docs/assembly-guide.md) and [bill of materials](docs/bom.md) (drafts).
- [Documentation for Grip.blend](docs/blender/README.md): a guide to customizing and exporting parts, and a guide to the node system for contributors.
- [Roadmap](ROADMAP.md) and [contributing guide](CONTRIBUTING.md).

### Blender project

- `Grip.blend` needs Blender 5.2 or newer.
- Export presets (`combi_export`) and `blender/tracking.json`, which records every preset value on save (`blender_tracking`). Both extensions are in [`extensions/`](extensions/README.md).
- The **Grip** tab in the 3D Viewport sidebar (`grip_controls`) gathers the most used settings and keeps `variant` in step with the scene.
- Every input that `tracking.json` tracks has a tooltip, written by `scripts/apply_tooltips.py`.
- Node group and input names are free of typos (`wdith` is `width`, `GripX contols` is `GripX controls`, …), fixed with `scripts/fix_names.py`. Values did not change.

### Repository and tools

- Models, the Blender file and large images are stored with Git LFS. Clone the repository; "Download ZIP" gives pointer files.
- The full CC BY-NC-SA 4.0 licence text is in [LICENSE](LICENSE); the extensions are GPL.
- Issue forms for fit reports and problems.
- orca_reload (now in the [Orca 3MF add-on](https://github.com/oleroma/orca_3mf)) updates the parts in OrcaSlicer projects from the STL files in one run.
- [tracking_diff](tools/tracking_diff/README.md) lists the changes in `tracking.json` in readable form.
- [release](tools/release/README.md) checks `orca_slicer/`, packs one zip per variant and publishes it with release notes.
