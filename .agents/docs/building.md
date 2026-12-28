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

Pipe, the tray app, shows the build live, with Cancel.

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

## Git Bash traps
- Git Bash turns arguments that look like Unix paths into Windows paths: write `cmd //c` instead of `cmd /c`.
- Use relative paths for tools' variables (the Rust repos set `CARGO_TARGET_DIR=build/target`), and `cygpath -w` where a Windows tool needs a full path.
