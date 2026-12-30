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
- `progress: Models 0/24` for each part at the start, so Pipe shows them all; then `progress: Models 7/24 clip` with how many are done and, after the count, what it's working on now; `progress: Models skipped` for a part this build doesn't need.
- `progress-note: <text>` while it waits for something, also posted as a status line; an empty one clears it.

Pipe shows a bar for each part under the step, and works out the time left from the last builds' parts.

## Choices of a build
A repo whose build has choices (which app, a debug build, only some parts) takes them as words after `--`:

```
bash .agents/agent-build pc|ci|auto <branch> -- <words>
```

The pipeline passes the words on untouched and knows nothing about them. A word has no space, quote, `$` or backslash.
- On the PC the `build` hook gets them as its arguments. In CI `fallback.yml` gets them in its text input `args`, joined by spaces, only when there are any; one that uses `build.yml` passes them on with `args: ${{ inputs.args }}`.
- On the PC the hook may then print no `build-file:` line: it only made files, and nothing is installed or published. Such a build also runs over uncommitted changes, as long as the folder is on the branch's newest commit; it says how many files there are.
- The repo checks the words itself, first thing, and stops with one plain sentence when they don't go together.
- `.agents/build-form.json` lists the choices, so Pipe can offer them (Pipe's README has its format). Without that file `agent-build` refuses words. With it and no `build` hook, the repo builds only in CI.
- A hook's `note: <text>` lines show in the run's summary.

## Git Bash traps
- Git Bash turns arguments that look like Unix paths into Windows paths: write `cmd //c` instead of `cmd /c`.
- Use relative paths for tools' variables (the Rust repos set `CARGO_TARGET_DIR=build/target`), and `cygpath -w` where a Windows tool needs a full path.
