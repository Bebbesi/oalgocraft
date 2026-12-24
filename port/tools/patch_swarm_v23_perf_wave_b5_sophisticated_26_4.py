#!/usr/bin/env python3
"""
Deterministic, idempotent MC 26.4 Wave B5 performance patcher for Sophisticated-Suite-26.4.jar (#3148):
1. Injects net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt:
   - public static final Direction[] DIRECTIONS = Direction.values();
   - public static List<Integer> slotIndices(List<Slot> slots) (pre-sized ArrayList, zero Stream).
2. PumpUpgradeWrapper & StorageBlockEntity:
   - Replaces hot Direction.values() array-cloning callsites with getstatic OalgoSophisticatedOpt.DIRECTIONS
     (zero StackMapTable changes).
3. CraftingContainerRecipeTransferHandlerServer:
   - Replaces getRecipeSlots().stream().map(slot -> slot.index).toList() with
     OalgoSophisticatedOpt.slotIndices(List<Slot>) (eliminates Stream + lambda allocation;
     zero StackMapTable changes).

OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS; preserves ZIP_STORED on
META-INF/jarjar/*.jar entries; deterministic timestamps; atomic rewrite.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MARKER_OPT = "net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt.class"
TARGET_PUMP = "net/p3pp3rf1y/sophisticatedcore/upgrades/pump/PumpUpgradeWrapper.class"
TARGET_SBE = "net/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity.class"
TARGET_TRANSFER = "net/p3pp3rf1y/sophisticatedcore/compat/recipeviewers/common/CraftingContainerRecipeTransferHandlerServer.class"

FIXED_DT = (2026, 1, 1, 0, 0, 0)


def _find_jdk_bin(tool: str) -> str:
    candidates = [
        Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{tool}.exe",
        Path(os.environ.get("JAVA_HOME", "")) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return tool


def _find_asm_jars() -> list[str]:
    roots = [
        r"C:\oalgocraft\_build\porter-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gpucraft-test-server\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\_worldgen_bench\libraries\org\ow2\asm",
        r"C:\oalgocraft\_build\gradle-9.4.1\lib",
    ]
    for r in roots:
        if not os.path.isdir(r):
            continue
        asm = sorted(glob.glob(os.path.join(r, "**", "asm-9.*.jar"), recursive=True))
        tree = sorted(glob.glob(os.path.join(r, "**", "asm-tree-9.*.jar"), recursive=True))
        if asm and tree:
            return [asm[-1], tree[-1]]
    raise RuntimeError("Could not locate OW2 ASM 9.x (asm + asm-tree) JARs")


STUB_FILES: dict[str, str] = {
    "net/minecraft/core/Direction.java": """
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST }
""",
    "net/minecraft/world/inventory/Slot.java": """
package net.minecraft.world.inventory;
public class Slot {
    public int index;
}
""",
}

HELPER_JAVA = r"""
package net.p3pp3rf1y.sophisticatedcore;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.core.Direction;
import net.minecraft.world.inventory.Slot;

public final class OalgoSophisticatedOpt {
    public static final Direction[] DIRECTIONS = Direction.values();

    private OalgoSophisticatedOpt() {}

    public static List<Integer> slotIndices(List<Slot> slots) {
        int n = slots.size();
        ArrayList<Integer> out = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            out.add(slots.get(i).index);
        }
        return out;
    }
}
"""

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class SophisticatedWaveB5Patcher {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] bytes = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if ("dirs".equals(mode)) {
            patchDirs(cn);
        } else if ("transfer".equals(mode)) {
            patchTransfer(cn);
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }

    private static void patchDirs(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "net/minecraft/core/Direction".equals(mi.owner)
                        && "values".equals(mi.name)
                        && "()[Lnet/minecraft/core/Direction;".equals(mi.desc)) {
                    mn.instructions.set(mi, new FieldInsnNode(
                            Opcodes.GETSTATIC,
                            "net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt",
                            "DIRECTIONS",
                            "[Lnet/minecraft/core/Direction;"));
                    replaced++;
                }
                insn = next;
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No Direction.values() found in " + cn.name);
        }
    }

    private static void patchTransfer(ClassNode cn) {
        boolean patched = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mStream
                        && "java/util/List".equals(mStream.owner)
                        && "stream".equals(mStream.name)) {
                    AbstractInsnNode n1 = mStream.getNext();
                    AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                    AbstractInsnNode n3 = n2 != null ? n2.getNext() : null;
                    if (n1 instanceof InvokeDynamicInsnNode indy
                            && "apply".equals(indy.name)
                            && n2 instanceof MethodInsnNode mMap && "map".equals(mMap.name)
                            && n3 instanceof MethodInsnNode mToList && "toList".equals(mToList.name)) {
                        mn.instructions.insertBefore(mStream, new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt",
                                "slotIndices",
                                "(Ljava/util/List;)Ljava/util/List;",
                                false));
                        mn.instructions.remove(mStream);
                        mn.instructions.remove(n1);
                        mn.instructions.remove(n2);
                        mn.instructions.remove(n3);
                        patched = true;
                        break;
                    }
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException("CraftingContainerRecipeTransferHandlerServer stream.map.toList not found");
        }
    }
}
"""


def _is_patched(zf: zipfile.ZipFile) -> tuple[bool, bool]:
    names = set(zf.namelist())
    if not (TARGET_PUMP in names and TARGET_SBE in names and TARGET_TRANSFER in names):
        return False, False
    return True, MARKER_OPT in names


def _apply_jar(jar_path: Path) -> None:
    asm_jars = _find_asm_jars()
    javac = _find_jdk_bin("javac")
    java_bin = _find_jdk_bin("java")
    with tempfile.TemporaryDirectory() as td_str:
        td = Path(td_str)
        stubs_dir = td / "stubs"
        stubs_out = td / "stubs_out"
        helper_out = td / "helper_out"
        for d in (stubs_dir, stubs_out, helper_out):
            d.mkdir(parents=True, exist_ok=True)

        stub_srcs: list[str] = []
        for rel, src in STUB_FILES.items():
            p = stubs_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(src.strip() + "\n", encoding="utf-8")
            stub_srcs.append(str(p))
        subprocess.run([javac, "--release", "25", "-g:none", "-d", str(stubs_out), *stub_srcs], check=True)

        helper_src = td / "net" / "p3pp3rf1y" / "sophisticatedcore" / "OalgoSophisticatedOpt.java"
        helper_src.parent.mkdir(parents=True, exist_ok=True)
        helper_src.write_text(HELPER_JAVA.strip() + "\n", encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-g:none", "-cp", str(stubs_out), "-d", str(helper_out), str(helper_src)], check=True)
        helper_bytes = (helper_out / MARKER_OPT).read_bytes()

        patcher_src = td / "SophisticatedWaveB5Patcher.java"
        patcher_src.write_text(PATCHER_JAVA.strip() + "\n", encoding="utf-8")
        cp_compile = os.pathsep.join(asm_jars)
        subprocess.run([javac, "--release", "25", "-cp", cp_compile, "-d", str(td), str(patcher_src)], check=True)
        cp_run = os.pathsep.join([str(td), *asm_jars])

        with zipfile.ZipFile(jar_path, "r") as zin:
            patched: dict[str, bytes] = {}
            for tag, mode, entry in (
                ("pump", "dirs", TARGET_PUMP),
                ("sbe", "dirs", TARGET_SBE),
                ("transfer", "transfer", TARGET_TRANSFER),
            ):
                in_f = td / f"{tag}_in.class"
                out_f = td / f"{tag}_out.class"
                in_f.write_bytes(zin.read(entry))
                subprocess.run([java_bin, "-cp", cp_run, "SophisticatedWaveB5Patcher", mode, str(in_f), str(out_f)], check=True)
                patched[entry] = out_f.read_bytes()

            tmp_jar = jar_path.with_suffix(".jar.tmp")
            written: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    fn = info.filename
                    new_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                    if fn.startswith("META-INF/jarjar/") and fn.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    else:
                        new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    new_info.comment = info.comment
                    new_info.extra = info.extra
                    new_info.create_system = info.create_system
                    if fn in patched:
                        zout.writestr(new_info, patched[fn])
                    elif fn == MARKER_OPT:
                        zout.writestr(new_info, helper_bytes)
                    else:
                        zout.writestr(new_info, zin.read(fn))
                    written.add(fn)
                if MARKER_OPT not in written:
                    new_info = zipfile.ZipInfo(MARKER_OPT, date_time=FIXED_DT)
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(new_info, helper_bytes)
        os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave B5 performance patcher for Sophisticated-Suite-26.4.jar")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("pos_jar", nargs="?", type=Path, default=None)
    args = ap.parse_args()

    jar_path = args.jar or args.pos_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        is_target, already = _is_patched(zf)

    if not is_target:
        print(f"ERROR: Not Sophisticated-Suite-26.4.jar: {jar_path}", file=sys.stderr)
        return 2

    if args.check:
        if already:
            print(f"ALREADY_PATCHED: {jar_path.name}")
            return 0
        print(f"UNPATCHED: {jar_path.name}")
        return 1

    if already:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    _apply_jar(jar_path)
    print(f"PATCHED: {jar_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
