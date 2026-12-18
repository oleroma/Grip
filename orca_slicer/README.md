# Printed parts

<!-- tools/release/build_release.py copies the "## Print list" section below whose heading names the controller (GripV, GripX) into the PRINT_LIST.md of each of its zips. -->

Every printable part, exported from `blender/Grip.blend` as `.stl`, plus OrcaSlicer projects (`.3mf`). Easiest start: a [release zip](https://github.com/oleroma/Grip/releases), which holds one version with its files and projects.

> **Files that look empty?** They are Git LFS pointers. See [LFS](../readme.md#lfs-and-file-download).

- [Tolerances](#tolerances)
- [Print list: GripV](#print-list-gripv)
- [Print list: GripX](#print-list-gripx)
- [Known gaps](#known-gaps)
- [Release zips](#release-zips)

## Tolerances

Parts that fit into each other come in `tight`, `default` and `loose`. Tuned on a Bambu Lab A1, 0.4 mm nozzle, 0.16 mm layers: start with `default`.

| Folder | Setting | Parts |
| --- | --- | --- |
| `tight/`, `default/`, `loose/` | `tolerance` | button shafts, triggers |
| `cap_tight/`, `cap_default/`, `cap_loose/` | `cap tolerance` | caps |
| `press_tight/`, `press_default/`, `press_loose/` | `press tolerance` | triggers, GripV bumpers |

File names carry the same letters: `L2_D_PD.stl` is tolerance `default`, press `default`; `cross_D_CD.stl` is shaft `default`, cap `default`.

The `_tol` and `_tol_grid` OrcaSlicer projects put all fits of a part on one plate, to test them in one print.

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
| a trigger or bumper has free play before the click | the part from `press_tight/` |
| a trigger or bumper clicks on its own | the part from `press_loose/` |

Caps belong to their shaft: when you change the shaft folder, reprint its caps from the new folder.

## Print list: GripV

Paths start in `GripV/`, or in the top folder of a release zip, at `default` tolerance. Projects: `GripV_case_standard.3mf`, `GripV_parts.3mf`.

| Qty | Part | File | Notes |
| ---: | --- | --- | --- |
| 1 | Case bottom | `case_standard/case_bottom_standard.stl` | |
| 1 | Case top | `case_standard/case_top_standard_<dpad>_<cap>.stl` | the name says which D-pad and capacitive part it takes |
| or | Gyroid case | `case_standard/gyroid/case_bottom_gyroid.stl` and `case_top_gyroid_<dpad>_<cap>.stl` | instead of the plain case bottom and top: the same case with a gyroid pattern pressed into the surface. Plate `gyroid` in the case project. |
| – | Reinforcers | `case_standard/reinforcers_standard.stl` | not a part: a slicer modifier on the case bottom and top (100% infill, concentric sparse and internal solid infill) that adds material around the screw holes. The case project has it set up. |
| 9 | Button shaft (ABXY, Home, Select) | `parts/buttons/default/button_D.stl` | every button uses this shaft |
| 4 | D-pad shaft | `parts/buttons/default/button_D.stl` | D-pad buttons only |
| 1 each | Face button caps | `parts/buttons/default/cap_default/` `triangle_D_CD.stl`, `circle_D_CD.stl`, `cross_D_CD.stl`, `square_D_CD.stl` | |
| 4 | D-pad cap | `parts/buttons/default/cap_default/dpad_D_CD.stl` | D-pad buttons only |
| 4 | Select cap | `parts/buttons/default/cap_default/select_D_CD.stl` | |
| 1 | Home cap | `parts/buttons/default/cap_default/home_D_CD.stl` | |
| 1 | Capacitive part | `parts/capacitive/cap_knob.stl` or `cap_plate.stl` | the one the case top names |
| 1 each | Triggers L2, R2, back paddles L4, R4 | `parts/triggers/default/press_default/` | |
| 1 each | Bumpers L1, R1 | `parts/bumpers/press_default/L1_PD.stl`, `R1_PD.stl` | `_stock_bumpers` files in the stock bumpers zip |
| 2 | Stick | `parts/sticks/<top>/<curvature>/<texture>/` | any two; the number is the tilt range in degrees |
| 1 each | Rocker D-pad | `parts/dpad_stick/` | `dpad_stick` tops only |
| 1 each | Scroll wheel, core, holder | `parts/scrollwheel/` | |
| 1 | Battery cover | `parts/battery_cover/battery_cover.stl` | |
| 1 | Cable holder | `parts/cable_holder/cable_holder.stl` | |
| 2 | Pin | `parts/pins/pin.stl` | |

**Not printed:** see the [bill of materials](../docs/bom.md).

## Print list: GripX

Paths start in `GripX/`, or in the top folder of a release zip, at `default` tolerance. `<style>` is `xbox_style` or `dualsense_style`, `<s>` is `xbox` or `dualsense`. Projects: `<style>/GripX_<style>_case.3mf`, `<style>/GripX_<style>_bumpers.3mf`, `GripX_parts.3mf`.

| Qty | Part | File | Notes |
| ---: | --- | --- | --- |
| 1 | Case bottom | `<style>/case/case_bottom_<s>.stl` | |
| 1 | Case top | `<style>/case/circle_holes/` or `hexagonal_holes/`, `case_top_<s>_<dpad>_<cap>_<holes>.stl` | the name says which D-pad and capacitive part it takes |
| or | Gyroid case | `<style>/case/gyroid/case_bottom_<s>_gyroid.stl` and `gyroid/<holes>/case_top_<s>_gyroid_<dpad>_<cap>_<holes>.stl` | instead of the plain case bottom and top: the same case with a gyroid pattern pressed into the surface. Plates `gyroid/circle_holes` and `gyroid/hexagonal_holes` in the case project. |
| – | Reinforcers | `reinforcers_<s>.stl` from the same folder as the top | not a part: a slicer modifier on the case top that adds material around the screw holes. The case project has it set up. |
| 9 | Button shaft (ABXY, Home, Select) | `parts/buttons/default/button_D.stl` | |
| 4 | D-pad shaft | `parts/buttons/default/button_D.stl` | D-pad buttons only |
| 1 each | Face button caps | `parts/buttons/default/cap_default/` `triangle_D_CD.stl`, `circle_D_CD.stl`, `cross_D_CD.stl`, `square_D_CD.stl` | |
| 4 | D-pad cap | `parts/buttons/default/cap_default/dpad_D_CD.stl` | D-pad buttons only |
| 4 | Select cap | `parts/buttons/default/cap_default/select_D_CD.stl` | |
| 1 | Home cap | `parts/buttons/default/cap_default/home_D_CD.stl` | |
| 1 | Capacitive part | `parts/capacitive/cap_knob.stl` or `cap_plate.stl` | the one the case top names |
| 1 each | Triggers L2, R2, back paddles L4, R4 | `<style>/triggers/long/` or `short/`, then `default/press_default/` | |
| 1 each | Bumpers L1, R1 | `<style>/bumpers/` | one fit only |
| 1 | Left stick | one file from `parts/sticks/StickL/` | left and right holes differ |
| 1 | Right stick | one file from `parts/sticks/StickR/` or `StickR/normal/` | |
| 1 each | Rocker D-pad | `parts/dpad_stick/` | `dpad_stick` tops only |
| 1 each | Scroll wheel, core, holder | `parts/scrollwheel/` | |
| 1 | Battery cover | `parts/battery_cover/battery_cover.stl` | |
| 1 | Cable holder | `parts/cable_holder/cable_holder.stl` | |
| 2 | Pin | `parts/pins/pin.stl` | |

**Not printed:** see the [bill of materials](../docs/bom.md).

## Known gaps

- **GripX caps:** the three `cap_*` folders hold the same files for now.

Run `python tools/release/build_release.py --check` to list file problems.

## Release zips

One zip per variant, built by [tools/release](../tools/release/README.md) from the choice words in [variants/](../variants/README.md) and `<controller>/release.json`. A file goes into a zip when every choice word in its path is one of that zip's; files with no choice word go into every zip. Only `default` tolerance files. Projects come from `build/3mf_builds/` (not in git).
