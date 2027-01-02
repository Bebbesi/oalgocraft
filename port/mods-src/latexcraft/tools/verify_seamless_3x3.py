#!/usr/bin/env python3
"""
LatexCraft V3 Automated 3x3 Seamless & Anti-Repetition Texture Quality Engine
=============================================================================

Scans all block, terrain, tree, liquid, animated strip, ore, and building PNGs
(plus companion LabPBR 1.3 `_n` normal and `_s` specular maps) and evaluates:

1. 3x3 Spatial Seamlessness (per-frame for animated strips):
   - Perceptual OKLab + RGB L2 horizontal & vertical wrap-edge seam ratios vs
     interior pixel gradient.
   - Multi-pixel strip continuity (catches lighting/shading ramps across tiles).
   - Seam-band border-grid z-score (catches dark/bright tile-aligned frames or
     grid lines where col[0] == col[-1] yet 3x3 tiling forms an obvious grid!).
2. Temporal Animation Loop Continuity:
   - Evaluates ALL frames of `.mcmeta` / vertical-strip animations for spatial
     seamlessness AND checks last-frame -> first-frame wrap continuity + frame
     jitter spikes.
3. Macro-Repetition / Tiling-Grid Periodicity Score:
   - 2D FFT low-harmonic energy concentration (`1..2.5` cycles/tile).
   - Top-4 Fourier spectral peak tonality (catches sine-wave / diagonal waffle
     liquids & repeating stripes).
   - 3x3 periodic autocorrelation mid-lag side-lobe energy.
   - Macro-envelope blotch salience (`sigma ~ W/11` periodic Gaussian contrast)
     and center-vs-edge vignette delta (catches repeating dark/bright stamps!).
4. Synchronized LabPBR 1.3 `_n` & `_s` Map Audit:
   - Presence, exact dimension & `.mcmeta` sync, normal vector & POM height
     edge continuity, and specular smoothness/F0/emissive edge continuity.
5. Labeled 3x3 Contact Sheet Renderer (`build/qa_3x3_sheets/`):
   - Crisp nearest-neighbor 3x3 tiled contact sheets with non-intrusive outer
     boundary tick marks, per-tile pass/warn/fail badges, and exact metrics for
     visual inspection with `read_file`.

Usage
-----
    py -3.14 tools/verify_seamless_3x3.py
    py -3.14 tools/verify_seamless_3x3.py --strict
    py -3.14 tools/verify_seamless_3x3.py --filter "*liquid*,*vulcanized*" --strict
    py -3.14 tools/verify_seamless_3x3.py --dir path/to/block --json-report report.json
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Color space & numerical primitives
# ---------------------------------------------------------------------------

FLOOR_OKLAB = 0.012
FLOOR_RGB = 3.0
FLOOR_PBR = 3.0

TILING_MODEL_PARENTS: Set[str] = {
    "cube_all",
    "cube_column",
    "cube_column_horizontal",
    "cube_bottom_top",
    "cube_top",
    "cube",
    "leaves",
    "stairs",
    "inner_stairs",
    "outer_stairs",
    "slab",
    "slab_top",
    "wall_post",
    "wall_side",
    "wall_side_tall",
    "wall_inventory",
    "template_wall_post",
    "template_wall_side",
    "template_wall_side_tall",
    "carpet",
    "orientable",
    "orientable_with_bottom",
}

CUTOUT_MODEL_PARENTS: Set[str] = {
    "cross",
    "tinted_cross",
    "crop",
    "flower_pot_cross",
    "rail_flat",
    "rail_curved",
    "torch",
    "wall_torch",
    "template_hanging_lantern",
    "template_lantern",
}


def srgb_to_oklab(rgb01: np.ndarray) -> np.ndarray:
    """Convert sRGB float32 [0, 1] (..., 3) to perceptual OKLab (..., 3)."""
    c = np.clip(rgb01, 0.0, 1.0)
    lin = np.where(c <= 0.04045, c / 12.92, np.power((c + 0.055) / 1.055, 2.4))
    l = 0.4122214708 * lin[..., 0] + 0.5363325363 * lin[..., 1] + 0.0514459929 * lin[..., 2]
    m = 0.2119034982 * lin[..., 0] + 0.6806995451 * lin[..., 1] + 0.1073969566 * lin[..., 2]
    s = 0.0883024619 * lin[..., 0] + 0.2817188376 * lin[..., 1] + 0.6299787005 * lin[..., 2]
    l_ = np.cbrt(np.maximum(l, 0.0))
    m_ = np.cbrt(np.maximum(m, 0.0))
    s_ = np.cbrt(np.maximum(s, 0.0))
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return np.stack([L, a, b], axis=-1).astype(np.float32)


def _periodic_gauss_2d(arr: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 1e-4:
        return arr.copy()
    h, w = arr.shape[:2]
    fy = np.fft.fftfreq(h).astype(np.float32)
    fx = np.fft.fftfreq(w).astype(np.float32)
    FX, FY = np.meshgrid(fx, fy)
    k = np.exp(-2.0 * (math.pi ** 2) * (sigma ** 2) * (FX * FX + FY * FY)).astype(np.float32)
    if arr.ndim == 2:
        return np.fft.ifft2(np.fft.fft2(arr) * k).real.astype(np.float32)
    out = np.empty_like(arr, dtype=np.float32)
    for c in range(arr.shape[2]):
        out[..., c] = np.fft.ifft2(np.fft.fft2(arr[..., c]) * k).real.astype(np.float32)
    return out


# ---------------------------------------------------------------------------
# Frame extraction & .mcmeta parsing
# ---------------------------------------------------------------------------

def load_texture_frames(png_path: Path) -> Tuple[List[np.ndarray], Dict[str, Any]]:
    """
    Load a block PNG (and optional `.mcmeta`) into a list of RGBA float32 [0, 1]
    frames plus animation metadata.
    """
    with Image.open(png_path) as im:
        rgba = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
    h, w, _ = rgba.shape

    mcmeta_path = Path(str(png_path) + ".mcmeta")
    mcmeta: Dict[str, Any] = {}
    has_mcmeta = mcmeta_path.exists()
    if has_mcmeta:
        try:
            mcmeta = json.loads(mcmeta_path.read_text(encoding="utf-8"))
        except Exception:
            mcmeta = {}

    anim = mcmeta.get("animation") if isinstance(mcmeta.get("animation"), dict) else None
    is_strip = False
    frame_w = w
    frame_h = h

    if anim is not None:
        fw = int(anim.get("width", w))
        fh = int(anim.get("height", fw))
        if fw > 0 and fh > 0 and h >= fh and h % fh == 0 and w % fw == 0:
            frame_w, frame_h = fw, fh
            is_strip = (h // fh) > 1 or has_mcmeta
    elif h > w and h % w == 0:
        frame_w, frame_h = w, w
        is_strip = True

    raw_frames: List[np.ndarray] = []
    if is_strip and frame_h > 0 and h % frame_h == 0:
        n_raw = h // frame_h
        for i in range(n_raw):
            raw_frames.append(rgba[i * frame_h : (i + 1) * frame_h, :frame_w, :])
    else:
        raw_frames.append(rgba)

    # Respect custom `.mcmeta` animation.frames sequence if declared
    frame_order: List[int] = list(range(len(raw_frames)))
    if anim and isinstance(anim.get("frames"), list) and len(anim["frames"]) > 0:
        parsed_order: List[int] = []
        for entry in anim["frames"]:
            idx = entry["index"] if isinstance(entry, dict) and "index" in entry else entry
            if isinstance(idx, int) and 0 <= idx < len(raw_frames):
                parsed_order.append(idx)
        if parsed_order:
            frame_order = parsed_order

    meta = {
        "width": w,
        "height": h,
        "frame_w": frame_w,
        "frame_h": frame_h,
        "num_raw_frames": len(raw_frames),
        "frame_order": frame_order,
        "is_animated": len(raw_frames) > 1 or has_mcmeta,
        "has_mcmeta": has_mcmeta,
        "interpolate": bool(anim.get("interpolate", False)) if anim else False,
        "frametime": int(anim.get("frametime", 1)) if anim else 1,
    }
    return raw_frames, meta


# ---------------------------------------------------------------------------
# Model & Category Classification
# ---------------------------------------------------------------------------

def load_model_texture_roles(models_dir: Optional[Path]) -> Dict[str, Set[Tuple[str, str]]]:
    """Scan `models/block/*.json` and map texture stem -> {(parent_short, slot)}."""
    roles: Dict[str, Set[Tuple[str, str]]] = {}
    if models_dir is None or not models_dir.is_dir():
        return roles
    for p in models_dir.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        parent_raw = data.get("parent", "")
        parent_short = parent_raw.split("/")[-1] if parent_raw else ("elements" if "elements" in data else "unknown")
        textures = data.get("textures")
        if not isinstance(textures, dict):
            continue
        for slot, val in textures.items():
            if isinstance(val, str) and ":block/" in val:
                stem = val.split(":block/", 1)[1]
                roles.setdefault(stem, set()).add((parent_short, slot))
    return roles


def classify_texture(
    stem: str,
    meta: Dict[str, Any],
    frame0: np.ndarray,
    model_roles: Dict[str, Set[Tuple[str, str]]],
    force_tiling: bool = False,
) -> Tuple[str, str, List[str]]:
    """
    Classify a texture stem into `(category, tiling_mode, check_axes)`.

    tiling_mode:
      - ``"tiling_hv"``: Must be seamless on both H and V axes.
      - ``"tiling_h"``:  Must be seamless on H axis (e.g. grass/turf side).
      - ``"framed"``:    End-cap / machine face / door / bordered frame (info only).
      - ``"cutout"``:    Transparent plant/sprite cutout (info only).
      - ``"uv_atlas"``:  Blockbench 3D UV atlas / non-square prop (info only).
    """
    s = stem.lower()
    fw, fh = int(meta["frame_w"]), int(meta["frame_h"])
    is_anim = bool(meta["is_animated"])
    roles = model_roles.get(stem, set())
    parents = {p for p, _ in roles}
    slots = {k for _, k in roles}

    # Alpha profile on frame 0
    alpha = frame0[..., 3]
    transparent_frac = float((alpha < 0.5).mean())
    border_alpha = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
    border_transparent_frac = float((border_alpha < 0.5).mean())

    # 1. Explicit non-square non-animated UV atlas
    if fw != fh and not is_anim:
        return ("uv_atlas_3d", "uv_atlas", [])

    if force_tiling:
        if is_anim and any(k in s for k in ("liquid", "molten", "flow", "still", "lava", "water")):
            return ("liquid_animated", "tiling_hv", ["H", "V"])
        if is_anim:
            return ("animated_other", "tiling_hv", ["H", "V"])
        return ("terrain_natural", "tiling_hv", ["H", "V"])

    # 2. Animated fluids & portals
    if is_anim:
        if any(k in s for k in ("liquid", "molten", "flow", "still", "lava", "water")):
            return ("liquid_animated", "tiling_hv", ["H", "V"])
        return ("animated_other", "tiling_hv", ["H", "V"])

    # 3. Explicit Blockbench UV atlas suffix
    if s.endswith("_bb") or "_bb_" in s:
        return ("uv_atlas_3d", "uv_atlas", [])

    # 4. Leaves (can have alpha cutouts AND still tile 3x3 on leaf blocks!)
    if "leaves" in s or "foliage" in s or "leaves" in parents:
        return ("tree_leaves", "tiling_hv", ["H", "V"])

    # 5. Cutout sprites / plants / vines / curtains / bars
    cutout_kw = (
        "sapling", "fern", "blossom", "orchid", "lily", "lotus", "kelp", "coral",
        "anemone", "bramble", "bush", "clover", "spore_cap", "fungus", "pitcher",
        "tall_grass", "vine", "tendril", "curtain", "reed", "stalk", "berry",
        "geode_bud", "stalactite", "stalagmite", "cluster", "bell", "bars",
        "candle", "lantern", "fountain", "worm", "sea_fan", "jelly_cap",
        "step_stone", "flora_", "v3_flora_",
    )
    if transparent_frac > 0.25 and border_transparent_frac > 0.20:
        if any(k in s for k in cutout_kw) or bool(parents & CUTOUT_MODEL_PARENTS) or not (parents & TILING_MODEL_PARENTS):
            return ("cutout_sprite", "cutout", [])
    if transparent_frac > 0.45 and border_transparent_frac > 0.45 and "glass" not in s and "pane" not in s and "grate" not in s:
        return ("cutout_sprite", "cutout", [])
    if any(k in s for k in cutout_kw) and not (parents & TILING_MODEL_PARENTS):
        return ("cutout_sprite", "cutout", [])

    # 6. Grass / Turf side (tiles horizontally around hills, vertically is grass->dirt)
    if (s.endswith("_side") and any(k in s for k in ("grass", "turf", "mycelium", "moss"))) or (
        "cube_bottom_top" in parents and "side" in slots and any(k in s for k in ("grass", "turf"))
    ):
        return ("terrain_side", "tiling_h", ["H"])

    # 7. End-caps / machine faces / doors / signs / glass frames
    endcap_kw = (
        "_log_top", "_stem_top", "_pillar_top", "_door_", "_trapdoor", "_front",
        "vulcanizer_", "extruder_", "foundry_", "laminator_", "centrifuge_",
        "autoclave_", "synthesizer_", "infuser_", "condenser_", "monitor",
        "terminal", "console", "sign_", "jukebox", "bookshelf", "organ_",
        "gauge", "desk", "sofa", "banner", "vacbed", "vat_", "pet_bowl",
        "tether_", "mine", "tank_", "holo_", "pedestal", "throne", "obelisk",
        "altar", "brazier", "urn", "balustrade", "cross", "stake", "cage",
        "valve", "pipe", "tap", "shower", "specimen", "vent_cap", "vent_top",
        "bumper_block_top", "portal_frame", "hologram", "plinth", "hearth",
        "sconce", "orb", "bonsai", "v65_machine_", "v3_decor_",
        "glass_tank", "pane_edge", "catwalk", "drain_grate",
    )
    if any(k in s for k in endcap_kw) and (
        "glass_tank" in s or not (parents & {"cube_all", "leaves"})
    ):
        if roles and not (parents & TILING_MODEL_PARENTS):
            return ("uv_atlas_3d", "uv_atlas", [])
        return ("endcap_framed", "framed", [])

    # If model info exists and the texture is ONLY used by custom `elements` / `block` 3D props (not any tiling parent)
    if roles and not (parents & TILING_MODEL_PARENTS):
        # Check if it's an obvious terrain/ore/building name whose model uses custom cube_all wrapper
        if not any(k in s for k in ("stone", "basalt", "cobble", "slate", "shale", "turf", "dirt", "mud", "sand", "ore", "log", "planks", "brick", "masonry", "tile", "panel", "goo_block", "latex_block", "rubber_block")):
            return ("uv_atlas_3d", "uv_atlas", [])

    # 8. Ores
    if "_ore" in s or s.startswith("ore_") or "vulcanite_ore" in s or "elastium_ore" in s:
        return ("ore", "tiling_hv", ["H", "V"])

    # 9. Tree bark / stems
    if (
        (any(k in s for k in ("_log", "_bark", "mushroom_stem")) and not s.endswith("_top"))
        or "banyan_roots" in s
    ):
        return ("tree_bark", "tiling_hv", ["H", "V"])

    # 10. Natural terrain (stones, soils, cobbles, slates, shales, turfs, mud, sand, goo)
    natural_kw = (
        "stone", "basalt_side", "basalt_top", "cobble", "resin_veined_slate",
        "quartz_veined_slate", "mossy_rubber_slate", "shale", "turf", "grass_top",
        "grass_bottom", "dirt", "mud", "sand", "silt", "pebble", "waste_rock",
        "boulder", "strata", "solid_goo", "mycelium", "moss_carpet", "mossy_obsidian",
        "goo_infused", "cracked_amethyst_basalt", "cracked_rose_quartz_basalt",
        "geode_core", "ash", "cinder", "crag", "dripstone", "v3_geo_rock_",
        "giant_latex_mushroom_cap", "giant_rose_mushroom_cap",
    )
    # Exclude architectural brick/tile/polished/chiseled/pillar/masonry/citadel_slate/v3_struct_ from natural_kw
    arch_kw = (
        "brick", "masonry", "tile", "panel", "plank", "pillar", "polished",
        "chiseled", "plating", "bulkhead", "grate", "concrete", "glass",
        "pane", "prison", "padded", "quilted", "ribbed", "caution", "hazard",
        "trim", "molding", "neon", "circuit", "strip", "velvet", "silk",
        "chrome", "brass", "gilded", "gothic", "carved", "runner", "drape",
        "latex_block", "rubber_block", "rubber_steel", "amber_block", "v3_struct_",
        "citadel_slate", "vent",
    )
    if any(k in s for k in natural_kw) and not any(k in s for k in ("brick", "masonry", "tile", "polished", "chiseled", "pillar", "citadel_slate", "v3_struct_")):
        return ("terrain_natural", "tiling_hv", ["H", "V"])

    # 11. Building / architectural tiling blocks
    if any(k in s for k in arch_kw) or bool(parents & TILING_MODEL_PARENTS):
        if s.endswith("_top") and any(k in s for k in ("pillar", "vent", "bumper", "wall", "concrete")):
            return ("endcap_framed", "framed", [])
        return ("building", "tiling_hv", ["H", "V"])

    return ("uv_atlas_3d", "uv_atlas", [])


# ---------------------------------------------------------------------------
# Core Seam & Repetition Metric Engine
# ---------------------------------------------------------------------------

def measure_frame_seams(frame_rgba: np.ndarray, is_pbr: bool = False) -> Dict[str, float]:
    """
    Measure horizontal (left-right wrap) and vertical (top-bottom wrap) edge
    continuity on a single frame (H, W, 4) in float32 [0, 1].
    """
    h, w, _ = frame_rgba.shape
    rgb = frame_rgba[..., :3]
    rgb255 = rgb * 255.0

    if is_pbr:
        # For PBR (_n / _s), measure directly in linear 0..255 channel space
        feat = rgb255
        floor_feat = FLOOR_PBR
    else:
        feat = srgb_to_oklab(rgb)
        floor_feat = FLOOR_OKLAB

    # 1-pixel wrap jump vs interior 1-pixel steps
    h_edge_d = np.linalg.norm(feat[:, 0] - feat[:, -1], axis=-1)
    h_int_d = np.linalg.norm(feat[:, 1:] - feat[:, :-1], axis=-1)
    v_edge_d = np.linalg.norm(feat[0, :] - feat[-1, :], axis=-1)
    v_int_d = np.linalg.norm(feat[1:, :] - feat[:-1, :], axis=-1)

    h_edge_rgb = np.linalg.norm(rgb255[:, 0] - rgb255[:, -1], axis=-1)
    h_int_rgb = np.linalg.norm(rgb255[:, 1:] - rgb255[:, :-1], axis=-1)
    v_edge_rgb = np.linalg.norm(rgb255[0, :] - rgb255[-1, :], axis=-1)
    v_int_rgb = np.linalg.norm(rgb255[1:, :] - rgb255[:-1, :], axis=-1)

    # Empirical interior column/row step distributions (eliminates false positives on
    # high-contrast seamless veined/molten textures while catching every real seam!)
    h_edge_mean = float(h_edge_d.mean())
    h_int_col_means = h_int_d.mean(axis=0)  # shape (W-1,)
    h_int_mean = float(h_int_col_means.mean())
    h_int_col_p90 = float(np.percentile(h_int_col_means, 90))

    v_edge_mean = float(v_edge_d.mean())
    v_int_row_means = v_int_d.mean(axis=1)  # shape (H-1,)
    v_int_mean = float(v_int_row_means.mean())
    v_int_row_p90 = float(np.percentile(v_int_row_means, 90))

    # Compare seam step against BOTH global interior mean AND 90th percentile of interior columns/rows
    h_ratio = h_edge_mean / max(h_int_mean, 0.90 * h_int_col_p90, floor_feat)
    v_ratio = v_edge_mean / max(v_int_mean, 0.90 * v_int_row_p90, floor_feat)

    # Also check localized p90 jump against interior column-wise p90 distribution
    h_edge_p90 = float(np.percentile(h_edge_d, 90))
    h_int_col_p90_of_p90 = float(np.percentile(np.percentile(h_int_d, 90, axis=0), 92))
    v_edge_p90 = float(np.percentile(v_edge_d, 90))
    v_int_row_p90_of_p90 = float(np.percentile(np.percentile(v_int_d, 90, axis=1), 92))

    # Blend mean-based ratio with localized outlier ratio only if seam p90 exceeds 92nd pct of interior columns
    h_loc_ratio = h_edge_p90 / max(h_int_col_p90_of_p90, floor_feat * 1.5)
    v_loc_ratio = v_edge_p90 / max(v_int_row_p90_of_p90, floor_feat * 1.5)
    h_ratio = max(h_ratio, 0.5 * h_ratio + 0.5 * h_loc_ratio) if h_loc_ratio > 1.25 else h_ratio
    v_ratio = max(v_ratio, 0.5 * v_ratio + 0.5 * v_loc_ratio) if v_loc_ratio > 1.25 else v_ratio

    # Raw (unfloored) ratio for diagnostics
    h_raw_ratio = h_edge_mean / max(h_int_mean, 1e-4)
    v_raw_ratio = v_edge_mean / max(v_int_mean, 1e-4)

    def _agg(arr: np.ndarray) -> float:
        return 0.70 * float(arr.mean()) + 0.30 * float(np.percentile(arr, 90))

    # Multi-pixel strip continuity (k = max(2, W//16)) catches shading ramps across tile;
    # compare edge strip jump against ALL interior k-pixel adjacent strip jumps (p90 guard!)
    kx = max(2, min(4, w // 16))
    ky = max(2, min(4, h // 16))
    h_strip_e = float(np.linalg.norm(rgb255[:, :kx].mean(axis=1) - rgb255[:, -kx:].mean(axis=1), axis=-1).mean())
    h_int_strips: List[float] = []
    for x0 in range(0, w - 2 * kx + 1, max(1, kx // 2)):
        s_a = rgb255[:, x0 : x0 + kx].mean(axis=1)
        s_b = rgb255[:, x0 + kx : x0 + 2 * kx].mean(axis=1)
        h_int_strips.append(float(np.linalg.norm(s_b - s_a, axis=-1).mean()))
    h_strip_ref = max(float(np.mean(h_int_strips)), 0.90 * float(np.percentile(h_int_strips, 90)), FLOOR_RGB) if h_int_strips else FLOOR_RGB

    v_strip_e = float(np.linalg.norm(rgb255[:ky, :].mean(axis=0) - rgb255[-ky:, :].mean(axis=0), axis=-1).mean())
    v_int_strips: List[float] = []
    for y0 in range(0, h - 2 * ky + 1, max(1, ky // 2)):
        s_a = rgb255[y0 : y0 + ky, :].mean(axis=0)
        s_b = rgb255[y0 + ky : y0 + 2 * ky, :].mean(axis=0)
        v_int_strips.append(float(np.linalg.norm(s_b - s_a, axis=-1).mean()))
    v_strip_ref = max(float(np.mean(v_int_strips)), 0.90 * float(np.percentile(v_int_strips, 90)), FLOOR_RGB) if v_int_strips else FLOOR_RGB

    h_strip_ratio = h_strip_e / h_strip_ref
    v_strip_ratio = v_strip_e / v_strip_ref

    # Border-grid z-score (2-px AND 6-px periodic seam bands, Weber-normalized for dark textures!):
    # Detects tile-aligned dark/bright border lines or shadow seams even if col[0] == col[-1]!
    if is_pbr:
        lum = frame_rgba[..., 3]  # Height / Emission channel
        weber_scale = 1.0
    else:
        lum = feat[..., 0]  # OKLab Lightness L in [0, 1]
        weber_scale = 1.0 / (float(lum.mean()) + 0.16)

    def _band_profile(arr2d: np.ndarray, axis: int, half_w: int) -> np.ndarray:
        acc = np.zeros_like(arr2d, dtype=np.float32)
        for sh in range(-half_w, half_w):
            acc += np.roll(arr2d, -sh, axis=axis)
        acc /= float(2 * half_w)
        other_axis = 0 if axis == 1 else 1
        return acc.mean(axis=other_axis)

    def _seam_zscore(arr2d: np.ndarray, axis: int) -> Tuple[float, float]:
        best_z = 0.0
        best_d = 0.0
        n_dim = arr2d.shape[axis]
        for hw in (1, 2, 3):
            if n_dim < 4 * hw + 4:
                continue
            prof = _band_profile(arr2d, axis=axis, half_w=hw)
            seam_val = float(prof[0])
            margin = hw + 1
            interior = prof[margin : n_dim - margin + 1]
            if len(interior) < 4:
                continue
            med = float(np.median(interior))
            mad = float(np.median(np.abs(interior - med))) * 1.4826
            delta_raw = abs(seam_val - med)
            delta_weber = delta_raw * weber_scale
            z = delta_raw / max(mad, 0.008 / weber_scale)
            if z > best_z:
                best_z = z
                best_d = delta_weber
        return best_z, best_d

    bg_z_h, bg_d_h = _seam_zscore(lum, axis=1)
    bg_z_v, bg_d_v = _seam_zscore(lum, axis=0)

    # Also check alpha wrap jump (critical for leaves & translucent blocks!)
    a255 = frame_rgba[..., 3] * 255.0
    ah_e = float(np.abs(a255[:, 0] - a255[:, -1]).mean())
    ah_i = float(np.abs(a255[:, 1:] - a255[:, :-1]).mean())
    av_e = float(np.abs(a255[0, :] - a255[-1, :]).mean())
    av_i = float(np.abs(a255[1:, :] - a255[:-1, :]).mean())

    return {
        "seam_ratio_h": round(float(h_ratio), 4),
        "seam_ratio_v": round(float(v_ratio), 4),
        "raw_ratio_h": round(float(h_raw_ratio), 4),
        "raw_ratio_v": round(float(v_raw_ratio), 4),
        "edge_rgb_h": round(float(_agg(h_edge_rgb)), 3),
        "edge_rgb_v": round(float(_agg(v_edge_rgb)), 3),
        "interior_rgb_h": round(float(_agg(h_int_rgb)), 3),
        "interior_rgb_v": round(float(_agg(v_int_rgb)), 3),
        "strip_ratio_h": round(float(h_strip_ratio), 4),
        "strip_ratio_v": round(float(v_strip_ratio), 4),
        "strip_rgb_h": round(float(h_strip_e), 3),
        "strip_rgb_v": round(float(v_strip_e), 3),
        "border_grid_z_h": round(float(bg_z_h), 3),
        "border_grid_z_v": round(float(bg_z_v), 3),
        "border_lum_delta_h": round(float(bg_d_h), 4),
        "border_lum_delta_v": round(float(bg_d_v), 4),
        "alpha_ratio_h": round(float(ah_e / max(ah_i, FLOOR_RGB)), 4),
        "alpha_ratio_v": round(float(av_e / max(av_i, FLOOR_RGB)), 4),
        "alpha_delta_h": round(float(ah_e), 3),
        "alpha_delta_v": round(float(av_e), 3),
    }


def measure_macro_repetition(frame_rgba: np.ndarray, category: str) -> Dict[str, float]:
    """
    Quantify how visibly repetitive a texture looks when tiled into a 3x3 grid.

    Combines 4 perceptual & spectral diagnostics:
      1. `fft_low_harmonic_ratio`: energy in tile-period harmonics `1 <= r <= 2.5`.
      2. `fft_top4_peak_ratio`: energy concentration in top 4 Fourier bins (catches
         pure sine-wave / diagonal waffle liquids & bars).
      3. `autocorr_mid_lobe`: max normalized 2D cyclic autocorrelation magnitude in
         the mid-lag annulus `r in [0.22*N, 0.50*N]` (strong side-lobes = repeating
         waffles/stripes/stamps in 3x3).
      4. `macro_blob_contrast` & `vignette_delta`: perceptual OKLab macro-envelope
         contrast (`sigma ~ W/11`) and center-vs-border shading vignette.
    """
    h, w, _ = frame_rgba.shape
    lab = srgb_to_oklab(frame_rgba[..., :3])
    L = lab[..., 0]
    a_ch = lab[..., 1]
    b_ch = lab[..., 2]

    L0 = L - float(L.mean())
    lum_std = float(L0.std())

    # Flat/nearly-solid texture has zero macro repetition
    if lum_std < 0.008 and float(a_ch.std()) < 0.008 and float(b_ch.std()) < 0.008:
        return {
            "repetition_score": 0.0,
            "fft_low_harmonic_ratio": 0.0,
            "fft_top4_peak_ratio": 0.0,
            "autocorr_mid_lobe": 0.0,
            "macro_blob_contrast": 0.0,
            "vignette_delta": 0.0,
            "sparse_stamp_score": 0.0,
            "clump_cv": 0.0,
            "lum_std": round(lum_std, 4),
        }

    # 1 & 2. 2D FFT power spectrum on luminance + weighted chroma
    F_L = np.abs(np.fft.fft2(L0)) ** 2
    F_a = np.abs(np.fft.fft2(a_ch - float(a_ch.mean()))) ** 2
    F_b = np.abs(np.fft.fft2(b_ch - float(b_ch.mean()))) ** 2
    P = F_L + 0.5 * (F_a + F_b)
    P[0, 0] = 0.0
    total_ac = float(P.sum()) + 1e-12

    fy = np.fft.fftfreq(h) * h
    fx = np.fft.fftfreq(w) * w
    FX, FY = np.meshgrid(fx, fy)
    R = np.sqrt(FX * FX + FY * FY)

    low_mask = (R >= 0.5) & (R <= 2.5)
    fft_low_ratio = float(P[low_mask].sum() / total_ac)

    flat_p = np.sort(P.ravel())[::-1]
    fft_top4 = float(flat_p[:4].sum() / total_ac)

    # 3. 2D Cyclic Autocorrelation mid-lag side-lobe magnitude
    ac = np.fft.ifft2(F_L).real
    ac0 = float(ac[0, 0])
    if ac0 > 1e-10:
        ac_norm = np.fft.fftshift(ac / ac0)
        yy = np.arange(h) - h // 2
        xx = np.arange(w) - w // 2
        XX, YY = np.meshgrid(xx, yy)
        r_lag = np.sqrt((XX / float(w)) ** 2 + (YY / float(h)) ** 2)
        if category == "tree_bark":
            # Bark naturally correlates along Y (vertical grain), so inspect horizontal mid-lags
            mid_annulus = (np.abs(XX / float(w)) >= 0.20) & (np.abs(XX / float(w)) <= 0.48) & (np.abs(YY / float(h)) <= 0.15)
        else:
            mid_annulus = (r_lag >= 0.22) & (r_lag <= 0.48)
        autocorr_mid = float(np.percentile(np.abs(ac_norm[mid_annulus]), 97)) if np.any(mid_annulus) else 0.0
    else:
        autocorr_mid = 0.0

    # 4. Weber-normalized macro-envelope blotch contrast (critical for dark obsidian/vulcanized rock!)
    L_mean = float(L.mean())
    weber_denom = L_mean + 0.14
    sigma = max(1.5, min(h, w) / 11.0)
    blur_lab = _periodic_gauss_2d(lab, sigma=sigma)
    blur_L = blur_lab[..., 0]
    blur_dE = np.linalg.norm(blur_lab - blur_lab.mean(axis=(0, 1), keepdims=True), axis=-1)
    macro_blob_L_weber = float(np.percentile(blur_L, 98) - np.percentile(blur_L, 2)) / weber_denom
    macro_blob_dE_weber = float(np.percentile(blur_dE, 97)) * 1.45 / weber_denom
    macro_blob_contrast = max(macro_blob_L_weber, macro_blob_dE_weber)

    # Center-vs-border vignette delta (Weber-normalized)
    cy0, cy1 = h // 4, max(h // 4 + 1, 3 * h // 4)
    cx0, cx1 = w // 4, max(w // 4 + 1, 3 * w // 4)
    center_mask = np.zeros((h, w), dtype=bool)
    center_mask[cy0:cy1, cx0:cx1] = True
    vignette_delta = abs(float(L[center_mask].mean() - L[~center_mask].mean())) / weber_denom

    # 5. Sparse Repeating Stamp / Salient Feature Clumping Detector:
    # Catches thin stamped cracks/veins/spots/blotches that sit on a calm rock
    # background (e.g. cracked_amethyst_basalt, goo_infused_basalt, solid_goo_block).
    med_lab = np.median(lab.reshape(-1, 3), axis=0)
    salience = np.linalg.norm(lab - med_lab, axis=-1) / weber_denom
    s_p50 = float(np.percentile(salience, 50))
    s_p75 = float(np.percentile(salience, 75))
    s_p99 = float(np.percentile(salience, 99))
    salience_peak_ratio = s_p99 / max(s_p50, 0.035)
    excess = np.maximum(salience - s_p75, 0.0) ** 2
    clump_cv = 0.0
    if s_p99 > 0.14 and float(excess.sum()) > 1e-8 and h >= 16 and w >= 16:
        # Measure spatial concentration across a 4x4 subgrid (16 cells)
        gh, gw = h // 4, w // 4
        cells = excess[: gh * 4, : gw * 4].reshape(4, gh, 4, gw).sum(axis=(1, 3))
        c_mean = float(cells.mean())
        if c_mean > 1e-9:
            clump_cv = float(cells.std() / c_mean)
            # Also evaluate half-shifted 4x4 subgrid in case a stamp sits right on cell lines
            ex_s = np.roll(np.roll(excess, gh // 2, axis=0), gw // 2, axis=1)
            cells_s = ex_s[: gh * 4, : gw * 4].reshape(4, gh, 4, gw).sum(axis=(1, 3))
            clump_cv = max(clump_cv, float(cells_s.std() / max(float(cells_s.mean()), 1e-9)))
    # Sparse stamp score activates ONLY when features are both high-contrast (peak_ratio > 2.8) AND spatially clumped (clump_cv > 1.05)
    c_stamp = float(
        np.clip((salience_peak_ratio - 2.6) / 3.2, 0.0, 1.0)
        * np.clip((clump_cv - 0.95) / 1.35, 0.0, 1.0)
        * np.clip((s_p99 - 0.12) / 0.18, 0.0, 1.0)
    )

    # Composite repetition_score in [0, 1]
    c_low = np.clip((fft_low_ratio - 0.30) / 0.62, 0.0, 1.0)
    c_peak = np.clip((fft_top4 - 0.22) / 0.58, 0.0, 1.0)
    c_ac = np.clip((autocorr_mid - 0.16) / 0.45, 0.0, 1.0)
    c_blob = np.clip((macro_blob_contrast - 0.22) / 0.52, 0.0, 1.0)
    c_vig = np.clip((vignette_delta - 0.06) / 0.24, 0.0, 1.0)

    if category == "building":
        # Architectural bricks/tiles intentionally have regular geometry;
        # flag vignette, macro blotch, and 1-cycle single-wave domination.
        rep = 0.18 * c_low + 0.12 * c_peak + 0.12 * c_ac + 0.28 * c_blob + 0.30 * c_vig
    elif category == "tree_bark":
        # Vertical grain is expected; strong horizontal bar periodicity + blob + vignette is bad
        rep = 0.18 * c_low + 0.22 * c_peak + 0.25 * c_ac + 0.25 * c_blob + 0.10 * c_vig
    else:
        # Natural terrain, liquids, ores, leaves: ALL signals matter strongly!
        rep = 0.24 * c_low + 0.22 * c_peak + 0.18 * c_ac + 0.24 * c_blob + 0.06 * c_vig + 0.06 * c_stamp
        # A stark isolated repeating stamp on natural terrain is itself an unmistakable grid artifact!
        rep = max(rep, 0.78 * c_stamp)

    # Boost if pure sine-wave waffle liquid (e.g. lowE > 0.85 and top4 > 0.50)
    if fft_low_ratio > 0.85 and fft_top4 > 0.48:
        rep = max(rep, 0.72 + 0.25 * (fft_low_ratio - 0.85) / 0.15)

    return {
        "repetition_score": round(float(np.clip(rep, 0.0, 1.0)), 4),
        "fft_low_harmonic_ratio": round(fft_low_ratio, 4),
        "fft_top4_peak_ratio": round(fft_top4, 4),
        "autocorr_mid_lobe": round(autocorr_mid, 4),
        "macro_blob_contrast": round(macro_blob_contrast, 4),
        "vignette_delta": round(vignette_delta, 4),
        "sparse_stamp_score": round(c_stamp, 4),
        "clump_cv": round(clump_cv, 3),
        "lum_std": round(lum_std, 4),
    }


def measure_temporal_loop(frames: List[np.ndarray], frame_order: List[int]) -> Dict[str, float]:
    """Check frame-to-frame smoothness, loop continuity, AND half-cycle live animation."""
    if len(frame_order) < 2:
        return {
            "temporal_loop_ratio": 1.0,
            "temporal_rgb_loop_ratio": 1.0,
            "temporal_wrap_rgb": 0.0,
            "temporal_adj_median_rgb": 0.0,
            "temporal_max_spike_ratio": 1.0,
            "temporal_max_adj_rgb": 0.0,
            "albedo_f0_fhalf": 0.0,
        }

    seq = [frames[i] for i in frame_order]
    adj_ok: List[float] = []
    adj_rgb: List[float] = []
    for i in range(len(seq) - 1):
        d_ok = float(np.linalg.norm(srgb_to_oklab(seq[i + 1][..., :3]) - srgb_to_oklab(seq[i][..., :3]), axis=-1).mean())
        d_rgb = float(np.linalg.norm((seq[i + 1][..., :3] - seq[i][..., :3]) * 255.0, axis=-1).mean())
        adj_ok.append(d_ok)
        adj_rgb.append(d_rgb)

    wrap_ok = float(np.linalg.norm(srgb_to_oklab(seq[0][..., :3]) - srgb_to_oklab(seq[-1][..., :3]), axis=-1).mean())
    wrap_rgb = float(np.linalg.norm((seq[0][..., :3] - seq[-1][..., :3]) * 255.0, axis=-1).mean())

    half_idx = len(seq) // 2
    f0_fhalf = float(np.linalg.norm((seq[half_idx][..., :3] - seq[0][..., :3]) * 255.0, axis=-1).mean())

    med_ok = float(np.median(adj_ok))
    med_rgb = float(np.median(adj_rgb))
    max_ok = float(np.max(adj_ok))
    max_rgb = float(np.max(adj_rgb))

    loop_ratio = wrap_ok / max(med_ok, FLOOR_OKLAB * 0.75)
    rgb_loop_ratio = wrap_rgb / max(med_rgb, 0.25)
    spike_ratio = max_ok / max(med_ok, FLOOR_OKLAB * 0.75)

    return {
        "temporal_loop_ratio": round(float(loop_ratio), 4),
        "temporal_rgb_loop_ratio": round(float(rgb_loop_ratio), 4),
        "temporal_wrap_rgb": round(float(wrap_rgb), 3),
        "temporal_adj_median_rgb": round(float(med_rgb), 3),
        "temporal_max_spike_ratio": round(float(spike_ratio), 4),
        "temporal_max_adj_rgb": round(float(max_rgb), 3),
        "albedo_f0_fhalf": round(float(f0_fhalf), 3),
    }


def measure_flow_scroll_shift(eval_frames: List[np.ndarray], step: int = 4) -> Dict[str, Any]:
    """
    2D FFT phase/normalized cross-correlation proving `*_flow` genuinely advects
    DOWNWARD (`dy == +step px, dx == 0 px`) across `f -> f + step` on the rendered
    half-UV sub-tile (catches frozen-in-place lava/latex regressions!).
    """
    n = len(eval_frames)
    if n <= step:
        return {"checked": False, "dx": 0, "dy": 0, "expected_dy": step, "peak_corr": 0.0, "passed": False}

    h, w = eval_frames[0].shape[:2]
    # Exact expected downward shift over `step` frames for 1 full tile-height wrap per cycle
    # (e.g. 32px / 32f = 1.0 px/f -> dy=+4; 32px / 64f = 0.5 px/f -> dy=+2).
    expected_dy = max(1, int(round(step * float(h) / float(n))))
    probes = sorted({0, n // 4, n // 2, (3 * n) // 4})
    dxs: List[int] = []
    dys: List[int] = []
    corrs: List[float] = []

    for fi in probes:
        a = eval_frames[fi][..., :3].astype(np.float64)
        b = eval_frames[(fi + step) % n][..., :3].astype(np.float64)
        # Sum normalized 2D cross-correlation over R, G, B (robust to pure-tint or dark fluids)
        xc_sum = np.zeros((h, w), dtype=np.float64)
        norm_sum = 0.0
        for c in range(3):
            ac = a[..., c] - float(a[..., c].mean())
            bc = b[..., c] - float(b[..., c].mean())
            denom = math.sqrt(float((ac * ac).sum()) * float((bc * bc).sum()))
            if denom > 1e-9:
                # If b(y,x) = a((y - dy) % h, (x - dx) % w), ifft2(fft2(b) * conj(fft2(a))) peaks at (dy, dx)!
                xc_sum += np.fft.ifft2(np.fft.fft2(bc) * np.conj(np.fft.fft2(ac))).real / denom
                norm_sum += 1.0
        if norm_sum > 0.0:
            xc_avg = xc_sum / norm_sum
        else:
            xc_avg = xc_sum
        py, px = np.unravel_index(int(np.argmax(xc_avg)), xc_avg.shape)
        peak = float(xc_avg[py, px])
        dy = int(py - h) if py > h // 2 else int(py)
        dx = int(px - w) if px > w // 2 else int(px)
        dxs.append(dx)
        dys.append(dy)
        corrs.append(peak)

    # Consensus across all 4 evenly-spaced temporal probes
    passed = all(dx == 0 and dy == expected_dy and c >= 0.40 for dx, dy, c in zip(dxs, dys, corrs))
    return {
        "checked": True,
        "dx_probes": dxs,
        "dy_probes": dys,
        "dx": int(round(float(np.median(dxs)))),
        "dy": int(round(float(np.median(dys)))),
        "expected_dy": int(expected_dy),
        "peak_corr": round(float(min(corrs)), 4),
        "passed": passed,
    }


def measure_quadrant_2x2_mismatch(frames: List[np.ndarray]) -> Tuple[float, float]:
    """
    Verify exact 2x2 quadrant periodicity (`q00 == q01 == q10 == q11`) across ALL 4 RGBA
    channels on every frame. Returns `(max_mean_diff_255, max_pixel_diff_255)`.
    """
    max_mean = 0.0
    max_px = 0.0
    for fr in frames:
        fh, fw = fr.shape[:2]
        hh, hw = fh // 2, fw // 2
        q00 = fr[:hh, :hw, :]
        q01 = fr[:hh, hw : 2 * hw, :]
        q10 = fr[hh : 2 * hh, :hw, :]
        q11 = fr[hh : 2 * hh, hw : 2 * hw, :]
        for q in (q01, q10, q11):
            d = np.abs(q00 - q) * 255.0
            max_mean = max(max_mean, float(d.mean()))
            max_px = max(max_px, float(d.max()))
    return round(max_mean, 4), round(max_px, 4)


def measure_pbr_companion(
    albedo_path: Path,
    suffix: str,
    albedo_meta: Dict[str, Any],
    check_axes: List[str],
    is_mc_flow: bool = False,
) -> Dict[str, Any]:
    """Audit companion `_n.png` or `_s.png` LabPBR 1.3 map."""
    comp_path = albedo_path.with_name(albedo_path.stem + suffix + ".png")
    if not comp_path.exists():
        return {"present": False, "dim_match": False, "issues": [f"missing_{suffix[1:]}"]}

    frames, meta = load_texture_frames(comp_path)
    dim_match = (meta["width"] == albedo_meta["width"] and meta["height"] == albedo_meta["height"])
    issues: List[str] = []
    if not dim_match:
        issues.append(f"{suffix[1:]}_dim_mismatch({meta['width']}x{meta['height']}!={albedo_meta['width']}x{albedo_meta['height']})")
    if albedo_meta["is_animated"] and meta["num_raw_frames"] != albedo_meta["num_raw_frames"]:
        issues.append(f"{suffix[1:]}_frame_count_mismatch")
    if albedo_meta.get("has_mcmeta"):
        alb_mc = Path(str(albedo_path) + ".mcmeta")
        cmp_mc = Path(str(comp_path) + ".mcmeta")
        if not cmp_mc.exists():
            issues.append(f"{suffix[1:]}_missing_mcmeta")
        elif alb_mc.exists() and alb_mc.read_text(encoding="utf-8").strip() != cmp_mc.read_text(encoding="utf-8").strip():
            issues.append(f"{suffix[1:]}_mcmeta_mismatch")

    eval_frames = frames
    flow_2x2_mean = 0.0
    flow_2x2_max_px = 0.0
    if is_mc_flow and frames[0].shape[0] >= 16 and frames[0].shape[1] >= 16 and frames[0].shape[0] % 2 == 0 and frames[0].shape[1] % 2 == 0:
        flow_2x2_mean, flow_2x2_max_px = measure_quadrant_2x2_mismatch(frames)
        if flow_2x2_max_px > 0.01:
            issues.append(f"{suffix[1:]}_flow_not_2x2_tiled(maxPx={flow_2x2_max_px:.2f})")
        hh, hw = frames[0].shape[0] // 2, frames[0].shape[1] // 2
        eval_frames = [fr[:hh, :hw, :] for fr in frames]

    # Measure seam across all frames (using half-UV quadrant for MC *_flow strips;
    # p85 for animated strips to prevent 1-frame noise spikes while failing cuts > 1.95x)
    f_ms = [measure_frame_seams(fr, is_pbr=True) for fr in eval_frames]
    if len(f_ms) > 1:
        def _agg_frames(key: str, cap_max: bool = True) -> float:
            vals = [m[key] for m in f_ms]
            mx = float(max(vals))
            p85 = float(np.percentile(vals, 85))
            return mx if (cap_max and mx > 1.95) else p85
        worst_h = _agg_frames("seam_ratio_h")
        worst_v = _agg_frames("seam_ratio_v")
        worst_rgb_h = _agg_frames("edge_rgb_h", cap_max=False)
        worst_rgb_v = _agg_frames("edge_rgb_v", cap_max=False)
        worst_a_h = _agg_frames("alpha_ratio_h")
        worst_a_v = _agg_frames("alpha_ratio_v")
        worst_ad_h = _agg_frames("alpha_delta_h", cap_max=False)
        worst_ad_v = _agg_frames("alpha_delta_v", cap_max=False)
    else:
        m0 = f_ms[0]
        worst_h, worst_v = m0["seam_ratio_h"], m0["seam_ratio_v"]
        worst_rgb_h, worst_rgb_v = m0["edge_rgb_h"], m0["edge_rgb_v"]
        worst_a_h, worst_a_v = m0["alpha_ratio_h"], m0["alpha_ratio_v"]
        worst_ad_h, worst_ad_v = m0["alpha_delta_h"], m0["alpha_delta_v"]

    f0_u8 = np.clip(np.rint(eval_frames[0] * 255.0), 0, 255).astype(np.uint8)
    extra: Dict[str, Any] = {}
    if len(eval_frames) >= 2:
        fh = eval_frames[len(eval_frames) // 2]
        extra["f0_fhalf_rgb"] = round(
            float(np.linalg.norm((fh[..., :3] - eval_frames[0][..., :3]) * 255.0, axis=-1).mean()), 3
        )
    if is_mc_flow:
        extra["flow_2x2_mean_diff"] = flow_2x2_mean
        extra["flow_2x2_max_px_diff"] = flow_2x2_max_px
    if suffix == "_n":
        # Check LabPBR 1.3 normal invariants: R/G mean near 128, B (AO) > 0, A (Height) mean
        extra["nx_mean"] = round(float(f0_u8[..., 0].mean()), 1)
        extra["ny_mean"] = round(float(f0_u8[..., 1].mean()), 1)
        extra["ao_min"] = int(f0_u8[..., 2].min())
        extra["height_min"] = int(f0_u8[..., 3].min())
        # Pixel-wise symmetric mortar/tile V-bevel detection (works on staggered bricks too!):
        # True symmetric groove has opposite normal signs (nx0*nx1 < 0) AND matching POM height!
        nx_l = f0_u8[:, 0, 0].astype(np.float32) - 128.0
        nx_r = f0_u8[:, -1, 0].astype(np.float32) - 128.0
        h_dh = np.abs(f0_u8[:, 0, 3].astype(np.float32) - f0_u8[:, -1, 3].astype(np.float32))
        h_jump = np.abs(nx_l - nx_r) > 6.0
        sym_h = bool(
            np.any(h_jump)
            and float(((nx_l[h_jump] * nx_r[h_jump] < -4.0) & (h_dh[h_jump] <= 12.0)).mean()) >= 0.65
            and worst_ad_h < 8.0
        )
        ny_t = f0_u8[0, :, 1].astype(np.float32) - 128.0
        ny_b = f0_u8[-1, :, 1].astype(np.float32) - 128.0
        v_dh = np.abs(f0_u8[0, :, 3].astype(np.float32) - f0_u8[-1, :, 3].astype(np.float32))
        v_jump = np.abs(ny_t - ny_b) > 6.0
        sym_v = bool(
            np.any(v_jump)
            and float(((ny_t[v_jump] * ny_b[v_jump] < -4.0) & (v_dh[v_jump] <= 12.0)).mean()) >= 0.65
            and worst_ad_v < 8.0
        )
        extra["symmetric_bevel_h"] = sym_h
        extra["symmetric_bevel_v"] = sym_v
    elif suffix == "_s":
        extra["smoothness_mean"] = round(float(f0_u8[..., 0].mean()), 1)
        extra["f0_max"] = int(f0_u8[..., 1].max())
        extra["emissive_frac"] = round(float((f0_u8[..., 3] < 255).mean()), 4)
        # LabPBR 1.3 Emissive-Interpolation Anti-Strobe Gate:
        # In LabPBR 1.3, alpha=255 means 0% emission while alpha=254 means 100% MAX emission!
        # Linear CPU interpolation across any animated `_s.png` mixing alpha==255 and alpha<255
        # forces sub-ticks through alpha=230..254 -> severe bright orange/white flashing!
        if meta.get("is_animated") and meta.get("interpolate"):
            has_non_em = any(bool(np.any(np.rint(fr[..., 3] * 255.0) >= 255.0)) for fr in eval_frames)
            has_em = any(bool(np.any(np.rint(fr[..., 3] * 255.0) < 255.0)) for fr in eval_frames)
            if has_non_em and has_em:
                issues.append("labpbr_emissive_interp_strobe(s_mixes_255_and_emissive_with_interpolate_true)")

    return {
        "present": True,
        "dim_match": dim_match,
        "seam_ratio_h": round(worst_h, 4),
        "seam_ratio_v": round(worst_v, 4),
        "edge_delta_h": round(worst_rgb_h, 3),
        "edge_delta_v": round(worst_rgb_v, 3),
        "alpha_ratio_h": round(worst_a_h, 4),
        "alpha_ratio_v": round(worst_a_v, 4),
        "alpha_delta_h": round(worst_ad_h, 3),
        "alpha_delta_v": round(worst_ad_v, 3),
        "issues": issues,
        **extra,
    }


# ---------------------------------------------------------------------------
# Texture Audit Record & Verdict Logic
# ---------------------------------------------------------------------------

@dataclass
class AuditThresholds:
    max_seam_ratio: float = 1.45
    warn_seam_ratio: float = 1.25
    min_seam_rgb: float = 5.0
    max_strip_ratio: float = 1.75
    max_border_grid_z: float = 3.8
    min_border_lum_delta: float = 0.085
    max_rep_natural: float = 0.56
    warn_rep_natural: float = 0.40
    max_rep_bark: float = 0.62
    max_rep_building: float = 0.68
    min_temporal_ratio: float = 0.70
    max_temporal_ratio: float = 1.35
    min_live_anim_f0_fhalf: float = 7.0
    max_flow_2x2_px_diff: float = 0.01
    max_pbr_normal_ratio: float = 1.65
    max_pbr_spec_ratio: float = 1.90


def audit_single_texture(
    png_path: Path,
    model_roles: Dict[str, Set[Tuple[str, str]]],
    thresholds: AuditThresholds,
    force_tiling: bool = False,
) -> Dict[str, Any]:
    stem = png_path.stem
    frames, meta = load_texture_frames(png_path)
    category, tiling_mode, check_axes = classify_texture(stem, meta, frames[0], model_roles, force_tiling=force_tiling)

    # Minecraft LiquidBlockRenderer samples flowing fluid textures (`*_flow`) using UV [0..0.5],
    # i.e. strictly the top-left half-frame quadrant (and a 0.5-span rotated square on horizontal
    # flow)! Enforce exact 2x2 half-frame RGBA periodicity on `*_flow` strips (+ _n/_s) AND evaluate
    # spatial 3x3 seams & macro-repetition on the actually rendered [0:W/2, 0:H/2] sub-tile!
    is_mc_flow = (
        category == "liquid_animated"
        and stem.lower().endswith("_flow")
        and frames[0].shape[0] >= 16
        and frames[0].shape[1] >= 16
        and frames[0].shape[0] % 2 == 0
        and frames[0].shape[1] % 2 == 0
    )
    flow_half_mean_diff = 0.0
    flow_half_max_px_diff = 0.0
    eval_frames = frames
    if is_mc_flow:
        half_h = frames[0].shape[0] // 2
        half_w = frames[0].shape[1] // 2
        flow_half_mean_diff, flow_half_max_px_diff = measure_quadrant_2x2_mismatch(frames)
        eval_frames = [fr[:half_h, :half_w, :] for fr in frames]

    # Evaluate spatial seams across ALL frames (using rendered sub-tile for *_flow)
    frame_seams = [measure_frame_seams(fr, is_pbr=False) for fr in eval_frames]
    worst_idx = 0
    best_max = -1.0
    for idx, sm in enumerate(frame_seams):
        ax_vals = []
        if "H" in check_axes or not check_axes:
            ax_vals.append(sm["seam_ratio_h"])
        if "V" in check_axes or not check_axes:
            ax_vals.append(sm["seam_ratio_v"])
        mval = max(ax_vals) if ax_vals else 0.0
        if mval > best_max:
            best_max = mval
            worst_idx = idx

    if len(frame_seams) > 1:
        # For animated strips (16-24 frames), use 85th percentile across frames to avoid
        # 1-frame finite-sample noise on 32px veined lava while still failing any persistent
        # seam OR catastrophic single-frame cut (worst_frame > 1.95x).
        seams = dict(frame_seams[worst_idx])
        p85_h = float(np.percentile([s["seam_ratio_h"] for s in frame_seams], 85))
        p85_v = float(np.percentile([s["seam_ratio_v"] for s in frame_seams], 85))
        max_h = float(max(s["seam_ratio_h"] for s in frame_seams))
        max_v = float(max(s["seam_ratio_v"] for s in frame_seams))
        seams["seam_ratio_h"] = round(max_h if max_h > 1.95 else p85_h, 4)
        seams["seam_ratio_v"] = round(max_v if max_v > 1.95 else p85_v, 4)
        seams["strip_ratio_h"] = round(float(np.percentile([s["strip_ratio_h"] for s in frame_seams], 85)), 4)
        seams["strip_ratio_v"] = round(float(np.percentile([s["strip_ratio_v"] for s in frame_seams], 85)), 4)
        seams["strip_rgb_h"] = round(float(np.percentile([s["strip_rgb_h"] for s in frame_seams], 85)), 3)
        seams["strip_rgb_v"] = round(float(np.percentile([s["strip_rgb_v"] for s in frame_seams], 85)), 3)
        seams["border_grid_z_h"] = round(float(np.percentile([s["border_grid_z_h"] for s in frame_seams], 85)), 3)
        seams["border_grid_z_v"] = round(float(np.percentile([s["border_grid_z_v"] for s in frame_seams], 85)), 3)
        seams["border_lum_delta_h"] = round(float(np.percentile([s["border_lum_delta_h"] for s in frame_seams], 85)), 4)
        seams["border_lum_delta_v"] = round(float(np.percentile([s["border_lum_delta_v"] for s in frame_seams], 85)), 4)
        seams["max_frame_seam_ratio_h"] = round(max_h, 4)
        seams["max_frame_seam_ratio_v"] = round(max_v, 4)
        seams["mean_seam_ratio_h"] = round(float(np.mean([s["seam_ratio_h"] for s in frame_seams])), 4)
        seams["mean_seam_ratio_v"] = round(float(np.mean([s["seam_ratio_v"] for s in frame_seams])), 4)
        seams["edge_rgb_h"] = round(float(np.percentile([s["edge_rgb_h"] for s in frame_seams], 85)), 3)
        seams["edge_rgb_v"] = round(float(np.percentile([s["edge_rgb_v"] for s in frame_seams], 85)), 3)
    else:
        seams = dict(frame_seams[0])
    seams["worst_frame_index"] = worst_idx

    # Repetition metrics (average across up to 4 evenly-spaced frames for animated strips)
    if len(eval_frames) > 1:
        sample_ids = sorted({0, len(eval_frames) // 3, (2 * len(eval_frames)) // 3, len(eval_frames) - 1})
        reps = [measure_macro_repetition(eval_frames[i], category) for i in sample_ids]
        rep = {k: round(float(np.mean([r[k] for r in reps])), 4) for k in reps[0]}
        rep["max_frame_repetition_score"] = round(float(max(r["repetition_score"] for r in reps)), 4)
    else:
        rep = measure_macro_repetition(eval_frames[0], category)

    temporal = measure_temporal_loop(eval_frames, meta["frame_order"]) if meta["is_animated"] else None
    flow_scroll = measure_flow_scroll_shift(eval_frames, step=4) if is_mc_flow else None
    pbr_n = measure_pbr_companion(png_path, "_n", meta, check_axes, is_mc_flow=is_mc_flow)
    pbr_s = measure_pbr_companion(png_path, "_s", meta, check_axes, is_mc_flow=is_mc_flow)
    if temporal is not None:
        temporal["normal_f0_fhalf"] = float(pbr_n.get("f0_fhalf_rgb", 0.0)) if pbr_n.get("present") else 0.0

    # Determine status & explicit failure/warning reasons
    fail_reasons: List[str] = []
    warn_reasons: List[str] = []

    is_tiling = len(check_axes) > 0
    is_natural = category in ("terrain_natural", "terrain_side", "liquid_animated", "animated_other", "tree_bark", "tree_leaves", "ore")

    if is_tiling:
        # 0. Minecraft LiquidBlockRenderer half-UV 2x2 periodicity, resolution & downward flow guard
        if is_mc_flow and flow_half_max_px_diff > thresholds.max_flow_2x2_px_diff:
            fail_reasons.append(
                f"flow_not_2x2_tiled(mean={flow_half_mean_diff:.2f},maxPx={flow_half_max_px_diff:.2f})"
            )
        if is_mc_flow and (eval_frames[0].shape[0] < 32 or eval_frames[0].shape[1] < 32):
            fail_reasons.append(
                f"flow_halfuv_lowres({eval_frames[0].shape[1]}x{eval_frames[0].shape[0]}<32x32)"
            )
        if is_mc_flow and flow_scroll is not None and not flow_scroll["passed"]:
            fail_reasons.append(
                f"flow_not_scrolling_downward(dx={flow_scroll['dx']},dy={flow_scroll['dy']},exp=+{flow_scroll['expected_dy']},corr={flow_scroll['peak_corr']:.2f})"
            )

        # 1. Albedo edge seam checks on active axes
        for ax in check_axes:
            k = ax.lower()
            sr = seams[f"seam_ratio_{k}"]
            rgb_d = seams[f"edge_rgb_{k}"]
            str_r = seams[f"strip_ratio_{k}"]
            str_rgb = seams[f"strip_rgb_{k}"]
            bg_z = seams[f"border_grid_z_{k}"]
            bg_d = seams[f"border_lum_delta_{k}"]

            if (sr > thresholds.max_seam_ratio and rgb_d > thresholds.min_seam_rgb) or (
                sr > thresholds.max_seam_ratio * 1.25 and rgb_d > 3.5
            ):
                fail_reasons.append(f"albedo_seam_{ax}({sr:.2f}x,dRGB={rgb_d:.1f})")
            elif sr > thresholds.warn_seam_ratio and rgb_d > 3.5:
                warn_reasons.append(f"albedo_seam_{ax}_warn({sr:.2f}x,dRGB={rgb_d:.1f})")

            if str_r > thresholds.max_strip_ratio and str_rgb > thresholds.min_seam_rgb:
                fail_reasons.append(f"albedo_ramp_{ax}({str_r:.2f}x,dRGB={str_rgb:.1f})")

            # Border-grid line check (critical on natural rock/cobble/bark/liquid!)
            if is_natural and bg_z > thresholds.max_border_grid_z and bg_d > thresholds.min_border_lum_delta:
                fail_reasons.append(f"border_grid_line_{ax}(z={bg_z:.1f},dW={bg_d:.3f})")
            elif is_natural and bg_z > 2.9 and bg_d > 0.055:
                warn_reasons.append(f"border_grid_line_{ax}_warn(z={bg_z:.1f},dW={bg_d:.3f})")

        # 2. Macro-repetition check
        rep_score = rep["repetition_score"]
        rep_fail_thr = (
            thresholds.max_rep_building
            if category == "building"
            else (thresholds.max_rep_bark if category == "tree_bark" else thresholds.max_rep_natural)
        )
        rep_warn_thr = rep_fail_thr - 0.16
        if rep_score >= rep_fail_thr:
            fail_reasons.append(
                f"macro_repetition({rep_score:.2f},lowE={rep['fft_low_harmonic_ratio']:.2f},pk4={rep['fft_top4_peak_ratio']:.2f},blob={rep['macro_blob_contrast']:.2f},stamp={rep['sparse_stamp_score']:.2f})"
            )
        elif rep_score >= rep_warn_thr:
            warn_reasons.append(f"macro_repetition_warn({rep_score:.2f},stamp={rep['sparse_stamp_score']:.2f})")

        # 3. Animated temporal loop smoothness + anti-freeze live animation floor
        if temporal is not None:
            rgb_lr = temporal["temporal_rgb_loop_ratio"]
            wrgb = temporal["temporal_wrap_rgb"]
            adj_med = temporal["temporal_adj_median_rgb"]
            spk = temporal["temporal_max_spike_ratio"]
            srgb = temporal["temporal_max_adj_rgb"]
            alb_live = temporal["albedo_f0_fhalf"]
            nrm_live = temporal.get("normal_f0_fhalf", 0.0)
            if adj_med > 0.5 and (rgb_lr < thresholds.min_temporal_ratio or rgb_lr > thresholds.max_temporal_ratio):
                fail_reasons.append(
                    f"temporal_loop_ratio_out_of_band({rgb_lr:.2f}x,wrap={wrgb:.1f},adj={adj_med:.1f})"
                )
            if spk > 2.25 and srgb > 5.0:
                fail_reasons.append(f"temporal_mid_spike({spk:.2f}x,dRGB={srgb:.1f})")
            if category in ("liquid_animated", "animated_other") and max(alb_live, nrm_live) < thresholds.min_live_anim_f0_fhalf:
                fail_reasons.append(
                    f"temporal_frozen_animation(alb_f0fh={alb_live:.2f},nrm_f0fh={nrm_live:.2f}<{thresholds.min_live_anim_f0_fhalf:.1f})"
                )

        # 4. LabPBR _n / _s checks
        if not pbr_n.get("present"):
            warn_reasons.append("missing_labpbr_n")
        else:
            if pbr_n.get("issues"):
                fail_reasons.extend(pbr_n["issues"])
            for ax in check_axes:
                k = ax.lower()
                nr = pbr_n[f"seam_ratio_{k}"]
                nd = pbr_n[f"edge_delta_{k}"]
                ar = pbr_n[f"alpha_ratio_{k}"]
                ad = pbr_n[f"alpha_delta_{k}"]
                sym_bevel = bool(pbr_n.get(f"symmetric_bevel_{k}", False))
                if is_natural:
                    # Natural materials should NEVER have hard normal seams or bevel borders!
                    if nr > thresholds.max_pbr_normal_ratio and nd > 5.0:
                        fail_reasons.append(f"normal_seam_{ax}({nr:.2f}x,d={nd:.1f})")
                    elif nr > 1.35 and nd > 4.0:
                        warn_reasons.append(f"normal_seam_{ax}_warn({nr:.2f}x,d={nd:.1f})")
                else:
                    # Building materials: allow symmetric brick/tile V-bevel, fail height discontinuities or asymmetric seams
                    if ar > 1.75 and ad > 5.0:
                        fail_reasons.append(f"normal_height_seam_{ax}({ar:.2f}x,dH={ad:.1f})")
                    elif (not sym_bevel) and nr > thresholds.max_pbr_normal_ratio * 1.25 and nd > 7.0:
                        fail_reasons.append(f"normal_seam_{ax}({nr:.2f}x,d={nd:.1f})")

        if not pbr_s.get("present"):
            warn_reasons.append("missing_labpbr_s")
        else:
            if pbr_s.get("issues"):
                fail_reasons.extend(pbr_s["issues"])
            for ax in check_axes:
                k = ax.lower()
                sr_p = pbr_s[f"seam_ratio_{k}"]
                sd_p = pbr_s[f"edge_delta_{k}"]
                if sr_p > (thresholds.max_pbr_spec_ratio if is_natural else thresholds.max_pbr_spec_ratio * 1.25) and sd_p > 6.5:
                    fail_reasons.append(f"specular_seam_{ax}({sr_p:.2f}x,d={sd_p:.1f})")

    if not is_tiling:
        status = "INFO"
    elif fail_reasons:
        status = "FAIL"
    elif warn_reasons:
        status = "WARN"
    else:
        status = "PASS"

    # Unified severity score for worst-offender ranking (higher = worse)
    ax_seam_max = 0.0
    ax_grid_max = 0.0
    ax_n_max = 0.0
    if is_tiling:
        for ax in check_axes:
            k = ax.lower()
            if seams[f"edge_rgb_{k}"] > 2.5:
                ax_seam_max = max(ax_seam_max, seams[f"seam_ratio_{k}"])
            if is_natural and seams[f"border_lum_delta_{k}"] > 0.02:
                ax_grid_max = max(ax_grid_max, seams[f"border_grid_z_{k}"] / 3.0)
            if pbr_n.get("present") and pbr_n[f"edge_delta_{k}"] > 4.0:
                if is_natural or not pbr_n.get(f"symmetric_bevel_{k}", False):
                    ax_n_max = max(ax_n_max, pbr_n[f"seam_ratio_{k}"])
    severity = (
        max(0.0, ax_seam_max - 1.0) * 1.8
        + max(0.0, ax_grid_max - 0.8) * 1.4
        + rep["repetition_score"] * 2.2
        + max(0.0, ax_n_max - 1.1) * 0.9
        + (max(0.0, (temporal["temporal_loop_ratio"] - 1.15)) * 1.5 if temporal else 0.0)
        + (1.2 if status == "FAIL" else (0.3 if status == "WARN" else 0.0))
    )

    return {
        "stem": stem,
        "path": str(png_path),
        "category": category,
        "tiling_mode": tiling_mode,
        "check_axes": check_axes,
        "status": status,
        "severity": round(float(severity), 4),
        "fail_reasons": fail_reasons,
        "warn_reasons": warn_reasons,
        "meta": {k: v for k, v in meta.items() if k != "frame_order"},
        "seams": seams,
        "repetition": rep,
        "temporal": temporal,
        "flow_half_uv": {
            "enabled": is_mc_flow,
            "subtile_w": int(eval_frames[0].shape[1]),
            "subtile_h": int(eval_frames[0].shape[0]),
            "albedo_mean_diff": flow_half_mean_diff,
            "albedo_max_px_diff": flow_half_max_px_diff,
            "n_max_px_diff": float(pbr_n.get("flow_2x2_max_px_diff", 0.0)),
            "s_max_px_diff": float(pbr_s.get("flow_2x2_max_px_diff", 0.0)),
            "scroll_check": flow_scroll,
        } if is_mc_flow else None,
        "labpbr_n": pbr_n,
        "labpbr_s": pbr_s,
    }


# ---------------------------------------------------------------------------
# 3x3 Contact Sheet Renderer
# ---------------------------------------------------------------------------

STATUS_COLORS: Dict[str, Tuple[int, int, int]] = {
    "PASS": (52, 211, 153),
    "WARN": (251, 191, 36),
    "FAIL": (248, 113, 113),
    "INFO": (148, 163, 184),
}

CAT_SHORT: Dict[str, str] = {
    "terrain_natural": "TERRAIN",
    "terrain_side": "SIDE-H",
    "liquid_animated": "LIQUID",
    "animated_other": "ANIM",
    "tree_bark": "BARK",
    "tree_leaves": "LEAVES",
    "ore": "ORE",
    "building": "BLDG",
    "endcap_framed": "FRAMED",
    "cutout_sprite": "CUTOUT",
    "uv_atlas_3d": "3D-UV",
}


def _load_font(size: int) -> ImageFont.ImageFont:
    for candidate in (
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/seguisb.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ):
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _make_3x3_tile(
    png_path: Path,
    frame_idx: int,
    cell_px: int,
    checker_bg: bool = True,
    half_uv: bool = False,
) -> Image.Image:
    """Render a crisp nearest-neighbor 3x3 tiled square of size `(cell_px, cell_px)`."""
    frames, _ = load_texture_frames(png_path)
    idx = min(max(0, int(frame_idx)), len(frames) - 1)
    fr = frames[idx]
    if half_uv and fr.shape[0] >= 16 and fr.shape[1] >= 16:
        fr = fr[: fr.shape[0] // 2, : fr.shape[1] // 2, :]
    fr_u8 = np.clip(np.rint(fr * 255.0), 0, 255).astype(np.uint8)
    tile = Image.fromarray(fr_u8, mode="RGBA")
    sub = cell_px // 3
    tile_r = tile.resize((sub, sub), Image.NEAREST)

    # Dark subtle checkerboard behind alpha-cutout textures (e.g., leaves, glass)
    canvas = Image.new("RGBA", (sub * 3, sub * 3), (24, 26, 34, 255))
    if checker_bg:
        arr = np.full((sub * 3, sub * 3, 4), (24, 26, 34, 255), dtype=np.uint8)
        sq = max(4, sub // 8)
        yy = (np.arange(sub * 3) // sq)[:, None]
        xx = (np.arange(sub * 3) // sq)[None, :]
        mask = ((yy + xx) & 1) == 1
        arr[mask] = (36, 40, 52, 255)
        canvas = Image.fromarray(arr, mode="RGBA")

    for gy in range(3):
        for gx in range(3):
            canvas.alpha_composite(tile_r, (gx * sub, gy * sub))
    return canvas.convert("RGB")


def render_contact_sheet(
    records: Sequence[Dict[str, Any]],
    out_path: Path,
    title: str,
    use_normal_map: bool = False,
    cols: int = 5,
    cell_px: int = 192,
) -> Optional[Path]:
    """Render a clean labeled 3x3 contact sheet PNG for visual verification."""
    items = list(records)
    if not items:
        return None

    cell_px = (cell_px // 3) * 3
    sub = cell_px // 3
    cols = max(1, min(cols, len(items)))
    rows = math.ceil(len(items) / cols)

    pad = 16
    tick_pad = 5
    banner_h = 46
    caption_h = 44
    slot_w = cell_px + 2 * tick_pad
    slot_h = cell_px + 2 * tick_pad + caption_h

    img_w = pad + cols * (slot_w + pad)
    img_h = banner_h + pad + rows * (slot_h + pad)

    sheet = Image.new("RGB", (img_w, img_h), (18, 20, 26))
    draw = ImageDraw.Draw(sheet)

    f_title = _load_font(17)
    f_name = _load_font(12)
    f_meta = _load_font(11)

    # Top summary banner
    n_pass = sum(1 for r in items if r["status"] == "PASS")
    n_warn = sum(1 for r in items if r["status"] == "WARN")
    n_fail = sum(1 for r in items if r["status"] == "FAIL")
    draw.rectangle([0, 0, img_w, banner_h], fill=(26, 30, 40))
    draw.line([0, banner_h - 1, img_w, banner_h - 1], fill=(55, 65, 85), width=1)
    header = f"{title}   |   Shown: {len(items)}   PASS: {n_pass}   WARN: {n_warn}   FAIL: {n_fail}"
    draw.text((pad, 13), header, fill=(236, 240, 248), font=f_title)

    for idx, rec in enumerate(items):
        c = idx % cols
        r = idx // cols
        x0 = pad + c * (slot_w + pad)
        y0 = banner_h + pad + r * (slot_h + pad)

        status = rec["status"]
        badge_col = STATUS_COLORS.get(status, (148, 163, 184))

        # Card frame
        draw.rectangle([x0 - 2, y0 - 2, x0 + slot_w + 1, y0 + slot_h + 1], fill=(26, 29, 38), outline=(48, 55, 72))

        src_path = Path(rec["path"])
        if use_normal_map:
            n_path = src_path.with_name(src_path.stem + "_n.png")
            if n_path.exists():
                src_path = n_path

        wf = int(rec["seams"].get("worst_frame_index", 0))
        use_half_uv = bool((rec.get("flow_half_uv") or {}).get("enabled"))
        grid_img = _make_3x3_tile(src_path, frame_idx=wf, cell_px=cell_px, half_uv=use_half_uv)
        tx = x0 + tick_pad
        ty = y0 + tick_pad
        sheet.paste(grid_img, (tx, ty))

        # Non-intrusive outer seam-line tick marks in the 5px margin around the 3x3 image
        tick_col = (120, 135, 165)
        for k in (1, 2):
            off = k * sub
            # Top & bottom vertical seam ticks
            draw.line([tx + off, ty - tick_pad + 1, tx + off, ty - 1], fill=tick_col, width=1)
            draw.line([tx + off, ty + cell_px, tx + off, ty + cell_px + tick_pad - 1], fill=tick_col, width=1)
            # Left & right horizontal seam ticks
            draw.line([tx - tick_pad + 1, ty + off, tx - 1, ty + off], fill=tick_col, width=1)
            draw.line([tx + cell_px, ty + off, tx + cell_px + tick_pad - 1, ty + off], fill=tick_col, width=1)

        # Status accent bar along top of caption
        cy = ty + cell_px + tick_pad + 1
        draw.rectangle([x0, cy, x0 + slot_w, cy + 2], fill=badge_col)

        # Line 1: stem name + status badge
        stem_label = rec["stem"] + ("_n" if use_normal_map else "")
        if len(stem_label) > 22:
            stem_label = stem_label[:21] + "…"
        draw.text((x0 + 4, cy + 5), stem_label, fill=(235, 238, 245), font=f_name)

        cat_tag = CAT_SHORT.get(rec["category"], rec["category"][:6].upper())
        badge_txt = f"{status}"
        bx = x0 + slot_w - 38
        draw.rectangle([bx - 3, cy + 4, x0 + slot_w - 3, cy + 18], fill=badge_col)
        draw.text((bx, cy + 5), badge_txt, fill=(14, 16, 22), font=f_meta)

        # Line 2: compact metrics
        sm = rec["seams"]
        rp = rec["repetition"]
        pn = rec["labpbr_n"]
        if use_normal_map and pn.get("present"):
            line2 = f"nH:{pn['seam_ratio_h']:.2f} nV:{pn['seam_ratio_v']:.2f} aH:{pn['alpha_ratio_h']:.2f} aV:{pn['alpha_ratio_v']:.2f}"
        else:
            nf = rec["meta"]["num_raw_frames"]
            if nf > 1 and rec.get("temporal"):
                line2 = f"H:{sm['seam_ratio_h']:.2f} V:{sm['seam_ratio_v']:.2f} R:{rp['repetition_score']:.2f} {nf}f L:{rec['temporal']['temporal_loop_ratio']:.2f}"
            else:
                nmax = max(pn.get("seam_ratio_h", 0.0), pn.get("seam_ratio_v", 0.0)) if pn.get("present") else 0.0
                line2 = f"H:{sm['seam_ratio_h']:.2f} V:{sm['seam_ratio_v']:.2f} R:{rp['repetition_score']:.2f} n:{nmax:.1f} [{cat_tag}]"
        draw.text((x0 + 4, cy + 23), line2[:32], fill=(165, 178, 200), font=f_meta)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, optimize=True)
    return out_path


# ---------------------------------------------------------------------------
# Directory Orchestrator
# ---------------------------------------------------------------------------

def _matches_filters(stem: str, filters: Sequence[str]) -> bool:
    if not filters:
        return True
    sl = stem.lower()
    for pat in filters:
        p = pat.strip().lower()
        if not p:
            continue
        if any(ch in p for ch in "*?[]"):
            if fnmatch.fnmatch(sl, p):
                return True
        elif p in sl:
            return True
    return False


def audit_directory(
    tex_dir: Path,
    models_dir: Optional[Path] = None,
    filters: Sequence[str] = (),
    category_filter: str = "all",
    thresholds: Optional[AuditThresholds] = None,
    force_tiling: bool = False,
) -> Dict[str, Any]:
    """Scan all albedo block PNGs (and their `_n`/`_s` maps) in `tex_dir`."""
    t0 = time.perf_counter()
    thr = thresholds or AuditThresholds()
    model_roles = load_model_texture_roles(models_dir)

    all_pngs = sorted(tex_dir.rglob("*.png"))
    albedo_pngs = [
        p for p in all_pngs
        if not p.stem.endswith("_n") and not p.stem.endswith("_s")
    ]
    if filters:
        albedo_pngs = [p for p in albedo_pngs if _matches_filters(p.stem, filters)]

    records: List[Dict[str, Any]] = []
    for p in albedo_pngs:
        rec = audit_single_texture(p, model_roles, thr, force_tiling=force_tiling)
        if category_filter != "all":
            if category_filter == "tiling" and not rec["check_axes"]:
                continue
            elif category_filter == "natural" and rec["category"] not in ("terrain_natural", "terrain_side", "tree_bark", "tree_leaves", "liquid_animated", "ore"):
                continue
            elif category_filter == "animated" and not rec["meta"]["is_animated"]:
                continue
            elif category_filter not in ("tiling", "natural", "animated") and rec["category"] != category_filter:
                continue
        records.append(rec)

    elapsed = time.perf_counter() - t0
    tiling_recs = [r for r in records if r["check_axes"]]
    counts_by_status = {
        s: sum(1 for r in records if r["status"] == s)
        for s in ("PASS", "WARN", "FAIL", "INFO")
    }
    counts_by_cat: Dict[str, Dict[str, int]] = {}
    for r in records:
        c = counts_by_cat.setdefault(r["category"], {"total": 0, "PASS": 0, "WARN": 0, "FAIL": 0, "INFO": 0})
        c["total"] += 1
        c[r["status"]] += 1

    # Rank worst offenders
    worst_tiling = sorted(tiling_recs, key=lambda r: -r["severity"])
    worst_seam = sorted(
        tiling_recs,
        key=lambda r: -max(
            [r["seams"][f"seam_ratio_{ax.lower()}"] if r["seams"][f"edge_rgb_{ax.lower()}"] > 2.5 else 0.0 for ax in r["check_axes"]]
            + [r["seams"][f"border_grid_z_{ax.lower()}"] / 2.5 if (r["category"] != "building" and r["seams"][f"border_lum_delta_{ax.lower()}"] > 0.025) else 0.0 for ax in r["check_axes"]]
        ),
    )
    worst_rep = sorted(tiling_recs, key=lambda r: -r["repetition"]["repetition_score"])
    worst_normal = sorted(
        [r for r in tiling_recs if r["labpbr_n"].get("present")],
        key=lambda r: -max(r["labpbr_n"][f"seam_ratio_{ax.lower()}"] for ax in r["check_axes"]),
    )

    return {
        "summary": {
            "tex_dir": str(tex_dir),
            "models_dir": str(models_dir) if models_dir else None,
            "total_png_files_in_dir": len(all_pngs),
            "albedo_textures_audited": len(records),
            "tiling_textures_checked": len(tiling_recs),
            "non_tiling_info_only": len(records) - len(tiling_recs),
            "animated_textures_checked": sum(1 for r in records if r["meta"]["is_animated"]),
            "counts_by_status": counts_by_status,
            "counts_by_category": counts_by_cat,
            "seam_fail_count": sum(
                1 for r in tiling_recs if any(x.startswith(("albedo_seam", "albedo_ramp", "border_grid")) for x in r["fail_reasons"])
            ),
            "repetition_fail_count": sum(
                1 for r in tiling_recs if any(x.startswith("macro_repetition") for x in r["fail_reasons"])
            ),
            "temporal_fail_count": sum(
                1 for r in tiling_recs if any(x.startswith("temporal_") for x in r["fail_reasons"])
            ),
            "pbr_fail_count": sum(
                1 for r in tiling_recs if any(x.startswith(("normal_", "specular_")) for x in r["fail_reasons"])
            ),
            "elapsed_sec": round(elapsed, 3),
            "thresholds": asdict(thr),
        },
        "top_worst_overall": [
            {
                "stem": r["stem"],
                "category": r["category"],
                "status": r["status"],
                "severity": r["severity"],
                "seam_h": r["seams"]["seam_ratio_h"],
                "seam_v": r["seams"]["seam_ratio_v"],
                "rep_score": r["repetition"]["repetition_score"],
                "fail_reasons": r["fail_reasons"],
                "warn_reasons": r["warn_reasons"],
            }
            for r in worst_tiling[:30]
        ],
        "top_worst_seam": [r["stem"] for r in worst_seam[:20]],
        "top_worst_repetition": [r["stem"] for r in worst_rep[:20]],
        "top_worst_normal": [r["stem"] for r in worst_normal[:20]],
        "textures": records,
    }


def generate_all_contact_sheets(
    report: Dict[str, Any],
    sheets_dir: Path,
    max_per_sheet: int = 25,
    worst_sheet_override: Optional[Path] = None,
) -> List[Path]:
    """Generate categorized & worst-offender 3x3 contact sheets."""
    sheets_dir.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []
    recs = report["textures"]
    tiling = [r for r in recs if r["check_axes"]]

    # 1. Top worst offenders overall (tiling)
    worst_all = sorted(tiling, key=lambda r: -r["severity"])[:max_per_sheet]
    w_path = worst_sheet_override or (sheets_dir / "worst_offenders_3x3.png")
    p = render_contact_sheet(worst_all, w_path, "WORST 3x3 SEAM & REPETITION OFFENDERS (ALL TILING)")
    if p:
        generated.append(p)

    # 2. Worst natural terrain + trees + liquids (for terrain overhaul)
    nat_cats = {"terrain_natural", "terrain_side", "liquid_animated", "animated_other", "tree_bark", "tree_leaves", "ore"}
    worst_nat = sorted([r for r in tiling if r["category"] in nat_cats], key=lambda r: -r["severity"])[:max_per_sheet]
    p = render_contact_sheet(worst_nat, sheets_dir / "worst_natural_terrain_3x3.png", "WORST NATURAL TERRAIN / TREES / LIQUIDS / ORES (3x3)")
    if p:
        generated.append(p)

    # 3. Worst LabPBR _n normal maps
    worst_n = sorted(
        [r for r in tiling if r["labpbr_n"].get("present")],
        key=lambda r: -max(r["labpbr_n"][f"seam_ratio_{ax.lower()}"] for ax in r["check_axes"]),
    )[:max_per_sheet]
    p = render_contact_sheet(worst_n, sheets_dir / "worst_pbr_normals_3x3.png", "WORST LabPBR 1.3 NORMAL MAPS (_n) IN 3x3", use_normal_map=True)
    if p:
        generated.append(p)

    # 4. Per-category sheets (paginated cleanly at max_per_sheet)
    cat_groups = [
        ("cat_terrain_3x3", "TERRAIN & NATURAL STONE (3x3)", {"terrain_natural", "terrain_side"}),
        ("cat_trees_3x3", "TREES BARK & LEAVES (3x3)", {"tree_bark", "tree_leaves"}),
        ("cat_liquids_anim_3x3", "LIQUIDS & ANIMATED STRIPS (3x3)", {"liquid_animated", "animated_other"}),
        ("cat_ores_3x3", "ORES & MINERALS (3x3)", {"ore"}),
        ("cat_building_3x3", "BUILDING & ARCHITECTURAL BLOCKS (3x3)", {"building"}),
    ]
    for base_name, title, cset in cat_groups:
        sub = sorted([r for r in tiling if r["category"] in cset], key=lambda r: -r["severity"])
        if not sub:
            continue
        if len(sub) <= max_per_sheet:
            p = render_contact_sheet(sub, sheets_dir / f"{base_name}.png", title)
            if p:
                generated.append(p)
        else:
            n_pages = math.ceil(len(sub) / max_per_sheet)
            for pg in range(n_pages):
                chunk = sub[pg * max_per_sheet : (pg + 1) * max_per_sheet]
                p = render_contact_sheet(chunk, sheets_dir / f"{base_name}_p{pg + 1}.png", f"{title} [Page {pg + 1}/{n_pages}]")
                if p:
                    generated.append(p)

    return generated


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def _default_mod_root() -> Path:
    return Path(__file__).resolve().parent.parent


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    mod_root = _default_mod_root()
    default_tex = mod_root / "src" / "main" / "resources" / "assets" / "latexcraft" / "textures" / "block"
    default_sheets = mod_root / "build" / "qa_3x3_sheets"

    ap = argparse.ArgumentParser(
        description="LatexCraft V3 Automated 3x3 Seamless & Anti-Repetition Texture Quality Engine",
    )
    ap.add_argument("--dir", type=Path, default=default_tex, help="Directory of block PNG textures to audit.")
    ap.add_argument("--models-dir", type=Path, default=None, help="Optional block models directory (auto-detected if sibling exists).")
    ap.add_argument("--filter", type=str, default="", help="Comma-separated glob or substring filter(s) on texture stem (e.g. '*liquid*,*vulcanized*').")
    ap.add_argument(
        "--category",
        type=str,
        default="all",
        choices=["all", "tiling", "natural", "animated", "terrain_natural", "terrain_side", "liquid_animated", "animated_other", "tree_bark", "tree_leaves", "ore", "building"],
        help="Restrict audit to a specific texture category.",
    )
    ap.add_argument("--json-report", type=Path, default=None, help="Path to write full JSON audit report.")
    ap.add_argument("--sheets-dir", type=Path, default=None, help="Directory for 3x3 contact sheet PNGs (default: build/qa_3x3_sheets for unfiltered runs).")
    ap.add_argument("--worst-sheet", type=Path, default=None, help="Explicit output path for top worst-offender 3x3 contact sheet.")
    ap.add_argument("--no-sheets", action="store_true", help="Disable contact sheet PNG generation (fast CLI mode).")
    ap.add_argument("--max-per-sheet", type=int, default=25, help="Max 3x3 tiles per contact sheet page.")
    ap.add_argument("--force-tiling", action="store_true", help="Force full H+V tiling audit on every square/animated PNG regardless of model classification.")
    ap.add_argument("--strict", action="store_true", help="Exit with code 1 if ANY audited tiling texture has status FAIL.")
    ap.add_argument("--strict-warn", action="store_true", help="With --strict, also fail on WARN textures.")
    ap.add_argument("--max-seam-ratio", type=float, default=AuditThresholds.max_seam_ratio)
    ap.add_argument("--max-rep-score", type=float, default=AuditThresholds.max_rep_natural)
    ap.add_argument("--max-temporal-ratio", type=float, default=AuditThresholds.max_temporal_ratio)
    ap.add_argument("--top", type=int, default=20, help="Number of worst offenders to print to stdout.")
    return ap.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    tex_dir = args.dir.resolve()
    if not tex_dir.is_dir():
        print(f"[ERROR] Texture directory not found: {tex_dir}", file=sys.stderr)
        return 2

    models_dir = args.models_dir
    if models_dir is None:
        # Auto-detect sibling assets/<ns>/models/block
        candidate = tex_dir.parent.parent / "models" / "block"
        if candidate.is_dir():
            models_dir = candidate

    filters = [f.strip() for f in args.filter.split(",") if f.strip()] if args.filter else []
    thr = AuditThresholds(
        max_seam_ratio=args.max_seam_ratio,
        max_rep_natural=args.max_rep_score,
        max_temporal_ratio=args.max_temporal_ratio,
    )

    report = audit_directory(
        tex_dir=tex_dir,
        models_dir=models_dir,
        filters=filters,
        category_filter=args.category,
        thresholds=thr,
        force_tiling=args.force_tiling,
    )

    is_filtered = bool(filters) or args.category != "all"
    default_sheets = _default_mod_root() / "build" / "qa_3x3_sheets"
    if args.sheets_dir is not None:
        sheets_dir = args.sheets_dir.resolve()
    elif is_filtered:
        # Never clobber master baseline sheets when another worker runs a --filter check!
        slug = "".join(ch if ch.isalnum() else "_" for ch in (args.filter or args.category)).strip("_")[:32] or "filtered"
        sheets_dir = (default_sheets / f"filtered_{slug}").resolve()
    else:
        sheets_dir = default_sheets.resolve()

    sheets_written: List[Path] = []
    if not args.no_sheets:
        sheets_written = generate_all_contact_sheets(
            report,
            sheets_dir=sheets_dir,
            max_per_sheet=max(1, args.max_per_sheet),
            worst_sheet_override=args.worst_sheet.resolve() if args.worst_sheet else None,
        )
        report["summary"]["contact_sheets"] = [str(p) for p in sheets_written]

    json_path = args.json_report
    if json_path is None and not args.no_sheets:
        json_path = sheets_dir / "seamless_audit_report.json"
    if json_path is not None:
        json_path = json_path.resolve()
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    s = report["summary"]
    st = s["counts_by_status"]
    print("=" * 84)
    print(f"LatexCraft 3x3 Seamless & Anti-Repetition Audit  ({s['elapsed_sec']:.2f}s)")
    print("=" * 84)
    print(f"Dir:      {s['tex_dir']}")
    print(f"Audited:  {s['albedo_textures_audited']} albedos ({s['total_png_files_in_dir']} total PNGs incl. _n/_s) | Tiling: {s['tiling_textures_checked']} | Animated: {s['animated_textures_checked']} | Info/Non-tiling: {s['non_tiling_info_only']}")
    print(f"Verdicts: PASS={st['PASS']}  WARN={st['WARN']}  FAIL={st['FAIL']}  INFO={st['INFO']}")
    print(f"Failures: seam={s['seam_fail_count']}  macro_repetition={s['repetition_fail_count']}  temporal_loop={s['temporal_fail_count']}  labpbr_n/s={s['pbr_fail_count']}")
    print("-" * 84)
    print("By Category:")
    for cat, cnt in sorted(s["counts_by_category"].items()):
        print(f"  {cat:18s} total={cnt['total']:3d}  PASS={cnt['PASS']:3d}  WARN={cnt['WARN']:3d}  FAIL={cnt['FAIL']:3d}  INFO={cnt['INFO']:3d}")

    worst = report["top_worst_overall"][: max(0, args.top)]
    if worst:
        print("-" * 84)
        print(f"Top {len(worst)} Worst Tiling Offenders:")
        for i, item in enumerate(worst, 1):
            reasons = ", ".join(item["fail_reasons"] or item["warn_reasons"] or ["clean"])
            print(
                f"  {i:2d}. [{item['status']:4s}] {item['stem']:34s} ({item['category']:15s}) "
                f"H={item['seam_h']:4.2f} V={item['seam_v']:4.2f} Rep={item['rep_score']:.2f} | {reasons}"
            )

    if json_path:
        print("-" * 84)
        print(f"JSON Report: {json_path}")
    if sheets_written:
        print(f"3x3 Sheets ({len(sheets_written)}):")
        for sp in sheets_written:
            print(f"  - {sp}")
    print("=" * 84)

    if args.strict:
        if st["FAIL"] > 0:
            return 1
        if args.strict_warn and st["WARN"] > 0:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
