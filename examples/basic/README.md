# Basic: a two-colour ink plume

Demonstrates the 2D stable-fluids solver: two jets, buoyancy, vorticity confinement, a disc obstacle and
conservative dye transport. No Blender needed.

From the repository root (needs NumPy and Pillow):

```bash
python scripts/stable_fluids.py --config templates/ink_plume.json --out out/ink
python scripts/make_preview.py anim out/ink --out out/ink.webp --every 3
```

The README preview is the same scene with `--scale 3` added to the first command.

Expected result: 96 PNG frames at 192x128 and `out/ink/report.json` in which `max_divergence` is below
1e-6 and the magnitude of `dye_relative_error` is below 1e-10. The animation shows the two plumes rising
and splitting around the disc.

Status: Tested with Python 3.13.14, NumPy 2.5.5, Pillow 13.0.0 on Windows 11.

To try next: set `vorticity` to 0 and compare. The plume heads lose their curls first.
