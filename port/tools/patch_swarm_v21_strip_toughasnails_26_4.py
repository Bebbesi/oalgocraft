#!/usr/bin/env python3
"""Deterministic, idempotent stripper removing Tough As Nails from GlitchCore-Suite-26.4.jar.

Preserves glitchcore (including MC 26.4 patched event handlers), sereneseasons,
and biomesoplenty 100% intact while removing every toughasnails class, asset,
data file, mixin config, TOML mod/dependency entry, TAN-only AT rule, and
toughasnails tag value.

Exit codes:
  0: --check clean (already stripped), or --apply succeeded
  1: --check found toughasnails still present
  2: invalid usage or precondition failure
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import tomllib
import zipfile
import zlib
from pathlib import Path

ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/.*\.(?:SF|DSA|RSA|EC)$", re.IGNORECASE)

TAN_ONLY_AT_LINES: frozenset[str] = frozenset({
    "public net.minecraft.client.data.models.ItemModelGenerators TRIM_MATERIAL_MODELS",
    "public net.minecraft.client.data.models.ItemModelGenerators$TrimMaterialData",
    "public net.minecraft.client.gui.Hud POWDER_SNOW_OUTLINE_LOCATION",
    "public net.minecraft.client.gui.Hud extractTextureOverlay(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/resources/Identifier;F)V",
    "public net.minecraft.client.gui.Hud$HeartType",
    "public net.minecraft.world.effect.MobEffect <init>(Lnet/minecraft/world/effect/MobEffectCategory;I)V",
    "public net.minecraft.world.entity.ai.village.poi.PoiTypes registerBlockStates(Lnet/minecraft/core/Holder;Ljava/util/Set;)V",
    "public net.minecraft.world.food.FoodData *",
    "public net.minecraft.world.item.Item getPlayerPOVHitResult(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/ClipContext$Fluid;)Lnet/minecraft/world/phys/BlockHitResult;",
    "public net.minecraft.world.level.levelgen.structure.pools.StructureTemplatePool templates",
    "public-f net.minecraft.world.item.crafting.RecipeManager RECIPE_PROPERTY_SETS",
    "public-f net.minecraft.world.level.levelgen.structure.pools.StructureTemplatePool rawTemplates",
})

TAN_MIXINS: frozenset[str] = frozenset({
    "toughasnails.mixins.json",
    "toughasnails.neoforge.mixins.json",
})


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def strip_toml_toughasnails(raw_text: str) -> str:
    """Remove [[mixins]]/[[mods]]/[[dependencies.toughasnails]] blocks for toughasnails."""
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    blocks: list[list[str]] = []
    cur: list[str] = []
    for line in lines:
        if line.strip().startswith("[["):
            if cur:
                blocks.append(cur)
            cur = [line]
        else:
            cur.append(line)
    if cur:
        blocks.append(cur)

    kept: list[list[str]] = []
    for blk in blocks:
        header = blk[0].strip()
        body = "\n".join(blk)
        if header == "[[dependencies.toughasnails]]":
            continue
        if header == "[[mods]]" and re.search(r'(?m)^\s*modId\s*=\s*"toughasnails"\s*$', body):
            continue
        if header == "[[mixins]]" and any(f'"{m}"' in body for m in TAN_MIXINS):
            continue
        kept.append(blk)

    out = "\n".join("\n".join(b).rstrip() for b in kept).rstrip() + "\n"
    # Validate round-trip TOML & exact preserved modIds
    parsed = tomllib.loads(out)
    mids = {m.get("modId") for m in parsed.get("mods", []) if isinstance(m, dict)}
    if "toughasnails" in mids:
        raise RuntimeError("toughasnails still present in neoforge.mods.toml after strip")
    if not {"glitchcore", "sereneseasons", "biomesoplenty"}.issubset(mids):
        raise RuntimeError(f"Expected glitchcore/sereneseasons/biomesoplenty in TOML, got {sorted(mids)}")
    return out


def strip_at_toughasnails(raw_text: str) -> str:
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    out = [l for l in lines if l.strip() not in TAN_ONLY_AT_LINES]
    return "\n".join(out).rstrip() + "\n"


def is_tan_tag_value(val: object) -> bool:
    if isinstance(val, str):
        return val.startswith(("toughasnails:", "#toughasnails:"))
    if isinstance(val, dict):
        vid = val.get("id")
        return isinstance(vid, str) and vid.startswith(("toughasnails:", "#toughasnails:"))
    return False


def process_jar(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"[v21-strip-tan] ERROR: file not found: {jar_path}", file=sys.stderr)
        return 2

    removals: set[str] = set()
    replacements: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        toml_path = "META-INF/neoforge.mods.toml"
        if toml_path not in names:
            print(f"[v21-strip-tan] ERROR: missing {toml_path} in {jar_path.name}", file=sys.stderr)
            return 2
        toml_raw = zf.read(toml_path).decode("utf-8-sig")
        td = tomllib.loads(toml_raw)
        mids = {m.get("modId") for m in td.get("mods", []) if isinstance(m, dict)}
        if not {"glitchcore", "sereneseasons", "biomesoplenty"}.issubset(mids):
            print(f"[v21-strip-tan] ERROR: unexpected modIds in {jar_path.name}: {sorted(mids)}", file=sys.stderr)
            return 2

        # 1. Remove every path containing toughasnails
        for n in sorted(names):
            if "toughasnails" in n.lower():
                removals.add(n)

        # 2. Strip TOML blocks
        new_toml = strip_toml_toughasnails(toml_raw)
        if new_toml != toml_raw.replace("\r\n", "\n"):
            replacements[toml_path] = new_toml.encode("utf-8")

        # 3. Strip TAN-only AT rules
        at_path = "META-INF/accesstransformer.cfg"
        if at_path in names:
            at_raw = zf.read(at_path).decode("utf-8", "replace")
            new_at = strip_at_toughasnails(at_raw)
            if new_at != at_raw.replace("\r\n", "\n"):
                replacements[at_path] = new_at.encode("utf-8")

        # 4. Clean toughasnails values from merged data/*/tags/**/*.json
        for n in sorted(names):
            if n in removals or not (n.startswith("data/") and "/tags/" in n and n.endswith(".json")):
                continue
            raw = zf.read(n)
            if b"toughasnails:" not in raw:
                continue
            obj = json.loads(raw.decode("utf-8-sig"))
            if isinstance(obj, dict) and isinstance(obj.get("values"), list):
                new_vals = [v for v in obj["values"] if not is_tan_tag_value(v)]
                if len(new_vals) != len(obj["values"]):
                    if not new_vals:
                        removals.add(n)
                    else:
                        obj["values"] = new_vals
                        replacements[n] = dump_json(obj)

    if not removals and not replacements:
        print(f"[v21-strip-tan] {jar_path.name}: OK (0 toughasnails entries)")
        return 0

    if not apply:
        print(f"[v21-strip-tan] {jar_path.name}: PENDING (-{len(removals)} entries, {len(replacements)} modified)")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".v21_strip_tan_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                fn = info.filename
                if SIG_RE.match(fn) or fn in removals or fn in seen:
                    continue
                seen.add(fn)
                if info.is_dir():
                    zi = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                    zi.external_attr = info.external_attr
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"", compress_type=zipfile.ZIP_STORED)
                    expected.append((fn, 0, 0))
                    continue
                data = replacements[fn] if fn in replacements else zin.read(fn)
                stored = fn.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                dt = ENTRY_TIME if fn in replacements else (info.date_time or ENTRY_TIME)
                zi = zipfile.ZipInfo(fn, date_time=dt)
                zi.external_attr = info.external_attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((fn, len(data), zlib.crc32(data) & 0xFFFFFFFF))

        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError(f"testzip failed on {out_path}")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError(f"entry verification mismatch on {out_path}")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass

    print(f"[v21-strip-tan] {jar_path.name}: PATCHED (-{len(removals)} entries, {len(replacements)} modified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Strip Tough As Nails from GlitchCore-Suite-26.4.jar")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if toughasnails is still present (exit 1 if pending)")
    mode.add_argument("--apply", action="store_true", help="Strip toughasnails deterministically in place")
    parser.add_argument("jar", type=Path, help="Path to GlitchCore-Suite-26.4.jar")
    args = parser.parse_args(argv)
    return process_jar(args.jar, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
