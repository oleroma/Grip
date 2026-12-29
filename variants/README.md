# Variants

One file per controller, listing every variant of it. Each tool that needs the variants reads these
files directly: the release builder (`tools/release`) and the render script (`tools/render`).

```json
{
  "base":     {overrides every variant of this controller gets},
  "variants": {"<group>": {"<word>": {overrides}, ...}, ...}
}
```

- **variants**: groups of words. Every combination of one word per group is a variant, named after
  the controller and its words: `GripV-hollow-dpad_stick-cap_knob`. `""` is the plain word and adds
  nothing to the name. A word is only a name: what it means is its list of overrides.
- **overrides**: `"node group / node / input": value` sets an input of a node in Grip.blend, and
  `"node group / node": value` sets a value node (like a Boolean node). `"show / <part>": true` shows a
  part in the render scenes. `base` comes first, then each word's overrides. Anything not overridden
  stays as it is in Grip.blend. Two words that set the same thing to different values are an error.

To add a variant, add a word with its overrides to a group. To add a new kind of choice, add a group.

Each tool keeps its own rules about the variants:
- **release**: `orca_slicer/<controller>/release.json` (`skip`, `only`, `drop`, `belongs`), see
  [tools/release](../tools/release/README.md). A controller without one is not released.
- **renders**: `SKIP` and `VIEWS` at the top of `tools/render/grip_render.py`. After changing the
  variants, run `python tools/render/grip_render.py -setup` so the case bakes get a Bake node per variant.
