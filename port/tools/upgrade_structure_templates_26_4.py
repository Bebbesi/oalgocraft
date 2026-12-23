#!/usr/bin/env python3
"""Convert the structure templates of a mod jar to the data version of MC 26.4, once, before the jar is distributed.

Bug: most templates in the world generation suites were saved by older versions of Minecraft. The game converts each one
with the data fixer when a structure needs it, while the player explores. On v1.0.22 a 30 second recording of a normal
walk spent 87% of the CPU time and 95% of the memory allocated by the Distant Horizons generation thread there.

Fix: do the same conversion here, with the same classes of the game (DataFixTypes.STRUCTURE), and save the result. The
game loads a template that is already at its version without the data fixer.

Templates that contain content of a mod with data fixes of its own (MOD_FIXERS) are left alone, because those fixes only
exist inside the running game. Each converted template is read back and compared before the jar is written.

Usage:
  upgrade_structure_templates_26_4.py --jar mods/Worldgen-Suite-26.4.jar --classpath client.jar:libraries/...
  upgrade_structure_templates_26_4.py --jar mods/Worldgen-Suite-26.4.jar --check

--classpath takes jars, folders searched for jars, or @file with one entry per line or a ready classpath. It needs the
patched Minecraft jar and its libraries. --jar can be repeated.

Exit codes:
  0: converted (or nothing to convert)
  1: old templates found (under --check) or runtime error
  2: a template could not be converted, the jar was not changed
"""

from __future__ import annotations

import argparse
import gzip
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGET_VERSION = 5136  # MC 26.4
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TEMPLATE = re.compile(r"^data/[^/]+/structures?/.+\.nbt$")
VERSION_TAG = b"\x03\x00\x0bDataVersion"
# Mods of the pack that add or change data fixes, found by scanning the jars for com.mojang.datafixers.schemas.Schema.
MOD_FIXERS = ("computercraft", "create", "curios", "farmersdelight", "friendsandfoes", "railways")
MOD_CONTENT = re.compile(rb"(?<![a-z0-9_.-])(?:" + "|".join(MOD_FIXERS).encode() + rb"):[a-z]")
# An entity saved with an empty Curios inventory has nothing for the data fix of Curios.
EMPTY_CURIOS = b"\n\x00\x10curios:inventory\t\x00\x06Curios\x00\x00\x00\x00\x00\x00"

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import com.mojang.datafixers.DataFixer;
import net.minecraft.SharedConstants;
import net.minecraft.nbt.*;
import net.minecraft.util.datafix.*;

public final class UpgradeStructureTemplates {
    public static void main(String[] args) throws Exception {
        int target = Integer.parseInt(args[3]);
        SharedConstants.tryDetectVersion();
        int current = SharedConstants.getCurrentVersion().dataVersion().version();
        if (current != target) {
            throw new IllegalStateException("The classpath holds data version " + current + ", expected " + target);
        }
        DataFixer fixer = DataFixers.getDataFixer();
        Path out = Path.of(args[2]);
        int failed = 0;
        try (ZipFile jar = new ZipFile(args[0])) {
            for (String name : Files.readAllLines(Path.of(args[1]))) {
                try {
                    Path file = out.resolve(name);
                    Files.createDirectories(file.getParent());
                    Files.write(file, convert(fixer, jar.getInputStream(jar.getEntry(name)).readAllBytes()));
                } catch (Exception e) {
                    failed++;
                    System.err.println("[FAILED] " + name + ": " + e);
                }
            }
        }
        System.exit(failed == 0 ? 0 : 2);
    }

    /** The same steps as TemplateSource.readStructure, up to the point where the game builds the template. */
    private static byte[] convert(DataFixer fixer, byte[] original) throws IOException {
        CompoundTag before = read(original);
        int blocks = before.getListOrEmpty("blocks").size();
        CompoundTag after = DataFixTypes.STRUCTURE.updateToCurrentVersion(fixer, before, NbtUtils.getDataVersion(before, 500));
        NbtUtils.addCurrentDataVersion(after);
        if (after.getListOrEmpty("blocks").size() != blocks) {
            throw new IllegalStateException("the number of blocks changed");
        }
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        NbtIo.writeCompressed(after, bytes);
        if (!read(bytes.toByteArray()).equals(after)) {
            throw new IllegalStateException("the saved template differs from the converted one");
        }
        return bytes.toByteArray();
    }

    private static CompoundTag read(byte[] bytes) throws IOException {
        return NbtIo.readCompressed(new ByteArrayInputStream(bytes), NbtAccounter.unlimitedHeap());
    }
}
"""


def is_old(nbt: bytes) -> bool:
    """A template without a version counts as old, like in the game."""
    versions = [struct.unpack_from(">i", nbt, m.end())[0] for m in re.finditer(re.escape(VERSION_TAG), nbt)]
    return all(version < TARGET_VERSION for version in versions)


def find_old_templates(jar_path: Path) -> tuple[list[str], int]:
    """Names of the templates to convert, and how many old ones are left to the fixes of a mod."""
    names, left_to_mods = [], 0
    with zipfile.ZipFile(jar_path) as jar:
        for name in jar.namelist():
            if not TEMPLATE.match(name):
                continue
            data = jar.read(name)
            if data[:2] != b"\x1f\x8b":
                continue  # the game only reads compressed templates
            nbt = gzip.decompress(data)
            if not is_old(nbt):
                continue
            if MOD_CONTENT.search(nbt.replace(EMPTY_CURIOS, b"")):
                left_to_mods += 1
            else:
                names.append(name)
    return names, left_to_mods


def find_java_bin(tool: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        for name in (tool, tool + ".exe"):
            candidate = Path(home) / "bin" / name
            if candidate.is_file():
                return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"{tool} not found: set JAVA_HOME to a JDK 25")
    return found


def expand_classpath(entries: list[str]) -> str:
    result: list[str] = []
    for entry in entries:
        if entry.startswith("@"):
            result += [part for line in Path(entry[1:]).read_text(encoding="utf-8").split("\n")
                       for part in line.strip().split(os.pathsep) if part]
        elif Path(entry).is_dir():
            result += sorted(str(path) for path in Path(entry).rglob("*.jar"))
        else:
            result += entry.split(os.pathsep)
    return os.pathsep.join(result)


def rewrite_jar(jar_path: Path, names: set[str], converted: Path) -> None:
    temporary = jar_path.with_name(jar_path.name + ".tmp")
    try:
        with zipfile.ZipFile(jar_path) as source, zipfile.ZipFile(temporary, "w") as target:
            target.comment = source.comment
            for info in source.infolist():
                changed = info.filename in names
                out = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME if changed else info.date_time)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                data = (converted / info.filename).read_bytes() if changed else source.read(info)
                target.writestr(out, data)
        os.replace(temporary, jar_path)
    finally:
        temporary.unlink(missing_ok=True)


def convert_jar(jar_path: Path, names: list[str], classpath: str, heap: str) -> int:
    with tempfile.TemporaryDirectory(prefix="templates_") as folder:
        work = Path(folder)
        source = work / "UpgradeStructureTemplates.java"
        source.write_text(JAVA_SOURCE, encoding="utf-8")
        (work / "names.txt").write_text("\n".join(names), encoding="utf-8")
        # Argument files keep the long classpath under the command line limit of Windows.
        quoted = classpath.replace("\\", "\\\\")
        (work / "cp.txt").write_text(f'-cp "{quoted}{os.pathsep}{str(work).replace(chr(92), chr(92) * 2)}"\n', encoding="utf-8")
        subprocess.run([find_java_bin("javac"), "-nowarn", f"@{work / 'cp.txt'}", "-d", str(work), str(source)], check=True)
        result = subprocess.run([find_java_bin("java"), f"-Xmx{heap}", f"@{work / 'cp.txt'}", "UpgradeStructureTemplates",
                                 str(jar_path), str(work / "names.txt"), str(work / "out"), str(TARGET_VERSION)], cwd=work)
        if result.returncode != 0:
            print(f"[ERROR] {jar_path.name}: conversion failed, the jar was not changed", file=sys.stderr)
            return 2 if result.returncode == 2 else 1
        rewrite_jar(jar_path, set(names), work / "out")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert structure templates to the data version of MC 26.4.")
    parser.add_argument("--jar", required=True, action="append", type=Path)
    parser.add_argument("--classpath", action="append", default=[])
    parser.add_argument("--heap", default="3500m", help="memory for the conversion (default: %(default)s)")
    parser.add_argument("--check", action="store_true", help="only report, exit 1 if there is something to convert")
    args = parser.parse_args(argv)
    status = 0
    for jar_path in (path.resolve() for path in args.jar):
        if not jar_path.is_file():
            print(f"[ERROR] jar not found: {jar_path}", file=sys.stderr)
            return 1
        names, left_to_mods = find_old_templates(jar_path)
        note = f", {left_to_mods} left to the data fixes of a mod" if left_to_mods else ""
        if not names:
            print(f"[OK] {jar_path.name}: nothing to convert{note}")
        elif args.check:
            print(f"[UNPATCHED] {jar_path.name}: {len(names)} old templates{note}")
            status = 1
        elif not args.classpath:
            parser.error("--classpath is needed to convert")
        else:
            result = convert_jar(jar_path, names, expand_classpath(args.classpath), args.heap)
            if result != 0:
                return result
            print(f"[PATCHED] {jar_path.name}: {len(names)} templates converted{note}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
