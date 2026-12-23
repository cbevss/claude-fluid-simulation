# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-23

### Added

- Skill instructions for planning, baking, checking and directing liquid, smoke and fire in Blender's
  Mantaflow, and 2D fluid plates.
- `blender_fluid.py`: headless build, bake, verify and render from a JSON scene.
- `bake_blend.py`: lint, bake and check the fluid domain of an existing `.blend` into a copy.
- `fluid_math.py`: grid size, voxel size, memory and cache estimate, substeps, Froude time scale, viscosity
  fields; `calibrate_memory.py` to re-measure its coefficients.
- `stable_fluids.py`: staggered-grid NumPy solver with exact projection, vorticity confinement, obstacles,
  conservative dye transport, reverse playback and alpha output.
- `check_cache.py` (missing, empty and hollow frames), `fluid_config.py`, `make_preview.py`.
- Bake ladder, five 3D scene templates, including a vessel being filled, and three 2D scene templates.
- References on fundamentals, workflows, advanced techniques, troubleshooting, quality control,
  compatibility and sources.
- Basic, intermediate and advanced examples, tests and previews.
