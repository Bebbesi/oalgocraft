#!/usr/bin/env python3
"""
Idempotent asset patcher fixing broken/legacy model parent references in:
- VS2-Suite-26.4.jar: 3 actively referenced test_wing/test_flap models with
  malformed Blockbench parent "valkyrienskies" -> "minecraft:block/block".
- Quark-Suite-26.4.jar: 8 azalea/blossom door models using legacy MC 1.18
  parent names (door_bottom/_rh, door_top/_rh) -> door_bottom_left/_right,
  door_top_left/_right.

Preserves all META-INF/jarjar/*.jar entries as ZIP_STORED and validates every
rewritten JSON and zip CRC (testzip() is None).

Usage:
    python port/tools/patch_swarm_v23_missing_parent_models_26_4.py --check <jar>
    python port/tools/patch_swarm_v23_missing_parent_models_26_4.py --apply <jar>
    python port/tools/patch_swarm_v23_missing_parent_models_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile

VS2_TARGETS: dict[str, tuple[str, str]] = {
    "assets/valkyrienskies/models/block/test_wing.json": ("valkyrienskies", "minecraft:block/block"),
    "assets/valkyrienskies/models/item/test_flap.json": ("valkyrienskies", "minecraft:block/block"),
    "assets/valkyrienskies/models/item/test_wing.json": ("valkyrienskies", "minecraft:block/block"),
}

QUARK_TARGETS: dict[str, tuple[str, str]] = {
    "assets/quark/models/block/azalea_door_bottom.json": ("minecraft:block/door_bottom", "minecraft:block/door_bottom_left"),
    "assets/quark/models/block/azalea_door_bottom_hinge.json": ("minecraft:block/door_bottom_rh", "minecraft:block/door_bottom_right"),
    "assets/quark/models/block/azalea_door_top.json": ("minecraft:block/door_top", "minecraft:block/door_top_left"),
    "assets/quark/models/block/azalea_door_top_hinge.json": ("minecraft:block/door_top_rh", "minecraft:block/door_top_right"),
    "assets/quark/models/block/blossom_door_bottom.json": ("minecraft:block/door_bottom", "minecraft:block/door_bottom_left"),
    "assets/quark/models/block/blossom_door_bottom_hinge.json": ("minecraft:block/door_bottom_rh", "minecraft:block/door_bottom_right"),
    "assets/quark/models/block/blossom_door_top.json": ("minecraft:block/door_top", "minecraft:block/door_top_left"),
    "assets/quark/models/block/blossom_door_top_hinge.json": ("minecraft:block/door_top_rh", "minecraft:block/door_top_right"),
}


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def detect_targets(names: set[str]) -> dict[str, tuple[str, str]] | None:
    if all(k in names for k in VS2_TARGETS):
        return VS2_TARGETS
    if all(k in names for k in QUARK_TARGETS):
        return QUARK_TARGETS
    return None


def check_jar(jar_path: str) -> tuple[bool, str, int]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        targets = detect_targets(names)
        if targets is None:
            return False, "no matching VS2-Suite or Quark-Suite target models found", 2

        unpatched = []
        for entry, (old_parent, new_parent) in targets.items():
            data = json.loads(zf.read(entry).decode("utf-8"))
            parent = data.get("parent")
            if parent == new_parent:
                continue
            if parent == old_parent:
                unpatched.append(entry)
            else:
                return False, f"unexpected parent {parent!r} in {entry}", 2

        jij_bad = [
            info.filename
            for info in zf.infolist()
            if is_jij_jar(info.filename) and info.compress_type != zipfile.ZIP_STORED
        ]
        if not unpatched and not jij_bad:
            return True, f"all {len(targets)} model parents patched (JIJ STORED)", 0
        reasons = []
        if unpatched:
            reasons.append(f"{len(unpatched)}/{len(targets)} models need parent fix")
        if jij_bad:
            reasons.append(f"{len(jij_bad)} JIJ entries not ZIP_STORED")
        return False, "; ".join(reasons), 1


def apply_jar(jar_path: str) -> int:
    ok, detail, rc = check_jar(jar_path)
    if rc == 2:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 2
    if ok:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        targets = detect_targets(set(zf.namelist()))
        if targets is None:
            print(f"ERROR: no matching target models in {jar_path}", file=sys.stderr)
            return 2

        overrides: dict[str, bytes] = {}
        for entry, (old_parent, new_parent) in targets.items():
            raw_text = zf.read(entry).decode("utf-8")
            parsed = json.loads(raw_text)
            if parsed.get("parent") == old_parent:
                parsed["parent"] = new_parent
                new_text = json.dumps(parsed, indent=2) + "\n"
                # Re-parse to guarantee 100% valid JSON
                assert json.loads(new_text)["parent"] == new_parent
                overrides[entry] = new_text.encode("utf-8")

        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix=".parent_models_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
        )
        os.close(tmp_fd)
        try:
            with zipfile.ZipFile(tmp_path, "w") as out_zf:
                for info in zf.infolist():
                    data = overrides.get(info.filename)
                    if data is None:
                        data = zf.read(info.filename)
                    new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                    new_info.external_attr = info.external_attr
                    if is_jij_jar(info.filename) or info.filename.endswith("/"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    out_zf.writestr(new_info, data)
            with zipfile.ZipFile(tmp_path, "r") as verify_zf:
                bad = verify_zf.testzip()
                if bad is not None:
                    raise RuntimeError(f"testzip failed on {bad}")
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    try:
        os.replace(tmp_path, jar_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    ok_after, detail_after, _ = check_jar(jar_path)
    if not ok_after:
        print(f"ERROR: post-apply check failed: {detail_after}", file=sys.stderr)
        return 1
    print(f"APPLIED: {jar_path} ({detail_after})")
    return 0


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="parent_models_selftest_") as td:
        w1 = os.path.join(td, "j1.jar")
        w2 = os.path.join(td, "j2.jar")
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)

        _, _, rc_before = check_jar(w1)
        rc_a1 = apply_jar(w1)
        ok_after, _, rc_after = check_jar(w1)
        h1 = sha256_file(w1)

        rc_a2 = apply_jar(w1)
        h1_idem = sha256_file(w1)

        rc_b1 = apply_jar(w2)
        h2 = sha256_file(w2)

        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()

        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and rc_after == 0 and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST ({os.path.basename(jar_path)}): BEFORE={rc_before} APPLY1={rc_a1} "
            f"AFTER={rc_after} APPLY2={rc_a2} IDEM={idem} DET={det} NEG=rc{rc_neg} "
            f"TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix broken/legacy model parents in VS2-Suite & Quark-Suite.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", help="Path to VS2-Suite-26.4.jar or Quark-Suite-26.4.jar")
    args = parser.parse_args()

    if args.check:
        ok, detail, rc = check_jar(args.jar)
        print(f"{'PATCHED' if ok else 'UNPATCHED'}: {args.jar} ({detail})")
        return rc
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
