# Compatibility

Statuses: **Tested** (run while building this skill), **Documented, not tested** (from documentation),
**Conceptual** (reasoned, not run or documented).

## Environment used

Windows 11, CPU only, Blender 5.3.1 (four threads, Cycles CPU), Python 3.13.14, NumPy 2.5.5, Pillow 13.0.0.

## Matrix

| Item | Status | Notes |
|---|---|---|
| Blender 5.3.1: liquid data and mesh bake, headless | Tested | FLIP and APIC |
| Blender 5.3.1: smoke and fire data bake, noise bake | Tested | noise, mesh and particles need `cache_resumable` |
| Blender 5.3.1: `bake_all` with cache type `ALL` | Tested | one smoke scene with noise |
| Blender 5.3.1: diffusion viscosity and high viscosity solver | Tested | one pour and one drop scene |
| Blender 5.3.1: `time_scale`, real-gravity free fall | Tested | 16 cm drop, resolution 32 |
| Secondary spray, foam, bubble particles | Tested | baked and counted on one splash at resolution 48; not rendered |
| Surface tension above 0 | Tested | no effect at 2, 20 or 100; see fundamentals |
| Adaptive domain and outflow for gas | Tested | one smoke scene baked; not rendered |
| Guides, force fields, fractional obstacles | Documented, not tested | |
| `final` ladder tier, gas (128, noise x2) | Tested | 12 frames, 34 s of baking |
| `final` ladder tier, liquid (160, mesh x2) | Documented, not tested | largest liquid baked was 128 with mesh x2 |
| Motion blur with `use_speed_vectors` | Documented, not tested | the mesh bakes with it on; no blurred frame was rendered |
| Blender 4.2 LTS and other 4.x | Conceptual | scripts set `use_nodes` below 5.0; not run |
| GPU rendering of the results | Conceptual | all renders were CPU |
| 2D solver on Python 3.13, NumPy 2.5.5 | Tested | |
| 2D solver on Python 3.10 to 3.12, NumPy 1.x | Conceptual | no version-specific API used |
| Linux and macOS | Conceptual | CI runs the non-Blender tests on Ubuntu once published |

## Version notes (5.3.1, read from the running program)

- Operators: `bpy.ops.fluid.bake_data`, `bake_noise`, `bake_mesh`, `bake_particles`, `bake_guides`, `bake_all`
  and matching `free_*`, `pause_bake`, `preset_add`.
- Domain defaults: resolution 32, cache type `REPLAY`, volume format OpenVDB, CFL 2.0, time steps 1 to 4,
  FLIP ratio 0.97, `use_mesh` on for liquids. Scripted scenes should set all of these explicitly.
- `Material.use_nodes` and `World.use_nodes` are deprecated in 5.x and report removal in 6.0.
- Reading `cache_particle_format` prints an enum warning; it is harmless.
- Flow `subframes` is the interface's Sampling Substeps.
- On the original (unevaluated) object `domain_resolution` reads as zeros; read it from the evaluated object
  after a frame is set.

## Licences

Blender, including Mantaflow as shipped in it, is GPL software; files and renders you make with it are yours.
The scripts here are MIT and run inside Blender. Stam's GDC 2003 slides and paper have been circulated with a
patent notice for US 6,266,071; this repository's solver is an independent implementation, and anyone shipping
a commercial real-time product should make their own legal judgement.
