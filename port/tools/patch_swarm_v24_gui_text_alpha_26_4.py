#!/usr/bin/env python3
"""Show text that Minecraft 26.4 does not draw because its color has no alpha, in every mod.

Older versions drew a text color without alpha, such as 0x404040 or 0, as opaque. Minecraft 26.4 skips the text
without an error, on screens and in the world. Mods that still use such colors show nothing.

GuiTextAlpha.java finds the text calls that can get such a color, also when it comes from a field, a parameter or
another method. Only there it adds what older versions did: a color without alpha becomes opaque. Colors that a mod
computes, for example to fade a text out, are left alone.

Give it the whole mods folder: a color can come from another jar.

Usage:
  python port/tools/patch_swarm_v24_gui_text_alpha_26_4.py --check <mods folder>
  python port/tools/patch_swarm_v24_gui_text_alpha_26_4.py --apply <mods folder>
Exit code: 0 up to date or applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tool, is_signature_entry, rewrite_jar_atomic

SOURCE = Path(__file__).with_name("GuiTextAlpha.java")


def find_pending(jars: list[Path], work: Path) -> tuple[list[str], Path]:
    """Return a line per jar with pending calls, and the folder with the changed classes."""
    classes, output = work / "classes", work / "output"
    classpath = find_asm_classpath()
    subprocess.run([find_java_tool("javac"), "-encoding", "UTF-8", "-cp", classpath, "-d", str(classes), str(SOURCE)],
                   check=True)
    done = subprocess.run([find_java_tool("java"), "-cp", os.pathsep.join([classpath, str(classes)]), "GuiTextAlpha",
                           str(output), *map(str, jars)], check=True, stdout=subprocess.PIPE, encoding="utf-8")
    return [line.split("\t", 1)[1] for line in done.stdout.splitlines() if line.startswith("PENDING\t")], output


def read_tree(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def apply(jar: Path, output: Path) -> None:
    """Put the changed classes into a jar and into the jars inside it."""
    changed = read_tree(output / jar.name)
    nested = output / f"{jar.name}.nested"
    inner: dict[str, dict[str, bytes]] = {}
    for name, data in read_tree(nested).items():
        inner_jar, entry = name.split(".jar/", 1)
        inner.setdefault(inner_jar + ".jar", {})[entry] = data
    with zipfile.ZipFile(jar) as archive:
        if any(is_signature_entry(name) for name in archive.namelist()):
            raise RuntimeError(f"{jar.name} is signed")
        for name, classes in inner.items():
            with tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / "inner.jar"
                copy.write_bytes(archive.read(name))
                rewrite_jar_atomic(copy, classes)
                changed[name] = copy.read_bytes()
    if changed:
        rewrite_jar_atomic(jar, changed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("mods", type=Path)
    args = parser.parse_args()
    jars = sorted(args.mods.glob("*.jar"))
    if not jars:
        print(f"ERROR: no jars in {args.mods}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as folder:
        pending, output = find_pending(jars, Path(folder))
        for line in pending:
            jar, classes, calls = line.split("\t")
            print(f"{'PENDING' if args.check else 'PATCHED'} {jar}: {calls} calls in {classes} classes")
        if args.apply:
            for jar in jars:
                apply(jar, output)
    print(f"{len(jars)} jars, {len(pending)} with text that can be invisible")
    return 1 if pending and args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
