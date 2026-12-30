#!/usr/bin/env python3
"""Deterministic, idempotent FramedBlocks mixin priority patcher for MapItemSavedData.CODEC.

Fixes runtime ERROR introduced when FramedBlocks is fused into Macaws-Suite-26.4.jar:
  [net.minecraft.world.level.saveddata.maps.MapItemSavedData/]:
    [FramedBlocks] Failed to wrap MapItemSavedData.CODEC, map markers for Framed Item Frames will NOT persist!

Root cause (verified via SpongeMixin 0.17.5 / MixinExtras 0.5.5 bytecode & runtime debug logs):
  - Both `create.mixins.json:MapItemSavedDataMixin` (`create$wrapCodec`) and
    `framedblocks.mixin.json:MixinMapItemSavedData` (`framedblocks$wrapCodec`) use
    MixinExtras `@ModifyExpressionValue` on `RecordCodecBuilder.create(...)` in
    `MapItemSavedData.<clinit>`.
  - `framedblocks$wrapCodec` requires its input to be `instanceof MapCodec.MapCodecCodec`
    and returns another `RecordCodecBuilder.create(...)` (`MapCodec.MapCodecCodec`).
  - `create$wrapCodec` accepts any `Codec<MapItemSavedData>` and returns an anonymous
    `Codec` (`MapItemSavedDataMixin$1`) which is NOT a `MapCodec.MapCodecCodec`.
  - MixinExtras `ModifyExpressionValueInjector.injectValueModifier` calls
    `target.insns.insert(valueNode, insns)` immediately after `RecordCodecBuilder.create`,
    so injection order and runtime execution order are LIFO: the mixin applied LAST
    executes FIRST at runtime.
  - Because both configs had priority `1000` (default), pre-fusion standalone
    `FramedBlocks-12.0.0.jar` happened to load after `Create-Suite-26.4.jar`, so
    FramedBlocks applied second and executed first (succeeding). After fusing
    FramedBlocks into `Macaws-Suite-26.4.jar`, config selection order flipped
    (`framedblocks.mixin.json` before `create.mixins.json`), causing `create$wrapCodec`
    to execute first and break `framedblocks$wrapCodec`'s `instanceof MapCodecCodec`.

Fix (pure JSON, zero bytecode modifications):
  Sets both `"priority": 1100` and `"mixinPriority": 1100` in `framedblocks.mixin.json`
  (SpongeMixin `MixinConfig.initPriority` keeps `priority` and `mixinPriority` separate;
  setting both guarantees config preparation order AND `MixinInfo.priority > 1000`).
  This ensures `MixinMapItemSavedData` always applies after default-`1000` mixins
  (including `create.mixins.json`), so `framedblocks$wrapCodec` executes first on the
  vanilla `MapCodec.MapCodecCodec` and `create$wrapCodec` wraps the result cleanly.
  All 8 other mixins in `framedblocks.mixin.json` are order-independent (`@Invoker`,
  `@Accessor`, duck interfaces, `FramedDoubleStairsBlock`-gated `@WrapOperation`, and
  non-cancellable client cache observers).

Usage:
  py -3.14 port/tools/patch_s70_framedblocks_codec_26_4.py --check <jar_or_mods_dir>
  py -3.14 port/tools/patch_s70_framedblocks_codec_26_4.py --apply <jar_or_mods_dir>

Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

MIXIN_JSON_ENTRY = "framedblocks.mixin.json"
MIXIN_CLASS_ENTRY = "io/github/xfacthd/framedblocks/mixin/MixinMapItemSavedData.class"
EXPECTED_PACKAGE = "io.github.xfacthd.framedblocks.mixin"
EXPECTED_MIXIN_NAME = "MixinMapItemSavedData"
TARGET_PRIORITY = 1100
PREFERRED_JAR_GLOBS = ("FramedBlocks-*.jar", "Macaws-Suite-*.jar")


def _is_exact_int(value: object, expected: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == expected


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    if name.startswith(("META-INF/jarjar/", "META-INF/jars/")) and name.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def _jar_has_framedblocks_mixin(jar_path: Path) -> bool:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            return MIXIN_JSON_ENTRY in names and MIXIN_CLASS_ENTRY in names
    except (zipfile.BadZipFile, OSError):
        return False


def _resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if not target.is_dir():
        raise FileNotFoundError(f"Target not found: {target}")

    checked: set[Path] = set()
    matches: list[Path] = []
    for pattern in PREFERRED_JAR_GLOBS:
        for cand in sorted(target.glob(pattern)):
            if cand.is_file() and cand not in checked:
                checked.add(cand)
                if _jar_has_framedblocks_mixin(cand):
                    matches.append(cand)
    if not matches:
        for cand in sorted(target.glob("*.jar")):
            if cand.is_file() and cand not in checked:
                checked.add(cand)
                if _jar_has_framedblocks_mixin(cand):
                    matches.append(cand)

    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        names = ", ".join(p.name for p in matches)
        raise RuntimeError(
            f"Multiple JARs contain {MIXIN_JSON_ENTRY} in {target}: {names}"
        )
    raise FileNotFoundError(
        f"No JAR containing {MIXIN_JSON_ENTRY} found in {target}"
    )


def _build_updated_json(cfg: dict[str, object]) -> bytes:
    """Insert/update priority and mixinPriority cleanly while preserving key order."""
    out: dict[str, object] = {}
    inserted = False
    for key, val in cfg.items():
        if key in ("priority", "mixinPriority"):
            continue
        out[key] = val
        if key == "compatibilityLevel":
            out["priority"] = TARGET_PRIORITY
            out["mixinPriority"] = TARGET_PRIORITY
            inserted = True
    if not inserted:
        out["priority"] = TARGET_PRIORITY
        out["mixinPriority"] = TARGET_PRIORITY
    return (json.dumps(out, indent=4, ensure_ascii=False) + "\n").encode("utf-8")


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(
                tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise RuntimeError(
                            f"Duplicate ZIP entry in source {jar_path.name}: {zi.filename}"
                        )
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(zi.filename, zi.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def process_jar(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MIXIN_JSON_ENTRY not in names:
            raise RuntimeError(f"{jar_path.name} is missing {MIXIN_JSON_ENTRY}")
        if MIXIN_CLASS_ENTRY not in names:
            raise RuntimeError(f"{jar_path.name} is missing {MIXIN_CLASS_ENTRY}")

        cls_bytes = zf.read(MIXIN_CLASS_ENTRY)
        if b"framedblocks$wrapCodec" not in cls_bytes or b"MapCodec$MapCodecCodec" not in cls_bytes:
            raise RuntimeError(
                f"{jar_path.name}::{MIXIN_CLASS_ENTRY} does not match expected wrapCodec bytecode markers"
            )

        raw_json = zf.read(MIXIN_JSON_ENTRY)
        try:
            cfg = json.loads(raw_json.decode("utf-8-sig"))
        except Exception as exc:
            raise RuntimeError(f"Invalid JSON in {jar_path.name}::{MIXIN_JSON_ENTRY}: {exc}") from exc

        if not isinstance(cfg, dict):
            raise RuntimeError(f"Expected JSON object in {jar_path.name}::{MIXIN_JSON_ENTRY}")
        if cfg.get("package") != EXPECTED_PACKAGE:
            raise RuntimeError(
                f"Unexpected package in {MIXIN_JSON_ENTRY}: {cfg.get('package')!r}"
            )
        mixins = cfg.get("mixins")
        if not isinstance(mixins, list) or EXPECTED_MIXIN_NAME not in mixins:
            raise RuntimeError(
                f"{MIXIN_JSON_ENTRY} does not list {EXPECTED_MIXIN_NAME!r} in 'mixins'"
            )

        cur_prio = cfg.get("priority")
        cur_mixin_prio = cfg.get("mixinPriority")
        already_ok = (
            _is_exact_int(cur_prio, TARGET_PRIORITY)
            and _is_exact_int(cur_mixin_prio, TARGET_PRIORITY)
        )

    if already_ok:
        label = "OK (ALREADY_PATCHED)" if apply else "OK"
        print(
            f"[s70-framed-codec] {jar_path.name}: {label} "
            f"(priority={TARGET_PRIORITY}, mixinPriority={TARGET_PRIORITY})"
        )
        return 0

    if not apply:
        print(
            f"[s70-framed-codec] {jar_path.name}: PENDING "
            f"(priority={cur_prio!r}, mixinPriority={cur_mixin_prio!r} -> {TARGET_PRIORITY})"
        )
        return 1

    updated = _build_updated_json(cfg)
    _rewrite_jar(jar_path, {MIXIN_JSON_ENTRY: updated})
    digest = sha256_file(jar_path)
    print(
        f"[s70-framed-codec] {jar_path.name}: PATCHED "
        f"(priority={TARGET_PRIORITY}, mixinPriority={TARGET_PRIORITY}, sha256={digest})"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check only (no writes)")
    mode.add_argument("--apply", action="store_true", help="Apply idempotently")
    parser.add_argument(
        "target",
        type=Path,
        help="Path to FramedBlocks-12.0.0.jar, fused Macaws-Suite-26.4.jar, or mods directory",
    )
    args = parser.parse_args()

    try:
        jar_path = _resolve_jar(args.target.resolve())
        return process_jar(jar_path, apply=args.apply)
    except Exception as exc:
        print(f"[s70-framed-codec] ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
