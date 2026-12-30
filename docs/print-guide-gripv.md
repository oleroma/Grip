# Printing guide: GripV standard

[Hollow GripV instead](print-guide-gripv-hollow.md)

The easiest way is the OrcaSlicer projects (`.3mf`) in the [release zip](https://github.com/oleroma/Grip/releases): supports are painted on and every part is turned the right way. They are set up for the Bambu Lab A1 with a 0.4 mm nozzle. Choose your own printer and filament in OrcaSlicer; for the rest, keep the settings below.

## Which plates to print

- **Case project:** one bottom and one top. The other plates are the same parts in another look: *top grid* has a perforated top layer, *indent* has the grip texture.
- **Parts project:** every plate.

Sticks, bumpers and tolerances other than the ones in the project: add the `.stl` from `parts/` yourself.

## Settings

| Setting | Case | Parts |
| --- | --- | --- |
| Layer height | 0.16 mm | 0.16 mm, first layer 0.2 mm |
| Walls | 2 | 2 |
| Top / bottom layers | 4 / 4 | 6 / 4 |
| Infill | 7% cubic | 0%; sticks and scroll wheel 15% gyroid |
| Supports | normal, only where painted, from the build plate only | only sticks, scroll wheel holder and cable holder: normal, only where painted |
| Support interface | 2 layers, solid (spacing 0) | the same |
| Support distance | top Z 0.16 mm, XY 0.35 mm | the same |
| Brim | outer, 5 mm | outer, 5 mm; battery cover 6 mm with a 0.3 mm gap |

- **Case top:** prints upside down and needs no supports.
- **Reinforcers:** `reinforcers.stl` is a modifier on the case bottom and top, not a part. Inside it the infill is 100% concentric, sparse and internal solid, so the screw holes and nut slots are solid.

## PCB slot

The board sits on a 1 mm edge around the inside of the case bottom. The solid support interface keeps that edge smooth, and the supports come off in one piece.

## If a part does not fit

Print its `tight` or `loose` version, only that part; the case stays. The [tolerance table](../orca_slicer/README.md#start-with-default-reprint-only-what-does-not-fit) says which folder helps with which problem. The `tolerance_grids/` projects put all versions of a part on one plate.

Next: [assembly guide](assembly-guide.md).
