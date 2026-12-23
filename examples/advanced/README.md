# Advanced: the two plates of a product commercial

A fictional syrup brand needs two elements: a thick pour over the product plinth, and a title card where
drifting colour assembles into the brand mark. Both are art-directed rather than left to chance.

## Plate 1: viscous pour (Blender)

Real scale (a 30 cm domain), APIC, both viscosity controls, a collision cylinder standing in for the product.

```bash
python scripts/fluid_math.py estimate --size 0.3 0.3 0.3 --resolution 56 --type liquid --mesh 2 --frames 30
blender -b -t 4 --python-exit-code 1 --python scripts/blender_fluid.py -- \
  --config templates/viscous_pour.json --tier preview --resolution 56 --out out/pour --render 14 30
python scripts/check_cache.py out/pour/cache --frames 1 30 --need data mesh
```

Decisions worth copying: estimate before baking; keep the nozzle at least four voxels wide (4 cm across
56 cells of 30 cm is 7.5 voxels); judge the pour from a preview bake before raising resolution, then look
again, because thin features and the visible viscosity change with voxel size.

## Plate 2: colour assembling into a mark (NumPy)

The mark is the starting state, stirred by seeded noise, and the frames are written backwards, so the last
frame is the clean artwork.

```bash
python scripts/stable_fluids.py --config templates/ring_reveal.json --grid 384 216 --scale 5 \
  --alpha --reverse --out out/reveal
```

This writes 72 straight-alpha 1920x1080 RGBA frames to composite over the pour plate or a brand colour. The
README preview was rendered at the template's own 192x108 grid, not at this size.

Status: the pour commands were run with Blender 5.3.1 (bake of 30 frames took 65 to 105 s of solver time in three
runs on four CPU threads). The reveal command was run with NumPy 2.5.5; see the repository README for its output.
Compositing the two plates in an editor was not tested.
