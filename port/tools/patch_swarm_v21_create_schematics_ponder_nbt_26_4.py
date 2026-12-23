#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Create Schematics, Ponder 3D Scene Loading, and Legacy BlockState NBT Schema
Migration (MC 26.4).

Preserves prior PR #284 (Catnip TemplateMesh/Iris stride), PR #297
(StructureTemplate.load + DefaultSuperRenderTypeBuffer SubmitNodeCollector
bridge), PR #306 (ShadedBlockSbbBuilder translation + PonderSceneRenderer
submit binding + client SchematicItem owner guard + addon render events), and
PR #337 (Ponder/Schematic entityCutout/entityTranslucent RenderType remapping,
negative-determinant winding reversal, BakedModelBuffererImpl, SchematicRenderer
lighting, SchematicPromptScreen Enter confirmation, and 13 model JSON fixes).

Root cause:
  MC 26.4 changed net.minecraft.nbt.NbtUtils.readBlockState / writeBlockState
  from the legacy 1.13-1.21.x BlockState NBT keys ("Name" / "Properties") to
  ("id" / "properties"). When "id" is absent, NbtUtils.readBlockState silently
  returns Blocks.AIR.defaultBlockState() with zero exceptions and zero warnings.

  Vanilla MC 26.4's TemplateSource.readStructure runs
  DataFixTypes.STRUCTURE.updateToCurrentVersion(DataFixers.getDataFixer(), tag,
  NbtUtils.getDataVersion(tag, 500)) before calling StructureTemplate.load.
  However, both PonderSceneRegistry.loadSchematic(InputStream) and
  SchematicItem.loadSchematic(Level, ItemStack) passed the raw CompoundTag
  directly into StructureTemplate.load(HolderGetter, CompoundTag). All 444
  bundled .nbt files in Create-Suite-26.4.jar (DataVersion 2230..3955) and all
  pre-26.4 user schematics use "Name"/"Properties" in palette[] (and in
  entities[].nbt.Contraption.Blocks.Palette[]), so StructureTemplate.load read
  the bounding size (rendering the empty blue schematic box and Ponder shadow)
  while turning every single palette block into Blocks.AIR (0 blocks, 0 BEs,
  0 emitted vertices, 0 log errors).

Fixes (ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  1. SchematicExport (stateless common utility class, zero <clinit>): add static
     oalgo$upgradeStructureTag(CompoundTag), oalgo$normalizePalette(ListTag),
     oalgo$normalizeBlockStateTag(CompoundTag), and
     oalgo$replaceStructureVoid(String, String, CompoundTag).
     oalgo$upgradeStructureTag runs vanilla
     DataFixTypes.STRUCTURE.updateToCurrentVersion when DataVersion < current
     (matching TemplateSource.readStructure) and then normalizes any remaining
     legacy "Name"->"id" / "Properties"->"properties" entries in palette,
     palettes, and entities[].nbt.Contraption.Blocks.Palette.
  2. SchematicItem: invoke SchematicExport.oalgo$upgradeStructureTag immediately
     before StructureTemplate.load in loadSchematic(Level, ItemStack).
  3. PonderSceneRegistry: invoke SchematicExport.oalgo$upgradeStructureTag
     immediately before StructureTemplate.load in loadSchematic(InputStream).
  4. NbtUtilsMixin (Railways @Mixin(NbtUtils.class) @Inject("readBlockState" HEAD)):
     add self-contained private static oalgo$normalizeBlockStateTag(CompoundTag)
     and call it before returning from railways$upgradeBlocks so every direct
     NbtUtils.readBlockState caller (Contraptions, Copycats, WaterWheels,
     Brackets, FramedBlocks, LaunchedItems, Railways buffers/bogeys/tracks)
     transparently reads legacy "Name"/"Properties" BlockState tags too.
  5. SchematicAndQuillItem.lambda$replaceStructureVoidWithAir$0: replace broken
     `tag.contains("Name") && tag.getString("Name").equals(structureVoidId)`
     (wrong key + Optional.equals(String) always false) with a delegation to
     SchematicExport.oalgo$replaceStructureVoid (handles both "id" and "Name").

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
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

TARGET_CLASSES = (
    "com/simibubi/create/content/schematics/SchematicExport.class",
    "com/simibubi/create/content/schematics/SchematicItem.class",
    "net/createmod/ponder/impl/client/registration/PonderSceneRegistry.class",
    "com/railwayteam/railways/mixin/NbtUtilsMixin.class",
    "com/simibubi/create/content/schematics/SchematicAndQuillItem.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreateSchematicsPonderNbtPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SCHEM_EXPORT_REL = "com/simibubi/create/content/schematics/SchematicExport.class";
    static final String SCHEM_EXPORT_OWNER = "com/simibubi/create/content/schematics/SchematicExport";

    static final String SCHEM_ITEM_REL = "com/simibubi/create/content/schematics/SchematicItem.class";

    static final String PONDER_REG_REL = "net/createmod/ponder/impl/client/registration/PonderSceneRegistry.class";

    static final String NBT_MIXIN_REL = "com/railwayteam/railways/mixin/NbtUtilsMixin.class";
    static final String NBT_MIXIN_OWNER = "com/railwayteam/railways/mixin/NbtUtilsMixin";

    static final String QUILL_REL = "com/simibubi/create/content/schematics/SchematicAndQuillItem.class";

    static final String ST_OWNER = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
    static final String ST_LOAD_DESC = "(Lnet/minecraft/core/HolderGetter;Lnet/minecraft/nbt/CompoundTag;)L" + ST_OWNER + ";";
    static final String CT_OWNER = "net/minecraft/nbt/CompoundTag";
    static final String LT_OWNER = "net/minecraft/nbt/ListTag";
    static final String TAG_OWNER = "net/minecraft/nbt/Tag";
    static final String NBT_UTILS_OWNER = "net/minecraft/nbt/NbtUtils";
    static final String SHARED_CONST_OWNER = "net/minecraft/SharedConstants";
    static final String WORLD_VER_OWNER = "net/minecraft/WorldVersion";
    static final String DATA_VER_OWNER = "net/minecraft/world/level/storage/DataVersion";
    static final String DFT_OWNER = "net/minecraft/util/datafix/DataFixTypes";
    static final String DFS_OWNER = "net/minecraft/util/datafix/DataFixers";
    static final String DF_OWNER = "com/mojang/datafixers/DataFixer";

    static final String M_UPGRADE_STRUCT = "oalgo$upgradeStructureTag";
    static final String M_UPGRADE_STRUCT_DESC = "(L" + CT_OWNER + ";)L" + CT_OWNER + ";";
    static final String M_NORM_PALETTE = "oalgo$normalizePalette";
    static final String M_NORM_PALETTE_DESC = "(L" + LT_OWNER + ";)V";
    static final String M_NORM_STATE = "oalgo$normalizeBlockStateTag";
    static final String M_NORM_STATE_DESC = "(L" + CT_OWNER + ";)V";
    static final String M_REPLACE_VOID = "oalgo$replaceStructureVoid";
    static final String M_REPLACE_VOID_DESC = "(Ljava/lang/String;Ljava/lang/String;L" + CT_OWNER + ";)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21CreateSchematicsPonderNbtPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int[] statuses = new int[5];
        statuses[0] = patchSchematicExport(inDir, outDir, checkOnly);
        statuses[1] = patchSchematicItem(inDir, outDir, checkOnly);
        statuses[2] = patchPonderSceneRegistry(inDir, outDir, checkOnly);
        statuses[3] = patchNbtUtilsMixin(inDir, outDir, checkOnly);
        statuses[4] = patchSchematicAndQuillItem(inDir, outDir, checkOnly);

        boolean allOk = true;
        for (int i = 0; i < statuses.length; i++) {
            if (statuses[i] == RC_PRECOND_FAIL) {
                System.err.println("PRECOND_FAIL: step " + i + " failed");
                System.exit(RC_PRECOND_FAIL);
            }
            if (statuses[i] != RC_OK) {
                allOk = false;
            }
        }
        if (checkOnly) {
            if (allOk) {
                System.out.println("CHECK_OK: all 5 Create/Ponder/Railways NBT schema classes already patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: statuses=" + Arrays.toString(statuses));
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static ClassNode readClass(Path p, ClassReader[] crOut) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        if (crOut != null) crOut[0] = cr;
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static MethodNode buildNormalizeBlockStateTag(int access) {
        MethodNode mn = new MethodNode(access, M_NORM_STATE, M_NORM_STATE_DESC, null, null);
        InsnList insns = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lProps = new LabelNode();
        LabelNode lDone = new LabelNode();

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lNotNull);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("id"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "contains", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lProps));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("Name"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "contains", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lProps));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("Name"));
        insns.add(new LdcInsnNode(""));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lProps));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("id"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", false));

        insns.add(lProps);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("properties"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "contains", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("Properties"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "contains", "(Ljava/lang/String;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("Properties"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + CT_OWNER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("properties"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "put", "(Ljava/lang/String;L" + TAG_OWNER + ";)L" + TAG_OWNER + ";", false));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lDone);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildNormalizePalette() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, M_NORM_PALETTE, M_NORM_PALETTE_DESC, null, null);
        InsnList insns = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lStart = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lStart));

        insns.add(lRet);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { LT_OWNER }, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lStart);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { LT_OWNER }, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "size", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));

        insns.add(lLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { LT_OWNER, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "getCompoundOrEmpty", "(I)L" + CT_OWNER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_NORM_STATE, M_NORM_STATE_DESC, false));
        insns.add(new IincInsnNode(1, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { LT_OWNER }, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodNode buildUpgradeStructureTag() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_UPGRADE_STRUCT, M_UPGRADE_STRUCT_DESC, null, null);
        InsnList insns = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterTry = new LabelNode();
        LabelNode lPalLoop = new LabelNode();
        LabelNode lPalDone = new LabelNode();
        LabelNode lEntLoop = new LabelNode();
        LabelNode lEntDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lTryStart));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ARETURN));

        insns.add(lTryStart);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new IntInsnNode(Opcodes.SIPUSH, 500));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NBT_UTILS_OWNER, "getDataVersion", "(L" + CT_OWNER + ";I)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SHARED_CONST_OWNER, "getCurrentVersion", "()L" + WORLD_VER_OWNER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WORLD_VER_OWNER, "dataVersion", "()L" + DATA_VER_OWNER + ";", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DATA_VER_OWNER, "version", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lTryEnd));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, DFT_OWNER, "STRUCTURE", "L" + DFT_OWNER + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DFS_OWNER, "getDataFixer", "()L" + DF_OWNER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, DFT_OWNER, "updateToCurrentVersion",
            "(L" + DF_OWNER + ";L" + CT_OWNER + ";I)L" + CT_OWNER + ";", false
        ));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 0));

        insns.add(lTryEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterTry));

        insns.add(lCatch);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 1, new Object[] { "java/lang/Throwable" }));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lAfterTry);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("palette"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getListOrEmpty", "(Ljava/lang/String;)L" + LT_OWNER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_NORM_PALETTE, M_NORM_PALETTE_DESC, false));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("palettes"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getListOrEmpty", "(Ljava/lang/String;)L" + LT_OWNER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "size", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));

        insns.add(lPalLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { CT_OWNER, LT_OWNER, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPalDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "getListOrEmpty", "(I)L" + LT_OWNER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_NORM_PALETTE, M_NORM_PALETTE_DESC, false));
        insns.add(new IincInsnNode(2, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lPalLoop));

        insns.add(lPalDone);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new LdcInsnNode("entities"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getListOrEmpty", "(Ljava/lang/String;)L" + LT_OWNER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "size", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));

        insns.add(lEntLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] { CT_OWNER, LT_OWNER, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEntDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LT_OWNER, "getCompoundOrEmpty", "(I)L" + CT_OWNER + ";", false));
        insns.add(new LdcInsnNode("nbt"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + CT_OWNER + ";", false));
        insns.add(new LdcInsnNode("Contraption"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + CT_OWNER + ";", false));
        insns.add(new LdcInsnNode("Blocks"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getCompoundOrEmpty", "(Ljava/lang/String;)L" + CT_OWNER + ";", false));
        insns.add(new LdcInsnNode("Palette"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getListOrEmpty", "(Ljava/lang/String;)L" + LT_OWNER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_NORM_PALETTE, M_NORM_PALETTE_DESC, false));
        insns.add(new IincInsnNode(2, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lEntLoop));

        insns.add(lEntDone);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] { CT_OWNER }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static MethodNode buildReplaceStructureVoid() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_REPLACE_VOID, M_REPLACE_VOID_DESC, null, null);
        InsnList insns = mn.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lCheckName = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] locals = new Object[] { "java/lang/String", "java/lang/String", CT_OWNER };

        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lNotNull);
        insns.add(new FrameNode(Opcodes.F_FULL, 3, locals, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new LdcInsnNode("id"));
        insns.add(new LdcInsnNode(""));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCheckName));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new LdcInsnNode("id"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", false));

        insns.add(lCheckName);
        insns.add(new FrameNode(Opcodes.F_FULL, 3, locals, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new LdcInsnNode("Name"));
        insns.add(new LdcInsnNode(""));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "getStringOr", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new LdcInsnNode("Name"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CT_OWNER, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", false));

        insns.add(lDone);
        insns.add(new FrameNode(Opcodes.F_FULL, 3, locals, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static MethodInsnNode findUniqueStructureLoad(MethodNode mn, int expectedStoreSlot, String label) {
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && ST_OWNER.equals(mi.owner)
                && "load".equals(mi.name)
                && ST_LOAD_DESC.equals(mi.desc)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 1) {
            System.err.println("PRECOND_FAIL: " + label + " expected 1 StructureTemplate.load call, found " + calls.size());
            return null;
        }
        MethodInsnNode call = calls.get(0);
        AbstractInsnNode next = nextRealInsn(call);
        if (!(next instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == expectedStoreSlot)) {
            System.err.println("PRECOND_FAIL: " + label + " StructureTemplate.load not followed by ASTORE " + expectedStoreSlot);
            return null;
        }
        return call;
    }

    static boolean isUpgradeCall(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKESTATIC
            && SCHEM_EXPORT_OWNER.equals(mi.owner)
            && M_UPGRADE_STRUCT.equals(mi.name)
            && M_UPGRADE_STRUCT_DESC.equals(mi.desc);
    }

    // 1. SchematicExport
    static int patchSchematicExport(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SCHEM_EXPORT_REL), crBox);
        if (findMethod(cn, "saveSchematic", "(Ljava/nio/file/Path;Ljava/lang/String;ZLnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Lcom/simibubi/create/content/schematics/SchematicExport$SchematicExportResult;") == null) {
            System.err.println("PRECOND_FAIL: missing SchematicExport.saveSchematic");
            return RC_PRECOND_FAIL;
        }
        int present = 0;
        if (findMethod(cn, M_UPGRADE_STRUCT, M_UPGRADE_STRUCT_DESC) != null) present++;
        if (findMethod(cn, M_NORM_PALETTE, M_NORM_PALETTE_DESC) != null) present++;
        if (findMethod(cn, M_NORM_STATE, M_NORM_STATE_DESC) != null) present++;
        if (findMethod(cn, M_REPLACE_VOID, M_REPLACE_VOID_DESC) != null) present++;
        if (present == 4) return RC_OK;
        if (present != 0) {
            System.err.println("PRECOND_FAIL: SchematicExport partial helper state present=" + present);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        cn.methods.add(buildNormalizeBlockStateTag(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC));
        cn.methods.add(buildNormalizePalette());
        cn.methods.add(buildUpgradeStructureTag());
        cn.methods.add(buildReplaceStructureVoid());
        writeClass(outDir, SCHEM_EXPORT_REL, crBox[0], cn);
        return RC_OK;
    }

    // 2. SchematicItem
    static int patchSchematicItem(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SCHEM_ITEM_REL), crBox);
        MethodNode mn = findMethod(
            cn, "loadSchematic",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)L" + ST_OWNER + ";"
        );
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing SchematicItem.loadSchematic");
            return RC_PRECOND_FAIL;
        }
        MethodInsnNode loadCall = findUniqueStructureLoad(mn, 2, "SchematicItem.loadSchematic");
        if (loadCall == null) return RC_PRECOND_FAIL;

        if (isUpgradeCall(prevRealInsn(loadCall))) return RC_OK;
        if (checkOnly) return RC_NEEDS_PATCH;

        mn.instructions.insertBefore(
            loadCall,
            new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_UPGRADE_STRUCT, M_UPGRADE_STRUCT_DESC, false)
        );
        writeClass(outDir, SCHEM_ITEM_REL, crBox[0], cn);
        return RC_OK;
    }

    // 3. PonderSceneRegistry
    static int patchPonderSceneRegistry(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(PONDER_REG_REL), crBox);
        MethodNode mn = findMethod(cn, "loadSchematic", "(Ljava/io/InputStream;)L" + ST_OWNER + ";");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing PonderSceneRegistry.loadSchematic(InputStream)");
            return RC_PRECOND_FAIL;
        }
        MethodInsnNode loadCall = findUniqueStructureLoad(mn, 1, "PonderSceneRegistry.loadSchematic");
        if (loadCall == null) return RC_PRECOND_FAIL;

        if (isUpgradeCall(prevRealInsn(loadCall))) return RC_OK;
        if (checkOnly) return RC_NEEDS_PATCH;

        mn.instructions.insertBefore(
            loadCall,
            new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_UPGRADE_STRUCT, M_UPGRADE_STRUCT_DESC, false)
        );
        writeClass(outDir, PONDER_REG_REL, crBox[0], cn);
        return RC_OK;
    }

    // 4. Railways NbtUtilsMixin
    static int patchNbtUtilsMixin(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(NBT_MIXIN_REL), crBox);
        MethodNode mn = findMethod(
            cn, "railways$upgradeBlocks",
            "(Lnet/minecraft/core/HolderGetter;L" + CT_OWNER + ";Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V"
        );
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing NbtUtilsMixin.railways$upgradeBlocks");
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn.getOpcode() == Opcodes.RETURN) returns.add(insn);
        }
        if (returns.size() != 1) {
            System.err.println("PRECOND_FAIL: NbtUtilsMixin.railways$upgradeBlocks expected 1 RETURN, found " + returns.size());
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode retInsn = returns.get(0);
        AbstractInsnNode prev = prevRealInsn(retInsn);
        boolean hasHelper = findMethod(cn, M_NORM_STATE, M_NORM_STATE_DESC) != null;
        boolean hasHook = prev instanceof MethodInsnNode mi
            && mi.getOpcode() == Opcodes.INVOKESTATIC
            && NBT_MIXIN_OWNER.equals(mi.owner)
            && M_NORM_STATE.equals(mi.name)
            && M_NORM_STATE_DESC.equals(mi.desc);
        if (hasHelper && hasHook) return RC_OK;
        if (hasHelper != hasHook) {
            System.err.println("PRECOND_FAIL: NbtUtilsMixin partial patch state helper=" + hasHelper + " hook=" + hasHook);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        cn.methods.add(buildNormalizeBlockStateTag(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC));
        InsnList patch = new InsnList();
        patch.add(new VarInsnNode(Opcodes.ALOAD, 1));
        patch.add(new MethodInsnNode(Opcodes.INVOKESTATIC, NBT_MIXIN_OWNER, M_NORM_STATE, M_NORM_STATE_DESC, false));
        mn.instructions.insertBefore(retInsn, patch);
        writeClass(outDir, NBT_MIXIN_REL, crBox[0], cn);
        return RC_OK;
    }

    // 5. SchematicAndQuillItem.lambda$replaceStructureVoidWithAir$0
    static int patchSchematicAndQuillItem(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(QUILL_REL), crBox);
        MethodNode mn = findMethod(
            cn, "lambda$replaceStructureVoidWithAir$0",
            M_REPLACE_VOID_DESC
        );
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing SchematicAndQuillItem.lambda$replaceStructureVoidWithAir$0");
            return RC_PRECOND_FAIL;
        }
        boolean hasLegacyGetString = false;
        boolean hasDelegation = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi) {
                if (CT_OWNER.equals(mi.owner) && "getString".equals(mi.name) && "(Ljava/lang/String;)Ljava/util/Optional;".equals(mi.desc)) {
                    hasLegacyGetString = true;
                }
                if (SCHEM_EXPORT_OWNER.equals(mi.owner) && M_REPLACE_VOID.equals(mi.name) && M_REPLACE_VOID_DESC.equals(mi.desc)) {
                    hasDelegation = true;
                }
            }
        }
        if (!hasLegacyGetString && hasDelegation) return RC_OK;
        if (!hasLegacyGetString) {
            System.err.println("PRECOND_FAIL: SchematicAndQuillItem.lambda$replaceStructureVoidWithAir$0 unexpected body");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_EXPORT_OWNER, M_REPLACE_VOID, M_REPLACE_VOID_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        writeClass(outDir, QUILL_REL, crBox[0], cn);
        return RC_OK;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21CreateSchematicsPonderNbtPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch Create-Suite-26.4.jar for MC 26.4 StructureTemplate/BlockState NBT schema migration."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_create_nbt_schema_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21CreateSchematicsPonderNbtPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode
        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(
                f"PATCHED {len(replacements)} classes -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
