# The pipeline

Read this before changing hooks, workflows, build numbers or releases.

## Scripts and hooks
- The scripts in `.agents/` are the same in every repo: the pipeline itself is Python in `.agents/py/` (standard library only, Python 3.10 or newer; `__main__.py` says which file does what), and the bash scripts beside it (`agent-build` and the rest, `build-number`, `release-notes`, `update-latest`, `prune-releases`, `upload-build`) start it through `.agents/python`. When an agent finds a problem in them, the shared rules or its repo's workflows, it suggests a fix to Olex. Olex tests such changes himself: the agent pushes them and says what changed and how to test it, without running them.
- Each repo's hooks in `.agents/hooks/` are its only repo-specific part of the pipeline. They are pipeline, not code: a branch that changes only hooks (with other pipeline files or docs) isn't built. An agent may change them when its task changes how the repo builds or tests, and says so in its summary. A branch that changes its own checks along with code gets a ⚠️ line on every build, since its builds run its changed hooks.
  - `quick-test`: the quick tests, run before every build.
  - `full-check`: the slower checks, run once per feature right after the merge (before it in a repo set to check first), or when Olex says "check", by `agent-check`. Every repo has one, and it doesn't repeat the quick tests.
  - `build`: builds the repo and prints `build-file: <path> <version>` per build file (path relative to the repo). Several build files share one version, made from `BUILD_NUMBER`. A library repo has none.
  - Optionally `parts`, in a repo with more than one app: which files belong to which app, one `<files> <app> ...` per line. `bash .agents/python parts` prints the apps a branch changed, and the other hooks test, build and check only those (`.agents/py/parts.py` has the details).
  - Optionally `.agents/build-form.json`, beside the hooks: the choices of the repo's build and the buttons of its CI builds, which Pipe shows (building.md, "Choices of a build").
  - Optionally `latest-exclude`: file patterns, one per line, for parts that stay on the build pre-releases but never go on the `latest` release.
  - Optionally `local-builds`: the repo's PC builds stay on the PC, without build tags or pre-releases. A CI build goes into a draft release named `build/<n>`, which only Olex sees and which has no tag; its number is the run number of `fallback.yml`. `agent-build ci main` builds `main` the same way (in other repos, `agent-publish` builds `main`). There is nothing for `agent-publish`, and `agent-merge` asks only for the full checks. Only the file on `main` counts; what it says doesn't matter. Its releases are made by hand, the repo's own way.
  - Optionally `install`: run on the PC after a build with the build id and file paths. It installs the build files that aren't APKs and prints `note: <text>` lines for the summary. It never starts a stopped app. A running one updates itself from `<exe>.new`; the hook restarts it only where Olex asked for that.
- `.claude/settings.json` holds the shared deny rules, which the sync puts first in every repo. A repo may add its own Claude Code hooks and deny rules there, such as a guard for the phone; the sync keeps them. Claude Code reads the file on the PC only, not in cloud sessions. Like `.agents/hooks/`, they're pipeline: Olex tests them himself.
  - Optionally `tools/action.yml`: what a CI machine needs installed and cached before the hooks run. Both `fallback.yml` and `cache.yml` use it.
- `.github/workflows/build.yml`, the same in every repo, is the CI build: quick tests, build, publish, or the full checks alone.
- `.github/workflows/fallback.yml`, each repo's own, starts it (`agent-build ci`, or `agent-check ci` with `checks`) and says on which machine and for how long at most. A repo that shares the work among several machines calls it once per part, claims the build number for all of them, pings Pipe once at the start and once at the end, and marks the commit (`ci-mark`).
- `.github/workflows/cache.yml`, each repo's own, keeps `main`'s build caches warm after each push to `main`.

## Build numbers and releases
- The version is the hand-bumped version name plus the build number, `<name>-<n>` (or `0.1.<n>` where the name holds it), and Android's `versionCode` is the number.
- When bumping Gradle, run `./gradlew wrapper --gradle-version <v> --gradle-distribution-sha256-sum <sum>`, with the sum from gradle.org, so the wrapper keeps checking its download.
