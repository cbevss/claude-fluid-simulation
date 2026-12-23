#!/usr/bin/env python3
"""Load, validate and tier a fluid scene configuration (the JSON files in templates/).

Pure Python; used by blender_fluid.py and testable without Blender.
    python fluid_config.py templates/smoke_plume.json --tier draft
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from pathlib import Path

LADDER_FILE = Path(__file__).resolve().parent.parent / "templates" / "bake_ladder.json"
SHAPES = ("cube", "sphere", "cylinder", "torus", "cup")
MATERIALS = ("obstacle", "glass")
FLOW_TYPES = ("SMOKE", "FIRE", "BOTH", "LIQUID")
BEHAVIOURS = ("INFLOW", "OUTFLOW", "GEOMETRY")


def _vector(value, label: str, positive: bool = False) -> None:
    if not (isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value)):
        raise ValueError(f"{label} must be a list of three numbers")
    if positive and min(value) <= 0:
        raise ValueError(f"{label} must be positive")


def cup_mesh(width: float, depth: float, height: float, wall: float, segments: int = 48):
    """(vertices, faces) of a closed, outward-facing, open-topped vessel centred on its bounding box.

    `wall` is the thickness of the side and of the base. A fluid solver needs that solid wall:
    a cylinder with its top deleted is a zero-thickness sheet and leaks.
    """
    if not 0 < 2 * wall < min(width, depth) or wall >= height:
        raise ValueError("cup wall must be positive and leave room inside")
    half = height / 2
    rings = ((width / 2, depth / 2, -half), (width / 2, depth / 2, half),
             (width / 2 - wall, depth / 2 - wall, half), (width / 2 - wall, depth / 2 - wall, wall - half))
    vertices = [(rx * math.cos(2 * math.pi * i / segments), ry * math.sin(2 * math.pi * i / segments), z)
                for rx, ry, z in rings for i in range(segments)]
    faces = [[ring * segments + i, ring * segments + (i + 1) % segments,
              (ring + 1) * segments + (i + 1) % segments, (ring + 1) * segments + i]
             for ring in range(3) for i in range(segments)]
    faces.append(list(range(segments - 1, -1, -1)))
    faces.append([3 * segments + i for i in range(segments)])
    return vertices, faces


def warnings(config: dict) -> list[str]:
    """Things that bake without an error but leak or vanish at this resolution."""
    voxel = max(config["domain"]["size"]) / config["domain"].get("settings", {}).get("resolution_max", 32)
    found = []
    for item in config.get("effectors", []):
        if item["shape"] == "cup" and item["wall"] < 2 * voxel:
            found.append(f"cup '{item['name']}': wall is {item['wall'] / voxel:.1f} voxels, needs at least 2")
    for item in config["flows"]:
        across = min(item["size"]) / voxel
        if across < 3:
            found.append(f"flow '{item['name']}': thinnest side is {across:.1f} voxels, aim for 4")
    return found


def validate(config: dict) -> dict:
    """Raise ValueError with a fixable message, or return the config unchanged."""
    for key in ("name", "type", "fps", "frames", "domain", "flows", "camera"):
        if key not in config:
            raise ValueError(f"missing key '{key}'")
    if config["type"] not in ("GAS", "LIQUID"):
        raise ValueError("type must be GAS or LIQUID")
    start, end = config["frames"]
    if start < 1 or end < start:
        raise ValueError("frames must be [start, end] with 1 <= start <= end")
    domain = config["domain"]
    _vector(domain.get("size"), "domain.size", positive=True)
    _vector(domain.get("location"), "domain.location")
    if not config["flows"]:
        raise ValueError("at least one flow object is required; without one the bake is empty")
    half = [s / 2 for s in domain["size"]]
    for kind in ("flows", "effectors"):
        for item in config.get(kind, []):
            label = f"{kind} '{item.get('name')}'"
            if item.get("shape") not in SHAPES:
                raise ValueError(f"{label}: shape must be one of {SHAPES}")
            _vector(item.get("size"), label + " size", positive=True)
            _vector(item.get("location"), label + " location")
            if item["shape"] == "cup":
                if not isinstance(item.get("wall"), (int, float)):
                    raise ValueError(f"{label}: a cup needs 'wall', its thickness in metres")
                cup_mesh(*item["size"], item["wall"])
            if item.get("material", "obstacle") not in MATERIALS:
                raise ValueError(f"{label}: material must be one of {MATERIALS}")
            inside = all(abs(item["location"][i] - domain["location"][i]) < half[i] + item["size"][i] / 2
                         for i in range(3))
            if not inside and "location" not in item.get("keyframes", {}):
                raise ValueError(f"{label}: entirely outside the domain, it would do nothing")
    for flow in config["flows"]:
        settings = flow.get("settings", {})
        flow_type = settings.get("flow_type")
        if flow_type not in FLOW_TYPES:
            raise ValueError(f"flow '{flow.get('name')}': flow_type must be one of {FLOW_TYPES}")
        if (flow_type == "LIQUID") != (config["type"] == "LIQUID"):
            raise ValueError(f"flow '{flow.get('name')}': {flow_type} flow in a {config['type']} domain")
        if settings.get("flow_behavior") not in BEHAVIOURS:
            raise ValueError(f"flow '{flow.get('name')}': flow_behavior must be one of {BEHAVIOURS}")
    return config


def tier_domain(step: dict, current_timesteps_max: int | None = None) -> dict:
    """Domain settings of a tier; a higher timesteps_max already chosen for the shot is kept."""
    values = dict(step["domain"])
    if current_timesteps_max is not None:
        values["timesteps_max"] = max(values.get("timesteps_max", 1), current_timesteps_max)
    return values


def apply_tier(config: dict, tier: str, ladder: dict | None = None) -> dict:
    """Return a copy with the ladder tier's resolution, upres and render settings applied."""
    ladder = ladder or json.loads(LADDER_FILE.read_text(encoding="utf-8"))
    kind = config["type"].lower()
    if tier not in ladder[kind]:
        raise ValueError(f"tier must be one of {sorted(ladder[kind])}")
    step = ladder[kind][tier]
    out = copy.deepcopy(config)
    settings = out["domain"].setdefault("settings", {})
    settings.update(tier_domain(step, settings.get("timesteps_max")))
    out["render"] = {**config.get("render", {}), **step["render"]}
    out["tier"] = tier
    return out


def load(path: str | Path, tier: str | None = None) -> dict:
    config = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    return apply_tier(config, tier) if tier else config


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate a fluid scene configuration and show a ladder tier.")
    parser.add_argument("config", help="scene JSON, e.g. templates/smoke_plume.json")
    parser.add_argument("--tier", choices=("preview", "draft", "final"), help="apply a bake ladder tier")
    args = parser.parse_args(argv)
    try:
        config = load(args.config, args.tier)
        print(json.dumps(config, indent=2))
        for text in warnings(config):
            print(f"warning: {text}", file=sys.stderr)
    except (ValueError, OSError, KeyError) as problem:
        print(f"error: {args.config}: {problem}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
