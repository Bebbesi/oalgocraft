#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Batch 1 MC 26.4 BlockEntity.getUpdateTag fixes.

Fixes 41 BlockEntities across 13 active JARs (`merged-suites-v4` & `missing-mods-staged`),
composing cleanly on top of all prior patchers (`#301`, `#311`, `#313`, `#314`, `#319`, `#320`,
`#322`, `#323`, `#327`, `#344`, etc.):

Section 1 — Dead legacy `getUpdateTag(HolderLookup$Provider)` -> MC 26.4 `getUpdateTag(HolderGetter$Provider)`:
- `IronsSpellbooks-Suite-26.4.jar` (1): `PlayerStatueBlockEntity` (`saveWithoutMetadata`)
- `FarmersDelight-Suite-26.4.jar` (3): `CookingPotBlockEntity`, `CopperPotBlockEntity`, `JuicerBlockEntity`
  (retypes `getUpdateTag` + private `writeItems` unused `HolderLookup$Provider` param to `HolderGetter$Provider`)
- `Re-Avaritia-neoforge-26.4-1.4.4-release.jar` (1): `BaseTileEntity` (`saveWithFullMetadata`)
- `Super Factory Manager (SFM)-MC26.4-4.34.0.jar` (2): `CommonFacadeBlockEntity`, `PrintingPressBlockEntity`
  (`saveWithoutMetadata`)
- `arphex-26.4.jar` (8): `ArphexJigsawBlockEntity`, `AscendedCubeBlockEntity`, `BlockOfTimePrismBlockEntity`,
  `FunnelWebBlockEntity`, `MobTrophyBlockEntity`, `TesseractTransporterBlockEntity`, `TrophyBlockEntity`,
  `WarpManifoldBlockEntity` (`saveWithFullMetadata`)
- `macabre-26.4.jar` (18): `Ba1..4BlockEntity`, `{Baal,Gargamaw,Gomoria,Morphegor,Valamon}TrophyBlockEntity`,
  `BronchiBreathingTileEntity`, `CarvingCancerTileEntity`, `Fleshdoor{,Open}TileEntity`,
  `GloombloomTileEntity`, `HeartFruitTileEntity`, `TendrilsTileEntity`, `TentacleCancerTileEntity`,
  `ToothyChestTileEntity` (`saveWithFullMetadata`)
- `naturalist-neoforge-26.4-2.0.7.jar` (1): `SnailShellBlockEntity` (`saveCustomOnly`)
- `pointblank-neoforge-26.4-2.2.0.jar` (1): `PrinterBlockEntity` (preserves `super.getUpdateTag` + `clientState`)

Section 2 — `getUpdatePacket()` + `saveAdditional` without `getUpdateTag` (adds `saveCustomOnly` override):
- `FarmersDelight-Suite-26.4.jar` (1): `ItemGrateBlockEntity`
- `AE2-Suite-26.4.jar` (1): `ExperienceConverterEntity`
- `AlexsCaves-Suite-26.4.jar` (1): `ConfectionOvenBlockEntity`
- `Supplementaries-Suite-26.4.jar` (1): `KeyLockableTile`
- `productivebees-26.4-13.13.0.jar` (1): `AdvancedBeehiveBlockEntityAbstract`
- `dramaticdoors-26.4.jar` (1): `TallNetheriteDoorBlockEntity`

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only (no frame recomputation).
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, and ZIP_STORED
preserved on all nested `META-INF/jarjar/*.jar` entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

# Spec tuple per class: (rule, internal_class_name, extra_arg)
#   RETYPE_SIMPLE:     extra_arg = expected save* method name on BlockEntity
#   RETYPE_PRINTER:    extra_arg = ""
#   RETYPE_WRITEITEMS: extra_arg = ""
#   ADD_SAVE_CUSTOM:   extra_arg = expected superName
JAR_SPECS: dict[str, tuple[str, list[tuple[str, str, str]]]] = {
    "irons_spellbooks": (
        "merged-suites-v4/IronsSpellbooks-Suite-26.4.jar",
        [
            (
                "RETYPE_SIMPLE",
                "io/redspace/ironslib/statue/block/statue_block/player/PlayerStatueBlockEntity",
                "saveWithoutMetadata",
            ),
        ],
    ),
    "farmers_delight": (
        "merged-suites-v4/FarmersDelight-Suite-26.4.jar",
        [
            (
                "RETYPE_WRITEITEMS",
                "vectorwing/farmersdelight/common/block/entity/CookingPotBlockEntity",
                "",
            ),
            (
                "RETYPE_WRITEITEMS",
                "com/sammy/minersdelight/content/block/copper_pot/CopperPotBlockEntity",
                "",
            ),
            (
                "RETYPE_WRITEITEMS",
                "ianm1647/expandeddelight/common/block/entity/JuicerBlockEntity",
                "",
            ),
            (
                "ADD_SAVE_CUSTOM",
                "net/yirmiri/dungeonsdelight/common/block/entity/ItemGrateBlockEntity",
                "net/minecraft/world/level/block/entity/BlockEntity",
            ),
        ],
    ),
    "ae2": (
        "merged-suites-v4/AE2-Suite-26.4.jar",
        [
            (
                "ADD_SAVE_CUSTOM",
                "es/degrassi/appex/block/entity/ExperienceConverterEntity",
                "net/minecraft/world/level/block/entity/BlockEntity",
            ),
        ],
    ),
    "alexs_caves": (
        "merged-suites-v4/AlexsCaves-Suite-26.4.jar",
        [
            (
                "ADD_SAVE_CUSTOM",
                "com/github/alexmodguy/alexscaves/server/block/blockentity/ConfectionOvenBlockEntity",
                "net/minecraft/world/level/block/entity/BlockEntity",
            ),
        ],
    ),
    "supplementaries": (
        "merged-suites-v4/Supplementaries-Suite-26.4.jar",
        [
            (
                "ADD_SAVE_CUSTOM",
                "net/mehvahdjukaar/supplementaries/common/block/tiles/KeyLockableTile",
                "net/minecraft/world/level/block/entity/BlockEntity",
            ),
        ],
    ),
    "productive_bees": (
        "merged-suites-v4/productivebees-26.4-13.13.0.jar",
        [
            (
                "ADD_SAVE_CUSTOM",
                "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract",
                "net/minecraft/world/level/block/entity/BeehiveBlockEntity",
            ),
        ],
    ),
    "re_avaritia": (
        "missing-mods-staged/Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
        [
            (
                "RETYPE_SIMPLE",
                "committee/nova/mods/avaritia/api/common/tile/BaseTileEntity",
                "saveWithFullMetadata",
            ),
        ],
    ),
    "sfm": (
        "missing-mods-staged/Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
        [
            (
                "RETYPE_SIMPLE",
                "ca/teamdman/sfm/common/blockentity/CommonFacadeBlockEntity",
                "saveWithoutMetadata",
            ),
            (
                "RETYPE_SIMPLE",
                "ca/teamdman/sfm/common/blockentity/PrintingPressBlockEntity",
                "saveWithoutMetadata",
            ),
        ],
    ),
    "arphex": (
        "missing-mods-staged/arphex-26.4.jar",
        [
            ("RETYPE_SIMPLE", "net/arphex/block/entity/ArphexJigsawBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/AscendedCubeBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/BlockOfTimePrismBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/FunnelWebBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/MobTrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/TesseractTransporterBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/TrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "net/arphex/block/entity/WarpManifoldBlockEntity", "saveWithFullMetadata"),
        ],
    ),
    "macabre": (
        "missing-mods-staged/macabre-26.4.jar",
        [
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/Ba1BlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/Ba2BlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/Ba3BlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/Ba4BlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/BaalTrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/GargamawTrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/GomoriaTrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/MorphegorTrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/ValamonTrophyBlockEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/BronchiBreathingTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/CarvingCancerTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/FleshdoorTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/FleshdoorOpenTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/GloombloomTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/HeartFruitTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/TendrilsTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/TentacleCancerTileEntity", "saveWithFullMetadata"),
            ("RETYPE_SIMPLE", "com/curseforge/macabre/block/entity/ToothyChestTileEntity", "saveWithFullMetadata"),
        ],
    ),
    "naturalist": (
        "missing-mods-staged/naturalist-neoforge-26.4-2.0.7.jar",
        [
            (
                "RETYPE_SIMPLE",
                "com/crispytwig/naturalist/world/level/block/entity/SnailShellBlockEntity",
                "saveCustomOnly",
            ),
        ],
    ),
    "pointblank": (
        "missing-mods-staged/pointblank-neoforge-26.4-2.2.0.jar",
        [
            (
                "RETYPE_PRINTER",
                "com/vicmatskiv/pointblank/block/entity/PrinterBlockEntity",
                "",
            ),
        ],
    ),
    "dramatic_doors": (
        "missing-mods-staged/dramaticdoors-26.4.jar",
        [
            (
                "ADD_SAVE_CUSTOM",
                "com/fizzware/dramaticdoors/blockentities/TallNetheriteDoorBlockEntity",
                "net/minecraft/world/level/block/entity/BlockEntity",
            ),
        ],
    ),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21BeUpdateTagBatch1Patcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String BLOCK_ENTITY_OWNER = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String COMPOUND_TAG_OWNER = "net/minecraft/nbt/CompoundTag";
    static final String HL_OWNER = "net/minecraft/core/HolderLookup$Provider";
    static final String HG_OWNER = "net/minecraft/core/HolderGetter$Provider";
    static final String HL_DESC_TYPE = "L" + HL_OWNER + ";";
    static final String HG_DESC_TYPE = "L" + HG_OWNER + ";";

    static final String OLD_UPDATE_TAG_DESC = "(" + HL_DESC_TYPE + ")L" + COMPOUND_TAG_OWNER + ";";
    static final String NEW_UPDATE_TAG_DESC = "(" + HG_DESC_TYPE + ")L" + COMPOUND_TAG_OWNER + ";";
    static final String OLD_WRITE_ITEMS_DESC = "(L" + COMPOUND_TAG_OWNER + ";" + HL_DESC_TYPE + ")L" + COMPOUND_TAG_OWNER + ";";
    static final String NEW_WRITE_ITEMS_DESC = "(L" + COMPOUND_TAG_OWNER + ";" + HG_DESC_TYPE + ")L" + COMPOUND_TAG_OWNER + ";";
    static final String SAVE_ADDITIONAL_DESC = "(Lnet/minecraft/world/level/storage/ValueOutput;)V";
    static final String PKT_DESC_SPECIFIC = "()Lnet/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket;";
    static final String PKT_DESC_GENERIC = "()Lnet/minecraft/network/protocol/Packet;";

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21BeUpdateTagBatch1Patcher <check|apply> <inDir> <outDir> <specFile>");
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
        boolean anyNeedsPatch = false;
        for (String raw : lines) {
            String line = raw.trim();
            if (line.isEmpty()) {
                continue;
            }
            String[] parts = line.split("\\|", -1);
            if (parts.length != 3) {
                System.err.println("PRECOND_FAIL: bad spec line: " + line);
                System.exit(RC_PRECOND_FAIL);
            }
            String rule = parts[0];
            String owner = parts[1];
            String extra = parts[2];
            int rc = processClass(rule, owner, extra, inDir, outDir, apply);
            if (rc == RC_PRECOND_FAIL) {
                System.exit(RC_PRECOND_FAIL);
            }
            if (rc == RC_NEEDS_PATCH) {
                anyNeedsPatch = true;
            }
        }
        System.exit(anyNeedsPatch ? RC_NEEDS_PATCH : RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
                continue;
            }
            list.add(n);
        }
        return list;
    }

    static void updateLvtAndFrames(MethodNode mn) {
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (HL_DESC_TYPE.equals(lv.desc)) {
                    lv.desc = HG_DESC_TYPE;
                }
                if (lv.signature != null && lv.signature.contains(HL_OWNER)) {
                    lv.signature = lv.signature.replace(HL_OWNER, HG_OWNER);
                }
            }
        }
        if (mn.signature != null && mn.signature.contains(HL_OWNER)) {
            mn.signature = mn.signature.replace(HL_OWNER, HG_OWNER);
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.local != null) {
                    for (int i = 0; i < fn.local.size(); i++) {
                        if (HL_OWNER.equals(fn.local.get(i))) {
                            fn.local.set(i, HG_OWNER);
                        }
                    }
                }
                if (fn.stack != null) {
                    for (int i = 0; i < fn.stack.size(); i++) {
                        if (HL_OWNER.equals(fn.stack.get(i))) {
                            fn.stack.set(i, HG_OWNER);
                        }
                    }
                }
            }
        }
    }

    static void writeClass(ClassNode cn, Path outDir, String owner) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path out = outDir.resolve(owner + ".class");
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
    }

    static boolean matchesSimpleSaveBody(MethodNode mn, String expectedOwner, String expectedSaveMethod) {
        List<AbstractInsnNode> ins = realInsns(mn);
        return ins.size() == 4
                && ins.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && ins.get(1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                && ins.get(2) instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                && (expectedOwner.equals(m2.owner) || BLOCK_ENTITY_OWNER.equals(m2.owner))
                && expectedSaveMethod.equals(m2.name)
                && NEW_UPDATE_TAG_DESC.equals(m2.desc)
                && ins.get(3).getOpcode() == Opcodes.ARETURN;
    }

    static boolean matchesPrinterBody(MethodNode mn) {
        boolean foundSuperCall = false;
        boolean foundClientState = false;
        boolean foundPutInt = false;
        int aload1Count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.var == 1) {
                if (v.getOpcode() != Opcodes.ALOAD) {
                    return false;
                }
                aload1Count++;
            } else if (n instanceof MethodInsnNode m) {
                if (m.getOpcode() == Opcodes.INVOKESPECIAL
                        && BLOCK_ENTITY_OWNER.equals(m.owner)
                        && "getUpdateTag".equals(m.name)
                        && NEW_UPDATE_TAG_DESC.equals(m.desc)) {
                    foundSuperCall = true;
                } else if (m.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && COMPOUND_TAG_OWNER.equals(m.owner)
                        && "putInt".equals(m.name)
                        && "(Ljava/lang/String;I)V".equals(m.desc)) {
                    foundPutInt = true;
                }
                if (m.desc.contains(HL_OWNER)) {
                    return false;
                }
            } else if (n instanceof LdcInsnNode ldc && "clientState".equals(ldc.cst)) {
                foundClientState = true;
            }
        }
        return foundSuperCall && foundClientState && foundPutInt && aload1Count == 1;
    }

    static boolean matchesWriteItemsBody(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.var == 2) {
                return false;
            }
            if (n instanceof MethodInsnNode m && m.desc.contains(HL_OWNER)) {
                return false;
            }
        }
        return true;
    }

    static boolean matchesGetUpdateTagWriteItemsBody(MethodNode mn, String owner, String writeItemsDesc) {
        List<AbstractInsnNode> ins = realInsns(mn);
        return ins.size() == 7
                && ins.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && ins.get(1) instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.NEW && COMPOUND_TAG_OWNER.equals(t1.desc)
                && ins.get(2).getOpcode() == Opcodes.DUP
                && ins.get(3) instanceof MethodInsnNode m3 && m3.getOpcode() == Opcodes.INVOKESPECIAL
                && COMPOUND_TAG_OWNER.equals(m3.owner) && "<init>".equals(m3.name) && "()V".equals(m3.desc)
                && ins.get(4) instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ALOAD && v4.var == 1
                && ins.get(5) instanceof MethodInsnNode m5 && m5.getOpcode() == Opcodes.INVOKEVIRTUAL
                && owner.equals(m5.owner) && "writeItems".equals(m5.name) && writeItemsDesc.equals(m5.desc)
                && ins.get(6).getOpcode() == Opcodes.ARETURN;
    }

    static boolean hasOtherWriteItemsCallers(ClassNode cn, String owner, MethodNode skipMethod) {
        for (MethodNode mn : cn.methods) {
            if (mn == skipMethod) {
                continue;
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && owner.equals(m.owner) && "writeItems".equals(m.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    static int processClass(String rule, String owner, String extra, Path inDir, Path outDir, boolean apply) throws Exception {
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

        MethodNode oldTag = findMethod(cn, "getUpdateTag", OLD_UPDATE_TAG_DESC);
        MethodNode newTag = findMethod(cn, "getUpdateTag", NEW_UPDATE_TAG_DESC);

        switch (rule) {
            case "RETYPE_SIMPLE" -> {
                if (oldTag == null && newTag != null) {
                    if (matchesSimpleSaveBody(newTag, owner, extra)) {
                        return RC_OK;
                    }
                    System.err.println("PRECOND_FAIL: unexpected patched getUpdateTag body in " + owner);
                    return RC_PRECOND_FAIL;
                }
                if (oldTag != null && newTag == null) {
                    if (!matchesSimpleSaveBody(oldTag, owner, extra)) {
                        System.err.println("PRECOND_FAIL: unexpected legacy getUpdateTag body in " + owner);
                        return RC_PRECOND_FAIL;
                    }
                    if (!apply) {
                        return RC_NEEDS_PATCH;
                    }
                    oldTag.desc = NEW_UPDATE_TAG_DESC;
                    updateLvtAndFrames(oldTag);
                    writeClass(cn, outDir, owner);
                    return RC_OK;
                }
                System.err.println("PRECOND_FAIL: unexpected getUpdateTag state in " + owner
                        + " old=" + (oldTag != null) + " new=" + (newTag != null));
                return RC_PRECOND_FAIL;
            }
            case "RETYPE_PRINTER" -> {
                if (oldTag == null && newTag != null) {
                    if (matchesPrinterBody(newTag)) {
                        return RC_OK;
                    }
                    System.err.println("PRECOND_FAIL: unexpected patched PrinterBlockEntity.getUpdateTag body");
                    return RC_PRECOND_FAIL;
                }
                if (oldTag != null && newTag == null) {
                    if (!matchesPrinterBody(oldTag)) {
                        System.err.println("PRECOND_FAIL: unexpected legacy PrinterBlockEntity.getUpdateTag body");
                        return RC_PRECOND_FAIL;
                    }
                    if (!apply) {
                        return RC_NEEDS_PATCH;
                    }
                    oldTag.desc = NEW_UPDATE_TAG_DESC;
                    updateLvtAndFrames(oldTag);
                    writeClass(cn, outDir, owner);
                    return RC_OK;
                }
                System.err.println("PRECOND_FAIL: unexpected PrinterBlockEntity.getUpdateTag state");
                return RC_PRECOND_FAIL;
            }
            case "RETYPE_WRITEITEMS" -> {
                MethodNode oldWi = findMethod(cn, "writeItems", OLD_WRITE_ITEMS_DESC);
                MethodNode newWi = findMethod(cn, "writeItems", NEW_WRITE_ITEMS_DESC);
                if (oldTag == null && newTag != null && oldWi == null && newWi != null) {
                    if ((newWi.access & Opcodes.ACC_PRIVATE) != 0
                            && matchesWriteItemsBody(newWi)
                            && matchesGetUpdateTagWriteItemsBody(newTag, owner, NEW_WRITE_ITEMS_DESC)
                            && !hasOtherWriteItemsCallers(cn, owner, newTag)) {
                        return RC_OK;
                    }
                    System.err.println("PRECOND_FAIL: unexpected patched writeItems/getUpdateTag in " + owner);
                    return RC_PRECOND_FAIL;
                }
                if (oldTag != null && newTag == null && oldWi != null && newWi == null) {
                    if ((oldWi.access & Opcodes.ACC_PRIVATE) == 0
                            || !matchesWriteItemsBody(oldWi)
                            || !matchesGetUpdateTagWriteItemsBody(oldTag, owner, OLD_WRITE_ITEMS_DESC)
                            || hasOtherWriteItemsCallers(cn, owner, oldTag)) {
                        System.err.println("PRECOND_FAIL: unexpected legacy writeItems/getUpdateTag in " + owner);
                        return RC_PRECOND_FAIL;
                    }
                    if (!apply) {
                        return RC_NEEDS_PATCH;
                    }
                    oldWi.desc = NEW_WRITE_ITEMS_DESC;
                    updateLvtAndFrames(oldWi);
                    oldTag.desc = NEW_UPDATE_TAG_DESC;
                    for (AbstractInsnNode n = oldTag.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode m
                                && owner.equals(m.owner)
                                && "writeItems".equals(m.name)
                                && OLD_WRITE_ITEMS_DESC.equals(m.desc)) {
                            m.desc = NEW_WRITE_ITEMS_DESC;
                        }
                    }
                    updateLvtAndFrames(oldTag);
                    writeClass(cn, outDir, owner);
                    return RC_OK;
                }
                System.err.println("PRECOND_FAIL: unexpected writeItems/getUpdateTag state in " + owner);
                return RC_PRECOND_FAIL;
            }
            case "ADD_SAVE_CUSTOM" -> {
                if (!extra.equals(cn.superName)) {
                    System.err.println("PRECOND_FAIL: unexpected superName in " + owner
                            + " expected=" + extra + " actual=" + cn.superName);
                    return RC_PRECOND_FAIL;
                }
                if (findMethod(cn, "getUpdatePacket", PKT_DESC_SPECIFIC) == null
                        && findMethod(cn, "getUpdatePacket", PKT_DESC_GENERIC) == null) {
                    System.err.println("PRECOND_FAIL: getUpdatePacket missing in " + owner);
                    return RC_PRECOND_FAIL;
                }
                if (findMethod(cn, "saveAdditional", SAVE_ADDITIONAL_DESC) == null) {
                    System.err.println("PRECOND_FAIL: saveAdditional missing in " + owner);
                    return RC_PRECOND_FAIL;
                }
                if (oldTag != null) {
                    System.err.println("PRECOND_FAIL: unexpected legacy getUpdateTag in " + owner);
                    return RC_PRECOND_FAIL;
                }
                if (newTag != null) {
                    if (matchesSimpleSaveBody(newTag, owner, "saveCustomOnly")) {
                        return RC_OK;
                    }
                    System.err.println("PRECOND_FAIL: unexpected existing getUpdateTag body in " + owner);
                    return RC_PRECOND_FAIL;
                }
                if (!apply) {
                    return RC_NEEDS_PATCH;
                }
                MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getUpdateTag", NEW_UPDATE_TAG_DESC, null, null);
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, owner, "saveCustomOnly", NEW_UPDATE_TAG_DESC, false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(mn);
                writeClass(cn, outDir, owner);
                return RC_OK;
            }
            default -> {
                System.err.println("PRECOND_FAIL: unknown rule " + rule);
                return RC_PRECOND_FAIL;
            }
        }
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
    src = work_dir / "V21BeUpdateTagBatch1Patcher.java"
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
    for key, (rel_path, _) in JAR_SPECS.items():
        if pathlib.Path(rel_path).name == fname:
            return key
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
    matches = []
    for key, (_, specs) in JAR_SPECS.items():
        if any(f"{owner}.class" in names for _, owner, _ in specs):
            matches.append(key)
    if len(matches) == 1:
        return matches[0]
    return None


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

    _, specs = JAR_SPECS[key]
    with tempfile.TemporaryDirectory(prefix=f"be_ut_{key}_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        spec_file = tmp_dir / "spec.txt"
        spec_lines = [f"{rule}|{owner}|{extra}" for rule, owner, extra in specs]
        spec_file.write_text("\n".join(spec_lines) + "\n", encoding="utf-8", newline="\n")

        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for _, owner, _ in specs:
                rel = f"{owner}.class"
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: [{key}] missing entry {rel} in {jar_path}\n")
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))

        cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            [java_bin, "-cp", cp, "V21BeUpdateTagBatch1Patcher", mode, str(in_dir), str(out_dir), str(spec_file)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2

        if check_only:
            return 1 if res.returncode == 1 else 0

        if res.returncode != 0:
            sys.stderr.write(f"PRECOND_FAIL: [{key}] Java patcher exited with {res.returncode}\n")
            return 2

        replacements: dict[str, bytes] = {}
        for _, owner, _ in specs:
            rel = f"{owner}.class"
            patched_file = out_dir / rel
            if patched_file.is_file():
                replacements[rel] = patched_file.read_bytes()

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
        description="Fix MC 26.4 BlockEntity.getUpdateTag(HolderGetter$Provider) across Batch 1 (13 JARs / 41 classes)."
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

    with tempfile.TemporaryDirectory(prefix="be_ut_b1_cls_") as cls_tmp:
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
                rel_path, _ = JAR_SPECS[key]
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
