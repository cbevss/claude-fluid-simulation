"""Runs real headless bakes. Skipped unless Blender is available.

Set FLUID_BLENDER to the executable, or FLUID_BLENDER_CMD to a wrapper command (space separated)
that already adds -b. Otherwise `blender` is looked up on PATH.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GRAVITY = 9.81


def blender_command() -> list[str] | None:
    wrapper = os.environ.get("FLUID_BLENDER_CMD")
    if wrapper:
        return wrapper.split()
    exe = os.environ.get("FLUID_BLENDER") or shutil.which("blender")
    return [exe, "-b", "-t", "4"] if exe else None


pytestmark = pytest.mark.skipif(blender_command() is None, reason="Blender not available")


def bake(tmp_path: Path, config: str, *extra: str) -> dict:
    out = tmp_path / "bake"
    command = [*blender_command(), "--python-exit-code", "1", "--python", str(ROOT / "scripts" / "blender_fluid.py"),
               "--", "--config", str(config), "--out", str(out), *extra]
    done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=2700)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    return json.loads((out / "report.json").read_text(encoding="utf-8"))


def test_noise_bake_is_not_hollow(tmp_path):
    """Guards the resumable-cache requirement: without it the noise grids come out empty."""
    report = bake(tmp_path, ROOT / "templates" / "smoke_plume.json", "--frames", "1", "12",
                  "--set", "use_noise=true", "--set", "noise_scale=2")
    assert report["stats"][-1]["density_sum"] > 0
    assert "noise_s" in report["bake"]
    assert not (Path.cwd() / "waveletNoiseTile.bin").exists(), "the noise tile belongs in the output folder"


def test_secondary_particles_are_not_hollow(tmp_path):
    """Spray, foam and bubbles need the resumable data bake too."""
    flags = [x for kind in ("spray", "foam", "bubble") for x in ("--set", f"use_{kind}_particles=true")]
    report = bake(tmp_path, ROOT / "templates" / "liquid_splash.json", "--resolution", "48", *flags)
    last = report["stats"][-1]
    assert last["spray"] > 0 and last["foam"] > 0 and last["bubble"] > 0


@pytest.mark.parametrize("time_scale", [1.0, 0.5])
def test_drop_falls_under_real_gravity(tmp_path, time_scale):
    """Domain units are metres: k frames after the first, a drop has fallen g*dt^2*k(k+1)/2."""
    config = json.loads((ROOT / "templates" / "liquid_splash.json").read_text(encoding="utf-8"))
    config["flows"] = [{"name": "drop", "shape": "sphere", "size": [0.16] * 3, "location": [0, 0, 0.85],
                        "settings": {"flow_type": "LIQUID", "flow_behavior": "GEOMETRY", "surface_distance": 0.0}}]
    path = tmp_path / "drop.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    report = bake(tmp_path, path, "--frames", "1", "9", "--set", "use_mesh=false",
                  "--set", f"time_scale={time_scale}")
    first, last = report["stats"][0], report["stats"][-1]
    fallen = first["particle_centroid"][2] - last["particle_centroid"][2]
    step, k = time_scale / config["fps"], 8
    assert fallen == pytest.approx(GRAVITY * step * step * k * (k + 1) / 2, rel=0.08)
