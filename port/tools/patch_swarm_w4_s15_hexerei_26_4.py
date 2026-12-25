#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for hexerei-26.4.jar
(Wave 4 Slice 15 — deep audit follow-up to v25_s15).

Fixes proven runtime bugs verified in bytecode & MC 26.4 APIs:
  1. `MixingCauldronTile.removeItem(int, int)` and `BroomEntity.removeItem(int, int)`:
     Removes `if (itemStack.getCount() < 1) itemStack.setCount(1);` which mutated the global
     `ItemStack.EMPTY` singleton's count to 1 whenever removing from an empty slot.
  2. `BroomActivateToServer`, `BroomAskForSyncPacket`, `BroomDamageBrushToServer`,
     `BroomSyncFloatModeToServer`:
     Replaces `server.overworld().getEntity(this.sourceId)` with `player.level().getEntity(this.sourceId)`
     (matching `BroomDamageMiscToServer`), fixing broom controls/sync/durability/float-mode outside
     the Overworld (Nether, End, modded dimensions).
  3. `MixingCauldronTile`:
     - `craft()` (`FluidMixingRecipe` branch): checks output slot compatibility before crafting
       (unless recipe output is empty) so slot 8 items are never silently overwritten/deleted.
     - `craftTheItem(ItemStack)`: matches with `isSameItemSameComponents` (not `isSameItem`),
       clamps added count to `maxStackSize`, and copies before storing.
     - `lambda$craft$*`: removes mid-stream `PotionMixingRecipes.ALL = null` mutation.
     - `setContents(List, Player)`: clamps loop bound to `Math.min(stacks.size(), 8)` to prevent
       `IndexOutOfBoundsException` and packet overwrites of output slot 8 / sigil slot 9.
  4. `HerbJarTile.putItems(int, ItemStack, int)`:
     On empty jar, inserts `stack.copyWithCount(min(count, stack.getCount(), 1024))` and shrinks
     `stack` by that same amount (fixes dupe when `count < stack.getCount()` and enforces 1024 cap).
  5. `SunshineCandleEffect.tick`:
     Null-checks `candleData.effectParticle` before `!isEmpty()` (matches client-side check).
  6. `PotionCandleEffect.spawnParticles`:
     Checks `!particle.isEmpty()` before `random.nextInt(particle.size())` (prevents bound=0 crash).
  7. `OwlCourierDepotSavedData.invNbt`:
     Null-checks `this.depots.get(pos)` before reading `.items`.
  8. `PaintSystemSavedData.load`:
     Uses `DataResult.result()` instead of `getOrThrow()` so one corrupt paint entry does not
     crash world load.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, `CheckClassAdapter`, and `BasicVerifier`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\hexerei-26.4.jar")

TARGET_CLASSES = (
    "net/joefoxe/hexerei/tileentity/MixingCauldronTile.class",
    "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity.class",
    "net/joefoxe/hexerei/util/message/BroomActivateToServer.class",
    "net/joefoxe/hexerei/util/message/BroomAskForSyncPacket.class",
    "net/joefoxe/hexerei/util/message/BroomDamageBrushToServer.class",
    "net/joefoxe/hexerei/util/message/BroomSyncFloatModeToServer.class",
    "net/joefoxe/hexerei/tileentity/HerbJarTile.class",
    "net/joefoxe/hexerei/data/candle/SunshineCandleEffect.class",
    "net/joefoxe/hexerei/data/candle/PotionCandleEffect.class",
    "net/joefoxe/hexerei/data/owl/OwlCourierDepotSavedData.class",
    "net/joefoxe/hexerei/data/books/PaintSystemSavedData.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchW4S15Hexerei {
    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] bytes = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(vcn.name, m);
        }
        return bytes;
    }

    static ClassNode read(Path p) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static boolean fixRemoveItemNoEmptyMutate(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("removeItem") || !m.desc.equals("(II)Lnet/minecraft/world/item/ItemStack;")) continue;
            boolean hasSetCount = false;
            for (AbstractInsnNode n : m.instructions) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("setCount")) {
                    hasSetCount = true;
                    break;
                }
            }
            if (!hasSetCount) return false;
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            if (m.localVariables != null) m.localVariables.clear();
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "items", "Lnet/minecraft/core/NonNullList;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/ContainerHelper", "removeItem", "(Ljava/util/List;II)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            m.maxStack = 3;
            m.maxLocals = 3;
            return true;
        }
        throw new IllegalStateException("removeItem(II) not found in " + cn.name);
    }

    static byte[] patchBroomEntity(ClassNode cn) throws Exception {
        return fixRemoveItemNoEmptyMutate(cn) ? writeAndVerify(cn) : null;
    }

    static byte[] patchBroomPacket(ClassNode cn) throws Exception {
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("onServerReceived")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/MinecraftServer")
                        && mi.name.equals("overworld") && mi.desc.equals("()Lnet/minecraft/server/level/ServerLevel;")) {
                    AbstractInsnNode prev = mi.getPrevious();
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                        vi.var = 2;
                        m.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL,
                            "net/minecraft/server/level/ServerPlayer",
                            "level",
                            "()Lnet/minecraft/server/level/ServerLevel;",
                            false
                        ));
                        changed = true;
                    }
                }
                n = next;
            }
        }
        return changed ? writeAndVerify(cn) : null;
    }

    static byte[] patchMixingCauldronTile(ClassNode cn) throws Exception {
        String canOutName = "oalgo$canOutputFluidRecipe";
        String canOutDesc = "(Lnet/joefoxe/hexerei/tileentity/MixingCauldronTile;Lnet/minecraft/world/item/ItemStack;)Z";
        String storeName = "oalgo$storeOutputSafe";
        String storeDesc = "(Lnet/joefoxe/hexerei/tileentity/MixingCauldronTile;Lnet/minecraft/world/item/ItemStack;)V";
        String limitName = "oalgo$inputSlotLimit";
        String limitDesc = "(I)I";
        if (hasMethod(cn, canOutName, canOutDesc)) return null;

        boolean changed = fixRemoveItemNoEmptyMutate(cn);

        // 1. oalgo$canOutputFluidRecipe(tile, output)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, canOutName, canOutDesc, null, null);
            InsnList il = h.instructions;
            LabelNode retTrue = new LabelNode();
            LabelNode retFalse = new LabelNode();
            LabelNode checkSame = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack", "isSameItemSameComponents", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, retTrue));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retTrue);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 2;
            h.maxLocals = 3;
            cn.methods.add(h);
        }
        // 2. oalgo$storeOutputSafe(tile, output)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, storeName, storeDesc, null, null);
            InsnList il = h.instructions;
            LabelNode doSet = new LabelNode();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getItem", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, doSet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack", "isSameItemSameComponents", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, doSet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "setCount", "(I)V", false));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(doSet);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setItem", "(ILnet/minecraft/world/item/ItemStack;)V", false));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 3;
            h.maxLocals = 3;
            cn.methods.add(h);
        }
        // 3. oalgo$inputSlotLimit(size) -> Math.min(size, 8)
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, limitName, limitDesc, null, null);
            InsnList il = h.instructions;
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 2;
            h.maxLocals = 1;
            cn.methods.add(h);
        }

        int craftGuardHits = 0, storeHits = 0, nullAllRemoved = 0, limitHits = 0;
        // Clear localVariables on modified craftTheItem/setContents? Only needed when labels deleted; also guard setContents
        for (MethodNode m : cn.methods) {
            if (m.name.equals("craft") && m.desc.equals("()V")) {
                // In FluidMixingRecipe loop: match `aload 0; getfield crafted; ifne Lskip; iload 20; ifeq Lskip`
                // (avoids MixingCauldronRecipe loop's earlier `iload 20; ifeq` where slot 15 is FluidStack).
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                            && fi.owner.equals(cn.name) && fi.name.equals("crafted") && fi.desc.equals("Z")) {
                        AbstractInsnNode ifne = nextReal(fi);
                        AbstractInsnNode il20 = nextReal(ifne);
                        AbstractInsnNode ifeq = nextReal(il20);
                        if (ifne instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNE
                                && il20 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 20
                                && ifeq instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFEQ
                                && j1.label == j2.label) {
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 15));
                            guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, canOutName, canOutDesc, false));
                            guard.add(new JumpInsnNode(Opcodes.IFEQ, j2.label));
                            m.instructions.insert(j2, guard);
                            craftGuardHits++;
                            changed = true;
                            break;
                        }
                    }
                }
            } else if (m.name.equals("craftTheItem")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("isSameItem")) {
                        // Back up to `aload 1` before `aload 0; bipush 8; invokevirtual getItem; invokestatic isSameItem`
                        AbstractInsnNode p = mi.getPrevious();
                        while (p != null && !(p instanceof VarInsnNode vv && vv.getOpcode() == Opcodes.ALOAD && vv.var == 1)) {
                            p = p.getPrevious();
                        }
                        if (p == null) throw new IllegalStateException("craftTheItem start not found");
                        if (m.localVariables != null) m.localVariables.clear();
                        InsnList tail = new InsnList();
                        tail.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        tail.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        tail.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, storeName, storeDesc, false));
                        tail.add(new InsnNode(Opcodes.RETURN));
                        // Remove everything from p to end
                        AbstractInsnNode cur = p;
                        while (cur != null) {
                            AbstractInsnNode nx = cur.getNext();
                            m.instructions.remove(cur);
                            cur = nx;
                        }
                        m.instructions.add(tail);
                        storeHits++;
                        changed = true;
                        break;
                    }
                }
            } else if (m.name.startsWith("lambda$craft$")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nx = n.getNext();
                    if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                            && fi.owner.equals("net/joefoxe/hexerei/fluid/PotionMixingRecipes")
                            && fi.name.equals("ALL")) {
                        AbstractInsnNode prev = n.getPrevious();
                        if (prev instanceof InsnNode ii && ii.getOpcode() == Opcodes.ACONST_NULL) {
                            m.instructions.remove(prev);
                            m.instructions.remove(n);
                            nullAllRemoved++;
                            changed = true;
                        }
                    }
                    n = nx;
                }
            } else if (m.name.equals("setContents")) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size") && mi.desc.equals("()I")) {
                        m.instructions.insert(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, limitName, limitDesc, false));
                        limitHits++;
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (craftGuardHits != 1 || storeHits != 1 || nullAllRemoved != 1 || limitHits != 1) {
            throw new IllegalStateException(
                "MixingCauldronTile mismatch: craftGuard=" + craftGuardHits
                + " store=" + storeHits + " nullAll=" + nullAllRemoved + " limit=" + limitHits
            );
        }
        return changed ? writeAndVerify(cn) : null;
    }

    static byte[] patchHerbJarTile(ClassNode cn) throws Exception {
        String hName = "oalgo$putEmptySafe";
        String hDesc = "(Lnet/joefoxe/hexerei/items/JarHandler;Lnet/minecraft/world/item/ItemStack;ILnet/joefoxe/hexerei/tileentity/HerbJarTile;)I";
        if (hasMethod(cn, hName, hDesc)) return null;
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            InsnList il = h.instructions;
            // int n = Math.min(Math.min(count, stack.getCount()), 1024);
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            // if (n <= 0) return 0;
            LabelNode pos = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFGT, pos));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(pos);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"net/joefoxe/hexerei/items/JarHandler", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, cn.name, Opcodes.INTEGER}, 0, new Object[0]));
            // handler.insertItem(0, stack.copyWithCount(n), false);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copyWithCount", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/joefoxe/hexerei/items/JarHandler", "insertItem", "(ILnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setChanged", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "shrink", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 4;
            h.maxLocals = 5;
            cn.methods.add(h);
        }
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("putItems")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/joefoxe/hexerei/items/JarHandler") && mi.name.equals("insertItem")) {
                    // Replace from `aload 0; getfield itemHandler; iconst_0; aload 2; invokevirtual copy; iconst_0; insertItem; pop; aload 0; setChanged; aload 2; iload 3; shrink; iload 3; ireturn`
                    AbstractInsnNode start = mi;
                    for (int k = 0; k < 6; k++) start = start.getPrevious();
                    AbstractInsnNode end = mi;
                    while (end != null && end.getOpcode() != Opcodes.IRETURN) end = end.getNext();
                    if (!(start instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ALOAD && sv.var == 0) || end == null) {
                        throw new IllegalStateException("HerbJarTile.putItems empty-jar pattern mismatch");
                    }
                    if (m.localVariables != null) m.localVariables.clear();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemHandler", "Lnet/joefoxe/hexerei/items/JarHandler;"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                    rep.add(new InsnNode(Opcodes.IRETURN));
                    AbstractInsnNode cur = start;
                    AbstractInsnNode stop = end.getNext();
                    m.instructions.insertBefore(start, rep);
                    while (cur != stop) {
                        AbstractInsnNode nx = cur.getNext();
                        m.instructions.remove(cur);
                        cur = nx;
                    }
                    found = true;
                    break;
                }
            }
        }
        if (!found) throw new IllegalStateException("insertItem not found in HerbJarTile.putItems");
        return writeAndVerify(cn);
    }

    static void addNullOrEmptyHelper(ClassNode cn) {
        String name = "oalgo$isNullOrEmpty";
        String desc = "(Ljava/util/List;)Z";
        if (hasMethod(cn, name, desc)) return;
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = h.instructions;
        LabelNode retTrue = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        h.maxStack = 1;
        h.maxLocals = 1;
        cn.methods.add(h);
    }

    static byte[] patchSunshineCandleEffect(ClassNode cn) throws Exception {
        if (hasMethod(cn, "oalgo$isNullOrEmpty", "(Ljava/util/List;)Z")) return null;
        addNullOrEmptyHelper(cn);
        int hits = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("tick")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("isEmpty") && mi.desc.equals("()Z")) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isNullOrEmpty", "(Ljava/util/List;)Z", false));
                    hits++;
                }
                n = next;
            }
        }
        if (hits == 0) throw new IllegalStateException("List.isEmpty not found in SunshineCandleEffect.tick");
        return writeAndVerify(cn);
    }

    static byte[] patchPotionCandleEffect(ClassNode cn) throws Exception {
        if (hasMethod(cn, "oalgo$isNullOrEmpty", "(Ljava/util/List;)Z")) return null;
        addNullOrEmptyHelper(cn);
        int hits = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("spawnParticles")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    AbstractInsnNode prev = ji.getPrevious();
                    if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                        m.instructions.insertBefore(ji, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isNullOrEmpty", "(Ljava/util/List;)Z", false));
                        ji.setOpcode(Opcodes.IFNE);
                        hits++;
                        break;
                    }
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("particle null check mismatch in PotionCandleEffect.spawnParticles: " + hits);
        return writeAndVerify(cn);
    }

    static byte[] patchOwlCourierDepotSavedData(ClassNode cn) throws Exception {
        String hName = "oalgo$saveDepotIfPresent";
        String hDesc = "(Lnet/minecraft/nbt/CompoundTag;Lnet/joefoxe/hexerei/data/owl/OwlCourierDepotData;Lnet/minecraft/core/HolderLookup$Provider;)V";
        if (hasMethod(cn, hName, hDesc)) return null;
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            InsnList il = h.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/joefoxe/hexerei/data/owl/OwlCourierDepotData", "items", "Lnet/minecraft/core/NonNullList;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/joefoxe/hexerei/util/HexereiNbtHelper", "saveAllItems", "(Lnet/minecraft/nbt/CompoundTag;Lnet/minecraft/core/NonNullList;Lnet/minecraft/core/HolderLookup$Provider;)V", false));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/nbt/CompoundTag", "net/joefoxe/hexerei/data/owl/OwlCourierDepotData", "net/minecraft/core/HolderLookup$Provider"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 3;
            h.maxLocals = 3;
            cn.methods.add(h);
        }
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("invNbt")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals("net/joefoxe/hexerei/data/owl/OwlCourierDepotData")
                        && fi.name.equals("items")) {
                    AbstractInsnNode nx = n.getNext(); // DynamicRegistries.get()
                    AbstractInsnNode nx2 = nx != null ? nx.getNext() : null; // saveAllItems
                    if (nx2 instanceof MethodInsnNode sm && sm.name.equals("saveAllItems")) {
                        m.instructions.remove(n);
                        m.instructions.set(sm, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
                        found = true;
                        break;
                    }
                }
            }
        }
        if (!found) throw new IllegalStateException("depot.items saveAllItems not found in OwlCourierDepotSavedData.invNbt");
        return writeAndVerify(cn);
    }

    static byte[] patchPaintSystemSavedData(ClassNode cn) throws Exception {
        String hName = "oalgo$loadPaintEntries";
        String hDesc = "(Ljava/util/Map;Lnet/minecraft/nbt/ListTag;)V";
        if (hasMethod(cn, hName, hDesc)) return null;
        {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, hName, hDesc, null, null);
            InsnList il = h.instructions;
            LabelNode loop = new LabelNode();
            LabelNode done = new LabelNode();
            LabelNode skip = new LabelNode();
            // Iterator it = listTag.iterator();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "iterator", "()Ljava/util/Iterator;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "net/minecraft/nbt/ListTag", "java/util/Iterator"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/Tag"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // PaintData pd = (PaintData) PaintData.CODEC.parse(NbtOps.INSTANCE, tag).result().orElse(null);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/joefoxe/hexerei/data/books/PaintData", "CODEC", "Lcom/mojang/serialization/Codec;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/nbt/NbtOps", "INSTANCE", "Lnet/minecraft/nbt/NbtOps;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/Codec", "parse", "(Lcom/mojang/serialization/DynamicOps;Ljava/lang/Object;)Lcom/mojang/serialization/DataResult;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/mojang/serialization/DataResult", "result", "()Ljava/util/Optional;", true));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/joefoxe/hexerei/data/books/PaintData"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, loop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/joefoxe/hexerei/data/books/PaintSystemSavedData$BookPageIdentifier"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/joefoxe/hexerei/data/books/PaintData", "page", "Lnet/minecraft/resources/Identifier;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/joefoxe/hexerei/data/books/PaintData", "uuid", "Ljava/util/UUID;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/joefoxe/hexerei/data/books/PaintSystemSavedData$BookPageIdentifier", "<init>", "(Lnet/minecraft/resources/Identifier;Ljava/util/UUID;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"java/util/Map", "net/minecraft/nbt/ListTag", "java/util/Iterator"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            h.maxStack = 5;
            h.maxLocals = 5;
            cn.methods.add(h);
        }
        boolean found = false;
        for (MethodNode m : cn.methods) {
            if (!m.name.equals("load")) continue;
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            if (m.localVariables != null) m.localVariables.clear();
            InsnList il = m.instructions;
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "paintDataMap", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode("paintDataMap"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "contains", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "paintDataMap", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode("paintDataMap"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getListOrEmpty", "(Ljava/lang/String;)Lnet/minecraft/nbt/ListTag;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/nbt/CompoundTag", "net/minecraft/core/HolderLookup$Provider"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            m.maxStack = 3;
            m.maxLocals = 3;
            found = true;
        }
        if (!found) throw new IllegalStateException("load not found in PaintSystemSavedData");
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path work = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path p = work.resolve(rel);
            ClassNode cn = read(p);
            byte[] out = switch (rel) {
                case "net/joefoxe/hexerei/tileentity/MixingCauldronTile.class" -> patchMixingCauldronTile(cn);
                case "net/joefoxe/hexerei/client/renderer/entity/custom/BroomEntity.class" -> patchBroomEntity(cn);
                case "net/joefoxe/hexerei/util/message/BroomActivateToServer.class",
                     "net/joefoxe/hexerei/util/message/BroomAskForSyncPacket.class",
                     "net/joefoxe/hexerei/util/message/BroomDamageBrushToServer.class",
                     "net/joefoxe/hexerei/util/message/BroomSyncFloatModeToServer.class" -> patchBroomPacket(cn);
                case "net/joefoxe/hexerei/tileentity/HerbJarTile.class" -> patchHerbJarTile(cn);
                case "net/joefoxe/hexerei/data/candle/SunshineCandleEffect.class" -> patchSunshineCandleEffect(cn);
                case "net/joefoxe/hexerei/data/candle/PotionCandleEffect.class" -> patchPotionCandleEffect(cn);
                case "net/joefoxe/hexerei/data/owl/OwlCourierDepotSavedData.class" -> patchOwlCourierDepotSavedData(cn);
                case "net/joefoxe/hexerei/data/books/PaintSystemSavedData.class" -> patchPaintSystemSavedData(cn);
                default -> throw new IllegalArgumentException("Unexpected class: " + rel);
            };
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_java(jar_path: Path, check_only: bool) -> dict[str, bytes] | int:
    with tempfile.TemporaryDirectory(prefix="w4s15_hex_") as td:
        tdir = Path(td)
        java_file = tdir / "PatchW4S15Hexerei.java"
        java_file.write_text(JAVA_SOURCE, encoding="utf-8")
        asm_cp = ";".join(str(p) for p in find_asm_jars())
        rc = subprocess.run(
            [find_java_tool("javac"), "-cp", asm_cp, "-d", str(tdir), str(java_file)],
            capture_output=True,
            text=True,
        )
        if rc.returncode != 0:
            raise RuntimeError(f"javac failed:\n{rc.stdout}\n{rc.stderr}")
        work = tdir / "classes"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    raise RuntimeError(f"Missing target class {rel} in {jar_path}")
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
        cmd = [
            find_java_tool("java"),
            "-cp",
            f"{tdir};{asm_cp}",
            "PatchW4S15Hexerei",
            "--check" if check_only else "--apply",
            str(work),
            *TARGET_CLASSES,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"PatchW4S15Hexerei failed rc={res.returncode}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        if check_only:
            for line in res.stdout.splitlines():
                if line.startswith("PENDING="):
                    return int(line.split("=", 1)[1])
            raise RuntimeError(f"No PENDING= in output: {res.stdout}")
        return {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def check_jar(jar_path: Path) -> bool:
    return _run_java(jar_path, True) == 0


def apply_jar(jar_path: Path) -> int:
    repl = _run_java(jar_path, False)
    assert isinstance(repl, dict)
    with zipfile.ZipFile(jar_path, "r") as zf:
        changed = sum(1 for k, v in repl.items() if zf.read(k) != v)
    if changed == 0:
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    return changed


def self_test(src_jar: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4s15_hex_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        neg = not check_jar(a)
        n1 = apply_jar(a)
        h1 = sha256_file(a)
        n2 = apply_jar(a)
        h2 = sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [
                n
                for n in names
                if n.startswith("META-INF/jarjar/")
                and n.endswith(".jar")
                and zf.getinfo(n).compress_type != zipfile.ZIP_STORED
            ]
        ok = neg and check_jar(a) and n1 > 0 and n2 == 0 and h1 == h2 == hb and tz is None and not bad_jij and dups == 0
        print(
            f"SELF_TEST {'OK' if ok else 'FAIL'}: patched={n1} IDEM={n2==0 and h1==h2} "
            f"DET={h1==hb} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}"
        )
        if not ok:
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok = check_jar(args.jar)
        print("OK" if ok else "NEEDS_PATCH")
        return 0 if ok else 1
    if args.apply:
        n = apply_jar(args.jar)
        print(f"APPLIED={n} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
