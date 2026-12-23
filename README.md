<p align="center">
  <img src="assets/banner.svg" alt="Fluid Simulation: Liquids, smoke and fire you can direct and afford to bake" width="100%">
</p>

# Fluid Simulation

> With this skill, Claude can size, bake, verify and direct liquid, smoke and fire in Blender, and make 2D fluid plates for motion graphics.

[![Validate](https://github.com/cbevss/claude-fluid-simulation/actions/workflows/validate.yml/badge.svg)](https://github.com/cbevss/claude-fluid-simulation/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/cbevss/claude-fluid-simulation?sort=semver)](https://github.com/cbevss/claude-fluid-simulation/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-informational)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-8A63D2)](https://code.claude.com/docs/en/skills)

A fluid bake fails quietly: the domain is the wrong size, so water looks like syrup; a feature is thinner than a
voxel, so it vanishes; a setting is off, so the operator reports success and the render is empty. This skill
gives Claude the numbers to choose a grid and a time step before baking, scripts that bake headlessly and check
that the cache holds fluid, and a small NumPy solver for graphic fluid work that does not need 3D.

![Two coloured jets rising as curling plumes around a dark disc](assets/previews/ink-plume.webp)

Output of `scripts/stable_fluids.py` with `templates/ink_plume.json --scale 3` (NumPy 2.5.5), assembled by
`scripts/make_preview.py`.

## What it does

- Sizes Mantaflow domains: grid, voxel size, resolution from the thinnest feature, substeps, memory and cache
  estimates fitted to bakes measured with Blender 5.3.1.
- Sets scale and time: metres, real gravity, slow motion through Time Scale, Froude scaling for miniatures.
- Builds and bakes smoke, fire, splash, pour and glass-filling scenes from JSON, or bakes your own `.blend` into a copy with lint,
  cache checks and test renders.
- Covers emitters, effectors, both viscosity controls, meshing, noise and secondary particles.
- Renders 2D stable-fluids plates: ink plumes, stroke wipes, and shapes that assemble when played backwards,
  with straight alpha for compositing.

## Use cases

- A thick pour over a product for a food or cosmetics advert.
- A splash that has to peak on a music hit.
- Steam, smoke or a flame element behind a pack shot.
- A title card where colour flows into a brand mark.
- Working out why a bake is slow, leaks, or renders nothing.

## Install

Requires [Claude Code](https://code.claude.com/docs/en/setup). The commands use the [`skills` CLI](https://github.com/vercel-labs/skills), which needs Node.js 22.20 or newer.

Every project on this machine:

```bash
npx skills add cbevss/claude-fluid-simulation --agent claude-code --global --yes
```

One project (run in the project root):

```bash
npx skills add cbevss/claude-fluid-simulation --agent claude-code --yes
```

Without Node.js, clone the repository into your skills folder under the skill's name:

```bash
git clone https://github.com/cbevss/claude-fluid-simulation.git ~/.claude/skills/fluid-simulation
```

On Windows PowerShell use `git clone https://github.com/cbevss/claude-fluid-simulation.git "$HOME\.claude\skills\fluid-simulation"`. For a single project, clone into `.claude/skills/fluid-simulation` inside it.

Start a new Claude Code session, or run `/reload-skills`, then type `/fluid-simulation`.

To update: `npx skills update fluid-simulation --global`. To remove: `npx skills remove fluid-simulation --global --agent claude-code`.

To install the whole collection, see [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Use

Claude loads the skill when a request matches its description, or call it with `/fluid-simulation` followed by
the task.

```text
/fluid-simulation honey pouring onto a jar lid, 2 seconds at 24 fps, shot as if at 96 fps
My water sim looks like slow jelly. The domain is 8 units wide and the glass is meant to be 12 cm tall.
How high can I push the resolution on a 16 GB machine for a 2 x 2 x 3 m smoke domain with noise?
I turned on noise and now the smoke renders completely empty. Here is shot_04.blend.
Make a 1920x1080 alpha animation where drifting colour assembles into our ring logo over 3 seconds.
Set up a flame for a fictional camp stove advert and bake a preview.
The liquid leaks through the walls of the vessel on frame 30. Fix it.
```

## Example output

All images below were produced here by the scripts in this repository.

![Smoke plume, flame, two frames of a water splash and two of a glass being filled, rendered from scripted Mantaflow bakes](assets/previews/blender-gallery.jpg)

`scripts/blender_fluid.py` with the smoke, fire, splash and glass-fill templates at the draft tier (smoke with a 2x noise
pass); Blender 5.3.1, Cycles CPU, 640x360, sheet by `scripts/make_preview.py`.

![The same pour with no viscosity, diffusion only, and the high viscosity solver at two strengths](assets/previews/viscosity.jpg)

The same pour (`templates/viscous_pour.json`, resolution 48, frame 24) with only the viscosity settings changed.
Diffusion calms the liquid; the high viscosity solver is what makes it mound and hold.

![A ring, bar and dot assembling out of drifting colour](assets/previews/ring-reveal.webp)

`templates/ring_reveal.json` stirred and written in reverse.

![Four frames of a two-colour stroke sweeping across a cream background](assets/previews/stroke-wipe.png)

`templates/stroke_wipe.json`.

The estimator, for the glass-fill domain (13 x 13 x 20 cm) at resolution 64 with a 2x mesh and 30 frames:

```json
{"resolution": [42, 42, 64], "cells": 112896, "cell_size": 0.003125,
 "solver_memory_mib": 140.7, "process_memory_mib": 375.6, "cache_mib": 28.1}
```

(abridged). That bake, which was not part of the fit, peaked at 366 MiB and wrote 53 MiB of cache: memory was close,
cache was nearly double, because the glass ends fuller than the scene used for the fit.

## Compatibility

| Item | Status |
|---|---|
| Blender 5.3.1 headless bakes (liquid, smoke, fire, noise, mesh, spray, foam and bubbles) on Windows 11, CPU | Tested |
| Surface tension in Blender 5.3.1 | Tested: the setting had no effect |
| 2D solver and helpers: Python 3.13.14, NumPy 2.5.5, Pillow 13.0.0 | Tested |
| Guides, force fields, fractional obstacles, liquid at the final ladder tier | Documented, not tested |
| Blender 4.x, Linux, macOS, Python 3.10 to 3.12 for the Blender and 2D scripts | Conceptual |

The full matrix is in [references/compatibility.md](references/compatibility.md).

## Requirements

To use the guidance: nothing beyond Claude Code.

To run the scripts:

- Blender 5.3 for `blender_fluid.py`, `bake_blend.py` and `calibrate_memory.py`, on `PATH` as `blender` (or
  pass the full path when running it).
- Python 3.10 or newer; `numpy` and `pillow` for `stable_fluids.py`; `pillow` for `make_preview.py`.
- The estimator, configuration checker and cache checker use the standard library only.

## Repository structure

```text
SKILL.md                 instructions Claude follows
references/              fundamentals, workflows, advanced techniques, troubleshooting, QC, compatibility, sources
scripts/
  blender_fluid.py       build, bake, check and render a JSON scene
  bake_blend.py          lint and bake an existing .blend into a copy
  fluid_math.py          grid, memory, substeps, scale and viscosity calculations
  fluid_config.py        validate a scene and apply a bake ladder tier
  stable_fluids.py       2D NumPy solver and renderer
  check_cache.py         find missing or empty cache frames
  calibrate_memory.py    re-measure memory and cache coefficients
  make_preview.py        animated WebP and contact sheets
  validate.py            repository structure check
templates/               bake ladder, memory calibration, 3D and 2D scenes
examples/                basic, intermediate, advanced
tests/                   maths, solver, formats, command lines, real bakes
assets/                  banner and previews
```

## Testing and validation

```bash
python -m pip install -r tests/requirements.txt
python scripts/validate.py
python -m pytest tests -q
```

The tests check grid sizes against values read from Blender, the estimator and viscosity conversions, scene
validation at every ladder tier, the cache checker, and for the 2D solver: divergence after projection with and
without obstacles, dye conservation and bounds, determinism and output frames. `tests/test_blender.py` runs
real bakes: it checks that noise and secondary particle bakes are not empty and that a drop falls under real gravity at two time
scales. It is skipped when Blender is not found; set `FLUID_BLENDER` to the executable to run it.

Local result on 2026-12-23 (Windows 11, Python 3.13.14, Blender 5.3.1): 57 passed, 0 failed with Blender enabled;
without Blender 53 passed and 4 skipped. CI runs the validator and tests on Ubuntu without Blender, so the four bake
tests skip there.

Not tested: the items marked above, any non-Windows platform, and importing the alpha frames into a
compositing application.

## Troubleshooting

- **Smoke disappears when noise is on, spray is empty, or a pool has no floor:** the data bake must be resumable. The
  bundled scripts set it.
- **Surface tension does nothing:** it had no effect at any value in Blender 5.3.1; see the fundamentals reference.
- **Water looks thick or slow:** the domain is larger than the object it stands for, or Time Scale is below 1.
- **Honey still runs like water:** enable `use_viscosity`, not only `use_diffusion`.
- **Script fails but the shell says success:** add `--python-exit-code 1`.
- **Nothing changes after editing settings:** an old cache is being read; bake into a new folder.

More in [references/troubleshooting.md](references/troubleshooting.md).

## FAQ

**Does it need a GPU?** No. Mantaflow baking and everything shown here ran on the CPU.

**Can the 2D solver make liquids with a surface?** No. It moves dye through a gas-like flow. Use Mantaflow for
a liquid surface.

**Are the memory estimates exact?** No. They are a straight-line fit to bakes on one machine. Run
`calibrate_memory.py` on yours.

**Can I use my own scene?** Yes, with `bake_blend.py`. It saves a copy and leaves the opened file unchanged.

**Why is the preview different from the final?** Break-up, swirl and noise all depend on
voxel size. Approve shape at draft resolution.

## Known limitations

- The previews are low resolution; they show behaviour, not delivery quality.
- Secondary particles were baked and counted, not rendered. Guiding and force fields are described from documentation only.
- An inflow delivers more than its nominal rate (about 2.5 times in the glass template), so fills need a preview bake.
- The 2D solver is pure NumPy: fine for plates up to a few hundred cells a side, not for real-time use.
- Split dye transport conserves the total but smooths thin filaments over long runs.
- Estimates cover the simulation, not render memory.

## Related skills

- [volumetric-effects](https://github.com/cbevss/claude-volumetric-effects): fog, haze and light shafts without simulation.
- [particle-simulation](https://github.com/cbevss/claude-particle-simulation): dust, sparks, confetti and curl-noise particles.
- [blender-physics-simulation](https://github.com/cbevss/claude-blender-physics-simulation): rigid bodies, cloth and soft bodies.
- [destruction-simulation](https://github.com/cbevss/claude-destruction-simulation): fracture, debris and triggering.
- [render-optimisation](https://github.com/cbevss/claude-render-optimisation): render budgets and resumable sequences.

The collection hub is [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Contributing

Corrections with a primary source and reproducible reports are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

If this skill saves you time, a star helps other people find it.

## License

[MIT](LICENSE). No third-party assets are bundled; all scenes and images are generated by the code here.
