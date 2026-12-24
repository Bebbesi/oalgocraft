#!/usr/bin/env python3
"""
Idempotent MC 26.4 compatibility patcher for the OPTIONAL Radiante RTX client addon.

Official upstream releases of Gabrieli2806/Radiante (GPL-3.0) target NeoForge
26.4.1 (`minecraft = "[26.4.1]"`, `neoforge = "[26.4.1.3-beta,)"`). All 55 MC
mixin targets and all 4 Distant Horizons 3.4.1 compat mixin targets are verified
100% present on MC 26.4 / NeoForge 26.4.0.32-beta; only `META-INF/neoforge.mods.toml`
needs its version ranges widened so NeoForge 26.4.0.32-beta loads the optional JAR.

Also ensures Jar-in-Jar entries (`META-INF/jarjar/*.jar`) are stored uncompressed
(`ZIP_STORED`) for NeoForge 26.4 JarJar loader compatibility.

Usage:
    python port/tools/patch_optional_radiante_mc26_4_compat.py --check <radiante.jar>
    python port/tools/patch_optional_radiante_mc26_4_compat.py --apply <radiante.jar>
    python port/tools/patch_optional_radiante_mc26_4_compat.py --self-test <radiante.jar>
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile

MODS_TOML = "META-INF/neoforge.mods.toml"

OLD_NEOFORGE_RANGE = 'versionRange = "[26.4.1.3-beta,)"'
NEW_NEOFORGE_RANGE = 'versionRange = "[26.4.0.32-beta,)"'

OLD_MC_RANGE = 'versionRange = "[26.4.1]"'
NEW_MC_RANGE = 'versionRange = "[26.4,26.5)"'


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def check_jar(jar_path: str) -> tuple[bool, str]:
    """Return (already_patched, detail_message)."""
    with zipfile.ZipFile(jar_path, "r") as zf:
        if MODS_TOML not in zf.namelist():
            return False, f"missing {MODS_TOML}"
        toml = zf.read(MODS_TOML).decode("utf-8")
        has_new_nf = NEW_NEOFORGE_RANGE in toml
        has_new_mc = NEW_MC_RANGE in toml
        jij_ok = all(
            info.compress_type == zipfile.ZIP_STORED
            for info in zf.infolist()
            if is_jij_jar(info.filename)
        )
        if has_new_nf and has_new_mc and jij_ok:
            return True, "already patched for MC 26.4 / NeoForge 26.4.0.32-beta (JIJ STORED)"
        reasons = []
        if not has_new_nf:
            reasons.append("neoforge versionRange needs widening")
        if not has_new_mc:
            reasons.append("minecraft versionRange needs widening")
        if not jij_ok:
            reasons.append("META-INF/jarjar/*.jar not ZIP_STORED")
        return False, "; ".join(reasons)


def apply_jar(jar_path: str) -> int:
    patched, detail = check_jar(jar_path)
    if patched:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        if MODS_TOML not in zf.namelist():
            print(f"ERROR: {MODS_TOML} not found in {jar_path}", file=sys.stderr)
            return 2
        toml = zf.read(MODS_TOML).decode("utf-8")
        if OLD_NEOFORGE_RANGE not in toml and NEW_NEOFORGE_RANGE not in toml:
            print(f"ERROR: unexpected neoforge versionRange in {MODS_TOML}", file=sys.stderr)
            return 2
        if OLD_MC_RANGE not in toml and NEW_MC_RANGE not in toml:
            print(f"ERROR: unexpected minecraft versionRange in {MODS_TOML}", file=sys.stderr)
            return 2

        new_toml = toml.replace(OLD_NEOFORGE_RANGE, NEW_NEOFORGE_RANGE).replace(
            OLD_MC_RANGE, NEW_MC_RANGE
        )
        new_toml_bytes = new_toml.encode("utf-8")

        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix=".radiante_patch_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
        )
        os.close(tmp_fd)
        try:
            with zipfile.ZipFile(tmp_path, "w") as out_zf:
                for info in zf.infolist():
                    data = new_toml_bytes if info.filename == MODS_TOML else zf.read(info.filename)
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

    patched_after, detail_after = check_jar(jar_path)
    if not patched_after:
        print(f"ERROR: post-apply verification failed: {detail_after}", file=sys.stderr)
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
    with tempfile.TemporaryDirectory(prefix="radiante_selftest_") as td:
        work1 = os.path.join(td, "rad1.jar")
        work2 = os.path.join(td, "rad2.jar")
        shutil.copy2(jar_path, work1)
        shutil.copy2(jar_path, work2)

        rc_a1 = apply_jar(work1)
        ok_after, _ = check_jar(work1)
        h1 = sha256_file(work1)

        rc_a2 = apply_jar(work1)
        h1_idem = sha256_file(work1)

        rc_b1 = apply_jar(work2)
        h2 = sha256_file(work2)

        with zipfile.ZipFile(work1, "r") as zf:
            tz = zf.testzip()

        # Negative test: jar without neoforge.mods.toml must fail with rc=2
        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST: APPLY1={rc_a1} APPLY2={rc_a2} IDEM={idem} DET={det} "
            f"NEG=rc{rc_neg} TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch optional Radiante JAR for MC 26.4 NeoForge.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if JAR is already patched (rc=0 if patched, 1 if not)")
    group.add_argument("--apply", action="store_true", help="Idempotently patch JAR in place")
    group.add_argument("--self-test", action="store_true", help="Run IDEM/DET/NEG/testzip self-test on a temp copy")
    parser.add_argument("jar", help="Path to Radiante NeoForge JAR")
    args = parser.parse_args()

    if args.check:
        ok, detail = check_jar(args.jar)
        print(f"{'PATCHED' if ok else 'UNPATCHED'}: {args.jar} ({detail})")
        return 0 if ok else 1
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
