# Hollow version (not released yet)

Kept for when the hollow GripV case is released. Not linked from the user guides.

Files: `orca_slicer/GripV/case_hollow/` (case bottom, tops, `case_middle_plate.stl`), project `GripV_case_hollow.3mf`. The hollow shells line up on pins of the middle plate, so the two printed alignment pins are not used.

Known gap: the "Case hollow" export does not turn on `screws hollow`, so the exported shells probably have no screw bosses.

## Printing

The hollow version has three parts: top case, bottom case and a middle plate that holds the PCB. It needs clean prints, because the geometry is intricate.

- Print as cleanly as possible, with as little stringing and warping as you can get, and make sure the parts stick well to the bed. Parts that warp will not assemble.
- Clean each part thoroughly and check the critical spots before assembly.
- **Middle plate:** use settings tuned for the best support contact quality. A solid support interface greatly improves it.
- **Bottom case:** the R2 and R4 triggers float above the bed. Use the **smallest support Z distance** and **normal or snug supports**, so the support top surface carries the R2/R4 shafts well.
- **Top case:** use **tree supports**. There are spots above R1/L1 where regular supports cannot be removed.
- **Screws:** the hollow case is designed to go together without screws, but the current middle plate may not give enough clamping force to hold the controller together on its own. Use the screws until this is confirmed with your print settings.

## Assembly

The hollow GripV case has three parts: the top shell, the bottom shell and a middle plate that holds the board ([printing guide](#printing)). What is different:

- The board sits in a pocket of the **middle plate**, and the plate clips into the shells.
- The shells line up on pins of the middle plate, so the two printed alignment pins are not used.
- **Screws are still recommended.** The case is designed to go together without screws, but the current middle plate may not clamp hard enough on its own. Note that the exported hollow shells probably have no screw holes yet; check yours before you buy screws.
- Parts that warped will not assemble. Clean each part thoroughly and check the critical spots before you start.

