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

- **Case top:** prints upside down. Only the `cap_plate` tops need supports.
- **Reinforcers:** `reinforcers.stl` is a modifier on the case bottom and top, not a part. Inside it the infill is 100% concentric, sparse and internal solid, so the screw holes and nut slots are solid.

## Where supports go

Printing from the `.stl` files? Paint the supports in your slicer as in these pictures. Left: the part on the plate. Right: the same part from below.

- 🟩 **Green:** needs support
- 🟥 **Red:** no support here, block it

Parts and versions not named here print without supports. *Indent* and *top grid* cases have the same areas as the plain ones.

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Case bottom, <code>stock_bumpers</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripv_case_bottom.webp" alt="GripV case bottom on the plate and from below: support in green" width="100%"></td>
    <td><img src="../media/supports/gripv_case_bottom_stock_bumpers.webp" alt="GripV case bottom for stock bumpers on the plate and from below: support in green" width="100%"></td>
  </tr>
  <tr>
    <td valign="top">The whole floor inside, the edge the board sits on, the USB opening and the bumper openings.</td>
    <td valign="top">The whole floor inside, the edge the board sits on and the USB opening. No bumper openings to support.</td>
  </tr>
  <tr>
    <th width="50%">Case top, <code>cap_plate</code></th>
    <th width="50%">Sticks</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripv_case_top_cap_plate.webp" alt="GripV case top for the capacitive plate on the plate and from below: support in green" width="100%"></td>
    <td><img src="../media/supports/stick.webp" alt="Stick on the plate and from below: support in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <td valign="top">The recess around the face buttons that the capacitive plate sits in. The case top prints upside down; tops without <code>cap_plate</code> need no supports.</td>
    <td valign="top"><b>Green:</b> the ring around the shaft hole. The rim stands on the plate.<br><b>Red:</b> the bottom of the shaft hole. Keep it free, or the stick does not go on all the way.</td>
  </tr>
  <tr>
    <th width="50%">Scroll wheel holder</th>
    <th width="50%">Cable holder</th>
  </tr>
  <tr>
    <td><img src="../media/supports/scrollwheel_holder.webp" alt="Scroll wheel holder on the plate and from below: support in green" width="100%"></td>
    <td><img src="../media/supports/gripv_cable_holder.webp" alt="GripV cable holder on the plate and from below: support in green" width="100%"></td>
  </tr>
  <tr>
    <td valign="top">The underside of the two arms: paint these. The green block at the back is a support that is already in the model: snap it off after printing.</td>
    <td valign="top">The underside of the two arms and their hooks.</td>
  </tr>
</table>

All sticks have the same areas on the underside.

## PCB slot

The board sits on a 1 mm edge around the inside of the case bottom. The solid support interface keeps that edge smooth, and the supports come off in one piece.

## If a part does not fit

Print its `tight` or `loose` version, only that part; the case stays. The [tolerance table](../orca_slicer/README.md#start-with-default-reprint-only-what-does-not-fit) says which folder helps with which problem. The `tolerance_grids/` projects put all versions of a part on one plate.

Next: [assembly guide](assembly-guide.md).
