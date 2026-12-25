#!/usr/bin/env python3
"""Deterministic post-effect JSON patcher for arphex-26.4.jar (Wave 4).

In MC 26.4, vanilla replaced vertex shader `minecraft:core/screenquad` with
`minecraft:core/screentriangle`. All five ArPhEx GeckoRenderer post-effect JSONs
still reference `minecraft:core/screenquad`, which does not exist in MC 26.4,
while their fragment shaders already match `screentriangle.vsh`'s interface
(`#version 330`, `GL_ARB_separate_shader_objects`, `layout(location = 0) in vec2 texCoord;`,
`layout(location = 0) out vec4 fragColor;`).
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")

OLD_VSH = "minecraft:core/screenquad"
NEW_VSH = "minecraft:core/screentriangle"

TARGET_ENTRIES = (
    "assets/arphex/post_effect/geckorenderer/desaturate.json",
    "assets/arphex/post_effect/geckorenderer/grayscale.json",
    "assets/arphex/post_effect/geckorenderer/invert.json",
    "assets/arphex/post_effect/geckorenderer/phosphor.json",
    "assets/arphex/post_effect/geckorenderer/sepia.json",
)


def _plan_replacements(jar_path: Path) -> tuple[int, dict[str, bytes]]:
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [entry for entry in TARGET_ENTRIES if entry not in names]
        if missing:
            raise RuntimeError(f"Missing expected post_effect entries in {jar_path.name}: {missing}")
        for entry in TARGET_ENTRIES:
            raw = zf.read(entry)
            text = raw.decode("utf-8")
            doc = json.loads(text)
            passes = doc.get("passes")
            if not isinstance(passes, list) or not passes:
                raise RuntimeError(f"Invalid passes array in {entry}")
            needs_patch = any(p.get("vertex_shader") == OLD_VSH for p in passes)
            if not needs_patch:
                bad = [p.get("vertex_shader") for p in passes if p.get("vertex_shader") != NEW_VSH]
                if bad:
                    raise RuntimeError(f"Unexpected vertex_shader(s) in {entry}: {bad}")
                continue
            updated_text = text.replace(f'"{OLD_VSH}"', f'"{NEW_VSH}"')
            updated_doc = json.loads(updated_text)
            for idx, p in enumerate(updated_doc["passes"]):
                if p.get("vertex_shader") != NEW_VSH:
                    raise RuntimeError(
                        f"Post-patch verification failed for {entry} pass[{idx}]: {p.get('vertex_shader')}"
                    )
            repl[entry] = updated_text.encode("utf-8")
    return len(repl), repl


def check_jar(jar_path: Path) -> int:
    pending, _ = _plan_replacements(jar_path)
    if pending == 0:
        print(f"CHECK {jar_path.name}: PATCHED (0 pending)")
        return 0
    print(f"CHECK {jar_path.name}: PENDING ({pending} entries)")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, repl = _plan_replacements(jar_path)
    if pending == 0:
        print(f"APPLY {jar_path.name}: already up-to-date (0 pending)")
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched {len(repl)} entries (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="arphex_pe_st_") as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = check_jar(a) == 1
        assert apply_jar(a) == 0
        sha1 = sha256_file(a)
        assert check_jar(a) == 0
        assert apply_jar(a) == 0
        sha2 = sha256_file(a)
        idem = sha1 == sha2
        assert apply_jar(b) == 0
        det = sha1 == sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
            bad_jij = [
                i.filename for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/")
                and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
