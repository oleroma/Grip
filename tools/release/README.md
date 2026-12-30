# Release builder

Packs the printed parts into one zip per variant, and checks that the zips can be built.

A controller is released when its folder in `orca_slicer/` has a `release.json`. The variants themselves come from [`variants/<controller>.json`](../variants/README.md), shared with the render script: its groups of words are the choices (the overrides under each word are for Blender and not read here):

```json
"variants": {
  "body": {"standard": {...}, "hollow": {...}},
  "dpad": {"": {...}, "dpad_stick": {...}},
  "cap":  {"cap_plate": {...}, "cap_knob": {...}}
}
```

`release.json` holds only the release's own rules (`skip`, `only`, `drop`, `belongs`, below):

```json
{
  "only": {
    "stick_*": ["stick_circle_convex_icosahedron_18_deg.stl"]
  }
}
```

Every combination of one word per group is one zip: 2 × 2 × 2 = 8, named `GripV-hollow-cap_knob`, `GripV-hollow-dpad_stick-cap_knob` and so on. `""` is the plain choice: the variant without a D-pad stick, which adds nothing to the name. The group names (`body`, `dpad`, `cap`) are only labels; add, rename or remove groups and words in the variants file as the variants change.

Nothing else is read: no combi_export presets and nothing inside the OrcaSlicer projects, only the names of the files on disk.

## Which files go into a zip

The files are picked by their names. Every file in a subfolder of the controller folder (`orca_slicer/GripV/case_hollow/`, `parts/` ...) is looked at; files right in the controller folder are not packed.

The OrcaSlicer projects (`.3mf`) come from `build/3mf_builds/` instead, which is gitignored: every `.3mf` there, in any subfolder, whose name starts with the controller name and `_` (`GripV_parts_cap_knob.3mf`). They are picked by the same rules below. `.3mf` files in the controller folder are never packed.

1. **Choice words.** A file goes into a zip when every choice word in its path, folders included, is one of that zip's words. A file with no choice word goes into every zip. Words count as whole name pieces, split by `/ _ - .`, so `case_top_hollow_dpad_stick_cap_knob.stl` has `hollow`, `dpad_stick` and `cap_knob`, and `parts/dpad_stick/rocker.stl` has `dpad_stick`.
2. **Every tolerance.** Tolerance folders (`default/`, `tight/`, `loose/`, or a word and a tolerance like `cap_default/`, `press_loose/`) are all packed, so the tolerance grid projects (`<controller>_..._tol_grid.3mf`, built into `build/3mf_builds/` like the other projects) can be re-sliced. Grids go into the zip's `tolerance_grids/` folder. A grid with no choice word (`GripX_buttons_tol_grid.3mf`) goes into every zip; one with a choice word in its name only into that word's zips.
3. **Plain choice (`""`).** A file with no word of a group that has `""` is still shared, unless the same name with one of the group's words added is another file. Then it is that file's plain version and goes only into the plain zips: `case_top_hollow_cap_knob.stl` is the plain version of `case_top_hollow_dpad_stick_cap_knob.stl`, and `GripV_parts_cap_knob.3mf` of `GripV_parts_dpad_stick_cap_knob.3mf`.
4. **`only`.** Of the files whose name matches a pattern under `only` (`stick_*`), just the listed ones are taken, wherever they are. Use it where many versions of a part are exported and the zips should carry the chosen ones, like the sticks. It is needed because a file with no choice word goes into every zip, so the other versions have to be left out by name.

5. **`drop`.** `"drop": {"dpad_stick": ["dpad_*"]}` leaves the files whose name matches a pattern out of every zip with that word, unless the file carries the word itself. So the D-pad stick zips get no D-pad button caps (`dpad_D_CD.stl`), but keep `dpad_stick_cap.stl`. Use it for shared parts that one choice replaces.

6. **`belongs`.** `"belongs": {"stock_bumpers": ["l1_stock.stl"]}` puts the files whose name matches a pattern only into the zips with that word. Use it for a file that belongs to one choice but has no choice word in its name.

7. **`skip`.** Not a file rule: `"skip": [["hollow", "stock_bumpers"], ["stock_bumpers", "dpad_stick"]]` leaves out every zip that has all words of one entry, so GripV builds no hollow zip with stock bumpers and no stock bumpers zip with the D-pad stick.

So the one rule when exporting is: **put a choice word in the name of a file or folder that belongs to that choice only, and leave choice words out of everything all variants need.**

Examples for `GripV-hollow-dpad_stick-cap_knob`:

| File | Words | In the zip |
| --- | --- | --- |
| `case_hollow/case_middle_plate.stl` | hollow | yes |
| `case_hollow/case_top_hollow_dpad_stick_cap_knob.stl` | hollow, dpad_stick, cap_knob | yes |
| `case_hollow/case_top_hollow_cap_knob.stl` | hollow, cap_knob, plain version of a dpad_stick file | no |
| `case_standard/case_bottom_standard.stl` | standard | no |
| `parts/buttons/default/button_D.stl` | none | yes |
| `parts/buttons/loose/button_L.stl` | none | no, not `default` |
| `build/3mf_builds/GripV_parts_hollow_dpad_stick_cap_knob.3mf` | hollow, dpad_stick, cap_knob | yes |
| `build/3mf_builds/GripV_parts_dpad_stick_cap_knob.3mf` | dpad_stick, cap_knob | no, left out by `drop` |

## Use

You need Python 3.8 or newer, with no extra packages. Blender's own Python works too.

```
python tools/release/build_release.py --check
python tools/release/build_release.py --list
python tools/release/build_release.py
python tools/release/build_release.py --release GripV-hollow-dpad_stick-cap_knob --tag v0.1
python tools/release/build_release.py --print-list GripV-hollow-dpad_stick-cap_knob
```

| Option | What it does |
| --- | --- |
| `--check` | Check the releases without building (see below). Works on Git LFS pointer files too. |
| `--list` | List the releases and how many files each has. |
| `--release ID` | Build only this release. Can be repeated. |
| `--tag TEXT` | Add a tag to the folder and zip names, for example `GripV-hollow-dpad_stick-cap_knob-v0.1.zip`. |
| `--out DIR` | Write somewhere else than `build/release/` (each controller still gets its own folder in it). |
| `--no-zip` | Build the folders only. |
| `--print-list ID` | Print one release's `PRINT_LIST.md` and stop. |
| `--repo DIR` | Use another repository folder. |
| `--allow-pointers` | Build even from Git LFS pointer files. Only for trying the script: the zips then hold no models. |

The exit code is 0 when all is well and 1 on an error.

## Versions and publishing

Each controller is versioned and published on its own, as a GitHub release with the tag `gripv-v0.2.0`, `gripx-v0.1.0` and so on.

```
python tools/release/build_release.py                            build every controller as its next patch version
python tools/release/build_release.py --publish                  publish all of those as pre-releases
python tools/release/build_release.py GripV                      build only GripV, next patch version
python tools/release/build_release.py GripV minor                build them as the next minor version
python tools/release/build_release.py GripV GripX GripD 0.2.0    build those three, as 0.2.0
python tools/release/build_release.py --publish GripV minor      upload the built zips as pre-release gripv-v0.2.0
python tools/release/build_release.py --publish --regular GripV GripX patch  both, as regular releases
python tools/release/build_release.py GripV current              build GripV again as its last published version
python tools/release/build_release.py --publish --replace GripV  put those zips into that published pre-release
```

- The version is a number (`0.2.0`) or a step from the controller's last published version: `patch` (0.1.0 to 0.1.1), `minor` (0.1.1 to 0.2.0), `major` (0.2.0 to 1.0.0) or `current` (0.1.0 stays 0.1.0; also 0.1.0 when nothing is published yet). The last version is read from the tags on GitHub, so there is nothing to keep up to date. A controller's first version is 0.1.0. Without a version it is `patch`, and without names it is every controller, for building and publishing alike. If the tags on GitHub can't be read, a build goes on without a version (`--tag TEXT` also builds without one).
- Building with a version puts it in the zip names: `GripV-hollow-cap_knob-v0.2.0.zip`.
- `--publish` builds nothing: it uploads the zips already in `build/release/GripV/` (and so on) for that version, with a `gripv-v0.2.0-SHA256SUMS.txt` and a description: a picture, a table of which zip holds which choices (each name downloads its zip), what else you need (Alpakka electronics, screws, filament), the guides, a beta note on pre-releases and the licence. `--publish --replace` rewrites that description too. It stops if any zip is missing or doesn't hold the STLs and 3MFs that are on the disk now, if a 3MF holds older STLs, if the tag is already published, or if the current commit is not on GitHub yet.
- Releases are published as pre-releases: they get a label and never show as "Latest". `--regular` publishes a regular release instead. The tick can be changed later on GitHub.
- `--replace` updates a published pre-release instead of making a new one, for example to add a variant without a new version. Its version defaults to `current`, the last published one. Zips of the same name are overwritten, zips that are no longer built (and so not in `build/release/`) are removed, and the tag stays on the commit it was made from. It refuses regular releases, since people may have downloaded them.
- After publishing a new version, update that controller's download button link in `readme.md`: it opens the release page by its tag. Don't link to a release search (`releases?q=`): GitHub drops tables from the results, so the pictures show at full width.
- Publishing needs the [gh](https://cli.github.com) tool, signed in once with `gh auth login`.

### In CI

The release zips and the release are the last two steps of a CI build, see [Steps in CI](#steps-in-ci). The release step runs only on `main`, and only when Olex asks for a release:

```
bash .agents/agent-build ci main -- --steps zips --from 37                    the zips of build 37, into its draft
bash .agents/agent-build ci main -- --steps release --from 37                 publish those zips
bash .agents/agent-build ci main -- --steps zips,release --from 37            both in one go
bash .agents/agent-build ci main -- --steps zips --from 37 --version 0.2.0    zips for a new version (or patch, minor, major)
```

`release_zips.py` does both:

- The zips step compares every zip with the published one of the same name, and makes only those where something changed. For a new version it makes every zip.
- It compares the hashes of the files. They are on the release page, in `gripv-v0.1.0-file-hashes.txt` and so on: one line per file of every zip, and one for the zip itself. A page without that file, or a zip that was replaced without it, is compared by downloading the zip. Then shapes count, because two exports of the same part can differ in their last digits.
- The hash of an STL is its SHA-256. That of a 3MF is one of what is inside it, and that of `PRINT_LIST.md` leaves out the line with the commit, so `sha256sum -c` doesn't work for those two.
- The zips go into the draft of the build, next to its `grip-parts` zip, with the list `zips.json`. The run's page on GitHub shows the list as a table: which zips are added, replaced or removed, and why. Pipe shows it too, from `build-changes.json` in the draft. Nothing on the release pages changes, and the draft stays a draft. Never publish the draft itself.
- The release step publishes exactly the zips on that list. The other zips stay on their release page. It stops when the page changed after the list was made.
- It takes only a build made from the `Grip.blend` that is checked out.
- A build of only some parts can be released too, but not in one go: stop after the zips, look at the list, then start the release step on that build. A part you forgot to name is still the old one.

A build looks like this:

```
build/release/
  GripV/                                one folder per controller, released on its own
    GripV-hollow-dpad_stick-cap_knob-v0.1.0/
      PRINT_LIST.md
      LICENSE
      GripV_case_hollow_dpad_stick_cap_knob.3mf
      GripV_parts_hollow_dpad_stick_cap_knob.3mf
      case_hollow/case_bottom_hollow.stl ...
      parts/buttons/default/button_D.stl
      parts/buttons/default/cap_default/circle_D_CD.stl ...
      parts/bumpers/press_default/stem_default/L1_PD_SD.stl ...
    GripV-hollow-dpad_stick-cap_knob-v0.1.0.zip
    ...
    SHA256SUMS.txt
  GripX/
    ...
```

Files keep the folders they are in below the controller folder, tolerance folders included, so a zip has the same structure as `orca_slicer/GripV/`. The OrcaSlicer projects (`.3mf`) are the exception: they go to the top folder of the zip.

As `build/3mf_builds/` is not in git, the projects for a release have to be built on the PC that builds the zips.

`PRINT_LIST.md` names the choices of the zip, lists its files by folder, and copies the first `## Print list` section of `orca_slicer/README.md` whose heading names the controller, with links that work outside the repository. It also has the guides, the license and the credits.

Each zip has one top folder with the release name, and its files are stored in a fixed order with a fixed date, so the same files always give the same zip. A new build replaces the folder and zip of an earlier build with the same name; a folder without `PRINT_LIST.md` was not made by this script and is never removed.

## Rebuild after a change in Grip.blend

`pipeline.py` does the whole chain after a change in Grip.blend (save it first):

```
python tools/release/pipeline.py build                                               everything
python tools/release/pipeline.py build case                                          only the parts with "case" in their name, and what they change
python tools/release/pipeline.py build --steps stls,3mfs GripV/hollow_indent         the same for some GripV STLs, without zips
python tools/release/pipeline.py build --steps 3mfs,zips                             only 3MFs and zips
```

It has the same words as a build in CI ([Steps in CI](#steps-in-ci)). Only `release`, `--from` and `--version` are for CI alone. `build_words.py` checks the words before anything else, and stops with one sentence when they don't go together. `agent-build pc <branch> -- <words>` and Pipe start it with the same words.

A word matches any part of an object's name (or File Name), case ignored: `stick` picks StickL, StickR, stick and dpad stick cap. A word starting with `=` must be the whole name: `=stick` picks only the D-pad stick part `stick`, not StickL or `dpad stick cap`. `capacitive` picks the capacitive part and `cap` the button caps with it. A word that is in no part's name picks single STLs by their file or folder name: `cap_plate` picks every case top with a cap plate, and `capacitive_plate` only the plate. Every run prints the parts its words picked, per preset.

- `stls` opens Grip.blend in headless Blender, not saved, and exports the Combi Export parts the words pick, or every part with no words. It stops when a part wasn't exported (it came out empty, or its file is locked), and names it.
- `3mfs` rebuilds the ticked Orca 3MF projects whose STLs (compared by file content) or settings in the Orca tab changed since their last rebuild, into `build/3mf_builds/<scene>/<project>.3mf` (replacing the last one, no numbered copies). What each project was built from is kept in `stl_hashes.json` there, so the first run rebuilds every ticked project.
- `zips` packs the release zips. It never publishes.

When Grip.blend is saved with "case bake" ticked in the global parameters, the build unticks it for the export (the file is not changed), so the live case is exported, never an old bake. The render case bakes aren't made again by a build: run `tools/render/grip_render.py -bake <variants>` for those whose case changed.

Blender is found like the render script does it (`BLENDER`, then `blender` on PATH, then the newest install). Combi Export and Orca 3MF must be enabled in that Blender.

## The pipeline's build

A PC build (`.agents/agent-build`, or New run in Pipe) runs `pipeline.py build`: every controller's STLs, OrcaSlicer projects and release zips, with a progress bar for each in Pipe.

- It works right in the repo, on what is checked out: `Grip.blend` is read and never saved. A full build starts only when no tracked file has changes, so commit and push first; a build with words also runs with uncommitted changes.
- The zips are in `build/release/<controller>/`, named `...-dev.zip`, and the projects in `build/3mf_builds/`. Each build replaces its last ones; zips with a version stay. A PC build puts nothing on GitHub: no tag and no pre-release.
- The STLs are exported into `orca_slicer/`, where git shows the ones that came out different as changes. The build doesn't commit them.
- The build has three steps: `stls`, `3mfs` and `zips`. `agent-build pc <branch> -- --steps stls` (or Pipe's build form) runs only that one, so you can check the STLs before the 3MFs are built. A step stops when an earlier one is out of date, stopped half way, or misses files it made.
- An STL you replaced by hand is used as it is, with a note, and only the projects it is in are built again. Running the `stls` step on its own exports over it, and so does any build after a change in `Grip.blend`.
- An export that stops half way leaves old and new STLs in `orca_slicer/`. The build says so, and the next `stls` step exports what wasn't finished.
- What each step made, and from what, is kept in `build/lists/` and `build/pipeline.json`.
- It prints which version of our add-ons Blender loaded, and stops when one is behind its branch on GitHub.
- When `Grip.blend`, the other files in `blender/`, `rebuild.py`, the projects in `orca_slicer/` and the two add-ons are the same as at the last build, only the zips are made again.
- `python tools/release/pipeline.py build case` exports only the parts with "case" in the name, and builds only the 3MFs whose STLs or settings changed. As in CI, the words pick what the first step makes: `build --steps 3mfs,zips GripV_case_hollow` builds only those 3MFs, and `build --steps zips GripV-hollow` packs only those zips. The `-dev` zips are always packed again, not compared.
- Blender's threads and its RAM limits are set in Pipe, on Grip's Build settings page. Blender runs with your own add-ons, so Combi Export and Orca 3MF must be enabled.

## Steps in CI

While the PC is off, `agent-build` builds in GitHub CI instead (`.github/workflows/fallback.yml`), with Blender for Linux and the add-ons in `extensions/`. The CI machine is gone after the build, so what it made goes into a draft release named `build/<n>`: one `grip-parts` zip with every STL and 3MF, in the folders a PC build puts them in, only without `build/`. Only Olex sees drafts, and they have no git tag. Leave them as drafts: publishing one would make the tag. Next to the zip, `file-hashes.txt` has one line per STL and 3MF, to see which files differ from another build's.

Every CI build is shared by many machines (`split_build.py`): 20 export the STLs, then 10 build the 3MFs, and one packs everything. A build of only some of it runs the same way, without the machines it has no work for.

- Each machine works out by itself which files are its own, all in the same way. It goes by how long each file took in the last build: the slowest first, each to the machine with the least to do so far. The draft holds those times in `times.json`. A new file gets a guess from its size.
- The STLs of a light preset stay together. A heavy one, such as the GripV cases, is taken apart into single files. Nothing has to be set up for a new part or preset.
- The last machine checks that every file is there.
- When a machine fails, "Re-run failed jobs" on GitHub makes only what is missing.

A build has four steps, always in this order: `stls`, `3mfs`, `zips`, `release`. You choose where it starts and where it stops, with words after `--`:

```
bash .agents/agent-build ci my-branch -- --steps stls,3mfs,zips --from 37 cap_plate =L1
```

Without words it makes every STL and 3MF. On GitHub the words are the input `args` of `fallback.yml`.

| Word | What it does |
| --- | --- |
| `--steps stls,3mfs` | The steps to do, without gaps. What the steps before them make comes from an earlier build. |
| `--from 37` | The number of the earlier build. Without it, it's the newest one the branch has the commit of. `--steps release` needs it: the build whose zips it publishes. |
| `--version patch` | Of the zips: `current`, or for a new version `patch`, `minor`, `major` or a number. |
| Anything else | Names that pick what the first step makes; without them it makes everything. Each later step makes only what that changes. |

Pipe draws its build form from `.agents/build-form.json`, and its lists of names from `build-names.json` in the newest draft that has it.

What the names pick depends on the first step:

| First step | Words | Example |
| --- | --- | --- |
| `stls` | Parts or STLs, as in [a build on the PC](#rebuild-after-a-change-in-gripblend) | `cap_plate =L1` |
| `3mfs` | Names of 3MFs | `GripV_case_hollow` for all GripV hollow case projects |
| `zips` | Names of zips | `GripV-hollow` |

`=GripV_case_hollow_cap_knob` picks exactly that 3MF or zip, and `GripV/` all of GripV's.

A word for STLs applies to every controller. To pick less:

| Word | What it picks |
| --- | --- |
| `L1` | L1 of every controller |
| `GripV/L1`, `GripV/=L1` | The same, only of GripV |
| `GripD/triggers/long/default/press_default/L2_D_PD.stl` | Exactly this STL |
| `GripV/parts/buttons/` | Every STL in this folder |

Paths start below `orca_slicer/`, and may have a `=` before them. Words are separated by spaces and can be mixed. The build stops when one of them picks nothing, and names it.

For example, `--steps stls,3mfs,zips cap_plate` exports the case tops with a cap plate, builds the 3MFs they are in, and makes the zips that hold any of those.

One machine gets the earlier build once and hands its files to the others. The draft is complete all the same, and `build.json` in it says which build it started from and which files are new, and which STLs it exported. You choose what a change touches: a part you forget stays as it was. So such a build is marked as partial: `keep` and `commit-stls` take only the STLs it exported and leave all others alone, and a release refuses it.

To test a CI build, or keep its STLs in git:

```
bash .agents/hooks/load-ci-builds 7         download build 7 and unpack it into ci/7/ (without a number: the newest)
bash .agents/hooks/commit-stls 7            commit its STLs whose shape changed to its feature branch (a build of main: to a new branch with a PR), in CI
python tools/release/ci_build.py keep 7     put its STLs whose shape changed into orca_slicer/, and delete those it has no more, to look at and commit
```

- `ci/7/` has the same folders as the repo after a PC build, only without `build/`: the STLs are in `ci/7/orca_slicer/` and the 3MFs in `ci/7/3mf_builds/`, or where the Builds folder in the Orca tab points. With `--latest` a build goes directly into `ci/` and replaces the one loaded there before.
- Pipe has a button for both, and loads new CI builds by itself unless "Load CI builds automatically" is off.
- `commit-stls` runs `keep` on GitHub (`.github/workflows/commit-stls.yml`) and never commits to `main`. The STLs go to the branch the build was made from. For a build of `main`, or of a branch that is merged, they go to a new branch from `main`, `stls-build-<n>`, and a PR is opened for it. Only Olex starts it.
- `keep` commits nothing, so tries never get into git by themselves. It stops when the build was made from another `Grip.blend` than the one checked out, or when STLs it would replace have changes that aren't committed.
- Linux rounds a little differently, so most STLs of a CI build have other bytes than those from Windows. `keep` compares shapes and leaves those alone.
- `keep` deletes the STLs in git that the build doesn't have: their part was renamed, moved to another folder or left out. It lists them. Files that aren't in git, or have changes, stay. A partial build deletes nothing.
- A full build has every part, also those in no release zip.
- GitHub keeps only the last 3 builds, the newest one of each open PR and the newest one of `main`, so `get` the ones you want to compare.

It never publishes a release: that stays `build_release.py --publish`.

## Starting Blender from a hook

A hook starts Blender with `bash .agents/python blender <Blender arguments>` (`BLENDER` names the program when it isn't on the `PATH`). That applies the run's Blender settings from Pipe: threads, how much RAM must be free before it starts, the RAM above which it's stopped, and for Cycles renders the device (CPU, GPU or both) and tile size. EEVEE always renders on the GPU. It also puts Blender's memory in the run record, with that of any program it starts (an add-on may export in a second Blender). Blender can't be made to use less RAM: with a hard limit it crashes. Priority and cores apply to it as to everything a run starts.

## What `--check` reports

- every release and how many files it has;
- **errors:** a `release.json` that is not valid, a file listed under `only` that is not there or does not match its pattern, two files that would land on the same path in a zip, a space in a name, a missing `LICENSE`;
- **warnings:** a choice word (other than `""`) no file or folder has, a zip that has no file for one of its words, and a `default` file that is in no zip (because it has two words of one group);
- how many of the packed files are still Git LFS pointers (run `git lfs pull` before building).

## Tests

```
python -m unittest discover tools/release
```

The tests build a small controller folder with fake Git LFS pointer files in a temporary folder.
