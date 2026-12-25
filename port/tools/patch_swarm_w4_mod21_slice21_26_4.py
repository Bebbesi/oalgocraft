#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 21 Wave 4 deep audit fixes (MC 26.4).

Fixes (all verified against shipped JAR bytecode + MC 26.4 sources/bytecode):
  TwilightForest-Suite-26.4.jar (4 classes):
    1. twilightforest/enchantment/RechargeScepterEffect#applyRecharge:
       - Clear slotsToConsume at the start of each ComplexRepairRecipe iteration
         (stops stale slot indices from failing recipes leaking into later recipes).
       - Reserve a slot only up to stack.getCount() via oalgo$tryReserveSlot
         (stops a 1-item stack from satisfying two ingredients in the same recipe).
       - Capture stack.getCraftingRemainder() BEFORE stack.shrink(1)
         (fixes deleted container remainders such as Lava Bucket / Glass Bottle).
    2. twilightforest/entity/monster/RisingZombie#aiStep:
       - Replace breakSound().orElseThrow() with breakSound().orElse(null) and guard
         Level.playSound via oalgo$playSoundIfPresent (fixes NoSuchElementException).
    3. twilightforest/world/TeleporterCache#removeInvalidPos & #load:
       - Null-check destinationCoordinateCache.get(dimension) in removeInvalidPos (fixes NPE).
       - Replace 7 unguarded Optional.get() calls in load() via oalgo$loadLinks (fixes
         NoSuchElementException when loading partial/corrupted portal cache entries).
    4. twilightforest/client/event/ClientGameEvents#removeHostileMountHealth:
       - Guard null Minecraft.getInstance().player instead of Objects.requireNonNull
         and compare layer name via .equals(...) instead of ==.

  the_bumblezone-26.4.jar (6 classes):
    1. com/telepathicgrunt/the_bumblezone/worldgen/features/BlockEntityCombOre#getCachedChunk:
       - Replace unsynchronized static WeakHashMap<ResourceKey<Level>, Map<Long, ChunkAccess>>
         accessed concurrently from worldgen worker threads with a ThreadLocal per-world map
         holding WeakReference<ChunkAccess> bounded at 9 entries (eliminates CME/corruption
         without global locks or pinning unloaded chunks).
    2. com/telepathicgrunt/the_bumblezone/items/recipes/PotionCandleRecipe#assemble & #matches:
       - Use ItemStack.getOrDefault(DataComponents.POTION_CONTENTS, PotionContents.EMPTY)
         instead of ItemStack.get(...) (fixes NPE on potions lacking POTION_CONTENTS).
    3. com/telepathicgrunt/the_bumblezone/items/BeeCannon#tryReleaseBees:
       - Skip null results from EntityType.loadEntityRecursive(...) via oalgo$addIfNonNull
         (fixes NPE in releaseUsing calling bee.snapTo).
    4. com/telepathicgrunt/the_bumblezone/items/BuzzingBriefcase#dumpBees:
       - Skip null results from getSpecificBeesStored(...) via oalgo$addIfNonNull
         (fixes NPE in dumpBees calling bee.snapTo).
    5. com/telepathicgrunt/the_bumblezone/blocks/EssenceBlockGreen#performUniqueArenaTick:
       - Replace rootminEntity.getEssenceController().equals(uuid) with Objects.equals
         (fixes NPE when getEssenceController() is null).
    6. com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationBackend#getBzCoordinate:
       - Dispatch honeycomb fallback setBlockAndUpdate onto the server thread when called
         off-thread by ThreadExecutor.dimensionDestinationSearch.

  friendsandfoes-neoforge-5.0.7+mc26.4.jar (1 class):
    1. com/faboslav/friendsandfoes/common/util/TotemUtil#createIllusion:
       - Fix Wave 3 regression where createIllusion unconditionally returned null even
         when teleportResult was true and the Mannequin illusion was spawned (broke Totem
         of Illusion mob target redirection, player swap teleport, and illusion cleanup).
       - Preserves existing oalgo$s30_tu / oalgo$s30_tu_tp marker fields intact.

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter(ClassWriter.COMPUTE_MAXS)
(NO ClassWriter.COMPUTE_FRAMES) with explicit F_NEW frames and BasicVerifier checks.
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

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_TF = Path(r"C:\oalgocraft\_build\merged-suites-v4\TwilightForest-Suite-26.4.jar")
DEFAULT_BZ = Path(r"C:\oalgocraft\_build\missing-mods-staged\the_bumblezone-26.4.jar")
DEFAULT_FF = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\friendsandfoes-neoforge-5.0.7+mc26.4.jar")

JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public class Slice21Wave4Patcher {
    private static final String MARK_PREFIX = "oalgo$w4m21_";

    private static final Set<String> TF_TARGETS = Set.of(
        "twilightforest/enchantment/RechargeScepterEffect.class",
        "twilightforest/entity/monster/RisingZombie.class",
        "twilightforest/world/TeleporterCache.class",
        "twilightforest/client/event/ClientGameEvents.class"
    );

    private static final Set<String> BZ_TARGETS = Set.of(
        "com/telepathicgrunt/the_bumblezone/worldgen/features/BlockEntityCombOre.class",
        "com/telepathicgrunt/the_bumblezone/items/recipes/PotionCandleRecipe.class",
        "com/telepathicgrunt/the_bumblezone/items/BeeCannon.class",
        "com/telepathicgrunt/the_bumblezone/items/BuzzingBriefcase.class",
        "com/telepathicgrunt/the_bumblezone/blocks/EssenceBlockGreen.class",
        "com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationBackend.class"
    );

    private static final Set<String> FF_TARGETS = Set.of(
        "com/faboslav/friendsandfoes/common/util/TotemUtil.class"
    );

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String suffix) {
        String name = MARK_PREFIX + suffix;
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                name, "Z", null, Boolean.TRUE
            ));
        }
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions.size() == 0) continue;
            try {
                // Compute maxs first so analyzer has valid bounds
                ClassWriter tmp = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                ClassNode single = new ClassNode();
                single.visit(cn.version, cn.access, cn.name, cn.signature, cn.superName,
                    cn.interfaces.toArray(new String[0]));
                single.fields = cn.fields;
                single.methods = List.of(mn);
                single.accept(tmp);
                ClassNode checked = new ClassNode();
                new ClassReader(tmp.toByteArray()).accept(checked, ClassReader.EXPAND_FRAMES);
                analyzer.analyze(checked.name, checked.methods.get(0));
            } catch (Exception ex) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // TwilightForest patches
    // -------------------------------------------------------------------------

    private static byte[] patchRechargeScepterEffect(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "rse")) return null;

        MethodNode m = findMethod(cn, "applyRecharge",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/Entity;)V");
        if (m == null) throw new IllegalStateException("applyRecharge not found");

        // 1. Add helper oalgo$tryReserveSlot(List<Integer>, int, int, List<Ingredient>, Ingredient)Z
        String helperDesc = "(Ljava/util/List;IILjava/util/List;Lnet/minecraft/world/item/crafting/Ingredient;)Z";
        if (!hasMethod(cn, "oalgo$tryReserveSlot", helperDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$tryReserveSlot", helperDesc, null, null);
            InsnList il = h.instructions;
            LabelNode loop = new LabelNode();
            LabelNode check = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode done = new LabelNode();
            LabelNode retFalse = new LabelNode();
            // int count = 0; Iterator it = slots.iterator();
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List",
                "net/minecraft/world/item/crafting/Ingredient", Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, next));
            il.add(new IincInsnNode(5, 1));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List",
                "net/minecraft/world/item/crafting/Ingredient", Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List",
                "net/minecraft/world/item/crafting/Ingredient", Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            // if (count >= maxCount) return false;
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));
            // remaining.remove(ing); slots.add(Integer.valueOf(slot)); return true;
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List",
                "net/minecraft/world/item/crafting/Ingredient", Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        // 2. Insert slotsToConsume.clear() right after astore 8 (ingredientCopy = new ArrayList(repairItems))
        boolean cleared = false;
        boolean reserved = false;
        boolean swapped = false;

        AbstractInsnNode[] arr = m.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            // Look for: INVOKESPECIAL java/util/ArrayList.<init>(Ljava/util/Collection;)V ; ASTORE 8
            if (!cleared && arr[i] instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && mi.owner.equals("java/util/ArrayList")
                && mi.name.equals("<init>")
                && mi.desc.equals("(Ljava/util/Collection;)V")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 8) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                    m.instructions.insert(vi, ins);
                    cleared = true;
                }
            }
            // Look for: ALOAD 8; ALOAD 12; INVOKEVIRTUAL ArrayList.remove(Object)Z; POP; ALOAD 5; ILOAD 9; valueOf; List.add; POP
            if (!reserved && arr[i] instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/ArrayList") && mi.name.equals("remove")
                && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                AbstractInsnNode p1 = prevReal(mi); // aload 12
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload 8
                AbstractInsnNode n1 = nextReal(mi); // pop
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // aload 5
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // iload 9
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null; // Integer.valueOf
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null; // List.add
                AbstractInsnNode n6 = n5 != null ? nextReal(n5) : null; // pop
                if (p1 instanceof VarInsnNode vp1 && vp1.var == 12
                    && p2 instanceof VarInsnNode vp2 && vp2.var == 8
                    && n1 != null && n1.getOpcode() == Opcodes.POP
                    && n5 instanceof MethodInsnNode nm5 && nm5.name.equals("add")
                    && n6 != null && n6.getOpcode() == Opcodes.POP) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 12));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$tryReserveSlot", helperDesc, false));
                    ins.add(new InsnNode(Opcodes.POP));
                    m.instructions.insertBefore(p2, ins);
                    for (AbstractInsnNode rm : new AbstractInsnNode[]{p2, p1, mi, n1, n2, n3, n4, n5, n6}) {
                        m.instructions.remove(rm);
                    }
                    reserved = true;
                }
            }
            // Look for: ALOAD 11; ICONST_1; shrink(1); ALOAD 11; getCraftingRemainder(); ASTORE 12
            if (!swapped && arr[i] instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/item/ItemStack")
                && mi.name.equals("shrink") && mi.desc.equals("(I)V")) {
                AbstractInsnNode p1 = prevReal(mi); // iconst_1
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload 11
                AbstractInsnNode n1 = nextReal(mi); // aload 11
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null; // getCraftingRemainder
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null; // astore 12
                if (p1 != null && p1.getOpcode() == Opcodes.ICONST_1
                    && p2 instanceof VarInsnNode vp2 && vp2.var == 11
                    && n1 instanceof VarInsnNode vn1 && vn1.var == 11
                    && n2 instanceof MethodInsnNode nm2 && nm2.name.equals("getCraftingRemainder")
                    && n3 instanceof VarInsnNode vn3 && vn3.getOpcode() == Opcodes.ASTORE && vn3.var == 12) {
                    // Replace with: getCraftingRemainder -> astore 12 ; shrink(1)
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                        "getCraftingRemainder", "()Lnet/minecraft/world/item/ItemStackTemplate;", false));
                    ins.add(new VarInsnNode(Opcodes.ASTORE, 12));
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
                    ins.add(new InsnNode(Opcodes.ICONST_1));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                        "shrink", "(I)V", false));
                    m.instructions.insertBefore(p2, ins);
                    for (AbstractInsnNode rm : new AbstractInsnNode[]{p2, p1, mi, n1, n2, n3}) {
                        m.instructions.remove(rm);
                    }
                    swapped = true;
                }
            }
        }
        if (!cleared || !reserved || !swapped) {
            throw new IllegalStateException("RechargeScepterEffect anchors missing: cleared=" + cleared
                + " reserved=" + reserved + " swapped=" + swapped);
        }
        addMarker(cn, "rse");
        return writeAndVerify(cn);
    }

    private static byte[] patchRisingZombie(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "rz")) return null;

        MethodNode m = findMethod(cn, "aiStep", "()V");
        if (m == null) throw new IllegalStateException("RisingZombie#aiStep not found");

        String helperDesc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Holder;Lnet/minecraft/sounds/SoundSource;FF)V";
        if (!hasMethod(cn, "oalgo$playSoundIfPresent", helperDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$playSoundIfPresent", helperDesc, null, null);
            InsnList il = h.instructions;
            LabelNode end = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.FLOAD, 5));
            il.add(new VarInsnNode(Opcodes.FLOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "playSound", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Holder;Lnet/minecraft/sounds/SoundSource;FF)V", false));
            il.add(end);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/world/entity/Entity",
                "net/minecraft/core/BlockPos", "net/minecraft/core/Holder",
                "net/minecraft/sounds/SoundSource", Opcodes.FLOAT, Opcodes.FLOAT
            }, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        boolean replacedOpt = false;
        boolean replacedPlay = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!replacedOpt && n instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/Optional") && mi.name.equals("orElseThrow")
                && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof MethodInsnNode pm && pm.name.equals("breakSound")) {
                    InsnList ins = new InsnList();
                    ins.add(new InsnNode(Opcodes.ACONST_NULL));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional",
                        "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    m.instructions.insertBefore(mi, ins);
                    m.instructions.remove(mi);
                    replacedOpt = true;
                }
            }
            if (replacedOpt && !replacedPlay && n instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("playSound")
                && mi.desc.equals("(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Holder;Lnet/minecraft/sounds/SoundSource;FF)V")) {
                m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$playSoundIfPresent", helperDesc, false));
                replacedPlay = true;
                break;
            }
        }
        if (!replacedOpt || !replacedPlay) {
            throw new IllegalStateException("RisingZombie anchors missing: opt=" + replacedOpt + " play=" + replacedPlay);
        }
        addMarker(cn, "rz");
        return writeAndVerify(cn);
    }

    private static byte[] patchTeleporterCache(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "tc")) return null;

        // 1. Safe removeInvalidPos
        MethodNode rem = findMethod(cn, "removeInvalidPos",
            "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/server/level/ColumnPos;)V");
        if (rem == null) throw new IllegalStateException("removeInvalidPos not found");
        rem.instructions.clear();
        rem.tryCatchBlocks.clear();
        rem.localVariables = null;
        {
            InsnList il = rem.instructions;
            LabelNode end = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "destinationCoordinateCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setDirty", "()V", false));
            il.add(end);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                cn.name, "net/minecraft/resources/ResourceKey", "net/minecraft/server/level/ColumnPos", "java/util/Map"
            }, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 2. Safe load(CompoundTag) delegating to oalgo$loadSafe
        MethodNode load = findMethod(cn, "load", "(Lnet/minecraft/nbt/CompoundTag;)Ltwilightforest/world/TeleporterCache;");
        if (load == null) throw new IllegalStateException("TeleporterCache#load not found");
        load.instructions.clear();
        load.tryCatchBlocks.clear();
        load.localVariables = null;
        {
            InsnList il = load.instructions;
            LabelNode dLoop = new LabelNode();
            LabelNode dNext = new LabelNode();
            LabelNode dDone = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            // TeleporterCache cache = new TeleporterCache();
            il.add(new TypeInsnNode(Opcodes.NEW, cn.name));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // ListTag destList = tag.getListOrEmpty("dest");
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("dest"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getListOrEmpty", "(Ljava/lang/String;)Lnet/minecraft/nbt/ListTag;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // for (int i = 0; i < destList.size(); i++)
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(dLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/nbt/CompoundTag", cn.name, "net/minecraft/nbt/ListTag", Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, dDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "getCompoundOrEmpty", "(I)Lnet/minecraft/nbt/CompoundTag;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            // String nameStr = dest.getString("name").orElse(null);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("name"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getString", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, dNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "tryParse", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, dNext));
            // ResourceKey key = ResourceKey.create(Registries.DIMENSION, id);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "DIMENSION", "Lnet/minecraft/resources/ResourceKey;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/ResourceKey", "create",
                "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/resources/ResourceKey;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "destinationCoordinateCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/collect/Maps", "newHashMapWithExpectedSize", "(I)Ljava/util/HashMap;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            // Map destMap = cache.destinationCoordinateCache.get(key);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "destinationCoordinateCache", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            // ListTag links = dest.getListOrEmpty("links");
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("links"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getListOrEmpty", "(Ljava/lang/String;)Lnet/minecraft/nbt/ListTag;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            // oalgo$loadLinks(destMap, links);
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$loadLinks", "(Ljava/util/Map;Lnet/minecraft/nbt/ListTag;)V", false));
            il.add(dNext);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/nbt/CompoundTag", cn.name, "net/minecraft/nbt/ListTag", Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, dLoop));
            il.add(dDone);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/nbt/CompoundTag", cn.name, "net/minecraft/nbt/ListTag", Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Helper oalgo$loadLinks(Map, ListTag)V - safely checks every Optional
        if (!hasMethod(cn, "oalgo$loadLinks", "(Ljava/util/Map;Lnet/minecraft/nbt/ListTag;)V")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$loadLinks", "(Ljava/util/Map;Lnet/minecraft/nbt/ListTag;)V", null, null);
            InsnList il = h.instructions;
            LabelNode loop = new LabelNode();
            LabelNode next = new LabelNode();
            LabelNode done = new LabelNode();
            // if (map == null || links == null) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                "java/util/Map", "net/minecraft/nbt/ListTag", Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            // Optional<CompoundTag> linkOpt = links.getCompound(j);
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/ListTag", "getCompound", "(I)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            // CompoundTag col = link.getCompound("column").orElse(null);
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new LdcInsnNode("column"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getCompound", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            // CompoundTag portal = link.getCompound("portal").orElse(null);
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new LdcInsnNode("portal"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getCompound", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            // Integer x = col.getInt("x").orElse(null), z = col.getInt("z").orElse(null);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("x"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getInt", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("z"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getInt", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            // Long pos = portal.getLong("pos").orElse(null), time = portal.getLong("time").orElse(null);
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new LdcInsnNode("pos"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getLong", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new LdcInsnNode("time"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getLong", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, next));
            // map.put(new ColumnPos(x, z), new PortalPosition(BlockPos.of(pos), time));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/server/level/ColumnPos"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/server/level/ColumnPos", "<init>", "(II)V", false));
            il.add(new TypeInsnNode(Opcodes.NEW, "twilightforest/world/TFTeleporter$PortalPosition"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "of", "(J)Lnet/minecraft/core/BlockPos;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "twilightforest/world/TFTeleporter$PortalPosition", "<init>", "(Lnet/minecraft/core/BlockPos;J)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(next);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                "java/util/Map", "net/minecraft/nbt/ListTag", Opcodes.INTEGER
            }, 0, new Object[]{}));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                "java/util/Map", "net/minecraft/nbt/ListTag"
            }, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        addMarker(cn, "tc");
        return writeAndVerify(cn);
    }

    private static byte[] patchClientGameEvents(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "cge")) return null;

        MethodNode m = findMethod(cn, "removeHostileMountHealth", "(Lnet/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre;)V");
        if (m == null) throw new IllegalStateException("removeHostileMountHealth not found");

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode end = new LabelNode();
        // if (VanillaHudLayers.VEHICLE_HEALTH.equals(event.getName())) {
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/neoforged/neoforge/client/gui/VanillaHudLayers", "VEHICLE_HEALTH", "Lnet/minecraft/resources/Identifier;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre", "getName", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, end));
        // LocalPlayer p = Minecraft.getInstance().player; if (p != null && HostileMountEvents.isRidingUnfriendly(p)) event.setCanceled(true);
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "twilightforest/events/HostileMountEvents", "isRidingUnfriendly", "(Lnet/minecraft/world/entity/LivingEntity;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre", "setCanceled", "(Z)V", false));
        il.add(end);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            cn.name, "net/neoforged/neoforge/client/event/RenderHudLayerEvent$Pre"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, "cge");
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // Bumblezone patches
    // -------------------------------------------------------------------------

    private static byte[] patchBlockEntityCombOre(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "comb")) return null;

        // Add private static final ThreadLocal<Map<ResourceKey<Level>, Map<Long, WeakReference<ChunkAccess>>>> oalgo$THREAD_CACHE;
        if (!hasField(cn, "oalgo$THREAD_CACHE")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$THREAD_CACHE", "Ljava/lang/ThreadLocal;", null, null));
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("BlockEntityCombOre <clinit> not found");
        for (AbstractInsnNode n : clinit.instructions.toArray()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                InsnList ins = new InsnList();
                ins.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$THREAD_CACHE", "Ljava/lang/ThreadLocal;"));
                clinit.instructions.insertBefore(n, ins);
                break;
            }
        }

        MethodNode m = findMethod(cn, "getCachedChunk",
            "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/chunk/ChunkAccess;");
        if (m == null) throw new IllegalStateException("getCachedChunk not found");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        {
            InsnList il = m.instructions;
            LabelNode haveOuter = new LabelNode();
            LabelNode haveInner = new LabelNode();
            LabelNode noClear = new LabelNode();
            LabelNode fetch = new LabelNode();
            LabelNode done = new LabelNode();
            // ResourceKey dim = world.getLevel().dimension();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getLevel", "()Lnet/minecraft/server/level/ServerLevel;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            // Map outer = (Map) oalgo$THREAD_CACHE.get();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$THREAD_CACHE", "Ljava/lang/ThreadLocal;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveOuter));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$THREAD_CACHE", "Ljava/lang/ThreadLocal;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
            il.add(haveOuter);
            il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                cn.name, "net/minecraft/world/level/ServerLevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/resources/ResourceKey", "java/util/Map"
            }, 0, new Object[]{}));
            // Map inner = (Map) outer.get(dim);
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveInner));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(haveInner);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name, "net/minecraft/world/level/ServerLevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/resources/ResourceKey", "java/util/Map", "java/util/Map"
            }, 0, new Object[]{}));
            // if (inner.size() > 9) inner.clear();
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, noClear));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            il.add(noClear);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name, "net/minecraft/world/level/ServerLevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/resources/ResourceKey", "java/util/Map", "java/util/Map"
            }, 0, new Object[]{}));
            // long posLong = ((long)(x >> 4) & 0xffffffffL) | (((long)(z >> 4) & 0xffffffffL) << 32);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new LdcInsnNode(4294967295L));
            il.add(new InsnNode(Opcodes.LAND));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ISHR));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new LdcInsnNode(4294967295L));
            il.add(new InsnNode(Opcodes.LAND));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
            il.add(new InsnNode(Opcodes.LSHL));
            il.add(new InsnNode(Opcodes.LOR));
            il.add(new VarInsnNode(Opcodes.LSTORE, 6));
            // WeakReference ref = (WeakReference) inner.get(posLong);
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.LLOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ref/WeakReference"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, fetch));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/chunk/ChunkAccess"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, done));
            il.add(fetch);
            il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                cn.name, "net/minecraft/world/level/ServerLevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/resources/ResourceKey", "java/util/Map", "java/util/Map", Opcodes.LONG, "java/lang/ref/WeakReference"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/ServerLevelAccessor", "getChunk", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/chunk/ChunkAccess;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.LLOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{
                cn.name, "net/minecraft/world/level/ServerLevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/resources/ResourceKey", "java/util/Map", "java/util/Map", Opcodes.LONG,
                "java/lang/ref/WeakReference", "net/minecraft/world/level/chunk/ChunkAccess"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, "comb");
        return writeAndVerify(cn);
    }

    private static byte[] patchPotionCandleRecipe(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "pcr")) return null;

        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("assemble") && !mn.name.equals("matches")) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/item/ItemStack")
                    && mi.name.equals("get")
                    && mi.desc.equals("(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;")) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof FieldInsnNode fi
                        && fi.owner.equals("net/minecraft/core/component/DataComponents")
                        && fi.name.equals("POTION_CONTENTS")) {
                        InsnList ins = new InsnList();
                        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/alchemy/PotionContents",
                            "EMPTY", "Lnet/minecraft/world/item/alchemy/PotionContents;"));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                            "getOrDefault", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
                        mn.instructions.insertBefore(mi, ins);
                        mn.instructions.remove(mi);
                        replaced++;
                    }
                }
            }
        }
        if (replaced < 2) throw new IllegalStateException("PotionCandleRecipe expected 2 POTION_CONTENTS sites, got " + replaced);
        addMarker(cn, "pcr");
        return writeAndVerify(cn);
    }

    private static void addNonNullHelper(ClassNode cn) {
        if (!hasMethod(cn, "oalgo$addIfNonNull", "(Ljava/util/List;Ljava/lang/Object;)V")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$addIfNonNull", "(Ljava/util/List;Ljava/lang/Object;)V", null, null);
            InsnList il = h.instructions;
            LabelNode end = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, end));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(end);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }
    }

    private static byte[] patchBeeCannon(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "bc")) return null;

        MethodNode m = findMethod(cn, "tryReleaseBees", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;");
        if (m == null) throw new IllegalStateException("BeeCannon#tryReleaseBees not found");
        addNonNullHelper(cn);

        boolean done = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/world/entity/EntityType")
                && mi.name.equals("loadEntityRecursive")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof MethodInsnNode add && add.owner.equals("java/util/List") && add.name.equals("add")
                    && n2 != null && n2.getOpcode() == Opcodes.POP) {
                    m.instructions.set(add, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$addIfNonNull", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                    m.instructions.remove(n2);
                    done = true;
                    break;
                }
            }
        }
        if (!done) throw new IllegalStateException("BeeCannon loadEntityRecursive->List.add anchor not found");
        addMarker(cn, "bc");
        return writeAndVerify(cn);
    }

    private static byte[] patchBuzzingBriefcase(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "bb")) return null;

        MethodNode m = findMethod(cn, "dumpBees",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/player/Player;IZ)Ljava/util/List;");
        if (m == null) throw new IllegalStateException("BuzzingBriefcase#dumpBees not found");
        addNonNullHelper(cn);

        boolean done = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals(cn.name)
                && mi.name.equals("getSpecificBeesStored")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof MethodInsnNode add && add.owner.equals("java/util/List") && add.name.equals("add")
                    && n2 != null && n2.getOpcode() == Opcodes.POP) {
                    m.instructions.set(add, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                        "oalgo$addIfNonNull", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                    m.instructions.remove(n2);
                    done = true;
                    break;
                }
            }
        }
        if (!done) throw new IllegalStateException("BuzzingBriefcase getSpecificBeesStored->List.add anchor not found");
        addMarker(cn, "bb");
        return writeAndVerify(cn);
    }

    private static byte[] patchEssenceBlockGreen(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "ebg")) return null;

        MethodNode m = findMethod(cn, "performUniqueArenaTick",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcom/telepathicgrunt/the_bumblezone/blocks/blockentities/EssenceBlockEntity;)V");
        if (m == null) throw new IllegalStateException("EssenceBlockGreen#performUniqueArenaTick not found");

        boolean done = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/UUID") && mi.name.equals("equals")
                && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                AbstractInsnNode p1 = prevReal(mi); // getUUID()
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload 4
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // getEssenceController()
                if (p3 instanceof MethodInsnNode mp3 && mp3.name.equals("getEssenceController")) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects",
                        "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                    done = true;
                    break;
                }
            }
        }
        if (!done) throw new IllegalStateException("EssenceBlockGreen UUID.equals anchor not found");
        addMarker(cn, "ebg");
        return writeAndVerify(cn);
    }

    private static byte[] patchEntityTeleportationBackend(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "etb")) return null;

        // Add synthetic lambda target: private static void oalgo$runSetBlock(ServerLevel, BlockPos, BlockState)
        if (!hasMethod(cn, "oalgo$runSetBlock", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V")) {
            MethodNode r = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$runSetBlock", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V", null, null);
            r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            r.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            r.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "setBlockAndUpdate", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
            r.instructions.add(new InsnNode(Opcodes.POP));
            r.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(r);
        }

        // Add oalgo$setBlockSafe(ServerLevel, BlockPos, BlockState)Z
        String safeDesc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z";
        if (!hasMethod(cn, "oalgo$setBlockSafe", safeDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$setBlockSafe", safeDesc, null, null);
            InsnList il = h.instructions;
            LabelNode runNow = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, runNow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                "isSameThread", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, runNow));
            // Off-thread: server.execute(() -> oalgo$runSetBlock(level, pos, state)); return true;
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            Handle bootstrap = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false
            );
            Handle impl = new Handle(
                Opcodes.H_INVOKESTATIC,
                cn.name,
                "oalgo$runSetBlock",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V",
                false
            );
            il.add(new InvokeDynamicInsnNode(
                "run",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Ljava/lang/Runnable;",
                bootstrap,
                Type.getMethodType("()V"),
                impl,
                Type.getMethodType("()V")
            ));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
                "execute", "(Ljava/lang/Runnable;)V", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(runNow);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState", "net/minecraft/server/MinecraftServer"
            }, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
                "setBlockAndUpdate", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        MethodNode m = findMethod(cn, "getBzCoordinate",
            "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/server/level/ServerLevel;)Lnet/minecraft/world/phys/Vec3;");
        if (m == null) throw new IllegalStateException("getBzCoordinate not found");

        boolean done = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/server/level/ServerLevel")
                && mi.name.equals("setBlockAndUpdate")
                && mi.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Z")) {
                m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
                    "oalgo$setBlockSafe", safeDesc, false));
                done = true;
                break;
            }
        }
        if (!done) throw new IllegalStateException("EntityTeleportationBackend setBlockAndUpdate anchor not found");
        addMarker(cn, "etb");
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // Friends&Foes patch
    // -------------------------------------------------------------------------

    private static byte[] patchTotemUtil(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasField(cn, MARK_PREFIX + "tu")) return null;

        MethodNode m = findMethod(cn, "createIllusion",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/server/level/ServerLevel;III)Lnet/minecraft/world/entity/LivingEntity;");
        if (m == null) throw new IllegalStateException("TotemUtil#createIllusion not found");

        // Replace tail inside if (teleportResult): spawnParticles(...) ; [insert ALOAD 5; ARETURN] ; L_false: ACONST_NULL ; ARETURN
        boolean done = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.name.equals("spawnParticles")
                && mi.owner.equals("com/faboslav/friendsandfoes/common/util/particle/ParticleSpawner")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.ACONST_NULL
                    && n2 != null && n2.getOpcode() == Opcodes.ARETURN) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
                    ins.add(new InsnNode(Opcodes.ARETURN));
                    // Insert right after spawnParticles, BEFORE the label that precedes ACONST_NULL
                    m.instructions.insert(mi, ins);
                    done = true;
                    break;
                }
            }
        }
        if (!done) throw new IllegalStateException("TotemUtil createIllusion spawnParticles->aconst_null anchor not found");
        addMarker(cn, "tu");
        return writeAndVerify(cn);
    }

    private static byte[] transform(String suite, String entry, byte[] bytes) throws Exception {
        return switch (suite) {
            case "tf" -> switch (entry) {
                case "twilightforest/enchantment/RechargeScepterEffect.class" -> patchRechargeScepterEffect(bytes);
                case "twilightforest/entity/monster/RisingZombie.class" -> patchRisingZombie(bytes);
                case "twilightforest/world/TeleporterCache.class" -> patchTeleporterCache(bytes);
                case "twilightforest/client/event/ClientGameEvents.class" -> patchClientGameEvents(bytes);
                default -> null;
            };
            case "bz" -> switch (entry) {
                case "com/telepathicgrunt/the_bumblezone/worldgen/features/BlockEntityCombOre.class" -> patchBlockEntityCombOre(bytes);
                case "com/telepathicgrunt/the_bumblezone/items/recipes/PotionCandleRecipe.class" -> patchPotionCandleRecipe(bytes);
                case "com/telepathicgrunt/the_bumblezone/items/BeeCannon.class" -> patchBeeCannon(bytes);
                case "com/telepathicgrunt/the_bumblezone/items/BuzzingBriefcase.class" -> patchBuzzingBriefcase(bytes);
                case "com/telepathicgrunt/the_bumblezone/blocks/EssenceBlockGreen.class" -> patchEssenceBlockGreen(bytes);
                case "com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationBackend.class" -> patchEntityTeleportationBackend(bytes);
                default -> null;
            };
            case "ff" -> switch (entry) {
                case "com/faboslav/friendsandfoes/common/util/TotemUtil.class" -> patchTotemUtil(bytes);
                default -> null;
            };
            default -> throw new IllegalArgumentException("Unknown suite: " + suite);
        };
    }

    private static Set<String> targetsFor(String suite) {
        return switch (suite) {
            case "tf" -> TF_TARGETS;
            case "bz" -> BZ_TARGETS;
            case "ff" -> FF_TARGETS;
            default -> throw new IllegalArgumentException("Unknown suite: " + suite);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String suite = args[1];
        Path jar = Path.of(args[2]);
        Path outDir = args.length >= 4 ? Path.of(args[3]) : null;

        Set<String> targets = targetsFor(suite);
        int pending = 0;
        int already = 0;

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            for (String entry : targets) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing entry in " + jar + ": " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                byte[] patched = transform(suite, entry, orig);
                if (patched == null) {
                    already++;
                } else {
                    pending++;
                    if (outDir != null) {
                        Path dest = outDir.resolve(entry);
                        Files.createDirectories(dest.getParent());
                        Files.write(dest, patched);
                    }
                }
            }
        }
        System.out.println(suite + " " + mode + ": pending=" + pending + " already=" + already);
        if (mode.equals("check") && pending > 0) {
            System.exit(1);
        }
    }
}
"""


def compile_patcher(work: Path) -> tuple[str, Path]:
    asm_cp = find_asm_classpath()
    javac, java = find_java_tools()
    src = work / "Slice21Wave4Patcher.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    classes = work / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise SystemExit(2)
    return f"{classes}{os.pathsep}{asm_cp}", Path(java)


def run_suite(cp: str, java: Path, mode: str, suite: str, jar: Path) -> int:
    if mode == "check":
        res = subprocess.run(
            [str(java), "-cp", cp, "Slice21Wave4Patcher", "check", suite, str(jar)],
            capture_output=True,
            text=True,
        )
        print((res.stdout + res.stderr).strip())
        return res.returncode

    with tempfile.TemporaryDirectory(prefix=f"w4m21_{suite}_") as td:
        out_dir = Path(td)
        res = subprocess.run(
            [str(java), "-cp", cp, "Slice21Wave4Patcher", "apply", suite, str(jar), str(out_dir)],
            capture_output=True,
            text=True,
        )
        print((res.stdout + res.stderr).strip())
        if res.returncode != 0:
            return res.returncode
        repls: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            repls[rel] = p.read_bytes()
        if repls:
            rewrite_jar_atomic(jar, repls)
            verify_zip_integrity(jar)
        return 0


def self_test(cp: str, java: Path, suites: list[tuple[str, Path]]) -> int:
    with tempfile.TemporaryDirectory(prefix="w4m21_selftest_") as td:
        tmp = Path(td)
        idem = True
        det = True
        neg = True
        for suite, jar in suites:
            if not jar.exists():
                print(f"SKIP missing {jar}")
                continue
            a = tmp / f"{suite}_a.jar"
            b = tmp / f"{suite}_b.jar"
            shutil.copy2(jar, a)
            shutil.copy2(jar, b)
            # Apply once
            if run_suite(cp, java, "apply", suite, a) != 0:
                return 1
            sha1 = sha256_file(a)
            # Apply twice -> byte-identical idempotence
            if run_suite(cp, java, "apply", suite, a) != 0:
                return 1
            sha2 = sha256_file(a)
            if sha1 != sha2:
                idem = False
            # Fresh copy apply -> deterministic
            if run_suite(cp, java, "apply", suite, b) != 0:
                return 1
            sha_b = sha256_file(b)
            if sha1 != sha_b:
                det = False
            # Check passes on patched JAR
            if run_suite(cp, java, "check", suite, a) != 0:
                return 1
            # Negative test: strip marker from a copy of patched class -> check must fail
            neg_jar = tmp / f"{suite}_neg.jar"
            shutil.copy2(a, neg_jar)
            with zipfile.ZipFile(neg_jar, "r") as zin:
                target_entry = next(
                    n for n in zin.namelist()
                    if (suite == "tf" and n.endswith("RisingZombie.class"))
                    or (suite == "bz" and n.endswith("EssenceBlockGreen.class"))
                    or (suite == "ff" and n.endswith("TotemUtil.class"))
                )
                orig_bytes = zin.read(target_entry)
            # Flip marker prefix so check sees it as unpatched
            mutated = orig_bytes.replace(b"oalgo$w4m21_", b"oalgo$x4m21_")
            if mutated == orig_bytes:
                neg = False
            else:
                rewrite_jar_atomic(neg_jar, {target_entry: mutated})
                rc = run_suite(cp, java, "check", suite, neg_jar)
                if rc == 0:
                    neg = False
            print(f"SELFTEST {suite}: sha={sha1[:16]} idem={sha1==sha2} det={sha1==sha_b} neg={neg}")
        print(f"IDEM={idem} DET={det} NEG={neg}")
        return 0 if (idem and det and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--tf-jar", type=Path, default=DEFAULT_TF)
    ap.add_argument("--bz-jar", type=Path, default=DEFAULT_BZ)
    ap.add_argument("--ff-jar", type=Path, default=DEFAULT_FF)
    ap.add_argument("--only", choices=["tf", "bz", "ff"], action="append")
    args = ap.parse_args()

    all_suites = [("tf", args.tf_jar), ("bz", args.bz_jar), ("ff", args.ff_jar)]
    if args.only:
        sel = set(args.only)
        all_suites = [(s, p) for s, p in all_suites if s in sel]

    with tempfile.TemporaryDirectory(prefix="w4m21_build_") as td:
        cp, java = compile_patcher(Path(td))
        if args.self_test:
            return self_test(cp, java, all_suites)
        mode = "check" if args.check else "apply"
        rc = 0
        for suite, jar in all_suites:
            r = run_suite(cp, java, mode, suite, jar)
            if r != 0:
                rc = r
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
