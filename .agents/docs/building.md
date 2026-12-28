# How builds run on Windows

Every repo builds the same way. This page is the shared part; each repo's README says which tools it needs and what it builds.

## Python and Git Bash
The pipeline is Python (`.agents/py/`, standard library only). The scripts agents run (`agent-build` and the rest) are small bash scripts that start it with the first Python 3.10 or newer they find (`py -3`, `python3`, `python`), so the commands stay `bash .agents/agent-build ...` everywhere. On the PC they run in **Git Bash** (it comes with [Git for Windows](https://gitforwindows.org/)), and Python needs to be installed from [python.org](https://www.python.org/downloads/) with "Add python.exe to PATH". The repos' hooks in `.agents/hooks/` stay bash scripts, run with that same Git Bash.

## Running a build
Open Git Bash in the repo's folder (`D:\dev\<repo>`) and run:

```
bash .agents/agent-build pc <branch>
```

It needs Git for Windows, Python, the GitHub CLI (`gh`) signed in, and the repo's own tools on the `PATH`. Agents run it the same way, in a Remote Control session on the PC. One build at a time runs across all repos (`D:\dev\.build-lock`); the others wait in line, first come first served (tickets in `D:\dev\.pipe\queue\`, which Pipe can reorder).

It then:
1. waits its turn, then checks out `<branch>` in `D:\dev\<repo>` (it stops if tracked files have changes) and goes on with that branch's own scripts;
2. shows the build live in **Pipe**, the tray app (`oleroma/pipe`): its steps with progress bars, status lines and log, with Cancel; without Pipe installed, a console window shows the log and Ctrl+C there cancels;
3. runs the repo's quick tests (`.agents/hooks/quick-test`);
4. takes the next build number and pushes it as a `build/<n>` tag;
5. builds with `.agents/hooks/build`;
6. puts the newest build files in `build\` and keeps the last 4 builds in `build\builds\<version>-<commit>\`;
7. installs a Windows app with the repo's `install` hook;
8. publishes the files as a pre-release on the `build/<n>` tag, from which Pipe on the phone installs an APK.

A repo with a `.agents/hooks/local-builds` file (Grip) keeps its PC builds on the PC: steps 4 and 8 put nothing on GitHub (no tag, no pre-release). Its build number is one after the highest of `build\builds\` and its CI builds. A build in CI goes into a draft release, which only Olex sees and which has no tag.

A PC build runs at low priority, so a game or other work gets the CPU first. While Olex games or does other heavy work, `bash .agents/agent-light on` makes every build, in every repo, run at idle priority on half the cores with less memory, and stop the build daemons it started when it ends, until `agent-light off`. Both profiles, normal and light, can be changed in Pipe's ⚙️ Settings (`D:\dev\.pipe\settings.json`, read by `.agents/py/settings.py`); a repo overrides single values in its own build settings (below), and the rest follow the PC's.

While Olex is away with the PC on battery, `bash .agents/agent-on-the-go on` (the file `D:\dev\.on-the-go`) keeps builds, full checks and publishing off the PC in every repo, whatever the build settings say: an agent's run ends `use-ci` and runs in CI instead, and the PC only installs the result (Pipe does). `--anyway` runs it on the PC all the same, and so does starting it in Pipe. A build started with `--step` has no steps in CI: CI builds everything.

Each repo's own steps are its hooks in `.agents/hooks/`: `quick-test`, `build`, `full-check` and, in some repos, `install`. The full checks run once per feature, right after its merge (before it in a repo set to check first), with `bash .agents/agent-check pc <branch>`. Everything a build makes stays in the repo's `build\` folder, which git ignores.

## Run records
Every PC build, check and install writes its record to `D:\dev\.pipe\runs\<id>.json` (its steps, status lines, result and log path; the last 100 are kept), which Pipe shows. Making `<id>.cancel` next to it cancels the run.

## Progress inside a step
A hook whose step takes long can show how far it is. It prints these lines, flushed as they happen:
- `progress: STL export 0/24` for each part at the start, so Pipe shows them all; then `progress: STL export 7/24 clip.stl` with how many are done and, after the count, what it's working on now; `progress: STL export skipped` for a part this build doesn't need.
- `progress-note: <text>` while it waits for something, also posted as a status line; an empty one clears it.

Pipe shows a bar for each part under the step, and works out the time left from the last builds' parts.

## Building in steps
A repo whose build takes long can list steps in `.agents/hooks/build-steps`, one `<id> <name>` per line, in order (`stls STLs`). `agent-build pc <branch> --step <id>`, or the step's button in Pipe's New run, then runs one, so Olex can check its files before the next. The build hook gets the id as `BUILD_STEP` (empty for a whole build) and leaves the step's files in `build/`, where the next step finds them. A step also runs with uncommitted changes, such as files the step before it made, as long as the folder is on the branch's newest commit; it says how many there are.
- Every step but the last only makes files: no build number, no install, nothing published, and no `build-file:` line needed. The last one ends like a whole build.
- A step starts only after the step before it finished on the same branch, and says which run it goes on from. Running a step again means running the ones after it again. The hook checks that the files it goes on from are still the ones that run made.
- A hook's `note: <text>` lines show in the run's summary.

## Blender
A hook starts Blender with `bash .agents/python blender <Blender arguments>` (`BLENDER` names the program when it isn't on the `PATH`). That applies the run's Blender settings from Pipe: threads, how much RAM must be free before it starts, the RAM above which it's stopped, and for Cycles renders the device (CPU, GPU or both) and tile size. EEVEE always renders on the GPU. It also puts Blender's memory in the run record, with that of any program it starts (an add-on may export in a second Blender). Blender can't be made to use less RAM: with a hard limit it crashes. Priority and cores apply to it as to everything a run starts.

## Git Bash traps
- Git Bash turns arguments that look like Unix paths into Windows paths: write `cmd //c` instead of `cmd /c`.
- Use relative paths for tools' variables (the Rust repos set `CARGO_TARGET_DIR=build/target`), and `cygpath -w` where a Windows tool needs a full path.

## When the PC is off
The build settings say what happens: the build waits for the PC, or runs on GitHub (the `fallback.yml` workflow), which publishes the same pre-release. When Olex says "CI", it runs on GitHub whatever they say (`agent-build ci`).

Each repo's build settings live in `.agents/pipe.json` on main, set in Pipe (repo page, ⚙️ Build settings), which commits that one file to main itself. They say where `auto` builds, runs the full checks and publishes (`pc`, `ci`, or `pc-or-ci`: the PC, or CI while the PC is off). Where it runs is set for every repo in Pipe's ⚙️ Settings, and a repo's own page can override it; Pipe writes the setting for every repo into each repo's `pipe.json` as `follow`, because each repo, in CI or a cloud session, can read only its own files. With neither, it's the PC. Once a feature is built, `agent-merge` merges it and the full checks run after, on the merged branch, which holds the same code as `main`. `"merge": "check-first"` makes them pass before the merge, and `"merge": "free"` merges without a build or checks and without asking (Pipe: Merging). A merge started in Pipe always wants the checks first, since no agent is there to fix `main`. They also say which build targets (build files by name without the version) `agent-install` leaves out, and give the repo's own Normal and Light profile values, which the pipeline applies through the environment, so no hook changes. Build speed settings (rust-lld, Gradle's configuration cache) aren't here: they live in each repo's own Cargo and Gradle config, so CI has them too. They're always read from `origin/main`, so a branch made earlier follows them too (`.agents/py/repo_settings.py`).
