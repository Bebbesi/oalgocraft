#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Titanium-Suite-26.4.jar (MC 26.4).

Fixes Industrial Foregoing Mycelial Generator item consumption under NeoForge 26.4's
immutable ItemResource Transfer API:

`InventoryComponent.getStackInSlot(int)` returns a fresh detached `ItemStack` copy via
`ItemResource.toStack(amount)`. All 15 item-consuming `*GeneratorType` implementations
called `stack.shrink(1)` on that detached copy without writing it back via
`setStackInSlot(0, ...)`:

1. `FurnaceGeneratorType.getTimeAndPowerGeneration`:
   When burning fuel with no crafting remainder (e.g. `minecraft:coal`, logs, planks):
   - At count > 1: `stack.shrink(1)` mutated only the detached copy (infinite fuel).
   - At count == 1 (every single hopper insertion into an empty slot!): `stack.shrink(1)`
     made `stack.isEmpty() == true` and then executed `stack.getCraftingRemainder().create()`
     without a null check -> guaranteed `NullPointerException` on the server tick thread.

2. 14 other Mycelial generator types:
   - Single-slot (`inputs[0]`): `Crimed`, `Culinary`, `Death`, `Ender`, `Explosive`,
     `Firework`, `Frosty`, `Halitosis`, `NetherStar`, `Pink`, `Potion` (else branch).
   - Tank + catalyst (`inputs[1]`): `Magma`, `Meatallurgic`, `Slimey`.
   All called `stack.shrink(1)` on the detached copy without persisting the decremented
   stack (or `ItemStack.EMPTY` at count 0) back into the slot.

Fix:
- Emits `com/buuz135/industrial/OalgoMycelialHelper.class` with:
    `public static void consumeOne(SidedInventoryComponent<?> inv, int slot)`
  which fetches the stack, shrinks by 1 if non-empty, and persists either the shrunken
  stack or `ItemStack.EMPTY` back with `inv.setStackInSlot(slot, ...)`.
- Rewrites all 15 `getTimeAndPowerGeneration` consume sites to call `consumeOne` using
  OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW`
  frames on the helper, zero `COMPUTE_FRAMES`), verified with `CheckClassAdapter` and
  `BasicVerifier`.

Usage:
  python -B port/tools/patch_w3_if_mycelial_consume_26_4.py --check <jar>
  python -B port/tools/patch_w3_if_mycelial_consume_26_4.py --apply <jar>
  python -B port/tools/patch_w3_if_mycelial_consume_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
HELPER_ENTRY = "com/buuz135/industrial/OalgoMycelialHelper.class"
PKG = "com/buuz135/industrial/block/generator/mycelial/"

TARGET_CLASSES = [
    PKG + "CrimedGeneratorType.class",
    PKG + "CulinaryGeneratorType.class",
    PKG + "DeathGeneratorType.class",
    PKG + "EnderGeneratorType.class",
    PKG + "ExplosiveGeneratorType.class",
    PKG + "FireworkGeneratorType.class",
    PKG + "FrostyGeneratorType.class",
    PKG + "FurnaceGeneratorType.class",
    PKG + "HalitosisGeneratorType.class",
    PKG + "MagmaGeneratorType.class",
    PKG + "MeatallurgicGeneratorType.class",
    PKG + "NetherStarGeneratorType.class",
    PKG + "PinkGeneratorType.class",
    PKG + "PotionGeneratorType.class",
    PKG + "SlimeyGeneratorType.class",
]

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchIfMycelialConsume {
    private static final String HELPER = "com/buuz135/industrial/OalgoMycelialHelper";
    private static final String HELPER_DESC =
            "(Lcom/hrznstudio/titanium/component/inventory/SidedInventoryComponent;I)V";
    private static final String SIDED_INV =
            "com/hrznstudio/titanium/component/inventory/SidedInventoryComponent";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_STACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    private static final String METHOD_NAME = "getTimeAndPowerGeneration";
    private static final String METHOD_DESC =
            "([Lnet/neoforged/neoforge/common/util/ValueIOSerializable;)"
                    + "Lorg/apache/commons/lang3/tuple/Pair;";
    private static final String PKG = "com/buuz135/industrial/block/generator/mycelial/";

    private static final Set<String> INPUT0_SHRINK = Set.of(
            "CrimedGeneratorType", "CulinaryGeneratorType", "DeathGeneratorType",
            "EnderGeneratorType", "ExplosiveGeneratorType", "FrostyGeneratorType",
            "HalitosisGeneratorType", "NetherStarGeneratorType", "PinkGeneratorType"
    );
    private static final Set<String> INPUT1_SHRINK = Set.of(
            "MagmaGeneratorType", "MeatallurgicGeneratorType", "SlimeyGeneratorType"
    );

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode m = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "consumeOne",
                HELPER_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lKeep = new LabelNode();
        LabelNode lSet = new LabelNode();
        LabelNode lEnd = new LabelNode();
        Object[] locals = new Object[] { SIDED_INV, Opcodes.INTEGER, ITEM_STACK };

        // ItemStack stack = inv.getStackInSlot(slot);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SIDED_INV, "getStackInSlot",
                "(I)" + ITEM_STACK_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (!stack.isEmpty())
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));

        // stack.shrink(1);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V", false));

        // inv.setStackInSlot(slot, stack.isEmpty() ? ItemStack.EMPTY : stack);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lKeep));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", ITEM_STACK_DESC));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSet));

        il.add(lKeep);
        il.add(new FrameNode(Opcodes.F_NEW, 3, locals, 2, new Object[] { SIDED_INV, Opcodes.INTEGER }));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));

        il.add(lSet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, locals, 3, new Object[] { SIDED_INV, Opcodes.INTEGER, ITEM_STACK }));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SIDED_INV, "setStackInSlot",
                "(I" + ITEM_STACK_DESC + ")V", false));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 3, locals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(m);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes, HELPER);
        return bytes;
    }

    private static void verifyClass(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isCall(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        if (n == null || n.getOpcode() != opcode || !(n instanceof MethodInsnNode m)) return false;
        return m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc);
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int idx) {
        return n != null && n.getOpcode() == opcode && n instanceof VarInsnNode v && v.var == idx;
    }

    private static boolean isType(AbstractInsnNode n, int opcode, String desc) {
        return n != null && n.getOpcode() == opcode && n instanceof TypeInsnNode t && t.desc.equals(desc);
    }

    private static boolean isAlreadyPatched(MethodNode mn) {
        int helperCalls = 0;
        int shrinkCalls = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKESTATIC, HELPER, "consumeOne", HELPER_DESC)) {
                helperCalls++;
            } else if (isCall(n, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V")) {
                shrinkCalls++;
            }
        }
        return helperCalls == 1 && shrinkCalls == 0;
    }

    private static InsnList makeConsumeCall(int inputIdxOpcode) {
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new InsnNode(inputIdxOpcode));
        call.add(new InsnNode(Opcodes.AALOAD));
        call.add(new TypeInsnNode(Opcodes.CHECKCAST, SIDED_INV));
        call.add(new InsnNode(Opcodes.ICONST_0));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "consumeOne", HELPER_DESC, false));
        return call;
    }

    private static int patchGetStackShrink(MethodNode mn, int inputIdxOpcode) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isVar(n, Opcodes.ALOAD, 1)) continue;
            AbstractInsnNode a1 = nextReal(n.getNext());
            if (a1 == null || a1.getOpcode() != inputIdxOpcode) continue;
            AbstractInsnNode a2 = nextReal(a1.getNext());
            if (a2 == null || a2.getOpcode() != Opcodes.AALOAD) continue;
            AbstractInsnNode a3 = nextReal(a2.getNext());
            if (!isType(a3, Opcodes.CHECKCAST, SIDED_INV)) continue;
            AbstractInsnNode a4 = nextReal(a3.getNext());
            if (a4 == null || a4.getOpcode() != Opcodes.ICONST_0) continue;
            AbstractInsnNode a5 = nextReal(a4.getNext());
            if (!isCall(a5, Opcodes.INVOKEVIRTUAL, SIDED_INV, "getStackInSlot", "(I)" + ITEM_STACK_DESC)) continue;
            AbstractInsnNode a6 = nextReal(a5.getNext());
            if (a6 == null || a6.getOpcode() != Opcodes.ICONST_1) continue;
            AbstractInsnNode a7 = nextReal(a6.getNext());
            if (!isCall(a7, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V")) continue;

            mn.instructions.set(a5, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, HELPER, "consumeOne", HELPER_DESC, false));
            mn.instructions.remove(a6);
            mn.instructions.remove(a7);
            count++;
            n = a5;
        }
        return count;
    }

    private static int patchLocalShrink(MethodNode mn, int localVar) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isVar(n, Opcodes.ALOAD, localVar)) continue;
            AbstractInsnNode a1 = nextReal(n.getNext());
            if (a1 == null || a1.getOpcode() != Opcodes.ICONST_1) continue;
            AbstractInsnNode a2 = nextReal(a1.getNext());
            if (!isCall(a2, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V")) continue;

            mn.instructions.insertBefore(n, makeConsumeCall(Opcodes.ICONST_0));
            mn.instructions.remove(n);
            mn.instructions.remove(a1);
            mn.instructions.remove(a2);
            count++;
            break;
        }
        return count;
    }

    private static int patchFurnace(MethodNode mn) {
        // Match:
        //   ALOAD 2; INVOKEVIRTUAL isEmpty()Z; IFNE lEnd;
        //   ALOAD 2; ICONST_1; INVOKEVIRTUAL shrink(I)V;
        //   ALOAD 2; INVOKEVIRTUAL isEmpty()Z; IFEQ lEnd;
        //   ALOAD 1; ICONST_0; AALOAD; CHECKCAST SidedInv; ICONST_0;
        //   ALOAD 2; INVOKEVIRTUAL getCraftingRemainder()ItemStackTemplate;
        //   INVOKEVIRTUAL create()ItemStack;
        //   INVOKEVIRTUAL setStackInSlot(ILnet/minecraft/world/item/ItemStack;)V;
        //   [lEnd:]
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isVar(n, Opcodes.ALOAD, 2)) continue;
            AbstractInsnNode a1 = nextReal(n.getNext());
            if (!isCall(a1, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z")) continue;
            AbstractInsnNode a2 = nextReal(a1.getNext());
            if (a2 == null || a2.getOpcode() != Opcodes.IFNE || !(a2 instanceof JumpInsnNode j1)) continue;
            LabelNode lEnd = j1.label;

            AbstractInsnNode a3 = nextReal(a2.getNext());
            if (!isVar(a3, Opcodes.ALOAD, 2)) continue;
            AbstractInsnNode a4 = nextReal(a3.getNext());
            if (a4 == null || a4.getOpcode() != Opcodes.ICONST_1) continue;
            AbstractInsnNode a5 = nextReal(a4.getNext());
            if (!isCall(a5, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V")) continue;

            AbstractInsnNode a6 = nextReal(a5.getNext());
            if (!isVar(a6, Opcodes.ALOAD, 2)) continue;
            AbstractInsnNode a7 = nextReal(a6.getNext());
            if (!isCall(a7, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z")) continue;
            AbstractInsnNode a8 = nextReal(a7.getNext());
            if (a8 == null || a8.getOpcode() != Opcodes.IFEQ || !(a8 instanceof JumpInsnNode j2) || j2.label != lEnd) continue;

            AbstractInsnNode a9 = nextReal(a8.getNext());
            if (!isVar(a9, Opcodes.ALOAD, 1)) continue;
            AbstractInsnNode a10 = nextReal(a9.getNext());
            if (a10 == null || a10.getOpcode() != Opcodes.ICONST_0) continue;
            AbstractInsnNode a11 = nextReal(a10.getNext());
            if (a11 == null || a11.getOpcode() != Opcodes.AALOAD) continue;
            AbstractInsnNode a12 = nextReal(a11.getNext());
            if (!isType(a12, Opcodes.CHECKCAST, SIDED_INV)) continue;
            AbstractInsnNode a13 = nextReal(a12.getNext());
            if (a13 == null || a13.getOpcode() != Opcodes.ICONST_0) continue;
            AbstractInsnNode a14 = nextReal(a13.getNext());
            if (!isVar(a14, Opcodes.ALOAD, 2)) continue;
            AbstractInsnNode a15 = nextReal(a14.getNext());
            if (!isCall(a15, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCraftingRemainder",
                    "()Lnet/minecraft/world/item/ItemStackTemplate;")) continue;
            AbstractInsnNode a16 = nextReal(a15.getNext());
            if (!isCall(a16, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate", "create",
                    "()" + ITEM_STACK_DESC)) continue;
            AbstractInsnNode a17 = nextReal(a16.getNext());
            if (!isCall(a17, Opcodes.INVOKEVIRTUAL, SIDED_INV, "setStackInSlot",
                    "(I" + ITEM_STACK_DESC + ")V")) continue;

            // Remove all instructions strictly from n through a17 (keep labels/lines/frames?
            // Remove interior frames/labels only after verifying nothing outside jumps to them).
            Set<AbstractInsnNode> span = new HashSet<>();
            for (AbstractInsnNode cur = n; cur != null; cur = cur.getNext()) {
                span.add(cur);
                if (cur == a17) break;
            }
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                if (span.contains(cur)) continue;
                if (cur instanceof JumpInsnNode j && span.contains(j.label)) {
                    throw new IllegalStateException("External jump enters FurnaceGeneratorType patch span");
                }
            }
            mn.instructions.insertBefore(n, makeConsumeCall(Opcodes.ICONST_0));
            AbstractInsnNode cur = n;
            while (cur != null) {
                AbstractInsnNode nxt = cur.getNext();
                mn.instructions.remove(cur);
                if (cur == a17) break;
                cur = nxt;
            }
            count++;
            break;
        }
        return count;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        List<String> all = new ArrayList<>();
        for (String s : INPUT0_SHRINK) all.add(s);
        for (String s : INPUT1_SHRINK) all.add(s);
        all.add("FireworkGeneratorType");
        all.add("PotionGeneratorType");
        all.add("FurnaceGeneratorType");
        Collections.sort(all);

        int pending = 0;
        int already = 0;
        int applied = 0;

        Path helperIn = inDir.resolve(HELPER + ".class");
        boolean helperPresent = Files.exists(helperIn);
        if ("check".equals(mode) && !helperPresent) {
            pending++;
            System.out.println("PENDING_HELPER: " + HELPER + ".class");
        }
        if ("apply".equals(mode)) {
            byte[] hb = buildHelper();
            Path hp = outDir.resolve(HELPER + ".class");
            Files.createDirectories(hp.getParent());
            Files.write(hp, hb);
        }

        for (String simple : all) {
            String rel = PKG + simple + ".class";
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) {
                throw new IllegalStateException("Missing target class: " + rel);
            }
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            MethodNode target = null;
            for (MethodNode mn : cn.methods) {
                if (mn.name.equals(METHOD_NAME) && mn.desc.equals(METHOD_DESC)) {
                    target = mn;
                    break;
                }
            }
            if (target == null) {
                throw new IllegalStateException("Missing " + METHOD_NAME + " in " + rel);
            }
            if (isAlreadyPatched(target)) {
                already++;
                if ("apply".equals(mode)) {
                    Path op = outDir.resolve(rel);
                    Files.createDirectories(op.getParent());
                    Files.write(op, raw);
                }
                continue;
            }
            pending++;
            if ("check".equals(mode)) {
                System.out.println("PENDING: " + rel);
                continue;
            }
            int hits;
            if (INPUT0_SHRINK.contains(simple)) {
                hits = patchGetStackShrink(target, Opcodes.ICONST_0);
            } else if (INPUT1_SHRINK.contains(simple)) {
                hits = patchGetStackShrink(target, Opcodes.ICONST_1);
            } else if (simple.equals("FireworkGeneratorType")) {
                hits = patchLocalShrink(target, 2);
            } else if (simple.equals("PotionGeneratorType")) {
                hits = patchLocalShrink(target, 3);
            } else if (simple.equals("FurnaceGeneratorType")) {
                hits = patchFurnace(target);
            } else {
                throw new IllegalStateException("Unhandled class: " + simple);
            }
            if (hits != 1) {
                throw new IllegalStateException("Expected 1 patch site in " + rel + ", got " + hits);
            }
            if (!isAlreadyPatched(target)) {
                throw new IllegalStateException("Post-patch check failed in " + rel);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClass(out, cn.name);
            Path op = outDir.resolve(rel);
            Files.createDirectories(op.getParent());
            Files.write(op, out);
            applied++;
        }

        if ("check".equals(mode)) {
            System.out.println("CHECK_PENDING=" + pending + " ALREADY=" + already);
            System.exit(pending == 0 ? 0 : 1);
        } else {
            System.out.println("APPLIED=" + applied + " ALREADY=" + already + " HELPER_NEW=" + (!helperPresent));
        }
    }
}
"""


def _compile_patcher(work: Path) -> str:
    asm_jars = find_asm_paths()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work / "PatchIfMycelialConsume.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", cp, "-d", str(work), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{work}{os.pathsep}{cp}"


def _extract_targets(jar: Path, dst: Path) -> None:
    if not jar.is_file():
        raise FileNotFoundError(f"Missing jar: {jar}")
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        if HELPER_ENTRY in names:
            out = dst / HELPER_ENTRY
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(HELPER_ENTRY))
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Jar {jar.name} missing required entry {rel}")
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(rel))


def _check_jar(jar: Path) -> int:
    try:
        with zipfile.ZipFile(jar, "r") as zf:
            names = set(zf.namelist())
            if not any(rel in names for rel in TARGET_CLASSES):
                print(f"[ERROR] {jar} does not contain IF MycelialGeneratorType classes", file=sys.stderr)
                return 2
    except (OSError, zipfile.BadZipFile) as exc:
        print(f"[ERROR] Invalid jar {jar}: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="if_mycelial_chk_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        try:
            _extract_targets(jar, in_dir)
            cp = _compile_patcher(work)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        java = find_java_tool("java")
        proc = subprocess.run(
            [java, "-cp", cp, "PatchIfMycelialConsume", "check", str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            print(proc.stderr.strip(), file=sys.stderr)
        return proc.returncode


def _apply_jar(jar: Path) -> int:
    try:
        chk = _check_jar(jar)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    if chk == 0:
        print(f"[OK] Already patched: {jar}")
        return 0
    if chk == 2:
        return 2

    with tempfile.TemporaryDirectory(prefix="if_mycelial_app_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        try:
            _extract_targets(jar, in_dir)
            cp = _compile_patcher(work)
            java = find_java_tool("java")
            proc = subprocess.run(
                [java, "-cp", cp, "PatchIfMycelialConsume", "apply", str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.returncode != 0:
                print(proc.stderr.strip(), file=sys.stderr)
                return 2

            replacements: dict[str, bytes] = {
                HELPER_ENTRY: (out_dir / HELPER_ENTRY).read_bytes(),
            }
            for rel in TARGET_CLASSES:
                replacements[rel] = (out_dir / rel).read_bytes()

            tmp_jar = work / jar.name
            seen: set[str] = set()
            with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name) or name in seen:
                        continue
                    seen.add(name)
                    if name in replacements:
                        zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = info.compress_type
                        zout.writestr(zi, replacements[name])
                    else:
                        data = zin.read(name)
                        zi = zipfile.ZipInfo(name, date_time=info.date_time)
                        zi.compress_type = info.compress_type
                        zout.writestr(zi, data)
                for name, data in sorted(replacements.items()):
                    if name not in seen:
                        zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, data)

            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar)
            print(f"[PATCHED] {jar} sha256={sha256_file(jar)}")
            return 0
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2


def _self_test(jar: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="if_mycelial_st_") as td:
        work = Path(td)
        bad = work / "not_a_jar.jar"
        bad.write_bytes(b"invalid")
        neg_rc = _check_jar(bad)
        if neg_rc != 2:
            print(f"[FAIL] NEG_RC={neg_rc} (expected 2)", file=sys.stderr)
            return 2

        copy1 = work / "copy1.jar"
        copy2 = work / "copy2.jar"
        shutil.copy2(jar, copy1)
        shutil.copy2(jar, copy2)

        pre_rc = _check_jar(copy1)
        if pre_rc not in (0, 1):
            print(f"[FAIL] pre_rc={pre_rc}", file=sys.stderr)
            return 2

        if _apply_jar(copy1) != 0:
            return 2
        post_rc = _check_jar(copy1)
        sha1 = sha256_file(copy1)
        if _apply_jar(copy1) != 0:
            return 2
        sha1_idem = sha256_file(copy1)

        if _apply_jar(copy2) != 0:
            return 2
        sha2 = sha256_file(copy2)

        with zipfile.ZipFile(copy1, "r") as zf:
            bad_zip = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))

        idem = sha1 == sha1_idem
        det = sha1 == sha2
        print(f"SELFTEST pre={pre_rc} post={post_rc} IDEM={idem} DET={det} NEG_RC={neg_rc} bad_zip={bad_zip} dups={dups} sha={sha1[:16]}")
        if post_rc != 0 or not idem or not det or bad_zip is not None or dups != 0:
            return 2
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch IF MycelialGeneratorType detached-copy shrink & Furnace NPE")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", type=Path, help="Check if jar is patched (0=yes, 1=no, 2=err)")
    grp.add_argument("--apply", type=Path, help="Apply patch atomically to jar")
    grp.add_argument("--self-test", type=Path, help="Run idempotency/determinism/negative self-test on a temp copy")
    args = ap.parse_args()
    if args.check:
        return _check_jar(args.check)
    if args.apply:
        return _apply_jar(args.apply)
    return _self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
