# Advanced techniques

What separates a directed fluid shot from a lucky bake.

## Art direction

- **Simulate the plate, not the scene.** A splash behind a product, a splash in front and a ground spill are
  three small domains with higher effective resolution and three sets of dials, not one large one.
- **Hidden geometry does the directing.** Invisible lips, chutes, baffles and a rotated floor put liquid where
  the frame needs it and survive resolution changes better than velocity tweaks.
- **Cheat the camera side.** Only the silhouette and the lit face read. Keep the collision proxy simple and
  put detail where the key light and lens are.
- **Choose the hero frame, then time backwards.** A crown splash lives for a few frames. Bake, find the frame,
  then shift the drop's animation so it lands on the music or cut.
- **Reverse playback** turns dispersal into assembly. For liquid it must be a short, smooth motion, or the
  backwards gravity is obvious.
- **Time remap inside the sim, not the edit.** Re-bake at another `time_scale`; optical-flow retiming of
  splashes produces warping. Time Scale can be keyframed for a ramp; check the bake around the change.

## Detail without cost

| Need | Cheap route | Expensive route |
|---|---|---|
| finer smoke wisps | `use_noise` with `noise_scale` 2 | 2x base resolution |
| smoother liquid surface | `mesh_scale` 2 to 3 on the same data | 2x base resolution |
| spray at impact | secondary particles | resolution high enough for droplets |
| lively motion on a small grid | `vorticity` | resolution |
| more room without more cells | gas adaptive domain | larger fixed domain |

Noise adds detail that moves with the base flow; it does not change where the plume goes, and it cannot
repair a plume with the wrong shape.

## Rendering that sells the simulation

- Liquid: the surface is invisible without something to reflect and refract. Give it a large soft source and
  a narrow strip behind, a backdrop with a gradient, and IOR 1.333 for water or 1.47 to 1.5 for oils and
  syrups. Cycles needs enough transmission bounces or thick liquid goes black.
- Motion blur on liquid mesh needs `use_speed_vectors` at mesh bake and deformation motion blur in Cycles,
  because the topology changes every frame.
- Volumes: anisotropy above 0 brightens backlit smoke. Volume step size controls both noise and time.
- Render fluid and product as separate passes with holdouts when the grade will treat them differently.

## Compositing 2D plates

- Keep density in the dye and colour in the palette: the same bake can be recoloured by editing `colours`.
- Use the alpha export as a matte to reveal footage or a colour field, not only as a picture.
- Layer two runs with different seeds and scales for depth; blur the far one.
- Coverage is `1 - exp(-opacity * density)`, so thin dye stays soft-edged while cores stay solid.

## Verifying numerically

- Compare `stats` across tiers in `report.json`: liquid mesh vertex count and particle centroid show whether
  the draft moved like the preview.
- Volume loss: track particle count and centroid over frames; a steadily shrinking pool means the radius or
  resolution is wrong.
- For the 2D solver, `max_divergence` above 1e-5 or `dye_relative_error` above 1e-8 means a change broke the
  solver.

## When not to simulate

A still wisp of haze is a volume shader; a few hundred dust motes are particles; a slow ribbon of colour
behind type is often a noise-distorted gradient. Simulate when the fluid has to react: hit something, fill
something, or follow something.
