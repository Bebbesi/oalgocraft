#!/usr/bin/env python3
"""Put worn Engineer's Goggles back on the head (Create-Suite-26.4.jar).

Goggles in the head slot of Curios floated next to the shoulder, or above the head with a helmet on. The port of
GogglesModel to MC 26.4 lost the "head" transform of create:block/goggles (5.75 pixels up, scale 1.6). The game
also moves every item layer by half a block now, and Create's PartialItemModelRenderer does it once more.

The patch wraps the drawing in GogglesModel$1.submit:
    ms.pushPose();
    ms.translate(0.5F, 0.5F + 5.75F / 16, 0.5F);   // undo the first half block, then the "head" translation
    ms.scale(1.6F, 1.6F, 1.6F);
    ... draw the model ...
    ms.popPose();

Usage: patch_create_goggles_head_transform_26_4.py --check|--apply|--self-test JAR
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

TARGET = "com/simibubi/create/content/equipment/goggles/GogglesModel$1.class"

JAVA = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchCreateGoggles {
    static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    static final String BUFFER = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource";

    static MethodNode submit(ClassNode c) {
        for (MethodNode m : c.methods)
            if (m.name.equals("submit") && m.desc.startsWith("(Lnet/minecraft/world/item/ItemStack;L" + POSE + ";")) return m;
        throw new IllegalStateException("submit not found");
    }

    static int count(MethodNode m, String owner, String name) {
        int n = 0;
        for (AbstractInsnNode i : m.instructions)
            if (i instanceof MethodInsnNode x && x.owner.equals(owner) && x.name.equals(name)) n++;
        return n;
    }

    static boolean patched(MethodNode m) {
        int push = count(m, POSE, "pushPose"), move = count(m, POSE, "translate");
        int scale = count(m, POSE, "scale"), pop = count(m, POSE, "popPose");
        if (count(m, BUFFER, "<init>") == 1 && count(m, BUFFER, "flush") == 1) {
            if (push == 1 && move == 1 && scale == 1 && pop == 1) return true;
            if (push + move + scale + pop == 0) return false;
        }
        throw new IllegalStateException("submit has unknown code");
    }

    static void call(InsnList l, String name, float... args) {
        l.add(new VarInsnNode(Opcodes.ALOAD, 2));
        for (float f : args) l.add(new LdcInsnNode(f));
        l.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE, name, "(" + "F".repeat(args.length) + ")V", false));
    }

    public static void main(String[] args) throws Exception {
        ClassNode c = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[0]))).accept(c, ClassReader.EXPAND_FRAMES);
        MethodNode m = submit(c);
        if (patched(m)) { System.out.println("PATCHED"); return; }
        System.out.println("UNPATCHED");
        AbstractInsnNode first = null, last = null;
        for (AbstractInsnNode i : m.instructions) {
            if (i instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals(BUFFER)) first = i;
            if (i instanceof MethodInsnNode x && x.owner.equals(BUFFER) && x.name.equals("flush")) last = i;
        }
        InsnList before = new InsnList(), after = new InsnList();
        call(before, "pushPose");
        call(before, "translate", 0.5F, 0.5F + 5.75F / 16, 0.5F);
        call(before, "scale", 1.6F, 1.6F, 1.6F);
        call(after, "popPose");
        m.instructions.insertBefore(first, before);
        m.instructions.insert(last, after);
        m.maxStack = Math.max(m.maxStack, 4);
        ClassWriter w = new ClassWriter(0);
        c.accept(w);
        ClassNode out = new ClassNode();
        new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
        for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
        if (!patched(submit(out))) throw new IllegalStateException("the transform is missing after the patch");
        Files.write(Path.of(args[1]), w.toByteArray());
    }
}
"""


def patch_class(data: bytes) -> bytes | None:
    """Return the patched class, or None if it already has the transform."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_goggles_") as td:
        tmp = Path(td)
        source, before, after = tmp / "PatchCreateGoggles.java", tmp / "in.class", tmp / "out.class"
        source.write_text(JAVA, encoding="utf-8")
        before.write_bytes(data)
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchCreateGoggles", before, after],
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
    with tempfile.TemporaryDirectory(prefix="create_goggles_test_") as td:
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
