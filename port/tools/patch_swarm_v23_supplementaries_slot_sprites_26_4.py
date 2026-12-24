#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Supplementaries missing GUI slot sprites (#3556).

Root cause:
- `net.mehvahdjukaar.supplementaries.reg.ModTextures` (`NOTICE_BOARD_SLOT_ICONS`,
  `PULLEY_SLOT_ICONS`) references `supplementaries:item/gui_slots/empty_slot_*` as
  MC 26.4 GUI atlas sprites (`AbstractContainerScreen.renderSlot()` -> `GuiGraphics.blitSprite()`),
  which resolve under `assets/supplementaries/textures/gui/sprites/item/gui_slots/`.
- While `moonlight` already moved its 4 `empty_slot_*.png` into
  `assets/moonlight/textures/gui/sprites/item/gui_slots/`, all 12 `supplementaries` slot icons
  were still only under `assets/supplementaries/textures/item/gui_slots/`, causing purple/black
  missing-texture icons in the Notice Board (and Pulley) GUIs.

Fix (`Supplementaries-Suite-26.4.jar`, `merged-suites-v4`):
- Copies every `assets/supplementaries/textures/item/gui_slots/empty_slot_*.png` (and any
  matching `.mcmeta`) into `assets/supplementaries/textures/gui/sprites/item/gui_slots/` while
  keeping the original textures intact.
- Preserves `ZIP_STORED` on all nested `.jar` entries and uses fixed timestamps for deterministic
  output.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SRC_PREFIX = "assets/supplementaries/textures/item/gui_slots/"
DST_PREFIX = "assets/supplementaries/textures/gui/sprites/item/gui_slots/"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def find_source_sprites(zf: zipfile.ZipFile) -> list[str]:
    sprites = sorted(
        n
        for n in zf.namelist()
        if n.startswith(SRC_PREFIX)
        and Path(n).name.startswith("empty_slot_")
        and (n.endswith(".png") or n.endswith(".png.mcmeta"))
    )
    if not sprites:
        raise RuntimeError(f"No source sprites found under {SRC_PREFIX}")
    return sprites


def check_jar(jar_path: Path) -> tuple[str, int, int]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        sources = find_source_sprites(zf)
        missing = 0
        mismatch = 0
        for src in sources:
            dst = DST_PREFIX + src[len(SRC_PREFIX):]
            if dst not in names:
                missing += 1
            elif zf.read(dst) != zf.read(src):
                mismatch += 1
    if missing == 0 and mismatch == 0:
        return "PATCHED", len(sources), 0
    return "NEEDS_PATCH", len(sources), missing + mismatch


def apply_jar(jar_path: Path) -> tuple[str, int]:
    status, total, _ = check_jar(jar_path)
    if status == "PATCHED":
        return "ALREADY_PATCHED", total

    to_add: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for src in find_source_sprites(zf):
            dst = DST_PREFIX + src[len(SRC_PREFIX):]
            to_add[dst] = zf.read(src)

    tmp_jar = jar_path.with_suffix(".jar.tmp")
    written = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            data = to_add.get(info.filename, zin.read(info.filename))
            written.add(info.filename)
            new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
            new_info.compress_type = (
                zipfile.ZIP_STORED if info.filename.endswith(".jar") else info.compress_type
            )
            new_info.external_attr = info.external_attr
            if info.filename in to_add:
                new_info.date_time = FIXED_ZIP_TIME
            zout.writestr(new_info, data)
        for name in sorted(to_add):
            if name not in written:
                new_info = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, to_add[name])

    bad, bad_jij = verify_jar_integrity(tmp_jar)
    if bad is not None or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity check failed: testzip={bad}, bad_jij={bad_jij}")

    os.replace(tmp_jar, jar_path)
    return "PATCHED", total


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="supp_slots_selftest_") as td:
        wd = Path(td)
        s1 = wd / "copy1.jar"
        s2 = wd / "copy2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        r1, total = apply_jar(s1)
        h1 = sha256_file(s1)
        r1_idem, _ = apply_jar(s1)
        h1_idem = sha256_file(s1)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)

        apply_jar(s2)
        h2 = sha256_file(s2)
        det = h1 == h2

        st, _, diff = check_jar(s1)
        bad, bad_jij = verify_jar_integrity(s1)

        # Negative test: JAR missing source sprites must fail cleanly
        neg_jar = wd / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg_jar)
        except RuntimeError:
            neg_ok = True

        print(
            f"SELF_TEST r1={r1} sprites={total} check={st} diff={diff} "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and st == "PATCHED" and diff == 0 and bad is None and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.self_test:
        self_test(args.jar)
        return 0

    if args.check:
        st, total, diff = check_jar(args.jar)
        print(f"CHECK {args.jar.name}: {st} (sprites={total}, diff={diff})")
        return 0 if st == "PATCHED" else 1

    res, total = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {res} (sprites={total}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
