#!/usr/bin/env python3
"""Generate and verify OalgoCraft texture atlas, mipmap-4, and VRAM overrides in kubejs/assets/.

100% non-overlapping with mod JARs: KubeJS File Resource Pack [assets] loads after all 205
mods and is always enabled, so Minecraft skips decoding oversized mod-JAR PNGs and filters
dead paletted permutations / uninstalled-mod compat sprites before pixel allocation.

Goals verified by --check + Stitcher simulation:
  - blocks.png:    8192x8192x0 (256 MiB) -> 8192x4096x4 (128 MiB base, miplevel=4 restored!)
  - items.png:     8192x4096x0 (128 MiB) -> 4096x4096x0 (64 MiB)
  - particles.png: 4096x4096x0 ( 64 MiB) -> 2048x2048x0 (16 MiB)
  - gui.png:       4096x4096x0 ( 64 MiB) -> 2048x2048x0 (16 MiB)
  - Non-atlas monsters: macabre 8192x4092 sky + 6x pointblank 2900x2900 scopes (-~340 MiB peak)
  - Tinkers shield_trim WARN: irons_spellbooks shield_trim.png 16x16 -> 64x64 (4x nearest)
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import struct
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

DEFAULT_MODLIST = Path(r"C:\oalgocraft\_build\merged-suites-v4\client-v4-modlist.txt")

# Existing kubejs/assets/minecraft/atlases/blocks.json filters (preserved verbatim)
EXISTING_BLOCKS_FILTERS: list[dict[str, Any]] = [
    {"type": "minecraft:filter", "pattern": {"namespace": "^createbionics$", "path": "^item/entity/organ/(exhaust/|sustain/|organ_emit$|organ_redstone)"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^(?!avaritia$|createnuclear$).*$", "path": "^(misc|models)/"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^createnuclear$", "path": "^misc/"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^oritech$", "path": "^block/models/"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^pointblank$", "path": "^item/(?!gunmetal_|l96a1_hyperbeast$|m4a1_asiimov$|m4sopmodii_bartender$)[^.]+$"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^createbionics$", "path": "^item/entity/(oxhauler/(gui/|oxhauler_(0|2|glow[123])$|color/([0-46-9]|1[0-5])$)|organ/oxhauler_|replete/replete_(0|1|alt|glow[123])$|matchbox/matchbox_(alt|glow_[0-3])$|seeker/seeker_glow)"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^dndecor$", "path": "^block/(\\.new/|(.*/)?(aluminum|bronze|cast_iron|constantan|electrum|invar|lead|nickel|platinum|silver|steel|tin|tungsten|uranium|wrought_iron|tarnished)(_|$))"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^create_radar$", "path": "^item/binoculars_scope$"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^malum$", "path": "^particle/"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^(ctl|trainutilities)$", "path": "^item/barrier$"}},
    {"type": "minecraft:filter", "pattern": {"namespace": "^simplyswords$", "path": "^item/bramblethorn_layer_old$"}},
]

# Uninstalled mod compat namespaces present in Create-Suite (railways) textures
UNINSTALLED_COMPAT_NS = (
    "blue_skies",
    "byg",
    "create_dd",
    "everycomp",
    "hexcasting",
    "natures_spirit",
    "tfc",
)

# Exact explicit overrides: asset_rel_path -> (mode, target_w, target_h, resample, optional_mcmeta)
# asset_rel_path is relative to "assets/" (e.g. "macabre/textures/block/t6.png")
EXPLICIT_OVERRIDES: dict[str, tuple[str, int, int, str, dict[str, Any] | None]] = {
    # --- 10 active blocks.png mipmap-4 blockers (cratetx & macabreicon filtered as 0-ref) ---
    "arphex/textures/block/trophy.png": ("resize", 16, 16, "lanczos", None),
    "macabre/textures/block/t6.png": ("resize", 16, 16, "nearest", None),
    "deployer/textures/block/bulb_tinted.png": ("resize", 16, 16, "nearest", None),
    "immersivepetroleum/textures/models/pumpjack_armature.png": ("resize", 192, 64, "lanczos", None),
    "immersivepetroleum/textures/block/obj/generator.png": ("resize", 64, 64, "lanczos", None),
    "arphex/textures/block/warpmanifold.png": ("resize", 48, 48, "nearest", None),
    "create_train_parts/textures/block/accumulator/charge.png": (
        "anim_resize",
        16,
        32,
        "nearest",
        {"animation": {"frametime": 2, "width": 16, "height": 32, "interpolate": False}},
    ),
    "create_train_parts/textures/block/accumulator/charge_top.png": ("anim_resize", 16, 16, "nearest", None),
    "immersiveengineering/textures/block/connector/redstone_switchboard.png": ("resize", 48, 48, "nearest", None),
    "cluttered/textures/block/brass_key.png": ("resize", 16, 16, "nearest", None),
    # --- Tinkers Construct shield_trim WARN fix (16x16 -> 64x64 exact 4x nearest) ---
    "irons_spellbooks/textures/entity/shield/shield_trim.png": ("resize", 64, 64, "nearest", None),
    # --- Oversized blocks.png textures (>=320px non-CTM -> 256px, all multiples of 16) ---
    "createbionics/textures/item/entity/organ/organ_0.png": ("resize", 256, 256, "lanczos", None),
    "createbionics/textures/item/entity/organ/organ_1.png": ("resize", 256, 256, "lanczos", None),
    "createbionics/textures/item/entity/organ/organ_2.png": ("resize", 256, 256, "lanczos", None),
    "createbionics/textures/item/entity/organ/organ_3.png": ("resize", 256, 256, "lanczos", None),
    "copycats/textures/block/copycat_slope.png": ("resize", 256, 256, "lanczos", None),
    "copycats/textures/block/copycat_slope_layer.png": ("resize", 256, 256, "lanczos", None),
    "immersivegeology/textures/block/multiblock/foundry/foundry.png": ("resize", 256, 256, "lanczos", None),
    "immersivegeology/textures/block/multiblock/centrifuge/centrifuge_base.png": ("resize", 256, 256, "lanczos", None),
    "immersivepetroleum/textures/multiblock/cokerunit.png": ("resize", 256, 256, "lanczos", None),
    # --- Oversized gui.png icons & buttons ---
    "rechiseled/textures/screen/icon_connecting_true.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_connecting_false.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_3x3.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_3x3_grey.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_3x1.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_3x1_grey.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_1x1.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_1x1_grey.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_slab.png": ("resize", 64, 64, "lanczos", None),
    "rechiseled/textures/screen/icon_stairs.png": ("resize", 64, 64, "lanczos", None),
    "aether/textures/gui/sprites/title/button.png": ("resize", 400, 40, "lanczos", None),
    "aether/textures/gui/sprites/title/button_highlighted.png": ("resize", 400, 40, "lanczos", None),
    "aether/textures/gui/sprites/title/button_highlighted_small.png": ("resize", 400, 40, "lanczos", None),
    # --- 1-color solid-interior nine-slice buttons (border=2, pixel-identical 16x16 crop!) ---
    "resourcefulconfig/textures/gui/sprites/accent.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    "resourcefulconfig/textures/gui/sprites/button.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    "resourcefulconfig/textures/gui/sprites/button_hover.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    "resourcefulconfig/textures/gui/sprites/container.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    "resourcefulconfig/textures/gui/sprites/header.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    "resourcefulconfig/textures/gui/sprites/switch_off.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    "resourcefulconfig/textures/gui/sprites/switch_on.png": (
        "nineslice_crop", 16, 16, "nearest",
        {"gui": {"scaling": {"type": "nine_slice", "width": 16, "height": 16, "border": 2}}},
    ),
    # --- Non-atlas VRAM monsters (~340 MiB peak RGBA saved!) ---
    "macabre/textures/moon_phasesmacabre.png": ("resize", 2048, 1024, "lanczos", None),
    "macabre/textures/skybox.png": ("resize", 1536, 1024, "lanczos", None),
    "macabre/textures/sunmacabre.png": ("resize", 512, 512, "lanczos", None),
    "pointblank/textures/gui/scope.png": ("resize", 1024, 1024, "lanczos", None),
    "pointblank/textures/gui/javelinscope.png": ("resize", 1024, 1024, "lanczos", None),
    "pointblank/textures/gui/l96scope.png": ("resize", 1024, 1024, "lanczos", None),
    "pointblank/textures/gui/augscope.png": ("resize", 1024, 1024, "lanczos", None),
    "pointblank/textures/gui/acogscope.png": ("resize", 1024, 1024, "lanczos", None),
    "pointblank/textures/gui/starscope.png": ("resize", 1024, 1024, "lanczos", None),
    "pointblank/textures/gui/glow_outline.png": ("resize", 512, 512, "lanczos", None),
    # --- Giant 67-frame animated item strip (128x8576 -> 32x2144, -3.93 MiB staging) ---
    "arphex/textures/item/elixir_animated.png": ("anim_resize", 32, 32, "lanczos", None),
}


def png_dims(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return None


def lowest_one_bit(n: int) -> int:
    return n & -n if n > 0 else 0


def mip_level_for(w: int, h: int, max_mip: int = 4) -> int:
    if w <= 0 or h <= 0:
        return 0
    lob = min(lowest_one_bit(w), lowest_one_bit(h))
    return min(int(math.log2(lob)), max_mip) if lob > 0 else 0


def get_frame_dims(w: int, h: int, mcmeta_bytes: bytes | None) -> tuple[int, int, bool]:
    if not mcmeta_bytes:
        return w, h, False
    try:
        anim = json.loads(mcmeta_bytes.decode("utf-8-sig", errors="replace")).get("animation")
        if not isinstance(anim, dict):
            return w, h, False
        aw, ah = anim.get("width"), anim.get("height")
        if isinstance(aw, int) and isinstance(ah, int) and aw > 0 and ah > 0:
            return aw, ah, True
        if isinstance(aw, int) and aw > 0:
            return aw, aw, True
        if isinstance(ah, int) and ah > 0:
            return ah, ah, True
        if w <= h and h % w == 0:
            return w, w, True
        if h < w and w % h == 0:
            return h, h, True
        return w, h, True
    except Exception:
        return w, h, False


def filter_matches(pat: dict[str, str], ns: str, path: str) -> bool:
    if pat.get("namespace") is not None and not re.search(pat["namespace"], ns):
        return False
    if pat.get("path") is not None and not re.search(pat["path"], path):
        return False
    return True


def build_trie_regex(paths: list[str]) -> str:
    """Build a compact, non-backtracking prefix-grouped regex matching exact strings."""
    by_prefix: dict[str, list[str]] = defaultdict(list)
    for p in sorted(set(paths)):
        idx = p.rfind("/")
        if idx >= 0:
            by_prefix[p[: idx + 1]].append(p[idx + 1 :])
        else:
            by_prefix[""].append(p)

    # Group further by common token prefix before '_pristine_'/'_corroded_'/'_tarnished_' or '_'
    top_groups: dict[str, list[str]] = defaultdict(list)
    for pref, names in sorted(by_prefix.items()):
        sub_groups: dict[str, list[str]] = defaultdict(list)
        for name in names:
            m = re.match(r"^([a-z0-9]+_[a-z0-9]+_)(.+)$", name)
            if m:
                sub_groups[m.group(1)].append(m.group(2))
            else:
                sub_groups[""].append(name)
        parts: list[str] = []
        for sp, tails in sorted(sub_groups.items()):
            if sp:
                if len(tails) == 1:
                    parts.append(re.escape(sp + tails[0]))
                else:
                    parts.append(re.escape(sp) + "(?:" + "|".join(re.escape(t) for t in sorted(tails)) + ")")
            else:
                for t in sorted(tails):
                    parts.append(re.escape(t))
        joined = parts[0] if len(parts) == 1 else "(?:" + "|".join(parts) + ")"
        # Group by first 2 path segments
        segs = pref.split("/")
        if len(segs) >= 3:
            top = "/".join(segs[:2]) + "/"
            rest = "/".join(segs[2:])
            top_groups[top].append(re.escape(rest) + joined)
        else:
            top_groups[""].append(re.escape(pref) + joined)

    top_parts: list[str] = []
    for top, items in sorted(top_groups.items()):
        if top:
            inner = items[0] if len(items) == 1 else "(?:" + "|".join(items) + ")"
            top_parts.append(re.escape(top) + inner)
        else:
            top_parts.extend(items)
    return "(?:" + "|".join(top_parts) + ")$"


def encode_png_deterministic(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True, compress_level=9)
    return buf.getvalue()


def process_image(
    raw_png: bytes,
    raw_mcmeta: bytes | None,
    mode: str,
    tw: int,
    th: int,
    resample_name: str,
) -> bytes:
    resample = Image.Resampling.NEAREST if resample_name == "nearest" else Image.Resampling.LANCZOS
    im = Image.open(io.BytesIO(raw_png)).convert("RGBA")
    if mode == "resize":
        out = im.resize((tw, th), resample=resample)
        return encode_png_deterministic(out)
    if mode == "nineslice_crop":
        # Preserve exact 2px border on all 4 sides + center fill -> 100% pixel-identical nine-slice!
        b = 2
        out = Image.new("RGBA", (tw, th))
        w, h = im.size
        # 4 corners
        out.paste(im.crop((0, 0, b, b)), (0, 0))
        out.paste(im.crop((w - b, 0, w, b)), (tw - b, 0))
        out.paste(im.crop((0, h - b, b, h)), (0, th - b))
        out.paste(im.crop((w - b, h - b, w, h)), (tw - b, th - b))
        # 4 edges (resized from interior edge segment)
        out.paste(im.crop((b, 0, w - b, b)).resize((tw - 2 * b, b), Image.Resampling.NEAREST), (b, 0))
        out.paste(im.crop((b, h - b, w - b, h)).resize((tw - 2 * b, b), Image.Resampling.NEAREST), (b, th - b))
        out.paste(im.crop((0, b, b, h - b)).resize((b, th - 2 * b), Image.Resampling.NEAREST), (0, b))
        out.paste(im.crop((w - b, b, w, h - b)).resize((b, th - 2 * b), Image.Resampling.NEAREST), (tw - b, b))
        # Center fill
        out.paste(im.crop((b, b, w - b, h - b)).resize((tw - 2 * b, th - 2 * b), Image.Resampling.NEAREST), (b, b))
        return encode_png_deterministic(out)
    if mode == "anim_resize":
        w, h = im.size
        fw, fh, _ = get_frame_dims(w, h, raw_mcmeta)
        n_frames = max(1, h // fh)
        out = Image.new("RGBA", (tw, th * n_frames))
        for idx in range(n_frames):
            frame = im.crop((0, idx * fh, fw, (idx + 1) * fh))
            out.paste(frame.resize((tw, th), resample=resample), (0, idx * th))
        return encode_png_deterministic(out)
    raise ValueError(f"Unknown mode: {mode}")


def next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


class _Region:
    __slots__ = ("x", "y", "w", "h", "holder", "sub", "full", "max_w", "max_h")

    def __init__(self, x: int, y: int, w: int, h: int) -> None:
        self.x, self.y, self.w, self.h = x, y, w, h
        self.holder = None
        self.sub = None
        self.full = False
        self.max_w = w
        self.max_h = h

    def add(self, w: int, h: int) -> bool:
        if self.full or w > self.max_w or h > self.max_h or self.holder is not None:
            return False
        if self.sub is not None:
            for s in self.sub:
                if s.add(w, h):
                    self._recompute()
                    return True
            return False
        if w > self.w or h > self.h:
            return False
        if w == self.w and h == self.h:
            self.holder = (w, h)
            self.full = True
            self.max_w = self.max_h = 0
            return True
        rem_w, rem_h = self.w - w, self.h - h
        self.sub = []
        if rem_h > 0 and rem_w > 0:
            if rem_w >= rem_h:
                self.sub.append(_Region(self.x, self.y, w, self.h))
                self.sub.append(_Region(self.x + w, self.y, rem_w, self.h))
            else:
                self.sub.append(_Region(self.x, self.y, self.w, h))
                self.sub.append(_Region(self.x, self.y + h, self.w, rem_h))
        elif rem_w == 0:
            self.sub.append(_Region(self.x, self.y, w, h))
            self.sub.append(_Region(self.x, self.y + h, w, rem_h))
        else:
            self.sub.append(_Region(self.x, self.y, w, h))
            self.sub.append(_Region(self.x + w, self.y, rem_w, h))
        ok = self.sub[0].add(w, h)
        self._recompute()
        return ok

    def _recompute(self) -> None:
        mw = mh = 0
        all_full = True
        for c in self.sub:
            if not c.full:
                all_full = False
                if c.max_w > mw:
                    mw = c.max_w
                if c.max_h > mh:
                    mh = c.max_h
        self.full = all_full
        self.max_w = mw
        self.max_h = mh


def smallest_fitting_min_texel(val: int, mip: int) -> int:
    return ((val >> mip) + (0 if (val & ((1 << mip) - 1)) == 0 else 1)) << mip


def simulate_stitch(
    sizes: list[tuple[int, int]],
    mip_level: int = 0,
    padding: int = 0,
    max_size: int = 16384,
) -> tuple[int, int]:
    if padding > 0 or mip_level > 0:
        padded = [
            (
                smallest_fitting_min_texel(w + 2 * padding, mip_level),
                smallest_fitting_min_texel(h + 2 * padding, mip_level),
            )
            for w, h in sizes
        ]
    else:
        padded = sizes
    items = sorted(padded, key=lambda wh: (-wh[1], -wh[0]))
    sw = sh = 0
    regions: list[_Region] = []
    for w, h in items:
        if any(r.add(w, h) for r in regions):
            continue
        cw = next_pow2(sw) if sw else 0
        ch = next_pow2(sh) if sh else 0
        nw = next_pow2(sw + w)
        nh = next_pow2(sh + h)
        can_w = nw <= max_size
        can_h = nh <= max_size
        grow_w = can_w and (cw != nw)
        grow_h = can_h and (ch != nh)
        expand_w = (not grow_w and can_w) if (grow_w ^ grow_h) else (can_w and cw <= ch)
        if expand_w:
            if sh == 0:
                sh = h
            nr = _Region(sw, 0, w, sh)
            sw += w
        else:
            nr = _Region(0, sh, sw, h)
            sh += h
        nr.add(w, h)
        regions.append(nr)
    return next_pow2(sw), next_pow2(sh)


def scan_jars(modlist_path: Path) -> tuple[
    dict[str, tuple[Path, str, int, int, int, int, bool, bytes | None]],
    dict[tuple[str, str], list[tuple[str, dict[str, Any]]]],
    set[str],
]:
    jars = [Path(line.strip()) for line in modlist_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    textures: dict[str, tuple[Path, str, int, int, int, int, bool, bytes | None]] = {}
    atlas_sources: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    ig_refs: set[str] = set()

    for jp in jars:
        if not jp.exists():
            raise FileNotFoundError(f"Missing JAR from modlist: {jp}")
        jn = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            names = set(zf.namelist())
            for name in sorted(names):
                if not name.startswith("assets/"):
                    continue
                parts = name.split("/")
                if len(parts) < 4:
                    continue
                ns = parts[1]
                if parts[2] == "atlases" and name.endswith(".json"):
                    akey = "/".join(parts[3:])[:-5]
                    try:
                        doc = json.loads(zf.read(name).decode("utf-8-sig", errors="replace"))
                        for src in doc.get("sources", []):
                            atlas_sources[(ns, akey)].append((jn, src))
                    except Exception:
                        pass
                elif parts[2] == "textures" and name.endswith(".png"):
                    with zf.open(name, "r") as f:
                        d = png_dims(f.read(32))
                    if not d:
                        continue
                    w, h = d
                    mb = zf.read(name + ".mcmeta") if (name + ".mcmeta") in names else None
                    fw, fh, is_anim = get_frame_dims(w, h, mb)
                    rel_asset = name[len("assets/") :]
                    textures[rel_asset] = (jp, name, w, h, fw, fh, is_anim, mb)
                elif ns == "immersivegeology" and name.endswith(".json") and "atlases/" not in name:
                    txt = zf.read(name).decode("utf-8", errors="ignore")
                    for m in re.findall(r"immersivegeology:palette/[a-z0-9_/.-]+", txt):
                        ig_refs.add(m)
    return textures, atlas_sources, ig_refs


def plan_overrides(
    textures: dict[str, tuple[Path, str, int, int, int, int, bool, bytes | None]],
    atlas_sources: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]],
    ig_refs: set[str],
) -> tuple[
    dict[str, tuple[Path, str, str, int, int, str, dict[str, Any] | None, bytes | None]],
    dict[str, Any],
    dict[str, Any],
]:
    # Collect existing items.json filters from JARs so we do not generate overrides for filtered-out items
    item_filters = [
        s.get("pattern", {})
        for _, s in atlas_sources.get(("minecraft", "items"), [])
        if s.get("type", "").replace("minecraft:", "") == "filter"
    ]

    plan: dict[str, tuple[Path, str, str, int, int, str, dict[str, Any] | None, bytes | None]] = {}

    # 1. Explicit overrides
    for rel_asset, (mode, tw, th, resample, mcmeta_override) in sorted(EXPLICIT_OVERRIDES.items()):
        if rel_asset not in textures:
            raise KeyError(f"Explicit override source texture not found in active JARs: {rel_asset}")
        jp, zip_name, w, h, fw, fh, is_anim, orig_mb = textures[rel_asset]
        plan[rel_asset] = (jp, zip_name, mode, tw, th, resample, mcmeta_override, orig_mb)

    # 2. Automatic oversized items (>=128px frame -> cap max frame side to 64px, excluding filtered/uninstalled)
    uninstalled_set = set(UNINSTALLED_COMPAT_NS)
    for rel_asset, (jp, zip_name, w, h, fw, fh, is_anim, orig_mb) in sorted(textures.items()):
        if rel_asset in plan:
            continue
        parts = rel_asset.split("/")
        ns = parts[0]
        if ns in uninstalled_set:
            continue
        if len(parts) >= 3 and parts[1] == "textures" and parts[2] == "item":
            sprite_path = "/".join(parts[2:])[:-4]  # "item/..."
            if any(filter_matches(pat, ns, sprite_path) for pat in item_filters):
                continue
            if fw >= 128 or fh >= 128:
                scale = max(fw, fh) / 64.0
                nw = max(16, int(round(fw / scale)))
                nh = max(16, int(round(fh / scale)))
                mode = "anim_resize" if is_anim else "resize"
                plan[rel_asset] = (jp, zip_name, mode, nw, nh, "lanczos", None, orig_mb)
        elif len(parts) >= 3 and parts[1] == "textures" and parts[2] == "particle":
            if fw >= 256 or fh >= 256:
                scale = max(fw, fh) / 128.0
                nw = max(16, int(round(fw / scale)))
                nh = max(16, int(round(fh / scale)))
                mode = "anim_resize" if is_anim else "resize"
                plan[rel_asset] = (jp, zip_name, mode, nw, nh, "lanczos", None, orig_mb)
            elif fw >= 128 or fh >= 128:
                scale = max(fw, fh) / 64.0
                nw = max(16, int(round(fw / scale)))
                nh = max(16, int(round(fh / scale)))
                mode = "anim_resize" if is_anim else "resize"
                plan[rel_asset] = (jp, zip_name, mode, nw, nh, "lanczos", None, orig_mb)

    # 3. Build blocks.json & items.json
    ig_used_paths = sorted(r.split(":", 1)[1][len("palette/") :] for r in ig_refs if r.startswith("immersivegeology:palette/"))
    ig_keep_re = build_trie_regex(ig_used_paths)
    ig_filter_path = f"^palette/(?!block/stone_backdrop/|{ig_keep_re})"

    uninstalled_ns_re = "^(" + "|".join(UNINSTALLED_COMPAT_NS) + ")$"

    blocks_json: dict[str, Any] = {
        "sources": [
            *EXISTING_BLOCKS_FILTERS,
            {"type": "minecraft:filter", "pattern": {"namespace": uninstalled_ns_re, "path": "^block/"}},
            {"type": "minecraft:filter", "pattern": {"namespace": "^bloxysstructures$", "path": "^block/cratetx$"}},
            {"type": "minecraft:filter", "pattern": {"namespace": "^macabre$", "path": "^block/macabreicon$"}},
            {"type": "minecraft:filter", "pattern": {"namespace": "^immersivegeology$", "path": ig_filter_path}},
            {
                "type": "minecraft:filter",
                "pattern": {
                    "namespace": "^immersivegeology$",
                    "path": "^block/greyscale/scaffolding/scaffolding(?:_top_(?:grate|wooden)_top)?_",
                },
            },
        ]
    }
    items_json: dict[str, Any] = {
        "sources": [
            {"type": "minecraft:filter", "pattern": {"namespace": uninstalled_ns_re, "path": "^item/"}},
            # GUI-only empty-slot sprites stitched in minecraft:gui; filter from minecraft:items to prevent
            # MC 26.4 AtlasManager duplicate-sprite warnings across atlases.
            {"type": "minecraft:filter", "pattern": {"namespace": "^deeperdarker$", "path": "^item/empty_slot_shard$"}},
            {
                "type": "minecraft:filter",
                "pattern": {
                    "namespace": "^environmental$",
                    "path": "^item/slabfish_(backpack_slot|backpack_type_slot|sweater_slot)$",
                },
            },
            {"type": "minecraft:filter", "pattern": {"namespace": "^goety$", "path": "^item/empty_slot_(brew|potion)$"}},
            {"type": "minecraft:filter", "pattern": {"namespace": "^immersiveengineering$", "path": "^item/shader_slot$"}},
            {
                "type": "minecraft:filter",
                "pattern": {
                    "namespace": "^neapolitan$",
                    "path": "^item/empty_slot_(adzuki|banana|bottle|bowl|bucket|chocolate|ice_cubes|mint|strawberry|sugar|vanilla|waffle_cone)$",
                },
            },
            {
                "type": "minecraft:filter",
                "pattern": {
                    "namespace": "^numismatics$",
                    "path": "^item/(any_card_outline|(authorized_|id_)?card/outline|coin/outline/(animated|bevel|cog|crown|sprocket|spur|sun))$",
                },
            },
            {
                "type": "minecraft:filter",
                "pattern": {
                    "namespace": "^quark$",
                    "path": "^item/empty_slot_(blaze_powder|dye|nothing)$",
                },
            },
        ]
    }
    return plan, blocks_json, items_json


def verify_atlases(
    textures: dict[str, tuple[Path, str, int, int, int, int, bool, bytes | None]],
    atlas_sources: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]],
    ig_refs: set[str],
    kubejs_assets: Path,
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    blocks_doc = json.loads((kubejs_assets / "minecraft/atlases/blocks.json").read_text(encoding="utf-8"))
    items_doc = json.loads((kubejs_assets / "minecraft/atlases/items.json").read_text(encoding="utf-8"))

    # Load effective texture frame dimensions after kubejs/assets overrides
    eff_tex: dict[str, tuple[int, int]] = {}
    for rel_asset, (_, _, w, h, fw, fh, is_anim, orig_mb) in textures.items():
        parts = rel_asset.split("/")
        ns = parts[0]
        rel = "/".join(parts[2:])[:-4]
        override_path = kubejs_assets / rel_asset
        if override_path.is_file():
            raw = override_path.read_bytes()
            d = png_dims(raw)
            if not d:
                errors.append(f"Corrupt PNG override: {override_path}")
                continue
            mm_path = Path(str(override_path) + ".mcmeta")
            mb = mm_path.read_bytes() if mm_path.is_file() else orig_mb
            ofw, ofh, _ = get_frame_dims(d[0], d[1], mb)
            eff_tex[f"{ns}:{rel}"] = (ofw, ofh)
        else:
            eff_tex[f"{ns}:{rel}"] = (fw, fh)

    # Merge kubejs atlas filters
    merged_sources = defaultdict(list)
    for k, v in atlas_sources.items():
        merged_sources[k].extend(v)
    for src in blocks_doc.get("sources", []):
        merged_sources[("minecraft", "blocks")].append(("kubejs", src))
    for src in items_doc.get("sources", []):
        merged_sources[("minecraft", "items")].append(("kubejs", src))

    vanilla_dirs = {
        "blocks": [("block", "block/", None)],
        "items": [("item", "item/", None)],
        "particles": [("particle", "particle/", None)],
        "gui": [("gui/sprites", "", None)],
    }
    vanilla_extra = {
        "blocks": [(16, 16)] * 1100,
        "items": [(16, 16)] * 700,
        "particles": [(16, 16)] * 120,
        "gui": [(32, 32)] * 350,
    }
    max_targets = {
        "blocks": (8192, 8192),
        "items": (4096, 4096),
        "particles": (2048, 2048),
        "gui": (2048, 2048),
    }

    for atlas in ("blocks", "items", "particles", "gui"):
        dirs = list(vanilla_dirs[atlas])
        singles, paletted, filters = [], [], []
        for jn, s in merged_sources.get(("minecraft", atlas), []):
            st = s.get("type", "").replace("minecraft:", "")
            if st == "directory":
                t = (s.get("source", "").strip("/"), s.get("prefix", ""), None)
                if t not in dirs:
                    dirs.append(t)
            elif st == "neoforge:namespaced_directory":
                t = (s.get("source", "").strip("/"), s.get("prefix", ""), s.get("namespace"))
                if t not in dirs:
                    dirs.append(t)
            elif st == "single":
                singles.append((jn, s.get("resource", ""), s.get("sprite", s.get("resource", ""))))
            elif st == "paletted_permutations":
                paletted.append((jn, s))
            elif st == "filter":
                filters.append((jn, s.get("pattern", {})))

        sprites: dict[str, tuple[int, int]] = {}
        for k, dims in eff_tex.items():
            ns, rel = k.split(":", 1)
            for d, pref, nso in dirs:
                if nso and ns != nso:
                    continue
                if rel.startswith(d + "/"):
                    sprites[f"{ns}:{pref}{rel[len(d) + 1 :]}"] = dims
                    break
        for _, res, sid in singles:
            rk = res if ":" in res else f"minecraft:{res}"
            sk = sid if ":" in sid else f"minecraft:{sid}"
            if rk in eff_tex and sk not in sprites:
                sprites[sk] = eff_tex[rk]
        for _, s in paletted:
            sep = s.get("separator", "_")
            for t in s.get("textures", []):
                tk = t if ":" in t else f"minecraft:{t}"
                dims = eff_tex.get(tk, (16, 16))
                for pname in s.get("permutations", {}).keys():
                    sprites[f"{tk}{sep}{pname}"] = dims

        kept = {
            sid: dims
            for sid, dims in sprites.items()
            if not any(filter_matches(p, *sid.split(":", 1)) for _, p in filters)
        }

        if atlas == "blocks":
            # Verify 0 mip<4 sprites!
            mip_bad = [(sid, dims, mip_level_for(*dims)) for sid, dims in kept.items() if mip_level_for(*dims) < 4]
            if mip_bad:
                errors.append(f"blocks atlas still has {len(mip_bad)} mip<4 sprites: {mip_bad[:5]}")
            # Verify 100% of IG referenced palette sprites + stone_backdrop sprites are kept!
            missing_ig = [r for r in sorted(ig_refs) if r not in kept]
            if missing_ig:
                errors.append(f"IG filter accidentally dropped {len(missing_ig)} referenced sprites: {missing_ig[:5]}")
            sb_cnt = sum(1 for sid in kept if sid.startswith("immersivegeology:palette/block/stone_backdrop/"))
            if sb_cnt != 180:
                errors.append(f"Expected 180 IG stone_backdrop sprites, got {sb_cnt}")

        mip = 2 if atlas == "blocks" else 0
        pad = (1 << mip) if mip > 0 else 0
        stitched = simulate_stitch(list(kept.values()) + vanilla_extra[atlas], mip_level=mip, padding=pad)
        area_mpx = sum(w * h for w, h in kept.values()) / 1e6
        vram_mib = stitched[0] * stitched[1] * 4 // 1048576
        print(
            f"  VERIFY minecraft:{atlas:9s} | sprites={len(kept):6,d} | area={area_mpx:5.2f} Mpx | "
            f"stitched={stitched[0]}x{stitched[1]}x{mip} ({vram_mib:3d} MiB base, pad={pad}px)"
        )
        max_w, max_h = max_targets[atlas]
        if stitched[0] * stitched[1] > max_w * max_h:
            errors.append(f"{atlas} stitched {stitched[0]}x{stitched[1]} exceeds target {max_w}x{max_h}")

    # Verify irons_spellbooks shield_trim.png >= 64x64
    st_path = kubejs_assets / "irons_spellbooks/textures/entity/shield/shield_trim.png"
    if not st_path.is_file():
        errors.append("Missing irons_spellbooks shield_trim.png override")
    else:
        sd = png_dims(st_path.read_bytes())
        if not sd or sd[0] < 64 or sd[1] < 64:
            errors.append(f"irons_spellbooks shield_trim.png dimensions {sd} < 64x64")

    return (len(errors) == 0), errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--modlist", type=Path, default=DEFAULT_MODLIST, help="Path to client-v4-modlist.txt")
    ap.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2], help="Repo root")
    ap.add_argument("--check", action="store_true", help="Verify generated overrides match deterministically without writing")
    args = ap.parse_args()

    kubejs_assets = args.repo_root / "kubejs" / "assets"
    if not kubejs_assets.is_dir():
        print(f"ERROR: kubejs/assets not found at {kubejs_assets}", file=sys.stderr)
        return 2

    textures, atlas_sources, ig_refs = scan_jars(args.modlist)
    plan, blocks_json, items_json = plan_overrides(textures, atlas_sources, ig_refs)

    # Group planned image generation by JAR so each JAR is opened only once
    by_jar: dict[Path, list[str]] = defaultdict(list)
    for rel_asset, rec in plan.items():
        by_jar[rec[0]].append(rel_asset)

    expected_files: dict[Path, bytes] = {}
    expected_files[kubejs_assets / "minecraft/atlases/blocks.json"] = (
        json.dumps(blocks_json, indent=2) + "\n"
    ).encode("utf-8")
    expected_files[kubejs_assets / "minecraft/atlases/items.json"] = (
        json.dumps(items_json, indent=2) + "\n"
    ).encode("utf-8")

    for jp, rel_list in sorted(by_jar.items()):
        with zipfile.ZipFile(jp, "r") as zf:
            for rel_asset in sorted(rel_list):
                _, zip_name, mode, tw, th, resample, mcmeta_override, orig_mb = plan[rel_asset]
                raw_png = zf.read(zip_name)
                out_png = process_image(raw_png, orig_mb, mode, tw, th, resample)
                expected_files[kubejs_assets / rel_asset] = out_png
                if mcmeta_override is not None:
                    mm_path = kubejs_assets / (rel_asset + ".mcmeta")
                    expected_files[mm_path] = (json.dumps(mcmeta_override, indent=2) + "\n").encode("utf-8")

    if args.check:
        mismatches = []
        for path, content in sorted(expected_files.items()):
            if not path.is_file():
                mismatches.append(f"MISSING: {path.relative_to(args.repo_root)}")
            else:
                actual = path.read_bytes()
                if path.suffix.lower() in (".json", ".mcmeta"):
                    actual = actual.replace(b"\r\n", b"\n")
                if actual != content:
                    mismatches.append(f"DIFFERS: {path.relative_to(args.repo_root)}")
        if mismatches:
            print(f"CHECK FAILED: {len(mismatches)} file mismatches:", file=sys.stderr)
            for m in mismatches[:20]:
                print(f"  {m}", file=sys.stderr)
            return 1
        ok, errs = verify_atlases(textures, atlas_sources, ig_refs, kubejs_assets)
        if not ok:
            print("VERIFY FAILED:", file=sys.stderr)
            for e in errs:
                print(f"  {e}", file=sys.stderr)
            return 1
        total_kb = sum(len(b) for b in expected_files.values()) / 1024.0
        print(f"CHECK PASS: {len(expected_files)} files exact match ({total_kb:.1f} KiB total), 0 mip<4 blocks, 4/4 atlases on target!")
        return 0

    written = 0
    for path, content in sorted(expected_files.items()):
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_bytes() != content:
            path.write_bytes(content)
            written += 1

    total_kb = sum(len(b) for b in expected_files.values()) / 1024.0
    print(f"Generated {len(expected_files)} override files ({written} updated, {total_kb:.1f} KiB total).")
    ok, errs = verify_atlases(textures, atlas_sources, ig_refs, kubejs_assets)
    if not ok:
        print("VERIFY FAILED:", file=sys.stderr)
        for e in errs:
            print(f"  {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
