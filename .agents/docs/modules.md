# Shared modules

- Code two or more apps share lives in the `oleroma/modules` repo, one folder per module, each with a spec, shared test cases and a Kotlin and/or Rust implementation. Only modules puts a new version into an app.
- **When the engine changes:**
  - **The app must change too:** the agent opens a PR in the app with the new engine already in it, so the app isn't built with an old engine that doesn't support the change. It messages the app's project the PR's link, what to change and how. The app's project makes the change there, then builds, tests and merges it like a feature.
  - **The app stays the same:** the agent publishes the engine, and Olex gets it with the "Update engine" button. The app isn't built. Once Olex says he tested it, the agent puts that engine on the app's `main`.
- A PR whose title starts with `TEST` holds an engine modules hasn't released yet, for Olex to try in the app. `agent-merge` refuses it until modules releases the engine and sends that release to the app, which takes `TEST` out of the title.
- Never edit a module's copy inside an app (its folder's README says so). When a feature needs a module changed, tell Olex: the change is made in modules, released, and comes back as above.
- modules is a library repo without an app: it has no `build` hook, so `agent-build` ends `no-build` there. Its engine is built as its own `AGENTS.md` says, below the end marker. The full checks (`agent-check`) are its test, run at the merge as in every repo.
