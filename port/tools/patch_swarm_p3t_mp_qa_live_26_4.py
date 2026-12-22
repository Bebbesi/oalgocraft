#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for live MP QA bugs (#1574, #1575):

1. ImmersiveEngineering-Suite-26.4.jar (#1574 — P0 Dedicated Server AB-BA Deadlock):
   - flaxbeard/immersivepetroleum/common/world/FeatureReservoir:
     During FEATURES chunkgen, FeatureReservoir.place() unwrapped WorldGenLevel -> ServerLevel
     and called scanChunkForNewReservoirs() -> ServerLevel.getBiome(pos) -> ServerChunkCache.getChunkOffThread
     -> CompletableFuture.join(), deadlocking Worker-Main threads and freezing Server thread.
     Fix: pass the active WorldGenLevel via ThreadLocal<WorldGenLevel> oalgo$activeReader in
     oalgo$scanWithReader() and redirect ServerLevel.getBiome(BlockPos) in scanChunkForNewReservoirs()
     to oalgo$getBiome(ServerLevel, BlockPos) which queries WorldGenLevel.getBiome(pos) directly
     from the in-progress WorldGenRegion without triggering ServerChunkCache chunk loads.

2. eidolon_repraised-26.4.jar (#1575 #1 — P0 Real-MP Client Disconnect):
   - alexthw/eidolon_repraised/common/entity/{SlimySlugEntity,RavenEntity,WraithEntity,ZombieBruteEntity}:
     Constructors manually called this.registerGoals() unconditionally on ClientLevel, causing
     BreedGoal.<init> -> Goal.getServerLevel() -> ClassCastException: ClientLevel cannot be cast
     to ServerLevel on MP client spawn.
     Fix: route <init>'s this.registerGoals() through oalgo$registerGoalsIfServer(self, level)
     which guards `if (level instanceof ServerLevel) self.registerGoals();`.

3. hexerei-26.4.jar (#1575 #1/#2/#3):
   - net/joefoxe/hexerei/client/renderer/entity/custom/{CrowEntity,OwlEntity}:
     Remaining 2 pack-wide unguarded <init> -> registerGoals() sites, guarded identically with
     oalgo$registerGoalsIfServer(self, level).
   - net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile:
     <init> unconditionally instantiated client-only PageDrawing (referencing LocalPlayer),
     throwing NoClassDefFoundError on Dedicated Server when placing hexerei:book_of_shadows_altar.
     Fix: guard instantiation via oalgo$createDrawing(this) checking FMLEnvironment.getDist().isClient()
     and null-guard drawing.tick() via oalgo$tickDrawing(PageDrawing).
   - assets/hexerei/models/item/book_of_shadows.json:
     Replace legacy 1.21 "parent": "builtin/entity" (purple/black checkerboard in MC 26.4)
     with "parent": "hexerei:block/book_of_shadows" and clean inventory/hand display transforms.

Strict bytecode/resource precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

IE_CLASSES = (
    "flaxbeard/immersivepetroleum/common/world/FeatureReservoir.class",
)

EIDOLON_CLASSES = (
    "alexthw/eidolon_repraised/common/entity/SlimySlugEntity.class",
    "alexthw/eidolon_repraised/common/entity/RavenEntity.class",
    "alexthw/eidolon_repraised/common/entity/WraithEntity.class",
    "alexthw/eidolon_repraised/common/entity/ZombieBruteEntity.class",
)

HEXEREI_CLASSES = (
    "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity.class",
    "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity.class",
    "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class",
)

HEXEREI_BOOK_MODEL = "assets/hexerei/models/item/book_of_shadows.json"
HEXEREI_BOOK_MODEL_DESIRED = {
    "parent": "hexerei:block/book_of_shadows",
    "display": {
        "thirdperson_righthand": {
            "rotation": [65, 45, 0],
            "translation": [2.5, 2.5, 1.0],
            "scale": [0.55, 0.55, 0.55],
        },
        "thirdperson_lefthand": {
            "rotation": [65, 45, 0],
            "translation": [2.5, 2.5, 1.0],
            "scale": [0.55, 0.55, 0.55],
        },
        "firstperson_righthand": {
            "rotation": [30, 135, 0],
            "translation": [2.0, 2.5, 0.0],
            "scale": [0.55, 0.55, 0.55],
        },
        "firstperson_lefthand": {
            "rotation": [30, 135, 0],
            "translation": [2.0, 2.5, 0.0],
            "scale": [0.55, 0.55, 0.55],
        },
        "ground": {
            "rotation": [0, 0, 0],
            "translation": [2.5, 2.0, 1.0],
            "scale": [0.45, 0.45, 0.45],
        },
        "gui": {
            "rotation": [55, 35, 0],
            "translation": [4.5, 2.0, 0.0],
            "scale": [0.85, 0.85, 0.85],
        },
        "head": {
            "rotation": [0, 180, 0],
            "translation": [-2.5, 10.0, 1.0],
            "scale": [0.75, 0.75, 0.75],
        },
        "fixed": {
            "rotation": [-90, 0, 0],
            "translation": [4.0, -1.5, -3.0],
            "scale": [0.85, 0.85, 0.85],
        },
    },
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class MpQaLivePatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String WORLD_GEN_LEVEL = "net/minecraft/world/level/WorldGenLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String CHUNK_POS = "net/minecraft/world/level/ChunkPos";
    static final String RANDOM_SOURCE = "net/minecraft/util/RandomSource";
    static final String FML_ENV = "net/neoforged/fml/loading/FMLEnvironment";
    static final String DIST = "net/neoforged/api/distmarker/Dist";
    static final String PAGE_DRAWING = "net/joefoxe/hexerei/data/books/PageDrawing";
    static final String ALTAR_TILE = "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: MpQaLivePatcher <check|apply> <ie|eidolon|hexerei> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = 0;
        switch (target) {
            case "ie" -> {
                pending += patchFeatureReservoir(inDir, outDir,
                    "flaxbeard/immersivepetroleum/common/world/FeatureReservoir.class", checkOnly);
            }
            case "eidolon" -> {
                String[] ents = {
                    "alexthw/eidolon_repraised/common/entity/SlimySlugEntity.class",
                    "alexthw/eidolon_repraised/common/entity/RavenEntity.class",
                    "alexthw/eidolon_repraised/common/entity/WraithEntity.class",
                    "alexthw/eidolon_repraised/common/entity/ZombieBruteEntity.class"
                };
                for (String e : ents) {
                    pending += patchEntityRegisterGoals(inDir, outDir, e, checkOnly);
                }
            }
            case "hexerei" -> {
                pending += patchEntityRegisterGoals(inDir, outDir,
                    "net/joefoxe/hexerei/client/renderer/entity/custom/CrowEntity.class", checkOnly);
                pending += patchEntityRegisterGoals(inDir, outDir,
                    "net/joefoxe/hexerei/client/renderer/entity/custom/OwlEntity.class", checkOnly);
                pending += patchBookOfShadowsAltarTile(inDir, outDir,
                    "net/joefoxe/hexerei/tileentity/BookOfShadowsAltarTile.class", checkOnly);
            }
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
            }
        }
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static int patchFeatureReservoir(Path inDir, Path outDir, String rel, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);

        String placeDesc = "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;)Z";
        String scanDesc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/util/RandomSource;)V";
        String scanWithReaderDesc = "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/util/RandomSource;)V";
        String getBiomeDesc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;";

        MethodNode mPlace = findMethod(cn, "place", placeDesc);
        MethodNode mScan = findMethod(cn, "scanChunkForNewReservoirs", scanDesc);
        MethodNode mClinit = findMethod(cn, "<clinit>", "()V");
        if (mPlace == null || mScan == null || mClinit == null) {
            System.err.println("PRECOND_FAIL: missing FeatureReservoir methods");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasField = cn.fields.stream().anyMatch(f -> "oalgo$activeReader".equals(f.name));
        boolean hasScanWrapper = findMethod(cn, "oalgo$scanWithReader", scanWithReaderDesc) != null;
        boolean hasGetBiome = findMethod(cn, "oalgo$getBiome", getBiomeDesc) != null;

        MethodInsnNode placeScanOrig = null;
        int placeScanFixed = 0;
        for (AbstractInsnNode n = mPlace.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)) {
                if ("scanChunkForNewReservoirs".equals(mi.name) && scanDesc.equals(mi.desc)) {
                    placeScanOrig = mi;
                } else if ("oalgo$scanWithReader".equals(mi.name) && scanWithReaderDesc.equals(mi.desc)) {
                    placeScanFixed++;
                }
            }
        }

        MethodInsnNode biomeOrig = null;
        int biomeFixed = 0;
        for (AbstractInsnNode n = mScan.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && SERVER_LEVEL.equals(mi.owner)
                    && "getBiome".equals(mi.name) && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;".equals(mi.desc)) {
                    biomeOrig = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                    && "oalgo$getBiome".equals(mi.name) && getBiomeDesc.equals(mi.desc)) {
                    biomeFixed++;
                }
            }
        }

        if (hasField && hasScanWrapper && hasGetBiome && placeScanOrig == null && placeScanFixed == 1
            && biomeOrig == null && biomeFixed == 1) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (hasField || hasScanWrapper || hasGetBiome || placeScanOrig == null || placeScanFixed != 0
            || biomeOrig == null || biomeFixed != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "]: unexpected state hasField=" + hasField
                + " placeScanOrig=" + (placeScanOrig != null) + " biomeOrig=" + (biomeOrig != null));
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // 1. Add private static final ThreadLocal<WorldGenLevel> oalgo$activeReader = new ThreadLocal<>();
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$activeReader", "Ljava/lang/ThreadLocal;", null, null));

        // Initialize in <clinit> before RETURN
        AbstractInsnNode clinitRet = null;
        for (AbstractInsnNode n = mClinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) clinitRet = n;
        }
        if (clinitRet == null) {
            System.err.println("PRECOND_FAIL: FeatureReservoir.<clinit> missing RETURN");
            System.exit(RC_PRECOND_FAIL);
        }
        InsnList initTl = new InsnList();
        initTl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
        initTl.add(new InsnNode(Opcodes.DUP));
        initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
        initTl.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        mClinit.instructions.insertBefore(clinitRet, initTl);

        // 2. In place(): find `aload 5; aload 6; aload 3; invokestatic scanChunkForNewReservoirs`
        //    and insert `aload 1` before `aload 5`, replacing target with `oalgo$scanWithReader`.
        AbstractInsnNode a3 = placeScanOrig.getPrevious();
        AbstractInsnNode a6 = a3 != null ? a3.getPrevious() : null;
        AbstractInsnNode a5 = a6 != null ? a6.getPrevious() : null;
        if (!(a5 instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 5
              && a6 instanceof VarInsnNode v6 && v6.getOpcode() == Opcodes.ALOAD && v6.var == 6
              && a3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3)) {
            System.err.println("PRECOND_FAIL: unexpected argument load sequence before scanChunkForNewReservoirs in place()");
            System.exit(RC_PRECOND_FAIL);
        }
        mPlace.instructions.insertBefore(a5, new VarInsnNode(Opcodes.ALOAD, 1));
        mPlace.instructions.set(placeScanOrig, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$scanWithReader", scanWithReaderDesc, false));

        // 3. In scanChunkForNewReservoirs(): replace ServerLevel.getBiome(BlockPos) with oalgo$getBiome(ServerLevel, BlockPos)
        mScan.instructions.set(biomeOrig, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$getBiome", getBiomeDesc, false));

        // 4. Add oalgo$scanWithReader(WorldGenLevel reader, ServerLevel level, ChunkPos pos, RandomSource rng)
        MethodNode mWrap = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$scanWithReader", scanWithReaderDesc, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lPrevNonNull1 = new LabelNode();
        LabelNode lDone1 = new LabelNode();
        LabelNode lPrevNonNull2 = new LabelNode();
        LabelNode lThrow = new LabelNode();
        mWrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        InsnList wi = mWrap.instructions;
        // WorldGenLevel prev = (WorldGenLevel) oalgo$activeReader.get();
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        wi.add(new TypeInsnNode(Opcodes.CHECKCAST, WORLD_GEN_LEVEL));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // oalgo$activeReader.set(reader);
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        // try { scanChunkForNewReservoirs(level, pos, rng); }
        wi.add(lTryStart);
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "scanChunkForNewReservoirs", scanDesc, false));
        wi.add(lTryEnd);
        // normal finally: if (prev == null) remove() else set(prev)
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new JumpInsnNode(Opcodes.IFNONNULL, lPrevNonNull1));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        wi.add(new JumpInsnNode(Opcodes.GOTO, lDone1));
        wi.add(lPrevNonNull1);
        wi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{WORLD_GEN_LEVEL}, 0, null));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        wi.add(lDone1);
        wi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wi.add(new InsnNode(Opcodes.RETURN));
        // exception finally
        wi.add(lCatch);
        wi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        wi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new JumpInsnNode(Opcodes.IFNONNULL, lPrevNonNull2));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        wi.add(new JumpInsnNode(Opcodes.GOTO, lThrow));
        wi.add(lPrevNonNull2);
        wi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/Throwable"}, 0, null));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        wi.add(lThrow);
        wi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        wi.add(new InsnNode(Opcodes.ATHROW));
        mWrap.maxStack = 3;
        mWrap.maxLocals = 6;
        cn.methods.add(mWrap);

        // 5. Add oalgo$getBiome(ServerLevel level, BlockPos pos):
        //    WorldGenLevel wgl = (WorldGenLevel) oalgo$activeReader.get();
        //    if (wgl != null) return wgl.getBiome(pos);
        //    return level.getBiome(pos);
        MethodNode mBiome = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getBiome", getBiomeDesc, null, null);
        LabelNode lFallback = new LabelNode();
        InsnList bi = mBiome.instructions;
        bi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$activeReader", "Ljava/lang/ThreadLocal;"));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        bi.add(new TypeInsnNode(Opcodes.CHECKCAST, WORLD_GEN_LEVEL));
        bi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WORLD_GEN_LEVEL, "getBiome",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", true));
        bi.add(new InsnNode(Opcodes.ARETURN));
        bi.add(lFallback);
        bi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{WORLD_GEN_LEVEL}, 0, null));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getBiome",
            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/core/Holder;", false));
        bi.add(new InsnNode(Opcodes.ARETURN));
        mBiome.maxStack = 2;
        mBiome.maxLocals = 3;
        cn.methods.add(mBiome);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    static int patchEntityRegisterGoals(Path inDir, Path outDir, String rel, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);

        String ctorDesc = "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/world/level/Level;)V";
        MethodNode ctor = findMethod(cn, "<init>", ctorDesc);
        if (ctor == null) {
            System.err.println("PRECOND_FAIL [" + rel + "]: missing <init>" + ctorDesc);
            System.exit(RC_PRECOND_FAIL);
        }
        String helperName = "oalgo$registerGoalsIfServer";
        String helperDesc = "(L" + cn.name + ";Lnet/minecraft/world/level/Level;)V";
        boolean hasHelper = findMethod(cn, helperName, helperDesc) != null;

        MethodInsnNode origCall = null;
        int fixedCalls = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && "registerGoals".equals(mi.name) && "()V".equals(mi.desc)) {
                    if (origCall != null) {
                        System.err.println("PRECOND_FAIL [" + rel + "]: multiple registerGoals() calls in <init>");
                        System.exit(RC_PRECOND_FAIL);
                    }
                    origCall = mi;
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && cn.name.equals(mi.owner)
                    && helperName.equals(mi.name) && helperDesc.equals(mi.desc)) {
                    fixedCalls++;
                }
            }
        }
        if (hasHelper && origCall == null && fixedCalls == 1) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (hasHelper || origCall == null || fixedCalls != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "]: expected 1 registerGoals() in <init>, orig="
                + (origCall != null) + " fixed=" + fixedCalls + " hasHelper=" + hasHelper);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // Insert `aload_2` (Level param) before `invokevirtual registerGoals()` and redirect to static helper
        String targetOwner = origCall.owner;
        ctor.instructions.insertBefore(origCall, new VarInsnNode(Opcodes.ALOAD, 2));
        ctor.instructions.set(origCall, new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName, helperDesc, null, null);
        LabelNode lSkip = new LabelNode();
        InsnList hi = helper.instructions;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, targetOwner, "registerGoals", "()V", false));
        hi.add(lSkip);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 1;
        helper.maxLocals = 2;
        cn.methods.add(helper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    static int patchBookOfShadowsAltarTile(Path inDir, Path outDir, String rel, boolean checkOnly) throws Exception {
        Path inFile = inDir.resolve(rel);
        if (!Files.exists(inFile)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(inFile)).accept(cn, 0);

        String ctorDesc = "(Lnet/minecraft/world/level/block/entity/BlockEntityType;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V";
        String createDesc = "(L" + ALTAR_TILE + ";)L" + PAGE_DRAWING + ";";
        String tickDesc = "(L" + PAGE_DRAWING + ";)V";

        MethodNode ctor = findMethod(cn, "<init>", ctorDesc);
        if (ctor == null) {
            System.err.println("PRECOND_FAIL: missing BookOfShadowsAltarTile.<init>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean hasCreate = findMethod(cn, "oalgo$createDrawing", createDesc) != null;
        boolean hasTick = findMethod(cn, "oalgo$tickDrawing", tickDesc) != null;

        // Locate `new PageDrawing; dup; aload_0; invokespecial PageDrawing.<init>(BookOfShadowsAltarTile)V` in <init>
        TypeInsnNode newDrawing = null;
        MethodInsnNode initDrawing = null;
        int createCalls = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESPECIAL && PAGE_DRAWING.equals(mi.owner)
                    && "<init>".equals(mi.name) && ("(L" + ALTAR_TILE + ";)V").equals(mi.desc)) {
                    AbstractInsnNode p1 = mi.getPrevious(); // aload_0
                    AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null; // dup
                    AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null; // new PageDrawing
                    if (p1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                        && p2 != null && p2.getOpcode() == Opcodes.DUP
                        && p3 instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && PAGE_DRAWING.equals(t.desc)) {
                        newDrawing = t;
                        initDrawing = mi;
                    }
                } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && ALTAR_TILE.equals(mi.owner)
                    && "oalgo$createDrawing".equals(mi.name) && createDesc.equals(mi.desc)) {
                    createCalls++;
                }
            }
        }

        // Locate all `invokevirtual PageDrawing.tick()V` across methods (excluding our helper)
        List<MethodInsnNode> origTicks = new ArrayList<>();
        int fixedTicks = 0;
        for (MethodNode mn : cn.methods) {
            if ("oalgo$tickDrawing".equals(mn.name)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi) {
                    if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && PAGE_DRAWING.equals(mi.owner)
                        && "tick".equals(mi.name) && "()V".equals(mi.desc)) {
                        origTicks.add(mi);
                    } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && ALTAR_TILE.equals(mi.owner)
                        && "oalgo$tickDrawing".equals(mi.name) && tickDesc.equals(mi.desc)) {
                        fixedTicks++;
                    }
                }
            }
        }

        if (hasCreate && hasTick && initDrawing == null && createCalls == 1 && origTicks.isEmpty() && fixedTicks >= 1) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (hasCreate || hasTick || initDrawing == null || createCalls != 0 || origTicks.isEmpty() || fixedTicks != 0) {
            System.err.println("PRECOND_FAIL [" + rel + "]: initDrawing=" + (initDrawing != null)
                + " origTicks=" + origTicks.size() + " hasCreate=" + hasCreate + " hasTick=" + hasTick);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // Replace `new PageDrawing; dup; aload_0; invokespecial PageDrawing.<init>` with `aload_0; invokestatic oalgo$createDrawing`
        AbstractInsnNode dupNode = newDrawing.getNext();
        ctor.instructions.remove(newDrawing);
        ctor.instructions.remove(dupNode);
        ctor.instructions.set(initDrawing, new MethodInsnNode(
            Opcodes.INVOKESTATIC, ALTAR_TILE, "oalgo$createDrawing", createDesc, false));

        // Replace all PageDrawing.tick() calls with oalgo$tickDrawing(PageDrawing)
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && origTicks.contains(mi)) {
                    MethodInsnNode rep = new MethodInsnNode(Opcodes.INVOKESTATIC, ALTAR_TILE, "oalgo$tickDrawing", tickDesc, false);
                    mn.instructions.set(mi, rep);
                    n = rep;
                }
            }
        }

        // Add oalgo$createDrawing(BookOfShadowsAltarTile):
        //   if (!FMLEnvironment.getDist().isClient()) return null;
        //   return new PageDrawing(self);
        MethodNode mCreate = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$createDrawing", createDesc, null, null);
        LabelNode lClient = new LabelNode();
        InsnList ci = mCreate.instructions;
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist", "()Lnet/neoforged/api/distmarker/Dist;", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, lClient));
        ci.add(new InsnNode(Opcodes.ACONST_NULL));
        ci.add(new InsnNode(Opcodes.ARETURN));
        ci.add(lClient);
        ci.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ci.add(new TypeInsnNode(Opcodes.NEW, PAGE_DRAWING));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PAGE_DRAWING, "<init>", "(L" + ALTAR_TILE + ";)V", false));
        ci.add(new InsnNode(Opcodes.ARETURN));
        mCreate.maxStack = 3;
        mCreate.maxLocals = 1;
        cn.methods.add(mCreate);

        // Add oalgo$tickDrawing(PageDrawing d): if (d != null) d.tick();
        MethodNode mTick = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$tickDrawing", tickDesc, null, null);
        LabelNode lNull = new LabelNode();
        InsnList ti = mTick.instructions;
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ti.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ti.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAGE_DRAWING, "tick", "()V", false));
        ti.add(lNull);
        ti.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ti.add(new InsnNode(Opcodes.RETURN));
        mTick.maxStack = 1;
        mTick.maxLocals = 1;
        cn.methods.add(mTick);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }
}
'''


def find_jdk_bin() -> pathlib.Path:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        p = pathlib.Path(java_home) / "bin"
        if (p / "javac.exe").exists() or (p / "javac").exists():
            return p
    for root in [
        pathlib.Path(r"C:\Program Files\Eclipse Adoptium"),
        pathlib.Path(r"C:\Program Files\Java"),
    ]:
        if root.is_dir():
            for d in sorted(root.iterdir(), reverse=True):
                b = d / "bin"
                if (b / "javac.exe").exists():
                    return b
    javac = shutil.which("javac")
    if javac:
        return pathlib.Path(javac).parent
    raise RuntimeError("No JDK found (set JAVA_HOME)")


def find_asm_cp(asm_dir: str | None) -> str:
    dirs: list[pathlib.Path] = []
    if asm_dir:
        dirs.append(pathlib.Path(asm_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    dirs.append(pathlib.Path.home() / ".gradle" / "caches")
    for d in dirs:
        if not d.is_dir():
            continue
        jars = sorted(
            {
                str(p)
                for p in d.rglob("asm*-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            }
        )
        if any("asm-tree-9." in j for j in jars) and any(
            os.path.basename(j).startswith("asm-9.") for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"No OW2 ASM 9.x jars found; pass --asm-dir (searched {dirs[:2]})")


def dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def compute_hexerei_resources(zf: zipfile.ZipFile) -> dict[str, bytes]:
    names = set(zf.namelist())
    if HEXEREI_BOOK_MODEL not in names or "assets/hexerei/models/block/book_of_shadows.json" not in names:
        raise ValueError("Missing expected hexerei book_of_shadows models")
    cur = json.loads(zf.read(HEXEREI_BOOK_MODEL).decode("utf-8"))
    if cur == HEXEREI_BOOK_MODEL_DESIRED:
        return {}
    if cur.get("parent") != "builtin/entity":
        raise ValueError(f"Unexpected parent in {HEXEREI_BOOK_MODEL}: {cur.get('parent')}")
    return {HEXEREI_BOOK_MODEL: dump_json(HEXEREI_BOOK_MODEL_DESIRED)}


def detect_target(jar_path: pathlib.Path) -> tuple[str, tuple[str, ...]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if all(c in names for c in IE_CLASSES):
        return "ie", IE_CLASSES
    if all(c in names for c in EIDOLON_CLASSES):
        return "eidolon", EIDOLON_CLASSES
    if all(c in names for c in HEXEREI_CLASSES):
        return "hexerei", HEXEREI_CLASSES
    raise RuntimeError(f"Unrecognized target JAR: {jar_path}")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            entries = sorted(zin.infolist(), key=lambda i: i.filename)
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for info in entries:
                    if info.is_dir():
                        continue
                    data = replacements.get(info.filename, zin.read(info.filename))
                    zi = zipfile.ZipInfo(info.filename, date_time=ZIP_DT)
                    zi.compress_type = info.compress_type
                    zi.external_attr = 0o644 << 16
                    zout.writestr(zi, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Live MP QA patcher (#1574 FeatureReservoir deadlock, #1575 Eidolon/Hexerei)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jdk = find_jdk_bin()
    javac = str(jdk / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_cp(args.asm_dir)

    overall_pending = 0
    with tempfile.TemporaryDirectory(prefix="mpqa_live_") as td:
        td_path = pathlib.Path(td)
        src = td_path / "MpQaLivePatcher.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        build_dir = td_path / "build"
        build_dir.mkdir()
        subprocess.run([javac, "-cp", asm_cp, "-d", str(build_dir), str(src)], check=True)
        run_cp = f"{build_dir}{os.pathsep}{asm_cp}"

        for raw_p in args.paths:
            jar_path = pathlib.Path(raw_p)
            if not jar_path.is_file():
                print(f"ERROR: missing JAR {jar_path}", file=sys.stderr)
                return 2
            try:
                target, classes = detect_target(jar_path)
            except RuntimeError as ex:
                print(f"PRECOND_FAIL: {ex}", file=sys.stderr)
                return 2

            in_dir = td_path / f"in_{target}_{jar_path.stem}"
            out_dir = td_path / f"out_{target}_{jar_path.stem}"
            in_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(jar_path, "r") as zf:
                for cls in classes:
                    dst = in_dir / cls
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(cls))

            sub_mode = "check" if args.check else "apply"
            res = subprocess.run(
                [java, "-cp", run_cp, "MpQaLivePatcher", sub_mode, target, str(in_dir), str(out_dir)],
                capture_output=True,
                text=True,
            )
            if res.stdout:
                print(res.stdout.rstrip())
            if res.stderr:
                print(res.stderr.rstrip(), file=sys.stderr)
            if res.returncode == 2:
                return 2
            if res.returncode not in (0, 1):
                return res.returncode

            class_pending = 1 if res.returncode == 1 else 0
            res_updates: dict[str, bytes] = {}
            if target == "hexerei":
                try:
                    with zipfile.ZipFile(jar_path, "r") as zf:
                        res_updates = compute_hexerei_resources(zf)
                except Exception as ex:
                    print(f"PRECOND_FAIL [{jar_path.name}]: {ex}", file=sys.stderr)
                    return 2

            print(f"{jar_path.name} ({target}): class_pending={class_pending} res_updates={len(res_updates)}")
            if args.check:
                if class_pending or res_updates:
                    overall_pending += 1
            else:
                replacements = dict(res_updates)
                for cls in classes:
                    p = out_dir / cls
                    if p.exists():
                        replacements[cls] = p.read_bytes()
                if replacements:
                    rewrite_jar_deterministic(jar_path, replacements)
                    print(f"APPLIED {jar_path.name} ({target}): {len(replacements)} updated | sha256={sha256_file(jar_path)}")
                else:
                    print(f"NOOP {jar_path.name} ({target}): already patched | sha256={sha256_file(jar_path)}")

    if args.check and overall_pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
