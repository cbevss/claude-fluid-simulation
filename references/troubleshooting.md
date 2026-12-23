# Troubleshooting

Symptom, cause, fix. Items marked (observed) were reproduced with Blender 5.3.1 while building this skill.

## Nothing appears

| Symptom | Cause | Fix |
|---|---|---|
| Smoke renders empty after adding noise; files in `cache/noise` are about 1 kB; the operator reports `FINISHED`; `check_cache.py --need noise` reports `hollow` (observed) | Modular cache with `cache_resumable` off: the noise pass has nothing to work from | Set `cache_resumable = True` before `bake_data`, or use cache type `ALL` with `bake_all`; then rebake data and noise |
| Spray, foam or bubbles bake with `FINISHED` but the systems hold no particles; files are about 0.7 kB (observed) | data bake not resumable | set `cache_resumable = True`, rebake data and particles |
| Liquid mesh floats: the layer against the floor and walls is missing and a pool looks like a thin wedge (observed) | data bake not resumable, although the particles are correct | set `cache_resumable = True`, rebake data and mesh |
| `surface_tension` changes nothing (observed) | the value does not reach the pressure solve in 5.3.1 | see fundamentals; use resolution, `particle_radius` and mesh smoothing |
| Turning noise on after the data bake gives an empty render (observed) | same cause; the data bake was not resumable | free and rebake data with `cache_resumable` on |
| Empty domain | no flow object, flow outside the domain, `use_inflow` off, or a frame outside `cache_frame_start`..`cache_frame_end` | `bake_blend.py --lint-only`, then check the frame range |
| Render in a new process shows no fluid | cache path not saved, absolute path from another machine, or cache type `REPLAY` never played | use `MODULAR` or `ALL`, a `//` relative path, save after setting it |
| Liquid disappears over time | stream or sheet thinner than the grid resolves; too few particles | raise resolution or emitter size; raise `particle_radius` slightly |
| Volume shader renders nothing | Principled Volume not reading the grid | attribute `density` (or the Density Attribute field), material on the domain object |

| The script stops with "is not a fluid cache" | `--out` already has a `cache` folder with other files in it | choose another `--out`; the scripts only delete folders that hold nothing but Mantaflow output |

## Wrong look

| Symptom | Cause | Fix |
|---|---|---|
| Liquid looks like syrup or slow motion | domain bigger than the thing it represents, or `time_scale` below 1 | build at true size, or set `time_scale = sqrt(built / represented)` |
| Water looks like a miniature | domain smaller than intended | same formula, giving a value below 1 |
| Fluid ignores the obstacle or passes through | unapplied scale, wall thinner than a voxel, or too few substeps | apply scale; thicken the collision proxy to 2 voxels; raise `timesteps_max`, add effector `subframes` |
| Separate blobs behind a fast emitter | one emission per frame | raise flow `subframes` |
| Stair-stepped liquid on a slope | voxelised obstacle | `use_fractions`, or higher resolution |
| Lumpy liquid surface | too few particles per mesh voxel | raise `mesh_particle_radius`, then `mesh_smoothen_pos` |
| Surface boils or flickers | mesh upres too high for the particle count; FLIP noise | lower `mesh_scale`, lower `flip_ratio`, or use APIC |
| Thick liquid calms down but still runs out flat (observed) | only `use_diffusion` is on | enable the high viscosity solver: `use_viscosity`, `viscosity_value` |
| Final does not match the approved preview | resolution changes break-up, vorticity and noise | approve shape at draft resolution, not preview |
| Smoke thin and grey | low volume density, flat lighting | raise the shader multiplier; light from side or behind |
| Fire is a white slab | emission too strong for the view transform | lower emission strength; check the histogram |
| Smoke piles up at a face | that border has collision on | open it in the domain's border settings |

## Baking and files

| Symptom | Cause | Fix |
|---|---|---|
| Bake time explodes | resolution, noise upres cubed, or many substeps | estimate first; lower `resolution_max`, crop the domain, use an adaptive domain for gas |
| Out of memory | cells x noise_scale^3 | `fluid_math.py estimate --budget-mib` gives the largest resolution that fits |
| A 25 MB `waveletNoiseTile.bin` appears in the project (observed) | the noise pass writes it into the working directory | run Blender from the output folder or `os.chdir` to it (the bundled scripts do); never commit it |
| Changing a setting changes nothing | stale cache | bake into a new folder |
| Some frames pop or vanish in the sequence | interrupted bake | `check_cache.py`, then rebake |
| Python bake script exits 0 although it failed | Blender ignores script errors by default | pass `--python-exit-code 1` |
| `bpy.ops.fluid.bake_data` fails on context | the domain is not the active object | set `view_layer.objects.active` and select it first |

## 2D solver

| Symptom | Cause | Fix |
|---|---|---|
| Image turns to speckled noise | `vorticity` too high | lower it; raise `damping` |
| Dye never moves far | velocity is in cells per frame and was tuned for a smaller grid | use `--grid`, which rescales motion |
| Blurry edges | many frames of numerical diffusion at low resolution | simulate on a finer grid rather than upscaling more |
| Scalloped trail behind a moving emitter | emitter moves far per substep | raise `substeps` |
| Grey fringe when composited | premultiplied or straight alpha mismatch | the PNGs are straight alpha; tell the editor so |
