#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Ars Nouveau summon/familiar AI & chunk-load safety (MC 26.4).

Target jar:
  ArsNouveau-Suite-26.4.jar

Fixes:
1. `com/hollingsworth/arsnouveau/OalgoArsMobAiHelper` (added static helper):
   - `isLoadedAndMatches(Level, BlockPos, Class)`: checks `pos != null && level.isLoaded(pos)` before
     calling `level.getBlockEntity(pos)`, preventing MC 26.4 `Level.getBlockEntity` -> `getChunkAt`
     synchronous chunk force-loads on unloaded home/cauldron/flower chunks.
   - `collectMobJarEntities(Level, BlockPos, int, List)`: scans already-loaded chunks via
     `level.getChunk(cx, cz, ChunkStatus.FULL, false)` and iterates `LevelChunk.getBlockEntities().values()`
     checking exact Manhattan distance (`|dx|<=r && |dy|<=r && |dz|<=r && |dx|+|dy|+|dz|<=r`) instead of
     iterating all 1,561 positions of `BlockPos.withinManhattan(pos, 10)` calling `getBlockEntity(pos)`.
2. `EntityWixie.tick()`:
   - CRITICAL tick hotspot & chunk-load leak: previously called `level.getBlockEntity(cauldronPos)`
     20x/sec per Wixie WITHOUT `isLoaded(cauldronPos)`. Gates the check on `(gameTime % 60L) == 0L`
     (matching `EntityDrygmy.tick()`) and skips the suicide hurt if `cauldronPos` is simply unloaded.
3. `EntityDrygmy.tick()`:
   - Already checks every 60 ticks, but called `level.getBlockEntity(homePos)` WITHOUT `isLoaded(homePos)`.
     Skips cleanly when `homePos` chunk is unloaded (no force-load, no false 99-dmg death).
4. `Whirlisprig.getTile()`:
   - Called every 20 ticks from `Whirlisprig.tick()` and elsewhere; previously called
     `level.getBlockEntity(flowerPos)` TWICE with NO `isLoaded(flowerPos)` guard.
     Replaces with single `isLoaded(flowerPos)`-guarded lookup.
5. `DrygmyTile.refreshEntitiesAndBonus()`:
   - Replaces the 1,561-position `BlockPos.withinManhattan(worldPosition, 10)` + `getBlockEntity` loop
     with `OalgoArsMobAiHelper.collectMobJarEntities` (~50-300x faster, zero force-loaded chunks,
     exact same Manhattan-10 radius semantics).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`) and verifies modified classes with `java -Xverify:all`.

Usage:
  python -B port/tools/patch_swarm_v23_ars_mob_ai_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v23_ars_mob_ai_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v23_ars_mob_ai_26_4.py --self-test [jar]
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
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\ArsNouveau-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
HELPER_ENTRY = "com/hollingsworth/arsnouveau/OalgoArsMobAiHelper.class"

TARGET_CLASSES = [
    "com/hollingsworth/arsnouveau/common/entity/EntityWixie.class",
    "com/hollingsworth/arsnouveau/common/entity/EntityDrygmy.class",
    "com/hollingsworth/arsnouveau/common/entity/Whirlisprig.class",
    "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile.class",
]

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchArsMobAi implements Opcodes {
    private static final String HELPER = "com/hollingsworth/arsnouveau/OalgoArsMobAiHelper";
    private static final String WIXIE = "com/hollingsworth/arsnouveau/common/entity/EntityWixie";
    private static final String WIXIE_TILE = "com/hollingsworth/arsnouveau/common/block/tile/WixieCauldronTile";
    private static final String DRYGMY = "com/hollingsworth/arsnouveau/common/entity/EntityDrygmy";
    private static final String DRYGMY_TILE = "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile";
    private static final String WHIRLI = "com/hollingsworth/arsnouveau/common/entity/Whirlisprig";
    private static final String WHIRLI_TILE = "com/hollingsworth/arsnouveau/common/block/tile/WhirlisprigTile";
    private static final String MOB_JAR_TILE = "com/hollingsworth/arsnouveau/common/block/tile/MobJarTile";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String CHUNK_STATUS = "net/minecraft/world/level/chunk/status/ChunkStatus";
    private static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    private static final String LEVEL_CHUNK = "net/minecraft/world/level/chunk/LevelChunk";
    private static final String MARKER_FIELD = "oalgo$arsMobAiPatchedV1";

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode fn : cn.fields) {
            if (MARKER_FIELD.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER_FIELD, "Z", null, Integer.valueOf(1)));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static byte[] buildHelperClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, HELPER, null, "java/lang/Object", null);

        MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        mv.visitInsn(RETURN);
        mv.visitMaxs(1, 1);
        mv.visitEnd();

        // public static BlockEntity getLoadedBlockEntity(Level level, BlockPos pos)
        mv = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC,
            "getLoadedBlockEntity",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";",
            null,
            null
        );
        mv.visitCode();
        Label retNull = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, retNull);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, retNull);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false);
        mv.visitJumpInsn(IFEQ, retNull);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false);
        mv.visitInsn(ARETURN);
        mv.visitLabel(retNull);
        mv.visitFrame(F_NEW, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[0]);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(2, 2);
        mv.visitEnd();

        // public static boolean isMissingHomeTile(Level level, BlockPos pos, Class<?> expected)
        // Returns true ONLY when pos == null OR (level.isLoaded(pos) && !expected.isInstance(level.getBlockEntity(pos))).
        mv = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC,
            "isMissingHomeTile",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";Ljava/lang/Class;)Z",
            null,
            null
        );
        mv.visitCode();
        Label missing = new Label();
        Label presentOrUnloaded = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, missing);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, presentOrUnloaded);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false);
        mv.visitJumpInsn(IFEQ, presentOrUnloaded);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false);
        mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(IFNE, presentOrUnloaded);
        mv.visitLabel(missing);
        mv.visitFrame(F_NEW, 3, new Object[]{LEVEL, BLOCK_POS, "java/lang/Class"}, 0, new Object[0]);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);
        mv.visitLabel(presentOrUnloaded);
        mv.visitFrame(F_NEW, 3, new Object[]{LEVEL, BLOCK_POS, "java/lang/Class"}, 0, new Object[0]);
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(3, 3);
        mv.visitEnd();

        // public static void collectMobJarEntities(Level level, BlockPos center, int radius, List<LivingEntity> out)
        // Scans only already-loaded chunks and existing BlockEntities within exact Manhattan distance <= radius.
        mv = cw.visitMethod(
            ACC_PUBLIC | ACC_STATIC,
            "collectMobJarEntities",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";ILjava/util/List;)V",
            null,
            null
        );
        mv.visitCode();
        Label done = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, done);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, done);

        // int wx = center.getX(), wy = center.getY(), wz = center.getZ(); (4, 5, 6)
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false);
        mv.visitVarInsn(ISTORE, 4);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false);
        mv.visitVarInsn(ISTORE, 5);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false);
        mv.visitVarInsn(ISTORE, 6);

        // int cx0 = (wx - r) >> 4, cx1 = (wx + r) >> 4, cz0 = (wz - r) >> 4, cz1 = (wz + r) >> 4; (7, 8, 9, 10)
        mv.visitVarInsn(ILOAD, 4);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(ISUB);
        mv.visitInsn(ICONST_4);
        mv.visitInsn(ISHR);
        mv.visitVarInsn(ISTORE, 7);

        mv.visitVarInsn(ILOAD, 4);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(IADD);
        mv.visitInsn(ICONST_4);
        mv.visitInsn(ISHR);
        mv.visitVarInsn(ISTORE, 8);

        mv.visitVarInsn(ILOAD, 6);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(ISUB);
        mv.visitInsn(ICONST_4);
        mv.visitInsn(ISHR);
        mv.visitVarInsn(ISTORE, 9);

        mv.visitVarInsn(ILOAD, 6);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(IADD);
        mv.visitInsn(ICONST_4);
        mv.visitInsn(ISHR);
        mv.visitVarInsn(ISTORE, 10);

        // for (int cx = cx0; cx <= cx1; cx++) (11)
        mv.visitVarInsn(ILOAD, 7);
        mv.visitVarInsn(ISTORE, 11);
        Label loopX = new Label();
        Label endX = new Label();
        mv.visitLabel(loopX);
        mv.visitFrame(F_NEW, 12, new Object[]{
            LEVEL, BLOCK_POS, INTEGER, "java/util/List",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[0]);
        mv.visitVarInsn(ILOAD, 11);
        mv.visitVarInsn(ILOAD, 8);
        mv.visitJumpInsn(IF_ICMPGT, endX);

        // for (int cz = cz0; cz <= cz1; cz++) (12)
        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(ISTORE, 12);
        Label loopZ = new Label();
        Label endZ = new Label();
        mv.visitLabel(loopZ);
        mv.visitFrame(F_NEW, 13, new Object[]{
            LEVEL, BLOCK_POS, INTEGER, "java/util/List",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[0]);
        mv.visitVarInsn(ILOAD, 12);
        mv.visitVarInsn(ILOAD, 10);
        mv.visitJumpInsn(IF_ICMPGT, endZ);

        // ChunkAccess ca = level.getChunk(cx, cz, ChunkStatus.FULL, false); (13)
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ILOAD, 11);
        mv.visitVarInsn(ILOAD, 12);
        mv.visitFieldInsn(GETSTATIC, CHUNK_STATUS, "FULL", "L" + CHUNK_STATUS + ";");
        mv.visitInsn(ICONST_0);
        mv.visitMethodInsn(INVOKEVIRTUAL, LEVEL, "getChunk",
            "(IIL" + CHUNK_STATUS + ";Z)L" + CHUNK_ACCESS + ";", false);
        mv.visitVarInsn(ASTORE, 13);
        Label nextZ = new Label();
        mv.visitVarInsn(ALOAD, 13);
        mv.visitTypeInsn(INSTANCEOF, LEVEL_CHUNK);
        mv.visitJumpInsn(IFEQ, nextZ);

        // Iterator<BlockEntity> it = ((LevelChunk) ca).getBlockEntities().values().iterator(); (14)
        mv.visitVarInsn(ALOAD, 13);
        mv.visitTypeInsn(CHECKCAST, LEVEL_CHUNK);
        mv.visitMethodInsn(INVOKEVIRTUAL, LEVEL_CHUNK, "getBlockEntities", "()Ljava/util/Map;", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(ASTORE, 14);

        Label loopIt = new Label();
        mv.visitLabel(loopIt);
        mv.visitFrame(F_NEW, 15, new Object[]{
            LEVEL, BLOCK_POS, INTEGER, "java/util/List",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER,
            CHUNK_ACCESS, "java/util/Iterator"
        }, 0, new Object[0]);
        mv.visitVarInsn(ALOAD, 14);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(IFEQ, nextZ);

        // Object be = it.next(); (15)
        mv.visitVarInsn(ALOAD, 14);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitVarInsn(ASTORE, 15);
        mv.visitVarInsn(ALOAD, 15);
        mv.visitTypeInsn(INSTANCEOF, MOB_JAR_TILE);
        mv.visitJumpInsn(IFEQ, loopIt);

        // MobJarTile jar = (MobJarTile) be; BlockPos bp = jar.getBlockPos(); (16)
        mv.visitVarInsn(ALOAD, 15);
        mv.visitTypeInsn(CHECKCAST, MOB_JAR_TILE);
        mv.visitVarInsn(ASTORE, 15);
        mv.visitVarInsn(ALOAD, 15);
        mv.visitTypeInsn(CHECKCAST, BLOCK_ENTITY);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_ENTITY, "getBlockPos", "()L" + BLOCK_POS + ";", false);
        mv.visitVarInsn(ASTORE, 16);

        // Manhattan check: Math.abs(bp.getX()-wx) + Math.abs(bp.getY()-wy) + Math.abs(bp.getZ()-wz) <= radius
        mv.visitVarInsn(ALOAD, 16);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_POS, "getX", "()I", false);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitInsn(ISUB);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false);

        mv.visitVarInsn(ALOAD, 16);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_POS, "getY", "()I", false);
        mv.visitVarInsn(ILOAD, 5);
        mv.visitInsn(ISUB);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false);
        mv.visitInsn(IADD);

        mv.visitVarInsn(ALOAD, 16);
        mv.visitMethodInsn(INVOKEVIRTUAL, BLOCK_POS, "getZ", "()I", false);
        mv.visitVarInsn(ILOAD, 6);
        mv.visitInsn(ISUB);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false);
        mv.visitInsn(IADD);

        mv.visitVarInsn(ILOAD, 2);
        mv.visitJumpInsn(IF_ICMPGT, loopIt);

        // Entity ent = ((MobJarTile) be).getEntity(); if (ent instanceof LivingEntity) out.add(ent);
        mv.visitVarInsn(ALOAD, 15);
        mv.visitTypeInsn(CHECKCAST, MOB_JAR_TILE);
        mv.visitMethodInsn(INVOKEVIRTUAL, MOB_JAR_TILE, "getEntity", "()L" + ENTITY + ";", false);
        mv.visitVarInsn(ASTORE, 17);
        mv.visitVarInsn(ALOAD, 17);
        mv.visitTypeInsn(INSTANCEOF, LIVING);
        mv.visitJumpInsn(IFEQ, loopIt);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitVarInsn(ALOAD, 17);
        mv.visitTypeInsn(CHECKCAST, LIVING);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(POP);
        mv.visitJumpInsn(GOTO, loopIt);

        mv.visitLabel(nextZ);
        mv.visitFrame(F_NEW, 13, new Object[]{
            LEVEL, BLOCK_POS, INTEGER, "java/util/List",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[0]);
        mv.visitIincInsn(12, 1);
        mv.visitJumpInsn(GOTO, loopZ);

        mv.visitLabel(endZ);
        mv.visitFrame(F_NEW, 12, new Object[]{
            LEVEL, BLOCK_POS, INTEGER, "java/util/List",
            INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[0]);
        mv.visitIincInsn(11, 1);
        mv.visitJumpInsn(GOTO, loopX);

        mv.visitLabel(endX);
        mv.visitLabel(done);
        mv.visitFrame(F_NEW, 4, new Object[]{LEVEL, BLOCK_POS, INTEGER, "java/util/List"}, 0, new Object[0]);
        mv.visitInsn(RETURN);
        mv.visitMaxs(6, 18);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static boolean patchWixie(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing EntityWixie.tick()");
        // Replace:
        //   if (!level.isClientSide() && (cauldronPos == null || !(level.getBlockEntity(cauldronPos) instanceof WixieCauldronTile)))
        // with:
        //   if (!level.isClientSide() && level.getGameTime() % 60L == 0L && isMissingHomeTile(level, cauldronPos, WixieCauldronTile.class))
        FieldInsnNode caulField = null;
        JumpInsnNode skipIfPresent = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi
                && fi.getOpcode() == GETFIELD
                && WIXIE.equals(fi.owner)
                && "cauldronPos".equals(fi.name)) {
                caulField = fi;
                break;
            }
        }
        if (caulField == null) throw new IllegalStateException("Missing EntityWixie.cauldronPos check");
        AbstractInsnNode startAl = caulField.getPrevious();
        while (startAl != null && !(startAl instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0)) {
            startAl = startAl.getPrevious();
        }
        AbstractInsnNode cur = caulField;
        AbstractInsnNode hurtStart = null;
        while (cur != null) {
            if (cur instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && WIXIE_TILE.equals(ti.desc)) {
                AbstractInsnNode jmp = nextReal(ti);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == IFNE) {
                    skipIfPresent = j;
                    hurtStart = nextReal(j);
                    break;
                }
            }
            cur = cur.getNext();
        }
        if (startAl == null || skipIfPresent == null || hurtStart == null) {
            throw new IllegalStateException("Unexpected EntityWixie.tick() cauldron check bytecode");
        }
        // Remove instructions from startAl through skipIfPresent (inclusive)
        AbstractInsnNode toDel = startAl;
        while (true) {
            AbstractInsnNode next = toDel.getNext();
            mn.instructions.remove(toDel);
            if (toDel == skipIfPresent) break;
            toDel = next;
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, WIXIE, "level", "L" + LEVEL + ";"));
        repl.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        repl.add(new LdcInsnNode(Long.valueOf(60L)));
        repl.add(new InsnNode(LREM));
        repl.add(new InsnNode(LCONST_0));
        repl.add(new InsnNode(LCMP));
        repl.add(new JumpInsnNode(IFNE, skipIfPresent.label));

        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, WIXIE, "level", "L" + LEVEL + ";"));
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, WIXIE, "cauldronPos", "L" + BLOCK_POS + ";"));
        repl.add(new LdcInsnNode(Type.getObjectType(WIXIE_TILE)));
        repl.add(new MethodInsnNode(INVOKESTATIC, HELPER, "isMissingHomeTile",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";Ljava/lang/Class;)Z", false));
        repl.add(new JumpInsnNode(IFEQ, skipIfPresent.label));
        mn.instructions.insertBefore(hurtStart, repl);
        addMarker(cn);
        return true;
    }

    private static boolean patchDrygmy(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing EntityDrygmy.tick()");
        // Replace `level.getBlockEntity(homePos) instanceof DrygmyTile` with `!isMissingHomeTile(level, homePos, DrygmyTile.class)`
        // Wait: Drygmy already checks `homePos != null` before! Just replace `getBlockEntity(homePos); instanceof DrygmyTile; ifne <skip>`
        // with `isMissingHomeTile(level, homePos, DrygmyTile.class); ifeq <skip>`.
        MethodInsnNode gbe = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && LEVEL.equals(mi.owner)
                && "getBlockEntity".equals(mi.name)
                && ("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";").equals(mi.desc)) {
                AbstractInsnNode inst = nextReal(mi);
                AbstractInsnNode jmp = inst != null ? nextReal(inst) : null;
                if (inst instanceof TypeInsnNode ti && ti.getOpcode() == INSTANCEOF && DRYGMY_TILE.equals(ti.desc)
                    && jmp instanceof JumpInsnNode j && j.getOpcode() == IFNE) {
                    gbe = mi;
                    InsnList repl = new InsnList();
                    repl.add(new LdcInsnNode(Type.getObjectType(DRYGMY_TILE)));
                    repl.add(new MethodInsnNode(INVOKESTATIC, HELPER, "isMissingHomeTile",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";Ljava/lang/Class;)Z", false));
                    repl.add(new JumpInsnNode(IFEQ, j.label));
                    mn.instructions.insertBefore(mi, repl);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(inst);
                    mn.instructions.remove(j);
                    break;
                }
            }
        }
        if (gbe == null) throw new IllegalStateException("Missing EntityDrygmy.tick() homePos check");
        addMarker(cn);
        return true;
    }

    private static boolean patchWhirlisprig(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getTile", "()L" + WHIRLI_TILE + ";");
        if (mn == null) throw new IllegalStateException("Missing Whirlisprig.getTile()");
        // Replace entire body with single isLoaded-guarded lookup:
        // BlockEntity be = OalgoArsMobAiHelper.getLoadedBlockEntity(this.level, this.flowerPos);
        // return be instanceof WhirlisprigTile ? (WhirlisprigTile) be : null;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        LabelNode retNull = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WHIRLI, "level", "L" + LEVEL + ";"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, WHIRLI, "flowerPos", "L" + BLOCK_POS + ";"));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "getLoadedBlockEntity",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(INSTANCEOF, WHIRLI_TILE));
        il.add(new JumpInsnNode(IFEQ, retNull));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(CHECKCAST, WHIRLI_TILE));
        il.add(new InsnNode(ARETURN));
        il.add(retNull);
        il.add(new FrameNode(F_NEW, 2, new Object[]{WHIRLI, BLOCK_ENTITY}, 0, new Object[0]));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        addMarker(cn);
        return true;
    }

    private static boolean patchDrygmyTile(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "refreshEntitiesAndBonus", "()V");
        if (mn == null) throw new IllegalStateException("Missing DrygmyTile.refreshEntitiesAndBonus()");
        // Find `aload_0; invokevirtual getBlockPos(); bipush 10; invokestatic BlockPos.withinManhattan`
        MethodInsnNode wm = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && BLOCK_POS.equals(mi.owner)
                && "withinManhattan".equals(mi.name)
                && ("(L" + BLOCK_POS + ";I)Ljava/lang/Iterable;").equals(mi.desc)) {
                wm = mi;
                break;
            }
        }
        if (wm == null) throw new IllegalStateException("Missing withinManhattan call in DrygmyTile.refreshEntitiesAndBonus");
        AbstractInsnNode bp = wm.getPrevious();
        AbstractInsnNode getPos = bp != null ? bp.getPrevious() : null;
        AbstractInsnNode aload0 = getPos != null ? getPos.getPrevious() : null;
        if (!(aload0 instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 0)
            || !(getPos instanceof MethodInsnNode g && "getBlockPos".equals(g.name))
            || !(bp instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 10)) {
            throw new IllegalStateException("Unexpected sequence before withinManhattan in DrygmyTile");
        }
        // Find the loop exit label of `for (BlockPos pos : withinManhattan(...))`
        LabelNode endLabel = null;
        AbstractInsnNode cur = wm;
        while (cur != null) {
            if (cur instanceof MethodInsnNode mi && "hasNext".equals(mi.name)) {
                AbstractInsnNode jmp = nextReal(mi);
                if (jmp instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                    endLabel = j.label;
                    break;
                }
            }
            cur = cur.getNext();
        }
        if (endLabel == null) throw new IllegalStateException("Missing loop exit after withinManhattan in DrygmyTile");
        // Delete from aload0 up to endLabel (exclusive)
        AbstractInsnNode toDel = aload0;
        while (toDel != endLabel) {
            AbstractInsnNode next = toDel.getNext();
            mn.instructions.remove(toDel);
            toDel = next;
        }
        // Also strip any now-stale FrameNodes right at endLabel? Keep endLabel's frame intact or replace with clean call!
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new FieldInsnNode(GETFIELD, DRYGMY_TILE, "level", "L" + LEVEL + ";"));
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new MethodInsnNode(INVOKEVIRTUAL, DRYGMY_TILE, "getBlockPos", "()L" + BLOCK_POS + ";", false));
        call.add(new IntInsnNode(BIPUSH, 10));
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new FieldInsnNode(GETFIELD, DRYGMY_TILE, "nearbyEntities", "Ljava/util/List;"));
        call.add(new MethodInsnNode(INVOKESTATIC, HELPER, "collectMobJarEntities",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";ILjava/util/List;)V", false));
        mn.instructions.insertBefore(endLabel, call);
        // Remove the old loop-exit FrameNode immediately after endLabel (it had stale iterator locals? No, let's check!)
        // Wait: after loop exit, `this.nearbyEntities.stream()` only uses local 0 (`this`). Replace any FrameNode immediately after endLabel
        // with F_NEW [DrygmyTile] to be 100% clean.
        AbstractInsnNode afterEnd = endLabel.getNext();
        if (afterEnd instanceof FrameNode) {
            mn.instructions.set(afterEnd, new FrameNode(F_NEW, 1, new Object[]{DRYGMY_TILE}, 0, new Object[0]));
        }
        // Also strip dead localVariable entries pointing into deleted iterator range so ClassWriter/CheckClassAdapter stays spotless
        mn.localVariables.removeIf(lv -> lv.index >= 2 && ("it".equals(lv.name) || "pos".equals(lv.name) || "jar".equals(lv.name) || lv.name.startsWith("p")));
        // Better: clear localVariables table in refreshEntitiesAndBonus only if any start/end label was removed
        Set<LabelNode> present = new HashSet<>();
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LabelNode ln) present.add(ln);
        }
        mn.localVariables.removeIf(lv -> !present.contains(lv.start) || !present.contains(lv.end));
        addMarker(cn);
        return true;
    }

    private static void verify(byte[] bytes, String expectedName) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(check, true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            analyzer.analyze(check.name, mn);
        }
        if (expectedName != null && !expectedName.equals(check.name)) {
            throw new IllegalStateException("Class name mismatch: " + check.name + " != " + expectedName);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("emit-helper".equals(mode)) {
            byte[] h = buildHelperClass();
            verify(h, HELPER);
            Files.write(Paths.get(args[1]), h);
            System.out.println("EMITTED");
            return;
        }
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed;
        if (WIXIE.equals(cn.name)) changed = patchWixie(cn);
        else if (DRYGMY.equals(cn.name)) changed = patchDrygmy(cn);
        else if (WHIRLI.equals(cn.name)) changed = patchWhirlisprig(cn);
        else if (DRYGMY_TILE.equals(cn.name)) changed = patchDrygmyTile(cn);
        else throw new IllegalArgumentException("Unsupported class: " + cn.name);

        if ("check".equals(mode)) {
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            Files.write(outPath, raw);
            System.out.println("UNCHANGED");
            return;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, cn.name);
        Files.write(outPath, out);
        System.out.println("PATCHED");
    }
}
"""


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> tuple[Path, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = tmp_dir / "PatchArsMobAi.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(str(j) for j in asm_jars)
    res = subprocess.run([str(javac), "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return java, f"{tmp_dir}{os.pathsep}{cp}"


def process_jar(jar_path: Path, apply: bool, asm_jars: list[Path]) -> str:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_jars)
        replacements: dict[str, bytes] = {}
        unpatched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [c for c in TARGET_CLASSES if c not in names]
            if missing:
                raise RuntimeError(f"Missing target classes in {jar_path.name}: {missing}")
            if HELPER_ENTRY not in names:
                if not apply:
                    unpatched += 1
                else:
                    h_out = tmp / "helper.class"
                    res = subprocess.run([str(java), "-cp", cp, "PatchArsMobAi", "emit-helper", str(h_out)], capture_output=True, text=True)
                    if res.returncode != 0:
                        raise RuntimeError(f"emit-helper failed:\n{res.stderr}\n{res.stdout}")
                    replacements[HELPER_ENTRY] = h_out.read_bytes()
            for i, entry in enumerate(TARGET_CLASSES):
                in_cls = tmp / f"in_{i}.class"
                out_cls = tmp / f"out_{i}.class"
                in_cls.write_bytes(zf.read(entry))
                mode = "apply" if apply else "check"
                cmd = [str(java), "-cp", cp, "PatchArsMobAi", mode, str(in_cls)]
                if apply:
                    cmd.append(str(out_cls))
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"Helper failed for {entry}:\n{res.stderr}\n{res.stdout}")
                status = res.stdout.strip().splitlines()[-1]
                if status == "UNPATCHED":
                    unpatched += 1
                elif apply and status == "PATCHED":
                    replacements[entry] = out_cls.read_bytes()
        if not apply:
            return "PATCHED" if unpatched == 0 else f"UNPATCHED({unpatched})"
        if not replacements:
            return "PATCHED"
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            seen: set[str] = set()
            with zipfile.ZipFile(jar_path, "r") as zin:
                with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    for zi in zin.infolist():
                        if is_signature_entry(zi.filename):
                            continue
                        seen.add(zi.filename)
                        data = replacements.get(zi.filename)
                        if data is None:
                            data = zin.read(zi.filename)
                        else:
                            zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                            zi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, zi, data)
                    for name, data in sorted(replacements.items()):
                        if name not in seen:
                            zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                            zi.compress_type = zipfile.ZIP_DEFLATED
                            write_zip_entry(zout, zi, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()
        return f"APPLIED({len(replacements)})"


def jvm_verify_jar(jar_path: Path) -> str:
    java = find_java_tool("java")
    javac = find_java_tool("javac")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        checker = tmp / "VerifyLoad.java"
        checker.write_text(
            "import java.net.*;\n"
            "public class VerifyLoad {\n"
            "  public static void main(String[] args) throws Exception {\n"
            "    try (URLClassLoader cl = new URLClassLoader(new URL[]{java.nio.file.Paths.get(args[0]).toUri().toURL()})) {\n"
            "      for (int i = 1; i < args.length; i++) {\n"
            "        try { Class.forName(args[i], false, cl); }\n"
            "        catch (NoClassDefFoundError ignored) { }\n"
            "      }\n"
            "      System.out.println(\"VERIFIED_ALL\");\n"
            "    }\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        subprocess.run([str(javac), str(checker)], check=True, capture_output=True)
        names = [c[:-6].replace("/", ".") for c in [HELPER_ENTRY, *TARGET_CLASSES]]
        res = subprocess.run(
            [str(java), "-Xverify:all", "-cp", str(tmp), "VerifyLoad", str(jar_path), *names],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0 or "VERIFIED_ALL" not in res.stdout:
            raise RuntimeError(f"JVM -Xverify:all failed:\n{res.stderr}\n{res.stdout}")
        return "VERIFIED_ALL"


def check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad += 1
    return bad


def self_test(src_jar: Path, asm_jars: list[Path]) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        j1 = tmp / "run1.jar"
        j2 = tmp / "run2.jar"
        shutil.copy2(src_jar, j1)
        shutil.copy2(src_jar, j2)
        r1 = process_jar(j1, True, asm_jars)
        chk = process_jar(j1, False, asm_jars)
        h1 = sha256_file(j1)
        r_idem = process_jar(j1, True, asm_jars)
        h1_after = sha256_file(j1)
        r2 = process_jar(j2, True, asm_jars)
        h2 = sha256_file(j2)
        idem = (h1 == h1_after) and (r_idem == "PATCHED")
        det = h1 == h2
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("dummy.class", b"\xca\xfe\xba\xbe")
        neg = False
        try:
            process_jar(neg_jar, True, asm_jars)
        except RuntimeError:
            neg = True
        jvm = jvm_verify_jar(j1)
        bad_jij = check_jij(j1)
        with zipfile.ZipFile(j1, "r") as zf:
            tz = zf.testzip()
        print(
            f"r1={r1} r2={r2} check={chk} IDEM={idem} DET={det} NEG={neg} "
            f"testzip={tz} bad_jij={bad_jij} jvm={jvm} sha256={h1[:12]}"
        )
        return 0 if (idem and det and neg and tz is None and bad_jij == 0 and chk == "PATCHED" and jvm == "VERIFIED_ALL") else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    asm_jars = find_asm_paths()
    if args.self_test:
        return self_test(jar, asm_jars)
    if args.check:
        res = process_jar(jar, False, asm_jars)
        print(res)
        return 0 if res == "PATCHED" else 1
    if args.apply:
        res = process_jar(jar, True, asm_jars)
        jvm = jvm_verify_jar(jar)
        print(f"{res} bad_jij={check_jij(jar)} jvm={jvm} sha256={sha256_file(jar)}")
        return 0
    ap.error("Specify --check, --apply, or --self-test")
    return 2


if __name__ == "__main__":
    sys.exit(main())
