#!/usr/bin/env python3
"""Repair the Crafting Card and the Filter Module of RFTools (in McJty-Suite-26.4.jar).

Crafting Card: a right click threw the player out of the world. The locked slot that holds the card was made with
mcjtylib's BaseSlot, which needs an IndexModifier, and the player's inventory has none:
    IllegalArgumentException: Menu inventories must expose an IndexModifier for direct slot changes
The Filter Module has the same kind of slot and builds it on the vanilla Slot. The Crafting Card now does so too.

Filter Module: a click on an item in the inventory did not add it to the filter. Since 26.4 the game calls
slotClicked(SlotWidget, ...), and the screen still overrode slotClicked(Slot, ...).

Usage: patch_rftools_card_clicks_26_4.py --check|--apply|--self-test JAR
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
    "mcjty/rftoolsbase/modules/crafting/items/CraftingCardContainer.class",
    "mcjty/rftoolsbase/modules/crafting/items/CraftingCardContainer$1.class",
    "mcjty/rftoolsbase/modules/filter/client/GuiFilterModule.class",
]

JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchRftoolsCards {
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

    static final String WIDGET = "net/minecraft/client/gui/components/inventory/SlotWidget", SLOT = "Lnet/minecraft/world/inventory/Slot;";
    static final String INPUT = "Lnet/minecraft/world/inventory/ContainerInput;";

    /** slotClicked(SlotWidget, ...) is what the game calls; hand it on to the old slotClicked(Slot, ...). */
    static boolean bridge(ClassNode c) {
        boolean old = false;
        for (MethodNode m : c.methods)
            if (m.name.equals("slotClicked")) {
                if (m.desc.startsWith("(L" + WIDGET)) return false;
                old |= m.desc.equals("(" + SLOT + "II" + INPUT + ")V");
            }
        require(old, "slotClicked");
        MethodNode b = new MethodNode(Opcodes.ACC_PROTECTED, "slotClicked", "(L" + WIDGET + ";II" + INPUT + ")V", null, null);
        LabelNode none = new LabelNode(), call = new LabelNode();
        b.visitVarInsn(Opcodes.ALOAD, 0);
        b.visitVarInsn(Opcodes.ALOAD, 1);
        b.instructions.add(new JumpInsnNode(Opcodes.IFNULL, none));
        b.visitVarInsn(Opcodes.ALOAD, 1);
        b.visitMethodInsn(Opcodes.INVOKEVIRTUAL, WIDGET, "slot", "()" + SLOT, false);
        b.instructions.add(new JumpInsnNode(Opcodes.GOTO, call));
        Object[] locals = {c.name, WIDGET, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/inventory/ContainerInput"};
        b.instructions.add(none);
        b.instructions.add(new FrameNode(Opcodes.F_NEW, 5, locals, 1, new Object[]{c.name}));
        b.visitInsn(Opcodes.ACONST_NULL);
        b.instructions.add(call);
        b.instructions.add(new FrameNode(Opcodes.F_NEW, 5, locals, 2, new Object[]{c.name, "net/minecraft/world/inventory/Slot"}));
        b.visitVarInsn(Opcodes.ILOAD, 2);
        b.visitVarInsn(Opcodes.ILOAD, 3);
        b.visitVarInsn(Opcodes.ALOAD, 4);
        b.visitMethodInsn(Opcodes.INVOKEVIRTUAL, c.name, "slotClicked", "(" + SLOT + "II" + INPUT + ")V", false);
        b.visitInsn(Opcodes.RETURN);
        c.methods.add(b);
        return true;
    }

    static final String CARD = "mcjty/rftoolsbase/modules/crafting/items/CraftingCardContainer", LOCKED = CARD + "$1";
    static final String BASE = "mcjty/lib/container/BaseSlot", VANILLA = "net/minecraft/world/inventory/Slot";
    static final String PLAYER = "net/minecraft/world/entity/player/Player", INVENTORY = "net/minecraft/world/entity/player/Inventory";
    static final String SECTION = "Lnet/minecraft/world/inventory/Slot$Section;";
    static final String SLOT_ARGS = "Lnet/minecraft/world/Container;III" + SECTION + ")V";

    static boolean patch(ClassNode c) {
        if (c.name.equals(LOCKED)) return lockedSlot(c);
        return c.name.equals(CARD) ? createSlot(c) : bridge(c);
    }

    static boolean lockedSlot(ClassNode c) {
        if (c.superName.equals(VANILLA)) return false;
        require(c.superName.equals(BASE) && c.methods.size() == 2 && c.fields.isEmpty(), c.name);
        c.superName = VANILLA;
        c.methods.remove(method(c, "<init>"));
        MethodNode m = new MethodNode(0, "<init>", "(L" + CARD + ";" + SLOT_ARGS, null, null);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitVarInsn(Opcodes.ILOAD, 4);
        m.visitVarInsn(Opcodes.ILOAD, 5);
        m.visitVarInsn(Opcodes.ALOAD, 6);
        m.visitMethodInsn(Opcodes.INVOKESPECIAL, VANILLA, "<init>", "(" + SLOT_ARGS, false);
        m.visitInsn(Opcodes.RETURN);
        c.methods.add(m);
        return true;
    }

    static boolean createSlot(ClassNode c) {
        MethodNode m = method(c, "createSlot");
        MethodInsnNode create = null;
        for (AbstractInsnNode i : m.instructions) if (calls(i, LOCKED, "<init>")) { require(create == null, "slot"); create = (MethodInsnNode) i; }
        require(create != null, "no locked slot");
        if (create.desc.endsWith(SLOT_ARGS)) return false;
        AbstractInsnNode outer = create;
        while (!(outer instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && t.desc.equals(LOCKED))) outer = previous(outer);
        outer = next(next(outer));   // after new and dup: aload_0, the outer container
        require(outer instanceof VarInsnNode v && v.var == 0, "outer");
        while (outer.getNext() != create) m.instructions.remove(outer.getNext());
        InsnList args = new InsnList();
        args.add(new VarInsnNode(Opcodes.ALOAD, 2));
        args.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "getInventory", "()L" + INVENTORY + ";", false));
        args.add(new VarInsnNode(Opcodes.ILOAD, 4));
        args.add(new VarInsnNode(Opcodes.ILOAD, 5));
        args.add(new VarInsnNode(Opcodes.ILOAD, 6));
        args.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/inventory/Slot$Section", "HOTBAR", SECTION));
        m.instructions.insertBefore(create, args);
        create.desc = "(L" + CARD + ";" + SLOT_ARGS;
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
    with tempfile.TemporaryDirectory(prefix="rftools_cards_") as td:
        tmp = Path(td)
        source = tmp / "PatchRftoolsCards.java"
        source.write_text(JAVA, encoding="utf-8")
        pairs, results = [], {}
        for i, (name, data) in enumerate(classes.items()):
            (tmp / f"{i}.in").write_bytes(data)
            pairs += [tmp / f"{i}.in", tmp / f"{i}.out"]
            results[name] = tmp / f"{i}.out"
        sep = ";" if sys.platform == "win32" else ":"
        for command in (
            [javac, "-cp", cp, "-d", tmp, source],
            [java, "-cp", f"{tmp}{sep}{cp}", "PatchRftoolsCards", *pairs],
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
    with tempfile.TemporaryDirectory(prefix="rftools_cards_test_") as td:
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
