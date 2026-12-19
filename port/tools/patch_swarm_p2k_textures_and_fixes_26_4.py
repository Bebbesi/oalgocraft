#!/usr/bin/env python3
"""Swarm Phase 2k-2 Texture, model, mcmeta, and Quark lang fixes for MC 26.4.

Deterministic, idempotent, stdlib-only --apply / --check script.
Verifies every rewritten jar with ZipFile.testzip(), 0 duplicate entries, and
exact (file_size, CRC32, compress_type) metadata preservation before atomic replace.

Fixes applied (12 jars):
  1. Immersive-Vehicles-26.4-24.0.0.jar:
       - assets/mts/textures/guis/brewer.png: strip duplicate bad-CRC iCCP chunk (lossless).
  2. buildinggadgets2-26.4.0.1.jar:
       - assets/buildinggadgets2/textures/item/construction_paste_container_creative.png:
         strip duplicate bad-CRC iCCP chunk (lossless).
  3. createdieselgenerators-1.21.1-1.3.16.jar:
       - 13x assets/createdieselgenerators/textures/item/lighter*_ignited.png.mcmeta:
         frametime 1.5 -> 2 (int).
  4. Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
       - assets/avaritia/textures/entity/infinity_trident_model.png.mcmeta:
         drop out-of-bounds frame index 1 (PNG is 32x32, 1 frame).
  5. amendments-26.1.2-3.1.1-neoforge.jar:
       - 5x assets/amendments/models/block/signs/sign_{0,1,2,3,wall}.json:
         replace unused parent "minecraft:block/cube_top" with "minecraft:block/block"
         (eliminates all 596 TextureSlots$Resolver WARN while preserving display/elements).
  6. create_power_loader-2.0.5-mc1.21.1.jar:
       - models/block/{brass,andesite}_chunk_loader/item.json:
         "axis" -> "create:block/axis", "axis_top" -> "create:block/axis_top".
  7. createaddition-1.7.3.jar:
       - models/block/electric_pump/item.json: "#missing" -> "#0".
  8. environmental-26.4-5.1.0.jar:
       - models/item/tall_cattail.json: cattail_tall_top -> cattail_head (exists in jar).
  9. malum-26.4-1.8.2.jar:
       - add missing "particle" texture ref to runewood_obelisk (#0),
         spirit_catalyzer (#catalyzer), spirit_crucible (#1).
 10. Titanium-Suite-26.4.jar:
       - industrialforegoing:models/item/infinity_drill.json: add "particle": "#main".
       - industrialforegoing:models/block/catears.{json,mtl}: bind #catears -> existing PNG.
 11. ntgl-26.4-3.1.8.jar:
       - add items/ and models/item/ JSONs for 3 existing PNGs:
         specialised_grip, hammer_stone, hammer_diamond.
 12. oalgocraft-core-1.0.0-mc26.4.jar:
       - assets/minecraft/atlases/blocks.json: add single source minecraft:entity/chest/normal
         aliased as sprite oalgocraft:entity/chest_normal (fixes artifacts:item/mimic_spawn_egg
         missing sprite on blocks atlas without colliding with vanilla chests atlas).
       - assets/quark/lang/en_us.json: 13 missing item.quark.hollow_* keys.
       - assets/quark/lang/it_it.json: 13 missing item.quark.hollow_* keys +
         block.quark.hollow_cherry_log (typo fix for hollow_ciliegio_log).
     (--emit-sources mirrors the 3 oalgocraft-core files into port/mods-src/.)

Skipped intentionally (no valid source asset / upstream corrupt):
  - pneumaticcraft electrostatic_compressor.png (upstream bad CRC + corrupt zlib IDAT)
  - mcwwindows:window_bar, buzzier_bees:glazed_ham (no PNG in jar)
  - 29 other ModelManager item models (no PNG in jar)
  - 7 ModelDiscovery mod-specific/builtin parents
  - 5 orphan .mcmeta files without PNG (inert) and 7 64x32 anim_h_not_div_w (mod intent)

Usage:
  python -B port/tools/patch_swarm_p2k_textures_and_fixes_26_4.py --apply <mods_dir>
  python -B port/tools/patch_swarm_p2k_textures_and_fixes_26_4.py --check <mods_dir>
  python -B port/tools/patch_swarm_p2k_textures_and_fixes_26_4.py --emit-sources <core_resources_dir>
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
PNG_SIG = b"\x89PNG\r\n\x1a\n"
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)


def _json_bytes(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


QUARK_EN_LANG: dict[str, str] = {
    "item.quark.hollow_acacia_log": "Hollow Acacia Log",
    "item.quark.hollow_ancient_log": "Hollow Ashen Log",
    "item.quark.hollow_azalea_log": "Hollow Azalea Log",
    "item.quark.hollow_birch_log": "Hollow Birch Log",
    "item.quark.hollow_blossom_log": "Hollow Trumpet Log",
    "item.quark.hollow_cherry_log": "Hollow Cherry Log",
    "item.quark.hollow_crimson_stem": "Hollow Crimson Stem",
    "item.quark.hollow_dark_oak_log": "Hollow Dark Oak Log",
    "item.quark.hollow_jungle_log": "Hollow Jungle Log",
    "item.quark.hollow_mangrove_log": "Hollow Mangrove Log",
    "item.quark.hollow_oak_log": "Hollow Oak Log",
    "item.quark.hollow_spruce_log": "Hollow Spruce Log",
    "item.quark.hollow_warped_stem": "Hollow Warped Stem",
}

QUARK_IT_LANG: dict[str, str] = {
    "block.quark.hollow_cherry_log": "Tronco cavo di ciliegio",
    "item.quark.hollow_acacia_log": "Tronco cavo di acacia",
    "item.quark.hollow_ancient_log": "Tronco cavo antico",
    "item.quark.hollow_azalea_log": "Tronco cavo di azalea",
    "item.quark.hollow_birch_log": "Tronco cavo di betulla",
    "item.quark.hollow_blossom_log": "Tronco cavo di fiore",
    "item.quark.hollow_cherry_log": "Tronco cavo di ciliegio",
    "item.quark.hollow_crimson_stem": "Tronco cavo cremisi",
    "item.quark.hollow_dark_oak_log": "Tronco cavo di quercia scura",
    "item.quark.hollow_jungle_log": "Tronco cavo della giungla",
    "item.quark.hollow_mangrove_log": "Tronco cavo di mangrovia",
    "item.quark.hollow_oak_log": "Tronco cavo di quercia",
    "item.quark.hollow_spruce_log": "Tronco cavo di abete",
    "item.quark.hollow_warped_stem": "Tronco cavo distorto",
}

CORE_NEW_ASSETS: dict[str, bytes] = {
    "assets/minecraft/atlases/blocks.json": _json_bytes(
        {
            "sources": [
                {
                    "type": "minecraft:single",
                    "resource": "minecraft:entity/chest/normal",
                    "sprite": "oalgocraft:entity/chest_normal",
                },
            ]
        }
    ),
    "assets/minecraft/atlases/items.json": _json_bytes(
        {
            "sources": [
                {"type": "minecraft:single", "resource": "ntgl:weapons/hammer/hammer_stone"},
                {"type": "minecraft:single", "resource": "ntgl:weapons/hammer/hammer_diamond"},
            ]
        }
    ),
    "assets/quark/lang/en_us.json": _json_bytes(QUARK_EN_LANG),
    "assets/quark/lang/it_it.json": _json_bytes(QUARK_IT_LANG),
}

NTGL_NEW_ITEMS: dict[str, str] = {
    "specialised_grip": "ntgl:item/specialised_grip",
    "hammer_stone": "ntgl:weapons/hammer/hammer_stone",
    "hammer_diamond": "ntgl:weapons/hammer/hammer_diamond",
}


class PatchError(Exception):
    pass


def strip_bad_crc_iccp(data: bytes) -> tuple[bytes, bool]:
    """Remove only iCCP chunks whose CRC does not match; keep all other chunks verbatim."""
    if not data.startswith(PNG_SIG):
        raise PatchError("Not a PNG file")
    out = bytearray(PNG_SIG)
    pos = 8
    removed = False
    while pos < len(data):
        if pos + 8 > len(data):
            raise PatchError("Truncated PNG chunk header")
        ln, tag = struct.unpack(">I4s", data[pos : pos + 8])
        end = pos + 12 + ln
        if end > len(data):
            raise PatchError("Truncated PNG chunk body")
        chunk_data = data[pos + 8 : pos + 8 + ln]
        file_crc = struct.unpack(">I", data[pos + 8 + ln : end])[0]
        calc_crc = zlib.crc32(tag + chunk_data) & 0xFFFFFFFF
        if tag == b"iCCP" and file_crc != calc_crc:
            removed = True
        else:
            out.extend(data[pos:end])
        pos = end
    if removed:
        # Sanity-check every remaining chunk CRC and IDAT decompression
        p = 8
        idat = bytearray()
        while p < len(out):
            ln, tag = struct.unpack(">I4s", out[p : p + 8])
            cdata = bytes(out[p + 8 : p + 8 + ln])
            crc = struct.unpack(">I", out[p + 8 + ln : p + 12 + ln])[0]
            if (zlib.crc32(tag + cdata) & 0xFFFFFFFF) != crc:
                raise PatchError(f"Bad CRC remains on {tag!r} after stripping iCCP")
            if tag == b"IDAT":
                idat.extend(cdata)
            p += 12 + ln
        zlib.decompress(bytes(idat))
    return bytes(out), removed


def patch_json_text(raw: bytes, fn) -> tuple[bytes, bool]:
    text = raw.decode("utf-8")
    obj = json.loads(text)
    changed = fn(obj)
    if not changed:
        return raw, False
    return _json_bytes(obj), True


def compute_updates(jar_name: str, zf: zipfile.ZipFile) -> dict[str, bytes]:
    names = set(zf.namelist())
    updates: dict[str, bytes] = {}

    if jar_name == "Immersive-Vehicles-26.4-24.0.0.jar":
        p = "assets/mts/textures/guis/brewer.png"
        new_b, ch = strip_bad_crc_iccp(zf.read(p))
        if ch:
            updates[p] = new_b

    elif jar_name == "buildinggadgets2-26.4.0.1.jar":
        p = "assets/buildinggadgets2/textures/item/construction_paste_container_creative.png"
        new_b, ch = strip_bad_crc_iccp(zf.read(p))
        if ch:
            updates[p] = new_b

    elif jar_name == "createdieselgenerators-1.21.1-1.3.16.jar":
        for p in sorted(names):
            if p.startswith("assets/createdieselgenerators/textures/item/") and p.endswith("_ignited.png.mcmeta"):
                def fix_ft(obj: dict) -> bool:
                    anim = obj.get("animation")
                    if isinstance(anim, dict) and anim.get("frametime") == 1.5:
                        anim["frametime"] = 2
                        return True
                    return False
                nb, ch = patch_json_text(zf.read(p), fix_ft)
                if ch:
                    updates[p] = nb

    elif jar_name == "Re-Avaritia-neoforge-26.4-1.4.4-release.jar":
        p = "assets/avaritia/textures/entity/infinity_trident_model.png.mcmeta"
        def fix_frames(obj: dict) -> bool:
            anim = obj.get("animation")
            if not isinstance(anim, dict) or not isinstance(anim.get("frames"), list):
                return False
            kept = [f for f in anim["frames"] if not (isinstance(f, dict) and f.get("index", 0) >= 1)]
            if len(kept) != len(anim["frames"]):
                anim["frames"] = kept
                return True
            return False
        nb, ch = patch_json_text(zf.read(p), fix_frames)
        if ch:
            updates[p] = nb

    elif jar_name == "amendments-26.1.2-3.1.1-neoforge.jar":
        for sign in ("sign_0", "sign_1", "sign_2", "sign_3", "sign_wall"):
            p = f"assets/amendments/models/block/signs/{sign}.json"
            def fix_parent(obj: dict) -> bool:
                if obj.get("parent") in ("minecraft:block/cube_top", "block/cube_top"):
                    obj["parent"] = "minecraft:block/block"
                    return True
                return False
            nb, ch = patch_json_text(zf.read(p), fix_parent)
            if ch:
                updates[p] = nb

    elif jar_name == "create_power_loader-2.0.5-mc1.21.1.jar":
        for kind in ("brass_chunk_loader", "andesite_chunk_loader"):
            p = f"assets/create_power_loader/models/block/{kind}/item.json"
            def fix_axis(obj: dict) -> bool:
                tex = obj.get("textures")
                if not isinstance(tex, dict):
                    return False
                c = False
                for k, v in list(tex.items()):
                    if v == "axis":
                        tex[k] = "create:block/axis"
                        c = True
                    elif v == "axis_top":
                        tex[k] = "create:block/axis_top"
                        c = True
                return c
            nb, ch = patch_json_text(zf.read(p), fix_axis)
            if ch:
                updates[p] = nb

    elif jar_name == "createaddition-1.7.3.jar":
        p = "assets/createaddition/models/block/electric_pump/item.json"
        raw = zf.read(p).decode("utf-8")
        if '"#missing"' in raw:
            updates[p] = raw.replace('"#missing"', '"#0"').encode("utf-8")

    elif jar_name == "environmental-26.4-5.1.0.jar":
        p = "assets/environmental/models/item/tall_cattail.json"
        def fix_cattail(obj: dict) -> bool:
            tex = obj.get("textures")
            if isinstance(tex, dict) and tex.get("layer0") == "environmental:block/cattail_tall_top":
                tex["layer0"] = "environmental:block/cattail_head"
                return True
            return False
        nb, ch = patch_json_text(zf.read(p), fix_cattail)
        if ch:
            updates[p] = nb

    elif jar_name == "malum-26.4-1.8.2.jar":
        mapping = {
            "assets/malum/models/item/runewood_obelisk.json": "#0",
            "assets/malum/models/item/spirit_catalyzer.json": "#catalyzer",
            "assets/malum/models/item/spirit_crucible.json": "#1",
        }
        for p, ref in mapping.items():
            def add_part(obj: dict, r: str = ref) -> bool:
                tex = obj.get("textures")
                if isinstance(tex, dict) and "particle" not in tex:
                    tex["particle"] = r
                    return True
                return False
            nb, ch = patch_json_text(zf.read(p), add_part)
            if ch:
                updates[p] = nb

    elif jar_name == "Titanium-Suite-26.4.jar":
        p1 = "assets/industrialforegoing/models/item/infinity_drill.json"
        def add_drill_part(obj: dict) -> bool:
            tex = obj.get("textures")
            if isinstance(tex, dict) and "particle" not in tex:
                tex["particle"] = "#main"
                return True
            return False
        nb, ch = patch_json_text(zf.read(p1), add_drill_part)
        if ch:
            updates[p1] = nb

        p2 = "assets/industrialforegoing/models/block/catears.json"
        def add_catears_tex(obj: dict) -> bool:
            tex = obj.get("textures")
            if isinstance(tex, dict) and tex.get("catears") != "industrialforegoing:block/catears":
                tex["catears"] = "industrialforegoing:block/catears"
                return True
            return False
        nb, ch = patch_json_text(zf.read(p2), add_catears_tex)
        if ch:
            updates[p2] = nb

        p3 = "assets/industrialforegoing/models/block/catears.mtl"
        mtl = zf.read(p3).decode("utf-8")
        if "map_Kd industrialforegoing:block/catears" in mtl:
            updates[p3] = mtl.replace(
                "map_Kd industrialforegoing:block/catears", "map_Kd #catears"
            ).encode("utf-8")

    elif jar_name == "ntgl-26.4-3.1.8.jar":
        for item_id, tex_ref in NTGL_NEW_ITEMS.items():
            ip = f"assets/ntgl/items/{item_id}.json"
            mp = f"assets/ntgl/models/item/{item_id}.json"
            id_bytes = _json_bytes({"model": {"type": "minecraft:model", "model": f"ntgl:item/{item_id}"}})
            md_bytes = _json_bytes({"parent": "minecraft:item/generated", "textures": {"layer0": tex_ref}})
            if ip not in names or zf.read(ip) != id_bytes:
                updates[ip] = id_bytes
            if mp not in names or zf.read(mp) != md_bytes:
                updates[mp] = md_bytes

    elif jar_name == "oalgocraft-core-1.0.0-mc26.4.jar":
        for p, data in CORE_NEW_ASSETS.items():
            if p not in names or zf.read(p) != data:
                updates[p] = data

    return updates


TARGET_JARS: tuple[str, ...] = (
    "Immersive-Vehicles-26.4-24.0.0.jar",
    "buildinggadgets2-26.4.0.1.jar",
    "createdieselgenerators-1.21.1-1.3.16.jar",
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
    "amendments-26.1.2-3.1.1-neoforge.jar",
    "create_power_loader-2.0.5-mc1.21.1.jar",
    "createaddition-1.7.3.jar",
    "environmental-26.4-5.1.0.jar",
    "malum-26.4-1.8.2.jar",
    "Titanium-Suite-26.4.jar",
    "ntgl-26.4-3.1.8.jar",
    "oalgocraft-core-1.0.0-mc26.4.jar",
)


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last: Exception | None = None
    for i in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except (PermissionError, OSError) as exc:
            last = exc
            if i + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path.name}: {last}") from last


def write_and_verify_jar(jar_path: Path, updates: dict[str, bytes]) -> tuple[int, int]:
    orig_size = jar_path.stat().st_size
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        expected: dict[str, tuple[int, int, int]] = {}
        with zipfile.ZipFile(jar_path, "r") as src, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as dst:
            written = set()
            for zi in src.infolist():
                fn = zi.filename
                if fn in updates:
                    data = updates[fn]
                    ct = zipfile.ZIP_DEFLATED
                    ni = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                    ni.compress_type = ct
                    ni.external_attr = zi.external_attr or (0o644 << 16)
                    dst.writestr(ni, data, compress_type=ct, compresslevel=DEFLATE_LEVEL)
                    written.add(fn)
                else:
                    data = src.read(fn)
                    ct = zi.compress_type
                    ni = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    ni.compress_type = ct
                    ni.external_attr = zi.external_attr
                    ni.create_system = zi.create_system
                    ni.comment = zi.comment
                    ni.extra = zi.extra
                    dst.writestr(
                        ni, data, compress_type=ct,
                        compresslevel=DEFLATE_LEVEL if ct == zipfile.ZIP_DEFLATED else None,
                    )
                expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, ct)
            for fn in sorted(set(updates) - written):
                data = updates[fn]
                ni = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                ni.compress_type = zipfile.ZIP_DEFLATED
                ni.external_attr = 0o644 << 16
                dst.writestr(ni, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp_path, "r") as vzf:
            bad = vzf.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt ZIP entry after rewrite: {jar_path.name}::{bad}")
            infos = vzf.infolist()
            if len(infos) != len({i.filename for i in infos}):
                raise PatchError(f"Duplicate entries in {jar_path.name}")
            if {i.filename for i in infos} != set(expected):
                raise PatchError(f"Entry set mismatch in {jar_path.name}")
            for fn, exp in expected.items():
                vi = vzf.getinfo(fn)
                if (vi.file_size, vi.CRC, vi.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch {jar_path.name}::{fn}")
        new_size = tmp_path.stat().st_size
        atomic_replace(tmp_path, jar_path)
        return orig_size, new_size
    finally:
        tmp_path.unlink(missing_ok=True)


def emit_sources(root: Path) -> int:
    changed = 0
    for name, data in CORE_NEW_ASSETS.items():
        dst = root / name
        if dst.is_file() and dst.read_bytes() == data:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        changed += 1
    print(f"emit-sources: {changed} file(s) written under {root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2k texture/model/mcmeta/lang patcher.")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--apply", metavar="MODS_DIR", help="Mods directory to patch.")
    grp.add_argument("--check", metavar="MODS_DIR", help="Mods directory to check.")
    grp.add_argument("--emit-sources", metavar="CORE_RESOURCES_DIR", help="Mirror oalgocraft-core assets.")
    args = parser.parse_args(argv)
    if args.emit_sources:
        return emit_sources(Path(args.emit_sources))

    mods_dir = Path(args.apply if args.apply else args.check)
    apply = bool(args.apply)
    pending = 0
    try:
        for name in TARGET_JARS:
            jp = mods_dir / name
            if not jp.is_file():
                raise PatchError(f"Missing target jar: {jp}")
            with zipfile.ZipFile(jp, "r") as zf:
                sigs = [n for n in zf.namelist() if SIG_RE.match(n)]
                if sigs:
                    raise PatchError(f"Signed jar not supported: {name} ({sigs[0]})")
                updates = compute_updates(name, zf)
            if not updates:
                print(f"[OK] {name}: up to date")
                continue
            pending += 1
            if apply:
                before, after = write_and_verify_jar(jp, updates)
                print(f"[PATCH] {name}: {len(updates)} entr(y/ies), {before:,} -> {after:,} B ({after - before:+,d} B)")
            else:
                print(f"[PENDING] {name}: {len(updates)} entr(y/ies): {', '.join(sorted(updates)[:4])}")
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if apply else "check"
    print(f"P2k-Assets {mode}: {len(TARGET_JARS)} jar(s), {pending} {'patched' if apply else 'pending'}, 0 failed.")
    if not apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
