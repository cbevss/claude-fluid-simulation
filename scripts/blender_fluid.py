"""Build, bake, check and render a Mantaflow scene headlessly from a JSON configuration.

    blender -b -t 4 --python-exit-code 1 --python blender_fluid.py -- \
        --config templates/smoke_plume.json --tier preview --out out/smoke --render 24

Writes <out>/<name>.blend (cache path stored relative to it), <out>/cache/ and <out>/report.json,
plus one PNG per --render frame. Exit code is non-zero when the bake produced no fluid.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fluid_config  # noqa: E402
import fluid_math  # noqa: E402


CACHE_PARTS = {"config", "data", "noise", "mesh", "particles", "guiding", "script"}


def peak_memory_bytes() -> int | None:
    """Peak resident memory of this process (Windows and POSIX), or None."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                    (n, ctypes.c_size_t) for n in (
                        "peak_ws", "ws", "qpp", "qp", "qnpp", "qnp", "pagefile", "peak_pagefile")]

            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
                return None
            return int(counters.peak_ws)
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(peak if sys.platform == "darwin" else peak * 1024)
    except Exception:
        return None


def add_shape(item: dict) -> bpy.types.Object:
    """A closed, outward-facing mesh of the requested size with scale applied."""
    shape = item["shape"]
    if shape == "cup":
        mesh = bpy.data.meshes.new(item["name"])
        vertices, faces = fluid_config.cup_mesh(*item["size"], item["wall"])
        mesh.from_pydata(vertices, [], faces)
        for polygon in mesh.polygons:
            polygon.use_smooth = len(polygon.vertices) == 4 and abs(polygon.normal.z) < 0.5
        obj = bpy.data.objects.new(item["name"], mesh)
        bpy.context.collection.objects.link(obj)
        obj.location = item["location"]
        return obj
    if shape == "cube":
        bpy.ops.mesh.primitive_cube_add(size=1.0)
    elif shape == "sphere":
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=0.5)
    elif shape == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.5, depth=1.0)
    else:
        bpy.ops.mesh.primitive_torus_add(major_radius=0.375, minor_radius=0.125)
    obj = bpy.context.object
    obj.name = item["name"]
    obj.scale = item["size"] if shape != "torus" else (item["size"][0], item["size"][1], item["size"][2] * 4)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.location = item["location"]
    return obj


def set_properties(target, values: dict) -> None:
    for key, value in values.items():
        if key not in target.bl_rna.properties:
            raise ValueError(f"'{key}' is not a property of {target.bl_rna.identifier} in Blender {bpy.app.version_string}")
        setattr(target, key, value)


def enable_nodes(block) -> None:
    """Needed before Blender 5.0; deprecated and without effect from 5.0 on."""
    if bpy.app.version < (5, 0):
        block.use_nodes = True


def principled(name: str, **inputs) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    enable_nodes(material)
    node = material.node_tree.nodes["Principled BSDF"]
    for key, value in inputs.items():
        node.inputs[key.replace("_", " ")].default_value = value
    return material


def volume_material(look: dict, fire: bool) -> bpy.types.Material:
    """Principled Volume reading the domain's density grid; the flame grid drives a colour ramp and emission."""
    material = bpy.data.materials.new("fluid_volume")
    enable_nodes(material)
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    volume = tree.nodes.new("ShaderNodeVolumePrincipled")
    volume.inputs["Color"].default_value = (*look.get("color", [0.8, 0.8, 0.8]), 1)
    volume.inputs["Anisotropy"].default_value = look.get("anisotropy", 0.0)
    volume.inputs["Density Attribute"].default_value = ""
    grid = tree.nodes.new("ShaderNodeAttribute")
    grid.attribute_name = "density"
    scale = tree.nodes.new("ShaderNodeMath")
    scale.operation = "MULTIPLY"
    scale.inputs[1].default_value = look.get("density", 5.0)
    tree.links.new(grid.outputs["Fac"], scale.inputs[0])
    tree.links.new(scale.outputs[0], volume.inputs["Density"])
    if fire:
        flame = tree.nodes.new("ShaderNodeAttribute")
        flame.attribute_name = "flame"
        strength = tree.nodes.new("ShaderNodeMath")
        strength.operation = "MULTIPLY"
        strength.inputs[1].default_value = look.get("flame_strength", 10.0)
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        elements = ramp.color_ramp.elements
        elements[0].position, elements[0].color = 0.0, (0.3, 0.0, 0.0, 1)
        elements[1].position, elements[1].color = 0.9, (1.0, 0.8, 0.45, 1)
        middle = elements.new(0.4)
        middle.color = (1.0, 0.18, 0.01, 1)
        tree.links.new(flame.outputs["Fac"], ramp.inputs["Fac"])
        tree.links.new(flame.outputs["Fac"], strength.inputs[0])
        tree.links.new(ramp.outputs["Color"], volume.inputs["Emission Color"])
        tree.links.new(strength.outputs[0], volume.inputs["Emission Strength"])
    tree.links.new(volume.outputs["Volume"], output.inputs["Volume"])
    return material


def add_area_light(name: str, location, target, energy: float, size: float, colour=(1, 1, 1)) -> None:
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.size, data.color = energy, size, colour
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()


def build(config: dict, cache_dir: str):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(config["fps"])
    scene.render.fps_base = 1.0
    scene.frame_start, scene.frame_end = config["frames"]
    look = config.get("look", {})
    liquid = config["type"] == "LIQUID"

    spec = config["domain"]
    domain = add_shape({"name": "domain", "shape": "cube", "size": spec["size"], "location": spec["location"]})
    modifier = domain.modifiers.new("Fluid", "FLUID")
    modifier.fluid_type = "DOMAIN"
    settings = modifier.domain_settings
    settings.domain_type = config["type"]
    settings.cache_frame_start, settings.cache_frame_end = config["frames"]
    set_properties(settings, spec.get("settings", {}))
    settings.cache_directory = cache_dir

    for kind, items in (("FLOW", config["flows"]), ("EFFECTOR", config.get("effectors", []))):
        for item in items:
            obj = add_shape(item)
            mod = obj.modifiers.new("Fluid", "FLUID")
            mod.fluid_type = kind
            target = mod.flow_settings if kind == "FLOW" else mod.effector_settings
            values = dict(item.get("settings", {}))
            for first in ("flow_type", "flow_behavior"):
                if first in values:
                    setattr(target, first, values.pop(first))
            set_properties(target, values)
            for path, keys in item.get("keyframes", {}).items():
                owner = obj if path == "location" else target
                for frame, value in keys:
                    setattr(owner, path, value)
                    owner.keyframe_insert(path, frame=frame)
            if kind == "FLOW":
                obj.hide_render = True
            elif item.get("material") == "glass":
                obj.data.materials.append(principled("glass", Roughness=0.0, IOR=1.5, Transmission_Weight=1.0))
            else:
                obj.data.materials.append(principled("obstacle", Base_Color=(0.03, 0.03, 0.035, 1), Roughness=0.35))

    if liquid:
        material = principled("liquid", Base_Color=(*look.get("color", [0.8, 0.9, 1.0]), 1),
                              Roughness=look.get("roughness", 0.02), IOR=look.get("ior", 1.333),
                              Transmission_Weight=1.0)
    else:
        fire = any(f["settings"]["flow_type"] in ("FIRE", "BOTH") for f in config["flows"])
        material = volume_material(look, fire)
    domain.data.materials.clear()
    domain.data.materials.append(material)

    world = bpy.data.worlds.new("world")
    scene.world = world
    enable_nodes(world)
    background = world.node_tree.nodes["Background"]
    background.inputs["Color"].default_value = (0.012, 0.014, 0.018, 1)
    camera = config["camera"]
    data = bpy.data.cameras.new("camera")
    data.lens = camera.get("lens", 50)
    cam = bpy.data.objects.new("camera", data)
    scene.collection.objects.link(cam)
    cam.location = camera["location"]
    cam.rotation_euler = (Vector(camera["target"]) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    # Lights are sized from the domain so the same rig works for a 30 cm pour and a 3 m plume.
    extent = max(spec["size"])
    centre = Vector(spec["location"])
    power = extent ** 2
    add_area_light("key", centre + Vector((-1.4, -0.8, 0.9)) * extent, centre, 45 * power, 0.9 * extent)
    add_area_light("rim", centre + Vector((1.1, 1.2, 0.5)) * extent, centre, 70 * power, 0.5 * extent, (0.75, 0.85, 1.0))
    if liquid:
        add_area_light("strip", centre + Vector((0.2, 1.5, 1.1)) * extent, centre, 40 * power, 1.6 * extent)
        floor = add_shape({"name": "floor", "shape": "cube", "size": [extent * 14, extent * 14, extent * 0.02],
                           "location": [centre.x, centre.y, centre.z - spec["size"][2] / 2 - extent * 0.03]})
        floor.data.materials.append(principled("floor", Base_Color=(0.16, 0.16, 0.17, 1), Roughness=0.5))
    return scene, domain, settings


def run_operator(name: str) -> float:
    started = time.perf_counter()
    result = getattr(bpy.ops.fluid, name)()
    if "FINISHED" not in result:
        raise RuntimeError(f"bpy.ops.fluid.{name} returned {result}")
    return time.perf_counter() - started


def prepare_cache(settings) -> None:
    """Make the data bake resumable whenever a second pass will read it.

    Otherwise Blender 5.3.1 reports FINISHED but writes empty noise grids and empty spray, foam and
    bubble files, and meshes liquid without the layer that touches the domain floor and walls.
    """
    settings.cache_type = "MODULAR"
    second_pass = settings.use_noise if settings.domain_type == "GAS" else (settings.use_mesh or wants_secondary(settings))
    if second_pass:
        settings.cache_resumable = True


def wants_secondary(settings) -> bool:
    return settings.domain_type == "LIQUID" and any(
        (settings.use_spray_particles, settings.use_foam_particles, settings.use_bubble_particles))


def clear_cache(cache: Path) -> None:
    """Delete a previous Mantaflow cache; refuse to delete a folder that holds anything else."""
    if not cache.exists():
        return
    strangers = sorted(p.name for p in cache.iterdir() if p.name not in CACHE_PARTS)
    if strangers:
        raise RuntimeError(f"{cache} is not a fluid cache (contains {strangers[:3]}); choose another --out")
    shutil.rmtree(cache)


def bake(domain, settings) -> dict:
    prepare_cache(settings)
    bpy.context.view_layer.objects.active = domain
    domain.select_set(True)
    timings = {"data_s": round(run_operator("bake_data"), 2)}
    if settings.domain_type == "GAS" and settings.use_noise:
        timings["noise_s"] = round(run_operator("bake_noise"), 2)
    if settings.domain_type == "LIQUID" and settings.use_mesh:
        timings["mesh_s"] = round(run_operator("bake_mesh"), 2)
    if wants_secondary(settings):
        timings["particles_s"] = round(run_operator("bake_particles"), 2)
    return timings


def directory_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def fluid_stats(scene, domain, settings, frame: int) -> dict:
    """What the cache actually contains on one frame, read back through the dependency graph."""
    scene.frame_set(frame)
    evaluated = domain.evaluated_get(bpy.context.evaluated_depsgraph_get())
    cached = evaluated.modifiers["Fluid"].domain_settings
    stats = {"frame": frame}
    if settings.domain_type == "GAS":
        grid = cached.density_grid
        values = [v for v in grid] if len(grid) else []
        stats["density_sum"] = round(math.fsum(values), 3)
        stats["density_max"] = round(max(values), 4) if values else 0.0
        stats["filled_cells"] = sum(1 for v in values if v > 0.001)
        flame = cached.flame_grid
        stats["flame_max"] = round(max(flame), 4) if len(flame) else 0.0
    else:
        stats["mesh_vertices"] = len(evaluated.data.vertices)
        for system in evaluated.particle_systems:
            kind = system.settings.type
            if kind != "FLIP":
                stats[kind.lower()] = sum(1 for p in system.particles if p.alive_state == "ALIVE")
                continue
            alive = [p.location for p in system.particles if p.alive_state == "ALIVE"]
            stats["particles"] = len(alive)
            if alive:
                stats["particle_centroid"] = [round(sum(p[i] for p in alive) / len(alive), 5) for i in range(3)]
                stats["particle_min_z"] = round(min(p[2] for p in alive), 5)
    return stats


def holds_fluid(stats: dict) -> bool:
    """Gas: cells with density or flame. Liquid: particles, or a mesh larger than the 8-corner domain box."""
    return (stats.get("filled_cells", 0) > 0 or stats.get("flame_max", 0) > 0.001
            or stats.get("particles", 0) > 0 or stats.get("mesh_vertices", 0) > 8)


def render(scene, frame: int, path: Path, options: dict) -> float:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(options.get("samples", 32))
    scene.cycles.use_denoising = True
    scene.cycles.seed = 0
    scene.cycles.max_bounces = 12
    scene.cycles.volume_bounces = 2
    scene.render.resolution_x = int(options.get("width", 960))
    scene.render.resolution_y = int(options.get("height", 540))
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(path)
    scene.frame_set(frame)
    started = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    return time.perf_counter() - started


def parse_args(argv=None):
    argv = sys.argv[sys.argv.index("--") + 1:] if argv is None and "--" in sys.argv else (argv or [])
    parser = argparse.ArgumentParser(description="Headless Mantaflow build, bake, check and render.")
    parser.add_argument("--config", required=True, help="scene JSON (see templates/)")
    parser.add_argument("--out", required=True, help="output directory")
    parser.add_argument("--tier", choices=("preview", "draft", "final"), default="preview")
    parser.add_argument("--resolution", type=int, help="override Resolution Divisions")
    parser.add_argument("--frames", type=int, nargs=2, metavar=("START", "END"))
    parser.add_argument("--set", action="append", default=[], metavar="NAME=JSON",
                        help="override a domain property, e.g. --set time_scale=0.5 (repeatable)")
    parser.add_argument("--render", type=int, nargs="*", default=[], metavar="FRAME", help="frames to render")
    parser.add_argument("--samples", type=int)
    parser.add_argument("--size", type=int, nargs=2, metavar=("W", "H"), help="render size override")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    config = fluid_config.load(args.config, args.tier)
    domain_settings = config["domain"].setdefault("settings", {})
    if args.resolution:
        domain_settings["resolution_max"] = args.resolution
    for item in args.set:
        key, _, value = item.partition("=")
        domain_settings[key] = json.loads(value)
    if args.frames:
        config["frames"] = list(args.frames)
    render_options = config.get("render", {})
    if args.samples:
        render_options["samples"] = args.samples
    if args.size:
        render_options["width"], render_options["height"] = args.size

    for text in fluid_config.warnings(config):
        print(f"WARNING {text}")

    out = Path(args.out).resolve()
    cache = out / "cache"
    clear_cache(cache)  # a stale cache from other settings is the usual cause of "nothing changed"
    out.mkdir(parents=True, exist_ok=True)
    os.chdir(out)  # the noise pass writes waveletNoiseTile.bin into the working directory

    scene, domain, settings = build(config, str(cache))
    blend = out / f"{config['name']}.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    settings.cache_directory = "//cache"
    bpy.ops.wm.save_mainfile()

    baseline = peak_memory_bytes()
    timings = bake(domain, settings)
    peak = peak_memory_bytes()
    bpy.ops.wm.save_mainfile()

    start, end = config["frames"]
    stats = [fluid_stats(scene, domain, settings, f) for f in sorted({start, (start + end) // 2, end})]
    scene.frame_set(end)
    evaluated = domain.evaluated_get(bpy.context.evaluated_depsgraph_get())
    res = list(evaluated.modifiers["Fluid"].domain_settings.domain_resolution)
    report = {
        "blender": bpy.app.version_string,
        "scene": config["name"],
        "tier": args.tier,
        "frames": config["frames"],
        "resolution_max": settings.resolution_max,
        "domain_resolution": res,
        "expected_resolution": list(fluid_math.grid_resolution(config["domain"]["size"], settings.resolution_max)),
        "bake": timings,
        "cache_bytes": directory_bytes(cache),
        "peak_memory_before_bake_bytes": baseline,
        "peak_memory_after_bake_bytes": peak,
        "stats": stats,
        "renders": [],
        "ok": any(holds_fluid(s) for s in stats),
        "empty_on_last_frame": not holds_fluid(stats[-1]),
    }
    for frame in args.render:
        path = out / f"{config['name']}_{frame:04d}.png"
        seconds = render(scene, frame, path, render_options)
        report["renders"].append({"file": path.name, "frame": frame, "seconds": round(seconds, 1), **render_options})
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("FLUID_REPORT " + json.dumps(report))
    if not report["ok"]:
        raise RuntimeError("bake finished but the first, middle and last frames hold no fluid: check flow objects, frame range and resolution")


if __name__ == "__main__":
    main()
