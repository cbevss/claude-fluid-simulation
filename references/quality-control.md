# Quality control

## Before baking

- [ ] Domain size in metres matches the thing it represents, or `time_scale` compensates.
- [ ] Scale applied on domain, flows and effectors (`bake_blend.py --lint-only` prints `LINT clean`).
- [ ] Thinnest feature that must read is at least 4 voxels.
- [ ] Collision walls at least 2 voxels thick.
- [ ] Estimated memory below two thirds of free RAM; estimated cache fits the disk.
- [ ] `timesteps_max` at least the `substeps` result for the fastest speed.
- [ ] Noise, mesh or secondary particles wanted: `cache_resumable` on.
- [ ] Cache folder is new for this variant and relative to the `.blend`.

## After baking

- [ ] `report.json` has `ok: true`.
- [ ] `check_cache.py` exits 0 for every part that was baked.
- [ ] `empty_on_last_frame` in the report is false, or the shot is meant to end empty.
- [ ] Liquid volume holds: particle count and pool level do not drift where nothing drains.
- [ ] Nothing clips the domain walls in camera view.
- [ ] No fluid visibly inside solid objects on the hero frames.

## Picture

- [ ] Fluid reads at delivery size and on a phone: silhouette first, detail second.
- [ ] No grid artefacts: stair steps, flat cut faces at borders, cubic blobs.
- [ ] Speed feels right for the size; checked against real footage of the same scale where possible.
- [ ] Highlights on liquid and fire hold detail (not clipped).
- [ ] Sequence played in full: no popping frames, no sudden change at a resumed bake boundary.
- [ ] Motion blur present or deliberately absent, consistently with the live or rendered plate.

## Deliverables

- [ ] Frames as PNG or EXR sequences, not only a compressed video.
- [ ] Alpha convention stated (the 2D solver writes straight alpha).
- [ ] The `.blend`, configuration JSON, tier and Blender version recorded so the bake can be repeated.

## Numeric thresholds used by the tests

| Check | Threshold |
|---|---|
| 2D maximum divergence after projection | below 1e-6 cells/frame |
| 2D dye total error (flux transport) | below 1e-10 relative |
| 2D dye range for a 0..1 input | above -1e-9, below 1.001 |
| Liquid free-fall distance over 8 frames | within 8% of the gravity formula |
