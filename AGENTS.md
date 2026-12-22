# Rules

## Builds
- All builds happen on Olex's PC. GitHub CI runs only lightweight checks (lint, quick tests); it never builds APKs, executables or other release files.
- Every file made by building, testing or running the program (build outputs, APKs, logs, screenshots, caches, virtual environments, downloads) goes inside the repo's `build/` folder, which is gitignored. Nothing like that goes anywhere else in the repo.

## Pipeline
- A build runs `tools/release/pipeline.py` in a copy, `build/pipeline/`: it needs Blender with the Combi Export and Orca 3MF add-ons enabled, so it runs only on the PC. How it works: `tools/release/README.md`.
- The pipeline checks out the branch it builds in `D:\dev\Grip`, and stops when tracked files there have changes: commit and push first, with `Grip.blend` closed in Blender.
- `python tools/release/pipeline.py take` copies a build's STLs into `orca_slicer/`, to commit.
