#!/usr/bin/env python3
"""Let the Spirit Catalyzer burn coal and other plain fuel (Malum, in Malum-Suite-26.4.jar).

Since 26.x ItemStack.getCraftingRemainder() returns null, not an empty stack, for an item that leaves nothing behind.
CatalyzerArtificeModifierSourceInstance.canModifyFocusing called create() on it at once, so every fuel but a bucket failed:
    NullPointerException: Cannot invoke ItemStackTemplate.create() ... getCraftingRemainder() is null

The patch uses ItemStack.EMPTY when there is no remainder; the code after it already handles an empty stack.

Usage: patch_malum_catalyzer_fuel_26_4.py --check|--apply|--self-test JAR
Exit code of --check: 0 patched, 1 not patched, 2 the jar is not what the script expects.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

TARGETS = [
    "com/sammy/malum/common/block/curiosities/spirit_catalyzer/CatalyzerArtificeModifierSourceInstance.class",
]

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchMalumCatalyzer {
    static void require(boolean ok, String what) { if (!ok) throw new IllegalStateException("unknown code: " + what); }

    static MethodNode method(ClassNode c, String name) {
        MethodNode found = null;
        for (MethodNode m : c.methods) if (m.name.equals(name) && (m.access & Opcodes.ACC_BRIDGE) == 0) { require(found == null, name + " exists twice"); found = m; }
        require(found != null, c.name + "." + name);
        return found;
    }

    static AbstractInsnNode next(AbstractInsnNode i) { do i = i.getNext(); while (i != null && i.getOpcode() < 0); return i; }

    static AbstractInsnNode previous(AbstractInsnNode i) { do i = i.getPrevious(); while (i != null && i.getOpcode() < 0); return i; }

    static boolean calls(AbstractInsnNode i, String owner, String name) {
        return i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name);
    }

    static final String STACK = "net/minecraft/world/item/ItemStack", TEMPLATE = "net/minecraft/world/item/ItemStackTemplate";
    static final String HELPER = "oalgocraft$remainder", DESC = "(L" + TEMPLATE + ";)L" + STACK + ";";

    static boolean patch(ClassNode c) {
        for (MethodNode m : c.methods) if (m.name.equals(HELPER)) return false;
        MethodNode m = method(c, "canModifyFocusing");
        MethodInsnNode create = null;
        for (AbstractInsnNode i : m.instructions)
            if (calls(i, TEMPLATE, "create")) { require(create == null && calls(previous(i), STACK, "getCraftingRemainder"), "create"); create = (MethodInsnNode) i; }
        require(create != null, "no create");
        m.instructions.set(create, new MethodInsnNode(Opcodes.INVOKESTATIC, c.name, HELPER, DESC, false));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, HELPER, DESC, null, null);
        LabelNode some = new LabelNode();
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, some));
        h.visitFieldInsn(Opcodes.GETSTATIC, STACK, "EMPTY", "L" + STACK + ";");
        h.visitInsn(Opcodes.ARETURN);
        h.instructions.add(some);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{TEMPLATE}, 0, new Object[0]));
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, TEMPLATE, "create", "()L" + STACK + ";", false);
        h.visitInsn(Opcodes.ARETURN);
        c.methods.add(h);
        return true;
    }

    public static void main(String[] args) throws Exception {
        for (int a = 0; a < args.length; a += 2) {
            ClassNode c = new ClassNode();
            new ClassReader(Files.readAllBytes(Path.of(args[a]))).accept(c, ClassReader.EXPAND_FRAMES);
            if (!patch(c)) continue;
            ClassWriter w = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            c.accept(w);
            ClassNode out = new ClassNode();
            new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
            for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
            Files.write(Path.of(args[a + 1]), w.toByteArray());
        }
    }
}
"""


def patch_classes(classes: dict[str, bytes]) -> dict[str, bytes]:
    """Return the classes that still need the change, patched."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="malum_catalyzer_") as td:
        tmp = Path(td)
        source = tmp / "PatchMalumCatalyzer.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchMalumCatalyzer", *pairs],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return {name: out.read_bytes() for name, out in results.items() if out.exists()}


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_classes({name: zf.read(name) for name in TARGETS})
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if not patched:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    rewrite_jar_atomic(jar, patched)
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target classes differ."""
    with tempfile.TemporaryDirectory(prefix="malum_catalyzer_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and old.namelist() == new.namelist()
            ok = ok and all(n in TARGETS or old.read(n) == new.read(n) for n in old.namelist())
    print("SELF_TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()
    return self_test(args.jar) if args.self_test else run(args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
