#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for the Immersive Engineering loot condition that deadlocks world
generation (MC 26.4). Target: ImmersiveEngineering-Suite-26.4.jar.

Bug: LootBlockStateFromLocationPredicate#test (the `immersiveengineering:blockstate` condition) reads the block at the
loot origin with ServerLevel.getBlockState, which waits until that chunk is fully loaded. Structures that roll loot
while they generate (Twilight Forest's Lich Tower fills its Mason Jars this way) run the condition on a world
generation worker, for a position inside the chunk that worker is generating. The worker waits for its own chunk, the
server thread waits for the worker, and the game freezes without a crash report. The global loot modifier
`immersiveengineering:trial_vault_blueprint` applies the condition to every loot table, after a 6.2 % random chance.

Fix: after the null check on the origin, return false when ServerChunkCache.getChunkNow finds no chunk:

    if (ctx.getLevel().getChunkSource().getChunkNow(
            SectionPos.blockToSectionCoord(origin.x), SectionPos.blockToSectionCoord(origin.z)) == null) return false;

getChunkNow never waits: it returns null for a chunk that is not loaded and for any call off the server thread. Loot
rolled in a loaded chunk on the server thread (opening a trial vault) behaves as before.

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: bytecode precondition mismatch (refuses to mutate unexpected bytecode)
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

ENTRY = "blusunrize/immersiveengineering/common/util/loot/LootBlockStateFromLocationPredicate.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchIeLootDeadlock implements Opcodes {
    private static final String OWNER = "blusunrize/immersiveengineering/common/util/loot/LootBlockStateFromLocationPredicate";
    private static final String CONTEXT = "net/minecraft/world/level/storage/loot/LootContext";
    private static final String LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String CHUNKS = "net/minecraft/server/level/ServerChunkCache";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String SECTION_POS = "net/minecraft/core/SectionPos";
    private static final int CONTEXT_VAR = 1;
    private static final int ORIGIN_VAR = 2;

    private static AbstractInsnNode next(AbstractInsnNode n) {
        do {
            n = n == null ? null : n.getNext();
        } while (n != null && n.getOpcode() < 0);
        return n;
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static int countCalls(MethodNode method, String owner, String name) {
        int calls = 0;
        for (AbstractInsnNode n : method.instructions) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name)) calls++;
        }
        return calls;
    }

    /** The first instruction after `if (origin == null) return false;`, or null when the method looks different. */
    private static AbstractInsnNode afterOriginNullCheck(MethodNode method) {
        for (AbstractInsnNode n : method.instructions) {
            if (!isVar(n, ASTORE, ORIGIN_VAR)) continue;
            AbstractInsnNode load = next(n);
            AbstractInsnNode jump = next(load);
            AbstractInsnNode zero = next(jump);
            AbstractInsnNode ret = next(zero);
            if (!isVar(load, ALOAD, ORIGIN_VAR) || !(jump instanceof JumpInsnNode j) || j.getOpcode() != IFNONNULL
                    || zero == null || zero.getOpcode() != ICONST_0 || ret == null || ret.getOpcode() != IRETURN) {
                return null;
            }
            AbstractInsnNode target = next(j.label);
            return next(ret) == target && isVar(target, ALOAD, CONTEXT_VAR) ? target : null;
        }
        return null;
    }

    private static void loadChunkCoord(InsnList code, String axis) {
        code.add(new VarInsnNode(ALOAD, ORIGIN_VAR));
        code.add(new FieldInsnNode(GETFIELD, VEC3, axis, "D"));
        code.add(new MethodInsnNode(INVOKESTATIC, SECTION_POS, "blockToSectionCoord", "(D)I", false));
    }

    private static InsnList loadedChunkGuard() {
        LabelNode loaded = new LabelNode();
        InsnList code = new InsnList();
        code.add(new VarInsnNode(ALOAD, CONTEXT_VAR));
        code.add(new MethodInsnNode(INVOKEVIRTUAL, CONTEXT, "getLevel", "()L" + LEVEL + ";", false));
        code.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getChunkSource", "()L" + CHUNKS + ";", false));
        loadChunkCoord(code, "x");
        loadChunkCoord(code, "z");
        code.add(new MethodInsnNode(INVOKEVIRTUAL, CHUNKS, "getChunkNow",
                "(II)Lnet/minecraft/world/level/chunk/LevelChunk;", false));
        code.add(new JumpInsnNode(IFNONNULL, loaded));
        code.add(new InsnNode(ICONST_0));
        code.add(new InsnNode(IRETURN));
        code.add(loaded);
        code.add(new FrameNode(F_SAME, 0, null, 0, null));
        return code;
    }

    private static void exit(int code, String message) {
        (code == 2 ? System.err : System.out).println(message);
        System.exit(code);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        ClassReader reader = new ClassReader(Files.readAllBytes(Path.of(args[1])));
        ClassNode node = new ClassNode();
        reader.accept(node, 0);
        MethodNode test = node.methods.stream()
                .filter(m -> m.name.equals("test") && m.desc.equals("(L" + CONTEXT + ";)Z")).findFirst().orElse(null);
        if (!node.name.equals(OWNER) || test == null || countCalls(test, LEVEL, "getBlockState") != 1) {
            exit(2, "MISMATCH: unexpected class or test(LootContext) body");
        }
        AbstractInsnNode anchor = afterOriginNullCheck(test);
        if (anchor == null) exit(2, "MISMATCH: null check on the loot origin not found");
        int guards = countCalls(test, CHUNKS, "getChunkNow");
        if (guards == 1) exit(0, "ALREADY_PATCHED ie-loot-blockstate");
        if (guards > 1) exit(2, "MISMATCH: several getChunkNow calls");
        if (checkOnly) exit(1, "UNPATCHED ie-loot-blockstate");
        test.instructions.insertBefore(anchor, loadedChunkGuard());
        ClassWriter writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
        node.accept(writer);
        Files.write(Path.of(args[2]), writer.toByteArray());
        exit(0, "PATCHED ie-loot-blockstate");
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
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 17 or newer)")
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


def rewrite_jar(jar_path: Path, entry: str, data: bytes) -> None:
    """Replace one entry and keep every other entry's data, order, date and compression."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path) as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                changed = info.filename == entry
                out = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME if changed else info.date_time)
                out.compress_type = info.compress_type
                out.external_attr = info.external_attr
                out.create_system = info.create_system
                zout.writestr(out, data if changed else zin.read(info))
        with zipfile.ZipFile(tmp_path) as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    try:
        with zipfile.ZipFile(jar_path) as jar:
            original = jar.read(ENTRY)
    except KeyError:
        print(f"ERROR: {ENTRY} not found in {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_bin("javac"), find_java_bin("java")
    asm = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))
    with tempfile.TemporaryDirectory(prefix="patch_ie_loot_") as tmp_name:
        tmp = Path(tmp_name)
        source, before, after = tmp / "PatchIeLootDeadlock.java", tmp / "before.class", tmp / "after.class"
        source.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        before.write_bytes(original)
        if subprocess.run([javac, "-cp", asm, "-d", str(tmp), str(source)]).returncode != 0:
            return 1
        code = subprocess.run([java, "-cp", os.pathsep.join((asm, str(tmp))), "PatchIeLootDeadlock",
                               "check" if check_only else "patch", str(before), str(after)]).returncode
        if code == 0 and after.is_file():
            rewrite_jar(jar_path, ENTRY, after.read_bytes())
        return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stop the IE blockstate loot condition from deadlocking worldgen.")
    parser.add_argument("--jar", required=True, type=Path, help="Path to ImmersiveEngineering-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with the OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1
    return run(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
