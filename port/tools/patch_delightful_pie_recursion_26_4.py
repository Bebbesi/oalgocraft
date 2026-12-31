#!/usr/bin/env python3
"""Stop the endless loop of Delightful's placeable pies (FarmersDelight-Suite-26.4.jar).

Using a pie of the tag delightful:compat_pies on a spot where it cannot be placed crashed the game:
  java.lang.StackOverflowError
    at net.minecraft.world.item.BlockItem.useOn(BlockItem.java:49)
    at net.minecraft.world.item.Item.handler$...$farmersdelight$usePie(Item.java:...)
    at net.minecraft.world.item.Item.useOn(Item.java:206)

PlacePieMixin.usePie runs at the end of Item.useOn and calls useOn of the pie's block item. Since MC 26.4,
BlockItem.useOn calls super.useOn when it could not place the block. That is Item.useOn again, with the same
stack in the hand, so usePie started over without end.

The patch puts this at the start of usePie:
    if ((Object) this instanceof BlockItem) return;
Block items never reached the mixin before MC 26.4, so nothing else changes. The pumpkin pie of Farmer's Delight
had the same fault, see patch_farmersdelight_pumpkin_pie_26_4.py.

Usage: patch_delightful_pie_recursion_26_4.py --check|--apply|--self-test JAR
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

TARGET = "net/brnbrd/delightful/common/mixin/PlacePieMixin.class"

JAVA = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchDelightfulPie {
    static final String BLOCK_ITEM = "net/minecraft/world/item/BlockItem";
    static final String CONTEXT = "net/minecraft/world/item/context/UseOnContext";
    static final String CALLBACK = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    static AbstractInsnNode real(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static MethodNode usePie(ClassNode c) {
        for (MethodNode m : c.methods)
            if (m.name.equals("usePie") && m.desc.equals("(L" + CONTEXT + ";L" + CALLBACK + ";)V")) return m;
        throw new IllegalStateException("usePie not found");
    }

    static boolean patched(MethodNode m) {
        AbstractInsnNode a = real(m.instructions.getFirst());
        AbstractInsnNode b = real(a.getNext());
        AbstractInsnNode c = real(b.getNext());
        AbstractInsnNode d = real(c.getNext());
        if (a instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                && b instanceof TypeInsnNode t && t.getOpcode() == Opcodes.INSTANCEOF && t.desc.equals(BLOCK_ITEM)
                && c.getOpcode() == Opcodes.IFEQ && d.getOpcode() == Opcodes.RETURN) return true;
        if (a instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                && b instanceof MethodInsnNode i && i.owner.equals(CONTEXT) && i.name.equals("getItemInHand")) return false;
        throw new IllegalStateException("usePie has unknown code");
    }

    public static void main(String[] args) throws Exception {
        ClassNode c = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[0]))).accept(c, ClassReader.EXPAND_FRAMES);
        MethodNode m = usePie(c);
        if (patched(m)) { System.out.println("PATCHED"); return; }
        System.out.println("UNPATCHED");
        LabelNode go = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, BLOCK_ITEM));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, go));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(go);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {c.name, CONTEXT, CALLBACK}, 0, new Object[0]));
        m.instructions.insert(guard);
        ClassWriter w = new ClassWriter(0);
        c.accept(w);
        ClassNode out = new ClassNode();
        new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
        for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
        if (!patched(usePie(out))) throw new IllegalStateException("guard is missing after the patch");
        Files.write(Path.of(args[1]), w.toByteArray());
    }
}
"""


def patch_class(data: bytes) -> bytes | None:
    """Return the patched class, or None if it already has the guard."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="delightful_pie_") as td:
        tmp = Path(td)
        source, before, after = tmp / "PatchDelightfulPie.java", tmp / "in.class", tmp / "out.class"
        source.write_text(JAVA, encoding="utf-8")
        before.write_bytes(data)
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchDelightfulPie", before, after],
        ):
            res = subprocess.run([str(part) for part in command], capture_output=True, text=True, check=False)
            if res.returncode:
                raise RuntimeError(res.stdout + res.stderr)
        return after.read_bytes() if after.exists() else None


def run(jar: Path, apply: bool) -> int:
    try:
        with zipfile.ZipFile(jar) as zf:
            patched = patch_class(zf.read(TARGET))
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        print(f"ERROR {jar.name}: {exc}", file=sys.stderr)
        return 2
    if patched is None:
        print(f"{jar.name}: PATCHED")
        return 0
    if not apply:
        print(f"{jar.name}: UNPATCHED")
        return 1
    rewrite_jar_atomic(jar, {TARGET: patched})
    print(f"{jar.name}: PATCHED_OK sha256={sha256_file(jar)}")
    return 0


def self_test(jar: Path) -> int:
    """Patch two copies: same result, a second run changes nothing, and only the target class differs."""
    with tempfile.TemporaryDirectory(prefix="delightful_pie_test_") as td:
        one, two = Path(td) / "one.jar", Path(td) / "two.jar"
        shutil.copyfile(jar, one)
        shutil.copyfile(jar, two)
        ok = run(one, True) == 0 and run(two, True) == 0 and run(one, False) == 0
        digest = sha256_file(one)
        ok = ok and digest == sha256_file(two) and run(one, True) == 0 and digest == sha256_file(one)
        with zipfile.ZipFile(jar) as old, zipfile.ZipFile(one) as new:
            ok = ok and old.namelist() == new.namelist()
            ok = ok and all(n == TARGET or old.read(n) == new.read(n) for n in old.namelist())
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
