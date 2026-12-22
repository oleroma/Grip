# The pipeline

Read this before changing hooks, workflows, build numbers or releases.

## Scripts and hooks
- The scripts in `.agents/` are the same in every repo: the pipeline itself is Python in `.agents/py/` (standard library only, Python 3.10 or newer), and the bash scripts beside it (`agent-build` and the rest, `build-number`, `release-notes`, `update-latest`, `prune-releases`, `upload-build`) start it through `.agents/python`. When an agent finds a problem in them, the shared rules or its repo's workflows, it suggests a fix to Olex. Olex tests such changes himself: the agent pushes them and says what changed and how to test it, without running them.
- Each repo's hooks in `.agents/hooks/` are its only repo-specific part of the pipeline. They are pipeline, not code: a branch that changes only hooks (with other pipeline files or docs) isn't built. An agent may change them when its task changes how the repo builds or tests, and says so in its summary. A branch that changes its own checks along with code gets a ⚠️ line on every build, since its builds run its changed hooks.
  - `quick-test`: the quick tests, run before every build.
  - `full-check`: the slower checks, run once per feature before the merge, or when Olex says "check", by `agent-check`. Every repo has one, and it doesn't repeat the quick tests.
  - `build`: builds the repo and prints `build-file: <path> <version>` per build file (path relative to the repo). Several build files share one version, made from `BUILD_NUMBER`. A library repo has none (`.agents/docs/modules.md`).
  - Optionally `latest-exclude`: file patterns, one per line, for parts that stay on the build pre-releases but never go on the `latest` release.
  - Optionally `install`: run on the PC after a build with the build id and file paths. It installs the build files that aren't APKs and prints `note: <text>` lines for the summary. It never starts a stopped app. A running one updates itself from `<exe>.new`; the hook restarts it only where Olex asked for that (oryx-win's Rune app) and starts Goo lab (modules).
- `.claude/settings.json` holds the shared deny rules, which the sync puts first in every repo. A repo may add its own Claude Code hooks and deny rules there, such as a guard for the phone or a deny on a module's copy; the sync keeps them. Claude Code reads the file on the PC only, not in cloud sessions. Like `.agents/hooks/`, they're pipeline: Olex tests them himself.
- `.github/workflows/fallback.yml` builds in CI (`agent-build ci`) and, with `checks`, runs the full checks (`agent-check ci`).
- `.github/workflows/cache.yml` keeps `main`'s build caches warm after each push to `main`.

## Build numbers and releases
- Every build gets the repo's next build number, pushed as a `build/<n>` tag by `.agents/build-number`, and is published as a pre-release on that tag, so Obtainium on the phone can install an APK. The version is the hand-bumped version name plus the number, `<name>-<n>` (or `0.1.<n>` where the name holds it), and Android's `versionCode` is the number. A repo may start its count at the number in `.agents/hooks/first-build-number`.
- Only the newest build, the newest build on `main` and the newest build of each open PR are kept (a failed build, a tag without files, isn't one of them): in CI (`prune.yml`), after each push to `main` and daily, or in a private repo after each PC build, `.agents/update-latest` first copies main's newest files to the `latest` release ("Development build", shown as Latest), then `.agents/prune-releases` deletes the other builds' tags and pre-releases. Their commits stay, so an old build can be made again.
- `agent-publish` builds `main` with every part, on the PC (`agent-publish pc`, which runs `agent-build pc main --force --replace`) or in CI (`agent-publish ci`), and puts its files on `latest`. `latest` can lag `main` after a merge without a new build until the next publish.
- After merging, `agent-merge` puts the checkout it ran in back on an up-to-date `main` (unless it has changes). On the PC, Pipe does the same (`python .agents/py park`) for idle repos whose branch is merged, so a merge done from the cloud lands there too.
- `agent-merge --unbuilt` lists the merge in `.agents/unbuilt` (not when the branch changed only files no build uses); every build warns about it with a ⚠️ line until a later feature's build covers it, and that feature's merge removes it.
- When bumping Gradle, run `./gradlew wrapper --gradle-version <v> --gradle-distribution-sha256-sum <sum>`, with the sum from gradle.org, so the wrapper keeps checking its download.
