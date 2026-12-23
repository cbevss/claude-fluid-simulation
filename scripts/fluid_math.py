#!/usr/bin/env python3
"""Pure calculations for Mantaflow fluid domains: grid size, memory, time steps, scale and viscosity.

No third-party imports and no bpy, so it runs and is tested anywhere. Command line:
    python fluid_math.py estimate --size 2 2 3 --resolution 128 --type gas --noise 2
    python fluid_math.py substeps --size 1 1 1 --resolution 64 --speed 3 --fps 24
    python fluid_math.py physics --length 0.1 --speed 1 --viscosity 2e-3
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

GRAVITY = 9.81
CALIBRATION_FILE = Path(__file__).resolve().parent.parent / "templates" / "memory_calibration.json"


def grid_resolution(size, resolution_max: int) -> tuple[int, int, int]:
    """Cells per axis. The longest side gets resolution_max; others scale, round half up, floor 4."""
    if len(size) != 3 or min(size) <= 0:
        raise ValueError("size must be three positive lengths")
    if resolution_max < 6:
        raise ValueError("resolution must be at least 6 (Blender's hard minimum)")
    longest = max(size)
    return tuple(resolution_max if s == longest else max(int(s * resolution_max / longest + 0.5), 4)
                 for s in size)


def cell_count(res) -> int:
    return res[0] * res[1] * res[2]


def cell_size(size, resolution_max: int) -> float:
    """Edge of one voxel in scene units (metres at default unit scale)."""
    return max(size) / resolution_max


def resolution_for_feature(longest_side: float, feature: float, cells_across: int = 4) -> int:
    """Resolution Divisions needed so that a feature (jet, stream, gap) spans cells_across voxels."""
    if feature <= 0 or longest_side <= 0 or cells_across < 1:
        raise ValueError("lengths and cell count must be positive")
    return max(6, math.ceil(longest_side / feature * cells_across - 1e-9))


def substeps_needed(speed: float, size, resolution_max: int, fps: float,
                    time_scale: float = 1.0, cfl: float = 2.0) -> int:
    """Time steps per frame so that the fastest fluid moves at most `cfl` cells per step."""
    if fps <= 0 or cfl <= 0:
        raise ValueError("fps and cfl must be positive")
    cells_per_frame = speed * time_scale / fps / cell_size(size, resolution_max)
    return max(1, math.ceil(cells_per_frame / cfl - 1e-9))


def fall_time(height: float, gravity: float = GRAVITY) -> float:
    """Seconds for a drop to fall `height` metres from rest, ignoring drag."""
    if height < 0 or gravity <= 0:
        raise ValueError("height must be >= 0 and gravity > 0")
    return math.sqrt(2.0 * height / gravity)


def froude_time_scale(model_size: float, real_size: float) -> float:
    """Time Scale that makes a `model_size` domain move like a `real_size` one (Froude similarity).

    Gravity-driven motion takes time proportional to the square root of length, so a domain
    built at model_size must run sqrt(model_size / real_size) times as fast as real time.
    """
    if model_size <= 0 or real_size <= 0:
        raise ValueError("sizes must be positive")
    return math.sqrt(model_size / real_size)


def viscosity_fields(kinematic: float) -> tuple[float, int]:
    """(viscosity_base, viscosity_exponent) for a kinematic viscosity in m^2/s."""
    if not 0 < kinematic <= 10:
        raise ValueError("kinematic viscosity must be in (0, 10] m^2/s")
    exponent = min(10, max(0, -math.floor(math.log10(kinematic))))
    return round(kinematic * 10 ** exponent, 4), exponent


def reynolds(speed: float, length: float, kinematic: float) -> float:
    return speed * length / kinematic


def weber(speed: float, length: float, density: float = 1000.0, tension: float = 0.0728) -> float:
    """Inertia against surface tension; water in air is about 0.0728 N/m at 20 degrees C."""
    return density * speed * speed * length / tension


def load_calibration(path: Path = CALIBRATION_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def estimate(size, resolution_max: int, kind: str, noise: int = 0, mesh: int = 0,
             frames: int = 1, calibration: dict | None = None) -> dict:
    """Grid, voxel size and a measured-fit estimate of bake memory and cache size.

    kind is "gas" or "liquid"; noise and mesh are upres factors (0 = off).
    """
    if kind not in ("gas", "liquid"):
        raise ValueError("kind must be gas or liquid")
    cal = calibration or load_calibration()
    res = grid_resolution(size, resolution_max)
    cells = cell_count(res)
    fit = cal[kind]
    memory = fit["base_bytes_per_cell"] * cells
    disk_frame = fit["disk_bytes_per_cell_frame"] * cells
    if kind == "gas" and noise:
        high = cells * noise ** 3
        memory += cal["gas_noise"]["bytes_per_upres_cell"] * high + cal["gas_noise"]["fixed_bytes"]
        disk_frame += cal["gas_noise"]["disk_bytes_per_upres_cell_frame"] * high
    if kind == "liquid" and mesh:
        high = cells * mesh ** 3
        memory += cal["liquid_mesh"]["bytes_per_upres_cell"] * high + cal["liquid_mesh"]["fixed_bytes"]
        disk_frame += cal["liquid_mesh"]["disk_bytes_per_upres_cell_frame"] * high
    return {
        "resolution": list(res),
        "cells": cells,
        "cell_size": round(cell_size(size, resolution_max), 6),
        "solver_memory_mib": round(memory / 2 ** 20, 1),
        "process_memory_mib": round((memory + fit["process_base_bytes"]) / 2 ** 20, 1),
        "cache_mib": round(disk_frame * frames / 2 ** 20, 1),
        "frames": frames,
        "basis": cal["measured_on"],
    }


def max_resolution_for_memory(size, budget_mib: float, kind: str, noise: int = 0, mesh: int = 0,
                              calibration: dict | None = None) -> int:
    """Largest Resolution Divisions whose estimated solver memory fits the budget."""
    cal = calibration or load_calibration()
    low, high = 6, 10000
    if estimate(size, low, kind, noise, mesh, calibration=cal)["solver_memory_mib"] > budget_mib:
        raise ValueError("budget is too small even for the minimum resolution")
    while low < high:
        middle = (low + high + 1) // 2
        if estimate(size, middle, kind, noise, mesh, calibration=cal)["solver_memory_mib"] <= budget_mib:
            low = middle
        else:
            high = middle - 1
    return low


def scale_bake_time(sample_seconds: float, sample_resolution: int, target_resolution: int,
                    exponent: float = 3.5) -> float:
    """Extrapolate bake time. Cells grow as n^3; substeps add up to one more power when CFL-limited."""
    if sample_seconds <= 0 or sample_resolution <= 0 or target_resolution <= 0:
        raise ValueError("values must be positive")
    return sample_seconds * (target_resolution / sample_resolution) ** exponent


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Fluid domain calculations (no Blender needed).")
    sub = parser.add_subparsers(dest="command", required=True)

    def domain_args(p):
        p.add_argument("--size", type=float, nargs=3, required=True, metavar=("X", "Y", "Z"), help="domain size in metres")

    p = sub.add_parser("estimate", help="grid, voxel size, memory and cache size")
    domain_args(p)
    p.add_argument("--resolution", type=int, help="Resolution Divisions")
    p.add_argument("--feature", type=float, help="instead: size the grid so this thinnest feature (m) spans 4 voxels")
    p.add_argument("--budget-mib", type=float, help="instead: find the largest resolution fitting this solver memory")
    p.add_argument("--type", choices=("gas", "liquid"), default="gas")
    p.add_argument("--noise", type=int, default=0, help="gas noise upres factor")
    p.add_argument("--mesh", type=int, default=0, help="liquid mesh upres factor")
    p.add_argument("--frames", type=int, default=1)
    p = sub.add_parser("substeps", help="time steps per frame needed for a given speed")
    domain_args(p)
    p.add_argument("--resolution", type=int, required=True)
    p.add_argument("--speed", type=float, required=True, help="fastest fluid speed, m/s")
    p.add_argument("--fps", type=float, default=24.0)
    p.add_argument("--time-scale", type=float, default=1.0)
    p.add_argument("--cfl", type=float, default=2.0)
    p = sub.add_parser("physics", help="Reynolds and Weber numbers, viscosity fields, fall time")
    p.add_argument("--length", type=float, required=True, help="stream or object width, m")
    p.add_argument("--speed", type=float, required=True, help="m/s")
    p.add_argument("--viscosity", type=float, default=1.002e-6, help="kinematic, m^2/s")
    p.add_argument("--fall", type=float, help="drop height in metres")
    p.add_argument("--built-size", type=float, help="size the domain or prop is built at, m (default: --length)")
    p.add_argument("--real-size", type=float, help="size it should read as, m, to get a Time Scale")
    args = parser.parse_args(argv)

    try:
        if args.command == "estimate":
            resolution = args.resolution
            if args.feature is not None:
                resolution = resolution_for_feature(max(args.size), args.feature)
            if args.budget_mib:
                resolution = max_resolution_for_memory(args.size, args.budget_mib, args.type, args.noise, args.mesh)
            if not resolution:
                parser.error("give --resolution, --feature or --budget-mib")
            out = estimate(args.size, resolution, args.type, args.noise, args.mesh, args.frames)
            out["resolution_max"] = resolution
        elif args.command == "substeps":
            out = {
                "timesteps_needed": substeps_needed(args.speed, args.size, args.resolution, args.fps, args.time_scale, args.cfl),
                "cells_per_frame": round(args.speed * args.time_scale / args.fps / cell_size(args.size, args.resolution), 2),
                "cell_size": round(cell_size(args.size, args.resolution), 6),
            }
        else:
            base, exponent = viscosity_fields(args.viscosity)
            out = {
                "reynolds": round(reynolds(args.speed, args.length, args.viscosity), 3),
                "weber_water_surface_tension": round(weber(args.speed, args.length), 2),
                "viscosity_base": base,
                "viscosity_exponent": exponent,
            }
            if args.fall is not None:
                out["fall_time_s"] = round(fall_time(args.fall), 3)
            if args.real_size is not None:
                out["time_scale"] = round(froude_time_scale(args.built_size or args.length, args.real_size), 4)
    except (ValueError, OSError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
