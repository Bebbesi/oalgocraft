#!/usr/bin/env python3
"""Reproducible --check/--apply non-ARR PNG optimization & cap patcher (s70-vram-3).

Covers ONLY non-ARR standalone & AE2 JARs:
  - macabre-26.4.jar
  - pointblank-neoforge-26.4-2.2.0.jar
  - latexcraft-1.0.0.jar (post-#1355; LabPBR 1.3 triplet-matched!)
  - xenoflux-1.0.0.jar
  - AE2-Suite-26.4.jar (incl. exact 96x pixel-art collapse on 9x aipatternforge 1536->16)

HARD SAFETY INVARIANTS:
  - NEVER touches ARR celestech-26.4.jar (explicitly refused!)
  - Preserves LabPBR 1.3 channel semantics on latexcraft *_n.png (R=X, G=Y, B=AO, A=height
    linear BOX) and *_s.png (R=smoothness linear BOX; G=F0/metalness >=230, B=porosity/SSS,
    A=emissive 255=off via NEAREST so metal IDs & non-emissive masks never bleed!)
  - Enforces LabPBR triplet dimension parity (base == _n == _s) on latexcraft
  - Uses premultiplied-alpha BOX/Lanczos resizing so transparent RGB never bleeds halos
  - Resizes grid/flipbook sprite sheets per-cell (moon 4x2, muzzle/explosion 4x4, flashes 9x1)
  - Strictly preserves animated .png.mcmeta strips and GUI UV sprite sheets
  - Strips .SF/.RSA/.DSA/.EC signatures, preserves ZIP_STORED on META-INF/jarjar/*.jar
  - Deterministic lossless PNG re-encode (optimize=True, compress_level=9, no volatile chunks)
  - Strict --check (read-only, exits 0 iff already patched) and idempotent --apply
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")
LOSSLESS_MIN_BYTES = 32 * 1024  # Only attempt lossless re-encode on untouched PNGs >= 32 KiB
DEFAULT_JARS = (
    "macabre-26.4.jar",
    "pointblank-neoforge-26.4-2.2.0.jar",
    "latexcraft-1.0.0.jar",
    "xenoflux-1.0.0.jar",
    "AE2-Suite-26.4.jar",
)

# Exact per-JAR texture rules.
# Mode values:
#   "exact"       -> resize to (w, h)
#   "grid"        -> resize each cell in (cols, rows) to target total (w, h)
#   "cap_max"     -> shrink preserving aspect ratio so max(w, h) <= cap
#   "auto_exact"  -> collapse exact integer kxk nearest-neighbor upscale losslessly (fallback cap)
#   "labpbr_n"    -> LabPBR 1.3 normal/AO/height independent linear float BOX to max(w, h) <= cap
#   "labpbr_s"    -> LabPBR 1.3 specular: R BOX, G/B/A NEAREST (preserves >=230 metal IDs & A=255!)
# Resample values: "box" or "lanczos" (always premultiplied alpha for standard color textures).
@dataclass(frozen=True)
class TextureRule:
    mode: str
    width: int = 0
    height: int = 0
    cap: int = 0
    cols: int = 1
    rows: int = 1
    resample: str = "lanczos"


EXACT_RULES: dict[str, dict[str, TextureRule]] = {
    "macabre-26.4.jar": {
        "assets/macabre/textures/moon_phasesmacabre.png": TextureRule(
            mode="grid", width=1024, height=512, cols=4, rows=2, resample="lanczos"
        ),
        "assets/macabre/textures/skybox.png": TextureRule(
            mode="exact", width=960, height=640, resample="lanczos"
        ),
        "assets/macabre/textures/sunmacabre.png": TextureRule(
            mode="exact", width=512, height=512, resample="lanczos"
        ),
        "assets/macabre/textures/block/sunmacabre.png": TextureRule(
            mode="exact", width=512, height=512, resample="lanczos"
        ),
        "assets/macabre/textures/screens/skybox.png": TextureRule(
            mode="exact", width=960, height=640, resample="lanczos"
        ),
        "assets/macabre/textures/entities/marrow.png": TextureRule(
            mode="exact", width=512, height=512, resample="box"
        ),
    },
    "pointblank-neoforge-26.4-2.2.0.jar": {
        "assets/pointblank/textures/gui/augscope.png": TextureRule(
            mode="exact", width=1024, height=1024, resample="box"
        ),
        "assets/pointblank/textures/gui/acogscope.png": TextureRule(
            mode="exact", width=1024, height=1024, resample="box"
        ),
        "assets/pointblank/textures/gui/l96scope.png": TextureRule(
            mode="exact", width=1024, height=1024, resample="box"
        ),
        "assets/pointblank/textures/gui/starscope.png": TextureRule(
            mode="exact", width=1024, height=1024, resample="box"
        ),
        "assets/pointblank/textures/gui/scope.png": TextureRule(
            mode="exact", width=1024, height=1024, resample="box"
        ),
        "assets/pointblank/textures/gui/javelinscope.png": TextureRule(
            mode="exact", width=1024, height=1024, resample="box"
        ),
        "assets/pointblank/textures/gui/glow_outline.png": TextureRule(
            mode="exact", width=512, height=512, resample="box"
        ),
        "pointblank.png": TextureRule(
            mode="exact", width=256, height=256, resample="lanczos"
        ),
        "assets/pointblank/textures/effect/launcher_muzzle.png": TextureRule(
            mode="grid", width=512, height=512, cols=4, rows=4, resample="box"
        ),
        "assets/pointblank/textures/effect/explosion_new.png": TextureRule(
            mode="grid", width=512, height=512, cols=4, rows=4, resample="box"
        ),
        "assets/pointblank/textures/effect/laser_muzzle.png": TextureRule(
            mode="grid", width=512, height=512, cols=4, rows=4, resample="box"
        ),
        "assets/pointblank/textures/effect/flashes.png": TextureRule(
            mode="grid", width=1152, height=128, cols=9, rows=1, resample="lanczos"
        ),
        "assets/pointblank/textures/effect/flashesred.png": TextureRule(
            mode="grid", width=1152, height=128, cols=9, rows=1, resample="lanczos"
        ),
    },
    "latexcraft-1.0.0.jar": {},
    "xenoflux-1.0.0.jar": {},
    "AE2-Suite-26.4.jar": {
        "assets/ae2_draconic_fusion_autocrafter/icon.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "resourcepacks/dark_ae_ui/pack.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "ae2lt.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "logo.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "assets/logo.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "assets/rechiseledae/icon.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "thanks_doc.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
        "logo_appmek.png": TextureRule(
            mode="cap_max", cap=256, resample="lanczos"
        ),
    },
}


def rule_for_entry(jar_name: str, entry: str, all_names: set[str]) -> TextureRule | None:
    if not entry.lower().endswith(".png"):
        return None
    exact = EXACT_RULES.get(jar_name, {}).get(entry)
    if exact is not None:
        return exact
    # Never resize animated sprites (paired .png.mcmeta) via dynamic rules.
    has_mcmeta = (entry + ".mcmeta") in all_names
    if has_mcmeta:
        return None

    if jar_name == "pointblank-neoforge-26.4-2.2.0.jar":
        if entry.startswith("assets/pointblank/textures/item/"):
            return TextureRule(mode="cap_max", cap=256, resample="lanczos")

    elif jar_name == "latexcraft-1.0.0.jar":
        if entry.startswith("assets/latexcraft/textures/fbx/"):
            if entry.endswith("_n.png"):
                return TextureRule(mode="labpbr_n", cap=512, resample="box")
            if entry.endswith("_s.png"):
                return TextureRule(mode="labpbr_s", cap=512, resample="box")
            if entry.endswith("_base.png"):
                return TextureRule(mode="cap_max", cap=512, resample="box")

    elif jar_name == "xenoflux-1.0.0.jar":
        if entry.startswith("assets/xenoflux/textures/entity/"):
            return TextureRule(mode="cap_max", cap=256, resample="box")
        if entry.startswith("assets/xenoflux/textures/block/"):
            return TextureRule(mode="cap_max", cap=128, resample="box")
        if entry.startswith("assets/xenoflux/textures/item/"):
            return TextureRule(mode="cap_max", cap=128, resample="box")

    elif jar_name == "AE2-Suite-26.4.jar":
        if entry.startswith("assets/aipatternforge/textures/block/"):
            return TextureRule(mode="auto_exact", cap=128, resample="box")
        if "/ae2guide/" in entry and entry.startswith("assets/"):
            return TextureRule(mode="cap_max", cap=1024, resample="lanczos")

    return None


def png_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def target_dims(w: int, h: int, rule: TextureRule) -> tuple[int, int]:
    if rule.mode in ("exact", "grid"):
        return (rule.width, rule.height)
    if rule.mode in ("cap_max", "labpbr_n", "labpbr_s"):
        if max(w, h) <= rule.cap:
            return (w, h)
        scale = rule.cap / float(max(w, h))
        return (max(1, round(w * scale)), max(1, round(h * scale)))
    if rule.mode == "auto_exact":
        return (w, h)  # Resolved from pixel content during apply; check asserts <= cap
    raise ValueError(f"Unknown mode: {rule.mode}")


def _pil_resample(name: str) -> Image.Resampling:
    if name == "box":
        return Image.Resampling.BOX
    if name == "lanczos":
        return Image.Resampling.LANCZOS
    raise ValueError(f"Unknown resample filter: {name}")


def premult_resize(im_rgba: Image.Image, size: tuple[int, int], resample_name: str) -> Image.Image:
    """Resize RGBA image in premultiplied alpha space to eliminate transparent-edge halos."""
    if im_rgba.size == size:
        return im_rgba
    resample = _pil_resample(resample_name)
    arr = np.asarray(im_rgba, dtype=np.float32)
    alpha = arr[..., 3] / 255.0
    if float(alpha.min()) >= 1.0:
        # Fully opaque: resize RGB directly without alpha division.
        rgb_im = Image.fromarray(arr[..., :3].astype(np.uint8), mode="RGB").resize(size, resample=resample)
        rgb_out = np.asarray(rgb_im, dtype=np.uint8)
        out = np.empty((size[1], size[0], 4), dtype=np.uint8)
        out[..., :3] = rgb_out
        out[..., 3] = 255
        return Image.fromarray(out, mode="RGBA")

    a_im = Image.fromarray(alpha, mode="F").resize(size, resample=resample)
    a_out = np.clip(np.asarray(a_im, dtype=np.float32), 0.0, 1.0)
    out = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    for c in range(3):
        ch_pre = arr[..., c] * alpha
        ch_im = Image.fromarray(ch_pre, mode="F").resize(size, resample=resample)
        ch_arr = np.asarray(ch_im, dtype=np.float32)
        safe = np.where(a_out > 1e-4, ch_arr / np.maximum(a_out, 1e-4), 0.0)
        out[..., c] = np.clip(np.rint(safe), 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(np.rint(a_out * 255.0), 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def resize_grid(im_rgba: Image.Image, size: tuple[int, int], cols: int, rows: int, resample_name: str) -> Image.Image:
    """Resize each grid cell independently to prevent inter-frame bleed."""
    sw, sh = im_rgba.size
    tw, th = size
    cw_out, ch_out = tw // cols, th // rows
    out = Image.new("RGBA", (tw, th))
    for r in range(rows):
        y0 = (r * sh) // rows
        y1 = ((r + 1) * sh) // rows
        for c in range(cols):
            x0 = (c * sw) // cols
            x1 = ((c + 1) * sw) // cols
            cell = im_rgba.crop((x0, y0, x1, y1))
            cell_out = premult_resize(cell, (cw_out, ch_out), resample_name)
            out.paste(cell_out, (c * cw_out, r * ch_out))
    return out


def resize_labpbr_n(im_rgba: Image.Image, size: tuple[int, int]) -> Image.Image:
    """LabPBR 1.3 _n.png: R=tangent X, G=tangent Y, B=AO, A=height (linear independent BOX)."""
    arr = np.asarray(im_rgba, dtype=np.float32)
    out = np.empty((size[1], size[0], 4), dtype=np.uint8)
    for c in range(4):
        ch = Image.fromarray(arr[..., c], mode="F").resize(size, resample=Image.Resampling.BOX)
        out[..., c] = np.clip(np.rint(np.asarray(ch, dtype=np.float32)), 0, 255).astype(np.uint8)
    # Clamp XY tangent vector magnitude strictly inside unit disk for shader Z reconstruction.
    nx = (out[..., 0].astype(np.float32) / 127.5) - 1.0
    ny = (out[..., 1].astype(np.float32) / 127.5) - 1.0
    r2 = nx * nx + ny * ny
    over = r2 > 0.998
    if np.any(over):
        scale = np.sqrt(0.998 / np.maximum(r2[over], 1e-6))
        out[..., 0][over] = np.clip(np.rint((nx[over] * scale + 1.0) * 127.5), 0, 255).astype(np.uint8)
        out[..., 1][over] = np.clip(np.rint((ny[over] * scale + 1.0) * 127.5), 0, 255).astype(np.uint8)
    return Image.fromarray(out, mode="RGBA")


def resize_labpbr_s(im_rgba: Image.Image, size: tuple[int, int]) -> Image.Image:
    """LabPBR 1.3 _s.png: R=smoothness (BOX), G=F0/metal >=230 & B=porosity/SSS & A=emissive (NEAREST)."""
    arr = np.asarray(im_rgba)
    out = np.empty((size[1], size[0], 4), dtype=np.uint8)
    r_ch = Image.fromarray(arr[..., 0].astype(np.float32), mode="F").resize(size, resample=Image.Resampling.BOX)
    out[..., 0] = np.clip(np.rint(np.asarray(r_ch, dtype=np.float32)), 0, 255).astype(np.uint8)
    for c in (1, 2, 3):
        ch = Image.fromarray(arr[..., c], mode="L").resize(size, resample=Image.Resampling.NEAREST)
        out[..., c] = np.asarray(ch, dtype=np.uint8)
    return Image.fromarray(out, mode="RGBA")


def detect_exact_upscale_factor(arr: np.ndarray) -> int:
    """Return largest integer factor k >= 2 where every kxk block is strictly constant, else 1."""
    h, w = arr.shape[:2]
    # Check divisors of gcd(w, h) from largest down to 2, prioritizing exact pixel-art collapse
    import math
    g = math.gcd(w, h)
    divisors = sorted((d for d in range(2, g + 1) if g % d == 0), reverse=True)
    for k in divisors:
        blocks = arr.reshape(h // k, k, w // k, k, arr.shape[2])
        if np.array_equal(blocks, np.broadcast_to(blocks[:, :1, :, :1, :], blocks.shape)):
            return k
    return 1


def encode_png_deterministic(im_rgba: Image.Image) -> bytes:
    """Encode PNG deterministically with lossless optimization (drops volatile tIME/text chunks)."""
    arr = np.asarray(im_rgba)
    # Use RGB when fully opaque for strictly smaller lossless disk encoding & fast decode.
    if arr.shape[2] == 4 and int(arr[..., 3].min()) == 255:
        save_im = Image.fromarray(arr[..., :3], mode="RGB")
    else:
        save_im = im_rgba
    buf = io.BytesIO()
    save_im.save(buf, format="PNG", optimize=True, compress_level=9)
    return buf.getvalue()


def reencode_lossless_if_smaller(raw_png: bytes) -> bytes:
    """Losslessly re-encode PNG keeping exact pixel RGBA data; return original if not smaller."""
    try:
        im = Image.open(io.BytesIO(raw_png))
        if im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            return raw_png
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True, compress_level=9)
        opt = buf.getvalue()
        return opt if len(opt) < len(raw_png) else raw_png
    except Exception:
        return raw_png


def apply_rule(raw_png: bytes, rule: TextureRule) -> tuple[bytes, tuple[int, int], tuple[int, int], bool]:
    """Return (out_bytes, orig_wh, new_wh, modified)."""
    im = Image.open(io.BytesIO(raw_png)).convert("RGBA")
    ow, oh = im.size

    if rule.mode == "auto_exact":
        arr = np.asarray(im)
        k = detect_exact_upscale_factor(arr)
        if k > 1:
            sub = arr[::k, ::k].copy()
            nw, nh = ow // k, oh // k
            out_im = Image.fromarray(sub, mode="RGBA")
            return encode_png_deterministic(out_im), (ow, oh), (nw, nh), True
        if max(ow, oh) > rule.cap:
            scale = rule.cap / float(max(ow, oh))
            nw, nh = max(1, round(ow * scale)), max(1, round(oh * scale))
            out_im = premult_resize(im, (nw, nh), rule.resample)
            return encode_png_deterministic(out_im), (ow, oh), (nw, nh), True
        return raw_png, (ow, oh), (ow, oh), False

    tw, th = target_dims(ow, oh, rule)
    if (ow, oh) == (tw, th):
        return raw_png, (ow, oh), (ow, oh), False
    if rule.mode in ("cap_max", "labpbr_n", "labpbr_s") and max(ow, oh) <= rule.cap:
        return raw_png, (ow, oh), (ow, oh), False
    if rule.mode in ("exact", "grid") and (ow <= tw and oh <= th):
        return raw_png, (ow, oh), (ow, oh), False

    if rule.mode == "grid":
        out_im = resize_grid(im, (tw, th), rule.cols, rule.rows, rule.resample)
    elif rule.mode == "labpbr_n":
        out_im = resize_labpbr_n(im, (tw, th))
    elif rule.mode == "labpbr_s":
        out_im = resize_labpbr_s(im, (tw, th))
    else:
        out_im = premult_resize(im, (tw, th), rule.resample)

    return encode_png_deterministic(out_im), (ow, oh), (tw, th), True


def check_labpbr_triplets(dims_map: dict[str, tuple[int, int]]) -> list[str]:
    """Verify every LabPBR _n.png / _s.png has identical dimensions to its base texture."""
    errors: list[str] = []
    for name, wh in sorted(dims_map.items()):
        for suf in ("_n.png", "_s.png"):
            if not name.endswith(suf):
                continue
            stem = name[: -len(suf)]
            for cand in (stem + ".png", stem + "_base.png"):
                if cand in dims_map and dims_map[cand] != wh:
                    errors.append(f"LabPBR mismatch: {name}={wh} vs {cand}={dims_map[cand]}")
    return errors


def assert_not_arr(jar_path: Path) -> None:
    if "celestech" in jar_path.name.lower():
        raise ValueError(f"REFUSED: ARR JAR must never be modified: {jar_path.name}")


def check_jar(jar_path: Path) -> tuple[bool, list[str]]:
    assert_not_arr(jar_path)
    jar_name = jar_path.name
    if jar_name not in EXACT_RULES:
        return False, [f"Unsupported JAR: {jar_name}"]
    if not jar_path.is_file():
        return False, [f"Missing JAR: {jar_path}"]

    errors: list[str] = []
    dims_map: dict[str, tuple[int, int]] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        all_names = {i.filename for i in infos}
        for info in infos:
            fn = info.filename
            fn_low = fn.lower()
            if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                errors.append(f"Residual signature: {fn}")
            if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    errors.append(f"Non-STORED JiJ: {fn}")
            if not fn_low.endswith(".png"):
                continue
            with zf.open(info, "r") as f:
                wh = png_dims(f.read(32))
            if wh is None:
                continue
            dims_map[fn] = wh
            rule = rule_for_entry(jar_name, fn, all_names)
            if rule is None:
                continue
            w, h = wh
            if rule.mode in ("exact", "grid"):
                if w > rule.width or h > rule.height:
                    errors.append(f"{fn}: {w}x{h} > target {rule.width}x{rule.height}")
            elif rule.mode in ("cap_max", "labpbr_n", "labpbr_s", "auto_exact"):
                if max(w, h) > rule.cap:
                    errors.append(f"{fn}: {w}x{h} > cap {rule.cap}")

    if jar_name == "latexcraft-1.0.0.jar":
        errors.extend(check_labpbr_triplets(dims_map))
    return (len(errors) == 0), errors


def apply_jar(jar_path: Path, report: dict | None = None) -> bool:
    assert_not_arr(jar_path)
    jar_name = jar_path.name
    if jar_name not in EXACT_RULES:
        raise ValueError(f"Unsupported JAR: {jar_name}")
    ok, _ = check_jar(jar_path)
    if ok:
        if report is not None:
            report[jar_name] = {"changed": False, "already_patched": True}
        return False

    tmp_jar = jar_path.with_suffix(".jar.s70_tmp")
    before_rgba = 0
    after_rgba = 0
    before_disk = 0
    after_disk = 0
    resized_entries: list[dict] = []
    lossless_count = 0
    lossless_saved = 0
    dims_after: dict[str, tuple[int, int]] = {}
    changed_any = False

    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            infos = zin.infolist()
            all_names = {i.filename for i in infos}
            for info in infos:
                fn = info.filename
                fn_low = fn.lower()
                if fn_low.startswith("meta-inf/") and fn_low.endswith(SIG_SUFFIXES):
                    changed_any = True
                    continue
                data = zin.read(info)
                out_data = data
                if fn_low.endswith(".png"):
                    wh = png_dims(data)
                    if wh is not None:
                        w, h = wh
                        before_rgba += w * h * 4
                        before_disk += len(data)
                        rule = rule_for_entry(jar_name, fn, all_names)
                        if rule is not None:
                            out_data, (ow, oh), (nw, nh), mod = apply_rule(data, rule)
                            if mod:
                                changed_any = True
                                resized_entries.append({
                                    "entry": fn,
                                    "mode": rule.mode,
                                    "before": [ow, oh],
                                    "after": [nw, nh],
                                    "before_rgba": ow * oh * 4,
                                    "after_rgba": nw * nh * 4,
                                    "before_disk": len(data),
                                    "after_disk": len(out_data),
                                })
                                w, h = nw, nh
                            elif len(data) >= LOSSLESS_MIN_BYTES:
                                opt = reencode_lossless_if_smaller(data)
                                if len(opt) < len(data):
                                    lossless_count += 1
                                    lossless_saved += len(data) - len(opt)
                                    out_data = opt
                                    changed_any = True
                        elif len(data) >= LOSSLESS_MIN_BYTES:
                            opt = reencode_lossless_if_smaller(data)
                            if len(opt) < len(data):
                                lossless_count += 1
                                lossless_saved += len(data) - len(opt)
                                out_data = opt
                                changed_any = True
                        after_rgba += w * h * 4
                        after_disk += len(out_data)
                        dims_after[fn] = (w, h)

                compress = (
                    zipfile.ZIP_STORED
                    if (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                    else info.compress_type
                )
                out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                zout.writestr(out_info, out_data)

        if jar_name == "latexcraft-1.0.0.jar":
            errs = check_labpbr_triplets(dims_after)
            if errs:
                raise RuntimeError(f"LabPBR parity broken in {jar_name}: {errs[:5]}")

        if changed_any:
            os.replace(tmp_jar, jar_path)
        elif tmp_jar.exists():
            tmp_jar.unlink()
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()

    if report is not None:
        report[jar_name] = {
            "changed": changed_any,
            "before_rgba_bytes": before_rgba,
            "after_rgba_bytes": after_rgba,
            "before_rgba_mib": round(before_rgba / 1048576.0, 2),
            "after_rgba_mib": round(after_rgba / 1048576.0, 2),
            "saved_rgba_mib": round((before_rgba - after_rgba) / 1048576.0, 2),
            "before_png_disk_mib": round(before_disk / 1048576.0, 2),
            "after_png_disk_mib": round(after_disk / 1048576.0, 2),
            "resized_count": len(resized_entries),
            "lossless_reencoded_count": lossless_count,
            "lossless_saved_bytes": lossless_saved,
            "jar_size_after": jar_path.stat().st_size,
            "sha256_after": hashlib.sha256(jar_path.read_bytes()).hexdigest(),
            "resized_entries": resized_entries,
        }
    return changed_any


def resolve_targets(args: list[str]) -> list[Path]:
    targets: list[Path] = []
    for raw in args:
        p = Path(raw)
        if p.is_dir():
            for name in DEFAULT_JARS:
                cand = p / name
                if cand.is_file():
                    targets.append(cand)
        elif p.is_file():
            assert_not_arr(p)
            targets.append(p)
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    if not targets:
        raise FileNotFoundError("No matching target JARs found.")
    return targets


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-ARR PNG cap/optimization patcher (s70-vram-3).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="+", metavar="JAR_OR_DIR", help="Read-only check (exit 0 iff patched)")
    mode.add_argument("--apply", nargs="+", metavar="JAR_OR_DIR", help="Apply idempotently in place")
    parser.add_argument("--report-json", metavar="PATH", help="Optional JSON metrics report path (--apply)")
    args = parser.parse_args()

    if args.check:
        targets = resolve_targets(args.check)
        all_ok = True
        for jar in targets:
            ok, errs = check_jar(jar)
            print(f"CHECK {jar.name}: {'APPLIED' if ok else 'MISSING'} ({len(errs)} issues)")
            for e in errs[:12]:
                print(f"  - {e}")
            if len(errs) > 12:
                print(f"  ... +{len(errs) - 12} more")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    targets = resolve_targets(args.apply)
    report: dict = {}
    for jar in targets:
        changed = apply_jar(jar, report=report)
        info = report.get(jar.name, {})
        if changed:
            print(
                f"APPLY {jar.name}: PATCHED | RGBA {info['before_rgba_mib']:.2f} -> {info['after_rgba_mib']:.2f} MiB "
                f"(-{info['saved_rgba_mib']:.2f} MiB) | resized={info['resized_count']} | "
                f"lossless={info['lossless_reencoded_count']} (-{info['lossless_saved_bytes']:,} B) | "
                f"sha256={info['sha256_after'][:16]}..."
            )
        else:
            print(f"APPLY {jar.name}: ALREADY_APPLIED")

    if args.report_json:
        Path(args.report_json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
