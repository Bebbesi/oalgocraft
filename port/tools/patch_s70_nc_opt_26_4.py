#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimization patcher for nuclearcraftneohaul-26.4.jar (s70-opt-9).

Complements (and is strictly commutative with) port/tools/patch_opt_nc_26_4.py (#1308).
Uses ClassReader(..., 0) + ClassWriter(COMPUTE_MAXS) ONLY, CheckClassAdapter + BasicVerifier,
binary duplicate (name, desc) member check, strips signatures, preserves ZIP_STORED JiJ.

Optimizations:
  1. GeigerCounterEntity.getChunkRadiationLevel():
     Replaces blocking Level.getChunk(BlockPos) (synchronously loads/generates border chunks)
     with non-blocking ServerChunkCache.getChunkNow(cx, cz) on server (isLoaded guard on client),
     returning 0.0D when unloaded.
  2. ArmorHelper.isArmor / isHorseArmor:
     Replaces synchronized(ARMOR_CACHE / HORSE_ARMOR_CACHE) monitor locks on hot reads with
     lock-free volatile Reference2BooleanOpenHashMap copy-on-write snapshot reads (zero lock,
     zero boxing). Original caches remain synchronized on misses for external compatibility.
  3. BlockHelper.resolveParticle(String):
     Replaces synchronized(PARTICLE_CACHE) monitor lock on hot reads with lock-free volatile
     HashMap copy-on-write snapshot reads (preserving cached null entries via containsKey).
  4. TurbineRotorRenderer.extractRenderState:
     Replaces 2 boxing IntListIterator.next() (Integer checkcast) loops copying bladeDepths /
     statorDepths with indexed primitive getInt(i), and eliminates per-frame BlockPos.subtract
     allocation (direct int subtraction).
  5. 7x Multiblock BER extractRenderState FluidStack.copy() elimination:
     TurbineRotorRenderer, MultiblockCondenserRender, MultiblockDecayPoolRender,
     MultiblockDistillerRender, MultiblockElectrolyzerRender, MultiblockHeatExchangerRender,
     MultiblockInfiltratorRender — RenderHelper.renderFluid only reads isEmpty/getAmount/getFluid
     on the Render thread within the same frame; removing .copy() eliminates per-frame FluidStack
     + DataComponentPatch allocations.
  6. Hardens #1308 RadiationHandler.oalgo$immuneSrc / oalgo$immuneSet to ACC_VOLATILE (if present)
     for guaranteed cross-thread publication, and moves AbstractRecipeHandler.oalgo$cachePair
     write inside synchronized oalgo$getIndexedCacheSync (if present) to eliminate stale overwrite
     after concurrent setRecipes()/postReload().

Usage:
  py -3.14 port/tools/patch_s70_nc_opt_26_4.py --check [--mods <dir> | <jar_or_dir>]
  py -3.14 port/tools/patch_s70_nc_opt_26_4.py --apply [--mods <dir> | <jar_or_dir>]
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR = "nuclearcraftneohaul-26.4.jar"
MARKER_TAG = b"oalgo$s70NcOpt"

BER_CLASSES = [
    "com/nred/nuclearcraft/render/block_entity/TurbineRotorRenderer.class",
    "com/nred/nuclearcraft/render/block_entity/MultiblockCondenserRender.class",
    "com/nred/nuclearcraft/render/block_entity/MultiblockDecayPoolRender.class",
    "com/nred/nuclearcraft/render/block_entity/MultiblockDistillerRender.class",
    "com/nred/nuclearcraft/render/block_entity/MultiblockElectrolyzerRender.class",
    "com/nred/nuclearcraft/render/block_entity/MultiblockHeatExchangerRender.class",
    "com/nred/nuclearcraft/render/block_entity/MultiblockInfiltratorRender.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS70NcOpt {
    static final int ACC_PS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
    static final int ACC_PSV = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE;
    static final int ACC_PSF = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL;

    static final String GEIGER = "com/nred/nuclearcraft/block_entity/radiation/GeigerCounterEntity";
    static final String ARMOR_H = "com/nred/nuclearcraft/util/ArmorHelper";
    static final String BLOCK_H = "com/nred/nuclearcraft/util/BlockHelper";
    static final String TRR = "com/nred/nuclearcraft/render/block_entity/TurbineRotorRenderer";
    static final String RH = "com/nred/nuclearcraft/radiation/RadiationHandler";
    static final String ARH = "com/nred/nuclearcraft/handler/AbstractRecipeHandler";

    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String SCC = "net/minecraft/server/level/ServerChunkCache";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String VEC3I = "net/minecraft/core/Vec3i";
    static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String PARTICLE = "net/minecraft/core/particles/ParticleOptions";
    static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    static final String INT_LIST = "it/unimi/dsi/fastutil/ints/IntList";
    static final String R2B_MAP = "it/unimi/dsi/fastutil/objects/Reference2BooleanMap";
    static final String R2B_OPEN = "it/unimi/dsi/fastutil/objects/Reference2BooleanOpenHashMap";
    static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    static final String RH_CACHE = "com/nred/nuclearcraft/recipe/RecipeHelper$IndexedRecipeCache";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return m;
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && p.getOpcode() < 0) p = p.getPrevious();
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fs = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fs.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + cn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> ms = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!ms.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method " + cn.name + "." + m.name + m.desc);
            }
        }
    }

    static byte[] writeAndVerify(ClassNode cn) {
        checkUniqueMembers(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vn, false), 0);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        return cn;
    }

    static void addMarkerField(ClassNode cn) {
        if (!hasField(cn, "oalgo$s70NcOpt")) {
            cn.fields.add(new FieldNode(ACC_PSF, "oalgo$s70NcOpt", "Z", null, Integer.valueOf(1)));
        }
    }

    // -------------------------------------------------------------------------
    // 1. GeigerCounterEntity: non-blocking chunk lookup
    // -------------------------------------------------------------------------
    static boolean patchGeiger(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        MethodNode m = findMethod(cn, "getChunkRadiationLevel", "()D");
        if (m == null) throw new IllegalStateException("Missing GeigerCounterEntity.getChunkRadiationLevel");

        // Helper: private static ChunkAccess oalgo$getChunkNow(Level level, BlockPos pos)
        MethodNode h = new MethodNode(ACC_PS, "oalgo$getChunkNow", "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + CHUNK_ACCESS + ";", null, null);
        {
            Label notServer = new Label();
            Label notLoaded = new Label();
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitJumpInsn(Opcodes.IFNULL, notLoaded);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitJumpInsn(Opcodes.IFNULL, notLoaded);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitTypeInsn(Opcodes.INSTANCEOF, SERVER_LEVEL);
            h.visitJumpInsn(Opcodes.IFEQ, notServer);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitTypeInsn(Opcodes.CHECKCAST, SERVER_LEVEL);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunkSource", "()L" + SCC + ";", false);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false);
            h.visitInsn(Opcodes.ICONST_4);
            h.visitInsn(Opcodes.ISHR);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false);
            h.visitInsn(Opcodes.ICONST_4);
            h.visitInsn(Opcodes.ISHR);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SCC, "getChunkNow", "(II)L" + LEVEL_CHUNK + ";", false);
            h.visitInsn(Opcodes.ARETURN);

            h.visitLabel(notServer);
            h.visitFrame(Opcodes.F_NEW, 2, new Object[] { LEVEL, BLOCK_POS }, 0, new Object[0]);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false);
            h.visitJumpInsn(Opcodes.IFEQ, notLoaded);
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL, "getChunk", "(L" + BLOCK_POS + ";)L" + CHUNK_ACCESS + ";", false);
            h.visitInsn(Opcodes.ARETURN);

            h.visitLabel(notLoaded);
            h.visitFrame(Opcodes.F_NEW, 2, new Object[] { LEVEL, BLOCK_POS }, 0, new Object[0]);
            h.visitInsn(Opcodes.ACONST_NULL);
            h.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(h);

        // Rebuild getChunkRadiationLevel() cleanly with null guards (chunk == null || radSource == null -> 0.0D)
        String radHelper = "com/nred/nuclearcraft/radiation/RadiationHelper";
        String iRadSrc = "com/nred/nuclearcraft/capability/radiation/source/IRadiationSource";
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        {
            Label zero = new Label();
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitFieldInsn(Opcodes.GETFIELD, GEIGER, "level", "L" + LEVEL + ";");
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitFieldInsn(Opcodes.GETFIELD, GEIGER, "worldPosition", "L" + BLOCK_POS + ";");
            m.visitMethodInsn(Opcodes.INVOKESTATIC, GEIGER, "oalgo$getChunkNow", "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + CHUNK_ACCESS + ";", false);
            m.visitVarInsn(Opcodes.ASTORE, 1);
            m.visitVarInsn(Opcodes.ALOAD, 1);
            m.visitJumpInsn(Opcodes.IFNULL, zero);
            m.visitVarInsn(Opcodes.ALOAD, 1);
            m.visitMethodInsn(Opcodes.INVOKESTATIC, radHelper, "getRadiationSource", "(L" + CHUNK_ACCESS + ";)L" + iRadSrc + ";", false);
            m.visitVarInsn(Opcodes.ASTORE, 2);
            m.visitVarInsn(Opcodes.ALOAD, 2);
            m.visitJumpInsn(Opcodes.IFNULL, zero);
            m.visitVarInsn(Opcodes.ALOAD, 2);
            m.visitMethodInsn(Opcodes.INVOKEINTERFACE, iRadSrc, "getRadiationLevel", "()D", true);
            m.visitInsn(Opcodes.DRETURN);

            m.visitLabel(zero);
            m.visitFrame(Opcodes.F_NEW, 1, new Object[] { GEIGER }, 0, new Object[0]);
            m.visitInsn(Opcodes.DCONST_0);
            m.visitInsn(Opcodes.DRETURN);
        }
        addMarkerField(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. ArmorHelper: lock-free volatile Reference2BooleanOpenHashMap snapshots
    // -------------------------------------------------------------------------
    static boolean patchArmorHelper(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        cn.fields.add(new FieldNode(ACC_PSV, "oalgo$armorSnap", "L" + R2B_OPEN + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PSV, "oalgo$horseArmorSnap", "L" + R2B_OPEN + ";", null, null));

        // Rename originals untouched (slow synchronized path) and publish copy-on-write snapshot inside lock
        MethodNode mArmor = findMethod(cn, "isArmor", "(L" + ITEM + ";Z)Z");
        MethodNode mHorse = findMethod(cn, "isHorseArmor", "(L" + ITEM + ";)Z");
        if (mArmor == null || mHorse == null) throw new IllegalStateException("Missing ArmorHelper methods");

        // Rewrite isArmor/isHorseArmor slow helpers: read-only COW snapshot built under lock
        mArmor.name = "oalgo$isArmorSlow";
        mArmor.access = ACC_PS;
        mHorse.name = "oalgo$isHorseArmorSlow";
        mHorse.access = ACC_PS;

        // Add snapshot rebuild helpers:
        // oalgo$getOrComputeArmor(Item item) -> boolean (checks snap first, else synchronized compute + COW publish)
        cn.methods.add(buildArmorLookupHelper("oalgo$lookupStdArmor", "ARMOR_CACHE", "oalgo$armorSnap", "computeStandardArmor"));
        cn.methods.add(buildArmorLookupHelper("oalgo$lookupHorseArmor", "HORSE_ARMOR_CACHE", "oalgo$horseArmorSnap", "isModHorseArmor"));

        // Wrapper: public static boolean isArmor(Item item, boolean allowHorse)
        MethodNode wArmor = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isArmor", "(L" + ITEM + ";Z)Z", null, null);
        {
            Label retFalse = new Label();
            Label retTrue = new Label();
            wArmor.visitVarInsn(Opcodes.ALOAD, 0);
            wArmor.visitJumpInsn(Opcodes.IFNULL, retFalse);
            wArmor.visitVarInsn(Opcodes.ALOAD, 0);
            wArmor.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "AIR", "L" + ITEM + ";");
            wArmor.visitJumpInsn(Opcodes.IF_ACMPEQ, retFalse);
            wArmor.visitVarInsn(Opcodes.ALOAD, 0);
            wArmor.visitMethodInsn(Opcodes.INVOKESTATIC, ARMOR_H, "oalgo$lookupStdArmor", "(L" + ITEM + ";)Z", false);
            wArmor.visitJumpInsn(Opcodes.IFNE, retTrue);
            wArmor.visitVarInsn(Opcodes.ILOAD, 1);
            wArmor.visitJumpInsn(Opcodes.IFEQ, retFalse);
            wArmor.visitVarInsn(Opcodes.ALOAD, 0);
            wArmor.visitMethodInsn(Opcodes.INVOKESTATIC, ARMOR_H, "isHorseArmor", "(L" + ITEM + ";)Z", false);
            wArmor.visitJumpInsn(Opcodes.IFNE, retTrue);

            wArmor.visitLabel(retFalse);
            wArmor.visitFrame(Opcodes.F_NEW, 2, new Object[] { ITEM, Opcodes.INTEGER }, 0, new Object[0]);
            wArmor.visitInsn(Opcodes.ICONST_0);
            wArmor.visitInsn(Opcodes.IRETURN);

            wArmor.visitLabel(retTrue);
            wArmor.visitFrame(Opcodes.F_NEW, 2, new Object[] { ITEM, Opcodes.INTEGER }, 0, new Object[0]);
            wArmor.visitInsn(Opcodes.ICONST_1);
            wArmor.visitInsn(Opcodes.IRETURN);
        }
        cn.methods.add(wArmor);

        // Wrapper: public static boolean isHorseArmor(Item item)
        MethodNode wHorse = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isHorseArmor", "(L" + ITEM + ";)Z", null, null);
        {
            Label retFalse = new Label();
            Label retTrue = new Label();
            wHorse.visitVarInsn(Opcodes.ALOAD, 0);
            wHorse.visitJumpInsn(Opcodes.IFNULL, retFalse);
            wHorse.visitVarInsn(Opcodes.ALOAD, 0);
            wHorse.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "AIR", "L" + ITEM + ";");
            wHorse.visitJumpInsn(Opcodes.IF_ACMPEQ, retFalse);
            for (String f : new String[] { "LEATHER_HORSE_ARMOR", "IRON_HORSE_ARMOR", "GOLDEN_HORSE_ARMOR", "DIAMOND_HORSE_ARMOR" }) {
                wHorse.visitVarInsn(Opcodes.ALOAD, 0);
                wHorse.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", f, "L" + ITEM + ";");
                wHorse.visitJumpInsn(Opcodes.IF_ACMPEQ, retTrue);
            }
            wHorse.visitVarInsn(Opcodes.ALOAD, 0);
            wHorse.visitMethodInsn(Opcodes.INVOKESTATIC, ARMOR_H, "oalgo$lookupHorseArmor", "(L" + ITEM + ";)Z", false);
            wHorse.visitInsn(Opcodes.IRETURN);

            wHorse.visitLabel(retFalse);
            wHorse.visitFrame(Opcodes.F_NEW, 1, new Object[] { ITEM }, 0, new Object[0]);
            wHorse.visitInsn(Opcodes.ICONST_0);
            wHorse.visitInsn(Opcodes.IRETURN);

            wHorse.visitLabel(retTrue);
            wHorse.visitFrame(Opcodes.F_NEW, 1, new Object[] { ITEM }, 0, new Object[0]);
            wHorse.visitInsn(Opcodes.ICONST_1);
            wHorse.visitInsn(Opcodes.IRETURN);
        }
        cn.methods.add(wHorse);
        addMarkerField(cn);
        return true;
    }

    static MethodNode buildArmorLookupHelper(String name, String mapField, String snapField, String computeMethod) {
        MethodNode m = new MethodNode(ACC_PS, name, "(L" + ITEM + ";)Z", null, null);
        // local 0: Item, 1: Reference2BooleanOpenHashMap snap, 2: lock, 3: boolean res, 4: Reference2BooleanOpenHashMap copy, 5: Throwable
        Label miss = new Label();
        Label tryStart = new Label();
        Label tryEnd = new Label();
        Label catchBlk = new Label();
        Label cacheMiss = new Label();
        m.visitTryCatchBlock(tryStart, tryEnd, catchBlk, null);

        m.visitFieldInsn(Opcodes.GETSTATIC, ARMOR_H, snapField, "L" + R2B_OPEN + ";");
        m.visitVarInsn(Opcodes.ASTORE, 1);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitJumpInsn(Opcodes.IFNULL, miss);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, R2B_OPEN, "containsKey", "(Ljava/lang/Object;)Z", false);
        m.visitJumpInsn(Opcodes.IFEQ, miss);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, R2B_OPEN, "getBoolean", "(Ljava/lang/Object;)Z", false);
        m.visitInsn(Opcodes.IRETURN);

        m.visitLabel(miss);
        m.visitFrame(Opcodes.F_NEW, 2, new Object[] { ITEM, R2B_OPEN }, 0, new Object[0]);
        m.visitFieldInsn(Opcodes.GETSTATIC, ARMOR_H, mapField, "L" + R2B_MAP + ";");
        m.visitInsn(Opcodes.DUP);
        m.visitVarInsn(Opcodes.ASTORE, 2);
        m.visitInsn(Opcodes.MONITORENTER);
        m.visitLabel(tryStart);
        m.visitFieldInsn(Opcodes.GETSTATIC, ARMOR_H, mapField, "L" + R2B_MAP + ";");
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, R2B_MAP, "containsKey", "(Ljava/lang/Object;)Z", true);
        m.visitJumpInsn(Opcodes.IFEQ, cacheMiss);
        m.visitFieldInsn(Opcodes.GETSTATIC, ARMOR_H, mapField, "L" + R2B_MAP + ";");
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, R2B_MAP, "getBoolean", "(Ljava/lang/Object;)Z", true);
        m.visitVarInsn(Opcodes.ISTORE, 3);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.MONITOREXIT);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitInsn(Opcodes.IRETURN);

        m.visitLabel(cacheMiss);
        m.visitFrame(Opcodes.F_NEW, 3, new Object[] { ITEM, R2B_OPEN, R2B_MAP }, 0, new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, ARMOR_H, computeMethod, "(L" + ITEM + ";)Z", false);
        m.visitVarInsn(Opcodes.ISTORE, 3);
        m.visitFieldInsn(Opcodes.GETSTATIC, ARMOR_H, mapField, "L" + R2B_MAP + ";");
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, R2B_MAP, "put", "(Ljava/lang/Object;Z)Z", true);
        m.visitInsn(Opcodes.POP);
        // Publish COW immutable snapshot copy
        m.visitTypeInsn(Opcodes.NEW, R2B_OPEN);
        m.visitInsn(Opcodes.DUP);
        m.visitFieldInsn(Opcodes.GETSTATIC, ARMOR_H, mapField, "L" + R2B_MAP + ";");
        m.visitMethodInsn(Opcodes.INVOKESPECIAL, R2B_OPEN, "<init>", "(L" + R2B_MAP + ";)V", false);
        m.visitFieldInsn(Opcodes.PUTSTATIC, ARMOR_H, snapField, "L" + R2B_OPEN + ";");
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.MONITOREXIT);
        m.visitLabel(tryEnd);
        m.visitVarInsn(Opcodes.ILOAD, 3);
        m.visitInsn(Opcodes.IRETURN);

        m.visitLabel(catchBlk);
        m.visitFrame(Opcodes.F_NEW, 3, new Object[] { ITEM, R2B_OPEN, R2B_MAP }, 1, new Object[] { "java/lang/Throwable" });
        m.visitVarInsn(Opcodes.ASTORE, 4);
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitInsn(Opcodes.MONITOREXIT);
        m.visitVarInsn(Opcodes.ALOAD, 4);
        m.visitInsn(Opcodes.ATHROW);
        return m;
    }

    // -------------------------------------------------------------------------
    // 3. BlockHelper.resolveParticle: lock-free volatile HashMap snapshot read
    // -------------------------------------------------------------------------
    static boolean patchBlockHelper(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        MethodNode orig = findMethod(cn, "resolveParticle", "(Ljava/lang/String;)L" + PARTICLE + ";");
        if (orig == null) throw new IllegalStateException("Missing BlockHelper.resolveParticle");
        cn.fields.add(new FieldNode(ACC_PSV, "oalgo$particleSnap", "Ljava/util/HashMap;", null, null));

        orig.name = "oalgo$resolveParticleSync";
        orig.access = ACC_PS;

        // Before every MONITOREXIT on normal return in orig, publish new HashMap snapshot?
        // Simpler: wrap orig in synchronized helper on PARTICLE_CACHE? Orig already synchronizes on PARTICLE_CACHE!
        // Just publish snapshot inside wrapper after calling orig when cache size grew!
        MethodNode wrap = new MethodNode(ACC_PS, "resolveParticle", "(Ljava/lang/String;)L" + PARTICLE + ";", null, null);
        {
            Label miss = new Label();
            Label tryStart = new Label();
            Label tryEnd = new Label();
            Label catchBlk = new Label();
            wrap.visitTryCatchBlock(tryStart, tryEnd, catchBlk, null);

            wrap.visitFieldInsn(Opcodes.GETSTATIC, BLOCK_H, "oalgo$particleSnap", "Ljava/util/HashMap;");
            wrap.visitVarInsn(Opcodes.ASTORE, 1);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitJumpInsn(Opcodes.IFNULL, miss);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "containsKey", "(Ljava/lang/Object;)Z", false);
            wrap.visitJumpInsn(Opcodes.IFEQ, miss);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            wrap.visitTypeInsn(Opcodes.CHECKCAST, PARTICLE);
            wrap.visitInsn(Opcodes.ARETURN);

            wrap.visitLabel(miss);
            wrap.visitFrame(Opcodes.F_NEW, 2, new Object[] { "java/lang/String", "java/util/HashMap" }, 0, new Object[0]);
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitMethodInsn(Opcodes.INVOKESTATIC, BLOCK_H, "oalgo$resolveParticleSync", "(Ljava/lang/String;)L" + PARTICLE + ";", false);
            wrap.visitVarInsn(Opcodes.ASTORE, 2);
            wrap.visitFieldInsn(Opcodes.GETSTATIC, BLOCK_H, "PARTICLE_CACHE", "Ljava/util/Map;");
            wrap.visitInsn(Opcodes.DUP);
            wrap.visitVarInsn(Opcodes.ASTORE, 3);
            wrap.visitInsn(Opcodes.MONITORENTER);
            wrap.visitLabel(tryStart);
            wrap.visitTypeInsn(Opcodes.NEW, "java/util/HashMap");
            wrap.visitInsn(Opcodes.DUP);
            wrap.visitFieldInsn(Opcodes.GETSTATIC, BLOCK_H, "PARTICLE_CACHE", "Ljava/util/Map;");
            wrap.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(Ljava/util/Map;)V", false);
            wrap.visitFieldInsn(Opcodes.PUTSTATIC, BLOCK_H, "oalgo$particleSnap", "Ljava/util/HashMap;");
            wrap.visitVarInsn(Opcodes.ALOAD, 3);
            wrap.visitInsn(Opcodes.MONITOREXIT);
            wrap.visitLabel(tryEnd);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitInsn(Opcodes.ARETURN);

            wrap.visitLabel(catchBlk);
            wrap.visitFrame(Opcodes.F_NEW, 4, new Object[] { "java/lang/String", "java/util/HashMap", PARTICLE, "java/util/Map" }, 1, new Object[] { "java/lang/Throwable" });
            wrap.visitVarInsn(Opcodes.ASTORE, 4);
            wrap.visitVarInsn(Opcodes.ALOAD, 3);
            wrap.visitInsn(Opcodes.MONITOREXIT);
            wrap.visitVarInsn(Opcodes.ALOAD, 4);
            wrap.visitInsn(Opcodes.ATHROW);
        }
        cn.methods.add(wrap);
        addMarkerField(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. TurbineRotorRenderer: unboxed IntList copy + zero-alloc BlockPos delta
    //    + FluidStack.copy() removal (shared with 6 other BERs)
    // -------------------------------------------------------------------------
    static int stripFluidStackCopy(MethodNode m) {
        int removed = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && FLUID_STACK.equals(mi.owner)
                    && "copy".equals(mi.name)
                    && ("()L" + FLUID_STACK + ";").equals(mi.desc)) {
                m.instructions.remove(mi);
                removed++;
            }
            n = nxt;
        }
        return removed;
    }

    static boolean patchTurbineRotorRenderer(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        MethodNode m = findMethod(cn, "extractRenderState",
            "(Lcom/nred/nuclearcraft/block_entity/turbine/TurbineControllerEntity;"
            + "Lcom/nred/nuclearcraft/render/block_entity/TurbineRotorRenderer$TurbineRenderState;"
            + "FLnet/minecraft/world/phys/Vec3;"
            + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        if (m == null) throw new IllegalStateException("Missing TurbineRotorRenderer.extractRenderState");

        // Helper: private static void oalgo$copyIntList(IntList dst, IntList src)
        MethodNode copyHelper = new MethodNode(ACC_PS, "oalgo$copyIntList", "(L" + INT_LIST + ";L" + INT_LIST + ";)V", null, null);
        {
            Label head = new Label();
            Label done = new Label();
            copyHelper.visitVarInsn(Opcodes.ALOAD, 1);
            copyHelper.visitMethodInsn(Opcodes.INVOKEINTERFACE, INT_LIST, "size", "()I", true);
            copyHelper.visitVarInsn(Opcodes.ISTORE, 2);
            copyHelper.visitInsn(Opcodes.ICONST_0);
            copyHelper.visitVarInsn(Opcodes.ISTORE, 3);
            copyHelper.visitLabel(head);
            copyHelper.visitFrame(Opcodes.F_NEW, 4, new Object[] { INT_LIST, INT_LIST, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            copyHelper.visitVarInsn(Opcodes.ILOAD, 3);
            copyHelper.visitVarInsn(Opcodes.ILOAD, 2);
            copyHelper.visitJumpInsn(Opcodes.IF_ICMPGE, done);
            copyHelper.visitVarInsn(Opcodes.ALOAD, 0);
            copyHelper.visitVarInsn(Opcodes.ALOAD, 1);
            copyHelper.visitVarInsn(Opcodes.ILOAD, 3);
            copyHelper.visitMethodInsn(Opcodes.INVOKEINTERFACE, INT_LIST, "getInt", "(I)I", true);
            copyHelper.visitMethodInsn(Opcodes.INVOKEINTERFACE, INT_LIST, "add", "(I)Z", true);
            copyHelper.visitInsn(Opcodes.POP);
            copyHelper.visitIincInsn(3, 1);
            copyHelper.visitJumpInsn(Opcodes.GOTO, head);
            copyHelper.visitLabel(done);
            copyHelper.visitFrame(Opcodes.F_NEW, 4, new Object[] { INT_LIST, INT_LIST, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            copyHelper.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(copyHelper);

        // Replace both boxing iterator loops copying bladeDepths & statorDepths:
        // Pattern: ALOAD 6; GETFIELD Turbine.<field> IntList; INVOKEINTERFACE iterator() ... GOTO loopHead
        Set<LabelNode> referencedLabels = new HashSet<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji) referencedLabels.add(ji.label);
            else if (n instanceof LookupSwitchInsnNode ls) { referencedLabels.add(ls.dflt); referencedLabels.addAll(ls.labels); }
            else if (n instanceof TableSwitchInsnNode ts) { referencedLabels.add(ts.dflt); referencedLabels.addAll(ts.labels); }
        }
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            referencedLabels.add(tcb.start);
            referencedLabels.add(tcb.end);
            referencedLabels.add(tcb.handler);
        }

        int loopsReplaced = 0;
        for (String field : new String[] { "bladeDepths", "statorDepths" }) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && "com/nred/nuclearcraft/multiblock/turbine/Turbine".equals(fi.owner)
                        && field.equals(fi.name)) {
                    AbstractInsnNode aloadTurb = prevReal(fi);
                    AbstractInsnNode iterCall = nextReal(fi);
                    if (!(iterCall instanceof MethodInsnNode mi && "iterator".equals(mi.name))) continue;
                    AbstractInsnNode scan = iterCall;
                    AbstractInsnNode loopEnd = null;
                    while (scan != null) {
                        if (scan instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                            loopEnd = scan;
                            break;
                        }
                        scan = scan.getNext();
                    }
                    if (loopEnd == null) throw new IllegalStateException("No loop end for " + field);
                    AbstractInsnNode after = loopEnd.getNext();
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD,
                        "com/nred/nuclearcraft/render/block_entity/TurbineRotorRenderer$TurbineRenderState",
                        field, "L" + INT_LIST + ";"));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD,
                        "com/nred/nuclearcraft/multiblock/turbine/Turbine",
                        field, "L" + INT_LIST + ";"));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRR, "oalgo$copyIntList", "(L" + INT_LIST + ";L" + INT_LIST + ";)V", false));
                    AbstractInsnNode cur = aloadTurb;
                    while (cur != after) {
                        AbstractInsnNode nxt = cur.getNext();
                        if (!(cur instanceof LabelNode ln && referencedLabels.contains(ln))) {
                            m.instructions.remove(cur);
                        }
                        cur = nxt;
                    }
                    // Also remove trailing loop-exit Label/FrameNode left immediately after GOTO if no remaining jump targets it
                    AbstractInsnNode tail = after;
                    while (tail != null && (tail instanceof LabelNode || tail instanceof LineNumberNode || tail instanceof FrameNode)) {
                        AbstractInsnNode nxt = tail.getNext();
                        if (tail instanceof FrameNode || tail instanceof LineNumberNode) m.instructions.remove(tail);
                        tail = nxt;
                    }
                    m.instructions.insertBefore(after, rep);
                    loopsReplaced++;
                    break;
                }
            }
        }
        if (loopsReplaced != 2) throw new IllegalStateException("Expected 2 IntList loops in TurbineRotorRenderer, got " + loopsReplaced);

        // Helper: private static void oalgo$setTankOffsets(TurbineRenderState state, BlockPos minPos, BlockPos tilePos)
        String trs = "com/nred/nuclearcraft/render/block_entity/TurbineRotorRenderer$TurbineRenderState";
        MethodNode mOff = new MethodNode(ACC_PS, "oalgo$setTankOffsets", "(L" + trs + ";L" + BLOCK_POS + ";L" + BLOCK_POS + ";)V", null, null);
        {
            String[] getters = { "getX", "getY", "getZ" };
            String[] fields = { "tankOffsetX", "tankOffsetY", "tankOffsetZ" };
            for (int i = 0; i < 3; i++) {
                mOff.visitVarInsn(Opcodes.ALOAD, 0);
                mOff.visitVarInsn(Opcodes.ALOAD, 1);
                mOff.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, getters[i], "()I", false);
                mOff.visitVarInsn(Opcodes.ALOAD, 2);
                mOff.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, getters[i], "()I", false);
                mOff.visitInsn(Opcodes.ISUB);
                mOff.visitFieldInsn(Opcodes.PUTFIELD, trs, fields[i], "I");
            }
            mOff.visitInsn(Opcodes.RETURN);
        }
        cn.methods.add(mOff);

        // Replace BlockPos.subtract(Vec3i) + ASTORE 19 + 3 tankOffset puts with oalgo$setTankOffsets(state, minPos, tilePos)
        // Keeping stackmap locals clean (no unused local 19; fix trailing append-BlockPos frame to same!).
        int subReplaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && BLOCK_POS.equals(mi.owner) && "subtract".equals(mi.name)
                    && ("(L" + VEC3I + ";)L" + BLOCK_POS + ";").equals(mi.desc)) {
                AbstractInsnNode astore = nextReal(mi);
                if (!(astore instanceof VarInsnNode va && va.getOpcode() == Opcodes.ASTORE)) continue;
                AbstractInsnNode scan = nextReal(astore);
                int ops = 0;
                List<FieldInsnNode> puts = new ArrayList<>();
                while (scan != null && ops < 15) {
                    if (scan instanceof FieldInsnNode pfi && pfi.getOpcode() == Opcodes.PUTFIELD
                            && pfi.name.startsWith("tankOffset")) {
                        puts.add(pfi);
                    }
                    scan = nextReal(scan);
                    ops++;
                }
                if (puts.size() != 3) throw new IllegalStateException("Unexpected tankOffset sequence in TurbineRotorRenderer: " + puts.size());
                AbstractInsnNode endExclusive = puts.get(2).getNext();
                // Stack before mi has [minPos, tilePos]; pass (state=aload_2, minPos, tilePos)
                // Easiest stack reorder: use local? Or swap state into helper taking (minPos, tilePos, state)!
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRR, "oalgo$setTankOffsets",
                    "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + trs + ";)V", false));
                // Update helper descriptor to (BlockPos, BlockPos, TurbineRenderState)
                mOff.desc = "(L" + BLOCK_POS + ";L" + BLOCK_POS + ";L" + trs + ";)V";
                mOff.instructions.clear();
                {
                    String[] getters = { "getX", "getY", "getZ" };
                    String[] fields = { "tankOffsetX", "tankOffsetY", "tankOffsetZ" };
                    for (int i = 0; i < 3; i++) {
                        mOff.visitVarInsn(Opcodes.ALOAD, 2);
                        mOff.visitVarInsn(Opcodes.ALOAD, 0);
                        mOff.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, getters[i], "()I", false);
                        mOff.visitVarInsn(Opcodes.ALOAD, 1);
                        mOff.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, getters[i], "()I", false);
                        mOff.visitInsn(Opcodes.ISUB);
                        mOff.visitFieldInsn(Opcodes.PUTFIELD, trs, fields[i], "I");
                    }
                    mOff.visitInsn(Opcodes.RETURN);
                }
                m.instructions.insertBefore(mi, rep);
                AbstractInsnNode cur = mi;
                while (cur != endExclusive) {
                    AbstractInsnNode nxt = cur.getNext();
                    if (!(cur instanceof LabelNode)) m.instructions.remove(cur);
                    cur = nxt;
                }
                subReplaced++;
                break;
            }
        }
        if (subReplaced != 1) throw new IllegalStateException("Expected 1 BlockPos.subtract in TurbineRotorRenderer, got " + subReplaced);

        // Normalize the remaining trailing FrameNode(s) after oalgo$setTankOffsets to F_NEW matching exact 16-entry locals!
        Object[] tailLocals = new Object[] {
            TRR,
            "com/nred/nuclearcraft/block_entity/turbine/TurbineControllerEntity",
            trs,
            Opcodes.FLOAT,
            "net/minecraft/world/phys/Vec3",
            "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay",
            "com/nred/nuclearcraft/multiblock/turbine/Turbine",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "net/minecraft/world/level/block/state/BlockState",
            "net/minecraft/core/Direction",
            Opcodes.LONG,
            BLOCK_POS,
            Opcodes.DOUBLE,
            Opcodes.DOUBLE
        };
        boolean passedOffsets = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "oalgo$setTankOffsets".equals(mi.name)) {
                passedOffsets = true;
                continue;
            }
            if (passedOffsets && n instanceof FrameNode) {
                m.instructions.set(n, new FrameNode(Opcodes.F_FULL, tailLocals.length, tailLocals, 0, new Object[0]));
            }
        }

        int copies = stripFluidStackCopy(m);
        if (copies != 1) throw new IllegalStateException("Expected 1 FluidStack.copy in TurbineRotorRenderer, got " + copies);

        // Strip unused local variable table entries whose slot/range may shift
        if (m.localVariables != null) m.localVariables.clear();
        addMarkerField(cn);
        return true;
    }

    static boolean patchBerFluidCopy(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        int total = 0;
        for (MethodNode m : cn.methods) {
            if ("extractRenderState".equals(m.name)) {
                total += stripFluidStackCopy(m);
            }
        }
        if (total == 0) throw new IllegalStateException("No FluidStack.copy found in " + cn.name + ".extractRenderState");
        addMarkerField(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. Harden #1308 RadiationHandler volatile fields (if #1308 applied)
    // -------------------------------------------------------------------------
    static boolean patchRadiationHandlerVolatile(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        boolean changed = false;
        for (FieldNode f : cn.fields) {
            if ("oalgo$immuneSrc".equals(f.name) || "oalgo$immuneSet".equals(f.name)) {
                if ((f.access & Opcodes.ACC_VOLATILE) == 0) {
                    f.access |= Opcodes.ACC_VOLATILE;
                    changed = true;
                }
            }
        }
        if (changed) addMarkerField(cn);
        return changed;
    }

    // -------------------------------------------------------------------------
    // 6. Harden #1308 AbstractRecipeHandler: move oalgo$cachePair write inside
    //    synchronized oalgo$getIndexedCacheSync so concurrent setRecipes/postReload
    //    cannot be overwritten by a stale pair.
    // -------------------------------------------------------------------------
    static boolean patchAbstractRecipeHandlerRace(ClassNode cn) {
        if (hasField(cn, "oalgo$s70NcOpt")) return false;
        MethodNode sync = findMethod(cn, "oalgo$getIndexedCacheSync", "(L" + RECIPE_MAP + ";)L" + RH_CACHE + ";");
        MethodNode wrap = findMethod(cn, "getIndexedCache", "(L" + RECIPE_MAP + ";)L" + RH_CACHE + ";");
        if (sync == null || wrap == null || !hasField(cn, "oalgo$cachePair")) return false;

        // Add store before every ARETURN in sync
        int retCount = 0;
        for (AbstractInsnNode n = sync.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                InsnList store = new InsnList();
                // Stack: [res]
                store.add(new InsnNode(Opcodes.DUP));
                store.add(new VarInsnNode(Opcodes.ALOAD, 0));
                store.add(new InsnNode(Opcodes.SWAP));
                // Stack: [res, this, res]
                store.add(new InsnNode(Opcodes.ICONST_2));
                store.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
                // Stack: [res, this, res, arr]
                store.add(new InsnNode(Opcodes.DUP_X1));
                // Stack: [res, this, arr, res, arr]
                store.add(new InsnNode(Opcodes.SWAP));
                // Stack: [res, this, arr, arr, res]
                store.add(new InsnNode(Opcodes.ICONST_1));
                store.add(new InsnNode(Opcodes.SWAP));
                // Stack: [res, this, arr, arr, 1, res]
                store.add(new InsnNode(Opcodes.AASTORE));
                // Stack: [res, this, arr]
                store.add(new InsnNode(Opcodes.DUP));
                store.add(new InsnNode(Opcodes.ICONST_0));
                store.add(new VarInsnNode(Opcodes.ALOAD, 1));
                store.add(new InsnNode(Opcodes.AASTORE));
                // Stack: [res, this, arr]
                store.add(new FieldInsnNode(Opcodes.PUTFIELD, ARH, "oalgo$cachePair", "[Ljava/lang/Object;"));
                sync.instructions.insertBefore(n, store);
                retCount++;
            }
        }
        if (retCount == 0) throw new IllegalStateException("No ARETURN in oalgo$getIndexedCacheSync");

        // Simplify wrapper slow path to just return oalgo$getIndexedCacheSync(map)
        wrap.instructions.clear();
        wrap.tryCatchBlocks.clear();
        if (wrap.localVariables != null) wrap.localVariables.clear();
        {
            Label miss = new Label();
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitFieldInsn(Opcodes.GETFIELD, ARH, "oalgo$cachePair", "[Ljava/lang/Object;");
            wrap.visitVarInsn(Opcodes.ASTORE, 2);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitJumpInsn(Opcodes.IFNULL, miss);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitInsn(Opcodes.ICONST_0);
            wrap.visitInsn(Opcodes.AALOAD);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitJumpInsn(Opcodes.IF_ACMPNE, miss);
            wrap.visitVarInsn(Opcodes.ALOAD, 2);
            wrap.visitInsn(Opcodes.ICONST_1);
            wrap.visitInsn(Opcodes.AALOAD);
            wrap.visitTypeInsn(Opcodes.CHECKCAST, RH_CACHE);
            wrap.visitInsn(Opcodes.ARETURN);
            wrap.visitLabel(miss);
            wrap.visitFrame(Opcodes.F_NEW, 3, new Object[] { ARH, RECIPE_MAP, "[Ljava/lang/Object;" }, 0, new Object[0]);
            wrap.visitVarInsn(Opcodes.ALOAD, 0);
            wrap.visitVarInsn(Opcodes.ALOAD, 1);
            wrap.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ARH, "oalgo$getIndexedCacheSync", "(L" + RECIPE_MAP + ";)L" + RH_CACHE + ";", false);
            wrap.visitInsn(Opcodes.ARETURN);
        }
        addMarkerField(cn);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path in = Path.of(args[1]);
        Path out = Path.of(args[2]);
        byte[] data = Files.readAllBytes(in);
        ClassNode cn = readClass(data);
        boolean changed = switch (mode) {
            case "geiger" -> patchGeiger(cn);
            case "armor" -> patchArmorHelper(cn);
            case "block" -> patchBlockHelper(cn);
            case "trr" -> patchTurbineRotorRenderer(cn);
            case "ber" -> patchBerFluidCopy(cn);
            case "rh" -> patchRadiationHandlerVolatile(cn);
            case "arh" -> patchAbstractRecipeHandlerRace(cn);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
        if (!changed) {
            System.out.println("SKIP:" + mode);
            System.exit(10);
        }
        byte[] patched = writeAndVerify(cn);
        Files.write(out, patched);
        System.out.println("PATCHED:" + mode + " " + cn.name + " " + data.length + "->" + patched.length);
    }
}
"""

PATCH_TARGETS = [
    ("geiger", "com/nred/nuclearcraft/block_entity/radiation/GeigerCounterEntity.class"),
    ("armor", "com/nred/nuclearcraft/util/ArmorHelper.class"),
    ("block", "com/nred/nuclearcraft/util/BlockHelper.class"),
    ("trr", "com/nred/nuclearcraft/render/block_entity/TurbineRotorRenderer.class"),
    ("ber", "com/nred/nuclearcraft/render/block_entity/MultiblockCondenserRender.class"),
    ("ber", "com/nred/nuclearcraft/render/block_entity/MultiblockDecayPoolRender.class"),
    ("ber", "com/nred/nuclearcraft/render/block_entity/MultiblockDistillerRender.class"),
    ("ber", "com/nred/nuclearcraft/render/block_entity/MultiblockElectrolyzerRender.class"),
    ("ber", "com/nred/nuclearcraft/render/block_entity/MultiblockHeatExchangerRender.class"),
    ("ber", "com/nred/nuclearcraft/render/block_entity/MultiblockInfiltratorRender.class"),
    ("rh", "com/nred/nuclearcraft/radiation/RadiationHandler.class"),
    ("arh", "com/nred/nuclearcraft/handler/AbstractRecipeHandler.class"),
]

REQUIRED_ENTRIES = [
    "com/nred/nuclearcraft/block_entity/radiation/GeigerCounterEntity.class",
    "com/nred/nuclearcraft/util/ArmorHelper.class",
    "com/nred/nuclearcraft/util/BlockHelper.class",
    *BER_CLASSES,
]


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    return Path(TARGET_JAR)


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for entry in REQUIRED_ENTRIES:
            if entry not in names or MARKER_TAG not in z.read(entry):
                return False
        # If #1308 patch_opt_nc_26_4.py is present, require our concurrency hardening too
        rh = z.read("com/nred/nuclearcraft/radiation/RadiationHandler.class")
        if b"oalgo$immuneSrc" in rh and MARKER_TAG not in rh:
            return False
        arh = z.read("com/nred/nuclearcraft/handler/AbstractRecipeHandler.class")
        if b"oalgo$getIndexedCacheSync" in arh and MARKER_TAG not in arh:
            return False
    return True


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="patch_s70_nc_opt_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70NcOpt.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            sys.stderr.write(f"javac failed:\n{c.stdout}\n{c.stderr}\n")
            return 2
        cp = asm_cp + os.pathsep + str(tdir)
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            for idx, (mode, entry) in enumerate(PATCH_TARGETS):
                if entry not in names:
                    sys.stderr.write(f"Missing entry {entry} in {jar_path.name}\n")
                    return 2
                in_f = tdir / f"{idx}_{mode}.in.class"
                out_f = tdir / f"{idx}_{mode}.out.class"
                in_f.write_bytes(z.read(entry))
                r = subprocess.run([java, "-cp", cp, "PatchS70NcOpt", mode, str(in_f), str(out_f)], capture_output=True, text=True)
                if r.returncode == 10:
                    print(r.stdout.strip())
                    continue
                if r.returncode != 0:
                    sys.stderr.write(f"PatchS70NcOpt({mode}, {entry}) failed:\n{r.stdout}\n{r.stderr}\n")
                    return 2
                print(r.stdout.strip())
                replacements[entry] = out_f.read_bytes()

        if not replacements:
            print(f"ALREADY_PATCHED: {jar_path}")
            return 0

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = info.extra
                    oi.compress_type = zipfile.ZIP_STORED if (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    ) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
    print(f"APPLIED: {jar_path} ({len(replacements)} classes updated)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OW2 ASM s70 optimization patcher for nuclearcraftneohaul-26.4.jar")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically")
    ap.add_argument("--mods", type=Path, help="Mods directory containing nuclearcraftneohaul-26.4.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Optional jar or directory path")
    args = ap.parse_args(argv)

    jar_path = resolve_jar(args.target, args.mods)
    if not jar_path.is_file():
        sys.stderr.write(f"Jar not found: {jar_path}\n")
        return 2
    try:
        if args.check:
            ok = check_jar(jar_path)
            print(("PATCHED: " if ok else "UNPATCHED: ") + str(jar_path))
            return 0 if ok else 1
        return apply_jar(jar_path, args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
