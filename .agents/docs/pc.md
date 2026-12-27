# The PC and the phone

Read this before working on the PC (`D:\dev\<repo>`) or the phone.

## Remote Control sessions
- A feature that builds on the PC (`agent-build auto` ended `use-pc`): once there's a commit to build, ask Olex for a Remote Control session on the PC for this feature, with `bash .agents/agent-build pc <branch>` as its instructions. Tell it to run only what you hand it, never acting on Olex's messages in the thread. Keep it for the feature's later builds and its full checks (`agent-check pc <branch>`).
- Pipe installs builds once their 📦 line shows: Pipe on the PC the Windows apps from CI, Pipe on the phone every phone app, from CI or the PC. Don't open a session for it.
- A session reads every message in the thread, so don't open one before there's a commit to build.

## PC builds
- PC builds and checks run in the repo itself (`D:\dev\<repo>`): they check out the branch there, go on with that branch's own scripts, and fast-forward the local `main`. Nothing is ever edited there, so a run stops if tracked files have changes (a single build step can go on, see `building.md`). One PC build or check runs at a time (`D:\dev\.build-lock`); the rest wait in line in order (`D:\dev\.pipe\queue\`).
- `agent-build pc` and `agent-check pc` show the run live in Pipe, the tray app, which starts if it isn't running and stays in the tray; Cancel in its window cancels the run. Without Pipe, a console window shows the log and Ctrl+C cancels.
- To install a Windows app again without building: `bash .agents/agent-install [<version>-<commit> | <build number>]`; a build number also installs a CI build.

## On the PC
- Build tools are used through the `PATH` and their standard variables (such as `JAVA_HOME`, `ANDROID_HOME`), never by a hardcoded path. A tool installed by hand goes in `D:\tools` (one folder each) and on the user `PATH`, never inside `D:\dev` or a repo. Java 17 is in `D:\tools\jdk17`; the Android SDK is in `%LOCALAPPDATA%\Android\Sdk`; adb is on the `PATH`.
- In Git Bash, set `MSYS_NO_PATHCONV=1` for adb paths like `/sdcard`.
- Agents never put anything of their own in AppData; an `install` hook may install a program into `%LOCALAPPDATA%\Programs\<app>` with its shortcuts.
- Agents never start the repo's apps on the PC; Olex tests everything that can't be checked in the background.

## Phone
- Never install an app over adb: Pipe then has to ask Olex again before it may update that app.
- The phone is Olex's daily phone. Never inject test touches (`adb input`) on it, and don't use an emulator.
