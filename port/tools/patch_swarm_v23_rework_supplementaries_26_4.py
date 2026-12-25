#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Supplementaries-Suite-26.4.jar (Slice 4 rework).

Preserves ALL prior patches including PR #637 (12 Notice Board / Pulley empty_slot GUI sprites),
OalgoAntiqueInkSerializer, OalgoClientLoginHelper, and ZIP_STORED nested JiJ JARs.

Fixes:
  1. net/mehvahdjukaar/supplementaries/client/screens/widgets/MultiLineEditBoxWidget#bookKeyPressed:
     - MC 26.4 SDL3 keycode fix! Remaps all 10 dead GLFW switch cases in-place and re-sorts
       the LookupSwitch ascending:
         257->40 (RETURN), 259->42 (BACKSPACE), 261->76 (DELETE), 262->79 (RIGHT), 263->80 (LEFT),
         264->81 (DOWN), 265->82 (UP), 268->74 (HOME), 269->77 (END), 335->88 (KP_ENTER).
       Restores full keyboard editing in Present / Notice Board / multi-line edit boxes.
  2. net/mehvahdjukaar/supplementaries/common/misc/effects/FlammableEffect#applyEffectTick:
     - Replaces BlockPos.betweenClosedStream(...).map(BlockPos::immutable).distinct().collect(...)
       with a zero-stream triple loop building ArrayList<BlockPos> directly, plus cached
       Direction[] array (eliminates Stream + LinkedHashSet + Direction.values() per entity tick).
  3. net/mehvahdjukaar/moonlight/api/util/math/MthUtils#collideWithSweptAABB:
     - Replaces BlockPos.betweenClosedStream(encompassing).map(BlockPos::immutable).collect(toSet())
       with a zero-alloc triple loop using a single BlockPos.MutableBlockPos (saves hitPos.immutable()
       only when a closer collision is actually found).
  4. com/ordana/spelunkery/mixins/ItemFrameMixin#tick:
     - Checks item.is(ITEM_MAGNET) BEFORE reading DataComponents ACTIVE (skips normal item frames
       immediately), restricts magnet pull to server-side (!level.isClientSide()), and replaces
       AABB(pos.add(), pos.add()) + forEach lambda + new Vec3 + normalize().scale() with primitive
       AABB coords and a zero-alloc indexed loop with safe sqrt guard.
  5. com/ordana/spelunkery/items/MagnetItem#inventoryTick:
     - Replaces AABB(pos.add(), pos.add()) + forEach lambda + new Vec3 + normalize().scale() with
       primitive AABB coords and a zero-alloc indexed loop with safe sqrt guard.
  6. Cached Direction[] static fields (removes repeated Direction.values() array clones in hot ticks/renders):
     - net/mehvahdjukaar/supplementaries/common/block/tiles/BubbleBlockTile#tick
     - net/mehvahdjukaar/supplementaries/common/block/blocks/AbstractRopeBlock#tick
     - net/mehvahdjukaar/supplementaries/client/renderers/tiles/BookPileBlockTileRenderer#lambda$submitGlint$0

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no automatic frame recomputation),
explicit Opcodes.F_NEW frames, CheckClassAdapter, BasicVerifier, and real JVM -Xverify:all.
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

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Supplementaries-Suite-26.4.jar")
TARGET_CLASSES = (
    "net/mehvahdjukaar/supplementaries/client/screens/widgets/MultiLineEditBoxWidget.class",
    "net/mehvahdjukaar/supplementaries/common/misc/effects/FlammableEffect.class",
    "net/mehvahdjukaar/moonlight/api/util/math/MthUtils.class",
    "com/ordana/spelunkery/mixins/ItemFrameMixin.class",
    "com/ordana/spelunkery/items/MagnetItem.class",
    "net/mehvahdjukaar/supplementaries/common/block/tiles/BubbleBlockTile.class",
    "net/mehvahdjukaar/supplementaries/common/block/blocks/AbstractRopeBlock.class",
    "net/mehvahdjukaar/supplementaries/client/renderers/tiles/BookPileBlockTileRenderer.class",
)

PR637_SRC_PREFIX = "assets/supplementaries/textures/item/gui_slots/empty_slot_"
PR637_DST_PREFIX = "assets/supplementaries/textures/gui/sprites/item/gui_slots/empty_slot_"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchSuppRework {
    private static final String MLE = "net/mehvahdjukaar/supplementaries/client/screens/widgets/MultiLineEditBoxWidget";
    private static final String FLAM = "net/mehvahdjukaar/supplementaries/common/misc/effects/FlammableEffect";
    private static final String MTH = "net/mehvahdjukaar/moonlight/api/util/math/MthUtils";
    private static final String IFM = "com/ordana/spelunkery/mixins/ItemFrameMixin";
    private static final String MAG = "com/ordana/spelunkery/items/MagnetItem";
    private static final String BUB = "net/mehvahdjukaar/supplementaries/common/block/tiles/BubbleBlockTile";
    private static final String ROPE = "net/mehvahdjukaar/supplementaries/common/block/blocks/AbstractRopeBlock";
    private static final String BOOK = "net/mehvahdjukaar/supplementaries/client/renderers/tiles/BookPileBlockTileRenderer";

    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String MUT_POS = "net/minecraft/core/BlockPos$MutableBlockPos";
    private static final String AABB = "net/minecraft/world/phys/AABB";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String ITEM_ENTITY = "net/minecraft/world/entity/item/ItemEntity";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    private static final String FIRE_BLOCK = "net/minecraft/world/level/block/FireBlock";
    private static final String BASE_FIRE = "net/minecraft/world/level/block/BaseFireBlock";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK_HIT = "net/minecraft/world/phys/BlockHitResult";
    private static final String COLL_RES = "net/mehvahdjukaar/moonlight/api/util/math/MthUtils$CollisionResult";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        boolean[] st = new boolean[8];
        st[0] = run(mode, inDir, outDir, MLE, PatchSuppRework::isMlePatched, PatchSuppRework::patchMle);
        st[1] = run(mode, inDir, outDir, FLAM, PatchSuppRework::isFlamPatched, PatchSuppRework::patchFlam);
        st[2] = run(mode, inDir, outDir, MTH, PatchSuppRework::isMthPatched, PatchSuppRework::patchMth);
        st[3] = run(mode, inDir, outDir, IFM, PatchSuppRework::isIfmPatched, PatchSuppRework::patchIfm);
        st[4] = run(mode, inDir, outDir, MAG, PatchSuppRework::isMagPatched, PatchSuppRework::patchMag);
        st[5] = run(mode, inDir, outDir, BUB, c -> hasField(c, "oalgo$DIRS"), c -> cacheDirs(c, "tick"));
        st[6] = run(mode, inDir, outDir, ROPE, c -> hasField(c, "oalgo$DIRS"), c -> cacheDirs(c, "tick"));
        st[7] = run(mode, inDir, outDir, BOOK, c -> hasField(c, "oalgo$DIRS"), c -> cacheDirs(c, "lambda$submitGlint$0"));

        if ("check".equals(mode)) {
            int pending = 0;
            for (boolean b : st) if (!b) pending++;
            System.out.println(pending == 0 ? "PATCHED (pending=0, already=8)" : "UNPATCHED (pending=" + pending + ", already=" + (8 - pending) + ")");
            System.exit(pending == 0 ? 0 : 1);
        }
        int changed = 0;
        for (boolean b : st) if (b) changed++;
        System.out.println(changed == 0 ? "ALREADY_PATCHED" : "PATCHED changed=" + changed);
    }

    @FunctionalInterface interface Checker { boolean test(ClassNode cn); }
    @FunctionalInterface interface Patcher { void apply(ClassNode cn); }

    private static boolean run(String mode, Path inDir, Path outDir, String name, Checker ch, Patcher pa) throws Exception {
        Path p = inDir.resolve(name + ".class");
        if (!Files.exists(p)) throw new IllegalStateException("Missing class: " + p);
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean already = ch.test(cn);
        if ("check".equals(mode)) return already;
        if (already) return false;
        pa.apply(cn);
        if (!ch.test(cn)) throw new IllegalStateException("Post-patch check failed: " + name);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode verify = new ClassNode();
        new ClassReader(bytes).accept(verify, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : verify.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(verify.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + verify.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        Path dst = outDir.resolve(name + ".class");
        Files.createDirectories(dst.getParent());
        Files.write(dst, bytes);
        return true;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (fn.name.equals(name)) return true;
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        return null;
    }

    private static MethodNode findMethodByName(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name)) return mn;
        return null;
    }

    private static void addDirsField(ClassNode cn) {
        if (!hasField(cn, "oalgo$DIRS")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$DIRS", DIR_ARR, null, null));
            MethodNode cl = findMethod(cn, "<clinit>", "()V");
            InsnList init = new InsnList();
            init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$DIRS", DIR_ARR));
            if (cl == null) {
                cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                cl.instructions.add(init);
                cl.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(cl);
            } else {
                cl.instructions.insert(init);
            }
        }
    }

    private static void cacheDirs(ClassNode cn, String methodName) {
        addDirsField(cn);
        MethodNode mn = findMethodByName(cn, methodName);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + methodName);
        int hits = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && mi.owner.equals(DIR) && mi.name.equals("values")) {
                mn.instructions.set(in, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$DIRS", DIR_ARR));
                hits++;
            }
        }
        if (hits == 0) throw new IllegalStateException("No Direction.values() in " + cn.name + "." + methodName);
    }

    // --- 1. MultiLineEditBoxWidget SDL3 keys ---
    private static boolean isMlePatched(ClassNode cn) {
        return hasField(cn, "oalgo$SDL3_KEYS");
    }

    private static void patchMle(ClassNode cn) {
        MethodNode mn = findMethod(cn, "bookKeyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        if (mn == null) throw new IllegalStateException("Missing bookKeyPressed");
        Map<Integer, Integer> map = new HashMap<>();
        map.put(257, 40);  // KEY_RETURN
        map.put(259, 42);  // KEY_BACKSPACE
        map.put(261, 76);  // KEY_DELETE
        map.put(262, 79);  // KEY_RIGHT
        map.put(263, 80);  // KEY_LEFT
        map.put(264, 81);  // KEY_DOWN
        map.put(265, 82);  // KEY_UP
        map.put(268, 74);  // KEY_HOME
        map.put(269, 77);  // KEY_END
        map.put(335, 88);  // KEY_KP_ENTER
        int patchedSwitches = 0;
        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in instanceof LookupSwitchInsnNode ls) {
                boolean matches = false;
                for (int k : ls.keys) if (map.containsKey(k)) { matches = true; break; }
                if (!matches) continue;
                TreeMap<Integer, LabelNode> sorted = new TreeMap<>();
                for (int i = 0; i < ls.keys.size(); i++) {
                    int k = ls.keys.get(i);
                    int nk = map.getOrDefault(k, k);
                    sorted.put(nk, ls.labels.get(i));
                }
                ls.keys = new ArrayList<>(sorted.keySet());
                ls.labels = new ArrayList<>(sorted.values());
                patchedSwitches++;
            }
        }
        if (patchedSwitches != 1) throw new IllegalStateException("Expected 1 LookupSwitch in bookKeyPressed, got " + patchedSwitches);
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$SDL3_KEYS", "Z", null, Integer.valueOf(1)));
    }

    // --- 2. FlammableEffect ---
    private static boolean isFlamPatched(ClassNode cn) {
        return hasField(cn, "oalgo$DIRS");
    }

    private static void patchFlam(ClassNode cn) {
        addDirsField(cn);
        MethodNode mn = findMethod(cn, "applyEffectTick", "(L" + SERVER_LEVEL + ";L" + LIVING + ";I)Z");
        if (mn == null) throw new IllegalStateException("Missing FlammableEffect.applyEffectTick");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // Locals: 0=this, 1=level, 2=entity, 3=amp, 4=ticks, 5=fireBlock, 6=positions(ArrayList),
        //         7=box, 8=minX, 9=minY, 10=minZ, 11=maxX, 12=maxY, 13=maxZ, 14=x, 15=y, 16=z
        // Loop 2: 7=iterator, 8=pos, 9=dirs, 10=len, 11=idx, 12=dir, 13=state
        LabelNode lAfterFire = new LabelNode();
        LabelNode lReturnTrue = new LabelNode();
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
        LabelNode lPosLoop = new LabelNode(), lPosCheckRain = new LabelNode();
        LabelNode lDirLoop = new LabelNode(), lDirNext = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getRemainingFireTicks", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGT, lAfterFire));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lAfterFire);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        LabelNode lSkipSet = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 160));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lSkipSet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "setRemainingFireTicks", "(I)V", false));

        mn.instructions.add(lSkipSet);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
        mn.instructions.add(new InsnNode(Opcodes.F2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.5d)));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new InsnNode(Opcodes.I2D));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.2d)));
        mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new InsnNode(Opcodes.DCMPL));
        LabelNode lDoFire = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFLE, lDoFire));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lDoFire);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "FIRE", "Lnet/minecraft/world/level/block/Block;"));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, FIRE_BLOCK));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "blockPosition", "()L" + BLOCK_POS + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "canSpreadFireAround", "(L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lReturnTrue));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "getBoundingBox", "()L" + AABB + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

        addFloor(mn, 7, "minX", 8);
        addFloor(mn, 7, "minY", 9);
        addFloor(mn, 7, "minZ", 10);
        addFloor(mn, 7, "maxX", 11);
        addFloor(mn, 7, "maxY", 12);
        addFloor(mn, 7, "maxZ", 13);

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 14));
        mn.instructions.add(lX);
        Object[] loopLocs = new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER, FIRE_BLOCK, "java/util/ArrayList", AABB,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(loopLocs, 15), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 15));
        mn.instructions.add(lY);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 16, Arrays.copyOf(loopLocs, 16), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 16));
        mn.instructions.add(lZ);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 17, loopLocs, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 16));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, BLOCK_POS));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 16));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_POS, "<init>", "(III)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new IincInsnNode(16, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lZ));

        mn.instructions.add(lZEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 16, Arrays.copyOf(loopLocs, 16), 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(15, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lY));

        mn.instructions.add(lYEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(loopLocs, 15), 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(14, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lX));

        mn.instructions.add(lXEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER, FIRE_BLOCK, "java/util/ArrayList"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "shuffle", "(Ljava/util/List;)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "iterator", "()Ljava/util/Iterator;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

        mn.instructions.add(lPosLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER, FIRE_BLOCK, "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lReturnTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_POS));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isRaining", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPosCheckRain));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FIRE_BLOCK, "isNearRain", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lPosLoop));

        mn.instructions.add(lPosCheckRain);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER, FIRE_BLOCK, "java/util/ArrayList", "java/util/Iterator", BLOCK_POS}, 0, new Object[]{}));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, FLAM, "oalgo$DIRS", DIR_ARR));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));

        mn.instructions.add(lDirLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER, FIRE_BLOCK, "java/util/ArrayList", "java/util/Iterator", BLOCK_POS, DIR_ARR, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReturnTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 12));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 12));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BASE_FIRE, "canBePlacedAt", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIR + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDirNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BASE_FIRE, "getState", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 13));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 13));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "setBlock", "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lDirNext);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER, FIRE_BLOCK, "java/util/ArrayList", "java/util/Iterator", BLOCK_POS, DIR_ARR, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(11, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lDirLoop));

        mn.instructions.add(lReturnTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{FLAM, SERVER_LEVEL, LIVING, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static LabelNode nextLbl() { return new LabelNode(); }

    private static void addFloor(MethodNode mn, int boxVar, String field, int dstVar) {
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, boxVar));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, AABB, field, "D"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, dstVar));
    }

    // --- 3. MthUtils.collideWithSweptAABB ---
    private static boolean isMthPatched(ClassNode cn) {
        return hasField(cn, "oalgo$SWEPT_NO_STREAM");
    }

    private static void patchMth(ClassNode cn) {
        MethodNode mn = findMethod(cn, "collideWithSweptAABB", "(L" + VEC3 + ";L" + AABB + ";L" + VEC3 + ";L" + LEVEL + ";)L" + BLOCK_HIT + ";");
        if (mn == null) throw new IllegalStateException("Missing MthUtils.collideWithSweptAABB");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // args: 0=myPos, 1=myBox, 2=movement, 3=level
        // locals: 4=encompassing, 5=earliest, 6=hitPos, 7=pos(MutableBlockPos),
        //         8=minX,9=minY,10=minZ,11=maxX,12=maxY,13=maxZ, 14=x,15=y,16=z,
        //         17=state, 18=aabbIter, 19=box, 20=result, 21=collidedPos
        LabelNode lX = new LabelNode(), lY = new LabelNode(), lZ = new LabelNode();
        LabelNode lZEnd = new LabelNode(), lYEnd = new LabelNode(), lXEnd = new LabelNode();
        LabelNode lAabb = new LabelNode(), lAabbNext = new LabelNode();
        LabelNode lStoreHit = new LabelNode(), lCheckMiss = new LabelNode();
        LabelNode lEqTime = new LabelNode(), lLtTime = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "expandTowards", "(L" + VEC3 + ";)L" + AABB + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, MUT_POS));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MUT_POS, "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

        addFloor(mn, 4, "minX", 8);
        addFloor(mn, 4, "minY", 9);
        addFloor(mn, 4, "minZ", 10);
        addFloor(mn, 4, "maxX", 11);
        addFloor(mn, 4, "maxY", 12);
        addFloor(mn, 4, "maxZ", 13);

        Object[] fBase = new Object[]{VEC3, AABB, VEC3, LEVEL, AABB, COLL_RES, BLOCK_POS, MUT_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 14));
        mn.instructions.add(lX);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(fBase, 15), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 15));
        mn.instructions.add(lY);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 16, Arrays.copyOf(fBase, 16), 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 12));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 16));
        mn.instructions.add(lZ);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 17, fBase, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 16));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 13));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 14));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 15));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 16));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "set", "(III)L" + MUT_POS + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockState", "(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 17));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 17));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "isAir", "()Z", false));
        LabelNode lIncZ = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lIncZ));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 17));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getCollisionShape", "(Lnet/minecraft/world/level/BlockGetter;L" + BLOCK_POS + ";)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "toAabbs", "()Ljava/util/List;", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 18));

        Object[] fAabb = new Object[]{VEC3, AABB, VEC3, LEVEL, AABB, COLL_RES, BLOCK_POS, MUT_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE, "java/util/Iterator"};
        mn.instructions.add(lAabb);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 19, fAabb, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 18));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lIncZ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 18));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, AABB));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, AABB, "move", "(L" + BLOCK_POS + ";)L" + AABB + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 19));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 19));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTH, "sweptAABB", "(L" + AABB + ";L" + AABB + ";L" + VEC3 + ";)L" + COLL_RES + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 20));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 20));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lAabb));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 20));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new InsnNode(Opcodes.DCMPG));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFLT, lAabb));

        // if (earliest == null) -> store
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lStoreHit));
        // else if (result.entryTime == earliest.entryTime)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 20));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new InsnNode(Opcodes.DCMPL));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEqTime));
        // else if (result.entryTime < earliest.entryTime) -> store
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 20));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new InsnNode(Opcodes.DCMPG));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFLT, lStoreHit));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAabb));

        mn.instructions.add(lEqTime);
        Object[] fRes = new Object[]{VEC3, AABB, VEC3, LEVEL, AABB, COLL_RES, BLOCK_POS, MUT_POS,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, BLOCK_STATE, "java/util/Iterator", AABB, COLL_RES};
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 21, fRes, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 20));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 21));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 21));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "distToCenterSqr", "(Lnet/minecraft/core/Position;)D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 21));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "distToCenterSqr", "(Lnet/minecraft/core/Position;)D", false));
        mn.instructions.add(new InsnNode(Opcodes.DCMPG));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGE, lAabb));

        mn.instructions.add(lStoreHit);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 21, fRes, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 20));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MUT_POS, "immutable", "()L" + BLOCK_POS + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAabb));

        mn.instructions.add(lIncZ);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 17, fBase, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(16, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lZ));

        mn.instructions.add(lZEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 16, Arrays.copyOf(fBase, 16), 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(15, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lY));

        mn.instructions.add(lYEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 15, Arrays.copyOf(fBase, 15), 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(14, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lX));

        mn.instructions.add(lXEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{VEC3, AABB, VEC3, LEVEL, AABB, COLL_RES, BLOCK_POS}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCheckMiss));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_1));
        mn.instructions.add(new InsnNode(Opcodes.DCMPG));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGE, lCheckMiss));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "entryTime", "D"));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(1.0E-5f)));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 10));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, BLOCK_HIT));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, COLL_RES, "direction", "L" + DIR + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getOpposite", "()L" + DIR + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BLOCK_HIT, "<init>", "(L" + VEC3 + ";L" + DIR + ";L" + BLOCK_POS + ";Z)V", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lCheckMiss);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{VEC3, AABB, VEC3, LEVEL, AABB, COLL_RES, BLOCK_POS}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, "UP", "L" + DIR + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_POS, "containing", "(Lnet/minecraft/core/Position;)L" + BLOCK_POS + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_HIT, "miss", "(L" + VEC3 + ";L" + DIR + ";L" + BLOCK_POS + ";)L" + BLOCK_HIT + ";", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$SWEPT_NO_STREAM", "Z", null, Integer.valueOf(1)));
    }

    // --- 4. ItemFrameMixin ---
    private static boolean isIfmPatched(ClassNode cn) {
        return hasField(cn, "oalgo$MAGNET_FAST");
    }

    private static void patchIfm(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing ItemFrameMixin.tick");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lSuper = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode();
        // if (!this.level().isClientSide())
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IFM, "level", "()L" + LEVEL + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSuper));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IFM, "getItem", "()L" + ITEM_STACK + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // Check is(ITEM_MAGNET) FIRST before getOrDefault(ACTIVE)!
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/ordana/spelunkery/reg/ModItems", "ITEM_MAGNET", "Ljava/util/function/Supplier;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/ordana/spelunkery/reg/ModComponents", "ACTIVE", "Ljava/util/function/Supplier;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/component/DataComponentType"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getOrDefault", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));

        emitMagnetPullLoop(mn, IFM, 0, 1, false, lSuper, lLoop, lNext);

        mn.instructions.add(lSuper);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{IFM}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/decoration/HangingEntity", "tick", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$MAGNET_FAST", "Z", null, Integer.valueOf(1)));
    }

    // --- 5. MagnetItem ---
    private static boolean isMagPatched(ClassNode cn) {
        return hasField(cn, "oalgo$MAGNET_FAST");
    }

    private static void patchMag(ClassNode cn) {
        MethodNode mn = findMethod(cn, "inventoryTick", "(L" + ITEM_STACK + ";L" + SERVER_LEVEL + ";L" + ENTITY + ";Lnet/minecraft/world/entity/EquipmentSlot;)V");
        if (mn == null) throw new IllegalStateException("Missing MagnetItem.inventoryTick");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lEnd = new LabelNode(), lLoop = new LabelNode(), lNext = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "isSpectator", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/ordana/spelunkery/reg/ModComponents", "ACTIVE", "Ljava/util/function/Supplier;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/component/DataComponentType"));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getOrDefault", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        emitMagnetPullLoop(mn, MAG, 3, 2, true, lEnd, lLoop, lNext);

        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{MAG, ITEM_STACK, SERVER_LEVEL, ENTITY, "net/minecraft/world/entity/EquipmentSlot"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "oalgo$MAGNET_FAST", "Z", null, Integer.valueOf(1)));
    }

    private static void emitMagnetPullLoop(MethodNode mn, String owner, int anchorVar, int levelVar, boolean isServerMethod,
                                           LabelNode lDone, LabelNode lLoop, LabelNode lNext) {
        // Uses locals starting at 5 (safe for both ItemFrameMixin(1 arg) and MagnetItem(5 args))
        int rVar = 5, axVar = 6, ayVar = 8, azVar = 10, listVar = 12, iVar = 13, nVar = 14, itemVar = 15;
        int dxVar = 16, dyVar = 18, dzVar = 20, dsqVar = 22, distVar = 24, mulVar = 26;
        String anchorCls = isServerMethod ? ENTITY : IFM;
        String lvlCls = isServerMethod ? SERVER_LEVEL : LEVEL;

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/ordana/spelunkery/configs/CommonConfigs", "MAGNET_RANGE", "Ljava/util/function/Supplier;"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, rVar));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, anchorVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, anchorCls, "getX", "()D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, axVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, anchorVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, anchorCls, "getY", "()D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, ayVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, anchorVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, anchorCls, "getZ", "()D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, azVar));

        // new AABB(ax-r, ay-r, az-r, ax+r, ay+r, az+r)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, levelVar));
        mn.instructions.add(new LdcInsnNode(Type.getObjectType(ITEM_ENTITY)));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, AABB));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, axVar)); mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, rVar)); mn.instructions.add(new InsnNode(Opcodes.I2D)); mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, ayVar)); mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, rVar)); mn.instructions.add(new InsnNode(Opcodes.I2D)); mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, azVar)); mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, rVar)); mn.instructions.add(new InsnNode(Opcodes.I2D)); mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, axVar)); mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, rVar)); mn.instructions.add(new InsnNode(Opcodes.I2D)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, ayVar)); mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, rVar)); mn.instructions.add(new InsnNode(Opcodes.I2D)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, azVar)); mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, rVar)); mn.instructions.add(new InsnNode(Opcodes.I2D)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, AABB, "<init>", "(DDDDDD)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lvlCls, "getEntitiesOfClass", "(Ljava/lang/Class;L" + AABB + ";)Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, listVar));

        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, iVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, listVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, nVar));

        Object[] fLoop = isServerMethod
            ? new Object[]{MAG, ITEM_STACK, SERVER_LEVEL, ENTITY, "net/minecraft/world/entity/EquipmentSlot", Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}
            : new Object[]{IFM, LEVEL, ITEM_STACK, Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};

        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, iVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, nVar));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, listVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, iVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_ENTITY));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, itemVar));

        // Filter: isAlive() && (isServerMethod || tickCount > 1) && (getOwner() == null || !hasPickUpDelay()) && !getItem().isEmpty()
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "isAlive", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        if (!isServerMethod) {
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
            mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, ITEM_ENTITY, "tickCount", "I"));
            mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
            mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNext));
        }
        LabelNode lOwnerOk = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "getOwner", "()L" + ENTITY + ";", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lOwnerOk));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "hasPickUpDelay", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));

        Object[] fItem = Arrays.copyOf(fLoop, fLoop.length + 1);
        fItem[fLoop.length] = ITEM_ENTITY;
        mn.instructions.add(lOwnerOk);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fItem.length, fItem, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "getItem", "()L" + ITEM_STACK + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));

        // dx = ax - item.getX(); dy = ay - item.getY(); dz = az - item.getZ();
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, axVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "getX", "()D", false));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, dxVar));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, ayVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "getY", "()D", false));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, dyVar));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, azVar));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "getZ", "()D", false));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, dzVar));

        // dsq = dx*dx + dy*dy + dz*dz
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dxVar)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dxVar)); mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dyVar)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dyVar)); mn.instructions.add(new InsnNode(Opcodes.DMUL)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dzVar)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dzVar)); mn.instructions.add(new InsnNode(Opcodes.DMUL)); mn.instructions.add(new InsnNode(Opcodes.DADD));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, dsqVar));

        // if (dsq < 64.0 && dsq > 1.0e-10)
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dsqVar));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(64.0d)));
        mn.instructions.add(new InsnNode(Opcodes.DCMPL));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFGE, lNext));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dsqVar));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(1.0e-10d)));
        mn.instructions.add(new InsnNode(Opcodes.DCMPG));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFLE, lNext));

        // dist = Math.sqrt(dsq); s = 1.0 - dist / 8.0; mul = (s*s*0.1)/dist;
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dsqVar));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, distVar));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_1));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, distVar));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(8.0d)));
        mn.instructions.add(new InsnNode(Opcodes.DDIV));
        mn.instructions.add(new InsnNode(Opcodes.DSUB));
        mn.instructions.add(new InsnNode(Opcodes.DUP2));
        mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new LdcInsnNode(Double.valueOf(0.1d)));
        mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, distVar));
        mn.instructions.add(new InsnNode(Opcodes.DDIV));
        mn.instructions.add(new VarInsnNode(Opcodes.DSTORE, mulVar));

        // item.addDeltaMovement(dx*mul, dy*mul, dz*mul) -> use setDeltaMovement(m.x + dx*mul, m.y + dy*mul, m.z + dz*mul) via push(dx*mul, dy*mul, dz*mul)
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, itemVar));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dxVar)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, mulVar)); mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dyVar)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, mulVar)); mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, dzVar)); mn.instructions.add(new VarInsnNode(Opcodes.DLOAD, mulVar)); mn.instructions.add(new InsnNode(Opcodes.DMUL));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_ENTITY, "push", "(DDD)V", false));

        mn.instructions.add(lNext);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, fLoop.length, fLoop, 0, new Object[]{}));
        mn.instructions.add(new IincInsnNode(iVar, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
    }
}
"""


def _compile_helper(work: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = work / "PatchSuppRework.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = work / "classes"
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run([javac, "-cp", asm_cp, "-d", str(out), str(src)], check=True)
    return out


def _run_helper(work: Path, asm_cp: str, helper_dir: Path, mode: str, jar: Path) -> tuple[int, str, dict[str, bytes]]:
    _, java = find_java_tools()
    in_dir = work / f"in_{mode}"
    out_dir = work / f"out_{mode}"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)
    with zipfile.ZipFile(jar, "r") as zf:
        for rel in TARGET_CLASSES:
            dst = in_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(rel))
    cp = os.pathsep.join([str(helper_dir), asm_cp])
    proc = subprocess.run([java, "-cp", cp, "PatchSuppRework", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
    reps: dict[str, bytes] = {}
    if mode == "apply" and proc.returncode == 0:
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                reps[rel] = p.read_bytes()
    return proc.returncode, (proc.stdout + proc.stderr).strip(), reps


def _check_pr637(jar: Path) -> int:
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        src = [n for n in names if n.startswith(PR637_SRC_PREFIX) and n.endswith(".png")]
        missing = [s for s in src if s.replace("/item/gui_slots/", "/gui/sprites/item/gui_slots/") not in names]
        if missing:
            raise RuntimeError(f"PR637_REGRESSION missing={missing}")
        dst = [n for n in names if n.startswith(PR637_DST_PREFIX) and n.endswith(".png")]
        return len(dst)


def _rewrite_jar(jar: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar.with_name(jar.name + ".rework.tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, data)
        verify_zip_integrity(tmp)
        _check_pr637(tmp)
        atomic_replace(tmp, jar)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def _check_jij(jar: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar, "r") as zf:
        for zi in zf.infolist():
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED:
                bad += 1
    return bad


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jvm_verify(jar: Path, extra_cp: str | None) -> bool:
    if not extra_cp:
        return True
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="supp_jvmv_") as td:
        src = Path(td) / "V.java"
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        arr = ",".join(f'"{c}"' for c in cls_names)
        src.write_text(f'public class V {{ public static void main(String[] a) throws Exception {{ String[] cs={{{arr}}}; for(String c:cs){{ Class<?> k = Class.forName(c, false, V.class.getClassLoader()); k.getDeclaredMethods(); }} System.out.println("JVM_VERIFY_OK=" + cs.length); }} }}', encoding="utf-8")
        subprocess.run([javac, "-d", td, str(src)], check=True)
        cp = os.pathsep.join([td, str(jar), extra_cp])
        r = subprocess.run([java, "-Xverify:all", "-cp", cp, "V"], capture_output=True, text=True)
        if r.returncode != 0:
            print("JVM_VERIFY_FAIL:", r.stdout, r.stderr)
            return False
        print(r.stdout.strip())
        return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--verify-cp", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.jar)
    if not jar.is_file():
        print(f"MISSING_JAR: {jar}", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="supp_rework_") as td:
        work = Path(td)
        helper_dir = _compile_helper(work, asm_cp)
        if args.self_test:
            c1 = work / "t1.jar"
            c2 = work / "t2.jar"
            shutil.copy2(jar, c1)
            rc1, out1, rep1 = _run_helper(work, asm_cp, helper_dir, "apply", c1)
            if rc1 != 0:
                print("SELF_TEST_FAIL r1:", out1)
                return 2
            if rep1:
                _rewrite_jar(c1, rep1)
            h1 = _sha256(c1)
            rcc, outc, _ = _run_helper(work, asm_cp, helper_dir, "check", c1)
            shutil.copy2(c1, c2)
            rc2, out2, rep2 = _run_helper(work, asm_cp, helper_dir, "apply", c2)
            idem = (rcc == 0 and rc2 == 0 and not rep2)
            det = True
            if rep1:
                c3 = work / "t3.jar"
                shutil.copy2(jar, c3)
                _, _, rep3 = _run_helper(work, asm_cp, helper_dir, "apply", c3)
                _rewrite_jar(c3, rep3)
                det = (_sha256(c3) == h1)
            rc0, out0, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            neg = (rc0 == 1) if rep1 else (rc0 == 0)
            verify_zip_integrity(c1)
            pr637 = _check_pr637(c1)
            bad_jij = _check_jij(c1)
            jvm_ok = _jvm_verify(c1, args.verify_cp)
            print(f"SELF_TEST r1={out1} chk={outc} r2={out2} IDEM={idem} DET={det} NEG={neg} testzip=None bad_jij={bad_jij} pr637={pr637} jvm={jvm_ok}")
            return 0 if (idem and det and neg and bad_jij == 0 and pr637 == 12 and jvm_ok) else 1
        if args.check:
            rc, out, _ = _run_helper(work, asm_cp, helper_dir, "check", jar)
            pr637 = _check_pr637(jar)
            print(f"{out} pr637={pr637}")
            return rc if pr637 == 12 else 1
        if args.apply:
            rc, out, rep = _run_helper(work, asm_cp, helper_dir, "apply", jar)
            print(out)
            if rc != 0:
                return rc
            if rep:
                _rewrite_jar(jar, rep)
            verify_zip_integrity(jar)
            pr637 = _check_pr637(jar)
            bad_jij = _check_jij(jar)
            if bad_jij or pr637 != 12:
                print(f"BAD_JIJ={bad_jij} PR637={pr637}", file=sys.stderr)
                return 2
            print(f"SHA256={_sha256(jar)} SIZE={jar.stat().st_size} pr637={pr637}")
            return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
