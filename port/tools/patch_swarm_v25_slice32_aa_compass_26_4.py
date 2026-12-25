#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AntiqueAtlas-Suite-26.4.jar & Compass-Suite-26.4.jar (Wave 3 Slice 32).

Fixes:
  AntiqueAtlas-Suite-26.4.jar:
    1. GuiAtlas.extractRenderState: removes both redundant `super.extractBackground(var1)`
       and `this.extractBackground(var1)` calls that crash with
       `IllegalStateException: Can only blur once per frame` in MC 26.4
       (Screen.extractRenderStateWithTooltipAndSubtitles already calls extractBackground).
    2. GuiAtlas.keyPressed: replaces legacy GLFW_KEY_KP_SUBTRACT (333) with SDL3
       SDL_SCANCODE_KP_MINUS (86) for numpad zoom-out.
    3. GuiAtlas.onClose: null-guards `this.biomeData` before calling `setBrowsingPosition`.
    4. DimensionMarkersData.removeMarker: null-guards `getMarkersAtChunk(...)` and only
       decrements `this.size` when `list.remove(marker)` returns true.
    5. WorldData.removeTile: delegates to `TileGroup.removeTile(x, z)` and marks parent
       dirty instead of being a read-only `getTile` no-op.

  Compass-Suite-26.4.jar:
    1. StructureUtils.getStructureName: null-guards `structureId` (returns "").
    2. SearchWorkerManager.createWorkers: skips null `Structure` entries instead of NPEing.
    3. ExplorersCompassItem.searchForStructure / searchForNextStructure: null-guards
       `StructureUtils.getStructureForId(...)` and missing `groupId`.
    4. NaturesCompassItem & ExplorersCompassItem: tracks active search workers per player
       UUID instead of a single field on the singleton Item instance so players do not
       cancel/clear each other's searches on multiplayer servers.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (no `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_AA_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AntiqueAtlas-Suite-26.4.jar")
DEFAULT_COMPASS_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Compass-Suite-26.4.jar")

AA_CLASSES = [
    "hunternif/mc/impl/atlas/client/gui/GuiAtlas.class",
    "hunternif/mc/impl/atlas/marker/DimensionMarkersData.class",
    "hunternif/mc/impl/atlas/core/WorldData.class",
]

COMPASS_CLASSES = [
    "com/chaosthedude/explorerscompass/util/StructureUtils.class",
    "com/chaosthedude/explorerscompass/worker/SearchWorkerManager.class",
    "com/chaosthedude/explorerscompass/worker/StructureSearchWorker.class",
    "com/chaosthedude/explorerscompass/item/ExplorersCompassItem.class",
    "com/chaosthedude/naturescompass/worker/BiomeSearchWorker.class",
    "com/chaosthedude/naturescompass/item/NaturesCompassItem.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice32AACompass {
    static final int SDL_KP_MINUS = 86;
    static final int GLFW_KP_SUBTRACT = 333;

    static void verify(byte[] bytes, String label) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        StringWriter sw = new StringWriter();
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode m : cn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed in " + label + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        if (!sw.toString().isEmpty()) {
            throw new RuntimeException("CheckClassAdapter warning in " + label + ": " + sw);
        }
    }

    static byte[] writeAndVerify(ClassNode cn, String label) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, label);
        return out;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    // ---- AntiqueAtlas ----
    static int patchGuiAtlas(ClassNode cn, boolean checkOnly) {
        int changed = 0;
        // 1. Remove double-blur extractBackground calls in extractRenderState
        MethodNode ers = findMethod(cn, "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (ers == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing GuiAtlas.extractRenderState");
        List<AbstractInsnNode[]> toRemove = new ArrayList<>();
        for (AbstractInsnNode insn = ers.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.name.equals("extractBackground")
                    && mi.desc.equals("(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V")
                    && (mi.getOpcode() == Opcodes.INVOKESPECIAL || mi.getOpcode() == Opcodes.INVOKEVIRTUAL)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p0 = p1 != null ? prevReal(p1) : null;
                if (p0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                        && p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1) {
                    toRemove.add(new AbstractInsnNode[]{p0, p1, mi});
                } else {
                    throw new RuntimeException("PRECONDITION_MISMATCH: unexpected stack before GuiAtlas.extractBackground");
                }
            }
        }
        if (!toRemove.isEmpty()) {
            changed++;
            if (!checkOnly) {
                for (AbstractInsnNode[] grp : toRemove) {
                    for (AbstractInsnNode x : grp) ers.instructions.remove(x);
                }
            }
        }

        // 2. Replace GLFW_KEY_KP_SUBTRACT (333) with SDL_SCANCODE_KP_MINUS (86)
        MethodNode kp = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        if (kp == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing GuiAtlas.keyPressed");
        boolean has86 = false;
        boolean replaced333 = false;
        for (AbstractInsnNode insn = kp.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == GLFW_KP_SUBTRACT) {
                changed++;
                replaced333 = true;
                if (!checkOnly) {
                    kp.instructions.set(ii, new IntInsnNode(Opcodes.BIPUSH, SDL_KP_MINUS));
                }
            } else if (insn instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == SDL_KP_MINUS) {
                has86 = true;
            }
        }
        if (!replaced333 && !has86) {
            throw new RuntimeException("PRECONDITION_MISMATCH: missing 333/86 in GuiAtlas.keyPressed");
        }

        // 3. Null-guard biomeData in onClose()
        MethodNode oc = findMethod(cn, "onClose", "()V");
        if (oc == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing GuiAtlas.onClose");
        boolean alreadyGuarded = false;
        FieldInsnNode targetField = null;
        MethodInsnNode targetCall = null;
        for (AbstractInsnNode insn = oc.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("biomeData")) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                    alreadyGuarded = true;
                } else {
                    targetField = fi;
                }
            } else if (targetField != null && targetCall == null
                    && insn instanceof MethodInsnNode mi && mi.name.equals("setBrowsingPosition")) {
                targetCall = mi;
            }
        }
        if (!alreadyGuarded) {
            if (targetField == null || targetCall == null) {
                throw new RuntimeException("PRECONDITION_MISMATCH: missing biomeData.setBrowsingPosition in GuiAtlas.onClose");
            }
            changed++;
            if (!checkOnly) {
                AbstractInsnNode aloadThis = prevReal(targetField);
                if (!(aloadThis instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
                    throw new RuntimeException("PRECONDITION_MISMATCH: expected aload_0 before biomeData in GuiAtlas.onClose");
                }
                LabelNode skip = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "biomeData", targetField.desc));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                oc.instructions.insertBefore(aloadThis, guard);
                oc.instructions.insert(targetCall, skip);
                // Frame at skip matches entry stack (empty) and locals ([GuiAtlas])
                oc.instructions.insert(skip, new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
            }
        }
        return changed;
    }

    static int patchDimensionMarkersData(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "removeMarker", "(Lhunternif/mc/impl/atlas/marker/Marker;)Z");
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing DimensionMarkersData.removeMarker");
        boolean alreadyPatched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                alreadyPatched = true;
                break;
            }
        }
        if (alreadyPatched) return 0;
        if (checkOnly) return 1;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        LabelNode retFalse = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "hunternif/mc/impl/atlas/marker/Marker", "getChunkX", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "hunternif/mc/impl/atlas/marker/Marker", "getChunkZ", "()I", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getMarkersAtChunk", "(II)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "remove", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "size", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "size", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "hunternif/mc/impl/atlas/marker/Marker", "java/util/List"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxLocals = 3;
        return 1;
    }

    static int patchWorldData(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "removeTile", "(II)Lnet/minecraft/resources/Identifier;");
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing WorldData.removeTile");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("hunternif/mc/impl/atlas/core/TileGroup") && mi.name.equals("removeTile")) {
                return 0;
            }
        }
        if (checkOnly) return 1;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        LabelNode retNull = new LabelNode();
        LabelNode retRemoved = new LabelNode();
        InsnList il = m.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/level/ChunkPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorDiv", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorDiv", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/ChunkPos", "<init>", "(II)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tileGroups", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "hunternif/mc/impl/atlas/core/TileGroup"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "hunternif/mc/impl/atlas/core/TileGroup", "removeTile", "(II)Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retRemoved));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "parent", "Lhunternif/mc/impl/atlas/core/AtlasData;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "hunternif/mc/impl/atlas/core/AtlasData", "setDirty", "()V", false));
        il.add(retRemoved);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            cn.name, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/level/ChunkPos",
            "hunternif/mc/impl/atlas/core/TileGroup",
            "net/minecraft/resources/Identifier"
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            cn.name, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/level/ChunkPos",
            "hunternif/mc/impl/atlas/core/TileGroup"
        }, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxLocals = 6;
        return 1;
    }

    // ---- Compass ----
    static int patchStructureUtils(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "getStructureName", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;");
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing StructureUtils.getStructureName");
        AbstractInsnNode first = nextReal(new LabelNode());
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
                first = n;
                break;
            }
        }
        if (first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
            AbstractInsnNode nx = nextReal(vi);
            if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                return 0;
            }
        }
        if (checkOnly) return 1;
        // 1. Null-guard StructureUtils.getStructureName(Identifier) using F_NEW (matching EXPAND_FRAMES)
        LabelNode nonNull = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        guard.add(new LdcInsnNode(""));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(nonNull);
        guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/resources/Identifier"}, 0, new Object[]{}));
        m.instructions.insertBefore(first, guard);
        return 1;
    }

    static int patchSearchWorkerManager(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(
            cn,
            "createWorkers",
            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Ljava/util/List;Lnet/minecraft/resources/Identifier;ZLnet/minecraft/core/BlockPos;Ljava/util/List;)V"
        );
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing SearchWorkerManager.createWorkers");
        // Check idempotency
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 11) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) return 0;
            }
        }
        // Find `astore 11` after checkcast Structure, and `goto <loopHead>` at end of loop
        AbstractInsnNode astore11 = null;
        JumpInsnNode loopHeadJump = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 11
                    && prevReal(vi) instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.CHECKCAST
                    && ti.desc.equals("net/minecraft/world/level/levelgen/structure/Structure")) {
                astore11 = vi;
            }
            if (astore11 != null && n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                // Find the loop condition jump back before astore11 (iterator hasNext check)
                AbstractInsnNode t = nextReal(ji.label);
                if (t instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 10) {
                    loopHeadJump = ji;
                    break;
                }
            }
        }
        if (astore11 == null || loopHeadJump == null) {
            throw new RuntimeException("PRECONDITION_MISMATCH: unexpected SearchWorkerManager.createWorkers loop");
        }
        if (checkOnly) return 1;
        LabelNode nonNull = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 11));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        guard.add(new JumpInsnNode(Opcodes.GOTO, loopHeadJump.label));
        guard.add(nonNull);
        guard.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{
            cn.name,
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/world/entity/player/Player",
            "net/minecraft/world/item/ItemStack",
            "java/util/List",
            "net/minecraft/resources/Identifier",
            Opcodes.INTEGER,
            "net/minecraft/core/BlockPos",
            "java/util/List",
            "java/util/Map",
            "java/util/Iterator",
            "net/minecraft/world/level/levelgen/structure/Structure"
        }, 0, new Object[]{}));
        m.instructions.insert(astore11, guard);
        return 1;
    }

    static int addPerPlayerWorkerMap(ClassNode cn, String mapFieldName, String helperOwner, String valueDesc, boolean checkOnly) {
        if (hasField(cn, mapFieldName)) return 0;
        if (checkOnly) return 1;
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            mapFieldName,
            "Ljava/util/Map;",
            "Ljava/util/Map<Ljava/util/UUID;" + valueDesc + ">;",
            null
        ));
        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing <init> in " + cn.name);
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = init.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) { ret = n; break; }
        }
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, mapFieldName, "Ljava/util/Map;"));
        init.instructions.insertBefore(ret, il);
        return 1;
    }

    static int patchNaturesCompassItem(ClassNode cn, boolean checkOnly) {
        String mapField = "oalgo$workers";
        String workerDesc = "Lcom/chaosthedude/naturescompass/worker/BiomeSearchWorker;";
        String workerOwner = "com/chaosthedude/naturescompass/worker/BiomeSearchWorker";
        if (hasField(cn, mapField)) return 0;
        if (checkOnly) return 1;

        addPerPlayerWorkerMap(cn, mapField, cn.name, workerDesc, false);

        // Add helper: void oalgo$stopAndRemove(Player player)
        MethodNode stopRm = new MethodNode(
            Opcodes.ACC_PUBLIC, "oalgo$stopWorker", "(Lnet/minecraft/world/entity/player/Player;)V", null, null
        );
        LabelNode endStop = new LabelNode();
        stopRm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        stopRm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, endStop));
        stopRm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        stopRm.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
        stopRm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        stopRm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUUID", "()Ljava/util/UUID;", false));
        stopRm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        stopRm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, workerOwner));
        stopRm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        stopRm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        stopRm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, endStop));
        stopRm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        stopRm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, workerOwner, "stop", "()V", false));
        stopRm.instructions.add(endStop);
        stopRm.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        stopRm.instructions.add(new InsnNode(Opcodes.RETURN));
        stopRm.maxLocals = 3;
        cn.methods.add(stopRm);

        // Add helper: BiomeSearchWorker oalgo$putWorker(Player player, BiomeSearchWorker w)
        MethodNode putW = new MethodNode(
            Opcodes.ACC_PUBLIC, "oalgo$putWorker", "(Lnet/minecraft/world/entity/player/Player;" + workerDesc + ")" + workerDesc, null, null
        );
        LabelNode putDone = new LabelNode();
        putW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        putW.instructions.add(new JumpInsnNode(Opcodes.IFNULL, putDone));
        putW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        putW.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
        putW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        putW.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUUID", "()Ljava/util/UUID;", false));
        putW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        putW.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        putW.instructions.add(new InsnNode(Opcodes.POP));
        putW.instructions.add(putDone);
        putW.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", workerOwner}, 0, new Object[]{}));
        putW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        putW.instructions.add(new InsnNode(Opcodes.ARETURN));
        putW.maxLocals = 3;
        cn.methods.add(putW);

        // Add helper: void oalgo$clearWorker(Player player)
        MethodNode clrW = new MethodNode(
            Opcodes.ACC_PUBLIC, "oalgo$clearWorker", "(Lnet/minecraft/world/entity/player/Player;)V", null, null
        );
        LabelNode clrEnd = new LabelNode();
        clrW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clrW.instructions.add(new JumpInsnNode(Opcodes.IFNULL, clrEnd));
        clrW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clrW.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
        clrW.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clrW.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUUID", "()Ljava/util/UUID;", false));
        clrW.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        clrW.instructions.add(new InsnNode(Opcodes.POP));
        clrW.instructions.add(clrEnd);
        clrW.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        clrW.instructions.add(new InsnNode(Opcodes.RETURN));
        clrW.maxLocals = 2;
        cn.methods.add(clrW);

        // Rewrite `use`: replace `if (this.worker != null) { this.worker.stop(); this.worker = null; }`
        rewriteStopBlock(findMethod(cn, "use", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;"), cn.name, 2, true);
        // Rewrite `searchForBiome` (player is local 2) and `searchForNextBiome` (player is local 2)
        for (MethodNode sm : new MethodNode[]{
            findMethod(cn, "searchForBiome", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/resources/Identifier;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/ItemStack;)V"),
            findMethod(cn, "searchForNextBiome", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/ItemStack;)V")
        }) {
            if (sm == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing search method in NaturesCompassItem");
            rewriteStopBlock(sm, cn.name, 2, false);
            rewritePutAndStart(sm, cn.name, workerOwner, workerDesc, 2);
        }
        // Rewrite `succeed`: replace `this.worker = null;` with `this.oalgo$clearWorker(player);` (player is local 1)
        MethodNode suc = findMethod(cn, "succeed", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;IILjava/util/List;IZ)V");
        if (suc == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing NaturesCompassItem.succeed");
        rewriteClearNullAssign(suc, cn.name, "worker", 1);
        // Rewrite `fail`: remove `this.worker = null;` (BiomeSearchWorker.fail clears its own player's entry)
        MethodNode fl = findMethod(cn, "fail", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;II)V");
        if (fl == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing NaturesCompassItem.fail");
        removeWorkerNullAssign(fl, cn.name, "worker");
        return 1;
    }

    static void rewriteStopBlock(MethodNode m, String owner, int playerLocal, boolean hasPutNull) {
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: null method for stopBlock");
        // Find: aload_0; getfield worker; ifnull L; aload_0; getfield worker; invokevirtual stop; (aload_0; aconst_null; putfield worker;)
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                AbstractInsnNode n1 = nextReal(v0);
                if (n1 instanceof FieldInsnNode f1 && f1.getOpcode() == Opcodes.GETFIELD && f1.owner.equals(owner) && f1.name.equals("worker")) {
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNULL) {
                        AbstractInsnNode n3 = nextReal(j2);
                        AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null;
                        AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null;
                        if (n5 instanceof MethodInsnNode m5 && m5.name.equals("stop") && m5.desc.equals("()V")) {
                            AbstractInsnNode last = n5;
                            List<AbstractInsnNode> rem = new ArrayList<>(List.of(v0, n1, j2, n3, n4, m5));
                            if (hasPutNull) {
                                AbstractInsnNode n6 = nextReal(m5);
                                AbstractInsnNode n7 = n6 != null ? nextReal(n6) : null;
                                AbstractInsnNode n8 = n7 != null ? nextReal(n7) : null;
                                if (n6 instanceof VarInsnNode && n7 instanceof InsnNode i7 && i7.getOpcode() == Opcodes.ACONST_NULL
                                        && n8 instanceof FieldInsnNode f8 && f8.getOpcode() == Opcodes.PUTFIELD && f8.name.equals("worker")) {
                                    rem.add(n6); rem.add(n7); rem.add(n8);
                                    last = n8;
                                } else {
                                    throw new RuntimeException("PRECONDITION_MISMATCH: expected worker = null in " + m.name);
                                }
                            }
                            InsnList rep = new InsnList();
                            rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            rep.add(new VarInsnNode(Opcodes.ALOAD, playerLocal));
                            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$stopWorker", "(Lnet/minecraft/world/entity/player/Player;)V", false));
                            m.instructions.insertBefore(v0, rep);
                            for (AbstractInsnNode r : rem) m.instructions.remove(r);
                            // Also drop stale FrameNode immediately at j2.label if it matches — keep label!
                            AbstractInsnNode afterLbl = j2.label.getNext();
                            while (afterLbl instanceof LineNumberNode) afterLbl = afterLbl.getNext();
                            if (afterLbl instanceof FrameNode fn) m.instructions.remove(fn);
                            return;
                        }
                    }
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: stop block not found in " + m.name);
    }

    static void rewritePutAndStart(MethodNode m, String owner, String workerOwner, String workerDesc, int playerLocal) {
        // Pattern: <new worker ... invokespecial <init>>; putfield worker; aload_0; getfield worker; invokevirtual start
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode pf && pf.getOpcode() == Opcodes.PUTFIELD && pf.owner.equals(owner) && pf.name.equals("worker")) {
                AbstractInsnNode a0 = nextReal(pf);
                AbstractInsnNode gf = a0 != null ? nextReal(a0) : null;
                AbstractInsnNode st = gf != null ? nextReal(gf) : null;
                if (a0 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0
                        && gf instanceof FieldInsnNode gfi && gfi.getOpcode() == Opcodes.GETFIELD && gfi.name.equals("worker")
                        && st instanceof MethodInsnNode smi && smi.owner.equals(workerOwner) && smi.name.equals("start")) {
                    // Before PUTFIELD stack is [..., this, newWorker]. Replace PUTFIELD + ALOAD_0 + GETFIELD with:
                    // aload playerLocal; swap; invokevirtual oalgo$putWorker -> leaves [..., newWorker], then invokevirtual start!
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, playerLocal));
                    rep.add(new InsnNode(Opcodes.SWAP));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$putWorker", "(Lnet/minecraft/world/entity/player/Player;" + workerDesc + ")" + workerDesc, false));
                    m.instructions.insertBefore(pf, rep);
                    m.instructions.remove(pf);
                    m.instructions.remove(a0);
                    m.instructions.remove(gf);
                    return;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: put+start not found in " + m.name);
    }

    static void rewriteClearNullAssign(MethodNode m, String owner, String fieldName, int playerLocal) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode pf && pf.getOpcode() == Opcodes.PUTFIELD && pf.owner.equals(owner) && pf.name.equals(fieldName)) {
                AbstractInsnNode ac = prevReal(pf);
                AbstractInsnNode a0 = ac != null ? prevReal(ac) : null;
                if (ac instanceof InsnNode ic && ic.getOpcode() == Opcodes.ACONST_NULL
                        && a0 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, playerLocal));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$clearWorker", "(Lnet/minecraft/world/entity/player/Player;)V", false));
                    m.instructions.insertBefore(a0, rep);
                    m.instructions.remove(a0);
                    m.instructions.remove(ac);
                    m.instructions.remove(pf);
                    return;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: null assign not found in " + m.name);
    }

    static void removeWorkerNullAssign(MethodNode m, String owner, String fieldName) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode pf && pf.getOpcode() == Opcodes.PUTFIELD && pf.owner.equals(owner) && pf.name.equals(fieldName)) {
                AbstractInsnNode ac = prevReal(pf);
                AbstractInsnNode a0 = ac != null ? prevReal(ac) : null;
                if (ac instanceof InsnNode ic && ic.getOpcode() == Opcodes.ACONST_NULL
                        && a0 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 0) {
                    m.instructions.remove(a0);
                    m.instructions.remove(ac);
                    m.instructions.remove(pf);
                    return;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: worker=null not found in " + m.name);
    }

    static int patchBiomeSearchWorker(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "fail", "()V");
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing BiomeSearchWorker.fail");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$clearWorker")) return 0;
        }
        if (checkOnly) return 1;
        // Before `this.finished = true;` (return), clear worker for this.player
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                LabelNode skip = new LabelNode();
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stack", "Lnet/minecraft/world/item/ItemStack;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/naturescompass/NaturesCompass", "naturesCompass", "Lcom/chaosthedude/naturescompass/item/NaturesCompassItem;"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, skip));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/naturescompass/NaturesCompass", "naturesCompass", "Lcom/chaosthedude/naturescompass/item/NaturesCompassItem;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "Lnet/minecraft/world/entity/player/Player;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/chaosthedude/naturescompass/item/NaturesCompassItem", "oalgo$clearWorker", "(Lnet/minecraft/world/entity/player/Player;)V", false));
                il.add(skip);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                m.instructions.insertBefore(n, il);
                return 1;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: missing RETURN in BiomeSearchWorker.fail");
    }

    static int patchExplorersCompassItem(ClassNode cn, boolean checkOnly) {
        String mapField = "oalgo$workerManagers";
        String mgrOwner = "com/chaosthedude/explorerscompass/worker/SearchWorkerManager";
        String mgrDesc = "Lcom/chaosthedude/explorerscompass/worker/SearchWorkerManager;";
        if (hasField(cn, mapField)) return 0;
        if (checkOnly) return 1;

        addPerPlayerWorkerMap(cn, mapField, cn.name, mgrDesc, false);

        // Helper: SearchWorkerManager oalgo$getManager(Player p) — computeIfAbsent
        MethodNode getM = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$getManager", "(Lnet/minecraft/world/entity/player/Player;)" + mgrDesc, null, null);
        LabelNode hasP = new LabelNode();
        LabelNode hasExisting = new LabelNode();
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        getM.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasP));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "workerManager", mgrDesc));
        getM.instructions.add(new InsnNode(Opcodes.ARETURN));
        getM.instructions.add(hasP);
        getM.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        getM.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUUID", "()Ljava/util/UUID;", false));
        getM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        getM.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        getM.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, mgrOwner));
        getM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        getM.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, hasExisting));
        getM.instructions.add(new TypeInsnNode(Opcodes.NEW, mgrOwner));
        getM.instructions.add(new InsnNode(Opcodes.DUP));
        getM.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, mgrOwner, "<init>", "()V", false));
        getM.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        getM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        getM.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        getM.instructions.add(new InsnNode(Opcodes.POP));
        getM.instructions.add(hasExisting);
        getM.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", "java/util/UUID", mgrOwner}, 0, new Object[]{}));
        getM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        getM.instructions.add(new InsnNode(Opcodes.ARETURN));
        getM.maxLocals = 4;
        cn.methods.add(getM);

        // Helper: void oalgo$clearManager(Player p)
        MethodNode clrM = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$clearManager", "(Lnet/minecraft/world/entity/player/Player;)V", null, null);
        LabelNode clrEnd = new LabelNode();
        clrM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clrM.instructions.add(new JumpInsnNode(Opcodes.IFNULL, clrEnd));
        clrM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clrM.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, mapField, "Ljava/util/Map;"));
        clrM.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clrM.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getUUID", "()Ljava/util/UUID;", false));
        clrM.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        clrM.instructions.add(new InsnNode(Opcodes.POP));
        clrM.instructions.add(clrEnd);
        clrM.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        clrM.instructions.add(new InsnNode(Opcodes.RETURN));
        clrM.maxLocals = 2;
        cn.methods.add(clrM);

        // Helper: void oalgo$failForPlayer(ItemStack, Identifier, int, int, Player)
        MethodNode failP = new MethodNode(
            Opcodes.ACC_PUBLIC,
            "oalgo$failForPlayer",
            "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;IILnet/minecraft/world/entity/player/Player;)V",
            null, null
        );
        LabelNode startedOk = new LabelNode();
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$getManager", "(Lnet/minecraft/world/entity/player/Player;)" + mgrDesc, false));
        failP.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mgrOwner, "pop", "()V", false));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mgrOwner, "start", "()Z", false));
        failP.instructions.add(new JumpInsnNode(Opcodes.IFNE, startedOk));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$clearManager", "(Lnet/minecraft/world/entity/player/Player;)V", false));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "clearSearchData", "(Lnet/minecraft/world/item/ItemStack;)V", false));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        failP.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/explorerscompass/util/CompassState", "NOT_FOUND", "Lcom/chaosthedude/explorerscompass/util/CompassState;"));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "setCompassState", "(Lnet/minecraft/world/item/ItemStack;Lcom/chaosthedude/explorerscompass/util/CompassState;)V", false));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        failP.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/explorerscompass/ExplorersCompass", "STRUCTURE_ID", "Lnet/minecraft/core/component/DataComponentType;"));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
        failP.instructions.add(new InsnNode(Opcodes.POP));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        failP.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/explorerscompass/ExplorersCompass", "SEARCH_RADIUS", "Lnet/minecraft/core/component/DataComponentType;"));
        failP.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
        failP.instructions.add(new InsnNode(Opcodes.POP));
        failP.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        failP.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/chaosthedude/explorerscompass/ExplorersCompass", "SAMPLES", "Lnet/minecraft/core/component/DataComponentType;"));
        failP.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        failP.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
        failP.instructions.add(new InsnNode(Opcodes.POP));
        failP.instructions.add(startedOk);
        failP.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name,
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/resources/Identifier",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "net/minecraft/world/entity/player/Player",
            mgrOwner
        }, 0, new Object[]{}));
        failP.instructions.add(new InsnNode(Opcodes.RETURN));
        failP.maxLocals = 7;
        cn.methods.add(failP);

        // Add helper: void oalgo$addIfNonNull(List list, Object item)
        MethodNode addNN = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$addIfNonNull", "(Ljava/util/List;Ljava/lang/Object;)V", null, null
        );
        LabelNode skipAdd = new LabelNode();
        addNN.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        addNN.instructions.add(new JumpInsnNode(Opcodes.IFNULL, skipAdd));
        addNN.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        addNN.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        addNN.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        addNN.instructions.add(new InsnNode(Opcodes.POP));
        addNN.instructions.add(skipAdd);
        addNN.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", "java/lang/Object"}, 0, new Object[]{}));
        addNN.instructions.add(new InsnNode(Opcodes.RETURN));
        addNN.maxLocals = 2;
        cn.methods.add(addNN);

        // Replace `getfield workerManager` -> `aload playerLocal; invokevirtual oalgo$getManager` in use/searchForStructure/searchForNextStructure/succeed
        replaceGetManager(findMethod(cn, "use", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;"), cn.name, 2);
        // Also clear manager on sneak-reset in use() after `clear()`
        MethodNode useM = findMethod(cn, "use", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;)Lnet/minecraft/world/InteractionResult;");
        for (AbstractInsnNode n = useM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(mgrOwner) && mi.name.equals("clear")) {
                InsnList clr = new InsnList();
                clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                clr.add(new VarInsnNode(Opcodes.ALOAD, 2));
                clr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$clearManager", "(Lnet/minecraft/world/entity/player/Player;)V", false));
                useM.instructions.insert(mi, clr);
                break;
            }
        }
        MethodNode sfs = findMethod(cn, "searchForStructure", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/core/BlockPos;Lnet/minecraft/resources/Identifier;ZLnet/minecraft/world/item/ItemStack;)V");
        replaceGetManager(sfs, cn.name, 2);
        replaceFailCall(sfs, cn.name, 2);
        nullGuardStructureAdds(sfs, cn.name);

        MethodNode sfns = findMethod(cn, "searchForNextStructure", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/ItemStack;)V");
        replaceGetManager(sfns, cn.name, 2);
        replaceFailCall(sfns, cn.name, 2);
        nullGuardStructureAdds(sfns, cn.name);
        nullGuardGroupId(sfns, cn.name);

        MethodNode suc = findMethod(cn, "succeed", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;ZIILjava/util/List;IZ)V");
        replaceGetManager(suc, cn.name, 1);
        for (AbstractInsnNode n = suc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(mgrOwner) && mi.name.equals("clear")) {
                InsnList clr = new InsnList();
                clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                clr.add(new VarInsnNode(Opcodes.ALOAD, 1));
                clr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$clearManager", "(Lnet/minecraft/world/entity/player/Player;)V", false));
                suc.instructions.insert(mi, clr);
                break;
            }
        }
        return 1;
    }

    static void replaceGetManager(MethodNode m, String owner, int playerLocal) {
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing method in ExplorersCompassItem");
        int count = 0;
        List<FieldInsnNode> targets = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(owner) && fi.name.equals("workerManager")) {
                targets.add(fi);
            }
        }
        for (FieldInsnNode fi : targets) {
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, playerLocal));
            rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$getManager", "(Lnet/minecraft/world/entity/player/Player;)Lcom/chaosthedude/explorerscompass/worker/SearchWorkerManager;", false));
            m.instructions.insertBefore(fi, rep);
            m.instructions.remove(fi);
            count++;
        }
        if (count == 0) throw new RuntimeException("PRECONDITION_MISMATCH: no workerManager GETFIELD in " + m.name);
    }

    static void replaceFailCall(MethodNode m, String owner, int playerLocal) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(owner) && mi.name.equals("fail")
                    && mi.desc.equals("(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;II)V")) {
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, playerLocal));
                rep.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, owner, "oalgo$failForPlayer",
                    "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;IILnet/minecraft/world/entity/player/Player;)V",
                    false
                ));
                m.instructions.insertBefore(mi, rep);
                m.instructions.remove(mi);
                return;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: no fail call in " + m.name);
    }

    static void nullGuardStructureAdds(MethodNode m, String owner) {
        // Replace `structures.add(StructureUtils.getStructureForId(level, key)); pop;` -> `oalgo$addIfNonNull(structures, ...);`
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/chaosthedude/explorerscompass/util/StructureUtils")
                    && mi.name.equals("getStructureForId")) {
                AbstractInsnNode addCall = nextReal(mi);
                if (addCall instanceof MethodInsnNode ai && ai.owner.equals("java/util/List") && ai.name.equals("add")) {
                    AbstractInsnNode pop = nextReal(ai);
                    if (pop != null && pop.getOpcode() == Opcodes.POP) {
                        m.instructions.set(ai, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$addIfNonNull", "(Ljava/util/List;Ljava/lang/Object;)V", false));
                        m.instructions.remove(pop);
                        return;
                    }
                    throw new RuntimeException("PRECONDITION_MISMATCH: expected POP after structures.add in " + m.name);
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: missing structures.add(getStructureForId) in " + m.name);
    }

    static void nullGuardGroupId(MethodNode m, String owner) {
        // Right after `Identifier groupId = StructureUtils.structureIdsToGroupIds(level).get(structureId); astore N;`
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/chaosthedude/explorerscompass/util/StructureUtils")
                    && mi.name.equals("structureIdsToGroupIds")) {
                AbstractInsnNode cur = mi;
                while (cur != null && !(cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE)) cur = cur.getNext();
                if (cur instanceof VarInsnNode storeG) {
                    int gLocal = storeG.var;
                    LabelNode nonNull = new LabelNode();
                    // Compute exact locals using Analyzer<BasicValue> at storeG? Simpler: exact known locals in searchForNextStructure!
                    // Args: (this, ServerLevel, Player, BlockPos, ItemStack) + (String, List, boolean, Identifier, List, Identifier)
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(Opcodes.ALOAD, gLocal));
                    il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
                    il.add(new InsnNode(Opcodes.RETURN));
                    il.add(nonNull);
                    il.add(new FrameNode(Opcodes.F_NEW, gLocal + 1, new Object[]{
                        owner,
                        "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/world/entity/player/Player",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/item/ItemStack",
                        "java/lang/String",
                        "java/util/List",
                        Opcodes.INTEGER,
                        "net/minecraft/resources/Identifier",
                        Opcodes.TOP,
                        "net/minecraft/resources/Identifier"
                    }, 0, new Object[]{}));
                    m.instructions.insert(storeG, il);
                    return;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: missing structureIdsToGroupIds in " + m.name);
    }

    static int patchStructureSearchWorker(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "fail", "()V");
        if (m == null) throw new RuntimeException("PRECONDITION_MISMATCH: missing StructureSearchWorker.fail");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$failForPlayer")) return 0;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/chaosthedude/explorerscompass/item/ExplorersCompassItem")
                    && mi.name.equals("fail")
                    && mi.desc.equals("(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;II)V")) {
                if (checkOnly) return 1;
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "player", "Lnet/minecraft/world/entity/player/Player;"));
                rep.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    "com/chaosthedude/explorerscompass/item/ExplorersCompassItem",
                    "oalgo$failForPlayer",
                    "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/Identifier;IILnet/minecraft/world/entity/player/Player;)V",
                    false
                ));
                m.instructions.insertBefore(mi, rep);
                m.instructions.remove(mi);
                return 1;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: missing fail call in StructureSearchWorker.fail");
    }

    static boolean processClass(Path inFile, Path outFile, String classKey, boolean checkOnly) throws Exception {
        byte[] data = Files.readAllBytes(inFile);
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        int ch;
        switch (classKey) {
            case "hunternif/mc/impl/atlas/client/gui/GuiAtlas.class" -> ch = patchGuiAtlas(cn, checkOnly);
            case "hunternif/mc/impl/atlas/marker/DimensionMarkersData.class" -> ch = patchDimensionMarkersData(cn, checkOnly);
            case "hunternif/mc/impl/atlas/core/WorldData.class" -> ch = patchWorldData(cn, checkOnly);
            case "com/chaosthedude/explorerscompass/util/StructureUtils.class" -> ch = patchStructureUtils(cn, checkOnly);
            case "com/chaosthedude/explorerscompass/worker/SearchWorkerManager.class" -> ch = patchSearchWorkerManager(cn, checkOnly);
            case "com/chaosthedude/explorerscompass/worker/StructureSearchWorker.class" -> ch = patchStructureSearchWorker(cn, checkOnly);
            case "com/chaosthedude/explorerscompass/item/ExplorersCompassItem.class" -> ch = patchExplorersCompassItem(cn, checkOnly);
            case "com/chaosthedude/naturescompass/worker/BiomeSearchWorker.class" -> ch = patchBiomeSearchWorker(cn, checkOnly);
            case "com/chaosthedude/naturescompass/item/NaturesCompassItem.class" -> ch = patchNaturesCompassItem(cn, checkOnly);
            default -> throw new IllegalArgumentException("Unknown class: " + classKey);
        }
        if (ch > 0 && !checkOnly) {
            byte[] out = writeAndVerify(cn, classKey);
            Files.write(outFile, out);
        }
        return ch > 0;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i += 2) {
            String key = args[i];
            String idx = args[i + 1];
            Path inFile = work.resolve("in_" + idx + ".class");
            Path outFile = work.resolve("out_" + idx + ".class");
            if (processClass(inFile, outFile, key, checkOnly)) {
                pending++;
            }
        }
        System.out.println((checkOnly ? "CHECK" : "APPLY") + " pending=" + pending);
        if (checkOnly && pending > 0) System.exit(2);
    }
}
"""


def compile_patcher(work: Path) -> str:
    asm_jars = find_asm_jars()
    javac = find_java_tool("javac")
    cp = ";".join(str(j) for j in asm_jars)
    src = work / "PatchSlice32AACompass.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run([javac, "-cp", cp, str(src)], cwd=work, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return f"{work};{cp}"


def run_on_jar(jar_path: Path, class_list: list[str], mode: str) -> int:
    if not jar_path.exists():
        raise FileNotFoundError(f"PRECONDITION_MISMATCH: missing JAR {jar_path}")
    with tempfile.TemporaryDirectory(prefix="s32_aac_") as td:
        work = Path(td)
        cp = compile_patcher(work)
        java = find_java_tool("java")
        cmd = [java, "-cp", cp, "PatchSlice32AACompass", mode, str(work)]
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for idx, key in enumerate(class_list):
                if key not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {key} in {jar_path}")
                (work / f"in_{idx}.class").write_bytes(zf.read(key))
                cmd.extend([key, str(idx)])
        r = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
        if r.returncode != 0:
            if mode == "check" and r.returncode == 2:
                return 2
            raise RuntimeError(f"Patcher failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
        if mode == "apply":
            replacements: dict[str, bytes] = {}
            for idx, key in enumerate(class_list):
                out_f = work / f"out_{idx}.class"
                if out_f.exists():
                    replacements[key] = out_f.read_bytes()
            if replacements:
                rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
        return 0


def check_one(jar_path: Path, class_list: list[str]) -> int:
    rc = run_on_jar(jar_path, class_list, "check")
    if rc == 0:
        print(f"ALREADY_PATCHED {jar_path.name}")
    else:
        print(f"NEEDS_PATCH {jar_path.name}")
    return rc


def apply_one(jar_path: Path, class_list: list[str]) -> int:
    run_on_jar(jar_path, class_list, "apply")
    print(f"APPLIED {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


def self_test_pair(label: str, src_jar: Path, class_list: list[str]) -> bool:
    with tempfile.TemporaryDirectory(prefix=f"s32_st_{label}_") as td:
        t = Path(td)
        a, b, c = t / "a.jar", t / "b.jar", t / "c.jar"
        shutil.copy2(src_jar, a)
        shutil.copy2(src_jar, b)
        rc1 = apply_one(a, class_list)
        chk = check_one(a, class_list)
        h1 = sha256_file(a)
        rc2 = apply_one(a, class_list)
        h2 = sha256_file(a)
        apply_one(b, class_list)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(c, "w") as zout:
            zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        try:
            check_one(c, class_list)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
            bad_jij = [
                i.filename for i in zf.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        ok = idem and det and neg and tz is None and dups == 0 and not bad_jij
        print(f"SELF_TEST[{label}] IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}")
        return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--target", choices=["aa", "compass", "all"], default="all")
    ap.add_argument("--aa-jar", type=Path, default=DEFAULT_AA_JAR)
    ap.add_argument("--compass-jar", type=Path, default=DEFAULT_COMPASS_JAR)
    args = ap.parse_args()

    pairs = []
    if args.target in ("aa", "all"):
        pairs.append(("aa", args.aa_jar, AA_CLASSES))
    if args.target in ("compass", "all"):
        pairs.append(("compass", args.compass_jar, COMPASS_CLASSES))

    if args.check:
        rc = 0
        for _, jar, cls in pairs:
            r = check_one(jar, cls)
            if r != 0:
                rc = r
        return rc
    if args.apply:
        for _, jar, cls in pairs:
            apply_one(jar, cls)
        return 0
    ok = True
    for label, jar, cls in pairs:
        if not self_test_pair(label, jar, cls):
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
