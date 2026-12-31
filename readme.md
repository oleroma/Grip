<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./media/logo_light.svg">
    <source media="(prefers-color-scheme: light)" srcset="./media/logo_dark.svg">
    <!-- The fallback image for older browsers -->
    <img alt="Grip" src="./media/logo_light.svg" width="200">
  </picture>
  <br>
  GRIP
</h1>

<p align="center">
  <b>A procedural, 3D printable game controller case for the Alpakka, made with Blender geometry nodes.</b>
</p>

> [!CAUTION]
> ## ⚠️ BETA: NOT A FINAL RELEASE
> **This is the first public pre-release.**
> Expect fit problems, files that change between versions and guides that are still drafts.
> **Print one test part before the whole controller**, and please [send a fit report](https://github.com/oleroma/Grip/issues/new?template=fit-report.yml), good or bad. It helps tune the tolerances for everyone.

<p align="center">
  <a href="https://github.com/oleroma/Grip/releases/tag/gripd-v0.1.0"><img src="media/readme/download-gripd.svg" alt="Download GripD" width="32%"></a>
  <a href="https://github.com/oleroma/Grip/releases/tag/gripv-v0.1.0"><img src="media/readme/download-gripv.svg" alt="Download GripV" width="32%"></a>
  <a href="https://github.com/oleroma/Grip/releases/tag/gripx-v0.1.0"><img src="media/readme/download-gripx.svg" alt="Download GripX" width="32%"></a>
  <br>
  <a href="docs/assembly-guide-gripx-gripd.md"><img src="media/readme/assembly-guide.svg" alt="GripD assembly guide" width="32%"></a>
  <a href="docs/assembly-guide-gripv.md"><img src="media/readme/assembly-guide.svg" alt="GripV assembly guide" width="32%"></a>
  <a href="docs/assembly-guide-gripx-gripd.md"><img src="media/readme/assembly-guide.svg" alt="GripX assembly guide" width="32%"></a>
</p>

<p align="center">
  <img src="media/readme/hero_gripd.webp" alt="GripD" width="32%">
  <img src="media/readme/hero_gripv.webp" alt="GripV" width="32%">
  <img src="media/readme/hero_gripx.webp" alt="GripX" width="32%">
  <img src="media/readme/gripd_side.webp" alt="GripD side" width="32%">
  <img src="media/readme/gripv_side.webp" alt="GripV side" width="32%">
  <img src="media/readme/gripx_side.webp" alt="GripX side" width="32%">
  <img src="media/readme/gripd_bottom.webp" alt="GripD bottom" width="32%">
  <img src="media/readme/gripv_bottom.webp" alt="GripV bottom" width="32%">
  <img src="media/readme/gripx_bottom.webp" alt="GripX bottom" width="32%">
</p>

<p align="center">
  🖨️ <a href="docs/print-guide.md"><b>Printing guide</b></a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  🧾 <a href="docs/bom.md"><b>Bill of materials</b></a>
  &nbsp;&nbsp;·&nbsp;&nbsp;
  🖼️ <a href="gallery.md"><b>Gallery</b></a>
</p>

---

<h3 align="center">🎮 DESIGNED BY HUMANS, ASSISTED BY AI</h3>

<table align="center">
  <tr>
    <th width="50%">✍️ Fully human</th>
    <th width="50%">🤖 AI assisted</th>
  </tr>
  <tr>
    <td valign="top">
      <ul>
        <li><b>Original idea</b></li>
        <li><b>3D modelling and design</b></li>
        <li><b>Node logic and structure</b></li>
        <li><b>3D prints and testing</b></li>
      </ul>
    </td>
    <td valign="top">
      <ul>
        <li>Documentation</li>
        <li>Animation and rendering</li>
        <li>Blender extensions</li>
        <li>Build scripts</li>
      </ul>
    </td>
  </tr>
</table>

<p align="center"><sub>AI is used in a synergetic way, augmenting human labor.</sub></p>

---

## **WHAT IS GRIP**

A printable case for the [Alpakka](https://inputlabs.io/alpakka). Every part is generated with geometry nodes in one Blender file. Releases have ready `.stl` files and OrcaSlicer `.3mf` projects.

The case rig reshapes the grip to your hand: GripV (left) and GripD (right).

<p align="center">
  <img src="media/readme/case_rig_gripv.webp" alt="GripV held in two hands while the case rig changes its shape" width="49%">
  <img src="media/readme/case_rig_gripd.webp" alt="GripD held in two hands while the case rig changes its shape" width="49%">
</p>

## **SHAPES AND VERSIONS**

| Shape | Look | D-pad | Capacitive part |
| --- | --- | --- | --- |
| **GripX** | classic, Xbox-like | buttons or stick | knob or plate |
| **GripD** | classic, DualSense-like | buttons or stick | knob or plate |
| **GripV** | ergonomic "pistol-like" | buttons or stick | knob or plate |

One zip per combination.

---

## **INSIDE**

<p align="center">
  <img src="media/readme/exploded.webp" alt="Exploded views of GripX and GripV" width="100%">
</p>

1. **Caps** and capacitive plate or knob
2. **Case top** with button shafts
3. **Alpakka board** with sticks, bumpers and scroll wheel
4. **Case bottom** with triggers, back buttons and battery cover

**[Gallery](gallery.md)**: every version.

---

## **FEATURES**

### PROCEDURAL PARTS

Every part is procedurally generated in Blender: change a value or drag a handle, and the case, buttons, sticks and triggers follow. Shape it to your hand and export.


Sticks: tilt range, size, height, top shape and texture.

<p align="center"><img src="media/readme/sticks.webp" alt="GripV stick changing its tilt range, size, top shape and texture" width="100%"></p>

Triggers: position and angle.

<p align="center"><img src="media/readme/triggers.webp" alt="GripV triggers and bumpers pressed and reshaped" width="100%"></p>


### HORIZONTALLY PRINTED BUTTONS

Printed lying down, with snap-on caps: better feel, less squeak, tighter tolerances.

### FULL-SIZE RIGHT STICK

Smaller button shafts and a thinner scroll wheel leave room for a full-size right stick with a shield. On GripV both sticks are identical.

### ADJUSTABLE TRIGGERS, NO SCREWS

Arch-shaped L2/R2 and L4/R4 triggers, no screws, adjustable to your fingers.

### TOLERANCE FOLDERS

Fit parts come in `tight`, `default` and `loose`. Every zip holds all three: start with `default` ([which one to pick](orca_slicer/README.md#tolerances)).

### FILL PATTERN

Shallow pockets pressed into the case surface for extra grip. Pick the pattern (gyroid, Voronoi, diamond and more) and its depth in Grip.blend. The filled case files come in every standard zip, next to the plain ones.

<p align="center">
  <img src="media/readme/fill_gripx_above.webp" alt="GripX with fill pattern, from the front" width="49%">
  <img src="media/readme/fill_gripv_above.webp" alt="GripV with fill pattern, from the front" width="49%">
  <br>
  <img src="media/readme/fill_gripx_below.webp" alt="GripX with fill pattern, from the front below" width="49%">
  <img src="media/readme/fill_gripv_below.webp" alt="GripV with fill pattern, from the front below" width="49%">
</p>

### BLENDER PROJECT WITH GEOMETRY NODES

[`blender/Grip.blend`](blender/) generates:

1. **Buttons:** horizontally or vertically printed, with snap-on **caps**. Customizable tolerances, **cap shapes** (star or heart shaped buttons? any shape works) and button logos (any letter or symbol on top).
2. **Sticks:** tilt range, size, height, stick-top shape and texture, profile (convex, concave or flat; square or round) and cutout hole (circle, square, hexagon or octagon).
3. **Bumpers (L1/R1):** size, shape, tolerances, and the width, height and depth of the button.
4. **Arch-shaped triggers (L2/R2, L4/R4):** size, shape, position, press angle and tolerances. Move them in, out, up or down to match where your fingertips rest.
5. **Battery cover:** battery compartment size, thickness and more.
6. **Scroll wheel:** diameter and width.
7. **Case:** grip texture with periodic surface patterns, or swap in your own case shape: drop your mesh into the "basemesh" collection and it is sliced and cut automatically.

Most used settings: the **Grip** tab in the sidebar ([Grip Controls](https://github.com/oleroma/grip_controls)). Docs: [docs/blender](docs/blender/README.md).

Shape the grip by hand: the [case rig](docs/blender/customize/06-case-rig.md) lets you drag handles to reshape the handle, triggers, sticks and bumpers (off by default).

---

## **PRINTED**

<table>
  <tr>
    <td width="33%"><img src="media/photos/gripv_top.jpg" alt="GripV printed, top"></td>
    <td width="33%"><img src="media/photos/gripv_in_hand.jpg" alt="GripV printed, in hand"></td>
    <td width="33%"><img src="media/photos/gripv_side.jpg" alt="GripV printed, side"></td>
  </tr>
  <tr>
    <td><img src="media/photos/gripx_front.jpg" alt="GripX printed, front"></td>
    <td><img src="media/photos/gripx_texture.jpg" alt="GripX printed, grip texture"></td>
    <td><img src="media/photos/gripx_texture_side.jpg" alt="GripX printed, grip texture from the side"></td>
  </tr>
</table>

Test prints: GripV (top), GripX with grip texture (bottom).

---

## **GETTING STARTED**

| I want to... | Go to |
| --- | --- |
| print a controller | [Download a release](https://github.com/oleroma/Grip/releases), then the [printing guide](docs/print-guide.md) and the [print list](orca_slicer/README.md) |
| put it together | Assembly guide for [GripV](docs/assembly-guide-gripv.md) or for [GripX and GripD](docs/assembly-guide-gripx-gripd.md), and the [bill of materials](docs/bom.md) (drafts) |
| change a part to fit my hand or my printer | [Customize and export](docs/blender/customize/README.md) |
| work on the Blender node system | [Contributor guide](docs/blender/develop/README.md) |
| report how my print fit | [Open a fit report](https://github.com/oleroma/Grip/issues/new?template=fit-report.yml) |
| help with the project | [Contributing](CONTRIBUTING.md) |

For the Blender file, clone with [Git LFS](#lfs-and-file-download).

## **WHAT'S NEXT**

* Video guide for printing, cleaning and assembly.
* A cleaner Blender UI, with simple controls for the most used settings (tolerances, trigger positions).
* Ergonomics for your hand: a few hand measurements that set triggers, bumpers and sticks for you.

See the [roadmap](ROADMAP.md) and the [changelog](CHANGELOG.md).

---

## **DEPENDENCIES**

* [Git LFS](https://git-lfs.github.com)
* Blender 5.2+
* [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer)

## **LFS AND FILE DOWNLOAD**

Models and the Blender file are in Git LFS. To just print, download a [release](https://github.com/oleroma/Grip/releases).

**DO NOT USE "Download ZIP"**: it gives pointer files, not models. Clone instead:

```
git lfs install
git clone https://github.com/oleroma/Grip.git
```

Cloned without LFS? Run `git lfs pull`.

## **LICENSE**

[CC BY-NC-SA 4.0](LICENSE). Extensions in [`extensions/`](extensions/) are GPL.

Not affiliated with Microsoft or Sony. Xbox and DualSense are their trademarks.

**Credits:** Oleroma, Milwud
