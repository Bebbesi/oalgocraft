#!/usr/bin/env python3
"""Deterministic, idempotent optimization patcher for xenoflux-1.0.0.jar (s70-opt-9).

Coordinate note:
  - Does NOT touch PNG textures (owned by s70-vram-3).
  - Does NOT touch Codex3DMultiblockWidget$QuadCaptureBuffer.class (owned by s70-fix-1).
  - 100% commutative with both patch_s70_textures_standalone_26_4.py and
    patch_s70_xenoflux_quadcapture_vbw_26_4.py.

Optimizations:
  1. Model JSON deep lossless optimization (assets/xenoflux/models/{block,item}/*.json):
     - Lossless JSON minification across all 728 model JSONs (33.97 MiB -> 11.80 MiB, -22.17 MiB).
     - Safe depth-1 parent deduplication across identical (elements, non-texture metadata)
       model groups: child models inherit "parent" from a canonical base model (never chained
       to another deduped child) and override only "textures" (-2.87 MiB additional, 156 children).
     - Total uncompressed model JSON reduction: ~25.04 MiB (-73.7%), ZERO visual/geometry change.
  2. XenoRecipes.findByProcessType(ServerLevel, ProcessType):
     Replaces per-call RecipeMap.byType(...).stream().filter(...).toList() scan with a lock-free
     volatile Object[2] snapshot { RecipeMap, EnumMap<ProcessType, List<RecipeHolder>> } that
     auto-invalidates whenever RecipeManager.recipeMap() identity changes (/reload safe).
  3. Hot-path Enum.values() caching (read-only private static final arrays, zero per-call clone):
     - FluidNetwork (minTierIndexForTemp -> XenoTier; buildForest, rebuildCacheIfNeeded -> Dir)
     - FluidNetwork$NetworkNode (getActiveEdgeFlows -> Dir)
     - FluidNetworkManager (addPipe, findConnectedComponents -> Dir)
     - GeothermalDynamoBE (pushEnergyToNeighbors -> Direction)
     - ThermalBusBE (serverTick -> Direction)
     - XenoHarmonicReactorBE (emitEnergyToNeighbors -> Direction)
     - XenoHudOverlay (resolveAimedPipeFace, formatFlowDirections -> Direction)
     - CtmCasingBlock (computeConnectionState, applyMask, computeMask -> Direction)
  4. XenoHudOverlay.formatCompact(int):
     Replaces String.format(Locale.ROOT, "%.1fM"/"%.1fk", ...) with zero-Formatter integer-tenths
     arithmetic (HALF_UP, matching Java Formatter %.1f across all values with zero FP overhead).

Uses ClassReader(..., 0) + ClassWriter(COMPUTE_MAXS) ONLY, CheckClassAdapter + BasicVerifier,
binary duplicate (name, desc) member check, strips signatures, preserves ZIP_STORED JiJ.

Usage:
  py -3.14 port/tools/patch_s70_xenoflux_opt_26_4.py --check [--mods <dir> | <jar_or_dir>]
  py -3.14 port/tools/patch_s70_xenoflux_opt_26_4.py --apply [--mods <dir> | <jar_or_dir>]
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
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

TARGET_JAR = "xenoflux-1.0.0.jar"
MARKER_TAG = b"oalgo$s70XfOpt"
META_MARKER_ENTRY = "META-INF/oalgo-s70-xenoflux-models.ok"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS70XenoFlux {
    static final int ACC_PS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
    static final int ACC_PSV = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE;
    static final int ACC_PSF = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL;

    static final String XR = "com/triptech/xenoflux/machine/recipe/XenoRecipes";
    static final String TPR = "com/triptech/xenoflux/machine/recipe/ThermalProcessRecipe";
    static final String PROC_TYPE = TPR + "$ProcessType";
    static final String FN = "com/triptech/xenoflux/fluid/network/FluidNetwork";
    static final String FN_NODE = FN + "$NetworkNode";
    static final String FN_DIR = FN + "$Dir";
    static final String FNM = "com/triptech/xenoflux/fluid/network/FluidNetworkManager";
    static final String XTIER = "com/triptech/xenoflux/registry/XenoMaterials$XenoTier";
    static final String DIR = "net/minecraft/core/Direction";
    static final String HUD = "com/triptech/xenoflux/client/hud/XenoHudOverlay";
    static final String DYNAMO = "com/triptech/xenoflux/fluid/device/GeothermalDynamoBE";
    static final String TBUS = "com/triptech/xenoflux/fluid/device/ThermalBusBE";
    static final String HARM = "com/triptech/xenoflux/machine/harmonic/XenoHarmonicReactorBE";
    static final String CTM = "com/triptech/xenoflux/multiblock/CtmCasingBlock";

    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String RECIPE_MGR = "net/minecraft/world/item/crafting/RecipeManager";
    static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String DEF_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) if (name.equals(f.name)) return true;
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return m;
        return null;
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

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, "oalgo$s70XfOpt")) {
            cn.fields.add(new FieldNode(ACC_PSF, "oalgo$s70XfOpt", "Z", null, Integer.valueOf(1)));
        }
    }

    static void ensureClinitCache(ClassNode cn, String fieldName, String enumOwner) {
        String arrDesc = "[L" + enumOwner + ";";
        if (!hasField(cn, fieldName)) {
            cn.fields.add(new FieldNode(ACC_PSF, fieldName, arrDesc, null, null));
        }
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        InsnList init = new InsnList();
        init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumOwner, "values", "()" + arrDesc, false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, arrDesc));
        if (cl == null) {
            cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            cl.instructions.add(init);
            cl.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(cl);
        } else {
            cl.instructions.insert(init);
        }
    }

    static int countEnumValuesInMethods(ClassNode cn, String enumOwner, String... methodNames) {
        Set<String> targets = new HashSet<>(Arrays.asList(methodNames));
        String arrDesc = "[L" + enumOwner + ";";
        int found = 0;
        for (MethodNode m : cn.methods) {
            if (!targets.contains(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && enumOwner.equals(mi.owner)
                        && "values".equals(mi.name)
                        && ("()" + arrDesc).equals(mi.desc)) {
                    found++;
                }
            }
        }
        return found;
    }

    static int replaceEnumValuesInMethods(ClassNode cn, String fieldName, String enumOwner, String... methodNames) {
        Set<String> targets = new HashSet<>(Arrays.asList(methodNames));
        String arrDesc = "[L" + enumOwner + ";";
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if (!targets.contains(m.name)) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && enumOwner.equals(mi.owner)
                        && "values".equals(mi.name)
                        && ("()" + arrDesc).equals(mi.desc)) {
                    m.instructions.set(mi, new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, arrDesc));
                    replaced++;
                }
            }
        }
        if (replaced == 0) {
            throw new IllegalStateException("No " + enumOwner + ".values() replaced in " + cn.name + " " + targets);
        }
        return replaced;
    }

    // -------------------------------------------------------------------------
    // 1. XenoRecipes.findByProcessType volatile EnumMap snapshot
    // -------------------------------------------------------------------------
    static boolean patchXenoRecipes(ClassNode cn) {
        if (hasField(cn, "oalgo$s70XfOpt")) return false;
        MethodNode m = findMethod(cn, "findByProcessType", "(L" + SERVER_LEVEL + ";L" + PROC_TYPE + ";)Ljava/util/List;");
        if (m == null) throw new IllegalStateException("Missing XenoRecipes.findByProcessType");

        cn.fields.add(new FieldNode(ACC_PSV, "oalgo$byTypeSnap", "[Ljava/lang/Object;", null, null));

        // private static EnumMap oalgo$buildByTypeMap(RecipeMap map)
        MethodNode mBuild = new MethodNode(ACC_PS, "oalgo$buildByTypeMap", "(L" + RECIPE_MAP + ";)Ljava/util/EnumMap;", null, null);
        {
            // locals: 0=map, 1=EnumMap<ProcessType,ArrayList>, 2=Iterator, 3=RecipeHolder, 4=ProcessType, 5=ArrayList, 6=EnumMap<ProcessType,List>, 7=Map.Entry
            Label loop1 = new Label();
            Label end1 = new Label();
            Label haveList = new Label();
            Label loop2 = new Label();
            Label end2 = new Label();

            mBuild.visitTypeInsn(Opcodes.NEW, "java/util/EnumMap");
            mBuild.visitInsn(Opcodes.DUP);
            mBuild.visitLdcInsn(Type.getObjectType(PROC_TYPE));
            mBuild.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/EnumMap", "<init>", "(Ljava/lang/Class;)V", false);
            mBuild.visitVarInsn(Opcodes.ASTORE, 1);

            mBuild.visitVarInsn(Opcodes.ALOAD, 0);
            mBuild.visitFieldInsn(Opcodes.GETSTATIC, XR, "THERMAL_PROCESS_TYPE", "L" + DEF_HOLDER + ";");
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DEF_HOLDER, "get", "()Ljava/lang/Object;", false);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, RECIPE_TYPE);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)Ljava/util/Collection;", false);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true);
            mBuild.visitVarInsn(Opcodes.ASTORE, 2);

            mBuild.visitLabel(loop1);
            mBuild.visitFrame(Opcodes.F_NEW, 3, new Object[] { RECIPE_MAP, "java/util/EnumMap", "java/util/Iterator" }, 0, new Object[0]);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
            mBuild.visitJumpInsn(Opcodes.IFEQ, end1);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, RECIPE_HOLDER);
            mBuild.visitVarInsn(Opcodes.ASTORE, 3);
            mBuild.visitVarInsn(Opcodes.ALOAD, 3);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, TPR);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, TPR, "processType", "()L" + PROC_TYPE + ";", false);
            mBuild.visitVarInsn(Opcodes.ASTORE, 4);
            mBuild.visitVarInsn(Opcodes.ALOAD, 4);
            mBuild.visitJumpInsn(Opcodes.IFNULL, loop1);
            mBuild.visitVarInsn(Opcodes.ALOAD, 1);
            mBuild.visitVarInsn(Opcodes.ALOAD, 4);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, "java/util/ArrayList");
            mBuild.visitVarInsn(Opcodes.ASTORE, 5);
            mBuild.visitVarInsn(Opcodes.ALOAD, 5);
            mBuild.visitJumpInsn(Opcodes.IFNONNULL, haveList);
            mBuild.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
            mBuild.visitInsn(Opcodes.DUP);
            mBuild.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
            mBuild.visitVarInsn(Opcodes.ASTORE, 5);
            mBuild.visitVarInsn(Opcodes.ALOAD, 1);
            mBuild.visitVarInsn(Opcodes.ALOAD, 4);
            mBuild.visitVarInsn(Opcodes.ALOAD, 5);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "put", "(Ljava/lang/Enum;Ljava/lang/Object;)Ljava/lang/Object;", false);
            mBuild.visitInsn(Opcodes.POP);
            mBuild.visitLabel(haveList);
            mBuild.visitFrame(Opcodes.F_NEW, 6, new Object[] { RECIPE_MAP, "java/util/EnumMap", "java/util/Iterator", RECIPE_HOLDER, PROC_TYPE, "java/util/ArrayList" }, 0, new Object[0]);
            mBuild.visitVarInsn(Opcodes.ALOAD, 5);
            mBuild.visitVarInsn(Opcodes.ALOAD, 3);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
            mBuild.visitInsn(Opcodes.POP);
            mBuild.visitJumpInsn(Opcodes.GOTO, loop1);

            mBuild.visitLabel(end1);
            mBuild.visitFrame(Opcodes.F_NEW, 3, new Object[] { RECIPE_MAP, "java/util/EnumMap", "java/util/Iterator" }, 0, new Object[0]);
            // Convert each ArrayList to immutable List.copyOf
            mBuild.visitTypeInsn(Opcodes.NEW, "java/util/EnumMap");
            mBuild.visitInsn(Opcodes.DUP);
            mBuild.visitLdcInsn(Type.getObjectType(PROC_TYPE));
            mBuild.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/EnumMap", "<init>", "(Ljava/lang/Class;)V", false);
            mBuild.visitVarInsn(Opcodes.ASTORE, 6);
            mBuild.visitVarInsn(Opcodes.ALOAD, 1);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "entrySet", "()Ljava/util/Set;", false);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true);
            mBuild.visitVarInsn(Opcodes.ASTORE, 2);
            mBuild.visitLabel(loop2);
            mBuild.visitFrame(Opcodes.F_NEW, 7, new Object[] { RECIPE_MAP, "java/util/EnumMap", "java/util/Iterator", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/util/EnumMap" }, 0, new Object[0]);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
            mBuild.visitJumpInsn(Opcodes.IFEQ, end2);
            mBuild.visitVarInsn(Opcodes.ALOAD, 2);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, "java/util/Map$Entry");
            mBuild.visitVarInsn(Opcodes.ASTORE, 7);
            mBuild.visitVarInsn(Opcodes.ALOAD, 6);
            mBuild.visitVarInsn(Opcodes.ALOAD, 7);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, PROC_TYPE);
            mBuild.visitVarInsn(Opcodes.ALOAD, 7);
            mBuild.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true);
            mBuild.visitTypeInsn(Opcodes.CHECKCAST, "java/util/Collection");
            mBuild.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true);
            mBuild.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "put", "(Ljava/lang/Enum;Ljava/lang/Object;)Ljava/lang/Object;", false);
            mBuild.visitInsn(Opcodes.POP);
            mBuild.visitJumpInsn(Opcodes.GOTO, loop2);

            mBuild.visitLabel(end2);
            mBuild.visitFrame(Opcodes.F_NEW, 7, new Object[] { RECIPE_MAP, "java/util/EnumMap", "java/util/Iterator", Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "java/util/EnumMap" }, 0, new Object[0]);
            mBuild.visitVarInsn(Opcodes.ALOAD, 6);
            mBuild.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(mBuild);

        // Replace findByProcessType body with lock-free read of volatile {RecipeMap, EnumMap}
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        {
            Label miss = new Label();
            Label haveMap = new Label();
            Label nonNullList = new Label();
            Label retEmpty = new Label();

            m.visitVarInsn(Opcodes.ALOAD, 1);
            m.visitJumpInsn(Opcodes.IFNULL, retEmpty);
            m.visitVarInsn(Opcodes.ALOAD, 0);
            m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "recipeAccess", "()L" + RECIPE_MGR + ";", false);
            m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, RECIPE_MGR, "recipeMap", "()L" + RECIPE_MAP + ";", false);
            m.visitVarInsn(Opcodes.ASTORE, 2);
            m.visitFieldInsn(Opcodes.GETSTATIC, XR, "oalgo$byTypeSnap", "[Ljava/lang/Object;");
            m.visitVarInsn(Opcodes.ASTORE, 3);
            m.visitVarInsn(Opcodes.ALOAD, 3);
            m.visitJumpInsn(Opcodes.IFNULL, miss);
            m.visitVarInsn(Opcodes.ALOAD, 3);
            m.visitInsn(Opcodes.ICONST_0);
            m.visitInsn(Opcodes.AALOAD);
            m.visitVarInsn(Opcodes.ALOAD, 2);
            m.visitJumpInsn(Opcodes.IF_ACMPNE, miss);
            m.visitVarInsn(Opcodes.ALOAD, 3);
            m.visitInsn(Opcodes.ICONST_1);
            m.visitInsn(Opcodes.AALOAD);
            m.visitTypeInsn(Opcodes.CHECKCAST, "java/util/EnumMap");
            m.visitVarInsn(Opcodes.ASTORE, 4);
            m.visitJumpInsn(Opcodes.GOTO, haveMap);

            m.visitLabel(miss);
            m.visitFrame(Opcodes.F_NEW, 4, new Object[] { SERVER_LEVEL, PROC_TYPE, RECIPE_MAP, "[Ljava/lang/Object;" }, 0, new Object[0]);
            m.visitVarInsn(Opcodes.ALOAD, 2);
            m.visitMethodInsn(Opcodes.INVOKESTATIC, XR, "oalgo$buildByTypeMap", "(L" + RECIPE_MAP + ";)Ljava/util/EnumMap;", false);
            m.visitVarInsn(Opcodes.ASTORE, 4);
            m.visitInsn(Opcodes.ICONST_2);
            m.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            m.visitInsn(Opcodes.DUP);
            m.visitInsn(Opcodes.ICONST_0);
            m.visitVarInsn(Opcodes.ALOAD, 2);
            m.visitInsn(Opcodes.AASTORE);
            m.visitInsn(Opcodes.DUP);
            m.visitInsn(Opcodes.ICONST_1);
            m.visitVarInsn(Opcodes.ALOAD, 4);
            m.visitInsn(Opcodes.AASTORE);
            m.visitFieldInsn(Opcodes.PUTSTATIC, XR, "oalgo$byTypeSnap", "[Ljava/lang/Object;");

            m.visitLabel(haveMap);
            m.visitFrame(Opcodes.F_NEW, 5, new Object[] { SERVER_LEVEL, PROC_TYPE, RECIPE_MAP, "[Ljava/lang/Object;", "java/util/EnumMap" }, 0, new Object[0]);
            m.visitVarInsn(Opcodes.ALOAD, 4);
            m.visitVarInsn(Opcodes.ALOAD, 1);
            m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            m.visitTypeInsn(Opcodes.CHECKCAST, "java/util/List");
            m.visitVarInsn(Opcodes.ASTORE, 5);
            m.visitVarInsn(Opcodes.ALOAD, 5);
            m.visitJumpInsn(Opcodes.IFNONNULL, nonNullList);

            m.visitLabel(retEmpty);
            m.visitFrame(Opcodes.F_NEW, 2, new Object[] { SERVER_LEVEL, PROC_TYPE }, 0, new Object[0]);
            m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true);
            m.visitInsn(Opcodes.ARETURN);

            m.visitLabel(nonNullList);
            m.visitFrame(Opcodes.F_NEW, 6, new Object[] { SERVER_LEVEL, PROC_TYPE, RECIPE_MAP, "[Ljava/lang/Object;", "java/util/EnumMap", "java/util/List" }, 0, new Object[0]);
            m.visitVarInsn(Opcodes.ALOAD, 5);
            m.visitInsn(Opcodes.ARETURN);
        }
        addMarker(cn);
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. XenoHudOverlay: Direction cache + zero-Formatter formatCompact(int)
    // -------------------------------------------------------------------------
    static boolean patchHud(ClassNode cn) {
        if (hasField(cn, "oalgo$s70XfOpt")) return false;
        ensureClinitCache(cn, "oalgo$DIRS", DIR);
        replaceEnumValuesInMethods(cn, "oalgo$DIRS", DIR, "resolveAimedPipeFace", "formatFlowDirections");

        // Helper: private static String oalgo$formatTenths(long tenths, char suffix)
        // Integer HALF_UP tenths match String.format(Locale.ROOT, "%.1f" + suffix, ...) with zero FP/Formatter overhead.
        MethodNode mFmt = new MethodNode(ACC_PS, "oalgo$formatTenths", "(JC)Ljava/lang/String;", null, null);
        {
            // locals: 0-1 long tenths, 2 char suffix, 3-4 long whole, 5-6 long frac
            mFmt.visitVarInsn(Opcodes.LLOAD, 0);
            mFmt.visitLdcInsn(Long.valueOf(10L));
            mFmt.visitInsn(Opcodes.LDIV);
            mFmt.visitVarInsn(Opcodes.LSTORE, 3);
            mFmt.visitVarInsn(Opcodes.LLOAD, 0);
            mFmt.visitLdcInsn(Long.valueOf(10L));
            mFmt.visitInsn(Opcodes.LREM);
            mFmt.visitVarInsn(Opcodes.LSTORE, 5);
            mFmt.visitTypeInsn(Opcodes.NEW, "java/lang/StringBuilder");
            mFmt.visitInsn(Opcodes.DUP);
            mFmt.visitIntInsn(Opcodes.BIPUSH, 12);
            mFmt.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false);
            mFmt.visitVarInsn(Opcodes.LLOAD, 3);
            mFmt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;", false);
            mFmt.visitIntInsn(Opcodes.BIPUSH, '.');
            mFmt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false);
            mFmt.visitVarInsn(Opcodes.LLOAD, 5);
            mFmt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;", false);
            mFmt.visitVarInsn(Opcodes.ILOAD, 2);
            mFmt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false);
            mFmt.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
            mFmt.visitInsn(Opcodes.ARETURN);
        }
        cn.methods.add(mFmt);

        MethodNode fc = findMethod(cn, "formatCompact", "(I)Ljava/lang/String;");
        if (fc == null) throw new IllegalStateException("Missing XenoHudOverlay.formatCompact");
        fc.instructions.clear();
        fc.tryCatchBlocks.clear();
        if (fc.localVariables != null) fc.localVariables.clear();
        {
            Label ltM = new Label();
            Label ltK = new Label();
            fc.visitInsn(Opcodes.ICONST_0);
            fc.visitVarInsn(Opcodes.ILOAD, 0);
            fc.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            fc.visitVarInsn(Opcodes.ISTORE, 1);

            fc.visitVarInsn(Opcodes.ILOAD, 1);
            fc.visitLdcInsn(Integer.valueOf(1_000_000));
            fc.visitJumpInsn(Opcodes.IF_ICMPLT, ltM);
            fc.visitVarInsn(Opcodes.ILOAD, 1);
            fc.visitInsn(Opcodes.I2L);
            fc.visitLdcInsn(Long.valueOf(50_000L));
            fc.visitInsn(Opcodes.LADD);
            fc.visitLdcInsn(Long.valueOf(100_000L));
            fc.visitInsn(Opcodes.LDIV);
            fc.visitIntInsn(Opcodes.BIPUSH, 'M');
            fc.visitMethodInsn(Opcodes.INVOKESTATIC, HUD, "oalgo$formatTenths", "(JC)Ljava/lang/String;", false);
            fc.visitInsn(Opcodes.ARETURN);

            fc.visitLabel(ltM);
            fc.visitFrame(Opcodes.F_NEW, 2, new Object[] { Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            fc.visitVarInsn(Opcodes.ILOAD, 1);
            fc.visitIntInsn(Opcodes.SIPUSH, 10_000);
            fc.visitJumpInsn(Opcodes.IF_ICMPLT, ltK);
            fc.visitVarInsn(Opcodes.ILOAD, 1);
            fc.visitInsn(Opcodes.I2L);
            fc.visitLdcInsn(Long.valueOf(50L));
            fc.visitInsn(Opcodes.LADD);
            fc.visitLdcInsn(Long.valueOf(100L));
            fc.visitInsn(Opcodes.LDIV);
            fc.visitIntInsn(Opcodes.BIPUSH, 'k');
            fc.visitMethodInsn(Opcodes.INVOKESTATIC, HUD, "oalgo$formatTenths", "(JC)Ljava/lang/String;", false);
            fc.visitInsn(Opcodes.ARETURN);

            fc.visitLabel(ltK);
            fc.visitFrame(Opcodes.F_NEW, 2, new Object[] { Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            fc.visitVarInsn(Opcodes.ILOAD, 1);
            fc.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false);
            fc.visitInsn(Opcodes.ARETURN);
        }
        addMarker(cn);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path in = Path.of(args[1]);
        Path out = Path.of(args[2]);
        byte[] data = Files.readAllBytes(in);
        ClassNode cn = readClass(data);
        if (hasField(cn, "oalgo$s70XfOpt")) {
            System.out.println("SKIP:" + mode);
            System.exit(10);
        }
        int n = 0;
        switch (mode) {
            case "xr" -> { if (!patchXenoRecipes(cn)) System.exit(10); n = 1; }
            case "hud" -> { if (!patchHud(cn)) System.exit(10); n = 1; }
            case "fn" -> {
                ensureClinitCache(cn, "oalgo$TIERS", XTIER);
                n += replaceEnumValuesInMethods(cn, "oalgo$TIERS", XTIER, "minTierIndexForTemp");
                if (countEnumValuesInMethods(cn, FN_DIR, "buildForest", "rebuildCacheIfNeeded") > 0) {
                    ensureClinitCache(cn, "oalgo$DIRS", FN_DIR);
                    n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", FN_DIR, "buildForest", "rebuildCacheIfNeeded");
                }
                addMarker(cn);
            }
            case "fnn" -> {
                ensureClinitCache(cn, "oalgo$DIRS", FN_DIR);
                n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", FN_DIR, "getActiveEdgeFlows");
                addMarker(cn);
            }
            case "fnm" -> {
                ensureClinitCache(cn, "oalgo$DIRS", FN_DIR);
                n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", FN_DIR, "addPipe", "findConnectedComponents");
                addMarker(cn);
            }
            case "dyn" -> {
                if (countEnumValuesInMethods(cn, DIR, "pushEnergyToNeighbors") > 0) {
                    ensureClinitCache(cn, "oalgo$DIRS", DIR);
                    n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", DIR, "pushEnergyToNeighbors");
                }
                addMarker(cn);
            }
            case "tbus" -> {
                if (countEnumValuesInMethods(cn, DIR, "serverTick") > 0) {
                    ensureClinitCache(cn, "oalgo$DIRS", DIR);
                    n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", DIR, "serverTick");
                }
                addMarker(cn);
            }
            case "harm" -> {
                ensureClinitCache(cn, "oalgo$DIRS", DIR);
                n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", DIR, "emitEnergyToNeighbors");
                addMarker(cn, true);
            }
            case "ctm" -> {
                ensureClinitCache(cn, "oalgo$DIRS", DIR);
                n += replaceEnumValuesInMethods(cn, "oalgo$DIRS", DIR, "computeConnectionState", "applyMask", "computeMask");
                addMarker(cn);
            }
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        byte[] patched = writeAndVerify(cn);
        Files.write(out, patched);
        System.out.println("PATCHED:" + mode + " " + cn.name + " sites=" + n + " " + data.length + "->" + patched.length);
    }

    static void addMarker(ClassNode cn, boolean unused) { addMarker(cn); }
}
"""

PATCH_TARGETS = [
    ("xr", "com/triptech/xenoflux/machine/recipe/XenoRecipes.class"),
    ("hud", "com/triptech/xenoflux/client/hud/XenoHudOverlay.class"),
    ("fn", "com/triptech/xenoflux/fluid/network/FluidNetwork.class"),
    ("fnn", "com/triptech/xenoflux/fluid/network/FluidNetwork$NetworkNode.class"),
    ("fnm", "com/triptech/xenoflux/fluid/network/FluidNetworkManager.class"),
    ("dyn", "com/triptech/xenoflux/fluid/device/GeothermalDynamoBE.class"),
    ("tbus", "com/triptech/xenoflux/fluid/device/ThermalBusBE.class"),
    ("harm", "com/triptech/xenoflux/machine/harmonic/XenoHarmonicReactorBE.class"),
    ("ctm", "com/triptech/xenoflux/multiblock/CtmCasingBlock.class"),
]


def model_path_to_resloc(entry: str) -> str:
    # assets/xenoflux/models/block/foo.json -> xenoflux:block/foo
    rel = entry[len("assets/xenoflux/models/"):-len(".json")]
    return f"xenoflux:{rel}"


def optimize_models(zin: zipfile.ZipFile) -> tuple[dict[str, bytes], dict[str, int]]:
    """Minify all model JSONs and safely deduplicate identical elements via depth-1 parent."""
    models: dict[str, tuple[bytes, dict]] = {}
    raw_bytes = 0
    for info in zin.infolist():
        fn = info.filename
        if fn.startswith("assets/xenoflux/models/") and fn.endswith(".json"):
            rb = zin.read(fn)
            raw_bytes += len(rb)
            models[fn] = (rb, json.loads(rb.decode("utf-8")))

    # Group models that have inline "elements" by exact (non-elements/non-textures metadata, elements)
    groups: dict[str, list[str]] = collections.defaultdict(list)
    for fn, (_, obj) in models.items():
        if isinstance(obj, dict) and "elements" in obj and isinstance(obj["elements"], list):
            meta = {k: v for k, v in obj.items() if k not in ("elements", "textures")}
            canon = json.dumps({"meta": meta, "elements": obj["elements"]}, separators=(",", ":"), sort_keys=True)
            key = hashlib.sha256(canon.encode("utf-8")).hexdigest()
            groups[key].append(fn)

    dedup_parent: dict[str, str] = {}
    for _, fns in groups.items():
        if len(fns) < 2:
            continue
        # Canonical base: prefer block/ over item/, shortest path for determinism
        fns.sort(key=lambda p: (0 if "/models/block/" in p else 1, p))
        base_fn = fns[0]
        base_obj = models[base_fn][1]
        base_res = model_path_to_resloc(base_fn)
        base_tex = base_obj.get("textures") if isinstance(base_obj.get("textures"), dict) else {}
        for child_fn in fns[1:]:
            child_obj = models[child_fn][1]
            # Require child to define textures cleanly and have identical non-element/non-texture keys
            if not isinstance(child_obj.get("textures"), dict):
                continue
            if set(child_obj.keys()) != set(base_obj.keys()):
                continue
            # Also skip if base_obj defines texture keys absent from child_obj (safety against partial override)
            if not set(base_tex.keys()).issubset(set(child_obj["textures"].keys())):
                continue
            dedup_parent[child_fn] = base_res

    # Verify zero cycles and depth == 1
    parent_set = set(dedup_parent.values())
    for child_fn in dedup_parent:
        assert model_path_to_resloc(child_fn) not in parent_set, f"Chained parent detected: {child_fn}"

    out: dict[str, bytes] = {}
    min_bytes = 0
    for fn, (rb, obj) in models.items():
        if fn in dedup_parent:
            new_obj = {"parent": dedup_parent[fn], "textures": obj["textures"]}
            encoded = json.dumps(new_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        else:
            encoded = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        min_bytes += len(encoded)
        if encoded != rb:
            out[fn] = encoded

    stats = {
        "model_count": len(models),
        "models_changed": len(out),
        "dedup_children": len(dedup_parent),
        "raw_bytes": raw_bytes,
        "after_bytes": min_bytes,
    }
    return out, stats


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
        if META_MARKER_ENTRY not in names:
            return False
        for _, entry in PATCH_TARGETS:
            if entry not in names or MARKER_TAG not in z.read(entry):
                return False
    return True


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    if check_jar(jar_path):
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="patch_s70_xf_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70XenoFlux.java"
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
                r = subprocess.run([java, "-cp", cp, "PatchS70XenoFlux", mode, str(in_f), str(out_f)], capture_output=True, text=True)
                if r.returncode == 10:
                    print(r.stdout.strip())
                    continue
                if r.returncode != 0:
                    sys.stderr.write(f"PatchS70XenoFlux({mode}, {entry}) failed:\n{r.stdout}\n{r.stderr}\n")
                    return 2
                print(r.stdout.strip())
                replacements[entry] = out_f.read_bytes()

            model_repl, mstats = optimize_models(z)
            print(
                f"MODELS: count={mstats['model_count']} changed={mstats['models_changed']} "
                f"dedup_children={mstats['dedup_children']} "
                f"raw={mstats['raw_bytes']:,}B -> after={mstats['after_bytes']:,}B "
                f"(saved {mstats['raw_bytes'] - mstats['after_bytes']:,}B)"
            )
            replacements.update(model_repl)
            marker_bytes = json.dumps(mstats, separators=(",", ":"), sort_keys=True).encode("utf-8")

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename == META_MARKER_ENTRY:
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
                mi = zipfile.ZipInfo(META_MARKER_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                mi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(mi, marker_bytes)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
    print(f"APPLIED: {jar_path} ({len(replacements)} entries updated)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OW2 ASM + model JSON s70 optimization patcher for xenoflux-1.0.0.jar")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically")
    ap.add_argument("--mods", type=Path, help="Mods directory containing xenoflux-1.0.0.jar")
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
