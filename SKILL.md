---
name: fluid-simulation
description: "Simulates liquid, smoke and fire: Blender Mantaflow domains, emitters, viscosity, meshing, noise, headless baking, memory estimates, and a NumPy 2D stable-fluids solver for ink and dye motion graphics. Use for splashes, pours, plumes, flames, fluid reveals, slow or toy-looking liquid, empty or exploding bakes. Not for rigid bodies or cloth (blender-physics-simulation), static fog (volumetric-effects), sparks (particle-simulation)."
license: MIT
compatibility: "Blender 5.3 for the 3D bake scripts (tested on 5.3.1). Python 3.10 or newer with NumPy and Pillow for the 2D solver; the estimator and checkers use the standard library only."
metadata:
  author: cbevss
  version: "1.0.0"
  collection: cinematic-production-skills
  category: simulation
---

# Fluid Simulation

Make Claude able to plan, bake, verify and direct fluid shots: liquids, smoke and fire in Blender's
Mantaflow, and stylised 2D fluid plates in NumPy. Core principle: **a fluid shot is directed by the domain,
the emitters and the clock, and afforded by resolution.** Compute the grid and the time steps before baking,
prove the cache holds fluid before rendering.

## Settle first

Inspect the project: Blender version, unit scale, existing domain and cache folder, frame rate, the camera,
and what hardware will bake. Then ask only what changes the plan:

1. What must the fluid do, and on which frame (hit, fill, reveal, dissipate)?
2. How big is the real thing it represents, and what is the smallest detail that must read?
3. Photographic (3D, lit) or graphic (flat colour, alpha plate)?
4. Real time or slow motion, and how long can baking take?

## Choose the approach

| Need | Use | Avoid |
|---|---|---|
| splash, pour, fill, photographic | Mantaflow liquid domain | one huge domain for the whole set |
| thick honey, cream, gel | liquid with the high viscosity solver | relying on diffusion values alone |
| smoke plume, steam jet, fire | Mantaflow gas domain | noise before the base motion is approved |
| ink, paint, colour reveal, wipe | `scripts/stable_fluids.py` | a 3D bake for a flat design |
| still haze or light shafts | a volume shader (volumetric-effects) | simulation |
| dust, sparks, confetti | particles (particle-simulation) | a gas domain |

## Workflow

1. **Scale and clock.** Domain in metres at the size it represents; else `time_scale = sqrt(built / real)`.
   Slow motion at 24 fps: `time_scale` 0.5 equals 48 fps, 0.25 equals 96 fps.
   Exit: the size and `time_scale` are written down.
2. **Grid.** `resolution = longest side / thinnest feature * 4` (`estimate --feature`). Run `fluid_math.py substeps`.
   Exit: memory fits, `timesteps_max` covers the fastest speed.
3. **Stage.** Emitters, effectors, borders, camera. Apply scale everywhere. Exit: `fluid_config.py` prints
   no warning (JSON scene) or `bake_blend.py -- --lint-only` prints `LINT clean` (existing `.blend`).
4. **Preview bake** at 32, or higher if step 2 needs it to resolve a wall or stream. Judge timing and path only. Exit: `report.json` says `ok`; a mid frame shows fluid.
5. **Direct.** One change per bake, with a note of value and verdict.
6. **Draft bake** at 64. Judge shape, break-up, material. Behaviour changes with resolution.
7. **Final bake**: data, then noise (gas) or mesh and particles (liquid). Exit: `check_cache.py` exits 0; it
   reports missing, empty and hollow parts.
8. **Render** two or three frames, then the sequence, as PNG or EXR. Exit: `references/quality-control.md`.

For 2D: decide the last frame, set emitters or initial shapes, iterate at 192x108, then `--grid`, `--scale`,
`--alpha`, and `--reverse` for assembly reveals.

## Rules and reasons

- **Domain units are metres and gravity is real.** A drop in a 5.3.1 bake fell at 9.81 m/s^2. A wrong size
  reads as a toy or as syrup.
- **Every second pass needs a resumable data bake.** With a modular cache and `cache_resumable` off, 5.3.1
  reports success but noise and spray, foam and bubble files are empty, and liquid meshes lose the layer
  touching the floor and walls. Set it before `bake_data`; the bundled scripts do.
- **Viscosity has two controls.** `use_diffusion` (physical kinematic viscosity) calms the flow;
  `use_viscosity` (0 to 10) is what makes it mound and hold.
- **`surface_tension` did nothing in 5.3.1**, from 0 to 100, with or without Diffusion. Do not plan a shot on it;
  shape droplets with resolution, `particle_radius` and mesh smoothing.
- **Vorticity and noise are grid dependent.** Retune at the resolution you will render.
- **An inflow delivers more than area x speed.** The glass template filled about 2.5 times faster. Time the
  cut-off from a preview bake.
- **Thinner than 3 to 4 voxels does not survive.** Thicken emitters and collision proxies, or shrink the domain.
- **Fast movers need `subframes`** on the flow or effector, and enough `timesteps_max`.
- **Relative cache path (`//cache`), new folder per variant.** Settings changes invalidate a cache.
- **Always `--python-exit-code 1`**, or a failed bake script exits 0.
- **Check the data, not the log.** An operator returning `FINISHED` does not mean the grid holds fluid.

## Failure, cause, fix

| Failure | Cause | Fix |
|---|---|---|
| empty noise or spray, or liquid mesh missing its floor | data bake not resumable | `cache_resumable = True`, rebake data and the pass |
| liquid looks like syrup | domain too large, or `time_scale` low | true size or Froude `time_scale` |
| liquid vanishes or leaks | feature or wall under a few voxels | raise resolution, thicken, `timesteps_max` |
| thick liquid runs out flat | only diffusion enabled | high viscosity solver |
| beads behind a moving emitter | no subframes | flow `subframes` |
| lumpy mesh | few particles per mesh cell | `mesh_particle_radius`, smoothing |
| final unlike preview | resolution changes behaviour | approve at draft |
| 2D image speckles | vorticity too high | lower it, add damping |

## Acceptance criteria

- `report.json` `ok` is true, `empty_on_last_frame` is false unless intended; `check_cache.py` exits 0 for data plus noise or mesh.
- The hero action happens on the intended frame.
- The thinnest required feature is at least 4 voxels; nothing clips the domain walls in view.
- No fluid inside solids on hero frames; no popping across the played sequence.
- 2D: `max_divergence` below 1e-6, `dye_relative_error` below 1e-10 in magnitude.

## Scripts

Paths use the installed skill folder. Outputs go to the project, not the skill.

```bash
# grid, voxel size, memory and cache estimate (or --feature / --budget-mib to size the grid)
python "${CLAUDE_SKILL_DIR}/scripts/fluid_math.py" estimate --size 2 2 3 --resolution 128 --type gas --noise 2 --frames 120
python "${CLAUDE_SKILL_DIR}/scripts/fluid_math.py" substeps --size 1 1 1 --resolution 64 --speed 3 --fps 24
python "${CLAUDE_SKILL_DIR}/scripts/fluid_math.py" physics --length 0.02 --speed 0.5 --viscosity 2e-3

# build from JSON, bake, verify, render
blender -b -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_fluid.py" -- \
  --config "${CLAUDE_SKILL_DIR}/templates/smoke_plume.json" --tier preview --out out/smoke --render 36

# bake a user's existing .blend into a copy, with lint and checks
blender -b shot.blend -t 4 --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/bake_blend.py" -- \
  --tier draft --out out/draft --render 24

python "${CLAUDE_SKILL_DIR}/scripts/check_cache.py" out/draft/cache --frames 1 48 --need data mesh

# 2D stable-fluids plate
python "${CLAUDE_SKILL_DIR}/scripts/stable_fluids.py" --config "${CLAUDE_SKILL_DIR}/templates/ring_reveal.json" \
  --out out/reveal --reverse --alpha --scale 5
python "${CLAUDE_SKILL_DIR}/scripts/make_preview.py" anim out/reveal --out out/reveal.webp

# re-measure memory and cache size on this machine
python "${CLAUDE_SKILL_DIR}/scripts/calibrate_memory.py" --out calibration.json
```

`fluid_config.py FILE --tier draft` validates a scene JSON, prints the tiered settings and warns about vessel walls
or streams that the grid cannot resolve. `--out` is owned by the scripts: they replace its `cache` folder.

## Read when

| File | Open when |
|---|---|
| `references/fundamentals.md` | choosing resolution, time scale, viscosity, solver settings or 2D parameters |
| `references/workflows.md` | building a smoke, fire, splash, pour or motion-graphics shot |
| `references/advanced-techniques.md` | art directing, adding detail cheaply, rendering and compositing |
| `references/troubleshooting.md` | a bake is empty, slow, leaking or looks wrong |
| `references/quality-control.md` | before baking and before delivery |
| `references/compatibility.md` | another Blender or Python version, or what was tested |
| `references/sources.md` | a claim needs checking against its source |
| `templates/bake_ladder.json` | setting preview, draft and final quality |
| `templates/smoke_plume.json`, `templates/fire_torch.json` | starting a gas scene |
| `templates/liquid_splash.json`, `templates/viscous_pour.json`, `templates/glass_fill.json` | starting a splash, a thick pour, or filling a vessel |
| `templates/ink_plume.json`, `templates/ring_reveal.json`, `templates/stroke_wipe.json` | starting a 2D plate |
| `examples/basic/README.md`, `examples/intermediate/README.md`, `examples/advanced/README.md` | a worked command sequence is wanted |

## Related skills

If a neighbour is not installed, say where the boundary is, give the basic approach and carry on.

- volumetric-effects: fog, haze, god rays and OpenVDB shading without simulation.
- particle-simulation: dust, sparks, confetti, emitters and curl noise.
- blender-physics-simulation: rigid bodies, cloth and soft bodies.
- destruction-simulation: fracture and debris.
- render-optimisation: render budgets, chunked rendering and resuming a sequence.
