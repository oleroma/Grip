# Shared modules

- Code two or more apps share lives in the `oleroma/modules` repo, one folder per module, each with a spec, shared test cases and a Kotlin and/or Rust implementation. An app gets a new module version only through a PR that modules opens in it, named after the module and version; build, test and merge it like a feature. For the engine, modules opens one only when Olex asks: it updates the app's built-in engine. Otherwise the app downloads engine releases with "Update engine".
- A PR whose title starts with `TEST` holds an engine modules hasn't released yet, for Olex to try in the app. `agent-merge` refuses it until modules releases the engine and sends that release to the app, which takes `TEST` out of the title.
- Never edit a module's copy inside an app (its folder's README says so). When a feature needs a module changed, tell Olex: the change is made in modules, released, and comes back as above.
- modules is a library repo without an app: it has no `build` hook, so `agent-build` ends `no-build` there. Its engine is built as its own `AGENTS.md` says, below the end marker. The full checks (`agent-check`) are its test before the merge, as in every repo.
