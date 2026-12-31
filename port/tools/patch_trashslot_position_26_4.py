#!/usr/bin/env python3
"""Keep the trash slot of TrashSlot out of the inventory (QoL-Bundle-26.4.jar).

TrashSlot stores one position per menu type, relative to the top left corner of the screen's panel. All
Sophisticated Backpacks share one menu type but not one size. The position of a small backpack is in the middle
of the player's inventory in a diamond backpack, and the position of a diamond backpack is off screen in a small
one.

The patch adds oalgo$anchor() to TrashSlotComponent and calls it at the end of the constructor, so each time a
screen opens:
  - a slot that is attached to an edge or corner goes to the same edge or corner of this screen;
  - a slot that was put down freely, or whose edge is too short here, stays where it is inside the window. If it
    covers the panel there, it goes to the default corner.

Usage: patch_trashslot_position_26_4.py --check|--apply|--self-test JAR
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

TARGET = "net/blay09/mods/trashslot/client/gui/TrashSlotComponent.class"

JAVA = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchTrashSlot {
    static final String T = "net/blay09/mods/trashslot/", API = T + "api/layout/";
    static final String SELF = T + "client/gui/TrashSlotComponent", SETTINGS = T + "client/ContainerSettings";
    static final String LAYOUT = API + "TrashContainerLayout", CONTEXT = API + "TrashSlotContainerContext";
    static final String SNAP = API + "Snap", VISUAL = API + "SlotVisual";
    static final String SCREEN = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";
    static final String ID = "net/minecraft/resources/Identifier", OPTIONAL = "java/util/Optional";
    static final String NAME = "oalgo$anchor";
    static MethodNode m;

    static MethodNode constructor(ClassNode c) {
        for (MethodNode x : c.methods) if (x.name.equals("<init>")) return x;
        throw new IllegalStateException("constructor not found");
    }

    static void need(ClassNode c, String name, String desc) {
        for (MethodNode x : c.methods) if (x.name.equals(name) && x.desc.equals(desc)) return;
        throw new IllegalStateException(name + desc + " not found");
    }

    static boolean patched(ClassNode c) {
        if (!c.name.equals(SELF)) throw new IllegalStateException("unknown class " + c.name);
        need(c, "getAbsoluteSlotX", "()I");
        need(c, "getAbsoluteSlotY", "()I");
        need(c, "toRelativeX", "(I)I");
        need(c, "toRelativeY", "(I)I");
        need(c, "resolveCollision", "(IILjava/util/List;)Lorg/joml/Vector2i;");
        boolean method = c.methods.stream().anyMatch(x -> x.name.equals(NAME)), call = false;
        for (AbstractInsnNode i : constructor(c).instructions)
            if (i instanceof MethodInsnNode x && x.name.equals(NAME)) call = true;
        if (method != call) throw new IllegalStateException("half patched");
        return method;
    }

    static void field(String name, String type) {
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitFieldInsn(Opcodes.GETFIELD, SELF, name, "L" + type + ";");
    }

    static void call(String owner, String name, String desc) {
        boolean itf = owner.equals(LAYOUT);
        m.visitMethodInsn(itf ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL, owner, name, desc, itf);
    }

    /** Leaves optional.orElse(null) in a local, or jumps to otherwise if there is no value. */
    static void valueOr(String type, int local, Label otherwise) {
        m.visitInsn(Opcodes.ACONST_NULL);
        call(OPTIONAL, "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;");
        m.visitTypeInsn(Opcodes.CHECKCAST, type);
        m.visitVarInsn(Opcodes.ASTORE, local);
        m.visitVarInsn(Opcodes.ALOAD, local);
        m.visitJumpInsn(Opcodes.IFNULL, otherwise);
    }

    /** local = clamp(local, -offset, max(-offset, screen - size - offset)), the limits TrashSlot has for dragging. */
    static void clamp(int local, String offset, String screen, String size) {
        m.visitVarInsn(Opcodes.ILOAD, local);
        m.visitInsn(Opcodes.I2L);
        for (int i = 0; i < 2; i++) {
            field("visual", VISUAL);
            call(VISUAL, offset, "()I");
            m.visitInsn(Opcodes.INEG);
        }
        field("screen", SCREEN);
        m.visitFieldInsn(Opcodes.GETFIELD, SCREEN, screen, "I");
        for (String part : new String[] {size, offset}) {
            field("visual", VISUAL);
            call(VISUAL, part, "()I");
            m.visitInsn(Opcodes.ISUB);
        }
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false);
        m.visitVarInsn(Opcodes.ISTORE, local);
    }

    /** Leaves layout.name(context) on the stack. */
    static void layoutCall(String name, String type) {
        field("layout", LAYOUT);
        field("context", CONTEXT);
        call(LAYOUT, name, "(L" + CONTEXT + ";)L" + type + ";");
    }

    /** Leaves the keys or values of layout.getSnaps(context) on the stack, as a list. */
    static void listOf(String part) {
        String type = part.equals("values") ? "java/util/Collection" : "java/util/Set";
        m.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
        m.visitInsn(Opcodes.DUP);
        layoutCall("getSnaps", "java/util/Map");
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map", part, "()L" + type + ";", true);
        m.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false);
    }

    /** Puts the position of the snap in local 4 into x and y, or jumps to otherwise if it has none here. */
    static void snapPosition(Label otherwise) {
        for (int i = 1; i <= 2; i++) {
            m.visitVarInsn(Opcodes.ALOAD, 4);
            field("context", CONTEXT);
            m.visitVarInsn(Opcodes.ILOAD, i);
            call(SNAP, i == 1 ? "x" : "y", "(L" + CONTEXT + ";I)L" + OPTIONAL + ";");
            valueOr("java/lang/Integer", 4 + i, otherwise);
        }
        for (int i = 1; i <= 2; i++) {
            m.visitVarInsn(Opcodes.ALOAD, 4 + i);
            call("java/lang/Integer", "intValue", "()I");
            m.visitVarInsn(Opcodes.ISTORE, i);
        }
    }

    static MethodNode anchor() {
        m = new MethodNode(Opcodes.ACC_PRIVATE, NAME, "()V", null, null);
        Label free = new Label(), store = new Label();
        Object[] locals = {SELF, Opcodes.INTEGER, Opcodes.INTEGER};
        m.visitCode();
        for (int i = 1; i <= 2; i++) {
            m.visitVarInsn(Opcodes.ALOAD, 0);
            call(SELF, i == 1 ? "getAbsoluteSlotX" : "getAbsoluteSlotY", "()I");
            m.visitVarInsn(Opcodes.ISTORE, i);
        }
        field("settings", SETTINGS);
        call(SETTINGS, "getSnap", "()L" + ID + ";");
        m.visitVarInsn(Opcodes.ASTORE, 3);
        m.visitVarInsn(Opcodes.ALOAD, 3);
        m.visitJumpInsn(Opcodes.IFNULL, free);
        field("layout", LAYOUT);
        field("context", CONTEXT);
        m.visitVarInsn(Opcodes.ALOAD, 3);
        call(LAYOUT, "getSnap", "(L" + CONTEXT + ";L" + ID + ";)L" + OPTIONAL + ";");
        valueOr(SNAP, 4, free);
        snapPosition(free);
        m.visitJumpInsn(Opcodes.GOTO, store);

        m.visitLabel(free);
        m.visitFrame(Opcodes.F_NEW, 3, locals, 0, new Object[0]);
        field("settings", SETTINGS);
        m.visitInsn(Opcodes.ACONST_NULL);
        call(SETTINGS, "setSnap", "(L" + ID + ";)V");
        clamp(1, "getOffsetX", "width", "getWidth");
        clamp(2, "getOffsetY", "height", "getHeight");
        // resolveCollision only moves a slot that covers the panel. Its result can still cover another part.
        Label covers = new Label();
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ILOAD, 1);
        m.visitVarInsn(Opcodes.ILOAD, 2);
        layoutCall("getAllBounds", "java/util/List");
        call(SELF, "resolveCollision", "(IILjava/util/List;)Lorg/joml/Vector2i;");
        m.visitVarInsn(Opcodes.ASTORE, 3);
        for (int i = 1; i <= 2; i++) {
            m.visitVarInsn(Opcodes.ALOAD, 3);
            call("org/joml/Vector2i", i == 1 ? "x" : "y", "()I");
            m.visitVarInsn(Opcodes.ILOAD, i);
            m.visitJumpInsn(Opcodes.IF_ICMPNE, covers);
        }
        m.visitJumpInsn(Opcodes.GOTO, store);

        m.visitLabel(covers);
        m.visitFrame(Opcodes.F_NEW, 3, locals, 0, new Object[0]);
        layoutCall("getDefaultSnap", OPTIONAL);
        valueOr(SNAP, 4, store);
        listOf("values");
        m.visitVarInsn(Opcodes.ALOAD, 4);
        call("java/util/ArrayList", "indexOf", "(Ljava/lang/Object;)I");
        m.visitVarInsn(Opcodes.ISTORE, 3);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitJumpInsn(Opcodes.IFLT, store);
        snapPosition(store);
        field("settings", SETTINGS);
        listOf("keySet");
        m.visitVarInsn(Opcodes.ILOAD, 3);
        call("java/util/ArrayList", "get", "(I)Ljava/lang/Object;");
        m.visitTypeInsn(Opcodes.CHECKCAST, ID);
        call(SETTINGS, "setSnap", "(L" + ID + ";)V");

        m.visitLabel(store);
        m.visitFrame(Opcodes.F_NEW, 3, locals, 0, new Object[0]);
        for (int i = 1; i <= 2; i++) {
            field("settings", SETTINGS);
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitVarInsn(Opcodes.ILOAD, i);
            call(SELF, i == 1 ? "toRelativeX" : "toRelativeY", "(I)I");
            call(SETTINGS, i == 1 ? "setSlotX" : "setSlotY", "(I)V");
        }
        m.visitInsn(Opcodes.RETURN);
        m.visitMaxs(8, 7);
        m.visitEnd();
        return m;
    }

    public static void main(String[] args) throws Exception {
        ClassNode c = new ClassNode();
        new ClassReader(Files.readAllBytes(Path.of(args[0]))).accept(c, ClassReader.EXPAND_FRAMES);
        if (patched(c)) { System.out.println("PATCHED"); return; }
        System.out.println("UNPATCHED");
        InsnList l = constructor(c).instructions;
        AbstractInsnNode end = l.getLast();
        while (end.getOpcode() != Opcodes.RETURN) end = end.getPrevious();
        l.insertBefore(end, new VarInsnNode(Opcodes.ALOAD, 0));
        l.insertBefore(end, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SELF, NAME, "()V", false));
        c.methods.add(anchor());
        ClassWriter w = new ClassWriter(0);
        c.accept(w);
        ClassNode out = new ClassNode();
        new ClassReader(w.toByteArray()).accept(out, ClassReader.EXPAND_FRAMES);
        for (MethodNode x : out.methods) new Analyzer<>(new BasicVerifier()).analyze(out.name, x);
        if (!patched(out)) throw new IllegalStateException("the method is missing after the patch");
        Files.write(Path.of(args[1]), w.toByteArray());
    }
}
"""


def patch_class(data: bytes) -> bytes | None:
    """Return the patched class, or None if it already has the method."""
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="trashslot_") as td:
        tmp = Path(td)
        source, before, after = tmp / "PatchTrashSlot.java", tmp / "in.class", tmp / "out.class"
        source.write_text(JAVA, encoding="utf-8")
        before.write_bytes(data)
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchTrashSlot", before, after],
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
    with tempfile.TemporaryDirectory(prefix="trashslot_test_") as td:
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
