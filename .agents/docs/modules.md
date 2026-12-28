# Shared modules

- Code two or more apps share lives in the `oleroma/modules` repo, one folder per module, each with a spec, shared test cases and a Kotlin and/or Rust implementation. Only modules puts a new version into an app.
- Olex tests an engine with "Update engine" in the app, without an app build. Once he says he tested it, modules puts it straight on the app's `main`; the app's next build includes it.
- When the app has to change for a new version (such as a new API number), modules opens a PR in it, named after the module and version, and messages the app's project what to change. That project makes the change on the PR's branch, then builds, tests and merges it like a feature.
- A PR whose title starts with `TEST` holds an engine modules hasn't released yet, for Olex to try in the app. `agent-merge` refuses it until modules releases the engine and sends that release to the app, which takes `TEST` out of the title.
- Never edit a module's copy inside an app (its folder's README says so). When a feature needs a module changed, tell Olex: the change is made in modules, released, and comes back as above.
- modules is a library repo without an app: it has no `build` hook, so `agent-build` ends `no-build` there. Its engine is built as its own `AGENTS.md` says, below the end marker. The full checks (`agent-check`) are its test before the merge, as in every repo.
