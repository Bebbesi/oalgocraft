#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Eternal Starlight (MC 26.4).

Fixes two concrete defects in `eternalstarlight-26.4.jar` (#3616 / #3654):

1. `EtherFluid.createProperties()`:
   In MC 26.4, `Fluid$Properties.<init>` defaults to `fogType = FogType.NONE` and
   `useCameraPositionForFogDetection = false`, and `Camera.calculateFogType()` reads
   both. `EtherFluid.createProperties()` never sets either, so swimming in
   `eternal_starlight:ether` (including `eternal_starlight:ether_river`) reports
   `FogType.NONE` — disabling `WaterFogEnvironment`, Distant Horizons fog, fluid FOV
   zoom, and triggering `ESClientHandler.onRenderFog`'s air-fog branch.
   Fix: chain `.fogType(FogType.WATER).useCameraPositionForFogDetection()` before
   `ARETURN` in `EtherFluid.createProperties()` (mirrors PR #604 for Bumblezone).

2. `ESTeleporter.getExistingPortal()` & `ESTeleporter.makePortal()`:
   - `getExistingPortal()` previously scanned `33 * 33 * 385 = 419,265` blocks via
     `ServerLevel.getBlockState()` on every portal trip without a cached portal,
     force-loading/generating surrounding chunks and scanning air/stone sections.
     Fix: scan only the destination chunk (loaded once via `level.getChunk`) plus
     already-loaded neighbors (`chunkSource.getChunkNow`), skip sections where
     `hasOnlyAir()` or `!maybeHas(ESTeleporter::oalgo$isPortalState)`, read directly
     via `section.getBlockState(lx, ly, lz)`, and return `Optional.of(cursor.immutable())`.
   - `makePortal()` previously spiraled radius `32` (`4,225` columns, up to `25`
     chunks sync-generated via `getHeight`) and fell back to unbounded `[y, maxY)`
     and `[y, minY]` sweeps calling `ESPortalBlock.placePortal`.
     Fix: reduce spiral radius `32 -> 16` (`1,089` cols, 4x smaller), skip unloaded
     chunks outside the `3x3` center chunk neighborhood, and bound the fallback Y
     sweeps to `min(maxY, pos.getY() + 32)` and `max(minY, pos.getY() - 32)`.

Uses OW2 ASM 9.x with `ClassReader.EXPAND_FRAMES`, explicit `F_NEW` StackMapTable
frames (`ClassWriter.COMPUTE_MAXS`), `CheckClassAdapter`, and `BasicVerifier`.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\eternalstarlight-26.4.jar")
ETHER_CLASS = "cn/leolezury/eternalstarlight/common/block/fluid/EtherFluid.class"
TELEPORTER_CLASS = "cn/leolezury/eternalstarlight/common/world/ESTeleporter.class"
TARGET_CLASSES = (ETHER_CLASS, TELEPORTER_CLASS)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.lang.invoke.LambdaMetafactory;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchESEtherFogTeleporter {
    private static final String FLUID_PROPS = "net/minecraft/world/level/material/Fluid$Properties";
    private static final String FOG_TYPE = "net/minecraft/world/level/material/FogType";
    private static final String FOG_TYPE_DESC = "(L" + FOG_TYPE + ";)L" + FLUID_PROPS + ";";
    private static final String USE_CAM_DESC = "()L" + FLUID_PROPS + ";";

    private static final String TELEPORTER = "cn/leolezury/eternalstarlight/common/world/ESTeleporter";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String SERVER_CHUNK_CACHE = "net/minecraft/server/level/ServerChunkCache";
    private static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    private static final String CHUNK_SECTION = "net/minecraft/world/level/chunk/LevelChunkSection";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUTABLE_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String WORLD_BORDER = "net/minecraft/world/level/border/WorldBorder";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String AXIS = "net/minecraft/core/Direction$Axis";
    private static final String HEIGHTMAP_TYPES = "net/minecraft/world/level/levelgen/Heightmap$Types";
    private static final String OPTIONAL = "java/util/Optional";
    private static final String PREDICATE = "java/util/function/Predicate";
    private static final String ITERABLE = "java/lang/Iterable";
    private static final String ITERATOR = "java/util/Iterator";
    private static final String PROPERTY = "net/minecraft/world/level/block/state/properties/Property";
    private static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    private static final String ES_BLOCKS = "cn/leolezury/eternalstarlight/common/registry/ESBlocks";
    private static final String REG_OBJ = "cn/leolezury/eternalstarlight/common/platform/registry/RegistryObject";
    private static final String ES_PORTAL = "cn/leolezury/eternalstarlight/common/block/ESPortalBlock";
    private static final String LEVEL_ACCESSOR = "net/minecraft/world/level/LevelAccessor";
    private static final String HELPER_PORTAL_STATE = "oalgo$isPortalState";
    private static final String HELPER_SHOULD_SKIP = "oalgo$shouldSkipColumn";

    private static void verifyClass(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter sink = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(sink, false), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static void handleEtherFluid(String mode, byte[] raw, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("createProperties".equals(mn.name) && ("()" + "L" + FLUID_PROPS + ";").equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + cn.name + ".createProperties");
            System.exit(2);
        }

        boolean hasFogType = false;
        boolean hasUseCam = false;
        AbstractInsnNode retInsn = null;
        int retCount = 0;

        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && FLUID_PROPS.equals(mi.owner)) {
                if ("fogType".equals(mi.name) && FOG_TYPE_DESC.equals(mi.desc)) {
                    hasFogType = true;
                } else if ("useCameraPositionForFogDetection".equals(mi.name) && USE_CAM_DESC.equals(mi.desc)) {
                    hasUseCam = true;
                }
            }
            if (insn.getOpcode() == Opcodes.ARETURN) {
                retInsn = insn;
                retCount++;
            }
        }
        if (retCount != 1 || retInsn == null) {
            System.err.println("UNEXPECTED_ARETURN_COUNT " + cn.name + " count=" + retCount);
            System.exit(2);
        }
        if (hasFogType != hasUseCam) {
            System.err.println("PARTIAL_PATCH_STATE " + cn.name + " fogType=" + hasFogType + " useCam=" + hasUseCam);
            System.exit(2);
        }
        boolean patched = hasFogType && hasUseCam;
        if ("check".equals(mode)) {
            System.out.println((patched ? "ALREADY_PATCHED " : "NEEDS_PATCH ") + cn.name);
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED " + cn.name);
            System.exit(0);
        }

        InsnList inject = new InsnList();
        inject.add(new FieldInsnNode(Opcodes.GETSTATIC, FOG_TYPE, "WATER", "L" + FOG_TYPE + ";"));
        inject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_PROPS, "fogType", FOG_TYPE_DESC, false));
        inject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_PROPS, "useCameraPositionForFogDetection", USE_CAM_DESC, false));
        target.instructions.insertBefore(retInsn, inject);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        Files.write(outPath, out);
        System.out.println("PATCHED " + cn.name + " (+fogType(WATER), +useCameraPositionForFogDetection())");
        System.exit(0);
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static void emitIsPortalState(ClassVisitor cv) {
        MethodVisitor mv = cv.visitMethod(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_PORTAL_STATE,
            "(L" + BLOCK_STATE + ";)Z",
            null,
            null
        );
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, ES_BLOCKS, "STARLIGHT_PORTAL", "L" + REG_OBJ + ";");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, REG_OBJ, "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, BLOCK);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(Ljava/lang/Object;)Z", false);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(2, 1);
        mv.visitEnd();
    }

    private static void emitShouldSkipColumn(ClassVisitor cv) {
        // Returns true if (x, z) is outside the 3x3 chunk neighborhood around origin AND not currently loaded.
        MethodVisitor mv = cv.visitMethod(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_SHOULD_SKIP,
            "(L" + SERVER_CHUNK_CACHE + ";IIII)Z",
            null,
            null
        );
        mv.visitCode();
        Label checkLoad = new Label();
        Label retFalse = new Label();
        // dcx = (x >> 4) - (originX >> 4)
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitJumpInsn(Opcodes.IF_ICMPGT, checkLoad);
        // dcz = (z >> 4) - (originZ >> 4)
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ILOAD, 4);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitJumpInsn(Opcodes.IF_ICMPLE, retFalse);

        mv.visitLabel(checkLoad);
        mv.visitFrame(Opcodes.F_NEW, 5, new Object[]{
            SERVER_CHUNK_CACHE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ILOAD, 1);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_CHUNK_CACHE, "getChunkNow", "(II)L" + LEVEL_CHUNK + ";", false);
        mv.visitJumpInsn(Opcodes.IFNONNULL, retFalse);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);

        mv.visitLabel(retFalse);
        mv.visitFrame(Opcodes.F_NEW, 5, new Object[]{
            SERVER_CHUNK_CACHE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{});
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(3, 5);
        mv.visitEnd();
    }

    private static void emitGetExistingPortal(ClassVisitor cv) {
        MethodVisitor mv = cv.visitMethod(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "getExistingPortal",
            "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + OPTIONAL + ";",
            "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + OPTIONAL + "<L" + BLOCK_POS + ";>;",
            null
        );
        mv.visitCode();
        // Locals:
        // 0: level (ServerLevel)
        // 1: pos (BlockPos)
        // 2: maxY, 3: minY, 4: border, 5: cursor, 6: chunkSource, 7: portalBlock, 8: portalPred
        // 9: minX, 10: maxX, 11: minZ, 12: maxZ, 13: originCX, 14: originCZ
        // 15: minCX, 16: maxCX, 17: minCZ, 18: maxCZ, 19: minSec
        // 20: cx, 21: bx0, 22: bx1, 23: cz, 24: chunk, 25: bz0, 26: bz1
        // 27: sections, 28: si, 29: section, 30: sy0, 31: sy1
        // 32: x, 33: lx, 34: z, 35: lz, 36: y, 37: state

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getMaxY", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getMinY", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getWorldBorder", "()L" + WORLD_BORDER + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitTypeInsn(Opcodes.NEW, MUTABLE_POS);
        mv.visitInsn(Opcodes.DUP);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, MUTABLE_POS, "<init>", "()V", false);
        mv.visitVarInsn(Opcodes.ASTORE, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunkSource", "()L" + SERVER_CHUNK_CACHE + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 6);
        mv.visitFieldInsn(Opcodes.GETSTATIC, ES_BLOCKS, "STARLIGHT_PORTAL", "L" + REG_OBJ + ";");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, REG_OBJ, "get", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, BLOCK);
        mv.visitVarInsn(Opcodes.ASTORE, 7);

        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            TELEPORTER,
            HELPER_PORTAL_STATE,
            "(L" + BLOCK_STATE + ";)Z",
            false
        );
        mv.visitInvokeDynamicInsn(
            "test",
            "()L" + PREDICATE + ";",
            bsm,
            Type.getType("(Ljava/lang/Object;)Z"),
            impl,
            Type.getType("(L" + BLOCK_STATE + ";)Z")
        );
        mv.visitVarInsn(Opcodes.ASTORE, 8);

        // minX/maxX/minZ/maxZ
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false);
        mv.visitInsn(Opcodes.DUP);
        mv.visitIntInsn(Opcodes.BIPUSH, 16);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitVarInsn(Opcodes.ISTORE, 9);
        mv.visitIntInsn(Opcodes.BIPUSH, 16);
        mv.visitInsn(Opcodes.IADD);
        mv.visitVarInsn(Opcodes.ISTORE, 10);

        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false);
        mv.visitInsn(Opcodes.DUP);
        mv.visitIntInsn(Opcodes.BIPUSH, 16);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitVarInsn(Opcodes.ISTORE, 11);
        mv.visitIntInsn(Opcodes.BIPUSH, 16);
        mv.visitInsn(Opcodes.IADD);
        mv.visitVarInsn(Opcodes.ISTORE, 12);

        // originCX/CZ
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 13);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 14);

        // minCX/maxCX/minCZ/maxCZ/minSec
        mv.visitVarInsn(Opcodes.ILOAD, 9);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 15);
        mv.visitVarInsn(Opcodes.ILOAD, 10);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 16);
        mv.visitVarInsn(Opcodes.ILOAD, 11);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 17);
        mv.visitVarInsn(Opcodes.ILOAD, 12);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 18);
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHR);
        mv.visitVarInsn(Opcodes.ISTORE, 19);

        Object[] frameCX = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER
        };
        Object[] frameCZ = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] frameChunkReady = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            LEVEL_CHUNK
        };
        Object[] frameSI = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            LEVEL_CHUNK, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + CHUNK_SECTION + ";",
            Opcodes.INTEGER
        };
        Object[] frameX = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            LEVEL_CHUNK, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + CHUNK_SECTION + ";",
            Opcodes.INTEGER, CHUNK_SECTION, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER
        };
        Object[] frameZ = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            LEVEL_CHUNK, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + CHUNK_SECTION + ";",
            Opcodes.INTEGER, CHUNK_SECTION, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] frameY = new Object[]{
            SERVER_LEVEL, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            MUTABLE_POS, SERVER_CHUNK_CACHE, BLOCK, PREDICATE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            LEVEL_CHUNK, Opcodes.INTEGER, Opcodes.INTEGER, "[L" + CHUNK_SECTION + ";",
            Opcodes.INTEGER, CHUNK_SECTION, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER
        };

        Label cxLoop = new Label(), cxDone = new Label();
        Label czLoop = new Label(), czNext = new Label(), czDone = new Label();
        Label loadCenter = new Label(), chunkReady = new Label();
        Label siLoop = new Label(), siNext = new Label(), siDone = new Label();
        Label xLoop = new Label(), xDone = new Label();
        Label zLoop = new Label(), zDone = new Label();
        Label yLoop = new Label(), yNext = new Label(), yDone = new Label();

        // for (cx = minCX; cx <= maxCX; cx++)
        mv.visitVarInsn(Opcodes.ILOAD, 15);
        mv.visitVarInsn(Opcodes.ISTORE, 20);
        mv.visitLabel(cxLoop);
        mv.visitFrame(Opcodes.F_NEW, frameCX.length, frameCX, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 20);
        mv.visitVarInsn(Opcodes.ILOAD, 16);
        mv.visitJumpInsn(Opcodes.IF_ICMPGT, cxDone);

        // bx0 = max(minX, cx << 4); bx1 = min(maxX, (cx << 4) + 15)
        mv.visitVarInsn(Opcodes.ILOAD, 9);
        mv.visitVarInsn(Opcodes.ILOAD, 20);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHL);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 21);
        mv.visitVarInsn(Opcodes.ILOAD, 10);
        mv.visitVarInsn(Opcodes.ILOAD, 20);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHL);
        mv.visitIntInsn(Opcodes.BIPUSH, 15);
        mv.visitInsn(Opcodes.IADD);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 22);

        // for (cz = minCZ; cz <= maxCZ; cz++)
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitVarInsn(Opcodes.ISTORE, 23);
        mv.visitLabel(czLoop);
        mv.visitFrame(Opcodes.F_NEW, frameCZ.length, frameCZ, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 23);
        mv.visitVarInsn(Opcodes.ILOAD, 18);
        mv.visitJumpInsn(Opcodes.IF_ICMPGT, czDone);

        // chunk = (cx == originCX && cz == originCZ) ? level.getChunk(cx, cz) : chunkSource.getChunkNow(cx, cz)
        mv.visitVarInsn(Opcodes.ILOAD, 20);
        mv.visitVarInsn(Opcodes.ILOAD, 13);
        mv.visitJumpInsn(Opcodes.IF_ICMPNE, loadCenter);
        mv.visitVarInsn(Opcodes.ILOAD, 23);
        mv.visitVarInsn(Opcodes.ILOAD, 14);
        mv.visitJumpInsn(Opcodes.IF_ICMPNE, loadCenter);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ILOAD, 20);
        mv.visitVarInsn(Opcodes.ILOAD, 23);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunk", "(II)L" + LEVEL_CHUNK + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 24);
        mv.visitJumpInsn(Opcodes.GOTO, chunkReady);

        mv.visitLabel(loadCenter);
        mv.visitFrame(Opcodes.F_NEW, frameCZ.length, frameCZ, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ILOAD, 20);
        mv.visitVarInsn(Opcodes.ILOAD, 23);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_CHUNK_CACHE, "getChunkNow", "(II)L" + LEVEL_CHUNK + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 24);

        mv.visitLabel(chunkReady);
        mv.visitFrame(Opcodes.F_NEW, frameChunkReady.length, frameChunkReady, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ALOAD, 24);
        mv.visitJumpInsn(Opcodes.IFNULL, czNext);

        // bz0 = max(minZ, cz << 4); bz1 = min(maxZ, (cz << 4) + 15)
        mv.visitVarInsn(Opcodes.ILOAD, 11);
        mv.visitVarInsn(Opcodes.ILOAD, 23);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHL);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 25);
        mv.visitVarInsn(Opcodes.ILOAD, 12);
        mv.visitVarInsn(Opcodes.ILOAD, 23);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHL);
        mv.visitIntInsn(Opcodes.BIPUSH, 15);
        mv.visitInsn(Opcodes.IADD);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 26);

        mv.visitVarInsn(Opcodes.ALOAD, 24);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, LEVEL_CHUNK, "getSections", "()[L" + CHUNK_SECTION + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 27);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitVarInsn(Opcodes.ISTORE, 28);

        mv.visitLabel(siLoop);
        mv.visitFrame(Opcodes.F_NEW, frameSI.length, frameSI, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 28);
        mv.visitVarInsn(Opcodes.ALOAD, 27);
        mv.visitInsn(Opcodes.ARRAYLENGTH);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, siDone);
        mv.visitVarInsn(Opcodes.ALOAD, 27);
        mv.visitVarInsn(Opcodes.ILOAD, 28);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ASTORE, 29);
        mv.visitVarInsn(Opcodes.ALOAD, 29);
        mv.visitJumpInsn(Opcodes.IFNULL, siNext);
        mv.visitVarInsn(Opcodes.ALOAD, 29);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CHUNK_SECTION, "hasOnlyAir", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, siNext);
        mv.visitVarInsn(Opcodes.ALOAD, 29);
        mv.visitVarInsn(Opcodes.ALOAD, 8);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CHUNK_SECTION, "maybeHas", "(L" + PREDICATE + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, siNext);

        // sy0 = max(minY, (minSec + si) << 4); sy1 = min(maxY, ((minSec + si) << 4) + 15)
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitVarInsn(Opcodes.ILOAD, 19);
        mv.visitVarInsn(Opcodes.ILOAD, 28);
        mv.visitInsn(Opcodes.IADD);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHL);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 30);
        mv.visitVarInsn(Opcodes.ILOAD, 2);
        mv.visitVarInsn(Opcodes.ILOAD, 19);
        mv.visitVarInsn(Opcodes.ILOAD, 28);
        mv.visitInsn(Opcodes.IADD);
        mv.visitInsn(Opcodes.ICONST_4);
        mv.visitInsn(Opcodes.ISHL);
        mv.visitIntInsn(Opcodes.BIPUSH, 15);
        mv.visitInsn(Opcodes.IADD);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 31);

        mv.visitVarInsn(Opcodes.ILOAD, 21);
        mv.visitVarInsn(Opcodes.ISTORE, 32);
        mv.visitLabel(xLoop);
        mv.visitFrame(Opcodes.F_NEW, frameX.length, frameX, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 32);
        mv.visitVarInsn(Opcodes.ILOAD, 22);
        mv.visitJumpInsn(Opcodes.IF_ICMPGT, xDone);
        mv.visitVarInsn(Opcodes.ILOAD, 32);
        mv.visitIntInsn(Opcodes.BIPUSH, 15);
        mv.visitInsn(Opcodes.IAND);
        mv.visitVarInsn(Opcodes.ISTORE, 33);

        mv.visitVarInsn(Opcodes.ILOAD, 25);
        mv.visitVarInsn(Opcodes.ISTORE, 34);
        mv.visitLabel(zLoop);
        mv.visitFrame(Opcodes.F_NEW, frameZ.length, frameZ, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 34);
        mv.visitVarInsn(Opcodes.ILOAD, 26);
        mv.visitJumpInsn(Opcodes.IF_ICMPGT, zDone);
        mv.visitVarInsn(Opcodes.ILOAD, 34);
        mv.visitIntInsn(Opcodes.BIPUSH, 15);
        mv.visitInsn(Opcodes.IAND);
        mv.visitVarInsn(Opcodes.ISTORE, 35);

        mv.visitVarInsn(Opcodes.ILOAD, 30);
        mv.visitVarInsn(Opcodes.ISTORE, 36);
        mv.visitLabel(yLoop);
        mv.visitFrame(Opcodes.F_NEW, frameY.length, frameY, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 36);
        mv.visitVarInsn(Opcodes.ILOAD, 31);
        mv.visitJumpInsn(Opcodes.IF_ICMPGT, yDone);

        mv.visitVarInsn(Opcodes.ALOAD, 29);
        mv.visitVarInsn(Opcodes.ILOAD, 33);
        mv.visitVarInsn(Opcodes.ILOAD, 36);
        mv.visitIntInsn(Opcodes.BIPUSH, 15);
        mv.visitInsn(Opcodes.IAND);
        mv.visitVarInsn(Opcodes.ILOAD, 35);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CHUNK_SECTION, "getBlockState", "(III)L" + BLOCK_STATE + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 37);

        mv.visitVarInsn(Opcodes.ALOAD, 37);
        mv.visitVarInsn(Opcodes.ALOAD, 7);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "is", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, yNext);
        mv.visitVarInsn(Opcodes.ALOAD, 37);
        mv.visitFieldInsn(Opcodes.GETSTATIC, ES_PORTAL, "CENTER", "L" + BOOL_PROP + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/Boolean");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, yNext);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ILOAD, 32);
        mv.visitVarInsn(Opcodes.ILOAD, 36);
        mv.visitVarInsn(Opcodes.ILOAD, 34);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "set", "(III)L" + MUTABLE_POS + ";", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, WORLD_BORDER, "isWithinBounds", "(L" + BLOCK_POS + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, yNext);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "immutable", "()L" + BLOCK_POS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, OPTIONAL, "of", "(Ljava/lang/Object;)L" + OPTIONAL + ";", false);
        mv.visitInsn(Opcodes.ARETURN);

        mv.visitLabel(yNext);
        mv.visitFrame(Opcodes.F_NEW, frameY.length, frameY, 0, new Object[]{});
        mv.visitIincInsn(36, 1);
        mv.visitJumpInsn(Opcodes.GOTO, yLoop);

        mv.visitLabel(yDone);
        mv.visitFrame(Opcodes.F_NEW, frameZ.length, frameZ, 0, new Object[]{});
        mv.visitIincInsn(34, 1);
        mv.visitJumpInsn(Opcodes.GOTO, zLoop);

        mv.visitLabel(zDone);
        mv.visitFrame(Opcodes.F_NEW, frameX.length, frameX, 0, new Object[]{});
        mv.visitIincInsn(32, 1);
        mv.visitJumpInsn(Opcodes.GOTO, xLoop);

        mv.visitLabel(xDone);
        mv.visitLabel(siNext);
        mv.visitFrame(Opcodes.F_NEW, frameSI.length, frameSI, 0, new Object[]{});
        mv.visitIincInsn(28, 1);
        mv.visitJumpInsn(Opcodes.GOTO, siLoop);

        mv.visitLabel(siDone);
        mv.visitLabel(czNext);
        mv.visitFrame(Opcodes.F_NEW, frameCZ.length, frameCZ, 0, new Object[]{});
        mv.visitIincInsn(23, 1);
        mv.visitJumpInsn(Opcodes.GOTO, czLoop);

        mv.visitLabel(czDone);
        mv.visitFrame(Opcodes.F_NEW, frameCX.length, frameCX, 0, new Object[]{});
        mv.visitIincInsn(20, 1);
        mv.visitJumpInsn(Opcodes.GOTO, cxLoop);

        mv.visitLabel(cxDone);
        mv.visitFrame(Opcodes.F_NEW, 2, new Object[]{SERVER_LEVEL, BLOCK_POS}, 0, new Object[]{});
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, OPTIONAL, "empty", "()L" + OPTIONAL + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(5, 38);
        mv.visitEnd();
    }

    private static void emitMakePortal(ClassVisitor cv) {
        MethodVisitor mv = cv.visitMethod(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "makePortal",
            "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";L" + AXIS + ";)L" + OPTIONAL + ";",
            "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";L" + AXIS + ";)L" + OPTIONAL + "<L" + BLOCK_POS + ";>;",
            null
        );
        mv.visitCode();
        // Locals:
        // 0: level, 1: pos, 2: axis
        // 3: maxY, 4: minY, 5: border, 6: chunkSource, 7: originX, 8: originY, 9: originZ
        // 10: upperFallback, 11: lowerFallback, 12: iter, 13: cursor, 14: h, 15: lo, 16: hi, 17: y

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getMaxY", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 3);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getMinY", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getWorldBorder", "()L" + WORLD_BORDER + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getChunkSource", "()L" + SERVER_CHUNK_CACHE + ";", false);
        mv.visitVarInsn(Opcodes.ASTORE, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 7);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 8);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 9);

        // upperFallback = min(maxY, originY + 32), lowerFallback = max(minY, originY - 32)
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitVarInsn(Opcodes.ILOAD, 8);
        mv.visitIntInsn(Opcodes.BIPUSH, 32);
        mv.visitInsn(Opcodes.IADD);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 10);
        mv.visitVarInsn(Opcodes.ILOAD, 4);
        mv.visitVarInsn(Opcodes.ILOAD, 8);
        mv.visitIntInsn(Opcodes.BIPUSH, 32);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 11);

        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitIntInsn(Opcodes.BIPUSH, 16);
        mv.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "EAST", "L" + DIRECTION + ";");
        mv.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "SOUTH", "L" + DIRECTION + ";");
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, BLOCK_POS, "spiralAround", "(L" + BLOCK_POS + ";IL" + DIRECTION + ";L" + DIRECTION + ";)L" + ITERABLE + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, ITERABLE, "iterator", "()L" + ITERATOR + ";", true);
        mv.visitVarInsn(Opcodes.ASTORE, 12);

        Object[] fIter = new Object[]{
            SERVER_LEVEL, BLOCK_POS, AXIS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            SERVER_CHUNK_CACHE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, ITERATOR
        };
        Object[] fCol = new Object[]{
            SERVER_LEVEL, BLOCK_POS, AXIS, Opcodes.INTEGER, Opcodes.INTEGER, WORLD_BORDER,
            SERVER_CHUNK_CACHE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, ITERATOR, MUTABLE_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        Label loop = new Label(), done = new Label();
        Label surfLoop = new Label(), surfNext = new Label(), surfDone = new Label();
        Label upLoop = new Label(), upNext = new Label(), upDone = new Label();
        Label downLoop = new Label(), downNext = new Label(), downDone = new Label();

        mv.visitLabel(loop);
        mv.visitFrame(Opcodes.F_NEW, fIter.length, fIter, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ALOAD, 12);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, ITERATOR, "hasNext", "()Z", true);
        mv.visitJumpInsn(Opcodes.IFEQ, done);
        mv.visitVarInsn(Opcodes.ALOAD, 12);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, ITERATOR, "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, MUTABLE_POS);
        mv.visitVarInsn(Opcodes.ASTORE, 13);

        // Skip unloaded outer-ring columns outside the 3x3 chunk neighborhood
        mv.visitVarInsn(Opcodes.ALOAD, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "getX", "()I", false);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "getZ", "()I", false);
        mv.visitVarInsn(Opcodes.ILOAD, 7);
        mv.visitVarInsn(Opcodes.ILOAD, 9);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, TELEPORTER, HELPER_SHOULD_SKIP, "(L" + SERVER_CHUNK_CACHE + ";IIII)Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, loop);

        // h = level.getHeight(WORLD_SURFACE, x, z)
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETSTATIC, HEIGHTMAP_TYPES, "WORLD_SURFACE", "L" + HEIGHTMAP_TYPES + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "getX", "()I", false);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "getZ", "()I", false);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getHeight", "(L" + HEIGHTMAP_TYPES + ";II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 14);

        // lo = max(minY, h - 10); hi = min(maxY, h + 10)
        mv.visitVarInsn(Opcodes.ILOAD, 4);
        mv.visitVarInsn(Opcodes.ILOAD, 14);
        mv.visitIntInsn(Opcodes.BIPUSH, 10);
        mv.visitInsn(Opcodes.ISUB);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 15);
        mv.visitVarInsn(Opcodes.ILOAD, 3);
        mv.visitVarInsn(Opcodes.ILOAD, 14);
        mv.visitIntInsn(Opcodes.BIPUSH, 10);
        mv.visitInsn(Opcodes.IADD);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
        mv.visitVarInsn(Opcodes.ISTORE, 16);

        // 1. Surface band [lo, hi)
        mv.visitVarInsn(Opcodes.ILOAD, 15);
        mv.visitVarInsn(Opcodes.ISTORE, 17);
        mv.visitLabel(surfLoop);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitVarInsn(Opcodes.ILOAD, 16);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, surfDone);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "setY", "(I)L" + MUTABLE_POS + ";", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, WORLD_BORDER, "isWithinBounds", "(L" + BLOCK_POS + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, surfNext);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitInsn(Opcodes.ICONST_2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, ES_PORTAL, "placePortal", "(L" + LEVEL_ACCESSOR + ";L" + BLOCK_POS + ";L" + AXIS + ";I)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, surfNext);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "UP", "L" + DIRECTION + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "relative", "(L" + DIRECTION + ";)L" + BLOCK_POS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, OPTIONAL, "of", "(Ljava/lang/Object;)L" + OPTIONAL + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(surfNext);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitIincInsn(17, 1);
        mv.visitJumpInsn(Opcodes.GOTO, surfLoop);

        // 2. Bounded upward fallback [originY, min(maxY, originY + 32))
        mv.visitLabel(surfDone);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 8);
        mv.visitVarInsn(Opcodes.ISTORE, 17);
        mv.visitLabel(upLoop);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitVarInsn(Opcodes.ILOAD, 10);
        mv.visitJumpInsn(Opcodes.IF_ICMPGE, upDone);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "setY", "(I)L" + MUTABLE_POS + ";", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, WORLD_BORDER, "isWithinBounds", "(L" + BLOCK_POS + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, upNext);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitInsn(Opcodes.ICONST_2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, ES_PORTAL, "placePortal", "(L" + LEVEL_ACCESSOR + ";L" + BLOCK_POS + ";L" + AXIS + ";I)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, upNext);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "UP", "L" + DIRECTION + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "relative", "(L" + DIRECTION + ";)L" + BLOCK_POS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, OPTIONAL, "of", "(Ljava/lang/Object;)L" + OPTIONAL + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(upNext);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitIincInsn(17, 1);
        mv.visitJumpInsn(Opcodes.GOTO, upLoop);

        // 3. Bounded downward fallback [originY, max(minY, originY - 32)]
        mv.visitLabel(upDone);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 8);
        mv.visitVarInsn(Opcodes.ISTORE, 17);
        mv.visitLabel(downLoop);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitVarInsn(Opcodes.ILOAD, 11);
        mv.visitJumpInsn(Opcodes.IF_ICMPLE, downDone);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitVarInsn(Opcodes.ILOAD, 17);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "setY", "(I)L" + MUTABLE_POS + ";", false);
        mv.visitInsn(Opcodes.POP);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, WORLD_BORDER, "isWithinBounds", "(L" + BLOCK_POS + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, downNext);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitInsn(Opcodes.ICONST_2);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, ES_PORTAL, "placePortal", "(L" + LEVEL_ACCESSOR + ";L" + BLOCK_POS + ";L" + AXIS + ";I)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, downNext);
        mv.visitVarInsn(Opcodes.ALOAD, 13);
        mv.visitFieldInsn(Opcodes.GETSTATIC, DIRECTION, "UP", "L" + DIRECTION + ";");
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MUTABLE_POS, "relative", "(L" + DIRECTION + ";)L" + BLOCK_POS + ";", false);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, OPTIONAL, "of", "(Ljava/lang/Object;)L" + OPTIONAL + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitLabel(downNext);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitIincInsn(17, -1);
        mv.visitJumpInsn(Opcodes.GOTO, downLoop);

        mv.visitLabel(downDone);
        mv.visitFrame(Opcodes.F_NEW, fCol.length, fCol, 0, new Object[]{});
        mv.visitJumpInsn(Opcodes.GOTO, loop);

        mv.visitLabel(done);
        mv.visitFrame(Opcodes.F_NEW, 3, new Object[]{SERVER_LEVEL, BLOCK_POS, AXIS}, 0, new Object[]{});
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, OPTIONAL, "empty", "()L" + OPTIONAL + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(5, 18);
        mv.visitEnd();
    }

    private static void handleTeleporter(String mode, byte[] raw, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        String existingDesc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + OPTIONAL + ";";
        String makeDesc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";L" + AXIS + ";)L" + OPTIONAL + ";";
        if (!hasMethod(cn, "getExistingPortal", existingDesc) || !hasMethod(cn, "makePortal", makeDesc)) {
            System.err.println("MISSING_METHOD in " + cn.name);
            System.exit(2);
        }

        boolean hasPortalHelper = hasMethod(cn, HELPER_PORTAL_STATE, "(L" + BLOCK_STATE + ";)Z");
        boolean hasSkipHelper = hasMethod(cn, HELPER_SHOULD_SKIP, "(L" + SERVER_CHUNK_CACHE + ";IIII)Z");
        if (hasPortalHelper != hasSkipHelper) {
            System.err.println("PARTIAL_PATCH_STATE " + cn.name + " portalHelper=" + hasPortalHelper + " skipHelper=" + hasSkipHelper);
            System.exit(2);
        }
        boolean patched = hasPortalHelper && hasSkipHelper;
        boolean makeNeedsFrame = false;
        boolean badBlockIsAbi = false;
        if (patched) {
            String badIsDesc = "(L" + BLOCK + ";)Z";
            for (MethodNode mn : cn.methods) {
                if ("makePortal".equals(mn.name) && makeDesc.equals(mn.desc)) {
                    // Detect missing F_NEW frame at downDone (branch target of IF_ICMPLE before GOTO loop).
                    for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn.getOpcode() == Opcodes.IF_ICMPLE && insn instanceof JumpInsnNode ji) {
                            AbstractInsnNode t = ji.label;
                            while (t != null && (t.getType() == AbstractInsnNode.LABEL || t.getType() == AbstractInsnNode.LINE)) {
                                t = t.getNext();
                            }
                            if (t == null || t.getType() != AbstractInsnNode.FRAME) {
                                makeNeedsFrame = true;
                            }
                        }
                    }
                }
                if ((HELPER_PORTAL_STATE.equals(mn.name) && ("(L" + BLOCK_STATE + ";)Z").equals(mn.desc))
                    || ("getExistingPortal".equals(mn.name) && existingDesc.equals(mn.desc))) {
                    for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                        if (insn instanceof MethodInsnNode mi && BLOCK_STATE.equals(mi.owner)
                            && "is".equals(mi.name) && badIsDesc.equals(mi.desc)) {
                            badBlockIsAbi = true;
                        }
                    }
                }
            }
        }
        if ("check".equals(mode)) {
            boolean ok = patched && !makeNeedsFrame && !badBlockIsAbi;
            String note = makeNeedsFrame ? " (frame-repair)" : (badBlockIsAbi ? " (abi-repair: BlockState.is(Object))" : "");
            System.out.println((ok ? "ALREADY_PATCHED " : "NEEDS_PATCH ") + cn.name + note);
            System.exit(ok ? 0 : 1);
        }
        if (patched && !makeNeedsFrame && !badBlockIsAbi) {
            Files.write(outPath, raw);
            System.out.println("NOOP_ALREADY_PATCHED " + cn.name);
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                if (HELPER_PORTAL_STATE.equals(name) && ("(L" + BLOCK_STATE + ";)Z").equals(desc)) return null;
                if (HELPER_SHOULD_SKIP.equals(name) && ("(L" + SERVER_CHUNK_CACHE + ";IIII)Z").equals(desc)) return null;
                if ("getExistingPortal".equals(name) && existingDesc.equals(desc)) return null;
                if ("makePortal".equals(name) && makeDesc.equals(desc)) return null;
                return super.visitMethod(access, name, desc, sig, ex);
            }

            @Override
            public void visitEnd() {
                emitIsPortalState(cw);
                emitShouldSkipColumn(cw);
                emitGetExistingPortal(cw);
                emitMakePortal(cw);
                super.visitEnd();
            }
        };
        new ClassReader(raw).accept(cv, ClassReader.EXPAND_FRAMES);
        byte[] out = cw.toByteArray();
        verifyClass(out, cn.name);
        Files.write(outPath, out);
        System.out.println("PATCHED " + cn.name + " (section maybeHas getExistingPortal + radius-16 bounded makePortal)");
        System.exit(0);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        byte[] raw = Files.readAllBytes(inPath);

        if ("ether".equals(kind)) {
            handleEtherFluid(mode, raw, outPath);
        } else if ("teleporter".equals(kind)) {
            handleTeleporter(mode, raw, outPath);
        } else {
            System.err.println("UNKNOWN_KIND " + kind);
            System.exit(2);
        }
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchESEtherFogTeleporter.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2

    targets = ((ETHER_CLASS, "ether"), (TELEPORTER_CLASS, "teleporter"))
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for cls, _ in targets:
            if cls not in names:
                print(f"ERROR: missing {cls}", file=sys.stderr)
                return 2
        orig_map = {cls: z.read(cls) for cls, _ in targets}

    needs_patch = False
    replacements: dict[str, bytes] = {}
    for idx, (cls, kind) in enumerate(targets):
        in_file = td_path / f"in_{kind}_{idx}.class"
        out_file = td_path / f"out_{kind}_{idx}.class"
        in_file.write_bytes(orig_map[cls])

        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchESEtherFogTeleporter", mode, kind, str(in_file)]
        if mode == "apply":
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        out_txt = (r_res.stdout or r_res.stderr).strip()
        if out_txt:
            print(out_txt)
        if r_res.returncode == 2:
            return 2
        if mode == "check":
            if r_res.returncode == 1:
                needs_patch = True
            elif r_res.returncode != 0:
                return r_res.returncode
        elif mode == "apply":
            if r_res.returncode != 0:
                return r_res.returncode
            new_bytes = out_file.read_bytes()
            if new_bytes != orig_map[cls]:
                replacements[cls] = new_bytes

    if mode == "check":
        return 1 if needs_patch else 0
    if replacements:
        rewrite_jar(jar_path, replacements)
        print(f"WROTE {len(replacements)} classes -> {jar_path}")
    return 0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip(path: Path) -> tuple[bool, int]:
    bad_jij = 0
    with zipfile.ZipFile(path, "r") as z:
        ok = z.testzip() is None
        for info in z.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad_jij += 1
    return ok, bad_jij


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    c1 = td_path / "copy1.jar"
    c2 = td_path / "copy2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)

    neg_rc = run_mode(c1, "check", td_path, java, cp)
    neg_ok = (neg_rc == 1)

    rc1 = run_mode(c1, "apply", td_path, java, cp)
    if rc1 != 0:
        print(f"SELF_TEST FAIL apply1 rc={rc1}")
        return 2
    h1 = sha256_file(c1)

    rc1b = run_mode(c1, "apply", td_path, java, cp)
    h1b = sha256_file(c1)
    idem_ok = (rc1b == 0 and h1 == h1b)

    chk_after = run_mode(c1, "check", td_path, java, cp)
    neg_ok = neg_ok and (chk_after == 0)

    rc2 = run_mode(c2, "apply", td_path, java, cp)
    h2 = sha256_file(c2)
    det_ok = (rc2 == 0 and h1 == h2)

    zip_ok, bad_jij = check_zip(c1)
    print(f"SELF_TEST: IDEM={idem_ok} DET={det_ok} NEG={neg_ok} zip_ok={zip_ok} bad_jij={bad_jij} sha256={h1[:16]}")
    return 0 if (idem_ok and det_ok and neg_ok and zip_ok and bad_jij == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="es_ether_tp_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        if args.check:
            return run_mode(args.jar, "check", td_path, java, cp)
        return run_mode(args.jar, "apply", td_path, java, cp)


if __name__ == "__main__":
    raise SystemExit(main())
