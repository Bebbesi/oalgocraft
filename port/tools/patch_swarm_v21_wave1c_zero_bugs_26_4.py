#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for Wave 1C Zero-Open-Bugs Sweep (MC 26.4).

Patches 6 unlocked JARs (`merged-suites-v4` & `missing-mods-staged`, zero modlist edits),
composing cleanly on top of all prior patchers (`#301`, `#304`, `#313`, `#314`, `#319`, `#322`,
`#323`, `#344`, `#349`, etc.):

1. `merged-suites-v4/AE2-Suite-26.4.jar` (1 class):
   - P0 Double-Blur CTD: removes redundant `this.extractBackground(graphics)` inside
     `com/extendedae_plus/client/screen/RecipeTypeMappingScreen#extractRenderState`.
2. `merged-suites-v4/AlexsCaves-Suite-26.4.jar` (2 classes):
   - P0 Double-Blur CTD: removes redundant `this.extractBackground(guiGraphics)` inside
     `com/github/alexthe666/citadel/client/gui/GuiBasicBook#extractRenderState`.
   - P1 Config-order `IllegalStateException`: guards `ModConfigSpec$DoubleValue`/`IntValue`
     `.get()` calls in `com/github/alexmodguy/alexscaves/server/level/biome/ACBiomeRarity`
     (`init` & `getRareBiomeInfoForQuad`) with safe fallback to `.getDefault()` and initializes
     `biomeSize = 75.0d` / `seperationDistance = 300.0d` in `<clinit>` so DH worldgen threads
     cannot divide by zero or throw `Cannot get config value before config is loaded`.
3. `merged-suites-v4/productivebees-26.4-13.13.0.jar` (1 class):
   - P1 MC 26.4 BlockState NBT bug: updates
     `cy/jdkdigital/productivebees/common/recipe/BlockConversionRecipe#readBlockState(CompoundTag)`
     to read MC 26.4 `"id"`/`"properties"` first and fall back to legacy `"Name"`/`"Properties"`
     instead of silently returning `minecraft:air`.
4. `missing-mods-staged/arphex-26.4.jar` (13 classes):
   - P0 `ItemAccess.forStack(EMPTY)` crash: guards all 13 MCreator
     `*Procedure#getItemStackFromItemStackSlot(int, ItemStack)` against null/empty stacks,
     returning `ItemStack.EMPTY`.
5. `missing-mods-staged/Re-Avaritia-neoforge-26.4-1.4.4-release.jar` (1 class):
   - P0 `ItemAccess.forStack(EMPTY)` crash: guards
     `committee/nova/mods/avaritia/common/item/misc/InfinityBucketItem#lambda$attachCapabilities$0`
     so when `context == null` and `stack == null || stack.isEmpty()`, it returns `null` instead
     of throwing `IllegalArgumentException: Expected stack to be non-empty`.
6. `missing-mods-staged/macabre-26.4.jar` (3 JSON assets):
   - P1 GeckoLib 5.6 unknown geo version warning: updates `"format_version": "1.21.110"` to
     `"1.12.0"` in `assets/macabre/geckolib/models/{altar_messiah,grafted_catalyst,prayer_altar}.geo.json`
     (matching all 120 other GeckoLib models in `macabre-26.4.jar`).

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
Strict precondition guards exit with code 2 on unexpected bytecode/JSON or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, and ZIP_STORED
preserved on all nested `META-INF/jarjar/*.jar` entries.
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

ARPHEX_PROCS = [
    "net/arphex/procedures/BrownTooltipProcedure",
    "net/arphex/procedures/DwellerLifestealProcedure",
    "net/arphex/procedures/GoldTooltipProcedure",
    "net/arphex/procedures/GreenTooltipProcedure",
    "net/arphex/procedures/GreengoldTooltipProcedure",
    "net/arphex/procedures/IridescentTooltipProcedure",
    "net/arphex/procedures/Marker1tipProcedure",
    "net/arphex/procedures/Marker2tipProcedure",
    "net/arphex/procedures/Marker3tipProcedure",
    "net/arphex/procedures/ProwlerPackItemInInventoryTickProcedure",
    "net/arphex/procedures/PurpleTooltipProcedure",
    "net/arphex/procedures/SummonAltarProcedure",
    "net/arphex/procedures/WorldRenderTestProcedure",
]

MACABRE_GEOS = [
    "assets/macabre/geckolib/models/altar_messiah.geo.json",
    "assets/macabre/geckolib/models/grafted_catalyst.geo.json",
    "assets/macabre/geckolib/models/prayer_altar.geo.json",
]

# target_key -> (rel_jar_path, [(rule, internal_owner)], [json_paths])
JAR_SPECS: dict[str, tuple[str, list[tuple[str, str]], list[str]]] = {
    "ae2": (
        "merged-suites-v4/AE2-Suite-26.4.jar",
        [("STRIP_EXTRACT_BG", "com/extendedae_plus/client/screen/RecipeTypeMappingScreen")],
        [],
    ),
    "alexs_caves": (
        "merged-suites-v4/AlexsCaves-Suite-26.4.jar",
        [
            ("STRIP_EXTRACT_BG", "com/github/alexthe666/citadel/client/gui/GuiBasicBook"),
            ("AC_BIOME_RARITY", "com/github/alexmodguy/alexscaves/server/level/biome/ACBiomeRarity"),
        ],
        [],
    ),
    "productive_bees": (
        "merged-suites-v4/productivebees-26.4-13.13.0.jar",
        [("PB_READ_BLOCKSTATE", "cy/jdkdigital/productivebees/common/recipe/BlockConversionRecipe")],
        [],
    ),
    "arphex": (
        "missing-mods-staged/arphex-26.4.jar",
        [("ARPHEX_SLOT_GUARD", owner) for owner in ARPHEX_PROCS],
        [],
    ),
    "re_avaritia": (
        "missing-mods-staged/Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
        [("AVARITIA_BUCKET_GUARD", "committee/nova/mods/avaritia/common/item/misc/InfinityBucketItem")],
        [],
    ),
    "macabre": (
        "missing-mods-staged/macabre-26.4.jar",
        [],
        MACABRE_GEOS,
    ),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21Wave1CZeroBugsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String GUI_GFX_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";
    static final String SCREEN_OWNER = "net/minecraft/client/gui/screens/Screen";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String DOUBLE_VAL = "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue";
    static final String INT_VAL = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21Wave1CZeroBugsPatcher <check|apply> <inDir> <outDir> <specFile>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        List<String> lines = Files.readAllLines(Paths.get(args[3]));
        boolean anyNeeds = false;
        for (String raw : lines) {
            String line = raw.trim();
            if (line.isEmpty()) continue;
            String[] parts = line.split("\\|", -1);
            if (parts.length != 2) {
                System.err.println("PRECOND_FAIL: bad spec line: " + line);
                System.exit(RC_PRECOND_FAIL);
            }
            int rc = processClass(parts[0], parts[1], inDir, outDir, apply);
            if (rc == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);
            if (rc == RC_NEEDS_PATCH) anyNeeds = true;
        }
        System.exit(anyNeeds ? RC_NEEDS_PATCH : RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
            if (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode) continue;
            return p;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode p = n.getNext(); p != null; p = p.getNext()) {
            if (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode) continue;
            return p;
        }
        return null;
    }

    static void writeClass(ClassNode cn, Path outDir, String owner) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path out = outDir.resolve(owner + ".class");
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
    }

    static int processClass(String rule, String owner, Path inDir, Path outDir, boolean apply) throws Exception {
        Path p = inDir.resolve(owner + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + owner + ".class");
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!owner.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: class name mismatch expected=" + owner + " actual=" + cn.name);
            return RC_PRECOND_FAIL;
        }
        return switch (rule) {
            case "STRIP_EXTRACT_BG" -> patchStripExtractBg(cn, owner, outDir, apply);
            case "AC_BIOME_RARITY" -> patchAcBiomeRarity(cn, owner, outDir, apply);
            case "PB_READ_BLOCKSTATE" -> patchPbReadBlockState(cn, owner, outDir, apply);
            case "ARPHEX_SLOT_GUARD" -> patchArphexSlotGuard(cn, owner, outDir, apply);
            case "AVARITIA_BUCKET_GUARD" -> patchAvaritiaBucketGuard(cn, owner, outDir, apply);
            default -> {
                System.err.println("PRECOND_FAIL: unknown rule " + rule);
                yield RC_PRECOND_FAIL;
            }
        };
    }

    // 1 & 2a. Remove redundant this.extractBackground(graphics) inside extractRenderState(GuiGraphicsExtractor)
    static int patchStripExtractBg(ClassNode cn, String owner, Path outDir, boolean apply) throws Exception {
        MethodNode mn = findMethod(cn, "extractRenderState", GUI_GFX_DESC);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing extractRenderState in " + owner);
            return RC_PRECOND_FAIL;
        }
        boolean hasSuperRender = false;
        List<MethodInsnNode> bgCalls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m) {
                if (m.getOpcode() == Opcodes.INVOKESPECIAL
                        && SCREEN_OWNER.equals(m.owner)
                        && "extractRenderState".equals(m.name)
                        && GUI_GFX_DESC.equals(m.desc)) {
                    hasSuperRender = true;
                }
                if ((m.getOpcode() == Opcodes.INVOKEVIRTUAL || m.getOpcode() == Opcodes.INVOKESPECIAL)
                        && "extractBackground".equals(m.name)
                        && GUI_GFX_DESC.equals(m.desc)) {
                    bgCalls.add(m);
                }
            }
        }
        if (!hasSuperRender) {
            System.err.println("PRECOND_FAIL: Screen.extractRenderState super call missing in " + owner);
            return RC_PRECOND_FAIL;
        }
        if (bgCalls.isEmpty()) {
            return RC_OK;
        }
        if (bgCalls.size() != 1) {
            System.err.println("PRECOND_FAIL: expected 1 extractBackground call in " + owner + ", got " + bgCalls.size());
            return RC_PRECOND_FAIL;
        }
        MethodInsnNode call = bgCalls.get(0);
        AbstractInsnNode p1 = prevReal(call);
        AbstractInsnNode p0 = p1 != null ? prevReal(p1) : null;
        if (!(p0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)
                || !(p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1)) {
            System.err.println("PRECOND_FAIL: unexpected stack setup before extractBackground in " + owner);
            return RC_PRECOND_FAIL;
        }
        if (!apply) {
            return RC_NEEDS_PATCH;
        }
        mn.instructions.remove(p0);
        mn.instructions.remove(p1);
        mn.instructions.remove(call);
        writeClass(cn, outDir, owner);
        return RC_OK;
    }

    // 2b. AlexsCaves ACBiomeRarity safe config reads + non-zero clinit defaults
    static int patchAcBiomeRarity(ClassNode cn, String owner, Path outDir, boolean apply) throws Exception {
        MethodNode initM = findMethod(cn, "init", "()V");
        MethodNode quadM = findMethod(cn, "getRareBiomeInfoForQuad", "(JII)Lcom/github/alexmodguy/alexscaves/server/misc/VoronoiGenerator$VoronoiInfo;");
        MethodNode clinitM = findMethod(cn, "<clinit>", "()V");
        if (initM == null || quadM == null || clinitM == null) {
            System.err.println("PRECOND_FAIL: missing ACBiomeRarity methods");
            return RC_PRECOND_FAIL;
        }

        MethodNode safeD = findMethod(cn, "oalgo$safeDouble", "(L" + DOUBLE_VAL + ";)D");
        MethodNode safeI = findMethod(cn, "oalgo$safeInt", "(L" + INT_VAL + ";)I");

        int rawGets = countRawConfigGets(initM) + countRawConfigGets(quadM);
        boolean clinitHasDefaults = hasClinitBiomeDefaults(clinitM, owner);

        if (safeD != null && safeI != null && rawGets == 0 && clinitHasDefaults) {
            return RC_OK;
        }
        if (safeD != null || safeI != null || rawGets != 5 || clinitHasDefaults) {
            System.err.println("PRECOND_FAIL: unexpected ACBiomeRarity state safeD=" + (safeD != null)
                    + " safeI=" + (safeI != null) + " rawGets=" + rawGets + " clinitDefaults=" + clinitHasDefaults);
            return RC_PRECOND_FAIL;
        }
        if (!apply) {
            return RC_NEEDS_PATCH;
        }

        // Add oalgo$safeDouble(ModConfigSpec$DoubleValue) -> double
        MethodNode mD = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeDouble", "(L" + DOUBLE_VAL + ";)D", null, null);
        LabelNode dTry = new LabelNode();
        LabelNode dEnd = new LabelNode();
        LabelNode dCatch = new LabelNode();
        mD.tryCatchBlocks.add(new TryCatchBlockNode(dTry, dEnd, dCatch, "java/lang/IllegalStateException"));
        mD.instructions.add(dTry);
        mD.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mD.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DOUBLE_VAL, "get", "()Ljava/lang/Object;", false));
        mD.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        mD.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        mD.instructions.add(dEnd);
        mD.instructions.add(new InsnNode(Opcodes.DRETURN));
        mD.instructions.add(dCatch);
        mD.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        mD.instructions.add(new InsnNode(Opcodes.POP));
        mD.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mD.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DOUBLE_VAL, "getDefault", "()Ljava/lang/Object;", false));
        mD.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Double"));
        mD.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
        mD.instructions.add(new InsnNode(Opcodes.DRETURN));
        cn.methods.add(mD);

        // Add oalgo$safeInt(ModConfigSpec$IntValue) -> int
        MethodNode mI = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeInt", "(L" + INT_VAL + ";)I", null, null);
        LabelNode iTry = new LabelNode();
        LabelNode iEnd = new LabelNode();
        LabelNode iCatch = new LabelNode();
        mI.tryCatchBlocks.add(new TryCatchBlockNode(iTry, iEnd, iCatch, "java/lang/IllegalStateException"));
        mI.instructions.add(iTry);
        mI.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mI.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT_VAL, "get", "()Ljava/lang/Object;", false));
        mI.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mI.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mI.instructions.add(iEnd);
        mI.instructions.add(new InsnNode(Opcodes.IRETURN));
        mI.instructions.add(iCatch);
        mI.instructions.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/IllegalStateException"}));
        mI.instructions.add(new InsnNode(Opcodes.POP));
        mI.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mI.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT_VAL, "getDefault", "()Ljava/lang/Object;", false));
        mI.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        mI.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        mI.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mI);

        int replaced = replaceRawConfigGets(initM, owner) + replaceRawConfigGets(quadM, owner);
        if (replaced != 5) {
            System.err.println("PRECOND_FAIL: expected 5 ACBiomeRarity config replacements, got " + replaced);
            return RC_PRECOND_FAIL;
        }

        // Initialize biomeSize = 75.0d and seperationDistance = 300.0d at end of <clinit>
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode n = clinitM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                retInsn = n;
                break;
            }
        }
        if (retInsn == null) {
            System.err.println("PRECOND_FAIL: missing RETURN in ACBiomeRarity.<clinit>");
            return RC_PRECOND_FAIL;
        }
        InsnList defaults = new InsnList();
        defaults.add(new LdcInsnNode(75.0d));
        defaults.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "biomeSize", "D"));
        defaults.add(new LdcInsnNode(300.0d));
        defaults.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "seperationDistance", "D"));
        clinitM.instructions.insertBefore(retInsn, defaults);

        writeClass(cn, outDir, owner);
        return RC_OK;
    }

    static int countRawConfigGets(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "get".equals(m.name)
                    && "()Ljava/lang/Object;".equals(m.desc)
                    && (DOUBLE_VAL.equals(m.owner) || INT_VAL.equals(m.owner))) {
                count++;
            }
        }
        return count;
    }

    static int replaceRawConfigGets(MethodNode mn, String owner) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "get".equals(m.name)
                    && "()Ljava/lang/Object;".equals(m.desc)
                    && (DOUBLE_VAL.equals(m.owner) || INT_VAL.equals(m.owner))) {
                boolean isDouble = DOUBLE_VAL.equals(m.owner);
                AbstractInsnNode c1 = nextReal(m);
                AbstractInsnNode c2 = c1 != null ? nextReal(c1) : null;
                if (c1 instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.CHECKCAST
                        && (isDouble ? "java/lang/Double" : "java/lang/Integer").equals(t1.desc)
                        && c2 instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && (isDouble ? "doubleValue" : "intValue").equals(m2.name)) {
                    next = c2.getNext();
                    mn.instructions.set(m, new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            owner,
                            isDouble ? "oalgo$safeDouble" : "oalgo$safeInt",
                            isDouble ? "(L" + DOUBLE_VAL + ";)D" : "(L" + INT_VAL + ";)I",
                            false));
                    mn.instructions.remove(c1);
                    mn.instructions.remove(c2);
                    count++;
                }
            }
            n = next;
        }
        return count;
    }

    static boolean hasClinitBiomeDefaults(MethodNode clinitM, String owner) {
        boolean hasSize = false, hasSep = false;
        for (AbstractInsnNode n = clinitM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC && owner.equals(f.owner)) {
                if ("biomeSize".equals(f.name)) hasSize = true;
                if ("seperationDistance".equals(f.name)) hasSep = true;
            }
        }
        return hasSize && hasSep;
    }

    // 3. ProductiveBees BlockConversionRecipe.readBlockState MC 26.4 "id"/"properties" + legacy "Name"/"Properties"
    static int patchPbReadBlockState(ClassNode cn, String owner, Path outDir, boolean apply) throws Exception {
        MethodNode mn = findMethod(cn, "readBlockState", "(L" + COMPOUND_TAG + ";)Lnet/minecraft/world/level/block/state/BlockState;");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing BlockConversionRecipe.readBlockState");
            return RC_PRECOND_FAIL;
        }
        MethodNode hName = findMethod(cn, "oalgo$readBlockName", "(L" + COMPOUND_TAG + ";)Ljava/lang/String;");
        MethodNode hProps = findMethod(cn, "oalgo$readBlockProperties", "(L" + COMPOUND_TAG + ";)L" + COMPOUND_TAG + ";");

        LdcInsnNode ldcName = null;
        LdcInsnNode ldcProps = null;
        boolean callsHelperName = false, callsHelperProps = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc) {
                if ("Name".equals(ldc.cst)) ldcName = ldc;
                if ("Properties".equals(ldc.cst)) ldcProps = ldc;
            } else if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC && owner.equals(m.owner)) {
                if ("oalgo$readBlockName".equals(m.name)) callsHelperName = true;
                if ("oalgo$readBlockProperties".equals(m.name)) callsHelperProps = true;
            }
        }

        if (hName != null && hProps != null && callsHelperName && callsHelperProps && ldcName == null && ldcProps == null) {
            return RC_OK;
        }
        if (hName != null || hProps != null || ldcName == null || ldcProps == null) {
            System.err.println("PRECOND_FAIL: unexpected BlockConversionRecipe.readBlockState state");
            return RC_PRECOND_FAIL;
        }

        // Validate exact sequences
        AbstractInsnNode nameAir = nextReal(ldcName);
        AbstractInsnNode nameGet = nameAir != null ? nextReal(nameAir) : null;
        if (!(nameAir instanceof LdcInsnNode la && "minecraft:air".equals(la.cst))
                || !(nameGet instanceof MethodInsnNode mg && mg.getOpcode() == Opcodes.INVOKEVIRTUAL
                && COMPOUND_TAG.equals(mg.owner) && "getStringOr".equals(mg.name))) {
            System.err.println("PRECOND_FAIL: unexpected Name read sequence in BlockConversionRecipe.readBlockState");
            return RC_PRECOND_FAIL;
        }

        AbstractInsnNode pGet = nextReal(ldcProps);
        AbstractInsnNode pNull = pGet != null ? nextReal(pGet) : null;
        AbstractInsnNode pOrElse = pNull != null ? nextReal(pNull) : null;
        AbstractInsnNode pCast = pOrElse != null ? nextReal(pOrElse) : null;
        if (!(pGet instanceof MethodInsnNode mg2 && COMPOUND_TAG.equals(mg2.owner) && "getCompound".equals(mg2.name))
                || pNull == null || pNull.getOpcode() != Opcodes.ACONST_NULL
                || !(pOrElse instanceof MethodInsnNode mo && "java/util/Optional".equals(mo.owner) && "orElse".equals(mo.name))
                || !(pCast instanceof TypeInsnNode tc && tc.getOpcode() == Opcodes.CHECKCAST && COMPOUND_TAG.equals(tc.desc))) {
            System.err.println("PRECOND_FAIL: unexpected Properties read sequence in BlockConversionRecipe.readBlockState");
            return RC_PRECOND_FAIL;
        }

        if (!apply) {
            return RC_NEEDS_PATCH;
        }

        // Add helper: oalgo$readBlockName(CompoundTag) -> String
        MethodNode mName = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$readBlockName", "(L" + COMPOUND_TAG + ";)Ljava/lang/String;", null, null);
        LabelNode lLegacyName = new LabelNode();
        mName.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mName.instructions.add(new LdcInsnNode("id"));
        mName.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "contains", "(Ljava/lang/String;)Z", false));
        mName.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLegacyName));
        mName.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mName.instructions.add(new LdcInsnNode("id"));
        mName.instructions.add(new LdcInsnNode("minecraft:air"));
        mName.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getStringOr",
                "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        mName.instructions.add(new InsnNode(Opcodes.ARETURN));
        mName.instructions.add(lLegacyName);
        mName.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mName.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mName.instructions.add(new LdcInsnNode("Name"));
        mName.instructions.add(new LdcInsnNode("minecraft:air"));
        mName.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getStringOr",
                "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        mName.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mName);

        // Add helper: oalgo$readBlockProperties(CompoundTag) -> CompoundTag
        MethodNode mProps = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$readBlockProperties", "(L" + COMPOUND_TAG + ";)L" + COMPOUND_TAG + ";", null, null);
        LabelNode lLegacyProps = new LabelNode();
        mProps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mProps.instructions.add(new LdcInsnNode("properties"));
        mProps.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompound",
                "(Ljava/lang/String;)Ljava/util/Optional;", false));
        mProps.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mProps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mProps.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        mProps.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lLegacyProps));
        mProps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mProps.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        mProps.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND_TAG));
        mProps.instructions.add(new InsnNode(Opcodes.ARETURN));
        mProps.instructions.add(lLegacyProps);
        mProps.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Optional"}, 0, null));
        mProps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mProps.instructions.add(new LdcInsnNode("Properties"));
        mProps.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompound",
                "(Ljava/lang/String;)Ljava/util/Optional;", false));
        mProps.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mProps.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mProps.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, COMPOUND_TAG));
        mProps.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mProps);

        // Patch readBlockState call sites (aload_0 is already on stack before ldcName & ldcProps)
        mn.instructions.set(ldcName, new MethodInsnNode(
                Opcodes.INVOKESTATIC, owner, "oalgo$readBlockName", "(L" + COMPOUND_TAG + ";)Ljava/lang/String;", false));
        mn.instructions.remove(nameAir);
        mn.instructions.remove(nameGet);

        mn.instructions.set(ldcProps, new MethodInsnNode(
                Opcodes.INVOKESTATIC, owner, "oalgo$readBlockProperties", "(L" + COMPOUND_TAG + ";)L" + COMPOUND_TAG + ";", false));
        mn.instructions.remove(pGet);
        mn.instructions.remove(pNull);
        mn.instructions.remove(pOrElse);
        mn.instructions.remove(pCast);

        writeClass(cn, outDir, owner);
        return RC_OK;
    }

    // 4. Arphex 13 MCreator *Procedure#getItemStackFromItemStackSlot(int, ItemStack) -> null/empty guard
    static int patchArphexSlotGuard(ClassNode cn, String owner, Path outDir, boolean apply) throws Exception {
        MethodNode mn = findMethod(cn, "getItemStackFromItemStackSlot", "(IL" + ITEM_STACK + ";)L" + ITEM_STACK + ";");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing getItemStackFromItemStackSlot in " + owner);
            return RC_PRECOND_FAIL;
        }
        boolean hasForStack = false;
        boolean hasIsEmpty = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m) {
                if (ITEM_ACCESS.equals(m.owner) && "forStack".equals(m.name)) hasForStack = true;
                if (ITEM_STACK.equals(m.owner) && "isEmpty".equals(m.name)) hasIsEmpty = true;
            }
        }
        if (!hasForStack) {
            System.err.println("PRECOND_FAIL: missing ItemAccess.forStack in " + owner);
            return RC_PRECOND_FAIL;
        }
        if (hasIsEmpty) {
            return RC_OK;
        }
        // Verify first real instruction is ALOAD 1
        AbstractInsnNode firstReal = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) continue;
            firstReal = n;
            break;
        }
        if (!(firstReal instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1)) {
            System.err.println("PRECOND_FAIL: unexpected start of getItemStackFromItemStackSlot in " + owner);
            return RC_PRECOND_FAIL;
        }
        if (!apply) {
            return RC_NEEDS_PATCH;
        }

        LabelNode lEmpty = new LabelNode();
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
        guard.add(lEmpty);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(firstReal, guard);

        writeClass(cn, outDir, owner);
        return RC_OK;
    }

    // 5. Re-Avaritia InfinityBucketItem#lambda$attachCapabilities$0 null/empty guard before ItemAccess.forStack
    static int patchAvaritiaBucketGuard(ClassNode cn, String owner, Path outDir, boolean apply) throws Exception {
        MethodNode mn = findMethod(cn, "lambda$attachCapabilities$0",
                "(L" + ITEM_STACK + ";L" + ITEM_ACCESS + ";)Lnet/neoforged/neoforge/transfer/ResourceHandler;");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing InfinityBucketItem.lambda$attachCapabilities$0");
            return RC_PRECOND_FAIL;
        }
        MethodInsnNode forStackCall = null;
        boolean hasIsEmpty = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m) {
                if (ITEM_ACCESS.equals(m.owner) && "forStack".equals(m.name)) forStackCall = m;
                if (ITEM_STACK.equals(m.owner) && "isEmpty".equals(m.name)) hasIsEmpty = true;
            }
        }
        if (forStackCall == null) {
            System.err.println("PRECOND_FAIL: missing ItemAccess.forStack in InfinityBucketItem.lambda$attachCapabilities$0");
            return RC_PRECOND_FAIL;
        }
        if (hasIsEmpty) {
            return RC_OK;
        }
        AbstractInsnNode prev = prevReal(forStackCall);
        if (!(prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0)) {
            System.err.println("PRECOND_FAIL: unexpected stack before ItemAccess.forStack in InfinityBucketItem");
            return RC_PRECOND_FAIL;
        }
        if (!apply) {
            return RC_NEEDS_PATCH;
        }

        // Insert right before `aload_0; invokestatic ItemAccess.forStack` (after existing L8 + F_SAME)
        LabelNode lRetNull = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
        guard.add(lRetNull);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        guard.add(new InsnNode(Opcodes.ACONST_NULL));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(lNonEmpty);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(prev, guard);

        writeClass(cn, outDir, owner);
        return RC_OK;
    }
}
'''


def find_jdk_tool(tool_name: str) -> str:
    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool_name)
    if found:
        return found
    raise FileNotFoundError(
        f"Could not locate {tool_name}. Set JAVA_HOME or ensure {tool_name} is on PATH."
    )


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    search_roots: list[pathlib.Path] = []
    if asm_dir is not None:
        search_roots.append(asm_dir)
    for env_key in ("OALGO_ASM_DIR", "ASM_JAR_DIR"):
        env_dir = os.environ.get(env_key)
        if env_dir:
            search_roots.append(pathlib.Path(env_dir))
    search_roots.append(pathlib.Path.home() / ".gradle" / "caches")
    search_roots.append(pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    found: dict[str, list[pathlib.Path]] = {"asm": [], "asm-tree": [], "asm-commons": []}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*-9.*.jar"):
            name = p.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-9."):
                found["asm"].append(p)
            elif name.startswith("asm-tree-9."):
                found["asm-tree"].append(p)
            elif name.startswith("asm-commons-9."):
                found["asm-commons"].append(p)
        if found["asm"] and found["asm-tree"]:
            break

    if not found["asm"] or not found["asm-tree"]:
        raise FileNotFoundError(
            "Could not locate OW2 ASM 9.x jars (asm-9.*.jar and asm-tree-9.*.jar). "
            "Pass --asm-dir or set OALGO_ASM_DIR."
        )
    result = [sorted(found["asm"])[-1], sorted(found["asm-tree"])[-1]]
    if found["asm-commons"]:
        result.append(sorted(found["asm-commons"])[-1])
    return result


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[pathlib.Path], javac_bin: str) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    src = work_dir / "V21Wave1CZeroBugsPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [javac_bin, "-proc:none", "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with exit code {res.returncode}")
    return work_dir


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_target_key(jar_path: pathlib.Path) -> str | None:
    fname = jar_path.name
    for key, (rel_path, _, _) in JAR_SPECS.items():
        if pathlib.Path(rel_path).name == fname:
            return key
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
    matches = []
    for key, (_, cls_specs, json_specs) in JAR_SPECS.items():
        if any(f"{owner}.class" in names for _, owner in cls_specs) or any(j in names for j in json_specs):
            matches.append(key)
    if len(matches) == 1:
        return matches[0]
    return None


def process_macabre_geos(
    zin: zipfile.ZipFile, json_specs: list[str], check_only: bool
) -> tuple[int, dict[str, bytes]]:
    names = set(zin.namelist())
    replacements: dict[str, bytes] = {}
    needs_patch = False
    for rel in json_specs:
        if rel not in names:
            sys.stderr.write(f"PRECOND_FAIL: [macabre] missing entry {rel}\n")
            return 2, {}
        raw = zin.read(rel).decode("utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            sys.stderr.write(f"PRECOND_FAIL: [macabre] invalid JSON in {rel}: {exc}\n")
            return 2, {}
        if not isinstance(data, dict) or "minecraft:geometry" not in data:
            sys.stderr.write(f"PRECOND_FAIL: [macabre] missing minecraft:geometry in {rel}\n")
            return 2, {}
        fv = data.get("format_version")
        if fv == "1.12.0":
            continue
        if fv != "1.21.110":
            sys.stderr.write(f"PRECOND_FAIL: [macabre] unexpected format_version={fv!r} in {rel}\n")
            return 2, {}
        needs_patch = True
        if not check_only:
            needle = '"format_version": "1.21.110"'
            if needle in raw:
                updated = raw.replace(needle, '"format_version": "1.12.0"', 1)
            else:
                data["format_version"] = "1.12.0"
                updated = json.dumps(data, indent="\t", ensure_ascii=False) + "\n"
            # Verify valid JSON and exact version after update
            parsed = json.loads(updated)
            if parsed.get("format_version") != "1.12.0":
                sys.stderr.write(f"PRECOND_FAIL: [macabre] post-update format_version mismatch in {rel}\n")
                return 2, {}
            replacements[rel] = updated.replace("\r\n", "\n").encode("utf-8")
    if check_only:
        return (1 if needs_patch else 0), {}
    return 0, replacements


def process_single_jar(
    key: str,
    jar_path: pathlib.Path,
    out_path: pathlib.Path | None,
    check_only: bool,
    cls_dir: pathlib.Path,
    asm_jars: list[pathlib.Path],
    java_bin: str,
) -> int:
    if not jar_path.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {jar_path}\n")
        return 2

    _, cls_specs, json_specs = JAR_SPECS[key]
    replacements: dict[str, bytes] = {}
    any_needs = False

    with tempfile.TemporaryDirectory(prefix=f"w1c_{key}_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            if json_specs:
                jrc, jrepl = process_macabre_geos(zin, json_specs, check_only)
                if jrc == 2:
                    return 2
                if jrc == 1:
                    any_needs = True
                replacements.update(jrepl)

            if cls_specs:
                in_dir = tmp_dir / "in"
                out_dir = tmp_dir / "out"
                in_dir.mkdir(parents=True, exist_ok=True)
                out_dir.mkdir(parents=True, exist_ok=True)
                names = set(zin.namelist())
                for _, owner in cls_specs:
                    rel = f"{owner}.class"
                    if rel not in names:
                        sys.stderr.write(f"PRECOND_FAIL: [{key}] missing entry {rel} in {jar_path}\n")
                        return 2
                    dst = in_dir / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zin.read(rel))

                spec_file = tmp_dir / "spec.txt"
                spec_file.write_text(
                    "\n".join(f"{rule}|{owner}" for rule, owner in cls_specs) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
                cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
                mode = "check" if check_only else "apply"
                res = subprocess.run(
                    [java_bin, "-cp", cp, "V21Wave1CZeroBugsPatcher", mode, str(in_dir), str(out_dir), str(spec_file)],
                    capture_output=True,
                    text=True,
                )
                if res.stderr:
                    sys.stderr.write(res.stderr)
                if res.returncode == 2:
                    return 2
                if check_only:
                    if res.returncode == 1:
                        any_needs = True
                else:
                    if res.returncode != 0:
                        sys.stderr.write(f"PRECOND_FAIL: [{key}] Java patcher exited with {res.returncode}\n")
                        return 2
                    for _, owner in cls_specs:
                        rel = f"{owner}.class"
                        pf = out_dir / rel
                        if pf.is_file():
                            replacements[rel] = pf.read_bytes()

        if check_only:
            return 1 if any_needs else 0

        target_out = out_path if out_path is not None else jar_path
        if not replacements and target_out.resolve() == jar_path.resolve():
            print(f"[noop] [{key}] already patched: {target_out} sha256={sha256_file(target_out)}")
            return 0

        target_out.parent.mkdir(parents=True, exist_ok=True)
        stage_zip = tmp_dir / "repacked.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(stage_zip, "w") as zout:
            infos = sorted(zin.infolist(), key=lambda i: i.filename)
            seen: set[str] = set()
            for info in infos:
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.filename.startswith("META-INF/") and info.filename.endswith((".SF", ".DSA", ".RSA", ".EC")):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(filename=info.filename, date_time=ZIP_DT)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

        shutil.move(str(stage_zip), str(target_out))
        print(
            f"[patched] [{key}] {target_out} ({target_out.stat().st_size:,} B) "
            f"entries={len(replacements)} sha256={sha256_file(target_out)}"
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave 1C zero-open-bugs sweep across 6 unlocked MC 26.4 JARs."
    )
    parser.add_argument(
        "target_path",
        type=pathlib.Path,
        help="Either a build root directory containing merged-suites-v4/ & missing-mods-staged/, or a single JAR path.",
    )
    parser.add_argument(
        "--target",
        choices=sorted(JAR_SPECS.keys()),
        default=None,
        help="Explicit JAR spec key (when target_path is a single JAR, or to filter a single JAR in build root).",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=pathlib.Path,
        default=None,
        help="Output JAR path (only valid when target_path is a single JAR).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 0 if all targeted JARs are already patched, 1 if any needs patching, 2 on precondition fail.",
    )
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    try:
        asm_jars = find_asm_jars(args.asm_dir)
        javac_bin = find_jdk_tool("javac")
        java_bin = find_jdk_tool("java")
    except FileNotFoundError as exc:
        sys.stderr.write(f"PRECOND_FAIL: {exc}\n")
        return 2

    with tempfile.TemporaryDirectory(prefix="w1c_cls_") as cls_tmp:
        cls_dir = compile_java_patcher(pathlib.Path(cls_tmp), asm_jars, javac_bin)

        if args.target_path.is_file():
            key = args.target or detect_target_key(args.target_path)
            if key is None:
                sys.stderr.write(
                    f"PRECOND_FAIL: could not determine target spec for {args.target_path}; pass --target.\n"
                )
                return 2
            return process_single_jar(key, args.target_path, args.output, args.check, cls_dir, asm_jars, java_bin)

        if args.target_path.is_dir():
            if args.output is not None:
                sys.stderr.write("PRECOND_FAIL: --output is only valid for single-JAR mode.\n")
                return 2
            keys = [args.target] if args.target else list(JAR_SPECS.keys())
            any_needs = False
            for key in keys:
                rel_path, _, _ = JAR_SPECS[key]
                jar_path = args.target_path / rel_path
                rc = process_single_jar(key, jar_path, None, args.check, cls_dir, asm_jars, java_bin)
                if rc == 2:
                    return 2
                if rc == 1:
                    any_needs = True
            return 1 if (args.check and any_needs) else 0

        sys.stderr.write(f"PRECOND_FAIL: path not found: {args.target_path}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
