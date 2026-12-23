# Fundamentals

The numbers behind a fluid shot: grid, time, scale, material and cost. Use it to predict what a setting
will do before baking it.

## Two solvers, two jobs

| | Mantaflow in Blender | `scripts/stable_fluids.py` |
|---|---|---|
| Dimensions | 3D | 2D |
| Output | volumes, liquid mesh, particles, rendered with light | flat or alpha plates for motion graphics |
| Liquid surface | yes (FLIP or APIC particles) | no; it moves dye through a gas-like flow |
| Direction | emitters, obstacles, forces, guiding | every pixel: emitters on paths, masks, reverse playback |

Both solve incompressible flow: the velocity field has zero divergence, enforced each step by a pressure
solve. Gas moves density and heat through that field. Liquid in Mantaflow moves particles through it
and reconstructs a surface from them.

## Grid and voxel size

`Resolution Divisions` (`resolution_max`) is the cell count along the longest side of the domain. The other
axes are scaled to match, rounded half up, with at least 4 cells. Read back from Blender 5.3.1:

| Domain (m) | Resolution | Grid |
|---|---|---|
| 2.0 x 0.1 x 1.0 | 64 | 64 x 4 x 32 |
| 1.3 x 0.7 x 2.1 | 48 | 30 x 16 x 48 |
| 3.0 x 1.0 x 1.0 | 30 | 30 x 10 x 10 |

Voxel size = longest side / resolution. Detail smaller than about 3 to 4 voxels does not survive: a jet, a
gap or a stream thinner than that breaks up, leaks or vanishes. So choose resolution from the smallest thing
that must read:

    resolution = longest side / thinnest feature * 4

A 2 cm stream in a 30 cm domain needs 60. Shrinking the domain around the action is worth more than
raising resolution: halving the domain side at the same voxel size is one eighth of the cells.

Cells grow with the cube of resolution. When the flow is fast enough to need more substeps as cells shrink,
time grows closer to the fourth power.

## Time

Blender converts scene time to seconds through the frame rate, so a bake is in real time at any fps.
`Time Scale` (`time_scale`) multiplies how much simulated time passes per frame.

Measured in Blender 5.3.1 (a 16 cm drop, FLIP, resolution 32): 24 fps with `time_scale` 0.5 produced the
same particle centroids, frame for frame, as 48 fps with `time_scale` 1.0. Therefore:

| Effect wanted in a 24 fps edit | `time_scale` |
|---|---|
| real time | 1.0 |
| shot at 48 fps (half speed) | 0.5 |
| shot at 96 fps (quarter speed) | 0.25 |
| shot at 240 fps (tenth speed) | 0.1 |

The same drop followed g dt^2 k(k+1)/2, where k is the number of frames after the first and
dt = time_scale / fps. That is free fall under 9.81 m/s^2 integrated one step per frame: **the domain is
in metres and gravity is real**. Repeated in a 3 m and a 0.3 m domain, the fall matched within 1% and 10%.

### Substeps

With adaptive time steps on, the solver splits a frame so that fluid moves at most `CFL Number` cells per
step, between `timesteps_min` and `timesteps_max`. If the flow needs more than the maximum, it takes larger
steps than the CFL asks for, which shows as fluid passing through thin obstacles or breaking into dots.

    cells per frame = speed * time_scale / fps / voxel size
    substeps needed = ceil(cells per frame / CFL)

`python scripts/fluid_math.py substeps --size 1 1 1 --resolution 64 --speed 3 --fps 24` gives 4 at the
default CFL of 2. Defaults in 5.3.1: CFL 2.0, minimum 1, maximum 4.

Moving emitters and obstacles also need `subframes` (Sampling Substeps) on the flow or effector, or they
leave a row of separate blobs.

## Scale

Small water looks small because it falls its own height quickly and forms few, large droplets. A domain
built at the wrong size reads as a toy or as syrup.

- Model at true size where possible.
- If the domain must be a different size from the thing it represents, gravity-driven motion scales with
  the square root of length (Froude similarity): `time_scale = sqrt(built size / represented size)`.
  A 1 m domain standing in for a 4 m wave runs at `time_scale` 0.5; a 1 m domain standing in for a 10 cm
  splash runs at 3.16.
- Froude scaling corrects gravity-driven motion only. Viscosity and surface tension do not follow the same rule, so
  retune them by eye when the domain is not at true size. Droplet size still comes from voxel
  size, so a miniature cannot show finer droplets than its resolution allows.

## Material numbers

Kinematic viscosity, m^2/s, with the preset values from the Blender manual:

| Liquid | `viscosity_base` | `viscosity_exponent` | kinematic |
|---|---|---|---|
| Water, 20 C | 1.002 | 6 | 1.002e-6 |
| Oil SAE 50 | 5.0 | 5 | 5e-5 |
| Honey | 2.0 | 3 | 2e-3 |
| Chocolate syrup | 3.0 | 3 | 3e-3 |
| Ketchup | 1.0 | 1 | 1e-1 |

Value = base x 10^-exponent. These feed the **Diffusion** option (`use_diffusion`).
Mantaflow divides it by the longest domain side squared, so the number is meant to hold at any domain size. Reading the source, the step it is multiplied by is in
solver time (2.5 units per second), not seconds, so expect more damping than the physical value; this was not measured.

Blender has a second, separate control: the **high viscosity solver** (`use_viscosity`, `viscosity_value`,
0 to 10, not a physical unit). They do very different amounts of work. The same falling blob at resolution
32, frame 20, radius containing 95% of particles:

| Setting | Spread radius (m) | Data bake |
|---|---|---|
| no viscosity | 0.65 | 0.6 s |
| diffusion, honey preset (2e-3) | 0.57 | 0.9 s |
| solver, `viscosity_value` 0.3 | 0.27 | 3.5 s |
| solver, `viscosity_value` 2.0 | 0.08 | 2.5 s |

Diffusion calms splashing and smooths the sheet, but the liquid still runs out flat. For honey, cream or gel
that mounds and holds a shape, use the high viscosity solver and tune it by eye: the repository README shows
the same pour with all four settings. These figures are one test scene, not a calibration.

The solver setting held up across resolution in that test: the same blob at `viscosity_value` 0.3 spread to 0.178 m at
resolution 32 and 0.184 m at 64. It costs far more there, 1.6 s against 27 s of data bake.

**Surface tension** (`surface_tension`, 0 to 100, default 0) is documented as a value in grid units, but had no
effect in Blender 5.3.1: a splash baked at 0, 2, 20 and 100 with Diffusion on, and a 3 cm scene at 0 and 100, gave
identical particle counts and centroids. The source agrees. The solver applies the term only when the liquid
level set is passed to the pressure solve, and Blender's liquid script does not pass it. Treat it as inert until a
test bake on your version shows otherwise.

Useful dimensionless checks (`fluid_math.py physics`):

- Reynolds number Re = speed x width / kinematic viscosity. Low values pour as a smooth rope; high values
  break up and turbulate. A grid adds its own smoothing, so very high Re is never resolved.
- Weber number We = density x speed^2 x width / surface tension. Large values mean inertia beats surface
  tension and a splash throws droplets (water surface tension is about 0.0728 N/m at 20 C).

## FLIP, APIC and particles

- FLIP keeps particle velocities and adds only the grid's change, so it keeps splashes and can be noisy.
  `flip_ratio` 0.97 is the default; lower values blend towards PIC, which is calmer and more damped.
- APIC is described by the manual as more stable and better at preserving swirls. Prefer it for pours,
  viscous liquids and vortices; prefer FLIP for violent splashes.
- `particle_radius` (grid units): raise it if liquid disappears, lower it if volume grows.
- `particle_number` sets particle density per cell; more particles cost memory and reduce holes.

## Gas controls

| Property | Meaning |
|---|---|
| `alpha` | buoyancy from smoke density; negative values sink (dry ice, cold vapour) |
| `beta` | buoyancy from heat, driven by each flow's `temperature` |
| `vorticity` | adds swirl lost to numerical smoothing; small values go a long way |
| `dissolve_speed` | frames for smoke to fade when `use_dissolve_smoke` is on |
| `burning_rate` | fuel consumption; higher means smaller flames |
| `flame_vorticity` | extra swirl in flames |
| `use_noise`, `noise_scale` | a second pass that adds fine turbulence on an upscaled grid without changing the base motion much |

## The 2D solver

Per step: emitters set velocity and add dye; buoyancy and vorticity confinement add force; pressure
projection removes divergence; velocity advects itself; projection again; dye is transported.

- Velocity sits on cell faces (a staggered grid), so the discrete divergence after projection is zero to
  solver precision, not merely small.
- Without obstacles the pressure solve is direct (FFT of the mirrored field). With obstacles it is
  conjugate gradient preconditioned by that same solve.
- Velocity advection is semi-Lagrangian with a MacCormack correction, reverting to first order where the
  correction would leave the range of the source values.
- Dye uses finite-volume fluxes with a slope limiter, so dye leaving one cell enters its neighbour and the
  total is conserved. Semi-Lagrangian dye (`--dye semilagrangian`) is cheaper but its total drifts.
- Vorticity confinement pushes along N x w, where N points towards stronger vorticity (Fedkiw, Stam and
  Jensen, 2001). It is a look control, not physics; too much turns the image into boiling noise.

Units are cells and frames: velocity 2.0 means two cells per frame. Doubling the grid needs double the
velocity for the same motion on screen; `--grid` does this scaling for you.
