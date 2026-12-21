#!/usr/bin/env python3
"""p3r: Fix 5 missing/unstitched Curios slot icons in MC 26.4.

Root cause (verified via javap on Curios-Suite-26.4.jar + 237 JARs):
  CurioSlotWidget.extractWidgetRenderState draws empty slot icons via
  GuiGraphicsExtractor.blitSprite(GuiPipeline.TEXTURED, slot.getNoItemIcon(), x, y, 16, 16),
  which strictly samples from the ``minecraft:gui`` atlas (vanilla ``gui/sprites/`` plus
  Curios ``gui/curios/`` and ``slot/``). It does NOT stitch ``textures/item/``.

  Across all 60 ``data/*/curios/slots/*.json`` in the pack, exactly 5 entries reference
  unstitched ``cataclysm:item/*`` sprites or the removed vanilla
  ``minecraft:item/empty_armor_slot_boots`` sprite:
    1. L_Enders_Cataclysm-26.4-3.33.jar:
       - data/cataclysm/curios/slots/rings.json    -> cataclysm:slot/empty_ring_slot
       - data/cataclysm/curios/slots/waist.json    -> cataclysm:slot/empty_waist_slot
       - data/cataclysm/curios/slots/talisman.json -> cataclysm:slot/empty_talisman_slot
       - data/cataclysm/curios/slots/feet.json     -> curios:slot/empty_feet_slot
       - Copy assets/cataclysm/textures/item/empty_{ring,waist,talisman}_slot.png to BOTH:
         * assets/cataclysm/textures/slot/empty_{ring,waist,talisman}_slot.png
         * assets/cataclysm/textures/gui/sprites/item/empty_{ring,waist,talisman}_slot.png
           (immediate live-server compatibility before next server restart)
    2. LetsDo-Suite-26.4.jar:
       - data/beachparty/curios/slots/feet.json    -> curios:slot/empty_feet_slot
    3. Curios-Suite-26.4.jar:
       - Add assets/minecraft/textures/gui/sprites/item/empty_armor_slot_boots.png
         (copied from assets/curios/textures/slot/empty_feet_slot.png) so clients render
         cleanly even while connected to a server that has not yet restarted.

Usage:
  python -B patch_swarm_p3r_curios_slot_icons_26_4.py --check <mods_dir_or_jar>...
  python -B patch_swarm_p3r_curios_slot_icons_26_4.py --apply <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

CATACLYSM_JAR = "L_Enders_Cataclysm-26.4-3.33.jar"
LETSDO_JAR = "LetsDo-Suite-26.4.jar"
CURIOS_JAR = "Curios-Suite-26.4.jar"

CATACLYSM_ICON_REMAPS = {
    "data/cataclysm/curios/slots/rings.json": "cataclysm:slot/empty_ring_slot",
    "data/cataclysm/curios/slots/waist.json": "cataclysm:slot/empty_waist_slot",
    "data/cataclysm/curios/slots/talisman.json": "cataclysm:slot/empty_talisman_slot",
    "data/cataclysm/curios/slots/feet.json": "curios:slot/empty_feet_slot",
}

CATACLYSM_SPRITE_COPIES = {
    "assets/cataclysm/textures/item/empty_ring_slot.png": (
        "assets/cataclysm/textures/slot/empty_ring_slot.png",
        "assets/cataclysm/textures/gui/sprites/item/empty_ring_slot.png",
    ),
    "assets/cataclysm/textures/item/empty_waist_slot.png": (
        "assets/cataclysm/textures/slot/empty_waist_slot.png",
        "assets/cataclysm/textures/gui/sprites/item/empty_waist_slot.png",
    ),
    "assets/cataclysm/textures/item/empty_talisman_slot.png": (
        "assets/cataclysm/textures/slot/empty_talisman_slot.png",
        "assets/cataclysm/textures/gui/sprites/item/empty_talisman_slot.png",
    ),
}

LETSDO_ICON_REMAPS = {
    "data/beachparty/curios/slots/feet.json": "curios:slot/empty_feet_slot",
}

CURIOS_SRC_BOOTS = "assets/curios/textures/slot/empty_feet_slot.png"
CURIOS_DST_BOOTS = "assets/minecraft/textures/gui/sprites/item/empty_armor_slot_boots.png"


def _compute_slot_json_update(raw: bytes, target_icon: str) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    if data.get("icon") == target_icon:
        return None
    data["icon"] = target_icon
    return (json.dumps(data, indent=2) + "\n").encode("utf-8")


def plan_jar_updates(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    """Return (replacements_or_additions, change_descriptions)."""
    name = jar_path.name
    updates: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if name == CATACLYSM_JAR:
            for slot_path, target_icon in CATACLYSM_ICON_REMAPS.items():
                if slot_path not in names:
                    raise FileNotFoundError(f"{jar_path}: missing {slot_path}")
                new_bytes = _compute_slot_json_update(zf.read(slot_path), target_icon)
                if new_bytes is not None:
                    updates[slot_path] = new_bytes
                    notes.append(f"{slot_path} -> {target_icon}")

            for src_png, dst_paths in CATACLYSM_SPRITE_COPIES.items():
                if src_png not in names:
                    raise FileNotFoundError(f"{jar_path}: missing {src_png}")
                src_bytes = zf.read(src_png)
                for dst_png in dst_paths:
                    if dst_png not in names or zf.read(dst_png) != src_bytes:
                        updates[dst_png] = src_bytes
                        notes.append(f"copy {src_png} -> {dst_png}")

        elif name == LETSDO_JAR:
            for slot_path, target_icon in LETSDO_ICON_REMAPS.items():
                if slot_path not in names:
                    raise FileNotFoundError(f"{jar_path}: missing {slot_path}")
                new_bytes = _compute_slot_json_update(zf.read(slot_path), target_icon)
                if new_bytes is not None:
                    updates[slot_path] = new_bytes
                    notes.append(f"{slot_path} -> {target_icon}")

        elif name == CURIOS_JAR:
            if CURIOS_SRC_BOOTS not in names:
                raise FileNotFoundError(f"{jar_path}: missing {CURIOS_SRC_BOOTS}")
            src_bytes = zf.read(CURIOS_SRC_BOOTS)
            if CURIOS_DST_BOOTS not in names or zf.read(CURIOS_DST_BOOTS) != src_bytes:
                updates[CURIOS_DST_BOOTS] = src_bytes
                notes.append(f"copy {CURIOS_SRC_BOOTS} -> {CURIOS_DST_BOOTS}")

    return updates, notes


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.stem + ".", suffix=".tmp.jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)

                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.flag_bits = info.flag_bits

                keep_stored = (
                    info.is_dir()
                    or info.filename.endswith(".jar")
                    or info.compress_type == zipfile.ZIP_STORED
                )
                if info.filename in updates:
                    out_info.date_time = ENTRY_TIME
                    data = updates[info.filename]
                    if keep_stored:
                        out_info.compress_type = zipfile.ZIP_STORED
                        zout.writestr(out_info, data)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compresslevel=DEFLATE_LEVEL)
                else:
                    data = zin.read(info.filename)
                    if keep_stored:
                        out_info.compress_type = zipfile.ZIP_STORED
                        zout.writestr(out_info, data)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compresslevel=DEFLATE_LEVEL)

            for rel_path in sorted(updates):
                if rel_path in seen:
                    continue
                out_info = zipfile.ZipInfo(rel_path, date_time=ENTRY_TIME)
                out_info.external_attr = 0o644 << 16
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, updates[rel_path], compresslevel=DEFLATE_LEVEL)

        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupted entry in rewritten jar {jar_path.name}: {bad}")

        last_err: Exception | None = None
        for attempt in range(5):
            try:
                os.replace(tmp_path, jar_path)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        if last_err is not None:
            raise last_err
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def collect_target_jars(paths: list[str]) -> list[Path]:
    targets = {CATACLYSM_JAR, LETSDO_JAR, CURIOS_JAR}
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in sorted(targets):
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand)
        elif p.is_file() and p.name in targets and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(p)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Patch 5 missing/unstitched Curios slot icons in MC 26.4.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check whether patches are needed (exit 1 if pending).")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place.")
    parser.add_argument("paths", nargs="+", help="Mods directory or individual JAR paths.")
    args = parser.parse_args(argv)

    jars = collect_target_jars(args.paths)
    if not jars:
        print("ERROR: no target JARs found", file=sys.stderr)
        return 2

    pending = 0
    for jar in jars:
        updates, notes = plan_jar_updates(jar)
        if not updates:
            print(f"[OK] {jar.name}: already up to date")
            continue
        pending += len(updates)
        if args.check:
            print(f"[PENDING] {jar.name}: {len(updates)} change(s)")
            for n in notes:
                print(f"  - {n}")
        else:
            rewrite_jar(jar, updates)
            print(f"[PATCHED] {jar.name}: {len(updates)} change(s)")
            for n in notes:
                print(f"  - {n}")

    if args.check and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
