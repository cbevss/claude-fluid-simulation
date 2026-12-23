# Intermediate: headless smoke and liquid bakes

Demonstrates the whole Mantaflow round trip without opening Blender: build from JSON, bake, check that the
cache holds fluid, render a still.

From the repository root:

```bash
blender -b -t 4 --python-exit-code 1 --python scripts/blender_fluid.py -- \
  --config templates/smoke_plume.json --tier preview --out out/smoke --render 36
blender -b -t 4 --python-exit-code 1 --python scripts/blender_fluid.py -- \
  --config templates/liquid_splash.json --tier preview --out out/splash --render 9
python scripts/check_cache.py out/splash/cache --frames 1 14 --need data mesh
```

Expected result: in each output folder a `.blend`, a `cache/` folder, `report.json` with `"ok": true` and a
480x270 PNG. The smoke report gives `domain_resolution` `[21, 21, 32]` (the 3 m side gets 32 cells). The cache
check exits 0.

The same baker works on a file you already have:

```bash
blender -b out/smoke/smoke_plume.blend -t 4 --python-exit-code 1 --python scripts/bake_blend.py -- \
  --tier preview --set use_noise=true --set noise_scale=2 --frames 1 16 --render 16 --out out/smoke_noise
```

Status: Tested with Blender 5.3.1 on Windows 11, CPU. Pixel values and bake times vary between machines.
