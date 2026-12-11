<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./media/logo_light.svg">
    <source media="(prefers-color-scheme: light)" srcset="./media/logo_dark.svg">
    <!-- The fallback image for older browsers -->
    <img alt="Project Title" src="./media/logo_light.svg" width="200">
  </picture>
  <br>
</h1>

# GRIP

## **PRE RELEASE**

Ready-to-print zips, one per variant, with the STL files, OrcaSlicer projects and a print list:

- **[Download GripV](https://github.com/oleroma/Grip/releases?q=gripv&expanded=true)**
- **[Download GripX](https://github.com/oleroma/Grip/releases?q=gripx&expanded=true)**

The newest release is at the top. Pre-releases are still being test printed.

![GripV](media/previews/V1.jpg)

![GripV](media/previews/V2.jpg)

![GripV](media/previews/V3.jpg)

![side](media/dev/side.jpg)

![GripV](media/previews/X1.jpg)

![GripV](media/previews/X2.jpg)

![GripV](media/previews/X3.jpg)


*(Work in progress... release coming soon)*

## **GETTING STARTED**

| I want to... | Go to |
| --- | --- |
| print a controller | [Printing guide](docs/print-guide.md) and the [print list](orca_slicer/README.md) for the files in [`orca_slicer/`](orca_slicer/) |
| put it together | [Assembly guide](docs/assembly-guide.md) and [bill of materials](docs/bom.md) (drafts) |
| change a part to fit my hand or my printer | [Customize and export](docs/blender/customize/README.md) |
| work on the Blender node system | [Contributor guide](docs/blender/develop/README.md) |
| report how my print fit | [Open a fit report](../../issues/new?template=fit-report.yml) |
| help with the project | [Contributing](CONTRIBUTING.md) |

Clone with Git LFS, not "Download ZIP" (see [below](#lfs-and-file-download)).

---

## **FEATURES AND PROGRESS**

### CASE SHAPES

The project will include the following **CASE SHAPES**: 
1. 2 smooth, classic shapes in Xbox and DualSense styles.
2. Custom ergonomic "pistol-like" shape.
3. SNES-style shape for portability (bonus shape).
4. Experimental custom ergonomic "pistol-like" shape with compliant bumpers L1R1 (will be released as experimental; currently exhibits cursor jumping).

> **NOTE:** You can easily swap the case for your own custom shape by placing your mesh into the corresponding "basemesh" collection—just drop it into the collection, and it will automatically be sliced and cut.

![GripX](media/dev/1.jpg)


### HORIZONTALLY PRINTED BUTTONS

By default, the custom ergonomic shape (and possibly the classic shape) will use horizontally printed buttons with caps, as they provide a better feel, tighter tolerances, and less squeak. 

### FULL-SIZE RIGHT STICK

A great advantage of horizontal buttons is that when used with caps, their shafts are much smaller. Combined with a thinner scroll wheel and a new custom wheel support, this allows for a **FULL-SIZE RIGHT STICK** with a shield. This means you can have identical left and right sticks.

![detail](media/dev/detail1.jpg)


### ADJUSTABLE TRIGGERS

Arch shaped triggers for L2R2 L4R4 do not require any screws to work and can be adjusted to fit different hands.

### **PROCEDURAL SHELL OPTIONS**

All shapes will come with an optional "hollow" version (made using Signed Distance Fields, or SDFs) that can be either a shell-like structure or a lattice-like structure with holes.

* **Hollow Version:** A 3-part assembly consisting of a top case, a bottom case, and a middle plate that holds the PCB. 
* **Solid Version:** Includes optional grip texturing featuring **periodic surface patterns** such as: Gyroid, Cubic, Primitive, Diamond, Voronoi, and Fischer-Koch S/CY.

### **NO-SCREWS OPTION**

The solid version is designed to be held together with screws. The hollow version does not require screws for assembly, though you can still have them if preferred.

![detail](media/dev/detail2.jpg)

### **PRINTING**

The project is optimized for FDM 3D printers, but it is also suitable for SLS and SLA printing—especially the hollow version.

### BLENDER PROJECT WITH NODES

The final **BLENDER** project, built with **GEOMETRY NODES**, will be released and will feature **PROCEDURAL GENERATION** for:

1. **Buttons:** Vertically or horizontally printed (very smooth, much quieter, less squeaky, and with tighter tolerances) with snap-on **caps**. Features customizable tolerances, **cap shapes** (want star- or heart-shaped buttons? You can have any shape!), and custom button logos (easily add any letter or symbol to the top of your buttons).
2. **Sticks:** Customizable range (specify the maximum tilt angle), size, height, stick-top shape, and cutout hole (circle, square, hexagon, or octagon). Also features customizable top texture and profile (convex, concave, or flat; square or circle).
3. **Bumpers (L1/R1):** Tunable size, shape, tolerances, and dimensions (width, height, and depth of the button).
4. **Arch-Shaped Triggers (L2/R2, L4/R4):** Tunable size, shape, positions, press angles, and tolerances (**no screws required**). You can move them inward, outward, up, or down to match your exact fingertip resting positions.
5. **Battery Cover:** Customizable battery compartment size, thickness, etc.
6. **Scroll Wheel:** Customizable diameter and width.

The current `blender/Grip.blend` is documented in [docs/blender](docs/blender/README.md). There is a guide to customizing and exporting parts, and a guide to the node system for contributors.



### **RELEASE PLAN**

All versions will be released as separate `.3mf` files for OrcaSlicer, along with `.stl` files. Releases will roll out as soon as testing is complete, starting with the solid versions and progressing to the more complex models.

---

## **CURRENT STATE**

Everything is functional, assembles properly, and fits well.

* **Solid Version:** 90% complete. Currently fine-tuning case shapes and button positions.
* **Hollow Version:** 80% complete. Currently fine-tuning assembly tolerances.
* **Blender Project:** 80% complete. The underlying logic is robust and functional. The UI is still a bit messy and may feel overwhelming due to the large number of parameters. Need to polish the layout and create simplified controls for frequently used parameters (e.g., tolerances and trigger positions). A first step is in: the new **Grip** tab in the 3D Viewport sidebar ([Grip Controls](extensions/grip_controls/README.md)) has the most used settings in one place.

---

![goobiewoobies](media/dev/666.jpg)


## **TO DO**
 
1. Create documentation and a video guide on printing, cleaning, and assembly (first drafts are up: [printing guide](docs/print-guide.md), [print list](orca_slicer/README.md), [assembly guide](docs/assembly-guide.md) and [bill of materials](docs/bom.md)).
2. Create `.3mf` files for each version.
3. Polish the `.blend` project UI.

See the [roadmap](ROADMAP.md) for what comes after the first release.

# **NOTE:** The initial release will be a **beta**. If you are willing to be a tester, print a part and [send a fit report](../../issues/new?template=fit-report.yml)!

**Credits:** Oleroma, Milwud

---



## **DEPENDENCIES**
* [Git LFS](https://git-lfs.github.com)
* Blender 5.2 or newer (`blender/Grip.blend` was saved in Blender 5.2, and the Combi Export, Blender tracking and Grip Controls extensions in [`extensions/`](extensions/) require 5.2+)

## **LFS AND FILE DOWNLOAD**

The Blender file, the exported `.stl` and `.3mf` files, and the large images are stored with Git LFS (Large File Storage).

**DO NOT USE the "Download ZIP" button** on GitHub. It is not compatible with LFS and gives you small pointer files instead of the real models. Clone the repository instead:

```
git lfs install
git clone https://github.com/oleroma/Grip.git
```

If you cloned before installing Git LFS, run `git lfs pull` inside the repository to download the real files.

## **LICENSE**

Licensed under Creative Commons BY-NC-SA 4.0, see [LICENSE](LICENSE). The Blender extensions in [`extensions/`](extensions/) are GPL and carry their own license files.

Grip is an independent project, not affiliated with or endorsed by Microsoft or Sony. Xbox and DualSense are trademarks of their owners; the names only describe the case shapes.
