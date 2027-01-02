#!/usr/bin/env python3
"""Stop the crash when a feast whose serving has no container is clicked (Farmer's Delight, in FarmersDelight-Suite-26.4.jar).

Since 26.x ItemStack.getCraftingRemainder() returns null, not an empty stack, for an item that leaves nothing behind.
FeastBlock.takeServing took that null for "wrong container" and then asked it for its name, so the game closed on a right
click on a Stuffed Shulker (Ender's Delight):
    NullPointerException: Cannot invoke ItemStackTemplate.create() ... getCraftingRemainder() is null

The Popcorn Box of Corn Delight failed in the same way when it was clicked with an item in the hand.

A serving without a container can be taken with any hand, as in Farmer's Delight for 1.21.1, and it uses up no item.

Usage: patch_fd_feast_no_container_26_4.py --check|--apply|--self-test JAR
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
    "cn/mcmod/corn_delight/block/PopcornBoxBlock.class",
    "vectorwing/farmersdelight/common/block/FeastBlock.class",
]

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchFdFeast {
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

    /** The text "use your bare hand" has no place for the name of the container, so an empty stack will do. */
    static boolean popcorn(ClassNode c) {
        String helper = "oalgocraft$remainder", desc = "(L" + TEMPLATE + ";)L" + STACK + ";";
        for (MethodNode m : c.methods) if (m.name.equals(helper)) return false;
        MethodNode m = method(c, "takeServing");
        MethodInsnNode create = null;
        for (AbstractInsnNode i : m.instructions)
            if (calls(i, TEMPLATE, "create")) { require(create == null && calls(previous(i), STACK, "getCraftingRemainder"), "create"); create = (MethodInsnNode) i; }
        require(create != null, "no create");
        m.instructions.set(create, new MethodInsnNode(Opcodes.INVOKESTATIC, c.name, helper, desc, false));
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, helper, desc, null, null);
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

    static boolean patch(ClassNode c) {
        if (c.name.endsWith("/PopcornBoxBlock")) return popcorn(c);
        MethodNode m = method(c, "takeServing");
        VarInsnNode store = null;
        MethodInsnNode same = null, shrink = null;
        for (AbstractInsnNode i : m.instructions) {
            if (store == null && calls(i, STACK, "getCraftingRemainder") && next(i) instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) store = v;
            if (calls(i, STACK, "isSameItem")) { require(same == null, "isSameItem"); same = (MethodInsnNode) i; }
            if (calls(i, STACK, "shrink")) { require(shrink == null, "shrink"); shrink = (MethodInsnNode) i; }
        }
        require(store != null && same != null && shrink != null, "takeServing");
        require(next(next(store)) instanceof JumpInsnNode, "null check");
        JumpInsnNode none = (JumpInsnNode) next(next(store)), different = (JumpInsnNode) next(same);
        require(none.getOpcode() == Opcodes.IFNULL && different.getOpcode() == Opcodes.IFEQ, "checks");
        if (none.label != different.label) return false;
        AbstractInsnNode one = previous(shrink), held = previous(one), creative = previous(held);
        require(one.getOpcode() == Opcodes.ICONST_1 && held.getOpcode() == Opcodes.ALOAD && creative.getOpcode() == Opcodes.IFNE, "shrink");
        // the frame at the new jump target is the one after the two checks: same locals, empty stack
        LabelNode take = new LabelNode();
        List<Object> locals = new ArrayList<>();
        for (AbstractInsnNode i = m.instructions.getFirst(); i != store; i = i.getNext())
            if (i instanceof FrameNode f) locals = new ArrayList<>(f.local);
        while (locals.size() < 6) locals.add(Opcodes.TOP);
        require(locals.size() == 7 || locals.size() == 6, "locals " + locals);
        if (locals.size() == 6) locals.add(Opcodes.INTEGER);
        locals.add(STACK);
        locals.add(STACK);
        locals.add(TEMPLATE);
        InsnList target = new InsnList();
        target.add(take);
        target.add(new FrameNode(Opcodes.F_NEW, locals.size(), locals.toArray(), 0, new Object[0]));
        m.instructions.insert(different, target);
        none.label = take;
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, store.var));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, ((JumpInsnNode) creative).label));
        m.instructions.insertBefore(held, guard);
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
    with tempfile.TemporaryDirectory(prefix="fd_feast_") as td:
        tmp = Path(td)
        source = tmp / "PatchFdFeast.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchFdFeast", *pairs],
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
    with tempfile.TemporaryDirectory(prefix="fd_feast_test_") as td:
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
