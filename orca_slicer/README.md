# Printed parts

<!-- tools/release/build_release.py copies the "## Print list" section below whose heading names the controller (GripV, GripX, GripD) into the PRINT_LIST.md of each of its zips. -->

Every printable part as `.stl`, plus OrcaSlicer projects (`.3mf`). Easiest start: a [release zip](https://github.com/oleroma/Grip/releases), which holds one version with its files and projects.

> **Files that look empty?** They are Git LFS pointers. See [LFS](../readme.md#lfs-and-file-download).

- [Tolerances](#tolerances)
- [Print list: GripV](#print-list-gripv)
- [Print list: GripX](#print-list-gripx)
- [Print list: GripD](#print-list-gripd)
- [Release zips](#release-zips)

## Tolerances

Parts that fit into each other come in `tight`, `default` and `loose`. Tuned on a Bambu Lab A1, 0.4 mm nozzle, 0.16 mm layers: start with `default`.

| Folder | Setting | Parts |
| --- | --- | --- |
| `tight/`, `default/`, `loose/` | `tolerance` | button shafts, triggers |
| `cap_tight/`, `cap_default/`, `cap_loose/` | `cap tolerance` | caps |
| `press_tight/`, `press_default/`, `press_loose/` | `press tolerance` | triggers, GripV bumpers |
| `stem_tight/`, `stem_default/`, `stem_loose/` | bumper stem tolerance | GripV bumpers |

File names carry the same letters: `L2_D_PD.stl` is tolerance `default`, press `default`; `cross_D_CD.stl` is shaft `default`, cap `default`; `L1_PD_SD.stl` is press `default`, stem `default`.

The `_tol_grid` OrcaSlicer projects put all fits of a part on one plate, to test them in one print.

### Start with default, reprint only what does not fit

The case stays: these settings change the part, not its opening.

| If | Print |
| --- | --- |
| a button shaft sticks | the shaft and its caps from `buttons/loose/` |
| a button shaft wobbles | the shaft and its caps from `buttons/tight/` |
| a cap falls off | the cap from `cap_tight/`, next to its shaft |
| a cap does not go on, or cracks | the cap from `cap_loose/`, next to its shaft |
| a trigger rubs or sticks | the trigger from `loose/` |
| a trigger rattles | the trigger from `tight/` |
| a trigger or GripV bumper has free play before the click | the part from `press_tight/` |
| a trigger or GripV bumper clicks on its own | the part from `press_loose/` |
| a GripV bumper sticks or moves stiffly on its stem | the bumper from `stem_loose/` |
| a GripV bumper wobbles on its stem | the bumper from `stem_tight/` |

Caps belong to their shaft: when you change the shaft folder, reprint its caps from the new folder.

## Print list: GripV

Paths start in `GripV/`, or in the top folder of a release zip, at `default` tolerance. Projects: `GripV_case_*.3mf` for the case, `GripV_parts*.3mf` for everything else. Print one bottom and one top: the other case plates are the same part in another look.

| Qty | Part | File | Notes |
| ---: | --- | --- | --- |
| 1 | Case bottom | `case_standard/case_bottom_standard.stl`, or `case_hollow/case_bottom_hollow.stl` | |
| 1 | Case top | `case_standard/case_top_standard_<dpad>_<cap>.stl`, or `case_hollow/case_top_hollow_<dpad>_<cap>.stl` | the name says which D-pad and capacitive part it takes; `_grid` tops have a perforated top layer instead of a solid one |
| 1 | Middle plate | `case_hollow/case_middle_plate.stl` | hollow case only: it holds the board and locks the top and bottom together |
| – | Reinforcers | `case_standard/reinforcers.stl` | standard case only; not a part: a slicer modifier on the case bottom and top (100% infill, concentric sparse and internal solid infill) that adds material around the screw holes. The case project has it set up. |
| 9 | Button shaft (ABXY, Home, Select) | `parts/buttons/default/button_D.stl` | every button uses this shaft |
| 4 | D-pad shaft | `parts/buttons/default/button_D.stl` | D-pad buttons only |
| 1 each | Face button caps | `parts/buttons/default/cap_default/` `triangle_D_CD.stl`, `circle_D_CD.stl`, `cross_D_CD.stl`, `square_D_CD.stl` | |
| 4 | D-pad cap | `parts/buttons/default/cap_default/dpad_D_CD.stl` | D-pad buttons only |
| 4 | Select cap | `parts/buttons/default/cap_default/select_D_CD.stl` | |
| 1 | Home cap | `parts/buttons/default/cap_default/home_D_CD.stl` | |
| 1 | Capacitive part | `parts/capacitive/capacitive_knob.stl` or `capacitive_plate.stl` | the one the case top names |
| 1 each | Triggers L2, R2, back paddles L4, R4 | `parts/triggers/default/press_default/` | |
| 1 each | Bumpers L1, R1 | `parts/bumpers/press_default/stem_default/` `L1_PD_SD.stl`, `R1_PD_SD.stl` | hollow case: `press_loose/stem_default/` `L1_PL_SD.stl`, `R1_PL_SD.stl`; stock bumpers: `parts/bumpers/` `L1_stock.stl`, `R1_stock.stl` |
| 2 | Stick | `parts/sticks/<top>/<curvature>/<texture>/` | any two; the number is the tilt range in degrees |
| 1 each | Rocker D-pad | `parts/dpad_stick/` | `dpad_stick` tops only |
| 1 each | Scroll wheel, core, holder | `parts/scrollwheel/` | |
| 1 | Battery cover | `parts/battery_cover/battery_cover.stl` | |
| 1 | Cable holder | `parts/cable_holder/cable_holder.stl` | |
| 2 | Pin | `parts/pins/pin.stl` | standard case only |
| 4 | Nut lock | `parts/pins/nut_lock.stl` | standard case only; keeps a nut in its slot in the case top |

**Not printed:** four screws and nuts for the standard case, none for the hollow one: see the [bill of materials](../docs/bom.md).

## Print list: GripX

Paths start in `GripX/`, or in the top folder of a release zip, at `default` tolerance. Projects: `GripX_case*.3mf` for the case, `GripX_parts*.3mf` for everything else. Their plates hold alternatives, see [what to pick](../docs/print-guide-gripx-gripd.md#which-plates-to-print).

| Qty | Part | File | Notes |
| ---: | --- | --- | --- |
| 1 | Case bottom | `case/case_bottom.stl` | |
| 1 | Case top | `case/circle_holes/` or `hexagonal_holes/`, `case_top_<dpad>_<cap>_<holes>.stl` | the name says which D-pad and capacitive part it takes |
| – | Reinforcers | `reinforcers.stl` from the same folder as the bottom or top | not a part: a slicer modifier on the case bottom and top that adds material around the screw holes. The case project has it set up. |
| 9 | Button shaft (ABXY, Home, Select) | `parts/buttons/default/button_D.stl` | |
| 4 | D-pad shaft | `parts/buttons/default/button_D.stl` | D-pad buttons only |
| 1 each | Face button caps | `parts/buttons/default/cap_default/` `triangle_D_CD.stl`, `circle_D_CD.stl`, `cross_D_CD.stl`, `square_D_CD.stl` | |
| 4 | D-pad cap | `parts/buttons/default/cap_default/dpad_D_CD.stl` | D-pad buttons only |
| 4 | Select cap | `parts/buttons/default/cap_default/select_D_CD.stl` | |
| 1 | Home cap | `parts/buttons/default/cap_default/home_D_CD.stl` | |
| 1 | Capacitive part | `parts/capacitive/capacitive_knob.stl` or `capacitive_plate.stl` | the one the case top names |
| 1 each | Triggers L2, R2, back paddles L4, R4 | `triggers/default/press_default/` | |
| 1 each | Bumpers L1, R1 | `bumpers/` | one fit only |
| 1 | Left stick | one file from `parts/sticks/StickL/` | left and right holes differ |
| 1 | Right stick | one file from `parts/sticks/StickR/` or `StickR/normal/` | |
| 1 each | Rocker D-pad | `parts/dpad_stick/` | `dpad_stick` tops only |
| 1 each | Scroll wheel, core, holder | `parts/scrollwheel/` | |
| 1 | Battery cover | `parts/battery_cover/battery_cover.stl` | |
| 1 | Cable holder | `parts/cable_holder/cable_holder.stl` | |
| 2 | Pin | `parts/pins/pin.stl` | |
| 4 | Nut lock | `parts/pins/nut_lock.stl` | keeps a nut in its slot in the case top |

**Not printed:** four screws and nuts: see the [bill of materials](../docs/bom.md).

## Print list: GripD

Paths start in `GripD/`, or in the top folder of a release zip, at `default` tolerance. Projects: `GripD_case*.3mf` for the case, `GripD_parts*.3mf` for everything else. Their plates hold alternatives, see [what to pick](../docs/print-guide-gripx-gripd.md#which-plates-to-print).

| Qty | Part | File | Notes |
| ---: | --- | --- | --- |
| 1 | Case bottom | `case/case_bottom.stl` | |
| 1 | Case top | `case/circle_holes/` or `hexagonal_holes/`, `case_top_<dpad>_<cap>_<holes>.stl` | the name says which D-pad and capacitive part it takes |
| – | Reinforcers | `reinforcers.stl` from the same folder as the bottom or top | not a part: a slicer modifier on the case bottom and top that adds material around the screw holes. The case project has it set up. |
| 9 | Button shaft (ABXY, Home, Select) | `parts/buttons/default/button_D.stl` | |
| 4 | D-pad shaft | `parts/buttons/default/button_D.stl` | D-pad buttons only |
| 1 each | Face button caps | `parts/buttons/default/cap_default/` `triangle_D_CD.stl`, `circle_D_CD.stl`, `cross_D_CD.stl`, `square_D_CD.stl` | |
| 4 | D-pad cap | `parts/buttons/default/cap_default/dpad_D_CD.stl` | D-pad buttons only |
| 4 | Select cap | `parts/buttons/default/cap_default/select_D_CD.stl` | |
| 1 | Home cap | `parts/buttons/default/cap_default/home_D_CD.stl` | |
| 1 | Capacitive part | `parts/capacitive/capacitive_knob.stl` or `capacitive_plate.stl` | the one the case top names |
| 1 each | Triggers L2, R2 | `triggers/default/press_default/` | |
| 1 each | Back paddles L4, R4 | `triggers/default/press_default/short/` or `long/` | short or long, your choice |
| 1 each | Bumpers L1, R1 | `bumpers/` | one fit only |
| 1 | Left stick | one file from `parts/sticks/StickL/` | left and right holes differ |
| 1 | Right stick | one file from `parts/sticks/StickR/` or `StickR/normal/` | |
| 1 each | Rocker D-pad | `parts/dpad_stick/` | `dpad_stick` tops only |
| 1 each | Scroll wheel, core, holder | `parts/scrollwheel/` | |
| 1 | Battery cover | `parts/battery_cover/battery_cover.stl` | |
| 1 | Cable holder | `parts/cable_holder/cable_holder.stl` | |
| 2 | Pin | `parts/pins/pin.stl` | |
| 4 | Nut lock | `parts/pins/nut_lock.stl` | keeps a nut in its slot in the case top |

**Not printed:** four screws and nuts: see the [bill of materials](../docs/bom.md).

## Release zips

One zip per variant, built by [tools/release](../tools/release/README.md) from the choice words in [variants/](../variants/README.md) and `<controller>/release.json`. A file goes into a zip when every choice word in its path is one of that zip's; files with no choice word go into every zip. Zips hold every tolerance. Projects come from `build/3mf_builds/` (not in git).

Run `python tools/release/build_release.py --check` to list file problems.
