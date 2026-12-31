# Printing guide: GripX and GripD

The two shapes use the same settings.

The easiest way is the OrcaSlicer projects (`.3mf`) in the [release zip](https://github.com/oleroma/Grip/releases): supports are painted on and every part is turned the right way. They are set up for the Bambu Lab A1 mini with a 0.4 mm nozzle. Choose your own printer and filament in OrcaSlicer; for the rest, keep the settings below.

## Which plates to print

Several plates hold alternatives. Print one of each:

| Part | Pick |
| --- | --- |
| Case bottom | one: plain or *indent* (grip texture) |
| Case top | one: circle or hexagonal holes, plain or *indent* |
| Left stick | one from the `StickL` plate |
| Right stick | one from the `StickR` or `StickR/normal` plate |
| Battery cover | one: the two plates hold the same cover in two positions |
| Back paddles L4, R4 (GripD) | one pair: `short` or `long` |

Print every other plate as it is. To print one part of a plate, delete the others in OrcaSlicer, or right-click them and turn off *Printable*.

## Settings

| Setting | Case and parts |
| --- | --- |
| Layer height | 0.16 mm |
| Walls | 2 |
| Top / bottom layers | 6 / 4 |
| Infill | 15% gyroid |
| Supports | normal, only where painted |
| Support interface | 3 layers on top, 2 at the bottom, spacing 0.2 mm |
| Support distance | top and bottom Z 0.16 mm, XY 0.35 mm |
| Brim | only where painted; one battery cover plate has an outer brim |
| Seam | aligned; at the back for button shafts |

- **Left stick `StickL_Xbox_cap`:** tree supports, only where painted, with 2 support walls and a 4 mm first layer expansion. Its support foot is much wider than the stick: leave about 15 mm around it.
- **Reinforcers:** `reinforcers.stl` is a modifier on the case bottom and top, not a part. Inside it the infill is 100%, so the screw holes and nut slots are solid.

## Where supports go

Printing from the `.stl` files? Paint the supports in your slicer as in these pictures. Left: the part on the plate. Right: the same part from below.

- 🟩 **Green:** needs support
- 🟥 **Red:** no support here, block it

Parts and versions not named here print without supports. *Indent* cases and both hole shapes have the same areas.

### GripX case

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Case top</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripx_case_bottom.webp" alt="GripX case bottom on the plate and from below: support in green" width="100%"></td>
    <td><img src="../media/supports/gripx_case_top.webp" alt="GripX case top on the plate and from below: support in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <td valign="top">The whole floor inside, the edge the board sits on, the USB opening and the bumper openings.</td>
    <td valign="top"><b>Green:</b> the recesses around the sticks and the scroll wheel, and the areas behind the bumpers.<br><b>Red:</b> the four nut slots and their screw holes. Support in there is hard to get out.</td>
  </tr>
  <tr>
    <th width="50%">Case top, <code>dpad_stick</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripx_case_top_dpad_stick.webp" alt="GripX case top for the D-pad stick on the plate and from below: support in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <td valign="top"><b>Green:</b> the recesses around the sticks and the scroll wheel, the areas behind the bumpers and the seat of the D-pad stick.<br><b>Red:</b> the four nut slots and their screw holes. Support in there is hard to get out.</td>
  </tr>
</table>

### GripD case

<table>
  <tr>
    <th width="50%">Case bottom</th>
    <th width="50%">Case top</th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripd_case_bottom.webp" alt="GripD case bottom on the plate and from below: support in green" width="100%"></td>
    <td><img src="../media/supports/gripd_case_top.webp" alt="GripD case top on the plate and from below: support in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <td valign="top">The whole floor inside, the edge the board sits on, the USB opening and the bumper openings.</td>
    <td valign="top"><b>Green:</b> the recesses around the sticks and the scroll wheel, and the areas behind the bumpers.<br><b>Red:</b> the four nut slots and their screw holes. Support in there is hard to get out.</td>
  </tr>
  <tr>
    <th width="50%">Case top, <code>dpad_stick</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/gripd_case_top_dpad_stick.webp" alt="GripD case top for the D-pad stick on the plate and from below: support in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <td valign="top"><b>Green:</b> the recesses around the sticks and the scroll wheel, the areas behind the bumpers and the seat of the D-pad stick.<br><b>Red:</b> the four nut slots and their screw holes. Support in there is hard to get out.</td>
  </tr>
</table>

### Parts

<table>
  <tr>
    <th width="50%">Sticks</th>
    <th width="50%"><code>StickL_Xbox_cap</code></th>
  </tr>
  <tr>
    <td><img src="../media/supports/stick.webp" alt="Stick on the plate and from below: support in green, blocked areas in red" width="100%"></td>
    <td><img src="../media/supports/stick_xbox_cap.webp" alt="Xbox cap stick on the plate and from below: support in green, blocked areas in red" width="100%"></td>
  </tr>
  <tr>
    <td valign="top"><b>Green:</b> the ring around the shaft hole. The rim stands on the plate.<br><b>Red:</b> the bottom of the shaft hole. Keep it free, or the stick does not go on all the way.</td>
    <td valign="top">As the other sticks, plus the underside of the cap. The third view shows it. Use tree supports here.</td>
  </tr>
  <tr>
    <th width="50%">Scroll wheel holder</th>
    <th width="50%">Cable holder</th>
  </tr>
  <tr>
    <td><img src="../media/supports/scrollwheel_holder.webp" alt="Scroll wheel holder on the plate and from below: support in green" width="100%"></td>
    <td><img src="../media/supports/gripx_cable_holder.webp" alt="GripX cable holder on the plate and from below: support in green" width="100%"></td>
  </tr>
  <tr>
    <td valign="top">The underside of the two arms: paint these. The green block at the back is a support that is already in the model: snap it off after printing.</td>
    <td valign="top">The underside of the two arms and their hooks.</td>
  </tr>
</table>

The other sticks have the same areas as the first picture.

## PCB slot

The board sits on a 1 mm edge around the inside of the case bottom. That edge needs the supports: check that they reach it before you print, and clean it well afterwards.

## If a part does not fit

Print its `tight` or `loose` version, only that part; the case stays. The [tolerance table](../orca_slicer/README.md#start-with-default-reprint-only-what-does-not-fit) says which folder helps with which problem. The `tolerance_grids/` projects put all versions of a part on one plate.

Next: [assembly guide](assembly-guide-gripx-gripd.md).
