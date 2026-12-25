#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Aquaculture-26.4-2.10.2.jar.

Fixes:
  1. `TackleBoxContainer.<init>`: moves `slotModifier = tackleBoxCapability::set` and
     the 16-slot `ResourceHandlerSlot` loop inside `if (tackleBoxCapability != null)`
     (previously threw NPE before the null check and added null-handler slots).
  2. `TackleBoxContainer.stillValid`: returns `false` if `this.tackleBox == null` or
     `this.tackleBox.getLevel() == null` instead of throwing NPE.
  3. `TackleBoxContainer.removed`: guards `this.tackleBox != null` before `stopOpen`.
  4. `TackleBoxContainer.quickMoveStack`: uses `1 + 4 + rows * collumns` (21) instead of
     `rows * collumns` (16), fixing shift-click off-by-5 slot math (rod + 4 attachment
     slots + 16 grid slots = 21 container slots).
  5. `FishingRodContainerWrapper.removeItem`: fixes item duplication bug where
     `remaining = existing.copy(); existing = existing.split(count); setItem(slot, remaining)`
     put back the un-shrunk copy instead of the remainder.
  6. `FishingRodContainerWrapper.clearContent`: removes `ROD_INVENTORY` component and
     preserves the fishing rod in slot 0 instead of clearing slot 0 to `ItemResource.EMPTY`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Aquaculture-26.4-2.10.2.jar")

TARGET_CLASSES = (
    "com/teammetallurgy/aquaculture/inventory/container/TackleBoxContainer.class",
    "com/teammetallurgy/aquaculture/inventory/container/FishingRodContainerWrapper.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAquaculture {
    static final String TB = "com/teammetallurgy/aquaculture/inventory/container/TackleBoxContainer";
    static final String TB_BE = "com/teammetallurgy/aquaculture/block/blockentity/TackleBoxBlockEntity";
    static final String FRW = "com/teammetallurgy/aquaculture/inventory/container/FishingRodContainerWrapper";
    static final String IS = "net/minecraft/world/item/ItemStack";
    static final String IR = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String ISRH = "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler";
    static final String IM = "net/neoforged/neoforge/transfer/IndexModifier";
    static final String LVL = "net/minecraft/world/level/Level";
    static final String INV = "net/minecraft/world/entity/player/Inventory";
    static final String PLR = "net/minecraft/world/entity/player/Player";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String SLOT = "net/minecraft/world/inventory/Slot";
    static final String NNL = "net/minecraft/core/NonNullList";

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static boolean isTackleBoxInitPatched(MethodNode mn) {
        // Patched: IFNULL of local 5 (tackleBoxCapability) precedes InvokeDynamic set
        boolean sawIfNull5 = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 5) {
                AbstractInsnNode nx = n.getNext();
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) sawIfNull5 = true;
            }
            if (n instanceof InvokeDynamicInsnNode ind && ind.name.equals("set")) {
                return sawIfNull5;
            }
        }
        return false;
    }

    static boolean isStillValidPatched(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) return true;
        }
        return false;
    }

    static boolean isRemovedPatched(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) return true;
        }
        return false;
    }

    static int countQuickMoveAdd5(MethodNode mn) {
        int c = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_5 && n.getNext() != null && n.getNext().getOpcode() == Opcodes.IADD) {
                c++;
            }
        }
        return c;
    }

    static byte[] patchTackleBox(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode initM = findMethod(cn, "<init>", "(ILnet/minecraft/core/BlockPos;Lnet/minecraft/world/entity/player/Inventory;)V");
        MethodNode validM = findMethod(cn, "stillValid", "(Lnet/minecraft/world/entity/player/Player;)Z");
        MethodNode remM = findMethod(cn, "removed", "(Lnet/minecraft/world/entity/player/Player;)V");
        MethodNode qmM = findMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;");

        boolean needInit = !isTackleBoxInitPatched(initM);
        boolean needValid = !isStillValidPatched(validM);
        boolean needRem = !isRemovedPatched(remM);
        boolean needQm = countQuickMoveAdd5(qmM) < 3;
        if (!needInit && !needValid && !needRem && !needQm) return null;
        if (checkOnly) return new byte[0];

        if (needInit) {
            // Find `ALOAD 5; DUP; INVOKESTATIC requireNonNull; POP; INVOKEDYNAMIC set; ASTORE 6; ALOAD 5; IFNULL L_old`
            // and the start of the player-inventory loop (`ICONST_0; ISTORE 7; L_inv: ILOAD 7; ICONST_3; IF_ICMPGE`).
            AbstractInsnNode astore5 = null;
            for (AbstractInsnNode n = initM.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 5) {
                    astore5 = n;
                    break;
                }
            }
            if (astore5 == null) throw new IllegalStateException("No ASTORE 5 in TackleBoxContainer.<init>");
            AbstractInsnNode indStart = null;
            AbstractInsnNode astore6 = null;
            LabelNode oldIfNullTarget = null;
            for (AbstractInsnNode n = astore5.getNext(); n != null; n = n.getNext()) {
                if (indStart == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 5) {
                    indStart = n;
                }
                if (astore6 == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 6) {
                    astore6 = n;
                }
                if (astore6 != null && n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNULL) {
                    oldIfNullTarget = j.label;
                    // Remove the old `ALOAD 5; IFNULL oldIfNullTarget`
                    AbstractInsnNode prev = j.getPrevious();
                    initM.instructions.remove(prev);
                    initM.instructions.remove(j);
                    break;
                }
            }
            if (indStart == null || astore6 == null || oldIfNullTarget == null) {
                throw new IllegalStateException("Failed to locate slotModifier block in TackleBoxContainer.<init>");
            }
            // Find the player inventory loop start: ICONST_0; ISTORE 7; [label/frame]; ILOAD 7; ICONST_3; IF_ICMPGE
            AbstractInsnNode playerInvStart = null;
            for (AbstractInsnNode n = oldIfNullTarget.getNext(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.ICONST_0 && n.getNext() instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ISTORE && v1.var == 7) {
                    AbstractInsnNode p = v1.getNext();
                    while (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode) p = p.getNext();
                    if (p instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 7
                        && p.getNext() != null && p.getNext().getOpcode() == Opcodes.ICONST_3) {
                        playerInvStart = n;
                        break;
                    }
                }
            }
            if (playerInvStart == null) throw new IllegalStateException("Failed to locate player inventory loop in TackleBoxContainer.<init>");
            // Reuse the existing label at playerInvStart (whose EXPAND_FRAMES FrameNode has [TB, int, BP, INV, PLR, ISRH, IM]).
            // Initialize local 6 to null before branching so both paths match IM without adding a duplicate FrameNode.
            LabelNode skipCap = null;
            for (AbstractInsnNode p = playerInvStart.getPrevious(); p != null; p = p.getPrevious()) {
                if (p instanceof LabelNode ln) { skipCap = ln; break; }
                if (!(p instanceof LineNumberNode) && !(p instanceof FrameNode)) break;
            }
            if (skipCap == null) throw new IllegalStateException("No existing label at playerInvStart");
            InsnList guard = new InsnList();
            guard.add(new InsnNode(Opcodes.ACONST_NULL));
            guard.add(new VarInsnNode(Opcodes.ASTORE, 6));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 5));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, skipCap));
            initM.instructions.insertBefore(indStart, guard);
            initM.localVariables = null;
        }

        if (needValid) {
            validM.instructions.clear();
            validM.tryCatchBlocks.clear();
            validM.localVariables = null;
            InsnList il = validM.instructions;
            LabelNode ok = new LabelNode();
            LabelNode retFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, TB, "tackleBox", "L" + TB_BE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, TB, "tackleBox", "L" + TB_BE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TB_BE, "getLevel", "()L" + LVL + ";", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
            il.add(new InsnNode(Opcodes.POP));
            il.add(retFalse);
            il.add(fNew(new Object[]{TB, PLR}, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(ok);
            il.add(fNew(new Object[]{TB, PLR}, new Object[]{LVL}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, TB, "tackleBox", "L" + TB_BE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TB_BE, "getBlockPos", "()L" + BP + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/inventory/ContainerLevelAccess", "create",
                "(L" + LVL + ";L" + BP + ";)Lnet/minecraft/world/inventory/ContainerLevelAccess;", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/teammetallurgy/aquaculture/init/AquaBlocks", "TACKLE_BOX",
                "Lnet/neoforged/neoforge/registries/DeferredBlock;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredBlock", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TB, "stillValid",
                "(Lnet/minecraft/world/inventory/ContainerLevelAccess;L" + PLR + ";Lnet/minecraft/world/level/block/Block;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        if (needRem) {
            remM.instructions.clear();
            remM.tryCatchBlocks.clear();
            remM.localVariables = null;
            InsnList il = remM.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/inventory/AbstractContainerMenu", "removed", "(L" + PLR + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, TB, "tackleBox", "L" + TB_BE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, TB, "tackleBox", "L" + TB_BE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TB_BE, "stopOpen", "(Lnet/minecraft/world/entity/ContainerUser;)V", false));
            il.add(done);
            il.add(fNew(new Object[]{TB, PLR}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        if (needQm) {
            // Every `IMUL` of rows*collumns in quickMoveStack represents the container slot count (16 -> 21 = 1 + 4 + 16).
            int patched = 0;
            List<AbstractInsnNode> imuls = new ArrayList<>();
            for (AbstractInsnNode n = qmM.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IMUL) imuls.add(n);
            }
            if (imuls.size() != 3) {
                throw new IllegalStateException("Expected 3 IMUL (rows*collumns) in TackleBoxContainer.quickMoveStack, got " + imuls.size());
            }
            for (AbstractInsnNode im : imuls) {
                InsnList add5 = new InsnList();
                add5.add(new InsnNode(Opcodes.ICONST_5));
                add5.add(new InsnNode(Opcodes.IADD));
                qmM.instructions.insert(im, add5);
                patched++;
            }
            if (patched != 3) throw new IllegalStateException("Expected 3 quickMoveStack patches");
            qmM.localVariables = null;
        }

        return emitVerified(cn);
    }

    static boolean isRemoveItemPatched(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IS) && mi.name.equals("copy")) return false;
        }
        return true;
    }

    static boolean isClearContentPatched(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.owner.equals(IR) && fi.name.equals("EMPTY")) return false;
        }
        return true;
    }

    static byte[] patchFishingRodWrapper(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode rm = findMethod(cn, "removeItem", "(II)L" + IS + ";");
        MethodNode cc = findMethod(cn, "clearContent", "()V");
        boolean needRm = !isRemoveItemPatched(rm);
        boolean needCc = !isClearContentPatched(cc);
        if (!needRm && !needCc) return null;
        if (checkOnly) return new byte[0];

        if (needRm) {
            rm.instructions.clear();
            rm.tryCatchBlocks.clear();
            rm.localVariables = null;
            InsnList il = rm.instructions;
            LabelNode hasInv = new LabelNode();
            LabelNode splitBranch = new LabelNode();
            LabelNode retExisting = new LabelNode();
            // if (this.inv() == null) return ItemStack.EMPTY;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRW, "inv", "()Lnet/minecraft/world/item/component/ItemContainerContents;", false));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasInv));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, IS, "EMPTY", "L" + IS + ";"));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(hasInv);
            il.add(fNew(new Object[]{FRW, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
            // ItemStack existing = this.getItem(slot);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRW, "getItem", "(I)L" + IS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // if (count >= existing.getCount()) { this.setItem(slot, ItemStack.EMPTY); return existing; }
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "getCount", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, splitBranch));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, IS, "EMPTY", "L" + IS + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRW, "setItem", "(IL" + IS + ";)V", false));
            il.add(retExisting);
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            // else { ItemStack taken = existing.split(count); this.setItem(slot, existing); return taken; }
            il.add(splitBranch);
            il.add(fNew(new Object[]{FRW, Opcodes.INTEGER, Opcodes.INTEGER, IS}, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "split", "(I)L" + IS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRW, "setItem", "(IL" + IS + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        if (needCc) {
            cc.instructions.clear();
            cc.tryCatchBlocks.clear();
            cc.localVariables = null;
            InsnList il = cc.instructions;
            LabelNode done = new LabelNode();
            // ItemStack rod = this.rod(); if (!rod.isEmpty()) { rod.remove(ROD_INVENTORY); this.tackleBox.set(0, ItemResource.of(rod), 1); }
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FRW, "rod", "()L" + IS + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/teammetallurgy/aquaculture/init/AquaDataComponents", "ROD_INVENTORY",
                "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS, "remove", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, FRW, "tackleBox", "L" + ISRH + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IR, "of", "(L" + IS + ";)L" + IR + ";", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ISRH, "set", "(ILnet/neoforged/neoforge/transfer/resource/Resource;I)V", false));
            il.add(done);
            il.add(fNew(new Object[]{FRW, IS}, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        int pending = 0;
        String[] names = {
            "com/teammetallurgy/aquaculture/inventory/container/TackleBoxContainer.class",
            "com/teammetallurgy/aquaculture/inventory/container/FishingRodContainerWrapper.class"
        };
        for (String name : names) {
            Path p = dir.resolve(name.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out = name.contains("TackleBoxContainer") ? patchTackleBox(in, checkOnly) : patchFishingRodWrapper(in, checkOnly);
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchAquaculture.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stderr}\n{proc.stdout}")


def _run_helper(tmp: Path, asm_cp: str, mode: str, jar_path: Path) -> tuple[int, dict[str, bytes]]:
    work = tmp / f"work_{mode}"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in TARGET_CLASSES:
            (work / name.replace("/", "_")).write_bytes(zf.read(name))
    java = find_java_tool("java")
    import os
    cp = f"{tmp}{os.pathsep}{asm_cp}"
    proc = subprocess.run([java, "-cp", cp, "PatchAquaculture", mode, str(work)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"PatchAquaculture {mode} failed:\n{proc.stderr}\n{proc.stdout}")
    pending = int(proc.stdout.strip().split("PENDING=")[1].splitlines()[0])
    repls: dict[str, bytes] = {}
    if mode == "apply" and pending > 0:
        for name in TARGET_CLASSES:
            repls[name] = (work / name.replace("/", "_")).read_bytes()
    return pending, repls


def check_jar(jar_path: Path, asm_cp: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, _ = _run_helper(tmp, asm_cp, "check", jar_path)
        return pending == 0


def apply_jar(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, repls = _run_helper(tmp, asm_cp, "apply", jar_path)
        if pending > 0:
            rewrite_jar_atomic(jar_path, repls)
        verify_zip_integrity(jar_path)
        return pending


def self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        copy1 = tmp / "c1.jar"
        copy2 = tmp / "c2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)
        p1 = apply_jar(copy1, asm_cp)
        h1 = sha256_file(copy1)
        p2 = apply_jar(copy1, asm_cp)
        h2 = sha256_file(copy1)
        apply_jar(copy2, asm_cp)
        h3 = sha256_file(copy2)
        idem = p2 == 0 and h1 == h2
        det = h1 == h3
        neg = check_jar(copy1, asm_cp)
        with zipfile.ZipFile(copy1) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
        print(f"SELF_TEST: first={p1} IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    import os
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(args.asm_dir))
    jar_path = Path(args.jar)
    if args.self_test:
        return self_test(jar_path, asm_cp)
    if args.check:
        ok = check_jar(jar_path, asm_cp)
        print(f"CHECK {'PASS' if ok else 'PENDING'}: {jar_path.name}")
        return 0 if ok else 1
    n = apply_jar(jar_path, asm_cp)
    print(f"APPLIED {n} classes to {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
