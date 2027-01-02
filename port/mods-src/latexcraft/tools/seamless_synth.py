"""
LatexCraft V3 Seamless & Anti-Repetition Procedural Texture Synthesis Library
=============================================================================

Production Python 3.14 + NumPy + Pillow library for authoring 100% mathematically
toroidal-seamless, anti-repetitive, LabPBR 1.3 synchronized textures for Minecraft
26.4 / NeoForge + Bliss Vulkan shaders.

Key Capabilities
----------------
1. Strictly Periodic / Toroidal Noise Primitives (zero wrap seams on [0, 1)^2):
   - `periodic_value_noise`: C2 quintic periodic value noise.
   - `periodic_perlin`: Exact 2D periodic gradient Perlin noise.
   - `torus_simplex_noise`: 4D Clifford-torus isotropic Simplex noise (zero axial
     grid bias, optional 2D temporal-loop phase for seamless animated fluids).
   - `periodic_fbm`: Multi-octave periodic fBM / ridged / billow turbulence.
   - `domain_warp_periodic`: Cyclic domain warping on the 2D torus.
   - `periodic_worley` & `periodic_voronoi_cracks`: Toroidal cellular Voronoi /
     Worley noise (F1, F2, F2-F1 cracks, cell hash, Euclidean/Manhattan/Chebyshev).

2. Phase-Randomized Fourier Synthesis & Anti-Repetition Conditioning:
   - `fourier_phase_synthesize`: Phase-randomized 2D FFT synthesis from an
     exemplar image OR power-law 1/f^beta amplitude spectrum.
   - `moisan_periodic_decompose`: Exact Moisan (2011) periodic+smooth FFT
     decomposition to eliminate wrap boundary ramps while preserving interior
     texture detail.
   - `make_seamless_fourier`: Converts/repairs any non-seamless tile into a
     smooth toroidal tile with optional low-frequency repetition attenuation.
   - `attenuate_macro_repetition`: Spectral low-frequency equalizer that removes
     tile-period blotches/vignettes without blurring micro-detail.

3. Wang-Tile & 4-Variant Natural Anti-Repetition Block Generator:
   - `generate_wang_tileset`: 2-edge-color Wang tileset (or 4-tile subset) with
     seamless edge stitching across arbitrary valid adjacencies.
   - `generate_natural_variants`: Generates 4 subtle mutually-compatible variants
     (`shared`, `d4_rotatable`, or `independent` edge modes) so natural stones,
     soils, barks, and colossal cathedral walls show zero tiling grid in-game.
   - `build_weighted_blockstate` & `build_variant_models`: Emits MC 26.4 weighted
     multi-variant blockstate & model JSON dicts ready to write.

4. Seamless Animated Strip Generator (Fluids, Molten Latex, Portals):
   - `generate_animated_fluid_strip`: Toroidal space-time periodic fluid/lava
     generator with zero spatial seams AND zero first-to-last frame loop jump.

5. Synchronized LabPBR 1.3 Material Engine (`_n` + `_s`):
   - `height_to_labpbr_normal`: Strictly periodic Scharr/Sobel normal map
     (OpenGL +Y up tangent space, R=Nx, G=Ny, B=AO, A=POM height [1..255]).
   - `make_labpbr_specular`: Strict LabPBR 1.3 specular map (R=perceptual
     smoothness, G=dielectric F0 [0..229] or metal ID [230..254], B=porosity
     [0..64] or SSS [65..255], A=emission [1..254] or 255=off).
   - `MATERIAL_PRESETS` & `save_pbr_trio`: Calibrated LatexCraft material presets
     and atomic PNG + `.mcmeta` trio saver.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import numpy as np
from PIL import Image

__all__ = [
    # Noise primitives
    "periodic_value_noise",
    "periodic_perlin",
    "torus_simplex_noise",
    "periodic_fbm",
    "domain_warp_periodic",
    "periodic_worley",
    "periodic_voronoi_cracks",
    # Periodic filtering & Fourier synthesis
    "periodic_gaussian_blur",
    "periodic_sobel",
    "moisan_periodic_decompose",
    "fourier_phase_synthesize",
    "attenuate_macro_repetition",
    "make_seamless_fourier",
    # Color & palette helpers
    "normalize01",
    "apply_palette_ramp",
    "blend_rgba",
    # Wang & multi-variant natural generators
    "generate_wang_tileset",
    "generate_natural_variants",
    "build_weighted_blockstate",
    "build_variant_models",
    # Animated fluid / portal strips
    "generate_animated_fluid_strip",
    # LabPBR 1.3
    "LABPBR_METALS",
    "MaterialSpec",
    "MATERIAL_PRESETS",
    "roughness_to_perceptual_smoothness",
    "height_to_labpbr_normal",
    "make_labpbr_specular",
    "generate_pbr_from_material",
    "save_pbr_trio",
]

# ---------------------------------------------------------------------------
# LabPBR 1.3 hardcoded metal IDs (Green channel 230..254)
# ---------------------------------------------------------------------------
LABPBR_METALS: Dict[str, int] = {
    "iron": 230,
    "gold": 231,
    "aluminum": 232,
    "chrome": 233,
    "copper": 234,
    "lead": 235,
    "platinum": 236,
    "silver": 237,
    "steel": 230,
    "rubber_steel": 233,
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _fade(t: np.ndarray) -> np.ndarray:
    """Quintic Perlin fade 6t^5 - 15t^4 + 10t^3 (C2 continuous)."""
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(int(seed) & 0xFFFFFFFFFFFFFFFF)


def normalize01(arr: np.ndarray, eps: float = 1e-8) -> np.ndarray:
    """Linearly rescale array to [0, 1] safely."""
    arr = np.asarray(arr, dtype=np.float32)
    lo = float(arr.min())
    hi = float(arr.max())
    if hi - lo < eps:
        return np.full_like(arr, 0.5, dtype=np.float32)
    return (arr - lo) / (hi - lo)


def _ensure_float_image(img_or_arr: Union[Image.Image, np.ndarray]) -> np.ndarray:
    if isinstance(img_or_arr, Image.Image):
        arr = np.asarray(img_or_arr.convert("RGBA"), dtype=np.float32) / 255.0
        return arr
    arr = np.asarray(img_or_arr, dtype=np.float32)
    if arr.max() > 1.5:
        arr = arr / 255.0
    return np.clip(arr, 0.0, 1.0)


def _to_uint8_rgba(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr)
    if arr.dtype == np.uint8:
        if arr.ndim == 2:
            rgb = np.stack([arr, arr, arr], axis=-1)
            a = np.full((*arr.shape, 1), 255, dtype=np.uint8)
            return np.concatenate([rgb, a], axis=-1)
        if arr.shape[-1] == 3:
            a = np.full((*arr.shape[:2], 1), 255, dtype=np.uint8)
            return np.concatenate([arr, a], axis=-1)
        return arr
    f = np.asarray(arr, dtype=np.float32)
    if f.max() <= 1.0001 and f.min() >= -0.0001:
        f = f * 255.0
    u8 = np.clip(np.rint(f), 0, 255).astype(np.uint8)
    return _to_uint8_rgba(u8)


# ---------------------------------------------------------------------------
# 1. Strictly Periodic / Toroidal Noise Primitives
# ---------------------------------------------------------------------------

def periodic_value_noise(
    h: int,
    w: int,
    period_y: int = 4,
    period_x: Optional[int] = None,
    seed: int = 0,
    offset_y: float = 0.0,
    offset_x: float = 0.0,
) -> np.ndarray:
    """Strictly toroidal C2-smooth value noise in [0, 1] of shape (h, w)."""
    py = max(1, int(round(period_y)))
    px = max(1, int(round(period_x if period_x is not None else py)))
    rng = _rng(seed)
    grid = rng.random((py, px), dtype=np.float32)

    ys = (np.arange(h, dtype=np.float32) / h + float(offset_y)) * py
    xs = (np.arange(w, dtype=np.float32) / w + float(offset_x)) * px

    iy0 = np.floor(ys).astype(np.int32)
    ix0 = np.floor(xs).astype(np.int32)
    fy = _fade(ys - iy0)[:, None]
    fx = _fade(xs - ix0)[None, :]

    y0 = np.mod(iy0, py)[:, None]
    y1 = np.mod(iy0 + 1, py)[:, None]
    x0 = np.mod(ix0, px)[None, :]
    x1 = np.mod(ix0 + 1, px)[None, :]

    v00 = grid[y0, x0]
    v01 = grid[y0, x1]
    v10 = grid[y1, x0]
    v11 = grid[y1, x1]

    top = v00 * (1.0 - fx) + v01 * fx
    bot = v10 * (1.0 - fx) + v11 * fx
    return (top * (1.0 - fy) + bot * fy).astype(np.float32)


def periodic_perlin(
    h: int,
    w: int,
    period_y: int = 4,
    period_x: Optional[int] = None,
    seed: int = 0,
    offset_y: float = 0.0,
    offset_x: float = 0.0,
    u_grid: Optional[np.ndarray] = None,
    v_grid: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Strictly toroidal 2D gradient Perlin noise in approximately [0, 1].

    Optional `u_grid` / `v_grid` (normalized [0, 1) coordinates of shape (h, w))
    allow seamless cyclic domain warping.
    """
    py = max(1, int(round(period_y)))
    px = max(1, int(round(period_x if period_x is not None else py)))
    rng = _rng(seed)
    angles = rng.uniform(0.0, 2.0 * np.pi, size=(py, px)).astype(np.float32)
    gx = np.cos(angles)
    gy = np.sin(angles)

    if u_grid is None or v_grid is None:
        ys = (np.arange(h, dtype=np.float32) / h + float(offset_y)) * py
        xs = (np.arange(w, dtype=np.float32) / w + float(offset_x)) * px
        Y, X = np.meshgrid(ys, xs, indexing="ij")
    else:
        Y = (np.asarray(v_grid, dtype=np.float32) + float(offset_y)) * py
        X = (np.asarray(u_grid, dtype=np.float32) + float(offset_x)) * px

    iy0 = np.floor(Y).astype(np.int32)
    ix0 = np.floor(X).astype(np.int32)
    dy = Y - iy0
    dx = X - ix0

    u = _fade(dx)
    v = _fade(dy)

    y0 = np.mod(iy0, py)
    y1 = np.mod(iy0 + 1, py)
    x0 = np.mod(ix0, px)
    x1 = np.mod(ix0 + 1, px)

    n00 = gx[y0, x0] * dx + gy[y0, x0] * dy
    n10 = gx[y0, x1] * (dx - 1.0) + gy[y0, x1] * dy
    n01 = gx[y1, x0] * dx + gy[y1, x0] * (dy - 1.0)
    n11 = gx[y1, x1] * (dx - 1.0) + gy[y1, x1] * (dy - 1.0)

    nx0 = n00 * (1.0 - u) + n10 * u
    nx1 = n01 * (1.0 - u) + n11 * u
    val = nx0 * (1.0 - v) + nx1 * v
    # Perlin gradient dot products span roughly [-0.707, +0.707]
    return np.clip(val * 0.70710678 + 0.5, 0.0, 1.0).astype(np.float32)


# 32 classic 4D Simplex unit-ish gradient vectors (Gustavson)
_GRAD4 = np.array(
    [
        [0, 1, 1, 1], [0, 1, 1, -1], [0, 1, -1, 1], [0, 1, -1, -1],
        [0, -1, 1, 1], [0, -1, 1, -1], [0, -1, -1, 1], [0, -1, -1, -1],
        [1, 0, 1, 1], [1, 0, 1, -1], [1, 0, -1, 1], [1, 0, -1, -1],
        [-1, 0, 1, 1], [-1, 0, 1, -1], [-1, 0, -1, 1], [-1, 0, -1, -1],
        [1, 1, 0, 1], [1, 1, 0, -1], [1, -1, 0, 1], [1, -1, 0, -1],
        [-1, 1, 0, 1], [-1, 1, 0, -1], [-1, -1, 0, 1], [-1, -1, 0, -1],
        [1, 1, 1, 0], [1, 1, -1, 0], [1, -1, 1, 0], [1, -1, -1, 0],
        [-1, 1, 1, 0], [-1, 1, -1, 0], [-1, -1, 1, 0], [-1, -1, -1, 0],
    ],
    dtype=np.float32,
)


def _simplex4d_eval(x: np.ndarray, y: np.ndarray, z: np.ndarray, w: np.ndarray, perm: np.ndarray) -> np.ndarray:
    """Vectorized 4D Simplex noise (Gustavson) returning approximately [-1, 1]."""
    F4 = (math.sqrt(5.0) - 1.0) / 4.0
    G4 = (5.0 - math.sqrt(5.0)) / 20.0

    s = (x + y + z + w) * F4
    i = np.floor(x + s).astype(np.int32)
    j = np.floor(y + s).astype(np.int32)
    k = np.floor(z + s).astype(np.int32)
    l = np.floor(w + s).astype(np.int32)

    t = (i + j + k + l) * G4
    x0 = x - (i - t)
    y0 = y - (j - t)
    z0 = z - (k - t)
    w0 = w - (l - t)

    # Rank coordinates (x0, y0, z0, w0) to find the 4D simplex traversal order
    rx = (x0 > y0).astype(np.int32) + (x0 > z0).astype(np.int32) + (x0 > w0).astype(np.int32)
    ry = (y0 >= x0).astype(np.int32) + (y0 > z0).astype(np.int32) + (y0 > w0).astype(np.int32)
    rz = (z0 >= x0).astype(np.int32) + (z0 >= y0).astype(np.int32) + (z0 > w0).astype(np.int32)
    rw = (w0 >= x0).astype(np.int32) + (w0 >= y0).astype(np.int32) + (w0 >= z0).astype(np.int32)

    i1 = (rx >= 3).astype(np.int32); j1 = (ry >= 3).astype(np.int32); k1 = (rz >= 3).astype(np.int32); l1 = (rw >= 3).astype(np.int32)
    i2 = (rx >= 2).astype(np.int32); j2 = (ry >= 2).astype(np.int32); k2 = (rz >= 2).astype(np.int32); l2 = (rw >= 2).astype(np.int32)
    i3 = (rx >= 1).astype(np.int32); j3 = (ry >= 1).astype(np.int32); k3 = (rz >= 1).astype(np.int32); l3 = (rw >= 1).astype(np.int32)

    ii = i & 255
    jj = j & 255
    kk = k & 255
    ll = l & 255

    out = np.zeros_like(x0, dtype=np.float32)
    corners = (
        (0, 0, 0, 0, 0.0),
        (i1, j1, k1, l1, G4),
        (i2, j2, k2, l2, 2.0 * G4),
        (i3, j3, k3, l3, 3.0 * G4),
        (1, 1, 1, 1, 4.0 * G4),
    )
    for di, dj, dk, dl, g_off in corners:
        xc = x0 - di + g_off
        yc = y0 - dj + g_off
        zc = z0 - dk + g_off
        wc = w0 - dl + g_off
        tc = 0.6 - xc * xc - yc * yc - zc * zc - wc * wc
        mask = tc > 0.0
        if np.any(mask):
            gi = perm[(ii + di + perm[(jj + dj + perm[(kk + dk + perm[(ll + dl) & 255]) & 255]) & 255]) & 255] & 31
            gv = _GRAD4[gi]
            t2 = np.where(mask, tc * tc, 0.0)
            dot = gv[..., 0] * xc + gv[..., 1] * yc + gv[..., 2] * zc + gv[..., 3] * wc
            out += (t2 * t2) * dot

    return (27.0 * out).astype(np.float32)


def torus_simplex_noise(
    h: int,
    w: int,
    freq_y: float = 4.0,
    freq_x: Optional[float] = None,
    seed: int = 0,
    time_phase: float = 0.0,
    time_radius: float = 0.0,
    u_grid: Optional[np.ndarray] = None,
    v_grid: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    True 4D Clifford-torus isotropic Simplex noise in [0, 1].

    Maps normalized tile coords (u, v) in [0, 1)^2 onto a flat 4D torus:
        (R_x cos 2pi*u, R_x sin 2pi*u, R_y cos 2pi*v, R_y sin 2pi*v)
    Because the embedding is strictly periodic in u and v, the resulting noise
    is 100% mathematically seamless in H and V with ZERO axial/lattice grid bias.

    When `time_radius > 0`, shifts the 4D torus smoothly along a closed loop
    parameterized by `time_phase` in [0, 1) so animated strips loop seamlessly!
    """
    fy = max(0.5, float(freq_y))
    fx = max(0.5, float(freq_x if freq_x is not None else fy))
    rng = _rng(seed)
    p = rng.permutation(256).astype(np.int32)
    perm = np.concatenate([p, p])

    if u_grid is None or v_grid is None:
        v = np.arange(h, dtype=np.float32) / h
        u = np.arange(w, dtype=np.float32) / w
        V, U = np.meshgrid(v, u, indexing="ij")
    else:
        U = np.asarray(u_grid, dtype=np.float32)
        V = np.asarray(v_grid, dtype=np.float32)

    rx = fx / (2.0 * math.pi)
    ry = fy / (2.0 * math.pi)
    ang_u = 2.0 * math.pi * U
    ang_v = 2.0 * math.pi * V

    # Random base offset so different seeds explore distant regions of 4D space
    base = rng.uniform(-50.0, 50.0, size=4).astype(np.float32)
    tr = float(time_radius)
    tp = 2.0 * math.pi * float(time_phase)
    # Closed-loop periodic time perturbation in 4D (continuous & periodic at tp=0, 2pi)
    dt0 = tr * math.cos(tp)
    dt1 = tr * math.sin(tp)
    dt2 = tr * math.cos(tp + 1.0471975)
    dt3 = tr * math.sin(tp + 1.0471975)

    x4 = base[0] + rx * np.cos(ang_u) + dt0
    y4 = base[1] + rx * np.sin(ang_u) + dt1
    z4 = base[2] + ry * np.cos(ang_v) + dt2
    w4 = base[3] + ry * np.sin(ang_v) + dt3

    val = _simplex4d_eval(x4, y4, z4, w4, perm)
    return np.clip(val * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)


def periodic_fbm(
    h: int,
    w: int,
    base_freq: int = 4,
    octaves: int = 4,
    lacunarity: float = 2.0,
    gain: float = 0.5,
    seed: int = 0,
    noise_fn: str = "perlin",
    ridged: bool = False,
    billow: bool = False,
    freq_x: Optional[int] = None,
    time_phase: float = 0.0,
    time_radius: float = 0.0,
    u_grid: Optional[np.ndarray] = None,
    v_grid: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Strictly periodic multi-octave fBM / ridged / billow noise in [0, 1].

    Parameters
    ----------
    noise_fn : {"perlin", "simplex", "value"}
        Underlying toroidal noise primitive.
    ridged : bool
        If True, uses 1 - |2n - 1| squared ridges (great for volcanic rock,
        obsidian veins, bark crevices, molten cracks).
    billow : bool
        If True, uses |2n - 1| puffy lobes (great for clouds, foam, moss).
    """
    fy0 = max(1, int(round(base_freq)))
    fx0 = max(1, int(round(freq_x if freq_x is not None else fy0)))
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    amp_sum = 0.0

    for oct_idx in range(max(1, int(octaves))):
        scale = lacunarity ** oct_idx
        fy = max(1, int(round(fy0 * scale)))
        fx = max(1, int(round(fx0 * scale)))
        s = seed + oct_idx * 7919 + 17

        if noise_fn == "simplex":
            n = torus_simplex_noise(
                h, w, freq_y=fy, freq_x=fx, seed=s,
                time_phase=time_phase, time_radius=time_radius * (1.0 + 0.35 * oct_idx),
                u_grid=u_grid, v_grid=v_grid,
            )
        elif noise_fn == "value":
            n = periodic_value_noise(h, w, period_y=fy, period_x=fx, seed=s)
        else:
            n = periodic_perlin(
                h, w, period_y=fy, period_x=fx, seed=s,
                u_grid=u_grid, v_grid=v_grid,
            )

        if ridged:
            n = 1.0 - np.abs(2.0 * n - 1.0)
            n = n * n
        elif billow:
            n = np.abs(2.0 * n - 1.0)

        acc += amp * n
        amp_sum += amp
        amp *= gain

    return np.clip(acc / max(amp_sum, 1e-8), 0.0, 1.0).astype(np.float32)


def domain_warp_periodic(
    h: int,
    w: int,
    base_freq: int = 4,
    octaves: int = 4,
    warp_strength: float = 0.12,
    warp_freq: int = 3,
    warp_octaves: int = 2,
    seed: int = 0,
    noise_fn: str = "perlin",
    ridged: bool = False,
    time_phase: float = 0.0,
    time_radius: float = 0.0,
) -> np.ndarray:
    """
    Domain-warped toroidal fBM — ideal for glossy flowing latex, molten lava
    veins, swirled goo, and organic rubber stone without any tile seams.
    """
    v = np.arange(h, dtype=np.float32) / h
    u = np.arange(w, dtype=np.float32) / w
    V, U = np.meshgrid(v, u, indexing="ij")

    du = periodic_fbm(
        h, w, base_freq=warp_freq, octaves=warp_octaves, seed=seed + 101,
        noise_fn=noise_fn, time_phase=time_phase, time_radius=time_radius,
    ) - 0.5
    dv = periodic_fbm(
        h, w, base_freq=warp_freq, octaves=warp_octaves, seed=seed + 211,
        noise_fn=noise_fn, time_phase=time_phase, time_radius=time_radius,
    ) - 0.5

    u_warped = np.mod(U + warp_strength * du, 1.0)
    v_warped = np.mod(V + warp_strength * dv, 1.0)

    return periodic_fbm(
        h, w, base_freq=base_freq, octaves=octaves, seed=seed + 307,
        noise_fn=noise_fn, ridged=ridged,
        time_phase=time_phase, time_radius=time_radius,
        u_grid=u_warped, v_grid=v_warped,
    )


def periodic_worley(
    h: int,
    w: int,
    cells_y: int = 6,
    cells_x: Optional[int] = None,
    seed: int = 0,
    jitter: float = 0.85,
    metric: str = "euclidean",
    mode: str = "f2_minus_f1",
    return_all: bool = False,
) -> Union[np.ndarray, Dict[str, np.ndarray]]:
    """
    Strictly toroidal Worley / Voronoi cellular noise across all 9 wrapped shifts.

    Every cobble, facet, bubble, and fracture wraps cleanly across left/right
    and top/bottom edges with ZERO boundary cuts.

    Parameters
    ----------
    mode : {"f1", "f2", "f2_minus_f1", "cell_hash", "cell_id"}
    metric : {"euclidean", "manhattan", "chebyshev"}
    return_all : bool
        If True, returns dict with keys ``f1``, ``f2``, ``f2_minus_f1``,
        ``cell_hash``, ``cell_id``.
    """
    cy = max(1, int(round(cells_y)))
    cx = max(1, int(round(cells_x if cells_x is not None else cy)))
    rng = _rng(seed)

    # Feature points inside each cell [0..cy-1] x [0..cx-1]
    j = float(np.clip(jitter, 0.0, 1.0))
    px = (0.5 - 0.5 * j) + j * rng.random((cy, cx), dtype=np.float32)
    py = (0.5 - 0.5 * j) + j * rng.random((cy, cx), dtype=np.float32)
    cell_hash_grid = rng.random((cy, cx), dtype=np.float32)
    cell_id_grid = np.arange(cy * cx, dtype=np.int32).reshape(cy, cx)

    ys = (np.arange(h, dtype=np.float32) + 0.5) / h * cy
    xs = (np.arange(w, dtype=np.float32) + 0.5) / w * cx
    Y, X = np.meshgrid(ys, xs, indexing="ij")

    iy = np.floor(Y).astype(np.int32)
    ix = np.floor(X).astype(np.int32)

    f1 = np.full((h, w), 1e9, dtype=np.float32)
    f2 = np.full((h, w), 1e9, dtype=np.float32)
    best_hash = np.zeros((h, w), dtype=np.float32)
    best_id = np.zeros((h, w), dtype=np.int32)

    for dy in (-1, 0, 1):
        ny = np.mod(iy + dy, cy)
        for dx in (-1, 0, 1):
            nx = np.mod(ix + dx, cx)
            # Coordinates of neighbor feature point in local continuous cell space
            fy_pt = (iy + dy) + py[ny, nx]
            fx_pt = (ix + dx) + px[ny, nx]
            diff_y = np.abs(Y - fy_pt)
            diff_x = np.abs(X - fx_pt)

            if metric == "manhattan":
                d = diff_x + diff_y
            elif metric == "chebyshev":
                d = np.maximum(diff_x, diff_y)
            else:
                d = np.sqrt(diff_x * diff_x + diff_y * diff_y)

            better1 = d < f1
            better2 = (~better1) & (d < f2)

            f2 = np.where(better1, f1, np.where(better2, d, f2))
            f1 = np.where(better1, d, f1)
            best_hash = np.where(better1, cell_hash_grid[ny, nx], best_hash)
            best_id = np.where(better1, cell_id_grid[ny, nx], best_id)

    edge_dist = np.maximum(f2 - f1, 0.0)
    results = {
        "f1": normalize01(f1),
        "f2": normalize01(f2),
        "f2_minus_f1": normalize01(edge_dist),
        "f2_minus_f1_raw": edge_dist.astype(np.float32),
        "cell_hash": best_hash.astype(np.float32),
        "cell_id": best_id,
    }
    if return_all:
        return results
    if mode not in results:
        raise ValueError(f"Unknown periodic_worley mode {mode!r}")
    return results[mode]


def periodic_voronoi_cracks(
    h: int,
    w: int,
    cells_y: int = 6,
    cells_x: Optional[int] = None,
    crack_width: float = 0.08,
    warp_strength: float = 0.04,
    seed: int = 0,
    jitter: float = 0.85,
) -> Dict[str, np.ndarray]:
    """
    Toroidal organic stone/cobble/magma fracture generator.

    Returns dict with:
      - ``crack_mask``: [0, 1] smooth mask where 1.0 = deep crack/mortar
      - ``stone_height``: [0, 1] beveled convex stone surface height
      - ``cell_hash``: [0, 1] per-cell tone variation
    """
    # Optional slight periodic warp of crack lookup via super-sampled coordinate warp
    raw = periodic_worley(h, w, cells_y=cells_y, cells_x=cells_x, seed=seed, jitter=jitter, return_all=True)
    d = raw["f2_minus_f1_raw"]
    if warp_strength > 0.0:
        w_n = (periodic_fbm(h, w, base_freq=max(4, cells_y), octaves=3, seed=seed + 555) - 0.5) * 2.0
        d = np.maximum(d + warp_strength * w_n, 0.0)

    cw = max(1e-4, float(crack_width))
    # Smoothstep bevel from crack floor (0) to stone plateau (1)
    t = np.clip(d / cw, 0.0, 1.0)
    plateau = t * t * (3.0 - 2.0 * t)
    crack_mask = 1.0 - plateau
    # Combine stone bevel + subtle dome (1 - f1) + per-stone height variation
    stone_height = np.clip(
        0.15 + 0.65 * plateau * (0.82 + 0.18 * (1.0 - raw["f1"])) + 0.14 * raw["cell_hash"],
        0.0,
        1.0,
    ).astype(np.float32)
    return {
        "crack_mask": crack_mask.astype(np.float32),
        "stone_height": stone_height,
        "cell_hash": raw["cell_hash"],
    }


# ---------------------------------------------------------------------------
# 2. Periodic Filtering, Moisan Decomposition & Fourier Phase Synthesis
# ---------------------------------------------------------------------------

def periodic_gaussian_blur(arr: np.ndarray, sigma: float) -> np.ndarray:
    """Exact toroidal Gaussian blur via 2D FFT (zero edge clamping artifacts)."""
    arr = np.asarray(arr, dtype=np.float32)
    if sigma <= 1e-4:
        return arr.copy()
    h, w = arr.shape[:2]
    fy = np.fft.fftfreq(h).astype(np.float32)
    fx = np.fft.fftfreq(w).astype(np.float32)
    FX, FY = np.meshgrid(fx, fy)
    kernel = np.exp(-2.0 * (math.pi ** 2) * (sigma ** 2) * (FX * FX + FY * FY)).astype(np.float32)

    if arr.ndim == 2:
        return np.fft.ifft2(np.fft.fft2(arr) * kernel).real.astype(np.float32)
    out = np.empty_like(arr, dtype=np.float32)
    for c in range(arr.shape[2]):
        out[..., c] = np.fft.ifft2(np.fft.fft2(arr[..., c]) * kernel).real.astype(np.float32)
    return out


def periodic_sobel(height: np.ndarray, use_scharr: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    """
    Strictly toroidal (wrap-around) image gradient (dh/dx, dh/dy_down).

    Uses np.roll so left/right and top/bottom edges wrap cleanly with ZERO
    normal-map edge seams.
    """
    h = np.asarray(height, dtype=np.float32)
    tl = np.roll(np.roll(h, 1, axis=0), 1, axis=1)
    tc = np.roll(h, 1, axis=0)
    tr = np.roll(np.roll(h, 1, axis=0), -1, axis=1)
    ml = np.roll(h, 1, axis=1)
    mr = np.roll(h, -1, axis=1)
    bl = np.roll(np.roll(h, -1, axis=0), 1, axis=1)
    bc = np.roll(h, -1, axis=0)
    br = np.roll(np.roll(h, -1, axis=0), -1, axis=1)

    if use_scharr:
        # Rotational-symmetry-optimal Scharr weights (3, 10, 3) / 32
        dhdx = (3.0 * (tr - tl) + 10.0 * (mr - ml) + 3.0 * (br - bl)) / 32.0
        dhdy = (3.0 * (bl - tl) + 10.0 * (bc - tc) + 3.0 * (br - tr)) / 32.0
    else:
        dhdx = ((tr - tl) + 2.0 * (mr - ml) + (br - bl)) / 8.0
        dhdy = ((bl - tl) + 2.0 * (bc - tc) + (br - tr)) / 8.0
    return dhdx.astype(np.float32), dhdy.astype(np.float32)


def moisan_periodic_decompose(arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """
    Exact Moisan (2011) Periodic + Smooth Image Decomposition via 2D FFT.

    Decomposes an image `u` into `u = p + s`, where `p` is strictly periodic
    (preserving all interior edges and texture) and `s` is the minimal smooth
    harmonic component carrying the boundary discontinuities.

    Works on 2D (H, W) or 3D (H, W, C) float arrays.
    """
    u = np.asarray(arr, dtype=np.float64)
    h, w = u.shape[:2]

    def _decomp_2d(ch: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        v = np.zeros_like(ch, dtype=np.float64)
        # Boundary jump field
        v[0, :] += ch[-1, :] - ch[0, :]
        v[-1, :] += ch[0, :] - ch[-1, :]
        v[:, 0] += ch[:, -1] - ch[:, 0]
        v[:, -1] += ch[:, 0] - ch[:, -1]

        q = np.arange(h, dtype=np.float64)[:, None]
        p_idx = np.arange(w, dtype=np.float64)[None, :]
        denom = 2.0 * np.cos(2.0 * math.pi * q / h) + 2.0 * np.cos(2.0 * math.pi * p_idx / w) - 4.0
        denom[0, 0] = 1.0

        v_hat = np.fft.fft2(v)
        s_hat = v_hat / denom
        s_hat[0, 0] = 0.0
        s = np.fft.ifft2(s_hat).real
        p = ch - s
        return p.astype(np.float32), s.astype(np.float32)

    if u.ndim == 2:
        return _decomp_2d(u)
    p_out = np.empty_like(u, dtype=np.float32)
    s_out = np.empty_like(u, dtype=np.float32)
    for c in range(u.shape[2]):
        p_out[..., c], s_out[..., c] = _decomp_2d(u[..., c])
    return p_out, s_out


def fourier_phase_synthesize(
    source: Optional[Union[Image.Image, np.ndarray]] = None,
    size: Tuple[int, int] = (64, 64),
    beta: float = 1.8,
    seed: int = 0,
    low_freq_cutoff: float = 1.8,
    preserve_low_k: int = 0,
    match_stats: bool = True,
) -> np.ndarray:
    """
    Phase-randomized 2D Fourier texture synthesis (Galerne-Gousseau-Morel RPN).

    - If `source` is provided (Image or HxW / HxWxC float array in [0, 1]),
      extracts its periodic amplitude spectrum via Moisan decomposition, applies
      a shared conjugate-symmetric random phase across all channels (preserving
      inter-channel color correlations!), and returns a brand-new 100% seamless
      non-repetitive texture with identical spectral character!
    - If `source` is None, synthesizes a 2D grayscale field with isotropic power
      spectrum `1 / (r^2 + c^2)^(beta/2)` and attenuated low-frequency harmonics
      (`r < low_freq_cutoff`) to eliminate tile-grid repetition!
    """
    rng = _rng(seed)

    def _random_hermitian_phase(h: int, w: int) -> np.ndarray:
        # Random real white noise -> FFT phase is guaranteed Hermitian-symmetric!
        white = rng.standard_normal((h, w))
        fw = np.fft.fft2(white)
        mag = np.abs(fw)
        phase = np.where(mag > 1e-12, fw / np.maximum(mag, 1e-12), 1.0 + 0.0j)
        phase[0, 0] = 1.0 + 0.0j
        return phase

    if source is None:
        h, w = int(size[0]), int(size[1])
        fy = np.fft.fftfreq(h) * h
        fx = np.fft.fftfreq(w) * w
        FX, FY = np.meshgrid(fx, fy)
        R = np.sqrt(FX * FX + FY * FY)
        amp = np.where(R > 0.0, 1.0 / np.power(R + 0.35, beta * 0.5), 0.0)
        if low_freq_cutoff > 0.0:
            # Smoothly damp tile-period 1-2 cycle macro-blobs
            damp = np.clip((R / low_freq_cutoff) ** 2, 0.0, 1.0)
            amp = amp * (0.15 + 0.85 * damp)
        phase = _random_hermitian_phase(h, w)
        field = np.fft.ifft2(amp * phase).real.astype(np.float32)
        return normalize01(field)

    arr = _ensure_float_image(source)
    was_2d = arr.ndim == 2
    if was_2d:
        arr = arr[..., None]
    h, w, ch = arr.shape
    has_alpha = ch == 4
    rgb = arr[..., :3] if has_alpha else arr

    p_part, _ = moisan_periodic_decompose(rgb)
    phase = _random_hermitian_phase(h, w)

    fy = np.fft.fftfreq(h) * h
    fx = np.fft.fftfreq(w) * w
    FX, FY = np.meshgrid(fx, fy)
    R = np.sqrt(FX * FX + FY * FY)

    # Optionally damp 1-cycle macro-blobs
    damp_mask = np.ones((h, w), dtype=np.float64)
    if low_freq_cutoff > 0.0:
        low_zone = (R > 0.0) & (R < low_freq_cutoff)
        damp_mask = np.where(low_zone, 0.25 + 0.75 * (R / low_freq_cutoff) ** 2, 1.0)
        damp_mask[0, 0] = 1.0

    syn = np.empty_like(rgb, dtype=np.float32)
    for c in range(rgb.shape[2]):
        F = np.fft.fft2(p_part[..., c].astype(np.float64))
        # Preserve DC and optionally lowest k frequencies; randomize phase elsewhere
        if preserve_low_k > 0:
            keep = R <= preserve_low_k
            F_new = np.where(keep, F, np.abs(F) * phase)
        else:
            F_new = np.abs(F) * phase
            F_new[0, 0] = F[0, 0]
        F_new = F_new * damp_mask
        out_c = np.fft.ifft2(F_new).real.astype(np.float32)
        if match_stats:
            src_mean = float(rgb[..., c].mean())
            src_std = float(rgb[..., c].std())
            cur_std = float(out_c.std())
            if cur_std > 1e-6 and src_std > 1e-6:
                out_c = (out_c - float(out_c.mean())) * (src_std / cur_std) + src_mean
            else:
                out_c = np.full_like(out_c, src_mean)
        syn[..., c] = np.clip(out_c, 0.0, 1.0)

    if has_alpha:
        syn = np.concatenate([syn, arr[..., 3:4]], axis=-1)
    if was_2d:
        return syn[..., 0]
    return syn


def attenuate_macro_repetition(
    arr: np.ndarray,
    low_freq_damping: float = 0.55,
    cutoff_cycles: float = 2.2,
    preserve_std: bool = True,
) -> np.ndarray:
    """
    Spectral anti-repetition filter: gently attenuates 1..2 cycle/tile macro
    blobs, diagonal waves, and vignette gradients while preserving crisp mid
    and high-frequency material detail and exact mean color.
    """
    f = np.asarray(arr, dtype=np.float32)
    was_2d = f.ndim == 2
    if was_2d:
        f = f[..., None]
    h, w, ch = f.shape
    rgb_ch = min(ch, 3)

    fy = np.fft.fftfreq(h) * h
    fx = np.fft.fftfreq(w) * w
    FX, FY = np.meshgrid(fx, fy)
    R = np.sqrt(FX * FX + FY * FY)

    # Smooth attenuation curve in [1 - low_freq_damping .. 1.0] for 0 < R <= cutoff
    t = np.clip(R / max(cutoff_cycles, 0.5), 0.0, 1.0)
    smooth = t * t * (3.0 - 2.0 * t)
    gain = (1.0 - float(np.clip(low_freq_damping, 0.0, 0.92))) + float(np.clip(low_freq_damping, 0.0, 0.92)) * smooth
    gain[0, 0] = 1.0

    out = f.copy()
    for c in range(rgb_ch):
        src = f[..., c].astype(np.float64)
        src_mean = float(src.mean())
        src_std = float(src.std())
        F = np.fft.fft2(src) * gain
        rec = np.fft.ifft2(F).real
        if preserve_std and src_std > 1e-6:
            cur_std = float(rec.std())
            if cur_std > 1e-6:
                # Blend 60% variance preservation so macro-variance drops naturally without over-sharpening grain
                scale = 0.6 * (src_std / cur_std) + 0.4
                rec = (rec - float(rec.mean())) * min(scale, 1.45) + src_mean
        out[..., c] = np.clip(rec, 0.0, 1.0).astype(np.float32)

    return out[..., 0] if was_2d else out


def make_seamless_fourier(
    img_or_arr: Union[Image.Image, np.ndarray],
    low_freq_damping: float = 0.40,
    edge_blend_ratio: float = 0.14,
    seed: int = 0,
) -> np.ndarray:
    """
    Repairs an existing non-seamless image into a strictly toroidal seamless tile:
    1. Applies Moisan periodic decomposition (kills wrap ramps with minimal edit).
    2. Softly cross-fades residual edge discontinuity via half-tile roll + raised
       cosine blend in a narrow edge ribbon if any edge seam persists.
    3. Applies spectral anti-repetition attenuation so 3x3 tiling looks natural.
    """
    arr = _ensure_float_image(img_or_arr)
    was_2d = arr.ndim == 2
    if was_2d:
        arr = arr[..., None]
    h, w, ch = arr.shape
    has_alpha = ch == 4
    rgb = arr[..., :3] if has_alpha else arr

    p_part, _ = moisan_periodic_decompose(rgb)
    # Match original channel mean/range after periodic decomposition
    for c in range(rgb.shape[2]):
        p_part[..., c] = np.clip(p_part[..., c] - p_part[..., c].mean() + rgb[..., c].mean(), 0.0, 1.0)

    if edge_blend_ratio > 0.0:
        # Smooth toroidal feather with phase-synthesized fill strictly on the outer ribbon
        rpn = fourier_phase_synthesize(p_part, seed=seed, low_freq_cutoff=2.0)
        v = np.abs(np.linspace(-1.0, 1.0, h, endpoint=False, dtype=np.float32))
        u = np.abs(np.linspace(-1.0, 1.0, w, endpoint=False, dtype=np.float32))
        # Distance from nearest edge in [0, 1]
        ey = np.minimum(np.arange(h), h - 1 - np.arange(h)).astype(np.float32) / max(1.0, h * edge_blend_ratio)
        ex = np.minimum(np.arange(w), w - 1 - np.arange(w)).astype(np.float32) / max(1.0, w * edge_blend_ratio)
        m = np.minimum(np.clip(ey[:, None], 0.0, 1.0), np.clip(ex[None, :], 0.0, 1.0))
        m = m * m * (3.0 - 2.0 * m)
        # Keep 100% interior detail, gently blend only edge-adjacent pixels toward phase-coherent wrap
        p_part = p_part * (0.45 + 0.55 * m[..., None]) + rpn * (0.55 * (1.0 - m[..., None]))

    if low_freq_damping > 0.0:
        p_part = attenuate_macro_repetition(p_part, low_freq_damping=low_freq_damping)

    if has_alpha:
        out = np.concatenate([p_part, arr[..., 3:4]], axis=-1)
    else:
        out = p_part
    return out[..., 0] if was_2d else out


# ---------------------------------------------------------------------------
# 3. Color & Palette Helpers
# ---------------------------------------------------------------------------

def apply_palette_ramp(
    field: np.ndarray,
    stops: Sequence[Tuple[float, Tuple[int, int, int]]],
    alpha: float = 1.0,
) -> np.ndarray:
    """
    Map a scalar [0, 1] field through an RGB color ramp -> float32 RGBA (H, W, 4).

    Example:
        stops = [(0.0, (18, 18, 26)), (0.5, (42, 44, 58)), (1.0, (78, 82, 98))]
    """
    f = np.clip(np.asarray(field, dtype=np.float32), 0.0, 1.0)
    ordered = sorted(stops, key=lambda x: x[0])
    pos = np.array([s[0] for s in ordered], dtype=np.float32)
    cols = np.array([[c / 255.0 for c in s[1]] for s in ordered], dtype=np.float32)

    out = np.empty((*f.shape, 4), dtype=np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(f, pos, cols[:, ch])
    out[..., 3] = float(np.clip(alpha, 0.0, 1.0))
    return out


def blend_rgba(base: np.ndarray, overlay: np.ndarray, mask: Union[float, np.ndarray]) -> np.ndarray:
    """Linear blend of two float32 [0, 1] RGBA arrays by scalar or (H, W) mask."""
    b = _ensure_float_image(base)
    o = _ensure_float_image(overlay)
    m = np.asarray(mask, dtype=np.float32)
    if m.ndim == 2:
        m = m[..., None]
    m = np.clip(m, 0.0, 1.0)
    return np.clip(b * (1.0 - m) + o * m, 0.0, 1.0).astype(np.float32)


# ---------------------------------------------------------------------------
# 4. Wang-Tile & 4-Variant Natural Anti-Repetition Block Generator
# ---------------------------------------------------------------------------

def _diamond_interior_mask(h: int, w: int, margin: float = 0.18) -> np.ndarray:
    """
    Smooth raised-cosine mask that equals 0.0 along all 4 tile borders (width =
    `margin`) and 1.0 inside the tile core. Used to share seamless edge strips
    across Wang / multi-variant natural tiles.
    """
    y = np.arange(h, dtype=np.float32)
    x = np.arange(w, dtype=np.float32)
    dy = np.minimum(y + 0.5, h - 0.5 - y) / max(1.0, h * margin)
    dx = np.minimum(x + 0.5, w - 0.5 - x) / max(1.0, w * margin)
    my = np.clip(dy, 0.0, 1.0)
    mx = np.clip(dx, 0.0, 1.0)
    my = my * my * (3.0 - 2.0 * my)
    mx = mx * mx * (3.0 - 2.0 * mx)
    return (my[:, None] * mx[None, :]).astype(np.float32)


def _d4_symmetrize(arr: np.ndarray) -> np.ndarray:
    """Average an array over all 8 symmetries of the square (D4 group)."""
    acc = np.zeros_like(arr, dtype=np.float32)
    cur = arr.astype(np.float32)
    for _ in range(4):
        acc += cur
        acc += np.flip(cur, axis=1)
        cur = np.rot90(cur, k=1, axes=(0, 1))
    return acc / 8.0


def generate_wang_tileset(
    size: int,
    field_fn: Callable[[int, int, int], np.ndarray],
    num_colors: int = 2,
    seed: int = 0,
    subset_indices: Optional[Sequence[Tuple[int, int, int, int]]] = None,
) -> Dict[Tuple[int, int, int, int], np.ndarray]:
    """
    Generate edge-matched 2D Wang tiles keyed by `(north, east, south, west)` edge
    color IDs in `0..num_colors-1`.

    Any two tiles whose touching edges share the same color ID stitch with ZERO
    seam! `field_fn(h, w, seed)` should return a periodic float32 array of shape
    `(h, w)` or `(h, w, C)` in `[0, 1]`.

    If `subset_indices` is None and `num_colors == 2`, generates all 16 classic
    2-color Wang tiles (or pass e.g. 4 tuples for a lightweight 4-tile set).
    """
    h = w = int(size)
    # Pre-generate one periodic edge strip field per edge color (horizontal & vertical)
    h_edges = [field_fn(h, w, seed + 1000 + c) for c in range(num_colors)]
    v_edges = [field_fn(h, w, seed + 2000 + c) for c in range(num_colors)]

    # Diamond partition weights for N/E/S/W quadrants + smooth interior blend
    v = np.linspace(-1.0, 1.0, h, endpoint=False, dtype=np.float32) + 1.0 / h
    u = np.linspace(-1.0, 1.0, w, endpoint=False, dtype=np.float32) + 1.0 / w
    Y, X = np.meshgrid(v, u, indexing="ij")

    # Distance to each border (smaller = closer to that border)
    dN = np.clip(1.0 + Y, 0.0, 2.0)  # 0 at top (Y=-1)
    dS = np.clip(1.0 - Y, 0.0, 2.0)  # 0 at bottom (Y=+1)
    dW = np.clip(1.0 + X, 0.0, 2.0)  # 0 at left (X=-1)
    dE = np.clip(1.0 - X, 0.0, 2.0)  # 0 at right (X=+1)

    # Sharp softmax-like inverse distance weights so each border equals 100% its edge color
    eps = 1e-4
    p = 4.0
    wN = 1.0 / np.power(dN + eps, p)
    wS = 1.0 / np.power(dS + eps, p)
    wW = 1.0 / np.power(dW + eps, p)
    wE = 1.0 / np.power(dE + eps, p)
    wSum = wN + wS + wW + wE
    wN /= wSum; wS /= wSum; wW /= wSum; wE /= wSum

    interior = _diamond_interior_mask(h, w, margin=0.22)

    if subset_indices is None:
        tuples = [
            (n, e, s, we)
            for n in range(num_colors)
            for e in range(num_colors)
            for s in range(num_colors)
            for we in range(num_colors)
        ]
    else:
        tuples = list(subset_indices)

    tiles: Dict[Tuple[int, int, int, int], np.ndarray] = {}
    for idx, (n_c, e_c, s_c, w_c) in enumerate(tuples):
        center = field_fn(h, w, seed + 5000 + idx * 97)
        # Expand weights if multi-channel
        if center.ndim == 3:
            wn, we_w, ws, ww = wN[..., None], wE[..., None], wS[..., None], wW[..., None]
            imask = interior[..., None]
        else:
            wn, we_w, ws, ww = wN, wE, wS, wW
            imask = interior

        # For matching N-to-S edges, both use h_edges[color] (periodic in Y -> top==bottom!)
        # For matching W-to-E edges, both use v_edges[color] (periodic in X -> left==right!)
        border_mix = (
            wn * h_edges[n_c]
            + ws * h_edges[s_c]
            + we_w * v_edges[e_c]
            + ww * v_edges[w_c]
        )
        tile = border_mix * (1.0 - 0.72 * imask) + center * (0.72 * imask)
        tiles[(n_c, e_c, s_c, w_c)] = np.clip(tile, 0.0, 1.0).astype(np.float32)

    return tiles


def generate_natural_variants(
    tile_fn: Callable[[int, int, int], Tuple[np.ndarray, np.ndarray]],
    size: int = 64,
    num_variants: int = 4,
    seed: int = 0,
    edge_lock_mode: str = "d4_rotatable",
    edge_margin: float = 0.16,
    tone_jitter: float = 0.018,
    low_freq_damping: float = 0.35,
) -> List[Tuple[np.ndarray, np.ndarray]]:
    """
    Generate `num_variants` (default 4) subtle seamless natural block variants
    returning a list of `(albedo_rgba_f32, height_f32)` tuples.

    Parameters
    ----------
    tile_fn : callable(h, w, seed) -> (albedo_rgba_f32, height_f32)
        Generator function producing one toroidal seamless `(albedo, height)` pair.
    edge_lock_mode : {"d4_rotatable", "shared", "independent"}
        - ``"d4_rotatable"`` (RECOMMENDED for terrain/stone/floors): All 4 variants
          share a D4-symmetric seamless border ribbon, so ANY variant at ANY
          90-degree Minecraft blockstate rotation (`y=0/90/180/270`) stitches
          100% seamlessly next to ANY other variant at ANY rotation!
        - ``"shared"``: All variants share the exact same seamless border ribbon
          (ideal for directional textures like bark or horizontal strata where
          variants shouldn't be 90-deg rotated).
        - ``"independent"``: Each variant is independently toroidal seamless with
          matched global color mean.
    """
    h = w = int(size)
    rng = _rng(seed + 4242)

    base_alb, base_h = tile_fn(h, w, seed)
    base_alb = _ensure_float_image(base_alb)
    base_h = np.asarray(base_h, dtype=np.float32)

    if edge_lock_mode == "d4_rotatable":
        edge_alb = _d4_symmetrize(base_alb)
        edge_h = _d4_symmetrize(base_h)
    else:
        edge_alb = base_alb
        edge_h = base_h

    inner_mask = _diamond_interior_mask(h, w, margin=edge_margin)
    inner_mask_c = inner_mask[..., None]

    variants: List[Tuple[np.ndarray, np.ndarray]] = []
    base_rgb_mean = base_alb[..., :3].mean(axis=(0, 1), keepdims=True)

    for idx in range(max(1, int(num_variants))):
        if idx == 0 and edge_lock_mode == "independent":
            alb_i, h_i = base_alb.copy(), base_h.copy()
        else:
            alb_i, h_i = tile_fn(h, w, seed + (idx + 1) * 1307)
            alb_i = _ensure_float_image(alb_i)
            h_i = np.asarray(h_i, dtype=np.float32)

        # Match global mean so no variant pops out as a noticeably brighter block
        cur_mean = alb_i[..., :3].mean(axis=(0, 1), keepdims=True)
        jitter = rng.uniform(-tone_jitter, tone_jitter, size=(1, 1, 3)).astype(np.float32) if idx > 0 else 0.0
        alb_i_rgb = np.clip(alb_i[..., :3] - cur_mean + base_rgb_mean + jitter * inner_mask_c, 0.0, 1.0)
        alb_i = np.concatenate([alb_i_rgb, alb_i[..., 3:4]], axis=-1)

        if edge_lock_mode in ("d4_rotatable", "shared"):
            alb_mix = edge_alb * (1.0 - inner_mask_c) + alb_i * inner_mask_c
            h_mix = edge_h * (1.0 - inner_mask) + h_i * inner_mask
        else:
            alb_mix, h_mix = alb_i, h_i

        if low_freq_damping > 0.0:
            alb_mix = attenuate_macro_repetition(alb_mix, low_freq_damping=low_freq_damping)
            # Re-lock exact border pixels if shared/d4_rotatable
            if edge_lock_mode in ("d4_rotatable", "shared"):
                tight_mask = _diamond_interior_mask(h, w, margin=max(0.06, edge_margin * 0.5))
                alb_mix = edge_alb * (1.0 - tight_mask[..., None]) + alb_mix * tight_mask[..., None]

        variants.append((np.clip(alb_mix, 0.0, 1.0).astype(np.float32), np.clip(h_mix, 0.0, 1.0).astype(np.float32)))

    return variants


def build_weighted_blockstate(
    mod_id: str,
    block_name: str,
    variant_suffixes: Sequence[str] = ("", "_v2", "_v3", "_v4"),
    weights: Sequence[int] = (40, 25, 20, 15),
    rotations_y: Sequence[int] = (0, 90, 180, 270),
    rotations_x: Sequence[int] = (0,),
) -> Dict[str, Any]:
    """
    Build a Minecraft 26.4 weighted multi-variant blockstate JSON dict so natural
    terrain/building blocks eliminate tiling repetition in-game.
    """
    entries: List[Dict[str, Any]] = []
    for i, suf in enumerate(variant_suffixes):
        w = int(weights[i]) if i < len(weights) else 10
        model_id = f"{mod_id}:block/{block_name}{suf}"
        for rx in rotations_x:
            for ry in rotations_y:
                entry: Dict[str, Any] = {"model": model_id, "weight": max(1, w)}
                if ry:
                    entry["y"] = int(ry)
                if rx:
                    entry["x"] = int(rx)
                entries.append(entry)
    return {"variants": {"": entries}}


def build_variant_models(
    mod_id: str,
    block_name: str,
    variant_suffixes: Sequence[str] = ("", "_v2", "_v3", "_v4"),
    parent: str = "minecraft:block/cube_all",
    texture_key: str = "all",
) -> Dict[str, Dict[str, Any]]:
    """Return mapping `{model_filename_stem: model_json_dict}` for each variant."""
    models: Dict[str, Dict[str, Any]] = {}
    for suf in variant_suffixes:
        stem = f"{block_name}{suf}"
        models[stem] = {
            "parent": parent,
            "textures": {texture_key: f"{mod_id}:block/{stem}"},
        }
    return models


# ---------------------------------------------------------------------------
# 5. Seamless Animated Fluid / Molten Latex / Portal Strip Generator
# ---------------------------------------------------------------------------

def generate_animated_fluid_strip(
    size: int = 32,
    num_frames: int = 20,
    flow_mode: str = "still",
    palette: Sequence[Tuple[float, Tuple[int, int, int]]] = (
        (0.0, (14, 15, 22)),
        (0.45, (28, 32, 44)),
        (0.78, (54, 62, 78)),
        (1.0, (92, 102, 122)),
    ),
    alpha: float = 0.98,
    base_freq: int = 3,
    octaves: int = 4,
    warp_strength: float = 0.14,
    time_radius: float = 0.65,
    scroll_cycles_y: int = 1,
    seed: int = 0,
    emissive_threshold: Optional[float] = None,
    emissive_palette: Optional[Sequence[Tuple[float, Tuple[int, int, int]]]] = None,
    frametime: int = 2,
) -> Dict[str, Any]:
    """
    Generate a 100% spatially seamless (3x3) AND temporally loop-seamless animated
    fluid/lava/portal vertical strip with synchronized LabPBR 1.3 `_n` and `_s`.

    - Uses 4D Clifford-torus Simplex turbulence + cyclic domain warping instead
      of 1-cycle sine waves, eliminating diagonal "waffle/mattress" tiling!
    - In ``flow_mode="flow"``, advects downward by an EXACT integer number of
      tile heights (`scroll_cycles_y`) over `num_frames`, guaranteeing exact
      temporal wrap from last frame back to frame 0!
    - Optional ``emissive_threshold`` + ``emissive_palette`` paints glowing
      molten-latex lava veins / bioluminescent swirls directly into both albedo
      and LabPBR `_s` Alpha emission!

    Returns dict:
        ``albedo`` (uint8 RGBA (H*N, W, 4)),
        ``normal`` (uint8 RGBA (H*N, W, 4)),
        ``specular`` (uint8 RGBA (H*N, W, 4)),
        ``mcmeta`` (dict),
        ``frames_height`` (list of float32 (H, W)).
    """
    h = w = int(size)
    n_frames = max(2, int(num_frames))
    alb_frames: List[np.ndarray] = []
    nrm_frames: List[np.ndarray] = []
    spc_frames: List[np.ndarray] = []
    h_frames: List[np.ndarray] = []

    v_lin = np.arange(h, dtype=np.float32) / h
    u_lin = np.arange(w, dtype=np.float32) / w
    V0, U0 = np.meshgrid(v_lin, u_lin, indexing="ij")

    is_flow = flow_mode.lower() == "flow"

    for fi in range(n_frames):
        t = fi / float(n_frames)
        # Flow scrolls strictly by integer cycles so frame N wraps smoothly onto frame 0
        v_shift = -t * float(scroll_cycles_y) if is_flow else 0.0
        V = np.mod(V0 + v_shift, 1.0)
        U = U0

        # Domain warp via 4D torus simplex (space-time periodic!)
        du = torus_simplex_noise(
            h, w, freq_y=max(2, base_freq), freq_x=max(2, base_freq),
            seed=seed + 11, time_phase=t, time_radius=time_radius,
            u_grid=U, v_grid=V,
        ) - 0.5
        dv = torus_simplex_noise(
            h, w, freq_y=max(2, base_freq), freq_x=max(2, base_freq),
            seed=seed + 37, time_phase=t, time_radius=time_radius,
            u_grid=U, v_grid=V,
        ) - 0.5

        u_w = np.mod(U + warp_strength * du, 1.0)
        v_w = np.mod(V + warp_strength * dv, 1.0)

        # Multi-scale organic ripples (anisotropic stretch along flow direction)
        fx = base_freq + (1 if is_flow else 0)
        fy = base_freq
        f_main = periodic_fbm(
            h, w, base_freq=fy, freq_x=fx, octaves=octaves, gain=0.52,
            seed=seed + 101, noise_fn="simplex",
            time_phase=t, time_radius=time_radius * 0.9,
            u_grid=u_w, v_grid=v_w,
        )
        # Add fine high-freq surface ripples to prevent low-freq repetition
        f_fine = periodic_fbm(
            h, w, base_freq=max(6, base_freq * 2), freq_x=max(6, fx * 2), octaves=2,
            seed=seed + 251, noise_fn="simplex",
            time_phase=t, time_radius=time_radius * 1.1,
            u_grid=U, v_grid=V,
        )
        height = np.clip(0.68 * f_main + 0.32 * f_fine, 0.0, 1.0).astype(np.float32)
        height = attenuate_macro_repetition(height, low_freq_damping=0.45, cutoff_cycles=2.2)

        alb = apply_palette_ramp(height, palette, alpha=alpha)

        emissive = np.zeros((h, w), dtype=np.float32)
        if emissive_threshold is not None:
            # Ridged lava/biolum cracks synchronized with time phase
            veins = periodic_fbm(
                h, w, base_freq=max(3, base_freq), freq_x=max(3, fx), octaves=3,
                seed=seed + 709, noise_fn="simplex", ridged=True,
                time_phase=t, time_radius=time_radius * 0.85,
                u_grid=u_w, v_grid=v_w,
            )
            em_mask = np.clip((veins - float(emissive_threshold)) / max(1.0 - float(emissive_threshold), 0.05), 0.0, 1.0)
            em_mask = em_mask * em_mask * (3.0 - 2.0 * em_mask)
            emissive = em_mask
            epal = emissive_palette or (
                (0.0, (120, 12, 36)),
                (0.5, (235, 52, 68)),
                (1.0, (255, 196, 110)),
            )
            em_col = apply_palette_ramp(em_mask, epal, alpha=alpha)
            alb = blend_rgba(alb, em_col, em_mask * 0.92)
            height = np.clip(height * (1.0 - 0.35 * em_mask), 0.0, 1.0)

        nrm = height_to_labpbr_normal(height, strength=2.2, ao_strength=0.20)
        smooth = np.clip(0.84 + 0.08 * height - 0.15 * emissive, 0.45, 0.96)
        spc = make_labpbr_specular(smoothness=smooth, f0=0.06, porosity=0.0, emissive=emissive)

        alb_frames.append(_to_uint8_rgba(alb))
        nrm_frames.append(nrm)
        spc_frames.append(spc)
        h_frames.append(height)

    return {
        "albedo": np.concatenate(alb_frames, axis=0),
        "normal": np.concatenate(nrm_frames, axis=0),
        "specular": np.concatenate(spc_frames, axis=0),
        "mcmeta": {"animation": {"frametime": int(frametime), "interpolate": True}},
        "frames_height": h_frames,
    }


# ---------------------------------------------------------------------------
# 6. LabPBR 1.3 Material Engine (_n + _s)
# ---------------------------------------------------------------------------

def roughness_to_perceptual_smoothness(roughness: Union[float, np.ndarray]) -> Union[float, np.ndarray]:
    """LabPBR 1.3 conversion: perceptualSmoothness = 1 - sqrt(linearRoughness)."""
    r = np.clip(roughness, 0.0, 1.0)
    return 1.0 - np.sqrt(r)


def height_to_labpbr_normal(
    height: np.ndarray,
    strength: float = 2.5,
    ao: Optional[np.ndarray] = None,
    ao_strength: float = 0.35,
    ao_radius: float = 2.2,
    height_min: int = 16,
    height_max: int = 255,
    opengl_y: bool = True,
) -> np.ndarray:
    """
    Generate a strictly toroidal LabPBR 1.3 normal map (`_n.png`) as uint8 RGBA.

    Channels (LabPBR 1.3 specification):
      - R: Normal X in [0..255] (128 = 0, tangent +X right)
      - G: Normal Y in [0..255] (128 = 0, tangent +Y up for OpenGL/Iris/Bliss)
      - B: Ambient Occlusion in [0..255] (255 = unoccluded)
      - A: POM Heightmap in [max(1, height_min)..height_max] (never 0!)
    """
    h = np.asarray(height, dtype=np.float32)
    dhdx, dhdy = periodic_sobel(h, use_scharr=True)

    nx = -dhdx * float(strength)
    ny = (dhdy if opengl_y else -dhdy) * float(strength)
    nz = np.ones_like(h, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    nx *= inv_len
    ny *= inv_len

    r_u8 = np.clip(np.rint((nx * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)
    g_u8 = np.clip(np.rint((ny * 0.5 + 0.5) * 255.0), 0, 255).astype(np.uint8)

    if ao is None:
        # Multi-scale toroidal cavity occlusion: crevices darker than local blur
        local_avg = periodic_gaussian_blur(h, sigma=max(0.8, float(ao_radius)))
        cavity = np.clip(local_avg - h, 0.0, 1.0)
        ao_f = np.clip(1.0 - float(ao_strength) * (cavity * 2.4 + (1.0 - h) * 0.35), 0.35, 1.0)
    else:
        ao_f = np.clip(np.asarray(ao, dtype=np.float32), 0.0, 1.0)
    b_u8 = np.clip(np.rint(ao_f * 255.0), 1, 255).astype(np.uint8)

    h_lo = max(1, int(height_min))
    h_hi = min(255, max(h_lo + 1, int(height_max)))
    h_norm = np.clip(h, 0.0, 1.0)
    a_u8 = np.clip(np.rint(h_lo + h_norm * (h_hi - h_lo)), 1, 255).astype(np.uint8)

    return np.stack([r_u8, g_u8, b_u8, a_u8], axis=-1)


def make_labpbr_specular(
    smoothness: Optional[Union[float, np.ndarray]] = None,
    roughness: Optional[Union[float, np.ndarray]] = None,
    f0: Union[float, np.ndarray] = 0.04,
    metal_id: Optional[Union[int, str]] = None,
    metal_mask: Optional[np.ndarray] = None,
    porosity: Union[float, np.ndarray] = 0.0,
    sss: Union[float, np.ndarray] = 0.0,
    emissive: Union[float, np.ndarray] = 0.0,
    shape: Optional[Tuple[int, int]] = None,
) -> np.ndarray:
    """
    Generate a strict LabPBR 1.3 specular map (`_s.png`) as uint8 RGBA.

    Provide either `smoothness` (perceptual smoothness [0..1], higher=glossier)
    OR `roughness` (linear roughness [0..1], auto-converted via `1 - sqrt(r)`).

    Channels (LabPBR 1.3):
      - R: Perceptual smoothness [0..255]
      - G: Linear dielectric F0 [0..229], OR hardcoded metal ID [230..254]
      - B: Porosity [0..64] when sss==0, OR Subsurface Scattering [65..255] when sss>0
      - A: Emissive [1..254] when emissive>0, OR 255 (emission OFF!)
    """
    if smoothness is None:
        if roughness is not None:
            smoothness = roughness_to_perceptual_smoothness(roughness)
        else:
            smoothness = 0.5

    # Infer (H, W) from any 2D array input
    if shape is None:
        for candidate in (smoothness, f0, porosity, sss, emissive, metal_mask):
            if isinstance(candidate, np.ndarray) and candidate.ndim >= 2:
                shape = candidate.shape[:2]
                break
        if shape is None:
            raise ValueError("Pass `shape=(h, w)` or at least one 2D array.")

    def _bcast(val: Union[float, np.ndarray]) -> np.ndarray:
        a = np.asarray(val, dtype=np.float32)
        if a.ndim == 0:
            return np.full(shape, float(a), dtype=np.float32)
        return np.broadcast_to(a, shape).astype(np.float32)

    sm = np.clip(_bcast(smoothness), 0.0, 1.0)
    r_u8 = np.clip(np.rint(sm * 255.0), 0, 255).astype(np.uint8)

    # Green: dielectric F0 [0..229] or LabPBR metal [230..254]
    f0_arr = np.clip(_bcast(f0), 0.0, 229.0 / 255.0)
    g_u8 = np.clip(np.rint(f0_arr * 255.0), 0, 229).astype(np.uint8)
    if metal_id is not None:
        mid = LABPBR_METALS[metal_id.lower()] if isinstance(metal_id, str) else int(metal_id)
        mid = int(np.clip(mid, 230, 254))
        if metal_mask is None:
            g_u8 = np.full(shape, mid, dtype=np.uint8)
        else:
            mm = np.asarray(metal_mask, dtype=np.float32) >= 0.5
            g_u8 = np.where(mm, mid, g_u8).astype(np.uint8)

    # Blue: Porosity [0..64] OR SSS [65..255]
    por = np.clip(_bcast(porosity), 0.0, 1.0)
    sss_arr = np.clip(_bcast(sss), 0.0, 1.0)
    b_por = np.clip(np.rint(por * 64.0), 0, 64).astype(np.uint8)
    b_sss = np.clip(np.rint(65.0 + sss_arr * 190.0), 65, 255).astype(np.uint8)
    b_u8 = np.where(sss_arr > 0.005, b_sss, b_por).astype(np.uint8)

    # Alpha: 255 = NO emission; 1..254 = emissive intensity
    em = np.clip(_bcast(emissive), 0.0, 1.0)
    em_u8 = np.clip(np.rint(em * 254.0), 1, 254).astype(np.uint8)
    a_u8 = np.where(em > 0.004, em_u8, 255).astype(np.uint8)

    return np.stack([r_u8, g_u8, b_u8, a_u8], axis=-1)


@dataclass(frozen=True)
class MaterialSpec:
    """Calibrated LabPBR 1.3 material preset."""
    smoothness: float
    smoothness_var: float
    f0: float
    metal_id: Optional[str] = None
    porosity: float = 0.0
    sss: float = 0.0
    normal_strength: float = 2.4
    ao_strength: float = 0.35


MATERIAL_PRESETS: Dict[str, MaterialSpec] = {
    "glossy_latex":     MaterialSpec(smoothness=0.86, smoothness_var=0.06, f0=0.06, porosity=0.00, normal_strength=2.0, ao_strength=0.25),
    "vulcanized_stone": MaterialSpec(smoothness=0.34, smoothness_var=0.10, f0=0.04, porosity=0.35, normal_strength=3.0, ao_strength=0.42),
    "abyssal_rock":     MaterialSpec(smoothness=0.44, smoothness_var=0.10, f0=0.05, porosity=0.25, normal_strength=3.2, ao_strength=0.45),
    "obsidian_rubber":  MaterialSpec(smoothness=0.72, smoothness_var=0.08, f0=0.06, porosity=0.05, normal_strength=2.6, ao_strength=0.32),
    "rubber_turf":      MaterialSpec(smoothness=0.52, smoothness_var=0.12, f0=0.05, porosity=0.20, normal_strength=2.4, ao_strength=0.38),
    "rubber_bark":      MaterialSpec(smoothness=0.48, smoothness_var=0.12, f0=0.05, porosity=0.18, normal_strength=3.4, ao_strength=0.48),
    "rubber_planks":    MaterialSpec(smoothness=0.58, smoothness_var=0.08, f0=0.05, porosity=0.10, normal_strength=2.4, ao_strength=0.35),
    "latex_leaves":     MaterialSpec(smoothness=0.68, smoothness_var=0.10, f0=0.05, sss=0.45,      normal_strength=2.0, ao_strength=0.30),
    "liquid_latex":     MaterialSpec(smoothness=0.90, smoothness_var=0.05, f0=0.07, porosity=0.00, normal_strength=2.0, ao_strength=0.18),
    "liquid_goo":       MaterialSpec(smoothness=0.84, smoothness_var=0.06, f0=0.06, sss=0.55,      normal_strength=2.2, ao_strength=0.20),
    "molten_latex":     MaterialSpec(smoothness=0.82, smoothness_var=0.10, f0=0.06, porosity=0.00, normal_strength=2.8, ao_strength=0.25),
    "chrome_steel":     MaterialSpec(smoothness=0.84, smoothness_var=0.08, f0=0.04, metal_id="chrome", normal_strength=2.2, ao_strength=0.30),
    "velvet_moss":      MaterialSpec(smoothness=0.24, smoothness_var=0.08, f0=0.03, sss=0.35,      normal_strength=2.6, ao_strength=0.45),
    "crystal_emissive": MaterialSpec(smoothness=0.88, smoothness_var=0.06, f0=0.08, sss=0.65,      normal_strength=3.0, ao_strength=0.25),
}


def generate_pbr_from_material(
    height: np.ndarray,
    preset: Union[str, MaterialSpec] = "vulcanized_stone",
    emissive: Union[float, np.ndarray] = 0.0,
    metal_mask: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """Convenience helper returning `(normal_rgba_u8, specular_rgba_u8)` from a heightmap + preset."""
    spec = MATERIAL_PRESETS[preset] if isinstance(preset, str) else preset
    h = np.clip(np.asarray(height, dtype=np.float32), 0.0, 1.0)
    normal = height_to_labpbr_normal(h, strength=spec.normal_strength, ao_strength=spec.ao_strength)
    smooth = np.clip(spec.smoothness + (h - 0.5) * 2.0 * spec.smoothness_var, 0.02, 0.99)
    specular = make_labpbr_specular(
        smoothness=smooth,
        f0=spec.f0,
        metal_id=spec.metal_id,
        metal_mask=metal_mask,
        porosity=spec.porosity,
        sss=spec.sss,
        emissive=emissive,
    )
    return normal, specular


def save_pbr_trio(
    out_dir: Union[str, Path],
    stem: str,
    albedo: Union[Image.Image, np.ndarray],
    normal: Optional[Union[Image.Image, np.ndarray]] = None,
    specular: Optional[Union[Image.Image, np.ndarray]] = None,
    mcmeta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Path]:
    """
    Save `<stem>.png`, `<stem>_n.png`, `<stem>_s.png` (plus matching `.mcmeta`
    for animated strips) cleanly into `out_dir`.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    saved: Dict[str, Path] = {}

    def _write_one(suffix: str, img: Union[Image.Image, np.ndarray]) -> Path:
        p = out / f"{stem}{suffix}.png"
        pil = img.convert("RGBA") if isinstance(img, Image.Image) else Image.fromarray(_to_uint8_rgba(img), mode="RGBA")
        pil.save(p, optimize=True)
        if mcmeta is not None:
            mp = out / f"{stem}{suffix}.png.mcmeta"
            mp.write_text(json.dumps(mcmeta, indent=2) + "\n", encoding="utf-8")
        return p

    saved["albedo"] = _write_one("", albedo)
    if normal is not None:
        saved["normal"] = _write_one("_n", normal)
    if specular is not None:
        saved["specular"] = _write_one("_s", specular)
    return saved
