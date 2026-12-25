#!/usr/bin/env python3
"""Wave 3 Slice 06 deterministic, idempotent OW2 ASM 9.x patcher (MC 26.4).

Targets:
  1. JEI-Suite-26.4.jar (8 classes):
     - com/christofmeg/justenoughbreeding/client/ClientUtils:
       Clear ENTITY_CACHE & CREATION_TIMES when cached LivingEntity belongs to a different Level
       (prevents pinning dead ClientLevel instances forever on world/dim switch, esp. with EMF).
     - com/christofmeg/justenoughbreeding/jei/JEIUtils$3:
       Return true after right-click Y-offset reset instead of false (fixes click bleed-through).
     - jeresources/util/LootTableHelper & jeresources/entry/DungeonEntry:
       Guard getEntryWeight(entry) / totalWeight against totalWeight <= 0 (prevents NaN drop rate).
     - mezz/jei/neoforge/platform/FluidHelper & mezz/jei/neoforge/platform/RenderHelper:
       Compare sprite.contents().name() (not sprite.atlasLocation()!) against
       MissingTextureAtlasSprite.getLocation() using .equals() (not !=).
     - mezz/jei/library/startup/OalgoJeiAsyncStart & mezz/jei/library/startup/JeiStarter:
       Fix quick-relog/world-switch async startup race: only clear ACTIVE_THREAD/ACTIVE_MC if
       current thread owns them, check mc.level != level || starter.oalgo$isStaleGen(gen), and
       only clear oalgo$asyncActive / discard pending GUI events for the active generation.
  2. AlmostReliable-Suite-26.4.jar (1 class):
     - com/almostreliable/unified/compat/viewer/RecipeIndicator:
       Restore empty renderTooltip(...) stub via MC 26.4 GuiGraphicsExtractor.setComponentTooltipForNextFrame.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_v25_s06_26_4.py --check <jar>
  python -B port/tools/patch_swarm_v25_s06_26_4.py --apply <jar>
  python -B port/tools/patch_swarm_v25_s06_26_4.py --self-test <jar>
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

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

JEI_CLASSES = [
    "com/christofmeg/justenoughbreeding/client/ClientUtils.class",
    "com/christofmeg/justenoughbreeding/jei/JEIUtils$3.class",
    "jeresources/util/LootTableHelper.class",
    "jeresources/entry/DungeonEntry.class",
    "mezz/jei/neoforge/platform/FluidHelper.class",
    "mezz/jei/neoforge/platform/RenderHelper.class",
    "mezz/jei/library/startup/OalgoJeiAsyncStart.class",
    "mezz/jei/library/startup/JeiStarter.class",
]

AR_CLASSES = [
    "com/almostreliable/unified/compat/viewer/RecipeIndicator.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class S06Patcher {
    static final String JEB_CLIENT_UTILS = "com/christofmeg/justenoughbreeding/client/ClientUtils";
    static final String JEB_JEI_UTILS_3 = "com/christofmeg/justenoughbreeding/jei/JEIUtils$3";
    static final String JER_LOOT = "jeresources/util/LootTableHelper";
    static final String JER_DUNGEON = "jeresources/entry/DungeonEntry";
    static final String JEI_FLUID = "mezz/jei/neoforge/platform/FluidHelper";
    static final String JEI_RENDER = "mezz/jei/neoforge/platform/RenderHelper";
    static final String JEI_ASYNC = "mezz/jei/library/startup/OalgoJeiAsyncStart";
    static final String JEI_STARTER = "mezz/jei/library/startup/JeiStarter";
    static final String AU_INDICATOR = "com/almostreliable/unified/compat/viewer/RecipeIndicator";

    static final String MC = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String LIVING = "net/minecraft/world/entity/LivingEntity";
    static final String FONT = "net/minecraft/client/gui/Font";
    static final String GUI_G = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    static final String SPRITE_CONTENTS = "net/minecraft/client/renderer/texture/SpriteContents";
    static final String MISSING_SPRITE = "net/minecraft/client/renderer/texture/MissingTextureAtlasSprite";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String NF_GUI_PLUGIN = "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("usage: S06Patcher <check|apply> <inDir> <outDir>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int already = 0;
        int changed = 0;
        List<String> classes = new ArrayList<>();
        try (var stream = Files.walk(inDir)) {
            stream.filter(p -> p.toString().endsWith(".class"))
                  .sorted()
                  .forEach(p -> classes.add(inDir.relativize(p).toString().replace('\\', '/')));
        }
        if (classes.isEmpty()) {
            throw new IllegalStateException("No target classes extracted in " + inDir);
        }

        for (String rel : classes) {
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            boolean did;
            switch (cn.name) {
                case JEB_CLIENT_UTILS -> did = patchJebClientUtils(cn);
                case JEB_JEI_UTILS_3 -> did = patchJebJeiUtils3(cn);
                case JER_LOOT -> did = patchSafeRatio(cn, "lambda$toDrops$5",
                    "(FLnet/minecraft/world/level/storage/loot/entries/LootItem;)Ljeresources/api/drop/LootDrop;");
                case JER_DUNGEON -> did = patchSafeRatio(cn, "lambda$handleTable$4",
                    "(FLnet/minecraft/world/level/storage/loot/entries/LootItem;)Ljeresources/api/drop/LootDrop;");
                case JEI_FLUID -> did = patchJeiFluidHelper(cn);
                case JEI_RENDER -> did = patchJeiRenderHelper(cn);
                case JEI_ASYNC -> did = patchJeiAsyncStart(cn);
                case JEI_STARTER -> did = patchJeiStarter(cn);
                case AU_INDICATOR -> did = patchAuRecipeIndicator(cn);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            }

            if (!did) {
                already++;
                continue;
            }
            changed++;
            if (!checkOnly) {
                verifyNode(cn);
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyBytes(out);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
            }
        }

        System.out.println("MODE=" + args[0] + " ALREADY=" + already + " CHANGED=" + changed);
        if (checkOnly && changed > 0) System.exit(1);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n.getOpcode() < 0)) n = n.getPrevious();
        return n;
    }

    // 1. JustEnoughBreeding ClientUtils: invalidate ENTITY_CACHE/CREATION_TIMES on Level mismatch
    static boolean patchJebClientUtils(ClassNode cn) {
        String helperDesc = "(L" + LIVING + ";L" + LEVEL + ";)L" + LIVING + ";";
        if (hasMethod(cn, "oalgo$checkLevel", helperDesc)) return false;

        MethodNode mn = findMethod(cn, "doRendering",
            "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/nbt/CompoundTag;Z)L" + LIVING + ";");
        if (mn == null) throw new IllegalStateException("ClientUtils.doRendering not found");

        MethodInsnNode mapGet = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && "java/util/Map".equals(mi.owner)
                && "get".equals(mi.name)
                && "(Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode cast = nextReal(mi.getNext());
                AbstractInsnNode store = cast == null ? null : nextReal(cast.getNext());
                if (cast instanceof TypeInsnNode ti && LIVING.equals(ti.desc)
                    && store instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                    mapGet = mi;
                    break;
                }
            }
        }
        if (mapGet == null) throw new IllegalStateException("ClientUtils ENTITY_CACHE.get site not found");
        AbstractInsnNode store5 = nextReal(nextReal(mapGet.getNext()).getNext());

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 5));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEB_CLIENT_UTILS, "oalgo$checkLevel", helperDesc, false));
        call.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.insert(store5, call);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$checkLevel", helperDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode keep = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, keep));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING, "level", "()L" + LEVEL + ";", false));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, keep));
        hil.add(new FieldInsnNode(Opcodes.GETSTATIC, JEB_CLIENT_UTILS, "ENTITY_CACHE", "Ljava/util/Map;"));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        hil.add(new FieldInsnNode(Opcodes.GETSTATIC, JEB_CLIENT_UTILS, "CREATION_TIMES", "Ljava/util/Map;"));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        hil.add(new InsnNode(Opcodes.ACONST_NULL));
        hil.add(new InsnNode(Opcodes.ARETURN));
        hil.add(keep);
        hil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LIVING, LEVEL}, 0, new Object[0]));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);
        return true;
    }

    // 2. JustEnoughBreeding JEIUtils$3: right-click reset returns true (prevent click bleed-through)
    static boolean patchJebJeiUtils3(ClassNode cn) {
        MethodNode mn = findMethod(cn, "handleInput", "(DDLmezz/jei/api/gui/inputs/IJeiUserInput;)Z");
        if (mn == null) throw new IllegalStateException("JEIUtils$3.handleInput not found");

        AbstractInsnNode lastUpdate = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && "com/christofmeg/justenoughbreeding/config/MobOffsetManager".equals(mi.owner)
                && "updateOffset".equals(mi.name)) {
                lastUpdate = mi;
            }
        }
        if (lastUpdate == null) throw new IllegalStateException("JEIUtils$3 updateOffset not found");
        AbstractInsnNode retVal = nextReal(lastUpdate.getNext());
        AbstractInsnNode iret = retVal == null ? null : nextReal(retVal.getNext());
        if (retVal == null || iret == null || iret.getOpcode() != Opcodes.IRETURN) {
            throw new IllegalStateException("JEIUtils$3 trailing IRETURN not found");
        }
        if (retVal.getOpcode() == Opcodes.ICONST_1) return false;
        if (retVal.getOpcode() != Opcodes.ICONST_0) {
            throw new IllegalStateException("JEIUtils$3 unexpected opcode before IRETURN: " + retVal.getOpcode());
        }
        mn.instructions.set(retVal, new InsnNode(Opcodes.ICONST_1));
        return true;
    }

    // 3 & 4. JER LootTableHelper & DungeonEntry: guard / totalWeight when totalWeight <= 0
    static boolean patchSafeRatio(ClassNode cn, String lambdaName, String lambdaDesc) {
        String helperDesc = "(IF)F";
        if (hasMethod(cn, "oalgo$safeRatio", helperDesc)) return false;

        MethodNode mn = findMethod(cn, lambdaName, lambdaDesc);
        if (mn == null) throw new IllegalStateException(cn.name + "." + lambdaName + " not found");

        boolean replaced = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.FDIV) {
                AbstractInsnNode fload0 = prevReal(insn.getPrevious());
                AbstractInsnNode i2f = fload0 == null ? null : prevReal(fload0.getPrevious());
                if (i2f != null && i2f.getOpcode() == Opcodes.I2F
                    && fload0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FLOAD && vi.var == 0) {
                    mn.instructions.remove(i2f);
                    mn.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeRatio", helperDesc, false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException(cn.name + "." + lambdaName + " I2F/FLOAD 0/FDIV not found");

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeRatio", helperDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode ok = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hil.add(new InsnNode(Opcodes.FCONST_0));
        hil.add(new InsnNode(Opcodes.FCMPG));
        hil.add(new JumpInsnNode(Opcodes.IFGT, ok));
        hil.add(new InsnNode(Opcodes.FCONST_0));
        hil.add(new InsnNode(Opcodes.FRETURN));
        hil.add(ok);
        hil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, Opcodes.FLOAT}, 0, new Object[0]));
        hil.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hil.add(new InsnNode(Opcodes.I2F));
        hil.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hil.add(new InsnNode(Opcodes.FDIV));
        hil.add(new InsnNode(Opcodes.FRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);
        return true;
    }

    // 5. JEI FluidHelper: check sprite.contents().name() with .equals() instead of atlasLocation() !=
    static boolean patchJeiFluidHelper(ClassNode cn) {
        String helperDesc = "(L" + SPRITE + ";)Z";
        if (hasMethod(cn, "oalgo$isNotMissingSprite", helperDesc)) return false;

        MethodNode mn = findMethod(cn, "lambda$getStillFluidSprite$0", helperDesc);
        if (mn == null) throw new IllegalStateException("FluidHelper.lambda$getStillFluidSprite$0 not found");

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isNotMissingSprite", helperDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode retFalse = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPRITE, "contents", "()L" + SPRITE_CONTENTS + ";", false));
        hil.add(new InsnNode(Opcodes.DUP));
        LabelNode nonNullContents = new LabelNode();
        hil.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullContents));
        hil.add(new InsnNode(Opcodes.POP));
        hil.add(new JumpInsnNode(Opcodes.GOTO, retFalse));
        hil.add(nonNullContents);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SPRITE}, 1, new Object[]{SPRITE_CONTENTS}));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPRITE_CONTENTS, "name", "()L" + IDENT + ";", false));
        hil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MISSING_SPRITE, "getLocation", "()L" + IDENT + ";", false));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "equals", "(Ljava/lang/Object;)Z", false));
        hil.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        hil.add(new InsnNode(Opcodes.ICONST_1));
        hil.add(new InsnNode(Opcodes.IRETURN));
        hil.add(retFalse);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SPRITE}, 0, new Object[0]));
        hil.add(new InsnNode(Opcodes.ICONST_0));
        hil.add(new InsnNode(Opcodes.IRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 1;
        cn.methods.add(helper);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_FLUID, "oalgo$isNotMissingSprite", helperDesc, false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 1;
        mn.maxLocals = 1;
        return true;
    }

    // 6. JEI RenderHelper: check sprite.contents().name() instead of atlasLocation()
    static boolean patchJeiRenderHelper(ClassNode cn) {
        String helperDesc = "(L" + SPRITE + ";)Z";
        if (hasMethod(cn, "oalgo$isMissingSprite", helperDesc)) return false;

        MethodNode mn = findMethod(cn, "getTextureAtlasSprite",
            "(Lnet/minecraft/world/level/block/state/BlockState;)L" + SPRITE + ";");
        if (mn == null) throw new IllegalStateException("RenderHelper.getTextureAtlasSprite not found");

        boolean replaced = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && SPRITE.equals(mi.owner)
                && "atlasLocation".equals(mi.name)
                && ("()L" + IDENT + ";").equals(mi.desc)) {
                AbstractInsnNode getLoc = nextReal(mi.getNext());
                AbstractInsnNode eq = getLoc == null ? null : nextReal(getLoc.getNext());
                if (getLoc instanceof MethodInsnNode gm && MISSING_SPRITE.equals(gm.owner) && "getLocation".equals(gm.name)
                    && eq instanceof MethodInsnNode em && IDENT.equals(em.owner) && "equals".equals(em.name)) {
                    mn.instructions.remove(getLoc);
                    mn.instructions.remove(eq);
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_RENDER, "oalgo$isMissingSprite", helperDesc, false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) throw new IllegalStateException("RenderHelper atlasLocation/equals pattern not found");

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isMissingSprite", helperDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode retTrue = new LabelNode();
        LabelNode nonNullContents = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPRITE, "contents", "()L" + SPRITE_CONTENTS + ";", false));
        hil.add(new InsnNode(Opcodes.DUP));
        hil.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullContents));
        hil.add(new InsnNode(Opcodes.POP));
        hil.add(new JumpInsnNode(Opcodes.GOTO, retTrue));
        hil.add(nonNullContents);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SPRITE}, 1, new Object[]{SPRITE_CONTENTS}));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPRITE_CONTENTS, "name", "()L" + IDENT + ";", false));
        hil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MISSING_SPRITE, "getLocation", "()L" + IDENT + ";", false));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "equals", "(Ljava/lang/Object;)Z", false));
        hil.add(new InsnNode(Opcodes.IRETURN));
        hil.add(retTrue);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SPRITE}, 0, new Object[0]));
        hil.add(new InsnNode(Opcodes.ICONST_1));
        hil.add(new InsnNode(Opcodes.IRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 1;
        cn.methods.add(helper);
        return true;
    }

    // 7. JEI JeiStarter: generation-guarded async cleanup (never discard newer gen's pending events)
    static boolean patchJeiStarter(ClassNode cn) {
        if (hasMethod(cn, "oalgo$isStaleGen", "(J)Z")) return false;

        MethodNode commit = findMethod(cn, "oalgo$commitOnMain", "(JL" + MC + ";[Ljava/lang/Object;)V");
        if (commit == null) throw new IllegalStateException("JeiStarter.oalgo$commitOnMain not found");

        boolean patchedDiscard = false;
        for (AbstractInsnNode insn = commit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && NF_GUI_PLUGIN.equals(mi.owner)
                && "oalgo$discardPendingEvents".equals(mi.name)
                && "()V".equals(mi.desc)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new VarInsnNode(Opcodes.LLOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$discardIfCurrentGen", "(J)V", false));
                commit.instructions.insertBefore(mi, rep);
                commit.instructions.remove(mi);
                patchedDiscard = true;
                break;
            }
        }
        if (!patchedDiscard) throw new IllegalStateException("JeiStarter.oalgo$commitOnMain discardPendingEvents not found");

        // public boolean oalgo$isStaleGen(long gen)
        MethodNode isStale = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$isStaleGen", "(J)Z", null, null);
        InsnList sil = isStale.instructions;
        LabelNode notStale = new LabelNode();
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, JEI_STARTER, "oalgo$generation", "Ljava/util/concurrent/atomic/AtomicLong;"));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicLong", "get", "()J", false));
        sil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        sil.add(new InsnNode(Opcodes.LCMP));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, notStale));
        sil.add(new InsnNode(Opcodes.ICONST_1));
        sil.add(new InsnNode(Opcodes.IRETURN));
        sil.add(notStale);
        sil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{JEI_STARTER, Opcodes.LONG}, 0, new Object[0]));
        sil.add(new InsnNode(Opcodes.ICONST_0));
        sil.add(new InsnNode(Opcodes.IRETURN));
        isStale.maxStack = 4;
        isStale.maxLocals = 3;
        cn.methods.add(isStale);

        // private void oalgo$discardIfCurrentGen(long gen)
        MethodNode disc = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$discardIfCurrentGen", "(J)V", null, null);
        InsnList dil = disc.instructions;
        LabelNode skipD = new LabelNode();
        dil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        dil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        dil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$isStaleGen", "(J)Z", false));
        dil.add(new JumpInsnNode(Opcodes.IFNE, skipD));
        dil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NF_GUI_PLUGIN, "oalgo$discardPendingEvents", "()V", false));
        dil.add(skipD);
        dil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{JEI_STARTER, Opcodes.LONG}, 0, new Object[0]));
        dil.add(new InsnNode(Opcodes.RETURN));
        disc.maxStack = 3;
        disc.maxLocals = 3;
        cn.methods.add(disc);

        // public void oalgo$markAsyncAbortedGen(long gen)
        MethodNode abortGen = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$markAsyncAbortedGen", "(J)V", null, null);
        InsnList ail = abortGen.instructions;
        LabelNode skipA = new LabelNode();
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new VarInsnNode(Opcodes.LLOAD, 1));
        ail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$isStaleGen", "(J)Z", false));
        ail.add(new JumpInsnNode(Opcodes.IFNE, skipA));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$markAsyncAborted", "()V", false));
        ail.add(skipA);
        ail.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{JEI_STARTER, Opcodes.LONG}, 0, new Object[0]));
        ail.add(new InsnNode(Opcodes.RETURN));
        abortGen.maxStack = 3;
        abortGen.maxLocals = 3;
        cn.methods.add(abortGen);

        // public void oalgo$onAsyncErrorGen(long gen, Throwable t)
        MethodNode errGen = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$onAsyncErrorGen", "(JLjava/lang/Throwable;)V", null, null);
        InsnList eil = errGen.instructions;
        LabelNode skipE = new LabelNode();
        eil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eil.add(new VarInsnNode(Opcodes.LLOAD, 1));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$isStaleGen", "(J)Z", false));
        eil.add(new JumpInsnNode(Opcodes.IFNE, skipE));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$onAsyncError", "(Ljava/lang/Throwable;)V", false));
        eil.add(skipE);
        eil.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{JEI_STARTER, Opcodes.LONG, "java/lang/Throwable"}, 0, new Object[0]));
        eil.add(new InsnNode(Opcodes.RETURN));
        errGen.maxStack = 3;
        errGen.maxLocals = 4;
        cn.methods.add(errGen);

        return true;
    }

    // 8. JEI OalgoJeiAsyncStart: don't clobber newer thread's statics; treat level/gen mismatch as stale
    static boolean patchJeiAsyncStart(ClassNode cn) {
        if (hasMethod(cn, "oalgo$clearActiveIfCurrent", "()V")) return false;

        MethodNode run = findMethod(cn, "run", "()V");
        if (run == null) throw new IllegalStateException("OalgoJeiAsyncStart.run not found");

        // Replace 3x (ACONST_NULL; PUTSTATIC ACTIVE_THREAD; ACONST_NULL; PUTSTATIC ACTIVE_MC)
        int clears = 0;
        List<AbstractInsnNode> toScan = new ArrayList<>();
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) toScan.add(n);
        for (AbstractInsnNode n : toScan) {
            if (n.getOpcode() == Opcodes.ACONST_NULL) {
                AbstractInsnNode p1 = nextReal(n.getNext());
                AbstractInsnNode c2 = p1 == null ? null : nextReal(p1.getNext());
                AbstractInsnNode p2 = c2 == null ? null : nextReal(c2.getNext());
                if (p1 instanceof FieldInsnNode f1 && f1.getOpcode() == Opcodes.PUTSTATIC
                    && JEI_ASYNC.equals(f1.owner) && "ACTIVE_THREAD".equals(f1.name)
                    && c2 != null && c2.getOpcode() == Opcodes.ACONST_NULL
                    && p2 instanceof FieldInsnNode f2 && f2.getOpcode() == Opcodes.PUTSTATIC
                    && JEI_ASYNC.equals(f2.owner) && "ACTIVE_MC".equals(f2.name)) {
                    run.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_ASYNC, "oalgo$clearActiveIfCurrent", "()V", false));
                    run.instructions.remove(n);
                    run.instructions.remove(p1);
                    run.instructions.remove(c2);
                    run.instructions.remove(p2);
                    clears++;
                }
            }
        }
        if (clears != 3) throw new IllegalStateException("Expected 3 ACTIVE_THREAD clear sequences, found " + clears);

        // Replace 3x INVOKESTATIC oalgo$isMcDisconnected(Minecraft)Z -> oalgo$isStale(Minecraft, ClientLevel, JeiStarter, long)Z
        String staleDesc = "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + JEI_STARTER + ";J)Z";
        int staleChecks = 0;
        toScan.clear();
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) toScan.add(n);
        for (AbstractInsnNode n : toScan) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && JEI_ASYNC.equals(mi.owner) && "oalgo$isMcDisconnected".equals(mi.name)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, JEI_ASYNC, "level", "L" + CLIENT_LEVEL + ";"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, JEI_ASYNC, "starter", "L" + JEI_STARTER + ";"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, JEI_ASYNC, "gen", "J"));
                rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_ASYNC, "oalgo$isStale", staleDesc, false));
                run.instructions.insertBefore(mi, rep);
                run.instructions.remove(mi);
                staleChecks++;
            }
        }
        if (staleChecks != 3) throw new IllegalStateException("Expected 3 oalgo$isMcDisconnected calls, found " + staleChecks);

        // Replace starter.oalgo$markAsyncAborted() -> starter.oalgo$markAsyncAbortedGen(this.gen)
        int abortCalls = 0;
        toScan.clear();
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) toScan.add(n);
        for (AbstractInsnNode n : toScan) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && JEI_STARTER.equals(mi.owner) && "oalgo$markAsyncAborted".equals(mi.name) && "()V".equals(mi.desc)) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, JEI_ASYNC, "gen", "J"));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$markAsyncAbortedGen", "(J)V", false));
                run.instructions.insertBefore(mi, rep);
                run.instructions.remove(mi);
                abortCalls++;
            }
        }
        if (abortCalls != 3) throw new IllegalStateException("Expected 3 oalgo$markAsyncAborted calls, found " + abortCalls);

        // Replace starter.oalgo$onAsyncError(Throwable) -> starter.oalgo$onAsyncErrorGen(this.gen, Throwable)
        int errCalls = 0;
        toScan.clear();
        for (AbstractInsnNode n = run.instructions.getFirst(); n != null; n = n.getNext()) toScan.add(n);
        for (AbstractInsnNode n : toScan) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && JEI_STARTER.equals(mi.owner) && "oalgo$onAsyncError".equals(mi.name) && "(Ljava/lang/Throwable;)V".equals(mi.desc)) {
                // Stack currently has [starter, throwable]; replace from (aload_1; invokevirtual) with (getfield gen; aload_1; invokevirtual oalgo$onAsyncErrorGen)
                InsnList rep = new InsnList();
                AbstractInsnNode aload1 = prevReal(mi.getPrevious());
                if (!(aload1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
                    throw new IllegalStateException("Unexpected instruction before oalgo$onAsyncError");
                }
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, JEI_ASYNC, "gen", "J"));
                rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$onAsyncErrorGen", "(JLjava/lang/Throwable;)V", false));
                run.instructions.insertBefore(aload1, rep);
                run.instructions.remove(aload1);
                run.instructions.remove(mi);
                errCalls++;
            }
        }
        if (errCalls != 1) throw new IllegalStateException("Expected 1 oalgo$onAsyncError call, found " + errCalls);

        // Add private static void oalgo$clearActiveIfCurrent()
        MethodNode clr = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$clearActiveIfCurrent", "()V", null, null);
        InsnList cil = clr.instructions;
        LabelNode done = new LabelNode();
        cil.add(new FieldInsnNode(Opcodes.GETSTATIC, JEI_ASYNC, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        cil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        cil.add(new JumpInsnNode(Opcodes.IF_ACMPNE, done));
        cil.add(new InsnNode(Opcodes.ACONST_NULL));
        cil.add(new FieldInsnNode(Opcodes.PUTSTATIC, JEI_ASYNC, "ACTIVE_THREAD", "Ljava/lang/Thread;"));
        cil.add(new InsnNode(Opcodes.ACONST_NULL));
        cil.add(new FieldInsnNode(Opcodes.PUTSTATIC, JEI_ASYNC, "ACTIVE_MC", "L" + MC + ";"));
        cil.add(done);
        cil.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
        cil.add(new InsnNode(Opcodes.RETURN));
        clr.maxStack = 2;
        clr.maxLocals = 0;
        cn.methods.add(clr);

        // Add private static boolean oalgo$isStale(Minecraft mc, ClientLevel level, JeiStarter starter, long gen)
        MethodNode st = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isStale", staleDesc, null, null);
        InsnList sil = st.instructions;
        LabelNode stale = new LabelNode();
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_ASYNC, "oalgo$isMcDisconnected", "(L" + MC + ";)Z", false));
        sil.add(new JumpInsnNode(Opcodes.IFNE, stale));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new JumpInsnNode(Opcodes.IF_ACMPNE, stale));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new VarInsnNode(Opcodes.LLOAD, 3));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JEI_STARTER, "oalgo$isStaleGen", "(J)Z", false));
        sil.add(new JumpInsnNode(Opcodes.IFNE, stale));
        sil.add(new InsnNode(Opcodes.ICONST_0));
        sil.add(new InsnNode(Opcodes.IRETURN));
        sil.add(stale);
        sil.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{MC, CLIENT_LEVEL, JEI_STARTER, Opcodes.LONG}, 0, new Object[0]));
        sil.add(new InsnNode(Opcodes.ICONST_1));
        sil.add(new InsnNode(Opcodes.IRETURN));
        st.maxStack = 3;
        st.maxLocals = 5;
        cn.methods.add(st);

        return true;
    }

    // 9. AlmostUnified RecipeIndicator: implement empty renderTooltip stub via setComponentTooltipForNextFrame
    static boolean patchAuRecipeIndicator(ClassNode cn) {
        String desc = "(L" + GUI_G + ";Lcom/almostreliable/unified/compat/viewer/ClientRecipeTracker$ClientRecipeLink;DD)V";
        MethodNode mn = findMethod(cn, "renderTooltip", desc);
        if (mn == null) throw new IllegalStateException("RecipeIndicator.renderTooltip not found");

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "setComponentTooltipForNextFrame".equals(mi.name)) {
                return false;
            }
        }
        AbstractInsnNode first = nextReal(mn.instructions.getFirst());
        if (first == null || first.getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("RecipeIndicator.renderTooltip is not empty stub");
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode ret = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "font", "L" + FONT + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, ret));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "font", "L" + FONT + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, AU_INDICATOR, "constructTooltip",
            "(Lcom/almostreliable/unified/compat/viewer/ClientRecipeTracker$ClientRecipeLink;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.DLOAD, 2));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_G, "setComponentTooltipForNextFrame",
            "(L" + FONT + ";Ljava/util/List;II)V", false));
        il.add(ret);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{GUI_G, "com/almostreliable/unified/compat/viewer/ClientRecipeTracker$ClientRecipeLink", Opcodes.DOUBLE, Opcodes.DOUBLE},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 5;
        mn.maxLocals = 7;
        return true;
    }

    static void verifyNode(ClassNode cn) throws Exception {
        for (MethodNode mn : cn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
        }
    }

    static void verifyBytes(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
    }
}
"""


def _select_targets(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
    targets: list[str] = []
    if all(c in names for c in JEI_CLASSES):
        targets.extend(JEI_CLASSES)
    if all(c in names for c in AR_CLASSES):
        targets.extend(AR_CLASSES)
    if not targets:
        raise SystemExit(f"Unsupported JAR (missing target classes): {jar_path}")
    return targets


def _compile_helper(work: Path, javac: str, asm_cp: str) -> Path:
    src = work / "S06Patcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    classes_dir = work / "bin"
    classes_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(src)],
        check=True,
    )
    return classes_dir


def _run_mode(jar_path: Path, mode: str) -> int:
    javac, java = find_java_tools()
    asm_jars = find_asm_paths()
    asm_cp = os.pathsep.join(asm_jars)
    targets = _select_targets(jar_path)
    with tempfile.TemporaryDirectory(prefix="s06_patch_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as z:
            for rel in targets:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(z.read(rel))
        bin_dir = _compile_helper(work, javac, asm_cp)
        cp = os.pathsep.join([str(bin_dir), asm_cp])
        res = subprocess.run(
            [java, "-cp", cp, "S06Patcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stdout.strip():
            print(f"[{jar_path.name}] {res.stdout.strip()}")
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)
        if mode == "apply":
            if res.returncode != 0:
                return res.returncode
            repls: dict[str, bytes] = {}
            for p in sorted(out_dir.rglob("*.class")):
                rel = p.relative_to(out_dir).as_posix()
                repls[rel] = p.read_bytes()
            if repls:
                rewrite_jar_atomic(jar_path, repls)
                verify_zip_integrity(jar_path)
            return 0
        return res.returncode


def _check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            bad.append("DUPLICATE_ZIP_ENTRIES")
        if z.testzip() is not None:
            bad.append("BAD_MAIN_ZIP")
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                import io
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(n))) as jz:
                        if jz.testzip() is not None:
                            bad.append(n)
                except Exception:
                    bad.append(n)
    return bad


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s06_st_") as td:
        work = Path(td)
        c1 = work / "c1.jar"
        c2 = work / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r0 = _run_mode(c1, "check")
        neg = r0 != 0
        r1 = _run_mode(c1, "apply")
        h1 = sha256_file(c1)
        chk = _run_mode(c1, "check")
        r2 = _run_mode(c1, "apply")
        h2 = sha256_file(c1)
        idem = (r1 == 0 and chk == 0 and r2 == 0 and h1 == h2)

        _run_mode(c2, "apply")
        h_det = sha256_file(c2)
        det = (h1 == h_det)

        with zipfile.ZipFile(c1, "r") as z:
            tz = z.testzip()
            dups = len(z.namelist()) - len(set(z.namelist()))
        bad_jij = _check_bad_jij(c1)
        print(
            f"[{jar_path.name}] r0={r0} r1={r1} chk={chk} r2={r2} "
            f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij}"
        )
        ok = idem and det and neg and tz is None and dups == 0 and not bad_jij
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", action="append", dest="jars", default=[])
    ap.add_argument("positional", nargs="*")
    args = ap.parse_args()

    paths = [Path(p) for p in (args.jars + args.positional)]
    if not paths:
        ap.error("Provide at least one JAR path")

    rc = 0
    for p in paths:
        if args.self_test:
            r = _self_test(p)
        elif args.check:
            r = _run_mode(p, "check")
        else:
            r = _run_mode(p, "apply")
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
