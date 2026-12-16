# Variants

One file per controller: every variant of it, for every tool that needs them. The release builder
(`tools/release`) and the render script (`tools/render`) both read these files, and nothing else
about variants.

```json
{
  "base":     {overrides every variant of this controller gets},
  "variants": {"<group>": {"<word>": {overrides}, ...}, ...},
  "release":  {"only": ..., "drop": ..., "skip": ...},
  "render":   {"skip": [...]}
}
```

- **variants**: groups of words. Every combination of one word per group is a variant, named after
  the controller and its words: `GripV-hollow-dpad_stick-cap_knob`. `""` is the plain word and
  adds nothing to the name. A word's name is only a name: what it means is its list of overrides.
- **overrides**: `"node group / node / input": value` sets an input of a node in Grip.blend,
  `"node group / node": value` sets a value node (like a Boolean node). `"show / <part>": true`
  shows a part in the render scenes. Anything not overridden stays as it is in Grip.blend. `base`
  comes first, then each word's overrides. Two words that set the same thing to different values
  are an error.
- **release**: what the release builder does with the variants. A controller without it is not
  released. `skip` leaves out every combination that holds all words of one entry, `only` and `drop`
  filter files (see [tools/release](../tools/release/README.md)).
- **render**: `skip` leaves combinations out of the renders, the same way.

To add a variant, add a word with its overrides to a group. To add a new kind of choice, add a group.
