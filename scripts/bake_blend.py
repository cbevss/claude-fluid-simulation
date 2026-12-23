"""Bake the fluid domain of an existing .blend headlessly, then check the result and render stills.

    blender -b scene.blend -t 4 --python-exit-code 1 --python bake_blend.py -- \
        --tier draft --cache cache_draft --render 24 --out out/draft

Settings changed here are saved to --save (a copy), never to the file that was opened.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blender_fluid  # noqa: E402
import check_cache  # noqa: E402
import fluid_config  # noqa: E402


def find_domain(name: str | None):
    domains = [o for o in bpy.context.scene.objects
               if any(m.type == "FLUID" and m.fluid_type == "DOMAIN" for m in o.modifiers)]
    if name:
        domains = [o for o in domains if o.name == name]
    if len(domains) != 1:
        raise RuntimeError(f"expected exactly one fluid domain, found {[o.name for o in domains]}; use --domain")
    modifier = next(m for m in domains[0].modifiers if m.type == "FLUID")
    return domains[0], modifier.domain_settings


def lint(domain) -> list[str]:
    """Scene problems that make a bake look wrong without raising an error."""
    problems = []
    if any(abs(s - 1.0) > 1e-4 for s in domain.scale):
        problems.append(f"domain '{domain.name}' has unapplied scale {tuple(round(s, 3) for s in domain.scale)}")
    flows = 0
    for obj in bpy.context.scene.objects:
        for modifier in obj.modifiers:
            if modifier.type == "FLUID" and modifier.fluid_type in ("FLOW", "EFFECTOR"):
                flows += modifier.fluid_type == "FLOW"
                if any(abs(s - 1.0) > 1e-4 for s in obj.scale):
                    problems.append(f"'{obj.name}' has unapplied scale; apply it before baking")
    if not flows:
        problems.append("no flow object: the bake will be empty")
    return problems


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Bake and check the fluid domain of the open .blend.")
    parser.add_argument("--out", help="output directory for the report, renders and saved copy (required to bake)")
    parser.add_argument("--domain", help="domain object name when there are several")
    parser.add_argument("--tier", choices=("preview", "draft", "final"), help="apply a bake ladder tier")
    parser.add_argument("--cache", default="cache", help="cache folder name inside --out")
    parser.add_argument("--frames", type=int, nargs=2, metavar=("START", "END"))
    parser.add_argument("--set", action="append", default=[], metavar="NAME=JSON", help="override a domain property")
    parser.add_argument("--render", type=int, nargs="*", default=[], metavar="FRAME")
    parser.add_argument("--save", default="baked.blend", help="file name of the saved copy inside --out")
    parser.add_argument("--lint-only", action="store_true", help="report scene problems without baking")
    args = parser.parse_args(argv)
    if not bpy.data.filepath:
        parser.error("open a .blend before --python: blender -b scene.blend --python bake_blend.py -- ...")

    domain, settings = find_domain(args.domain)
    problems = lint(domain)
    for problem in problems:
        print(f"LINT {problem}")
    if args.lint_only:
        if problems:
            raise RuntimeError(f"{len(problems)} problem(s) found")
        print("LINT clean")
        return

    if not args.out:
        parser.error("--out is required to bake")
    overrides = {}
    if args.tier:
        ladder = json.loads(fluid_config.LADDER_FILE.read_text(encoding="utf-8"))
        overrides.update(fluid_config.tier_domain(ladder[settings.domain_type.lower()][args.tier], settings.timesteps_max))
    for item in args.set:
        key, _, value = item.partition("=")
        overrides[key] = json.loads(value)

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.chdir(out)  # the noise pass writes waveletNoiseTile.bin into the working directory
    target = out / args.save
    if target.resolve() == Path(bpy.data.filepath).resolve():
        parser.error("--save would overwrite the input file")
    bpy.ops.wm.save_as_mainfile(filepath=str(target), copy=False, relative_remap=True)

    blender_fluid.set_properties(settings, overrides)
    if args.frames:
        settings.cache_frame_start, settings.cache_frame_end = args.frames
    start, end = settings.cache_frame_start, settings.cache_frame_end
    settings.cache_directory = "//" + args.cache
    bpy.ops.wm.save_mainfile()
    cache = out / args.cache
    blender_fluid.clear_cache(cache)

    timings = blender_fluid.bake(domain, settings)
    bpy.ops.wm.save_mainfile()
    need = ["data"] + [k for k, v in (("noise", "noise_s"), ("mesh", "mesh_s"), ("particles", "particles_s")) if v in timings]
    cache_report = check_cache.check(cache, start, end, need)
    scene = bpy.context.scene
    stats = [blender_fluid.fluid_stats(scene, domain, settings, f) for f in sorted({start, (start + end) // 2, end})]
    filled = any(blender_fluid.holds_fluid(s) for s in stats)
    report = {"tier": args.tier, "frames": [start, end], "bake": timings, "cache": cache_report,
              "lint": problems, "stats": stats, "renders": [], "empty_on_last_frame": not blender_fluid.holds_fluid(stats[-1]),
              "ok": filled and cache_report["ok"]}
    for frame in args.render:
        path = out / f"frame_{frame:04d}.png"
        options = {"width": scene.render.resolution_x, "height": scene.render.resolution_y, "samples": 32}
        if args.tier:
            options = ladder[settings.domain_type.lower()][args.tier]["render"]
        blender_fluid.render(scene, frame, path, options)
        report["renders"].append(path.name)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("FLUID_REPORT " + json.dumps(report))
    if not report["ok"]:
        raise RuntimeError("the cache is incomplete or holds no fluid on the first, middle and last frames")


if __name__ == "__main__":
    main()
