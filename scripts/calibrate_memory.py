#!/usr/bin/env python3
"""Measure bake memory and cache size on this machine and write the file fluid_math.py reads.

Each sample is a separate background Blender process, so peak memory is not carried over.
    python calibrate_memory.py --out my_calibration.json
    python calibrate_memory.py --blender /opt/blender/blender --out my_calibration.json

Peak resident memory of the whole process is fitted as base + bytes_per_cell * cells. The base is
background Blender with the small test scene; rendering is not included. Use resolutions large
enough that the simulation dominates, or the slope is noise.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE.parent / "templates"


def fit_line(xs, ys) -> tuple[float, float]:
    """Least-squares (slope, intercept). Needs at least two distinct x values."""
    if len(set(xs)) < 2:
        raise ValueError("fit needs at least two different sizes")
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    top = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    bottom = sum((x - mx) ** 2 for x in xs)
    return top / bottom, my - top / bottom * mx


def sample(blender: list[str], config: str, resolution: int, frames: int, sets: list[str], work: Path) -> dict:
    out = work / f"{Path(config).stem}_{resolution}_{len(list(work.iterdir()))}"
    command = [*blender, "-b", "-t", "4"] if len(blender) == 1 else list(blender)
    command += ["--python-exit-code", "1", "--python", str(HERE / "blender_fluid.py"), "--",
                "--config", str(TEMPLATES / config), "--tier", "preview", "--resolution", str(resolution),
                "--frames", "1", str(frames), "--out", str(out)]
    for item in sets:
        command += ["--set", item]
    done = subprocess.run(command, capture_output=True, text=True, errors="replace")
    report = out / "report.json"
    if done.returncode != 0 or not report.is_file():
        raise RuntimeError(f"Blender failed for {config} at {resolution}:\n{(done.stdout + done.stderr)[-2000:]}")
    data = json.loads(report.read_text(encoding="utf-8"))
    res = data["domain_resolution"]
    return {
        "resolution": resolution,
        "cells": res[0] * res[1] * res[2],
        "peak_memory": data["peak_memory_after_bake_bytes"],
        "cache_bytes": data["cache_bytes"],
        "frames": frames,
        "bake": data["bake"],
    }


def calibrate(blender: list[str], resolutions: dict[str, list[int]], upres_resolutions: list[int], frames: int) -> dict:
    work = Path(tempfile.mkdtemp(prefix="fluid-calibration-"))
    try:
        samples = {}
        for kind, config, off in (("gas", "smoke_plume.json", "use_noise=false"),
                                  ("liquid", "liquid_splash.json", "use_mesh=false")):
            samples[kind] = [sample(blender, config, r, frames, [off], work) for r in resolutions[kind]]
        for kind, config, on in (("gas_noise", "smoke_plume.json", ["use_noise=true", "noise_scale=2"]),
                                 ("liquid_mesh", "liquid_splash.json", ["use_mesh=true", "mesh_scale=2"])):
            samples[kind] = [sample(blender, config, r, frames, on, work) for r in upres_resolutions]
    finally:
        shutil.rmtree(work, ignore_errors=True)

    result = {}
    for kind in ("gas", "liquid"):
        rows = samples[kind]
        largest = max(rows, key=lambda r: r["cells"])
        slope, intercept = fit_line([r["cells"] for r in rows], [r["peak_memory"] for r in rows])
        result[kind] = {
            "process_base_bytes": round(intercept),
            "base_bytes_per_cell": round(slope, 1),
            "disk_bytes_per_cell_frame": round(largest["cache_bytes"] / largest["frames"] / largest["cells"], 2),
        }
    for kind, parent in (("gas_noise", "gas"), ("liquid_mesh", "liquid")):
        rows, base = samples[kind], result[parent]
        largest = max(rows, key=lambda r: r["cells"])
        extra = [r["peak_memory"] - base["process_base_bytes"] - base["base_bytes_per_cell"] * r["cells"] for r in rows]
        slope, intercept = fit_line([r["cells"] * 8 for r in rows], extra)
        disk = largest["cache_bytes"] / largest["frames"] - base["disk_bytes_per_cell_frame"] * largest["cells"]
        result[kind] = {
            "bytes_per_upres_cell": round(slope, 1),
            "fixed_bytes": round(max(0, intercept)),
            "disk_bytes_per_upres_cell_frame": round(max(0, disk) / (largest["cells"] * 8), 2),
        }
    result["samples"] = samples
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Measure fluid bake memory and cache size with headless Blender.")
    parser.add_argument("--out", required=True, help="calibration JSON to write")
    parser.add_argument("--blender", nargs="+", default=[os.environ.get("BLENDER") or shutil.which("blender") or "blender"],
                        help="Blender executable, or a wrapper command that already runs it in background")
    parser.add_argument("--gas-resolutions", type=int, nargs="+", default=[96, 128, 160])
    parser.add_argument("--liquid-resolutions", type=int, nargs="+", default=[64, 96, 128])
    parser.add_argument("--upres-resolutions", type=int, nargs="+", default=[64, 128],
                        help="base resolutions for the 2x noise and 2x mesh samples; at least two")
    parser.add_argument("--frames", type=int, default=12)
    parser.add_argument("--label", default="", help="text recorded as measured_on")
    args = parser.parse_args(argv)
    if len(args.blender) == 1 and not (shutil.which(args.blender[0]) or Path(args.blender[0]).is_file()):
        print("error: Blender not found; pass --blender or set BLENDER", file=sys.stderr)
        return 2
    try:
        sizes = {"gas": sorted(args.gas_resolutions), "liquid": sorted(args.liquid_resolutions)}
        result = calibrate(args.blender, sizes, sorted(args.upres_resolutions), args.frames)
    except (RuntimeError, OSError, KeyError, ValueError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    label = args.label or f"{platform.system()}, {args.frames} frames, resolutions {sizes}"
    result = {"measured_on": label, **result}
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "samples"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
