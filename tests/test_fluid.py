"""Known-answer tests for the maths and the 2D solver, format tests for templates, CLI smoke tests."""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_cache  # noqa: E402
import fluid_config  # noqa: E402
import fluid_math  # noqa: E402
import make_preview  # noqa: E402
import stable_fluids as sf  # noqa: E402

TEMPLATES = ROOT / "templates"
SCENES_3D = ["smoke_plume", "fire_torch", "liquid_splash", "viscous_pour", "glass_fill"]
SCENES_2D = ["ink_plume", "ring_reveal", "stroke_wipe"]


# ---- domain maths

@pytest.mark.parametrize("size,resolution,expected", [
    ((2.0, 0.1, 1.0), 64, (64, 4, 32)),
    ((1.3, 0.7, 2.1), 48, (30, 16, 48)),
    ((3.0, 1.0, 1.0), 30, (30, 10, 10)),
    ((2.0, 2.0, 3.0), 32, (21, 21, 32)),
])
def test_grid_resolution_matches_blender_5_3_readings(size, resolution, expected):
    assert fluid_math.grid_resolution(size, resolution) == expected


def test_bad_domain_is_rejected():
    with pytest.raises(ValueError):
        fluid_math.grid_resolution((1, 0, 1), 32)
    with pytest.raises(ValueError):
        fluid_math.grid_resolution((1, 1, 1), 4)


def test_substeps_and_feature_resolution():
    # 3 m/s in a 1 m domain at 64 cells and 24 fps crosses 8 cells per frame.
    assert fluid_math.substeps_needed(3.0, (1, 1, 1), 64, 24, cfl=2.0) == 4
    assert fluid_math.substeps_needed(3.0, (1, 1, 1), 64, 24, time_scale=0.25, cfl=2.0) == 1
    assert fluid_math.resolution_for_feature(0.3, 0.02, 4) == 60


def test_fall_time_and_froude_scaling():
    assert fluid_math.fall_time(4.905) == pytest.approx(1.0)
    assert fluid_math.froude_time_scale(2.0, 0.5) == pytest.approx(2.0)


@pytest.mark.parametrize("kinematic,fields", [(1.002e-6, (1.002, 6)), (2e-3, (2.0, 3)), (5e-5, (5.0, 5)), (1.0, (1.0, 0))])
def test_viscosity_fields_match_manual_presets(kinematic, fields):
    assert fluid_math.viscosity_fields(kinematic) == fields


def test_dimensionless_numbers():
    assert fluid_math.reynolds(1.0, 0.1, 1e-6) == pytest.approx(1e5)
    assert fluid_math.weber(1.0, 0.0728) == pytest.approx(1000.0)


def test_estimate_scales_with_cells_and_budget_inverts_it():
    small = fluid_math.estimate((1, 1, 1), 64, "liquid")
    large = fluid_math.estimate((1, 1, 1), 128, "liquid")
    assert large["cells"] == 8 * small["cells"]
    assert large["solver_memory_mib"] == pytest.approx(8 * small["solver_memory_mib"], rel=0.01)
    best = fluid_math.max_resolution_for_memory((1, 1, 1), 2000, "gas", noise=2)
    assert fluid_math.estimate((1, 1, 1), best, "gas", noise=2)["solver_memory_mib"] <= 2000
    assert fluid_math.estimate((1, 1, 1), best + 1, "gas", noise=2)["solver_memory_mib"] > 2000


def test_noise_costs_more_than_base():
    plain = fluid_math.estimate((1, 1, 1), 64, "gas", frames=10)
    noisy = fluid_math.estimate((1, 1, 1), 64, "gas", noise=2, frames=10)
    assert noisy["solver_memory_mib"] > plain["solver_memory_mib"]
    assert noisy["cache_mib"] > plain["cache_mib"]


def test_bake_time_extrapolation():
    assert fluid_math.scale_bake_time(10, 32, 64, exponent=3) == pytest.approx(80)


# ---- configuration

@pytest.mark.parametrize("name", SCENES_3D)
def test_3d_templates_validate_at_every_tier(name):
    for tier in ("preview", "draft", "final"):
        config = fluid_config.load(TEMPLATES / f"{name}.json", tier)
        assert config["domain"]["settings"]["resolution_max"] >= 32


def test_ladder_resolution_increases():
    ladder = json.loads((TEMPLATES / "bake_ladder.json").read_text(encoding="utf-8"))
    for kind in ("gas", "liquid"):
        values = [ladder[kind][t]["domain"]["resolution_max"] for t in ("preview", "draft", "final")]
        assert values == sorted(values) and len(set(values)) == 3


@pytest.mark.parametrize("mutate,message", [
    (lambda c: c.update(flows=[]), "flow"),
    (lambda c: c["flows"][0]["settings"].update(flow_type="LIQUID"), "domain"),
    (lambda c: c["flows"][0].update(location=[50, 0, 0]), "outside"),
    (lambda c: c.update(frames=[10, 1]), "frames"),
])
def test_config_errors_are_reported(mutate, message):
    config = json.loads((TEMPLATES / "smoke_plume.json").read_text(encoding="utf-8"))
    mutate(config)
    with pytest.raises(ValueError, match=message):
        fluid_config.validate(config)


# ---- cache checking

def test_cache_check_finds_gaps_and_hollow_files(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for frame in (1, 2, 4):
        (data / f"fluid_data_{frame:04d}.vdb").write_bytes(b"x" * (0 if frame == 4 else 5000))
    result = check_cache.check(tmp_path, 1, 4, ["data", "mesh"])
    assert not result["ok"]
    assert result["parts"]["data"]["missing"] == [3]
    assert result["parts"]["data"]["empty"] == [4]
    assert result["parts"]["mesh"]["missing"] == [1, 2, 3, 4]


def test_cache_check_passes_when_complete(tmp_path):
    (tmp_path / "mesh").mkdir()
    for frame in (1, 2):
        (tmp_path / "mesh" / f"fluid_mesh_{frame:04d}.bobj.gz").write_bytes(b"x" * 500)
    assert check_cache.check(tmp_path, 1, 2, ["mesh"])["ok"]


def test_cache_check_flags_header_only_noise(tmp_path):
    """The silent 5.3.1 noise failure: every frame exists, none is bigger than a header."""
    (tmp_path / "noise").mkdir()
    for frame in (1, 2, 3):
        (tmp_path / "noise" / f"fluid_noise_{frame:04d}.vdb").write_bytes(b"x" * 1100)
    assert not check_cache.check(tmp_path, 1, 3, ["noise"])["ok"]
    (tmp_path / "noise" / "fluid_noise_0003.vdb").write_bytes(b"x" * 40000)
    assert check_cache.check(tmp_path, 1, 3, ["noise"])["ok"], "an empty first frame is legitimate"


# ---- vessel geometry

def test_cup_is_closed_and_holds_the_expected_volume():
    vertices, faces = fluid_config.cup_mesh(0.08, 0.08, 0.12, 0.005, segments=96)
    edges = [(f[i], f[(i + 1) % len(f)]) for f in faces for i in range(len(f))]
    assert len(edges) == len(set(edges)) and all((b, a) in set(edges) for a, b in edges), "closed, consistent winding"
    volume = 0.0
    for face in faces:
        for i in range(1, len(face) - 1):
            a, b, c = (np.array(vertices[k]) for k in (face[0], face[i], face[i + 1]))
            volume += float(a @ np.cross(b, c)) / 6
    solid = math.pi * (0.04 ** 2 * 0.12 - 0.035 ** 2 * 0.115)
    assert volume == pytest.approx(solid, rel=0.005), "positive volume means outward normals"


def test_thin_walls_and_streams_are_warned_about():
    config = fluid_config.load(TEMPLATES / "glass_fill.json", "draft")
    assert fluid_config.warnings(config) == []
    config["domain"]["settings"]["resolution_max"] = 32
    text = " ".join(fluid_config.warnings(config))
    assert "wall" in text


def test_tier_keeps_a_higher_timesteps_max():
    config = json.loads((TEMPLATES / "smoke_plume.json").read_text(encoding="utf-8"))
    config["domain"]["settings"]["timesteps_max"] = 12
    assert fluid_config.apply_tier(config, "preview")["domain"]["settings"]["timesteps_max"] == 12


# ---- 2D solver

def random_fluid(solid=None, nx=40, ny=32, seed=5):
    rng = np.random.default_rng(seed)
    fluid = sf.Fluid(nx, ny, solid)
    fluid.u += rng.standard_normal(fluid.u.shape)
    fluid.v += rng.standard_normal(fluid.v.shape)
    return fluid


def test_projection_removes_divergence_without_obstacles():
    fluid = random_fluid()
    assert np.abs(fluid.divergence()).max() > 1
    fluid.project()
    assert np.abs(fluid.divergence()).max() < 1e-10
    assert np.all(fluid.u[:, 0] == 0) and np.all(fluid.v[-1] == 0)


def test_projection_removes_divergence_with_obstacle():
    solid = np.zeros((32, 40), bool)
    solid[10:20, 12:22] = True
    fluid = random_fluid(solid)
    fluid.project(tolerance=1e-9)
    assert np.abs(fluid.divergence()).max() < 1e-7
    assert np.all(fluid.u[10:20, 12:23] == 0), "no flow through obstacle faces"


def test_projection_is_idempotent():
    fluid = random_fluid()
    fluid.project()
    u = fluid.u.copy()
    fluid.project()
    assert np.allclose(u, fluid.u, atol=1e-10)


def test_flux_transport_conserves_dye_and_stays_bounded():
    fluid = random_fluid()
    fluid.project()
    dye = np.zeros((32, 40))
    dye[8:20, 10:30] = 1.0
    total = dye.sum()
    for step in range(20):
        dye = sf.advect_dye_flux(dye, fluid, 0.4, step % 2 == 1)
    assert dye.sum() == pytest.approx(total, rel=1e-12)
    assert dye.min() > -1e-9 and dye.max() < 1.001


def test_flux_transport_keeps_a_uniform_field_uniform():
    fluid = random_fluid()
    fluid.project()
    dye = np.ones((32, 40))
    for step in range(20):
        dye = sf.advect_dye_flux(dye, fluid, 0.4, step % 2 == 1)
    assert np.allclose(dye, 1.0, atol=1e-10)


def test_semi_lagrangian_dye_drifts_which_is_why_flux_is_default():
    scene = sf.load_scene(TEMPLATES / "ring_reveal.json")
    scene.update(grid=[96, 54], frames=20)
    errors = {}
    for method in ("flux", "semilagrangian"):
        sim = sf.Simulation(scene, method)
        for _ in sim.run():
            pass
        errors[method] = abs(sim.report()["dye_relative_error"])
    assert errors["flux"] < 1e-10
    assert errors["semilagrangian"] > 1e-3


@pytest.mark.parametrize("name", SCENES_2D)
def test_2d_templates_meet_tolerances(name):
    scene = sf.load_scene(TEMPLATES / f"{name}.json")
    scene["grid"] = [96, 64]
    scene["frames"] = 16
    sim = sf.Simulation(scene)
    for _ in sim.run():
        pass
    report = sim.report()
    assert report["max_divergence"] < 1e-6
    assert abs(report["dye_relative_error"]) < 1e-10
    assert np.isfinite(sim.dye).all()


def test_same_seed_same_frames():
    scene = sf.load_scene(TEMPLATES / "ink_plume.json")
    scene.update(grid=[48, 32], frames=8)

    def final():
        sim = sf.Simulation(json.loads(json.dumps(scene)))
        return list(sim.run())[-1][1]

    assert np.array_equal(final(), final())


def test_vorticity_confinement_keeps_more_swirl():
    def enstrophy(strength):
        scene = sf.load_scene(TEMPLATES / "ring_reveal.json")
        scene.update(grid=[96, 54], frames=24, vorticity=strength)
        sim = sf.Simulation(scene)
        for _ in sim.run():
            pass
        return float((sim.fluid.curl() ** 2).sum())

    assert enstrophy(0.3) > enstrophy(0.0)


def test_buoyancy_lifts_towards_the_top_row():
    fluid = sf.Fluid(16, 16)
    density = np.zeros((16, 16))
    density[10:12, 7:9] = 1
    fluid.buoyancy(density, 1.0, 1.0)
    assert fluid.v.min() < 0 and fluid.v.max() == 0


def test_render_writes_reversed_alpha_frames(tmp_path):
    scene = sf.load_scene(TEMPLATES / "ring_reveal.json")
    scene.update(grid=[64, 36], frames=6)
    report = sf.render(scene, tmp_path, scale=2, alpha=True, reverse=True)
    paths = sorted(tmp_path.glob("frame_*.png"))
    assert report["written"] == len(paths) == 6
    first, last = Image.open(paths[0]), Image.open(paths[-1])
    assert first.mode == "RGBA" and first.size == (128, 72)
    # Reversed: the crisp starting shape arrives at the end, with more fully covered pixels.
    opaque = lambda im: int((np.array(im)[..., 3] > 240).sum())  # noqa: E731
    assert opaque(last) > opaque(first)


def test_colour_round_trip():
    values = np.linspace(0, 1, 11)
    assert np.allclose(sf.linear_to_srgb(sf.srgb_to_linear(values)), values, atol=1e-6)


# ---- previews and command lines

def test_preview_pick_keeps_last_frame():
    assert make_preview.pick([1, 2, 3, 4, 5, 6], 4) == [1, 5, 6]


@pytest.mark.parametrize("script", ["fluid_math", "fluid_config", "stable_fluids", "make_preview",
                                    "check_cache", "calibrate_memory"])
def test_help_exits_zero(script):
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / f"{script}.py"), "--help"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and "usage" in done.stdout.lower()


def test_cli_estimate_outputs_json():
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "fluid_math.py"), "estimate",
                           "--size", "2", "2", "3", "--resolution", "96", "--type", "gas", "--noise", "2"],
                          capture_output=True, text=True, check=True)
    out = json.loads(done.stdout)
    assert out["resolution"] == [64, 64, 96]
    assert math.isclose(out["cell_size"], 0.03125)
