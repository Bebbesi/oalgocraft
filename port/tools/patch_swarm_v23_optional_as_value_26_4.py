#!/usr/bin/env python3
"""Unwrap Optional where ported mods compare it with a plain value, for MC 26.4.

Bug: CompoundTag.getInt and getString return an Optional since Minecraft 1.21.5. Code that hands the result to a method
with an Object parameter still compiles, but it never matches: map.get(tag.getInt("To")) looks for an Optional among
Integer keys. The worst case is Create. TrackGraph.read finds no node for any connection, the whole railway file fails
to load, and the next save writes an empty one: every world loses its tracks, stations and trains when it is reopened.

What else was broken:
- Sophisticated Storage: the settings button of chests and barrels does nothing (action "openSettings").
- Twilight Forest: data markers in structure templates are never handled.
- Productive Bees: farmer, hoarder and collector bees do no special work in advanced hives.
- YUNG's Better Jungle Temples: item frames keep the position from the template.
- Ars Nouveau: timed events never run on the client.
- Macabre: attacking the own prophet has no consequence.
- Carry On: a block with an empty lock cannot be picked up.
- The Bumblezone: music discs miss their download link.
- Create and Ice and Fire: display links and dragon skull tooltips print "Optional[3]".

Fix: add .orElse(default) right after the call, with 0 for numbers and "" for texts, as in older versions.

Usage:
  patch_swarm_v23_optional_as_value_26_4.py --jar mods/Create-Suite-26.4.jar
  patch_swarm_v23_optional_as_value_26_4.py --jar mods/Create-Suite-26.4.jar --check

--jar can be repeated. Each jar must hold at least one of the classes in SITES.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: a class does not look as expected, the jar was not changed
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# Class -> how many calls to unwrap in it.
SITES = {
    "com/simibubi/create/content/trains/graph/TrackGraph": 1,
    "com/simibubi/create/content/redstone/displayLink/source/AccumulatedItemCountDisplaySource": 1,
    "net/p3pp3rf1y/sophisticatedstorage/common/gui/StorageContainerMenu": 1,
    "twilightforest/world/components/feature/templates/TemplateFeature": 1,
    "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract": 3,
    "com/yungnickyoung/minecraft/betterjungletemples/world/processor/ItemFrameProcessor": 2,
    "com/hollingsworth/arsnouveau/common/network/PacketTimedEvent": 2,
    "com/curseforge/macabrefix/MacabreFaithCombat": 1,
    "tschipp/carryon/common/carry/PickupHandler": 1,
    "com/telepathicgrunt/the_bumblezone/items/BzMusicDiscsDownloadLinkTooltip": 2,
    "com/github/alexthe666/iceandfire/item/ItemDragonSkull": 1,
}

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import static org.objectweb.asm.Opcodes.*;

public final class PatchOptionalAsValue {
    private static final String OPTIONAL = "java/util/Optional";
    private static final String TAG = "net/minecraft/nbt/CompoundTag";

    private static boolean returnsOptional(MethodInsnNode call) {
        boolean number = call.owner.equals(TAG) && call.name.equals("getInt");
        boolean text = call.owner.equals(TAG) && call.name.equals("getString");
        boolean key = call.owner.equals("net/minecraft/core/Holder") && call.name.equals("unwrapKey");
        return (number || text || key) && call.desc.endsWith(")L" + OPTIONAL + ";");
    }

    /** The value older versions returned for a missing entry. */
    private static InsnList orElseDefault(MethodInsnNode call) {
        InsnList code = new InsnList();
        switch (call.name) {
            case "getInt" -> {
                code.add(new InsnNode(ICONST_0));
                code.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            }
            case "getString" -> code.add(new LdcInsnNode(""));
            default -> code.add(new InsnNode(ACONST_NULL));
        }
        code.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        return code;
    }

    private static AbstractInsnNode nextCode(AbstractInsnNode node) {
        do node = node.getNext(); while (node != null && node.getOpcode() < 0);
        return node;
    }

    /** The Optional itself is the argument of a method that takes any object, such as Map.get or String.equals. */
    private static boolean takesObject(AbstractInsnNode next) {
        return next instanceof MethodInsnNode use && !use.owner.equals(OPTIONAL) && use.desc.startsWith("(Ljava/lang/Object;)");
    }

    private static int patch(ClassNode node) {
        int count = 0;
        for (MethodNode method : node.methods) {
            for (AbstractInsnNode insn : method.instructions.toArray()) {
                if (!(insn instanceof MethodInsnNode call) || !returnsOptional(call)) continue;
                AbstractInsnNode next = nextCode(call);
                if (next instanceof LdcInsnNode && nextCode(next) instanceof MethodInsnNode use
                        && use.owner.equals(OPTIONAL) && use.name.equals("equals")) {
                    use.owner = "java/lang/Object"; // optional.equals("text") becomes value.equals("text")
                } else if (!takesObject(next)) {
                    continue;
                }
                method.instructions.insert(call, orElseDefault(call));
                count++;
            }
        }
        return count;
    }

    /** Arguments: before.class after.class expected, repeated. */
    public static void main(String[] args) throws Exception {
        for (int i = 0; i < args.length; i += 3) {
            ClassNode node = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[i]))).accept(node, 0);
            int found = patch(node), expected = Integer.parseInt(args[i + 2]);
            if (found == 0) continue;
            if (found != expected) {
                System.err.println("MISMATCH " + node.name + ": " + found + " calls, expected " + expected);
                System.exit(2);
            }
            ClassWriter writer = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            node.accept(writer);
            Files.write(Path.of(args[i + 1]), writer.toByteArray());
        }
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 25)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots = [Path(d) for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")) if d]
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        # Both jars from one root and one version: mixing ASM versions fails at runtime.
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace the given entries and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                out = zipfile.ZipInfo(info.filename, info.date_time if data is None else FIXED_ZIP_TIME)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, zin.read(info) if data is None else data)
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(jar_path) as jar:
        names = set(jar.namelist())
        classes = {name: jar.read(name + ".class") for name in SITES if name + ".class" in names}
    if not classes:
        print(f"MISMATCH {jar_path.name}: none of the classes to patch", file=sys.stderr)
        return 2
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_optional_as_value_") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "PatchOptionalAsValue.java"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([find_java_bin("javac"), "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        arguments, results = [], {}
        for number, (name, data) in enumerate(classes.items()):
            before, results[name] = tmp / f"{number}-before.class", tmp / f"{number}-after.class"
            before.write_bytes(data)
            arguments += [str(before), str(results[name]), str(SITES[name])]
        code = subprocess.run([find_java_bin("java"), "-cp", os.pathsep.join((asm, str(tmp))), "PatchOptionalAsValue",
                               *arguments]).returncode
        if code != 0:
            return code
        patched = {name: path.read_bytes() for name, path in results.items() if path.is_file()}
    for name in classes:
        state = "ALREADY_PATCHED" if name not in patched else "UNPATCHED" if check_only else "PATCHED"
        print(f"{state} {jar_path.name}: {name}")
    if patched and not check_only:
        rewrite_jar(jar_path, {name + ".class": data for name, data in patched.items()})
    return 1 if patched and check_only else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unwrap Optional where ported mods compare it with a plain value.")
    parser.add_argument("--jar", required=True, action="append", type=Path, help="Path to a mod jar, can be repeated")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    status = 0
    for jar_path in args.jar:
        if not jar_path.is_file():
            print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
            return 1
        status = max(status, run(jar_path, args.check, args.asm_dir))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
