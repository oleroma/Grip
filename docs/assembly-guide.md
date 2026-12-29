# Assembly guide: GripV standard (draft)

[Hollow GripV instead](assembly-guide-gripv-hollow.md)




https://github.com/user-attachments/assets/512cd9e0-0f4c-46ed-b1a9-3d4094917f97




## Before you start

- **Printed parts:** everything on the [print list](../orca_slicer/README.md) for GripV with the standard case, from the `default` tolerance folders.
- **Hardware:** Alpakka electronics, battery, four M2.5 DIN 912 screws and nuts, a 2 mm hex key. See the [bill of materials](bom.md).

### When a part is tight or loose

Most fits come in three versions, `tight`, `default` and `loose`, in separate folders. If a part does not fit, reprint **only that part** from the neighbouring folder; the case stays. The table in [Tolerances](../orca_slicer/README.md#start-with-default-reprint-only-what-does-not-fit) says which folder to use for each problem.

## 1. Clean the prints

- Remove all supports and brims. The PCB slot ledge, the trigger openings in the case bottom and the button holes in the case top need to be clean and smooth.
- The PCB slot supports should come off in one piece if you printed them with a solid interface ([printing guide](print-guide.md#pcb-slot)).
- On the case top, look for leftover support above R1 and L1.
- Remove stringing, and any elephant's foot on parts that slide (button shafts, triggers, bumpers).

**Check:** slide a button shaft, a trigger and a cap into place and take them out again. Do not sand a part to make it fit before you have tried the next tolerance folder.

## 2. Nuts and nut locks into the case top

Turn the case top upside down.

1. Drop a nut into each of the four slots and push it sideways until it sits over the screw hole.
2. Push a nut lock into the slot next to it, so the nut stays there.

Take your time: PLA can twist or bend while a nut is pressed in.

**Check:** you can see through each nut into the screw hole.

## 3. Bumpers into the case top

Push L1 and R1 straight into the case top, with the round stem in its seat.

**Check:** each bumper moves freely and does not catch on the case edge.

## 4. Button shafts and capacitive part into the case top

Slide the shafts into their holes from the inside, without their caps. The collar on the shaft keeps it from going through. Every button uses the same shaft, `button_D.stl`.

The capacitive knob also goes in from the inside, in the middle of the face buttons. The plate surrounds the face buttons and has to be in before their caps (*unverified*).

If your top takes the D-pad stick (`case_top_dpad_stick_…`), its six pieces (`parts/dpad_stick/`) replace the D-pad shafts and caps. The stick comes up through the case top and carries the cap. Under it, the rocker presses the four D-pad switches and pivots on the ball, which sits in the ball support. The rocker support goes under the rocker. The order to put them together is not written up yet.

**Check:** each shaft slides freely without catching, and does not wobble.

| If | Then |
| --- | --- |
| a shaft sticks | print it and its caps from `buttons/loose/` |
| a shaft wobbles | print it and its caps from `buttons/tight/` |

## 5. Triggers into the case bottom

L2, R2, L4 and R4 have no hinge and no screw: each slides along an arc in its opening. Put them in **from the inside, before the board**. They do not fit from the outside, and the board covers the way in.

**Check:** each trigger slides along its whole path without rubbing, and does not rattle.

| If | Then |
| --- | --- |
| a trigger rubs or sticks | print it from `triggers/loose/` |
| a trigger rattles | print it from `triggers/tight/` |

## 6. Board into the case bottom

Lower the board into its slot. It rests on a ledge around its edge. If you use the cable holder, it goes into the USB opening with the cable now (*unverified*).

**Check:**

- The board sits flat on the ledge all round. Do not press it in hard.
- Each trigger clicks its switch after a little free travel, and does not click on its own.

| If | Then |
| --- | --- |
| a trigger has a lot of free play before it clicks | print it from `press_tight/` |
| a trigger clicks by itself or has no travel | print it from `press_loose/` |

## 7. Scroll wheel

It only goes together in this order:

1. Snap the printed support off the holder: the bent plate under it. Bend it to and fro until it breaks.
2. Put the wheel into its holder, off the board.
3. Push the core into the encoder on the board, to the left until it stops.
4. Slide the holder with the wheel in over the edge of the board, not from above.
5. Push the core back to the right, into the wheel.

**Check:** the wheel turns freely without wobbling.

## 8. Sticks

Push each stick straight onto its joystick until it is fully seated. This has to happen now: a stick does not fit through the hole of the closed case.

Both holes are the same, so any two sticks work. There are 12 shapes, and each comes with a maximum tilt of 10°, 12°, 14°, 16°, 18° or 20°. The more tilt, the thinner the neck.

The zip holds one stick: `circle/convex/icosahedron`, 18°. All others are in [`orca_slicer/GripV/parts/sticks/`](../orca_slicer/GripV/parts/sticks/), in the folder named under each picture. The number in the file name is the tilt.

**20°, the most tilt:**

<table>
  <tr>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_concave_grid_20_deg.webp" alt="circle/concave/grid" width="100%"><br><b>circle/concave/<br>grid</b><br>Round, curved in, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_concave_icosahedron_20_deg.webp" alt="circle/concave/icosahedron" width="100%"><br><b>circle/concave/<br>icosahedron</b><br>Round, curved in, triangles.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_concave_grid_20_deg.webp" alt="square/concave/grid" width="100%"><br><b>square/concave/<br>grid</b><br>Square, curved in, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_concave_icosahedron_20_deg.webp" alt="square/concave/icosahedron" width="100%"><br><b>square/concave/<br>icosahedron</b><br>Square, curved in, triangles.</td>
  </tr>
  <tr>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_convex_grid_20_deg.webp" alt="circle/convex/grid" width="100%"><br><b>circle/convex/<br>grid</b><br>Round, curved out, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_convex_icosahedron_20_deg.webp" alt="circle/convex/icosahedron" width="100%"><br><b>circle/convex/<br>icosahedron</b><br>Round, curved out, triangles.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_convex_grid_20_deg.webp" alt="square/convex/grid" width="100%"><br><b>square/convex/<br>grid</b><br>Square, curved out, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_convex_icosahedron_20_deg.webp" alt="square/convex/icosahedron" width="100%"><br><b>square/convex/<br>icosahedron</b><br>Square, curved out, triangles.</td>
  </tr>
  <tr>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_flat_grid_20_deg.webp" alt="circle/flat/grid" width="100%"><br><b>circle/flat/<br>grid</b><br>Round, flat, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_flat_icosahedron_20_deg.webp" alt="circle/flat/icosahedron" width="100%"><br><b>circle/flat/<br>icosahedron</b><br>Round, flat, triangles.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_flat_grid_20_deg.webp" alt="square/flat/grid" width="100%"><br><b>square/flat/<br>grid</b><br>Square, flat, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_flat_icosahedron_20_deg.webp" alt="square/flat/icosahedron" width="100%"><br><b>square/flat/<br>icosahedron</b><br>Square, flat, triangles.</td>
  </tr>
</table>

**10°, the least tilt:**

<table>
  <tr>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_concave_grid_10_deg.webp" alt="circle/concave/grid" width="100%"><br><b>circle/concave/<br>grid</b><br>Round, curved in, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_concave_icosahedron_10_deg.webp" alt="circle/concave/icosahedron" width="100%"><br><b>circle/concave/<br>icosahedron</b><br>Round, curved in, triangles.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_concave_grid_10_deg.webp" alt="square/concave/grid" width="100%"><br><b>square/concave/<br>grid</b><br>Square, curved in, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_concave_icosahedron_10_deg.webp" alt="square/concave/icosahedron" width="100%"><br><b>square/concave/<br>icosahedron</b><br>Square, curved in, triangles.</td>
  </tr>
  <tr>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_convex_grid_10_deg.webp" alt="circle/convex/grid" width="100%"><br><b>circle/convex/<br>grid</b><br>Round, curved out, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_convex_icosahedron_10_deg.webp" alt="circle/convex/icosahedron" width="100%"><br><b>circle/convex/<br>icosahedron</b><br>Round, curved out, triangles.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_convex_grid_10_deg.webp" alt="square/convex/grid" width="100%"><br><b>square/convex/<br>grid</b><br>Square, curved out, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_convex_icosahedron_10_deg.webp" alt="square/convex/icosahedron" width="100%"><br><b>square/convex/<br>icosahedron</b><br>Square, curved out, triangles.</td>
  </tr>
  <tr>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_flat_grid_10_deg.webp" alt="circle/flat/grid" width="100%"><br><b>circle/flat/<br>grid</b><br>Round, flat, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_circle_flat_icosahedron_10_deg.webp" alt="circle/flat/icosahedron" width="100%"><br><b>circle/flat/<br>icosahedron</b><br>Round, flat, triangles.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_flat_grid_10_deg.webp" alt="square/flat/grid" width="100%"><br><b>square/flat/<br>grid</b><br>Square, flat, grid.</td>
    <td width="25%" align="center" valign="top"><img src="../media/sticks/gripv/stick_square_flat_icosahedron_10_deg.webp" alt="square/flat/icosahedron" width="100%"><br><b>square/flat/<br>icosahedron</b><br>Square, flat, triangles.</td>
  </tr>
</table>

**Check:** the stick sits firmly.

## 9. Pins, case top and screws

1. Push the two pins into their holes in the case bottom, one on each side.
2. Lower the case top onto the bottom, so the pins go into their holes. The shafts and bumpers are loose until then: keep them in place while you turn the top over. If it does not close, something is out of place; do not force it.
3. Put the screws in from below: the two 12 mm ones at the front, the two 25 mm ones at the back. Tighten until the halves meet, and stop there.

**Check:** the seam is closed all round, both sticks reach full tilt, and the triggers, bumpers and scroll wheel move. If something got stiffer when you tightened the screws, loosen them a little.

| If | Then |
| --- | --- |
| a bumper has a lot of free play before it clicks | print it from `press_tight/` |
| a bumper clicks by itself or has no travel | print it from `press_loose/` |
| a bumper sticks or moves stiffly on its stem | print it from `stem_loose/` |
| a bumper wobbles on its stem | print it from `stem_tight/` |

## 10. Battery and cover

Plug the battery into the board, put it into the compartment in the case bottom and slide the cover on until it snaps in.

**Check:** the cover sits flush and does not press on the battery or pinch the wire.

## 11. Caps

Caps go on last, because only a closed case gives something to press against. Pressing a cap straight down is very hard. Instead:

1. Tilt the cap and hook it onto one notch of the shaft.
2. Press it down and sideways until the second notch snaps in.

- Face buttons: `triangle` top, `circle` right, `cross` bottom, `square` left.
- D-pad: four `dpad` caps, each turned to its side. Select: four `select`. Home: one `home`.

**Check:** each cap stays on when you pull lightly, and the button presses and comes back.

| If | Then |
| --- | --- |
| a cap falls off | print it from `cap_tight/`, in the same folder as its shaft |
| a cap does not go on, or cracks | print it from `cap_loose/` |

Caps belong to their shaft: a cap from `buttons/loose/` is made for the shaft from `buttons/loose/`.

## Tell us how it went

Every fit report helps tune the `default` tolerances: [open a fit report](https://github.com/oleroma/Grip/issues/new?template=fit-report.yml). Name the folders you printed, for example `buttons/default/cap_tight`.
