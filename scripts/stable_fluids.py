#!/usr/bin/env python3
"""A 2D stable-fluids solver for art-directed motion graphics (NumPy only for the simulation).

Staggered (MAC) grid, semi-Lagrangian or MacCormack velocity advection, an exact pressure
projection, vorticity confinement, buoyancy, static obstacles and finite-volume dye transport
that conserves dye to floating point precision.

    python stable_fluids.py --config templates/ink_plume.json --out out/ink
    python stable_fluids.py --config templates/ring_reveal.json --out out/reveal --alpha

Each frame is written as a PNG (Pillow). report.json records divergence and dye balance.
Units: lengths in cells of the simulation grid, time in frames, velocity in cells per frame.
Row 0 of every array is the top of the picture, so +v points down.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------- pressure solve

class Poisson:
    """Solves the cell-centred Laplacian with zero normal gradient at the box walls.

    Without obstacles this is a direct solve: the even extension of the right-hand side is
    periodic, so an FFT diagonalises the 5-point operator. With obstacles it is used as the
    preconditioner of a conjugate gradient solve.
    """

    def __init__(self, shape: tuple[int, int]):
        ny, nx = shape
        ky = 2.0 * np.cos(np.pi * np.arange(2 * ny) / ny) - 2.0
        kx = 2.0 * np.cos(np.pi * np.arange(nx + 1) / nx) - 2.0
        eigen = ky[:, None] + kx[None, :]
        eigen[0, 0] = 1.0
        self.inverse = 1.0 / eigen
        self.inverse[0, 0] = 0.0
        self.shape = shape

    def solve(self, rhs: np.ndarray) -> np.ndarray:
        ny, nx = self.shape
        even = np.concatenate([rhs, rhs[::-1]], axis=0)
        even = np.concatenate([even, even[:, ::-1]], axis=1)
        spectrum = np.fft.rfft2(even) * self.inverse
        return np.fft.irfft2(spectrum, s=even.shape)[:ny, :nx]


class Fluid:
    """u has shape (ny, nx+1) on vertical faces, v has shape (ny+1, nx) on horizontal faces."""

    def __init__(self, nx: int, ny: int, solid: np.ndarray | None = None):
        if nx < 8 or ny < 8:
            raise ValueError("grid must be at least 8x8")
        self.nx, self.ny = nx, ny
        self.u = np.zeros((ny, nx + 1))
        self.v = np.zeros((ny + 1, nx))
        self.solid = np.zeros((ny, nx), bool) if solid is None else np.asarray(solid, bool)
        if self.solid.shape != (ny, nx):
            raise ValueError("obstacle mask must have shape (ny, nx)")
        fluid = ~self.solid
        self.open_u = np.zeros((ny, nx + 1), bool)
        self.open_u[:, 1:-1] = fluid[:, :-1] & fluid[:, 1:]
        self.open_v = np.zeros((ny + 1, nx), bool)
        self.open_v[1:-1] = fluid[:-1] & fluid[1:]
        self.poisson = Poisson((ny, nx))
        self.pressure_iterations = 0

    # -- operators

    def divergence(self) -> np.ndarray:
        d = self.u[:, 1:] - self.u[:, :-1] + self.v[1:] - self.v[:-1]
        d[self.solid] = 0.0
        return d

    def _laplacian(self, p: np.ndarray) -> np.ndarray:
        gx = np.where(self.open_u[:, 1:-1], p[:, 1:] - p[:, :-1], 0.0)
        gy = np.where(self.open_v[1:-1], p[1:] - p[:-1], 0.0)
        out = np.zeros_like(p)
        out[:, :-1] += gx
        out[:, 1:] -= gx
        out[:-1] += gy
        out[1:] -= gy
        return out

    def _solve_pressure(self, rhs: np.ndarray, tolerance: float, limit: int) -> np.ndarray:
        if not self.solid.any():
            self.pressure_iterations = 0
            return self.poisson.solve(rhs)
        fluid = ~self.solid
        rhs = np.where(fluid, rhs - rhs[fluid].mean(), 0.0)
        p = np.zeros_like(rhs)
        r = rhs.copy()
        z = np.where(fluid, self.poisson.solve(r), 0.0)
        d = z.copy()
        rz = float((r * z).sum())
        for iteration in range(1, limit + 1):
            if np.abs(r).max() <= tolerance:
                break
            q = self._laplacian(d)
            curvature = float((d * q).sum())
            if curvature == 0.0:
                break
            step = rz / curvature
            p += step * d
            r -= step * q
            z = np.where(fluid, self.poisson.solve(r), 0.0)
            rz_new = float((r * z).sum())
            d = z + (rz_new / rz) * d
            rz = rz_new
            self.pressure_iterations = iteration
        return p

    def project(self, tolerance: float = 1e-8, limit: int = 200) -> None:
        """Make the velocity divergence-free with no flow through walls or obstacles."""
        self.u[~self.open_u] = 0.0
        self.v[~self.open_v] = 0.0
        p = self._solve_pressure(self.divergence(), tolerance, limit)
        self.u[:, 1:-1] -= np.where(self.open_u[:, 1:-1], p[:, 1:] - p[:, :-1], 0.0)
        self.v[1:-1] -= np.where(self.open_v[1:-1], p[1:] - p[:-1], 0.0)

    def centre_velocity(self) -> tuple[np.ndarray, np.ndarray]:
        return 0.5 * (self.u[:, :-1] + self.u[:, 1:]), 0.5 * (self.v[:-1] + self.v[1:])

    def curl(self) -> np.ndarray:
        uc, vc = self.centre_velocity()
        return np.gradient(vc, axis=1) - np.gradient(uc, axis=0)

    # -- forces

    def confine_vorticity(self, strength: float, dt: float) -> None:
        """Fedkiw et al. 2001: push along N x omega to return swirl lost to numerical smoothing."""
        w = self.curl()
        gy, gx = np.gradient(np.abs(w))
        norm = np.sqrt(gx * gx + gy * gy) + 1e-9
        nx_, ny_ = gx / norm, gy / norm
        fx, fy = strength * ny_ * w, -strength * nx_ * w
        self.u[:, 1:-1] += dt * 0.5 * (fx[:, :-1] + fx[:, 1:])
        self.v[1:-1] += dt * 0.5 * (fy[:-1] + fy[1:])

    def buoyancy(self, scalar: np.ndarray, lift: float, dt: float) -> None:
        """Positive lift pushes the region holding `scalar` upwards (towards row 0)."""
        self.v[1:-1] -= dt * lift * 0.5 * (scalar[:-1] + scalar[1:])

    # -- advection

    def sample_velocity(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Velocity at positions in cell units; cell (j, i) has its centre at (i+0.5, j+0.5)."""
        return bilinear(self.u, x, y - 0.5), bilinear(self.v, x - 0.5, y)

    def backtrace(self, x: np.ndarray, y: np.ndarray, dt: float):
        """Midpoint (RK2) trace of the point that arrives at (x, y) after dt."""
        u1, v1 = self.sample_velocity(x, y)
        u2, v2 = self.sample_velocity(x - 0.5 * dt * u1, y - 0.5 * dt * v1)
        return x - dt * u2, y - dt * v2

    def advect_velocity(self, dt: float, maccormack: bool = True) -> None:
        u0, v0 = self.u, self.v
        new = []
        for field, ox, oy in ((u0, 0.0, 0.5), (v0, 0.5, 0.0)):
            rows, cols = field.shape
            y, x = np.mgrid[0:rows, 0:cols].astype(float)
            x, y = x + ox, y + oy
            bx, by = self.backtrace(x, y, dt)
            forward = bilinear(field, bx - ox, by - oy)
            if maccormack:
                fx, fy = self.backtrace(x, y, -dt)
                back = bilinear(forward, fx - ox, fy - oy)
                corrected = forward + 0.5 * (field - back)
                low, high = stencil_bounds(field, bx - ox, by - oy)
                forward = np.where((corrected < low) | (corrected > high), forward, corrected)
            new.append(forward)
        self.u, self.v = new

    def cfl(self, dt: float) -> float:
        """Largest number of cells anything crosses in dt (both axes summed)."""
        uc = np.abs(self.u[:, 1:]) + np.abs(self.u[:, :-1])
        vc = np.abs(self.v[1:]) + np.abs(self.v[:-1])
        return float(dt * max(np.abs(self.u).max() + np.abs(self.v).max(), 0.5 * (uc + vc).max()))


def bilinear(field: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Sample field[row=y, col=x] with clamping at the edges. field may have a channel axis."""
    rows, cols = field.shape[:2]
    x = np.clip(x, 0, cols - 1)
    y = np.clip(y, 0, rows - 1)
    i = np.minimum(x.astype(int), cols - 2)
    j = np.minimum(y.astype(int), rows - 2)
    fx, fy = x - i, y - j
    if field.ndim == 3:
        fx, fy = fx[..., None], fy[..., None]
    top = field[j, i] * (1 - fx) + field[j, i + 1] * fx
    bottom = field[j + 1, i] * (1 - fx) + field[j + 1, i + 1] * fx
    return top * (1 - fy) + bottom * fy


def stencil_bounds(field: np.ndarray, x: np.ndarray, y: np.ndarray):
    rows, cols = field.shape
    i = np.minimum(np.clip(x, 0, cols - 1).astype(int), cols - 2)
    j = np.minimum(np.clip(y, 0, rows - 1).astype(int), rows - 2)
    four = np.stack([field[j, i], field[j, i + 1], field[j + 1, i], field[j + 1, i + 1]])
    return four.min(axis=0), four.max(axis=0)


# ---------------------------------------------------------------- dye

def _limited_slopes(q: np.ndarray, axis: int) -> np.ndarray:
    """Monotonised-central limiter: second order where smooth, no new extrema."""
    d = np.diff(q, axis=axis)
    pad = [(0, 0)] * q.ndim
    pad[axis] = (1, 1)
    d = np.pad(d, pad)
    n = q.shape[axis]
    left = np.take(d, range(n), axis=axis)
    right = np.take(d, range(1, n + 1), axis=axis)
    size = np.minimum(np.minimum(2 * np.abs(left), 2 * np.abs(right)), 0.5 * np.abs(left + right))
    return np.where(left * right > 0, np.sign(left + right) * size, 0.0)


def _flux_sweep(q: np.ndarray, courant: np.ndarray, carried: np.ndarray, axis: int) -> np.ndarray:
    """One conservative 1D sweep. courant holds face velocities times dt (|c| <= 1).

    `carried` (the field before both sweeps) times this axis' own divergence is added back, the
    dilation term of the Weymouth and Yue split scheme. The two additions sum to carried * div(u) = 0, so the total is kept,
    and a uniform field stays uniform instead of being squeezed by one sweep and stretched by the next.
    """
    q_ = np.moveaxis(q, axis, 0)
    faces = np.moveaxis(courant, axis, 0)
    dilation = faces[1:] - faces[:-1]
    c = faces[1:-1]
    if q_.ndim == 3:
        c, dilation = c[..., None], dilation[..., None]
    slope = _limited_slopes(q_, 0)
    upwind = np.where(c >= 0, q_[:-1] + 0.5 * (1 - c) * slope[:-1], q_[1:] - 0.5 * (1 + c) * slope[1:])
    flux = c * upwind
    out = q_ + np.moveaxis(carried, axis, 0) * dilation
    out[:-1] -= flux
    out[1:] += flux
    return np.moveaxis(out, 0, axis)


def advect_dye_flux(q: np.ndarray, fluid: Fluid, dt: float, reverse_order: bool = False) -> np.ndarray:
    """Finite-volume transport: what leaves one cell enters its neighbour, so the total is exact.

    The step is split so that no cell is crossed more than 0.45 of its width per axis, and the x and
    y sweeps alternate order. Splitting can still overshoot the starting range slightly where the
    flow is strongly sheared.
    """
    peak = max(np.abs(fluid.u).max(), np.abs(fluid.v).max()) * dt
    steps = max(1, math.ceil(peak / 0.45))
    cu, cv = fluid.u * dt / steps, fluid.v * dt / steps
    for step in range(steps):
        first_x = (step % 2 == 0) != reverse_order
        carried = q
        for axis in ((1, 0) if first_x else (0, 1)):
            q = _flux_sweep(q, cu if axis == 1 else cv, carried, axis)
    return q


def advect_dye_semilagrangian(q: np.ndarray, fluid: Fluid, dt: float) -> np.ndarray:
    """Cheaper and unconditionally stable, but total dye drifts."""
    y, x = np.mgrid[0:fluid.ny, 0:fluid.nx].astype(float)
    bx, by = fluid.backtrace(x + 0.5, y + 0.5, dt)
    out = bilinear(q, bx - 0.5, by - 0.5)
    out[fluid.solid] = 0.0
    return out


# ---------------------------------------------------------------- scene description

def shape_mask(spec: dict, nx: int, ny: int) -> np.ndarray:
    """Soft 0..1 coverage of a shape. Coordinates are fractions of width (x) and height (y);
    radii and thicknesses are fractions of height."""
    y, x = np.mgrid[0:ny, 0:nx] + 0.5
    kind = spec["shape"]
    if kind in ("disc", "ring"):
        cx, cy = spec["centre"][0] * nx, spec["centre"][1] * ny
        r = np.hypot(x - cx, y - cy)
        if kind == "disc":
            signed = r - spec["radius"] * ny
        else:
            signed = np.abs(r - spec["radius"] * ny) - 0.5 * spec["thickness"] * ny
    elif kind == "box":
        cx, cy = spec["centre"][0] * nx, spec["centre"][1] * ny
        dx = np.abs(x - cx) - 0.5 * spec["size"][0] * ny
        dy = np.abs(y - cy) - 0.5 * spec["size"][1] * ny
        signed = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0)
    else:
        raise ValueError(f"unknown shape '{kind}' (disc, ring or box)")
    return np.clip(0.5 - signed, 0.0, 1.0)


def keyed(keys, frame: float):
    """Linear interpolation of [[frame, value], ...]; a value may be a number or a list."""
    if not isinstance(keys, list) or not keys or not isinstance(keys[0], list):
        return keys
    frames = [k[0] for k in keys]
    values = np.array([k[1] for k in keys], float)
    if values.ndim == 1:
        return float(np.interp(frame, frames, values))
    return [float(np.interp(frame, frames, values[:, c])) for c in range(values.shape[1])]


def load_scene(path: Path) -> dict:
    scene = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("grid", "frames", "colours"):
        if key not in scene:
            raise ValueError(f"missing key '{key}'")
    if len(scene["grid"]) != 2 or min(scene["grid"]) < 8:
        raise ValueError("grid must be [width, height] in cells, at least 8 each")
    for emitter in scene.get("emitters", []) + scene.get("initial", []):
        if not 0 <= emitter.get("channel", 0) < len(scene["colours"]):
            raise ValueError("every emitter and initial shape needs a channel that indexes colours")
    return scene


class Simulation:
    def __init__(self, scene: dict, dye_method: str = "flux"):
        self.scene = scene
        nx, ny = scene["grid"]
        solid = np.zeros((ny, nx), bool)
        for item in scene.get("obstacles", []):
            solid |= shape_mask(item, nx, ny) > 0.5
        self.fluid = Fluid(nx, ny, solid)
        self.dye = np.zeros((ny, nx, len(scene["colours"])))
        self.dye_method = dye_method
        self.rng = np.random.default_rng(scene.get("seed", 1))
        self.added = 0.0
        for item in scene.get("initial", []):
            self._inject(item, item.get("amount", 1.0))
        if scene.get("initial_swirl"):
            self._swirl(**scene["initial_swirl"])
        self.step_count = 0
        self.max_divergence = 0.0
        self.max_cfl = 0.0

    def _inject(self, item: dict, amount: float) -> None:
        mask = shape_mask(item, self.fluid.nx, self.fluid.ny) * (~self.fluid.solid)
        channel = item.get("channel", 0)
        before = self.dye[..., channel]
        after = before + mask * np.clip(amount - before, 0, None)  # top up, never exceed `amount`
        self.added += float(after.sum() - before.sum())
        self.dye[..., channel] = after

    def _swirl(self, speed: float, cell: float) -> None:
        """Seeded divergence-free noise from a stream function, for stirring a still shape."""
        nx, ny = self.fluid.nx, self.fluid.ny
        gx, gy = int(nx / (cell * ny)) + 3, int(1 / cell) + 3
        lattice = self.rng.standard_normal((gy, gx))
        y, x = np.mgrid[0:ny + 1, 0:nx + 1].astype(float) / (cell * ny)
        psi = bilinear(lattice, x, y)
        for _ in range(int(cell * ny)):
            psi[1:-1, 1:-1] = 0.2 * (psi[1:-1, 1:-1] + psi[:-2, 1:-1] + psi[2:, 1:-1] + psi[1:-1, :-2] + psi[1:-1, 2:])
        u, v = psi[1:] - psi[:-1], -(psi[:, 1:] - psi[:, :-1])
        scale = speed / max(np.abs(u).max(), np.abs(v).max(), 1e-12)
        self.fluid.u += u * scale
        self.fluid.v += v * scale

    def step(self, frame: float, dt: float) -> None:
        f, s = self.fluid, self.scene
        for item in s.get("emitters", []):
            if not item.get("start", 0) <= frame < item.get("stop", 1e9):
                continue
            item = dict(item, centre=keyed(item["centre"], frame))
            mask = shape_mask(item, f.nx, f.ny)
            if "velocity" in item:
                vx, vy = keyed(item["velocity"], frame)
                jitter = item.get("jitter", 0.0) * self.rng.standard_normal()
                vx += jitter
                mu = np.pad(0.5 * (mask[:, :-1] + mask[:, 1:]), ((0, 0), (1, 1)), mode="edge")
                mv = np.pad(0.5 * (mask[:-1] + mask[1:]), ((1, 1), (0, 0)), mode="edge")
                f.u += mu * (vx - f.u)
                f.v += mv * (vy - f.v)
            if item.get("amount", 0.0) > 0:
                self._inject(item, keyed(item["amount"], frame))
        if s.get("buoyancy"):
            f.buoyancy(self.dye.sum(axis=2), s["buoyancy"], dt)
        if s.get("vorticity"):
            f.confine_vorticity(s["vorticity"], dt)
        f.project()
        f.advect_velocity(dt, s.get("maccormack", True))
        if s.get("damping"):
            keep = math.exp(-s["damping"] * dt)
            f.u *= keep
            f.v *= keep
        f.project()
        self.max_divergence = max(self.max_divergence, float(np.abs(f.divergence()).max()))
        self.max_cfl = max(self.max_cfl, f.cfl(dt))
        if self.dye_method == "flux":
            self.dye = advect_dye_flux(self.dye, f, dt, self.step_count % 2 == 1)
        else:
            self.dye = advect_dye_semilagrangian(self.dye, f, dt)
        self.step_count += 1

    def run(self):
        """Yield (frame index, dye) for every frame, starting with the initial state."""
        substeps = self.scene.get("substeps", 1)
        yield 0, self.dye.copy()
        for frame in range(1, self.scene["frames"]):
            for sub in range(substeps):
                self.step(frame - 1 + sub / substeps, 1.0 / substeps)
            yield frame, self.dye.copy()

    def report(self) -> dict:
        total = float(self.dye.sum())
        return {
            "frames": self.scene["frames"],
            "grid": list(self.scene["grid"]),
            "dye_method": self.dye_method,
            "dye_added": self.added,
            "dye_present": total,
            "dye_relative_error": (total - self.added) / self.added if self.added else 0.0,
            "max_divergence": self.max_divergence,
            "max_cfl": round(self.max_cfl, 3),
        }


# ---------------------------------------------------------------- display

def hex_colour(text: str) -> np.ndarray:
    value = text.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"colour '{text}' must look like #RRGGBB")
    return np.array([int(value[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def shade(dye: np.ndarray, scene: dict, obstacles: np.ndarray, alpha_only: bool = False) -> np.ndarray:
    """Dye density to 8-bit RGB, or straight-alpha RGBA for compositing.

    Coverage follows Beer-Lambert (1 - exp(-k d)); colours are mixed in linear light.
    """
    density = np.clip(dye, 0, None)
    total = density.sum(axis=2, keepdims=True)
    palette = np.stack([srgb_to_linear(hex_colour(c)) for c in scene["colours"]])
    colour = (density @ palette) / np.maximum(total, 1e-9)
    cover = 1.0 - np.exp(-scene.get("opacity", 2.5) * total)
    if alpha_only:
        rgba = np.concatenate([linear_to_srgb(colour), cover], axis=2)
        return (rgba * 255 + 0.5).astype(np.uint8)
    background = srgb_to_linear(hex_colour(scene.get("background", "#0b0d12")))
    image = background * (1 - cover) + colour * cover
    image[obstacles] = srgb_to_linear(hex_colour(scene.get("obstacle_colour", "#2a2f3a")))
    return (linear_to_srgb(image) * 255 + 0.5).astype(np.uint8)


def render(scene: dict, out: Path, scale: int = 1, alpha: bool = False, reverse: bool = False,
           dye_method: str = "flux", every: int = 1) -> dict:
    try:
        from PIL import Image
    except ImportError as problem:
        raise RuntimeError("writing frames needs Pillow: python -m pip install pillow") from problem
    out.mkdir(parents=True, exist_ok=True)
    sim = Simulation(scene, dye_method)
    frames = []
    for index, dye in sim.run():
        if index % every == 0:
            frames.append(shade(dye, scene, sim.fluid.solid, alpha))
    if reverse:
        frames.reverse()
    for number, pixels in enumerate(frames, 1):
        image = Image.fromarray(pixels)
        if scale != 1:
            image = image.resize((image.width * scale, image.height * scale), Image.LANCZOS)
        image.save(out / f"frame_{number:04d}.png")
    report = sim.report()
    report.update({"written": len(frames), "reversed": reverse, "alpha": alpha, "scale": scale})
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Render a 2D stable-fluids dye scene to PNG frames.")
    parser.add_argument("--config", required=True, help="scene JSON (see templates/)")
    parser.add_argument("--out", required=True, help="output directory for frame_0001.png ...")
    parser.add_argument("--frames", type=int, help="override the frame count")
    parser.add_argument("--grid", type=int, nargs=2, metavar=("W", "H"), help="override the simulation grid")
    parser.add_argument("--scale", type=int, default=1, help="integer upscale of the written images")
    parser.add_argument("--every", type=int, default=1, help="write every Nth frame")
    parser.add_argument("--alpha", action="store_true", help="write straight-alpha RGBA without background")
    parser.add_argument("--reverse", action="store_true", help="play backwards, so a stirred shape assembles")
    parser.add_argument("--dye", choices=("flux", "semilagrangian"), default="flux", help="dye transport")
    args = parser.parse_args(argv)
    if args.scale < 1 or args.every < 1 or (args.frames is not None and args.frames < 1):
        parser.error("--scale, --every and --frames must be at least 1")
    try:
        scene = load_scene(Path(args.config))
        if args.grid:
            factor = args.grid[1] / scene["grid"][1]
            scene["grid"] = list(args.grid)
            for item in scene.get("emitters", []):  # keep the motion the same size on screen
                if "velocity" in item:
                    item["velocity"] = scale_velocity(item["velocity"], factor)
                if "jitter" in item:
                    item["jitter"] *= factor
            for key in ("buoyancy", "vorticity"):
                if key in scene:
                    scene[key] *= factor
            if "initial_swirl" in scene:
                scene["initial_swirl"]["speed"] *= factor
        if args.frames:
            scene["frames"] = args.frames
        report = render(scene, Path(args.out), args.scale, args.alpha, args.reverse, args.dye, args.every)
    except (ValueError, KeyError, OSError, RuntimeError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


def scale_velocity(value, factor: float):
    if value and isinstance(value[0], list):
        return [[frame, [c * factor for c in v]] for frame, v in value]
    return [c * factor for c in value]


if __name__ == "__main__":
    sys.exit(main())
