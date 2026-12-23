# Shared modules

- Code two or more apps share lives in the `oleroma/modules` repo, one folder per module, each with a spec, shared test cases and a Kotlin and/or Rust implementation. An app gets a new module version only through the PR that modules opens in it for each release, named after the module and version; build, test and merge it like a feature.
- A PR whose title starts with `TEST` holds an engine modules hasn't released yet, for Olex to try in the app. `agent-merge` refuses it until modules releases the engine and takes `TEST` out of the title.
- Never edit a module's copy inside an app (its folder's README says so). When a feature needs a module changed, tell Olex: the change is made in modules, released, and comes back through that PR.
- modules is a library repo whose one app is Goo lab (`engine/lab`): its `build` hook builds Goo lab and its `install` hook installs it and restarts it only if it was running, so `agent-build` builds it like any app. The full checks (`agent-check`) are its test before the merge, as in every repo. Its own rules are below the end marker of its `AGENTS.md`.
