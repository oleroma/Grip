# 7. Known issues

Everything found while documenting the file that is wrong, fragile, misleading or unused. Rows marked **Fixed** have been corrected since; the rest is unchanged. The numbers are for reference in issues and pull requests.

## A. Exports

| Done | # | Issue | Effect | Suggested fix | Resolution |
|---|---|---|---|---|---|
| [x] | A1 | The GripV view layer excludes the `case middle plate` collection. | "Case hollow" skips the middle plate. | Include the collection, or remove it from the preset until the plate is ready. | fixed, removed screw bools from middle plate for now  |
| [x] | A2 | **Fixed** in the preset (commit d0bf44d): the GripX "Parts" preset switched the capacitive part through `GripV abxy`. | The GripX `capacitive_knob.stl` in `orca_slicer/` was exported before the fix and is still the plate. | Re-run the GripX "Parts" preset. | updated stls |
| [ ] | A3 | In `GripX lever R1L1` the `tolerance set` is not connected, and `button press tol` is typed 0 on both style nodes. | The three GripX bumper `pres_*` folders are identical. | Connect the set to both style nodes with real values, or drop the sweep. |  |
| [ ] | A4 | GripX cap tolerance is the same value for tight, default and loose. | Three identical GripX `cap_*` folders. | Three values, or no sweep for GripX. |  |
| [ ] | A5 | GripX trigger `tolerance`: default = loose. | Two identical trigger folders. | Give loose its own value. |  |
| [ ] | A6 | The *Index Switch* that picks the mark letter is typed, not linked to a tolerance menu. | Every part prints `T` whatever its tolerance. | Drive it from the tolerance index, or use `type` = `parameter`. |  |
| [x] | A7 | **Fixed:** six part files used spaces (`battery cover.stl`, …) while the exporter writes underscores. Both variants now use the exporter's names. | — | — |  |
| [x] | A8 | Not exported by any preset: GripV `StickR`, GripX scroll wheel parts and `nut lock`, `reinforcers`, `case_middle_plate`. (GripV has written the scroll wheel to `parts/scrollwheel/` and `nut lock` to `parts/misc/` since commit d478402.) | Those STLs in the repo are older than the file. | Add them to a preset, or confirm they are not released. | L R sticks on GripV are identical so 1 stick is enough, skip nut lock |
| [x] | A9 | GripV "Case standard" turns on `hollow top` for `case_top`. | The released "standard" tops are shells. | Probably intended; say so in the print guide. | Standard case for GripV inculdes hollow top with screws and solid bottom |
| [ ] | A10 | The export root is an absolute Windows path (`D:\Grip\orca_slicer\…`). | Exports on other machines go to a wrong or missing folder. | Use a path relative to the `.blend` if the add-on supports it. |  |
| [x] | A11 | GripV bumper folders are `press_*`, GripX `pres_*`. | Two spellings. | Pick one. | grpx would have only 1 press tolerance |

## B. Fragile geometry

| Done | # | Issue | Effect | Suggested fix | Resolution |
|---|---|---|---|---|---|
| [ ] | B1 | The triggers are not closed meshes (a few non-manifold edges, more with `bevel subd` = 2). In Blender 5.2.0, GripX xbox R4 `shift z` = 4.62 made the whole case bottom empty; 5.2.2 did not reproduce it. | Slicer warnings; a nearby value can delete a case half. | Make the trigger generator output closed meshes (merge by distance before the boolean). |  |
| [ ] | B2 | `horizontal buttons` off is unstable: unrelated edits make the shafts and caps jump between two shapes. | The old button design cannot be trusted. | Only relevant if that design is revived. |  |
| [ ] | B3 | `fill type` = manual has no preset and an empty curve collection. | Choosing it destroys the case. | Remove the item or finish it. |  |
| [ ] | B4 | The lattice curves are shrinkwrapped to `basemesh GripV` only. | GripX lattice cases do not follow the GripX shape. | Curve sets per basemesh, or project onto the current basemesh in the nodes. |  |
| [ ] | B5 | `ribs` passes `ribs gripv top` to both its inputs; `ribs gripx` is unused. | GripX shells get ribs placed for GripV. | Connect `ribs gripx`. |  |
| [ ] | B6 | `custom shape gripX` (curved bumper outline for xbox style) is empty. | Curved bumpers fail on GripX xbox. | Add an outline curve. |  |
| [ ] | B7 | All fonts load from `C:\Windows\Fonts`. | On macOS and Linux all text marks are silently dropped. | Pack the fonts (File › External Data › Pack Resources). |  |
| [ ] | B8 | The `logo` modifiers on `select button` and `home button` report "Font not specified". | No effect, but they show as errors. | Delete them or set a font. |  |
| [ ] | B9 | The split height 40 is repeated as a constant in five groups, plus a 40 in `screw`. | Changing it in one place breaks shells, plate or screws. | One global value. |  |
| [ ] | B10 | GripV with `hollow` and `screws hollow` on: the case top jumps by about 2,000 mm³ between the saved screw values and any nearby value of `screw end slot offset` or screw height. The difference is a thin layer over most of the top, not at the screws. | The shell wall may shift slightly with unrelated edits; volume checks can mislead. | Probably the SDF voxel grid shifting with the screw bosses; fix the grid's origin or size. |  |

## C. Misleading values

| Done | # | Issue | What to know | Resolution |
|---|---|---|---|---|
| [x] | C1 | GripV bumper `stem radius` shows one value but is fed by a *Value* node with another; `tracking.json` records the unused one. | Edit the *Value* node. |  |
| [x] | C2 | GripX cover: frame "battery" is not connected; the live values are in "old cover". | Edits in "battery" do nothing. | we are using nodegroups copies to store different variations of our parameters |
| [x] | C3 | Disconnected alternatives in presets: GripV trigger frame "SNES" (whose `button rotation` = 90 looks like degrees in a radian field), *Value* nodes in frame "za3tarani", a sixth GripX StickL set, the unused `cable size` node, `Value.001` "button pressed height (old)" in GripX R4. | They look like settings but nothing reads them. |  we are using nodegroups copies to store different variations of our parameters |
| [ ] | C4 | Inputs with no effect: hollow `smooth sdf`; most indent and lattice preset inputs; `button height offset`; `capacitive plate stem tolerance`; stick `shaft X/Y correction`; dpad stick `cap height offset`, `ball support radius`, `inner hook tolerance`; bumper `bevel inner`, `bevel inner subdiv`, `curved button thickness`; cover `test parameter`; middle plate `hook to top`. | Placeholders or unfinished features; remove them or note it in tooltips. | |
| [x] | C5 | `home button` has `tolerance` and `cap tolerance` modifier inputs that lead nowhere; the `marks` input on every button and cap modifier is unused. | Changing them does nothing. |   we are using currently only 1 button to export because they are all the same in horizontal buttons mode  |
| [ ] | C6 | The `… fill controls` panels hold skeleton and hollow presets per fill type that nothing reads. | Edits there do nothing. |  |
| [x] | C7 | `PCB z tolerance` (on `middle supports`) and `extra thickness` (clip objects) read keys no constructor writes. | The board supports get no Z tolerance. | fixed and also changed "pcb below height" behavior |
| [x] | C8 | **Fixed** with the Grip tab (`extensions/grip_controls`): its variant sync, on by default, sets `variant` after opening and on every switch to the GripV or GripX scene. The scenes themselves still do not set `variant`, and the unregistered `Auto sync workspaces` text block and the `w2g` settings (add-on not in the repository) are still in the file. | Without the add-on enabled, the GripX scene can show GripV numbers after opening. See [Add-ons](05-add-ons.md#keeping-variant-in-step-with-the-scene). |  |
| [ ] | C9 | `subdivision level` is saved as `low ` with a trailing space. | Trips scripts that compare menu names. |  |
| [ ] | C10 | `pillars` and the pin holes are applied with `lattice` because the exclusion is `lattice AND False`. | Probably a temporary switch-off; decide which is wanted. |  |
| [ ] | C11 | The press and cap tolerance conversion nodes in `global parameters` are named the wrong way round. | Only confusing when reading the group. |  |
| [ ] | C12 | The `(rig)` part groups (`GripV R2 parameters (rig)`, …) hold copies of the manual constructors. Inputs no handle drives keep the values they had when the rig was built. | A change to such an input in the manual group only applies with `use rig` off. Change it in both groups. See [Case rig](08-case-rig.md#part-parameters-rig-groups-and-switches-in-the-selector). |  |

## D. Leftovers and naming

| Done | # | Item | Resolution |
|---|---|---|---|
| [ ] | D1 | 10 node groups that no modifier reaches: `Combine variants`, `parameters`, `Tool`, `Tool.001`, `vector vis`, `visualize vector at`, `delete half`, `mesh to curve to mesh`, `Smooth by Angle`, `tip`. Another 39 are reached only from objects that live in `source` (clips, `marmota case`, `spiral trigger`, tests). |  |
| [ ] | D2 | GripR1 is still fully wired. With `variant` = GripR1 the file evaluates, but L1/R1 and the ABXY, D-pad and Home caps come out empty, and the shafts are plain blocks. |  |
| [ ] | D3 | The old selection chain (`part and variant`, `main switch`, `bundle variant switching base`, `GripR1  parameters`) is dead code behind the unconnected `trigger cap`. `R2 tip`, `R4 tip` and the `R4` group's 16 unconnected marks inputs belong to the same era. |  |
| [ ] | D4 | `scrollwheel holder` has a Geometry Nodes modifier with no group. |  |
| [ ] | D5 | **Node group and input names: fixed** on 2026-10-15 with [`scripts/fix_names.py`](../../../scripts/fix_names.py) (30 node groups, 22 inputs and 62 group nodes, among them `wdith`, `heght`, `stiick`, `sheild`, `sbdiv`, `paramters`, `contols`, `neighboor`, `postion`, `voroni`, `holllow`, `coVer base`, `coer Y tolerance`, `circlularize`, `deault`, `swich`, `isntance` and the double and trailing spaces). Still to rename by hand, because they are stored by name or the script only lists them: the group `GripR1  parameters` (two spaces; `GripR1 parameters` exists, D3), collections (`Xbox syle middle plate supports`, `custom shape  gripV`, trailing spaces in `basemesh GripR1 `, `dongle case insert `, `ribs dpad stick `), the object `top case suppprts`, labels (`heigth`, `componetn`, `compontent`), modifiers (`select  buttons`, `top  bevel`), menu items (`low `, C9; `roker`, `roker ball`), and the bundle items and outputs `wdith`, `stick heght`, `stiick height`, `sheild…`, `bevel inner sbdiv`, `caps fit Z olerance` and `variant `. See [Fixing the names](#fixing-the-names-d5). |  |
| [ ] | D6 | Automatic `.001` names on real alternatives (`fill parameters.001`, `basic stick parameters.001`, `screw parameters.001`, …) say nothing about what they are for. |  |
| [ ] | D7 | `test` / `tests` and `Tool.001` are unused. |  |
| [ ] | D8 | `GripR1 controls` is not tracked by `tracking.json`. |  |
| [ ] | D9 | The battery compartment logic exists twice: `battery bool and cover` and `cover base`. |  |
| [ ] | D10 | `smooth sdf` is still an output of `indent outputs`, but the SDF smoothing step it drove was removed from `indent` (commit 03d873f). It does nothing. |  |
| [ ] | D11 | `tools/case_rig/build_case_rig.py` still builds the older rig layout (rig copies and switches inside the part groups); `split_rig_groups.py` has to run after it. |  |

## Fixing the names (D5)

This was done on 2026-10-15 (headless, with both add-ons enabled): the dry run, then the real run, whose second pass found nothing left, and a `tracking.json` diff with renames only and no value changes. The export comparison of steps 3 and 5 was not run. The steps stay here for the names still left.

`scripts/fix_names.py` runs inside Blender. With `DRY_RUN = True`, the default, it changes nothing: it prints what it would rename, where each name is used, which export preset entries it would rewrite, and what it skips and why. A rename is skipped when the new name is already taken, or when the old name is also stored somewhere the script cannot update safely (a driver expression, another add-on's setting, presets while `combi_export` is disabled). Links, modifier values and defaults survive because a renamed input keeps its identifier; `tracking.json` follows on the next save. In the current file the dry run should skip `GripR1  parameters` (two spaces, dead code, D3), because `GripR1 parameters`, the GripR1 variant parameter group, exists too.

1. Save a copy of `Grip.blend` in the same folder (File › Save Copy) and open it, with `combi_export` and `blender_tracking` enabled. Saved there, the copy writes the same `blender/tracking.json`.
2. Open the script in the Text Editor and run it. Read the dry run. Names that code still spells can wait in `KEEP` at the top of the script.
3. Export the presets you want to check into a scratch folder.
4. Set `DRY_RUN = False` and run again. The report ends with a second pass, which should find nothing left to rename.
5. Export the same presets into a second folder and compare the two. The STLs should be byte-identical; the script's docstring has a one-line check for Blender's Python Console.
6. Remove the script's text block, then save. The `tracking.json` diff should only rename keys and change the link lines that show a renamed name, with no value changes. `tools/tracking_diff` helps here: it pairs renamed panels, preset groups, nodes, inputs and node groups as "probably renamed", so its report should list renames and changed link lines only.
7. Replace `Grip.blend` with the copy, re-export the preset JSON copies and update the docs and code that spell the old names. The JSON copies in the repository name none of the renamed names, so re-exporting them probably changes nothing.

Menu items are stored by name in preset values and in `tracking.json`, and bundle items are matched by name between *Combine Bundle* and *Separate Bundle* nodes, so both stay a manual job: rename them on every side at once.
