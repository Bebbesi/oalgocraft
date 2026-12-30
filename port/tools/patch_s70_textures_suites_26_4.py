#!/usr/bin/env python3
"""Reproducible non-ARR PNG optimization & dimension-cap patcher (MC 26.4 / v1.0.72).

Covers 8 non-ARR mod/client JARs (explicitly refuses ARR `celestech*.jar`):
  - Create-Suite-26.4.jar       (post-#1356; zero .class edits)
  - TaCZ-Suite-26.4.jar         (LabPBR _n/_s paired dims preserved!)
  - IceAndFire-Suite-26.4.jar   (models/ 512x256 -> 256x128; bestiary preserved)
  - jegn-1.8.5+neoforge26.4.jar (overlays/vehicles/particles; anim strips & compass preserved)
  - ntgl-26.4-3.1.8.jar         (weapons/hand/entity/power_armor -> <=256)
  - Immersive-Vehicles-26.4-24.0.0.jar (splash/vingette; mcfont & guis preserved)
  - goety-3.2.3.jar             (Goety.png exact 5x, entities/particles; void_flame & black_book preserved)
  - oalgocraft-client-1.0.0-mc26.4.jar (title near/far/sky exact 4x lossless pixel-art reduction)

Invariants enforced:
  - Strict `--check <jar-or-dir>` (read-only, exit 0 iff every resize rule is already satisfied)
  - Idempotent `--apply <jar-or-dir>` (second run makes zero byte changes)
  - Never modifies `.class` files, JAR structure, or ARR `celestech*.jar`
  - Preserves `ZIP_STORED` for `META-INF/jarjar/*.jar` and strips `.SF/.RSA/.DSA/.EC`
  - Preserves animated strips (`.mcmeta` `"animation"` with frame size <=64) and updates
    explicit `width`/`height` only if an animated texture were ever resized
  - LabPBR 1.3 safety: paired `_n.png` (channel-split BOX, XY clamped <=1.0, B=AO, A=height)
    and `_s.png` (channel-split NEAREST to preserve metalness/F0/emission=255 sentinels)
  - Sparse-sprite alpha preservation (e.g. createbionics steam wisps survive 1024->256)
  - Pixel-verified lossless PNG re-encode (`optimize=True, compress_level=9`) for untouched PNGs >=4 KiB
  - Atomic temp-file write (never leaves a truncated JAR on error)
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import struct
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")
LOSSLESS_MIN_BYTES = 4096
LOSSLESS_MIN_SAVING = 64
ANIM_PRESERVE_FRAME_MAX = 64
SPARSE_ALPHA_LIMIT = 500


@dataclass(frozen=True)
class ResizeRule:
    pattern: re.Pattern[str]
    max_dim: int = 0            # Cap max(w, h) <= max_dim (0 if unused)
    max_width: int = 0          # Cap w <= max_width (0 if unused)
    trigger_width: int = 0      # Only trigger max_width if w > trigger_width (defaults to max_width)
    exact_scale: int = 0        # Lossless integer pixel-block divisor (verified exact!)
    mode: str = "box"           # "box" | "lanczos" | "nearest" | "nearest_exact" | "sparse_box"
    target_wh: tuple[int, int] | None = None  # Explicit exact target (w, h) if set
    skip_thin_min: int = 0      # Skip if min(w, h) <= skip_thin_min (preserves strip textures)


def _rx(expr: str) -> re.Pattern[str]:
    return re.compile(expr)


# Keyed by lowercase JAR filename prefix. Order of rules matters (first match wins).
JAR_RULES: list[tuple[str, list[ResizeRule]]] = [
    ("create-suite", [
        # Block atlas textures (copycats 512x512 mode=P slope masks)
        ResizeRule(_rx(r"^assets/copycats/textures/block/copycat_slope(?:_layer)?\.png$"),
                   max_dim=256, mode="nearest"),
        # createbionics 1024x1024 steam wisps & organ textures (mostly transparent)
        ResizeRule(_rx(r"^assets/createbionics/textures/item/entity/.+\.png$"),
                   max_dim=256, mode="sparse_box"),
        # Mod logos & resourcepack icons (only shown small in Mods menu)
        ResizeRule(_rx(r"^[^/]+\.png$"), max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^META-INF/logos/[^/]+\.png$"), max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^assets/icon\.png$"), max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^assets/[^/]+/icon\.png$"), max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^assets/[^/]+/textures/pack\.png$"), max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^resourcepacks/[^/]+/pack\.png$"), max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^assets/create_easy_structures/textures/create_easy_structures\.png$"),
                   max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^assets/create_new_age_accumulators/textures/new_create_logo_background-overlay\.png$"),
                   max_dim=256, mode="lanczos"),
        ResizeRule(_rx(r"^assets/create_pillagers_arise/textures/pill\.png$"),
                   max_dim=256, mode="lanczos"),
        # Unreferenced creatingspace reference sheets (keep entries per fix-dont-remove)
        ResizeRule(_rx(r"^assets/creatingspace/textures/references/.+\.png$"),
                   max_dim=256, mode="box"),
        # Fullscreen blurred overlays (texture.blur=true, NOT animations)
        ResizeRule(_rx(r"^assets/createnuclear/textures/misc/irradiated_vision/irradiated_vision\.png$"),
                   max_dim=960, mode="lanczos"),
        ResizeRule(_rx(r"^assets/createnuclear/textures/misc/helmet_vision/.+\.png$"),
                   max_dim=256, mode="lanczos"),
        # Environment sky & planets
        ResizeRule(_rx(r"^assets/creatingspace/textures/environment/space_sky\.png$"),
                   max_dim=576, mode="lanczos"),
        ResizeRule(_rx(r"^assets/creatingspace/textures/environment/.+\.png$"),
                   max_dim=256, mode="lanczos"),
        # Create's own title panorama (replaced by OalgoCraft parallax title screen)
        ResizeRule(_rx(r"^assets/create/textures/gui/title/background/panorama_\d+\.png$"),
                   max_dim=256, mode="lanczos"),
    ]),
    ("tacz-suite", [
        # Gun / attachment UVs (LabPBR _n/_s siblings automatically paired & safely resized)
        ResizeRule(_rx(r"^assets/tacz/custom/.+/textures/gun/uv/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/tacz/custom/.+/textures/attachment/uv/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/tacz/custom/.+/textures/gun/lod/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/lrtactical/textures/melee/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/tacz_tactical_breaching/textures/entity/.+\.png$"),
                   max_dim=256, mode="box"),
        # Oversized gun HUD silhouettes (51 baseline guns are 384x128; leave 385x128 untouched)
        ResizeRule(_rx(r"^assets/tacz/custom/.+/textures/gun/hud/.+\.png$"),
                   max_width=384, trigger_width=385, mode="lanczos"),
        # 3x1 muzzle smoke atlas (2172x724 -> 768x256 = three exact 256x256 tiles)
        ResizeRule(_rx(r"^assets/tacz_tactical_breaching/textures/effect/muzzle_smoke_atlas\.png$"),
                   target_wh=(768, 256), mode="box"),
        # Root logos
        ResizeRule(_rx(r"^[^/]+\.png$"), max_dim=256, mode="lanczos"),
    ]),
    ("iceandfire-suite", [
        # Dragon/serpent/amphithere/hydra entity textures (347x 512x256 -> 256x128)
        ResizeRule(_rx(r"^assets/iceandfire/textures/models/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/iceandfire/textures/logo\.png$"),
                   max_dim=256, mode="lanczos"),
    ]),
    ("jegn", [
        ResizeRule(_rx(r"^assets/jeg/textures/overlay/vehicle/land/tv_frame\.png$"),
                   max_dim=960, mode="lanczos"),
        ResizeRule(_rx(r"^assets/jeg/textures/overlay/vehicle/helicopter/heli_line\.png$"),
                   max_dim=1024, mode="box"),
        # Preserve horizontal compass strip (1024x32)
        ResizeRule(_rx(r"^assets/jeg/textures/overlay/.+\.png$"),
                   max_dim=512, mode="box", skip_thin_min=64),
        ResizeRule(_rx(r"^assets/jeg/textures/entity/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/jeg/textures/particle/.+\.png$"),
                   max_dim=256, mode="box"),
    ]),
    ("ntgl", [
        ResizeRule(_rx(r"^assets/ntgl/textures/weapons/.+\.png$"),
                   max_dim=256, mode="box"),
        ResizeRule(_rx(r"^assets/ntgl/textures/(?:hand|entity|power_armor)/.+" r"\.png$"),
                   max_dim=256, mode="box"),
    ]),
    ("immersive-vehicles", [
        ResizeRule(_rx(r"^assets/mts/textures/splash/splashscreen\.png$"),
                   max_dim=850, mode="lanczos"),
        ResizeRule(_rx(r"^vingette\.png$"),
                   max_dim=256, mode="lanczos"),
    ]),
    ("goety", [
        # Exact 5x pixel-art logo (1250x450 -> 250x90, 100% lossless!)
        ResizeRule(_rx(r"^Goety\.png$"),
                   max_dim=256, exact_scale=5, mode="nearest_exact"),
        ResizeRule(_rx(r"^assets/goety/textures/particle/.+\.png$"),
                   max_dim=256, mode="box"),
        # Skip thin horizontal/vertical projectile strips (min dim <= 64)
        ResizeRule(_rx(r"^assets/goety/textures/entity/.+\.png$"),
                   max_dim=256, mode="box", skip_thin_min=64),
    ]),
    ("oalgocraft-client", [
        # Exact 4x pixel-art parallax layers (100% lossless roundtrip; normalized UVs unchanged!)
        ResizeRule(_rx(r"^assets/oalgocraft_client/textures/gui/title/near\.png$"),
                   max_dim=960, exact_scale=4, mode="nearest_exact"),
        ResizeRule(_rx(r"^assets/oalgocraft_client/textures/gui/title/far\.png$"),
                   max_dim=720, exact_scale=4, mode="nearest_exact"),
        ResizeRule(_rx(r"^assets/oalgocraft_client/textures/gui/title/sky\.png$"),
                   max_dim=480, exact_scale=4, mode="nearest_exact"),
    ]),
]


def match_jar_rules(jar_path: Path) -> tuple[str, list[ResizeRule]] | None:
    low = jar_path.name.lower()
    if "celestech" in low:
        return None
    for prefix, rules in JAR_RULES:
        if low.startswith(prefix) and low.endswith(".jar"):
            return prefix, rules
    return None


def parse_png_ihdr(data: bytes) -> tuple[int, int] | None:
    if len(data) < 29 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def parse_anim_frame_size(mcmeta_bytes: bytes | None, w: int, h: int) -> tuple[int, int] | None:
    """Return (frame_w, frame_h) if .mcmeta defines an animation, else None."""
    if not mcmeta_bytes:
        return None
    try:
        obj = json.loads(mcmeta_bytes.decode("utf-8-sig", errors="replace"))
    except (ValueError, TypeError):
        return None
    anim = obj.get("animation") if isinstance(obj, dict) else None
    if not isinstance(anim, dict):
        return None
    default_sq = min(w, h)
    fw = int(anim.get("width", default_sq)) if isinstance(anim.get("width"), (int, float)) else default_sq
    fh = int(anim.get("height", default_sq)) if isinstance(anim.get("height"), (int, float)) else default_sq
    return max(1, fw), max(1, fh)


def compute_target_wh(w: int, h: int, rule: ResizeRule) -> tuple[int, int] | None:
    if rule.skip_thin_min and min(w, h) <= rule.skip_thin_min:
        return None
    if rule.target_wh is not None:
        tw, th = rule.target_wh
        if w > tw or h > th:
            return tw, th
        return None
    if rule.exact_scale > 1:
        f = rule.exact_scale
        if rule.max_dim and max(w, h) <= rule.max_dim:
            return None
        if w % f == 0 and h % f == 0:
            return max(1, w // f), max(1, h // f)
    if rule.max_width > 0:
        trig = rule.trigger_width or rule.max_width
        if w > trig:
            scale = rule.max_width / w
            return rule.max_width, max(1, int(round(h * scale)))
        return None
    if rule.max_dim > 0 and max(w, h) > rule.max_dim:
        scale = rule.max_dim / max(w, h)
        tw = max(1, int(round(w * scale)))
        th = max(1, int(round(h * scale)))
        return tw, th
    return None


def _is_labpbr_suffix(fn: str) -> str | None:
    low = fn.lower()
    if low.endswith("_n.png"):
        return "labpbr_n"
    if low.endswith("_s.png"):
        return "labpbr_s"
    return None


def _base_for_labpbr(fn: str) -> str:
    return fn[:-6] + ".png"


def _premul_resize(im: Image.Image, target: tuple[int, int], resample: Image.Resampling,
                   sparse_preserve: bool = False) -> Image.Image:
    """Premultiplied-alpha resize preventing dark halos on UV island borders."""
    tw, th = target
    rgba_orig = np.array(im.convert("RGBA"), dtype=np.uint8)
    alpha_orig = rgba_orig[:, :, 3]
    nz_orig = int(np.count_nonzero(alpha_orig))

    if nz_orig == 0:
        # Completely transparent texture — preserve clean zero RGBA image
        return Image.fromarray(np.zeros((th, tw, 4), dtype=np.uint8), mode="RGBA")

    f = rgba_orig.astype(np.float32)
    a = f[:, :, 3:4] / 255.0
    rgb_pm = f[:, :, :3] * a

    # Resize each premultiplied plane and alpha individually in float32 mode 'F'
    # so Pillow never applies inconsistent internal quantization or double-premul.
    out_ch = []
    for c in range(3):
        ch_im = Image.fromarray(rgb_pm[:, :, c], mode="F").resize((tw, th), resample)
        out_ch.append(np.array(ch_im, dtype=np.float32))
    a_im = Image.fromarray(f[:, :, 3], mode="F").resize((tw, th), resample)
    out_a = np.clip(np.array(a_im, dtype=np.float32), 0.0, 255.0)

    out = np.zeros((th, tw, 4), dtype=np.uint8)
    mask = out_a > 0.5
    if np.any(mask):
        safe_a = np.where(mask, out_a / 255.0, 1.0)
        for c in range(3):
            unpm = np.where(mask, out_ch[c] / safe_a, 0.0)
            out[:, :, c] = np.clip(np.rint(unpm), 0, 255).astype(np.uint8)
        out[:, :, 3] = np.clip(np.rint(out_a), 0, 255).astype(np.uint8)

    # Sparse-sprite rescue (e.g. createbionics 4-pixel steam wisps on 1024x1024 canvas):
    # if averaging erased or severely dimmed tiny dots, keep max-alpha sample per cell.
    if sparse_preserve and nz_orig <= SPARSE_ALPHA_LIMIT and int(np.count_nonzero(out[:, :, 3] >= 32)) == 0:
        oh, ow = alpha_orig.shape
        rescued = np.zeros((th, tw, 4), dtype=np.uint8)
        ys, xs = np.where(alpha_orig > 0)
        for y, x in zip(ys.tolist(), xs.tolist()):
            ty = min(th - 1, int(y * th / oh))
            tx = min(tw - 1, int(x * tw / ow))
            if alpha_orig[y, x] >= rescued[ty, tx, 3]:
                rescued[ty, tx] = rgba_orig[y, x]
        return Image.fromarray(rescued, mode="RGBA")

    return Image.fromarray(out, mode="RGBA")


def _resize_labpbr_normal(im: Image.Image, target: tuple[int, int]) -> Image.Image:
    """LabPBR 1.3 normal map resize: R=X, G=Y (clamped to unit disk), B=AO, A=height."""
    tw, th = target
    has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in im.info)
    arr = np.array(im.convert("RGBA" if has_alpha else "RGB"), dtype=np.float32)
    ch_out = []
    for c in range(arr.shape[2]):
        ch_im = Image.fromarray(arr[:, :, c], mode="F").resize((tw, th), Image.Resampling.BOX)
        ch_out.append(np.array(ch_im, dtype=np.float32))
    out = np.stack(ch_out, axis=2)

    # Clamp tangent-space (nx, ny) only if length > 1.0 (never inflate flat normals!)
    nx = out[:, :, 0] / 127.5 - 1.0
    ny = out[:, :, 1] / 127.5 - 1.0
    mag = np.sqrt(nx * nx + ny * ny)
    over = mag > 1.0
    if np.any(over):
        safe_mag = np.where(over, mag, 1.0)
        nx = np.where(over, nx / safe_mag, nx)
        ny = np.where(over, ny / safe_mag, ny)
        out[:, :, 0] = (nx + 1.0) * 127.5
        out[:, :, 1] = (ny + 1.0) * 127.5

    u8 = np.clip(np.rint(out), 0, 255).astype(np.uint8)
    return Image.fromarray(u8, mode="RGBA" if has_alpha else "RGB")


def _resize_labpbr_spec(im: Image.Image, target: tuple[int, int]) -> Image.Image:
    """LabPBR 1.3 specular map resize: per-channel NEAREST preserves F0/metal/emission=255."""
    has_alpha = im.mode in ("RGBA", "LA") or ("transparency" in im.info)
    conv = im.convert("RGBA" if has_alpha else "RGB")
    bands = [b.resize(target, Image.Resampling.NEAREST) for b in conv.split()]
    return Image.merge(conv.mode, bands)


def _save_png(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    save_kwargs: dict[str, Any] = {"format": "PNG", "optimize": True, "compress_level": 9}
    if im.mode == "P" and "transparency" in im.info:
        save_kwargs["transparency"] = im.info["transparency"]
    im.save(buf, **save_kwargs)
    return buf.getvalue()


def _resize_image_bytes(raw: bytes, target: tuple[int, int], mode: str, exact_scale: int = 0) -> bytes:
    im = Image.open(io.BytesIO(raw))
    im.load()
    w, h = im.size
    tw, th = target

    if mode == "nearest_exact":
        out = im.resize((tw, th), Image.Resampling.NEAREST)
        if exact_scale > 1:
            back = out.resize((w, h), Image.Resampling.NEAREST)
            if not np.array_equal(np.array(im.convert("RGBA")), np.array(back.convert("RGBA"))):
                raise RuntimeError(
                    f"Exact pixel-art roundtrip FAILED for {w}x{h} / {exact_scale} -> {tw}x{th}"
                )
        # Preserve palette transparency metadata if mode P
        if im.mode == "P" and "transparency" in im.info:
            out.info["transparency"] = im.info["transparency"]
        return _save_png(out)

    if mode == "labpbr_n":
        return _save_png(_resize_labpbr_normal(im, target))

    if mode == "labpbr_s":
        return _save_png(_resize_labpbr_spec(im, target))

    if mode == "nearest":
        out = im.resize((tw, th), Image.Resampling.NEAREST)
        if im.mode == "P" and "transparency" in im.info:
            out.info["transparency"] = im.info["transparency"]
        return _save_png(out)

    resample = Image.Resampling.LANCZOS if mode == "lanczos" else Image.Resampling.BOX
    sparse = mode == "sparse_box"

    has_alpha = im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)
    if has_alpha:
        out = _premul_resize(im, target, resample, sparse_preserve=sparse)
    elif im.mode == "L":
        out = im.resize((tw, th), resample)
    else:
        out = im.convert("RGB").resize((tw, th), resample)
    return _save_png(out)


def _try_lossless_reencode(fn: str, raw: bytes) -> tuple[str, bytes | None]:
    if len(raw) < LOSSLESS_MIN_BYTES:
        return fn, None
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        if getattr(im, "is_animated", False):
            return fn, None
        orig_rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
        candidate = _save_png(im)
        if len(candidate) + LOSSLESS_MIN_SAVING >= len(raw):
            return fn, None
        im_check = Image.open(io.BytesIO(candidate))
        im_check.load()
        if not np.array_equal(orig_rgba, np.array(im_check.convert("RGBA"), dtype=np.uint8)):
            return fn, None
        return fn, candidate
    except Exception:
        return fn, None


def _update_mcmeta_dims(raw_mcmeta: bytes, old_w: int, old_h: int, new_w: int, new_h: int) -> bytes:
    try:
        obj = json.loads(raw_mcmeta.decode("utf-8-sig"))
    except Exception:
        return raw_mcmeta
    anim = obj.get("animation") if isinstance(obj, dict) else None
    if not isinstance(anim, dict):
        return raw_mcmeta
    changed = False
    if isinstance(anim.get("width"), int):
        anim["width"] = max(1, int(round(anim["width"] * (new_w / old_w))))
        changed = True
    if isinstance(anim.get("height"), int):
        anim["height"] = max(1, int(round(anim["height"] * (new_h / old_h))))
        changed = True
    if not changed:
        return raw_mcmeta
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def build_plan(zf: zipfile.ZipFile, rules: list[ResizeRule]) -> tuple[
    dict[str, tuple[int, int, int, int, str, int]],
    dict[str, tuple[int, int]],
    list[dict[str, Any]],
    int,
]:
    """Return (resize_plan, png_dims, skipped_labpbr_mismatches, total_png_count)."""
    names = set(zf.namelist())
    png_dims: dict[str, tuple[int, int]] = {}
    for info in zf.infolist():
        fn = info.filename
        if not fn.lower().endswith(".png"):
            continue
        with zf.open(info, "r") as fh:
            hdr = fh.read(32)
        wh = parse_png_ihdr(hdr)
        if wh:
            png_dims[fn] = wh

    # map fn -> (old_w, old_h, new_w, new_h, mode, exact_scale)
    resize_plan: dict[str, tuple[int, int, int, int, str, int]] = {}
    skipped_mismatches: list[dict[str, Any]] = []

    def match_rule(fn: str) -> ResizeRule | None:
        for r in rules:
            if r.pattern.match(fn):
                return r
        return None

    # Pass 1: base textures (not ending in _n.png / _s.png)
    for fn in sorted(png_dims):
        if _is_labpbr_suffix(fn) is not None:
            continue
        rule = match_rule(fn)
        if rule is None:
            continue
        w, h = png_dims[fn]
        mc_path = fn + ".mcmeta"
        if mc_path in names:
            fsize = parse_anim_frame_size(zf.read(mc_path), w, h)
            if fsize is not None and max(fsize) <= ANIM_PRESERVE_FRAME_MAX:
                continue
        target = compute_target_wh(w, h, rule)
        if target is None:
            continue
        tw, th = target
        resize_plan[fn] = (w, h, tw, th, rule.mode, rule.exact_scale)

        # Propagate identical target dims to matched LabPBR _n / _s siblings
        stem = fn[:-4]
        for sfx, pbr_mode in (("_n.png", "labpbr_n"), ("_s.png", "labpbr_s")):
            sib = stem + sfx
            if sib in png_dims:
                sw, sh = png_dims[sib]
                if (sw, sh) == (w, h):
                    resize_plan[sib] = (sw, sh, tw, th, pbr_mode, 0)
                else:
                    skipped_mismatches.append({
                        "base": fn, "base_wh": [w, h],
                        "sibling": sib, "sibling_wh": [sw, sh],
                        "reason": "preexisting_dim_mismatch",
                    })

    # Pass 2: orphan _n.png / _s.png not already planned
    for fn in sorted(png_dims):
        pbr_mode = _is_labpbr_suffix(fn)
        if pbr_mode is None or fn in resize_plan:
            continue
        base = _base_for_labpbr(fn)
        if base in png_dims and png_dims[base] != png_dims[fn]:
            # Pre-existing mismatch whose base wasn't resized — leave untouched
            skipped_mismatches.append({
                "base": base, "base_wh": list(png_dims[base]),
                "sibling": fn, "sibling_wh": list(png_dims[fn]),
                "reason": "preexisting_dim_mismatch_untouched",
            })
            continue
        rule = match_rule(fn)
        if rule is None:
            continue
        w, h = png_dims[fn]
        mc_path = fn + ".mcmeta"
        if mc_path in names:
            fsize = parse_anim_frame_size(zf.read(mc_path), w, h)
            if fsize is not None and max(fsize) <= ANIM_PRESERVE_FRAME_MAX:
                continue
        target = compute_target_wh(w, h, rule)
        if target is None:
            continue
        tw, th = target
        resize_plan[fn] = (w, h, tw, th, pbr_mode, 0)

    return resize_plan, png_dims, skipped_mismatches, len(png_dims)


def check_jar(jar_path: Path) -> tuple[bool, int, list[str]]:
    spec = match_jar_rules(jar_path)
    if spec is None:
        return True, 0, []
    _prefix, rules = spec
    with zipfile.ZipFile(jar_path, "r") as zf:
        plan, _dims, _skips, _cnt = build_plan(zf, rules)
    sample = [f"{fn} ({ow}x{oh}->{tw}x{th})" for fn, (ow, oh, tw, th, _m, _e) in list(plan.items())[:5]]
    return len(plan) == 0, len(plan), sample


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def apply_jar(jar_path: Path, workers: int = 8) -> dict[str, Any]:
    spec = match_jar_rules(jar_path)
    if spec is None:
        raise ValueError(f"Unsupported or excluded JAR: {jar_path.name}")
    prefix, rules = spec

    size_before = jar_path.stat().st_size
    sha_before = _sha256_file(jar_path)

    with zipfile.ZipFile(jar_path, "r") as zin:
        plan, png_dims, skipped_mismatches, total_pngs = build_plan(zin, rules)
        infos = zin.infolist()
        name_set = set(zin.namelist())
        rgba_before = sum(w * h * 4 for w, h in png_dims.values())
        disk_png_before = sum(i.file_size for i in infos if i.filename in png_dims)

        # Detect any stale signatures to strip
        has_sigs = any(
            i.filename.lower().startswith("meta-inf/") and i.filename.lower().endswith(SIG_SUFFIXES)
            for i in infos
        )

        # Read PNGs for resize
        resized_bytes: dict[str, bytes] = {}
        mcmeta_updates: dict[str, bytes] = {}
        resize_details: list[dict[str, Any]] = []

        # Read raw bytes sequentially (ZipFile isn't thread-safe), transform in parallel!
        raw_to_resize = {fn: zin.read(fn) for fn in plan}
        if raw_to_resize:
            with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                futs = [
                    (fn, pool.submit(_resize_image_bytes, raw_to_resize[fn],
                                     (plan[fn][2], plan[fn][3]), plan[fn][4], plan[fn][5]))
                    for fn in sorted(plan)
                ]
                for fn, fut in futs:
                    new_data = fut.result()
                    ow, oh, tw, th, mode, _ex = plan[fn]
                    resized_bytes[fn] = new_data
                    resize_details.append({
                        "file": fn, "from": [ow, oh], "to": [tw, th], "mode": mode,
                        "disk_before": len(raw_to_resize[fn]), "disk_after": len(new_data),
                        "rgba_saved_bytes": (ow * oh - tw * th) * 4,
                    })
                    mc_path = fn + ".mcmeta"
                    if mc_path in name_set:
                        old_mc = zin.read(mc_path)
                        new_mc = _update_mcmeta_dims(old_mc, ow, oh, tw, th)
                        if new_mc != old_mc:
                            mcmeta_updates[mc_path] = new_mc

        # Lossless PNG re-encode for non-resized PNGs >= LOSSLESS_MIN_BYTES
        raw_for_lossless = {
            i.filename: zin.read(i.filename)
            for i in infos
            if i.filename in png_dims and i.filename not in plan and i.file_size >= LOSSLESS_MIN_BYTES
        }
        lossless_bytes: dict[str, bytes] = {}
        lossless_saved_bytes = 0
        if raw_for_lossless:
            with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                for fn, cand in pool.map(lambda kv: _try_lossless_reencode(kv[0], kv[1]),
                                         sorted(raw_for_lossless.items())):
                    if cand is not None:
                        lossless_bytes[fn] = cand
                        lossless_saved_bytes += len(raw_for_lossless[fn]) - len(cand)

        if not resized_bytes and not lossless_bytes and not mcmeta_updates and not has_sigs:
            return {
                "jar": jar_path.name,
                "rule_group": prefix,
                "changed": False,
                "size_before": size_before,
                "size_after": size_before,
                "sha256_before": sha_before,
                "sha256_after": sha_before,
                "png_count": total_pngs,
                "resized_count": 0,
                "lossless_reencoded_count": 0,
                "lossless_disk_saved_bytes": 0,
                "rgba_before_mib": round(rgba_before / 1048576, 2),
                "rgba_after_mib": round(rgba_before / 1048576, 2),
                "rgba_saved_mib": 0.0,
                "disk_png_before_mib": round(disk_png_before / 1048576, 2),
                "disk_png_after_mib": round(disk_png_before / 1048576, 2),
                "mcmeta_updated": 0,
                "skipped_labpbr_mismatches": skipped_mismatches,
            }

        tmp_jar = jar_path.with_suffix(".jar.s70_tmp")
        rgba_after = rgba_before
        disk_png_after = disk_png_before
        for fn, (ow, oh, tw, th, _m, _e) in plan.items():
            rgba_after -= (ow * oh - tw * th) * 4
            disk_png_after -= len(raw_to_resize[fn]) - len(resized_bytes[fn])
        disk_png_after -= lossless_saved_bytes

        try:
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in infos:
                    fn = info.filename
                    fn_low = fn.lower()
                    if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                        continue
                    if fn in resized_bytes:
                        data = resized_bytes[fn]
                    elif fn in lossless_bytes:
                        data = lossless_bytes[fn]
                    elif fn in mcmeta_updates:
                        data = mcmeta_updates[fn]
                    else:
                        data = zin.read(info)

                    # HARD INVARIANT: preserve ZIP_STORED for META-INF/jarjar/*.jar
                    compress = (
                        zipfile.ZIP_STORED
                        if (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                        else info.compress_type
                    )
                    out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    out_info.compress_type = compress
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.flag_bits = info.flag_bits & ~0x08  # no data descriptor mismatch
                    zout.writestr(out_info, data)
            shutil.move(str(tmp_jar), str(jar_path))
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()

    size_after = jar_path.stat().st_size
    sha_after = _sha256_file(jar_path)
    return {
        "jar": jar_path.name,
        "rule_group": prefix,
        "changed": True,
        "size_before": size_before,
        "size_after": size_after,
        "sha256_before": sha_before,
        "sha256_after": sha_after,
        "png_count": total_pngs,
        "resized_count": len(resized_bytes),
        "lossless_reencoded_count": len(lossless_bytes),
        "lossless_disk_saved_bytes": lossless_saved_bytes,
        "rgba_before_mib": round(rgba_before / 1048576, 2),
        "rgba_after_mib": round(rgba_after / 1048576, 2),
        "rgba_saved_mib": round((rgba_before - rgba_after) / 1048576, 2),
        "disk_png_before_mib": round(disk_png_before / 1048576, 2),
        "disk_png_after_mib": round(disk_png_after / 1048576, 2),
        "mcmeta_updated": len(mcmeta_updates),
        "skipped_labpbr_mismatches": skipped_mismatches,
        "resized_top": sorted(resize_details, key=lambda x: x["rgba_saved_bytes"], reverse=True)[:15],
    }


def collect_target_jars(target: Path) -> list[Path]:
    if target.is_file():
        if "celestech" in target.name.lower():
            print(f"REFUSED: ARR JAR excluded by policy: {target.name}", file=sys.stderr)
            sys.exit(2)
        if match_jar_rules(target) is None:
            print(f"ERROR: JAR not covered by patch_s70_textures_suites_26_4.py: {target.name}", file=sys.stderr)
            sys.exit(2)
        return [target]
    if target.is_dir():
        found = [p for p in sorted(target.glob("*.jar")) if match_jar_rules(p) is not None]
        return found
    print(f"ERROR: path not found: {target}", file=sys.stderr)
    sys.exit(2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reproducible non-ARR PNG optimization & dimension-cap patcher (8 suites/JARs)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR",
                      help="Read-only check: exit 0 iff all resize rules are satisfied")
    mode.add_argument("--apply", metavar="JAR_OR_DIR",
                      help="Idempotently optimize/cap matching JAR(s) in place")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4),
                        help="Worker threads for PNG resize/re-encode (default: min(8, cpus))")
    parser.add_argument("--report", metavar="JSON_PATH",
                        help="Optional path to write per-JAR before/after JSON report")
    args = parser.parse_args()

    if args.check:
        jars = collect_target_jars(Path(args.check))
        if not jars:
            print(f"CHECK {args.check}: NO_MATCHING_JARS", file=sys.stderr)
            return 2
        all_ok = True
        for jar in jars:
            ok, pending, sample = check_jar(jar)
            status = "APPLIED" if ok else f"MISSING({pending} pending)"
            print(f"CHECK {jar.name}: {status}" + (f" e.g. {sample}" if sample else ""))
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    jars = collect_target_jars(Path(args.apply))
    if not jars:
        print(f"APPLY {args.apply}: NO_MATCHING_JARS", file=sys.stderr)
        return 2

    reports = []
    tot_before = tot_after = tot_disk_b = tot_disk_a = tot_resized = tot_lossless = 0
    for jar in jars:
        rep = apply_jar(jar, workers=args.workers)
        reports.append(rep)
        tot_before += rep["rgba_before_mib"]
        tot_after += rep["rgba_after_mib"]
        tot_disk_b += rep["size_before"]
        tot_disk_a += rep["size_after"]
        tot_resized += rep["resized_count"]
        tot_lossless += rep["lossless_reencoded_count"]
        tag = "PATCHED" if rep["changed"] else "ALREADY_APPLIED"
        print(
            f"APPLY {jar.name}: {tag} | resized={rep['resized_count']} | "
            f"lossless={rep['lossless_reencoded_count']} | "
            f"RGBA {rep['rgba_before_mib']:.2f}->{rep['rgba_after_mib']:.2f} MiB "
            f"(-{rep['rgba_saved_mib']:.2f}) | "
            f"JAR {rep['size_before']/1048576:.2f}->{rep['size_after']/1048576:.2f} MiB"
        )
        if rep["skipped_labpbr_mismatches"]:
            print(f"  WARN: {len(rep['skipped_labpbr_mismatches'])} pre-existing LabPBR mismatches preserved")

    summary = {
        "jars_processed": len(reports),
        "total_resized": tot_resized,
        "total_lossless_reencoded": tot_lossless,
        "total_rgba_before_mib": round(tot_before, 2),
        "total_rgba_after_mib": round(tot_after, 2),
        "total_rgba_saved_mib": round(tot_before - tot_after, 2),
        "total_jar_before_mib": round(tot_disk_b / 1048576, 2),
        "total_jar_after_mib": round(tot_disk_a / 1048576, 2),
        "total_jar_saved_mib": round((tot_disk_b - tot_disk_a) / 1048576, 2),
        "jars": reports,
    }
    print(
        f"\nTOTAL: {len(reports)} JARs | resized={tot_resized} | lossless={tot_lossless} | "
        f"RGBA {summary['total_rgba_before_mib']:.2f}->{summary['total_rgba_after_mib']:.2f} MiB "
        f"(-{summary['total_rgba_saved_mib']:.2f} MiB) | "
        f"JAR {summary['total_jar_before_mib']:.2f}->{summary['total_jar_after_mib']:.2f} MiB "
        f"(-{summary['total_jar_saved_mib']:.2f} MiB)"
    )
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
