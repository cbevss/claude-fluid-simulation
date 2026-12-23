# Workflows

## 1. A simulated shot, start to finish

1. **Write the beat.** Which frame does the fluid have to hit the mark, fill the glass, leave the frame?
   What is the smallest detail the viewer must see, and how large is it on screen?
2. **Block with proxies.** Camera, product, and the fluid's envelope as simple shapes. Simulate only what
   the camera sees.
3. **Set the domain.** Real units, scale applied, as tight around the action as the motion allows. Close the
   borders that must hold fluid and open the ones it should leave through.
4. **Compute before baking.**
   `python scripts/fluid_math.py estimate --size X Y Z --resolution N --type liquid --mesh 2 --frames F`
   Use `--feature` in place of `--resolution` to size the grid from the thinnest detail. Then `substeps` with the fastest speed you expect (a free fall of height h arrives at sqrt(2 g h)).
5. **Preview bake** (resolution 32, `templates/bake_ladder.json`). Judge timing, path and volume only.
6. **Direct.** Change one thing per bake: emitter size, velocity, obstacle position, time scale. Keep a
   line of notes per bake with the value and the verdict.
7. **Draft bake** (64). Now judge shape, break-up and material. Behaviour changes with resolution: a preview
   is not a small copy of the final.
8. **Lock, then final.** Bake data once. For gas, bake noise; for liquid, bake mesh and then particles.
   These later passes can be redone without repeating the data bake.
9. **Verify the cache** with `scripts/check_cache.py`, render two or three frames, then the sequence.

Exit check for each bake: `report.json` says `ok`, the cache check passes, and a rendered frame from the
middle and the end shows fluid.

## 2. The bake ladder

| Tier | Gas | Liquid | Purpose |
|---|---|---|---|
| preview | 32, no noise | 32, mesh x1 | timing and staging |
| draft | 64, no noise | 64, mesh x2 | shape and material |
| final | 128, noise x2 | 160, mesh x2 | delivery |

The tier values are starting points in `templates/bake_ladder.json`. Change the final tier from the smallest
feature that must read, not from habit. Each step of 2x in resolution is 8x the cells and often more than
8x the time.

Estimating the final from the draft: `seconds x (final / draft)^3.5` is a planning figure. The bakes in
`templates/memory_calibration.json` gave exponents of 3.4 (liquid, 64 to 128) and 4.3 (gas, 96 to 160), so allow a
factor of two.
Bake a few frames at the final resolution before committing to a long range; the middle of a simulation,
where the grid is full, costs more than the start.

## 3. Smoke

1. Source inside the domain, at least 4 voxels wide. `surface_distance` about 1 and `volume_density` 1 gives a
   solid emitter.
2. Give it momentum (`use_initial_velocity`, `velocity_coord`) rather than relying on buoyancy when the
   shot needs a jet.
3. `alpha` and `beta` for rise, `vorticity` for swirl, `dissolve_speed` so the frame does not fill up.
4. Open the top border for a plume; closed borders make smoke pool at the ceiling.
5. Noise last. It cannot change the large motion, so approve the base first.
6. Shade with Principled Volume driven by the `density` attribute. Raise the multiplier rather than the
   emitter density when smoke renders thin. Light from behind or the side; front light flattens it.

Noise, mesh and secondary particles all read the data bake back, so make it resumable first
(`cache_resumable = True`); see troubleshooting. `blender_fluid.py` and `bake_blend.py` do this.

## 4. Fire

- Flow type `FIRE` or `BOTH`. Flame size follows `fuel_amount` and `burning_rate`.
- The flame is the `flame` grid. Drive emission strength and a colour ramp from it (the script's volume
  material does) or use Principled Volume's blackbody with the `temperature` grid.
- Keep emission modest: a clipped white core has no detail and cannot be recovered in grading.
- Smoke from fire reads against a dark, rim-lit background.
- Flames move fast. Watch `substeps`, and check motion blur in the render.

## 5. Liquid

| Beat | Setup |
|---|---|
| Splash from a falling object | animated effector with `subframes` 2 or more, pool as a `GEOMETRY` flow, FLIP |
| Falling drop | two `GEOMETRY` flows, the drop with an initial velocity |
| Pour | small `INFLOW` above the frame, APIC, animate `use_inflow` to cut it off |
| Filling a vessel | `templates/glass_fill.json`: a `cup` effector with a wall of at least 2 voxels; see below |
| Product in liquid | product as effector; a simplified closed proxy collides, the hero mesh renders |

Then mesh: `mesh_scale` 2, `mesh_particle_radius` about 2, a little `mesh_smoothen_pos`. A lumpy surface
means too few particles per meshed voxel (raise the mesh particle radius); a blobby one that eats detail
means the radius or smoothing is too high.

**Filling a vessel.** Work out the pour first: fill seconds = inner volume / (stream area x speed). A 20 mm stream
at 0.8 m/s is nominally 0.25 litres per second, but the template delivered about 2.5 times that, because the emitter
is refilled every step and rounded out to whole voxels. Use the sum for a first guess, then set the cut-off from a
preview. Then size the grid from the wall: `estimate --feature` with half the
wall thickness puts 8 voxels across the wall, with twice the wall it puts 2 across, which is the minimum. Cut the
stream by keyframing `use_inflow`, and leave the time it needs to fall and settle before the end frame.

Thin vessel walls leak. Make the collision proxy thicker than the visible glass and hide it from render.

## 6. Secondary spray, foam and bubbles

Enable after the liquid motion is approved (`use_spray_particles`, `use_foam_particles`,
`use_bubble_particles`), then bake particles. Lower the thresholds
(`sndparticle_potential_min_*`, `sndparticle_potential_max_*`) to mark more cells and emit more; raise them to emit less. Render them as small instanced spheres;
a shot sells spray at the crest and impact, not evenly.
A splash at resolution 48 with default thresholds held 10,795 spray, 56,290 foam and 55,006 bubble particles by
frame 14; thresholds of 0.5 to 2.0 roughly tripled foam and bubbles. The data bake must be resumable or all three
are empty.

## 7. Directing instead of hoping

- **Timing:** animate `use_inflow` and emitter position; offset the cache with `cache_frame_offset`; retime in
  the edit only as a last resort because it smears liquid.
- **Path:** hidden collision geometry (a chute, a lip, a shield) steers far more precisely than velocity.
- **Forces:** a wind or vortex force field limited through `force_collection` bends a plume on cue.
- **Containment:** an `OUTFLOW` object removes fluid that would pile up or cross the product.
- **Guides:** an effector of type `GUIDE` pushes the flow along its motion; bake guides before data.
- **Composite:** put the hero splash on its own plate with a holdout for the product, so either can be
  replaced without the other.

## 8. A 2D plate for motion graphics

1. Decide the last frame first. For a reveal, draw it as `initial` shapes and use `--reverse`.
2. Work at 192x108, then render with `--grid 384 216` (motion is rescaled with it) and `--scale` to
   delivery size.
3. Sweeps: move an emitter along keyframed `centre` positions with `velocity` pointing along the path.
4. Keep it legible: low `vorticity` and higher `damping` for brand marks; more of both for atmosphere.
5. Composite with `--alpha` (straight alpha). Colours are chosen in sRGB and mixed in linear light.
6. For a loop, render longer than needed and cross-dissolve the tail over the head in the edit; the solver
   does not produce periodic motion by itself.

## 9. Baking on another machine or later

- Save the `.blend` and keep the cache beside it with a relative `cache_directory` (`//cache`). Move both.
- `cache_resumable` adds disk use but lets a paused modular bake continue. It is required for noise,
  mesh and secondary particles in 5.3.1.
- Changing domain settings such as resolution invalidates the cache. Bake to a new folder per variant so an
  approved bake is never overwritten.
