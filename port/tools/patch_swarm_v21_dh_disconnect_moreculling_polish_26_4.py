#!/usr/bin/env python3
"""Deterministic JAR patcher for DH disconnect error spam, MoreCulling boot stall &
cull-shape race, Hexerei cauldron particle texture, Immersive Petroleum missing sound
events, and Goety Soul Burn screen overlay texture on MC 26.4.

Targets (--target):
  dh          DistantHorizons-3.4.1-26.4-fabric-neoforge.jar (preserves PR #314):
              Removes the null-environment assertion in AbstractTrackableMessage.<init>()
              so late in-flight FullDataSourceResponseMessage packets arriving during
              disconnect decode cleanly and are dropped by NetworkSession.tryHandleMessage
              instead of spamming Netty ERROR dumps ("Message can't be created if no world
              is loaded.").
  moreculling moreculling-neoforge-26.4-1.10.0-beta.1.jar (preserves patch_client_qol):
              1) Skips the redundant initial-boot eager iteration over all 2.1M+
                 BlockStates in CacheUtils.resetAllCache() (~2.44s Render-thread win;
                 subsequent F3+T reloads still refresh normally).
              2) Adds ACC_VOLATILE to BlockStateBase_moreMixin.moreculling$emptyFaces
                 and moreculling$hasTextureTranslucency, plus a lazy-init guard in
                 moreculling$hasTextureTranslucency(Direction).
              3) Fixes the Sodium worker NPE race in BlockStateBase_cullShapeMixin:
                 adds ACC_VOLATILE to moreculling$cullingShapesByFace, populates a local
                 VoxelShape[] with null->Shapes.empty() guards BEFORE volatile publication
                 in moreculling$initCustomCullingShape(), and removes the premature
                 EMPTY_OCCLUSION_SHAPES pre-store in moreculling$getFaceCullingShape()
                 with single-volatile-read + null-safe Shapes.empty() fallbacks.
  goety       goety-3.2.3.jar (preserves PR #351, #385):
              Fixes ScreenEffectRendererMixin.<clinit>() passing "block/soul_burn" to
              MC 26.4 Sheets.BLOCKS_MAPPER (which already prepends "block/"), replacing
              the LDC with "soul_burn" so the Soul Burn screen overlay resolves to
              goety:block/soul_burn instead of missingno goety:block/block/soul_burn.
  hexerei     hexerei-26.4.jar (preserves PR #270, #301, #314):
              Copies assets/hexerei/textures/block/cauldron_particle.png to
              assets/hexerei/textures/particle/cauldron_particle.png so
              assets/hexerei/particles/cauldron_particle.json resolves with 0 WARNs.
  ie          ImmersiveEngineering-Suite-26.4.jar:
              Adds missing motorboat_engine and gas_generator entries to
              assets/immersivepetroleum/sounds.json backed by the bundled
              immersiveengineering:diesel_generator OGG, eliminating SoundEngine WARNs.

Zero mixins added; ASM targets use ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS
+ explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

DH_CLASS = "com/seibel/distanthorizons/core/network/messages/AbstractTrackableMessage.class"
MC_CACHE_CLASS = "ca/fxco/moreculling/utils/CacheUtils.class"
MC_STATE_MIXIN = "ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin.class"
MC_CULL_SHAPE_MIXIN = "ca/fxco/moreculling/mixin/models/cullshape/BlockStateBase_cullShapeMixin.class"
GOETY_SCREEN_MIXIN = "com/Polarice3/Goety/mixin/ScreenEffectRendererMixin.class"

HEX_PARTICLE_JSON = "assets/hexerei/particles/cauldron_particle.json"
HEX_SRC_PNG = "assets/hexerei/textures/block/cauldron_particle.png"
HEX_DST_PNG = "assets/hexerei/textures/particle/cauldron_particle.png"

IE_SOUNDS_JSON = "assets/immersivepetroleum/sounds.json"
IE_DIESEL_OGG = "assets/immersiveengineering/sounds/diesel_generator.ogg"
IE_MISSING_SOUNDS = {
    "motorboat_engine": {
        "category": "neutral",
        "sounds": ["immersiveengineering:diesel_generator"],
        "subtitle": "subtitle.immersivepetroleum.motorboat_engine",
    },
    "gas_generator": {
        "category": "block",
        "sounds": ["immersiveengineering:diesel_generator"],
        "subtitle": "subtitle.immersivepetroleum.gas_generator",
    },
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class PolishAsmPatcher implements Opcodes {
    private static final String DH_OWNER =
            "com/seibel/distanthorizons/core/network/messages/AbstractTrackableMessage";
    private static final String DH_SUPER =
            "com/seibel/distanthorizons/core/network/messages/AbstractNetworkMessage";
    private static final String DH_ENV =
            "com/seibel/distanthorizons/core/world/EWorldEnvironment";
    private static final String DH_SHARED_API =
            "com/seibel/distanthorizons/core/api/internal/SharedApi";
    private static final String DH_LOD_UTIL =
            "com/seibel/distanthorizons/core/util/LodUtil";

    private static final String MC_CACHE = "ca/fxco/moreculling/utils/CacheUtils";
    private static final String MC_MAIN = "ca/fxco/moreculling/MoreCulling";
    private static final String MC_STATE =
            "ca/fxco/moreculling/mixin/blockstates/BlockStateBase_moreMixin";
    private static final String MC_CULL =
            "ca/fxco/moreculling/mixin/models/cullshape/BlockStateBase_cullShapeMixin";
    private static final String MC_FLAG = "oalgo$initialLoadSkipped";
    private static final String VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String VOXEL_SHAPE_ARR = "[Lnet/minecraft/world/phys/shapes/VoxelShape;";
    private static final String SHAPES = "net/minecraft/world/phys/shapes/Shapes";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String DIRECTION_ARR = "[Lnet/minecraft/core/Direction;";

    private static final String GOETY_SCREEN = "com/Polarice3/Goety/mixin/ScreenEffectRendererMixin";
    private static final String GOETY_MAIN = "com/Polarice3/Goety/Goety";
    private static final String SHEETS = "net/minecraft/client/renderer/Sheets";
    private static final String SPRITE_MAPPER =
            "net/minecraft/client/renderer/SpriteMapper";
    private static final String SPRITE_ID_DESC =
            "Lnet/minecraft/client/resources/model/sprite/SpriteId;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PolishAsmPatcher <dh|moreculling|goety> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        boolean pending;
        try {
            if ("dh".equals(target)) {
                pending = patchDh(dir, apply);
            } else if ("moreculling".equals(target)) {
                pending = patchMoreCulling(dir, apply);
            } else if ("goety".equals(target)) {
                pending = patchGoety(dir, apply);
            } else {
                System.err.println("Unknown target: " + target);
                System.exit(2);
                return;
            }
        } catch (IllegalStateException e) {
            System.err.println(e.getMessage());
            System.exit(2);
            return;
        }
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path path) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(path));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path path, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(path, cw.toByteArray());
    }

    private static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return fn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean patchDh(Path dir, boolean apply) throws IOException {
        Path path = dir.resolve(DH_OWNER + ".class");
        ClassNode cn = readClass(path);
        if (findField(cn, "LAST_MESSAGE_ID_REF") == null || findField(cn, "futureId") == null) {
            throw new IllegalStateException("Precondition failed: AbstractTrackableMessage missing expected fields");
        }
        MethodNode ctor = requireMethod(cn, "<init>", "()V");
        boolean hasAssert = hasMethodCall(ctor, DH_LOD_UTIL, "assertTrue", "(ZLjava/lang/String;)V");
        boolean hasGetEnv = hasMethodCall(ctor, DH_SHARED_API, "getEnvironment", "()L" + DH_ENV + ";");
        if (!hasGetEnv) {
            throw new IllegalStateException("Precondition failed: AbstractTrackableMessage.<init> missing getEnvironment");
        }
        if (!hasAssert) {
            return false;
        }
        if (!apply) {
            return true;
        }

        ctor.instructions.clear();
        ctor.tryCatchBlocks.clear();
        if (ctor.localVariables != null) {
            ctor.localVariables.clear();
        }
        LabelNode lNotServer = new LabelNode();
        LabelNode lShift = new LabelNode();
        InsnList il = ctor.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, DH_SUPER, "<init>", "()V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, DH_SHARED_API, "getEnvironment", "()L" + DH_ENV + ";", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, DH_OWNER, "LAST_MESSAGE_ID_REF", "Ljava/util/concurrent/atomic/AtomicInteger;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicInteger", "getAndIncrement", "()I", false));
        il.add(new InsnNode(I2L));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, DH_ENV, "SERVER_ONLY", "L" + DH_ENV + ";"));
        il.add(new JumpInsnNode(IF_ACMPNE, lNotServer));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(GOTO, lShift));

        il.add(lNotServer);
        il.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{DH_OWNER, DH_ENV, LONG},
                1,
                new Object[]{LONG}));
        il.add(new InsnNode(ICONST_0));

        il.add(lShift);
        il.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{DH_OWNER, DH_ENV, LONG},
                2,
                new Object[]{LONG, INTEGER}));
        il.add(new IntInsnNode(BIPUSH, 31));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(I2L));
        il.add(new InsnNode(LOR));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, DH_OWNER, "futureId", "J"));
        il.add(new InsnNode(RETURN));

        writeClass(path, cn);
        return true;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean patchMoreCulling(Path dir, boolean apply) throws IOException {
        Path pCache = dir.resolve(MC_CACHE + ".class");
        Path pState = dir.resolve(MC_STATE + ".class");
        Path pCull = dir.resolve(MC_CULL + ".class");

        ClassNode cnCache = readClass(pCache);
        ClassNode cnState = readClass(pState);
        ClassNode cnCull = readClass(pCull);

        MethodNode resetAll = requireMethod(cnCache, "resetAllCache", "()V");
        MethodNode hasTrans = requireMethod(
                cnState, "moreculling$hasTextureTranslucency", "(Lnet/minecraft/core/Direction;)Z");
        requireMethod(cnState, "moreculling$hasQuadsOnSide", "(Lnet/minecraft/core/Direction;)Z");
        FieldNode fEmptyFaces = findField(cnState, "moreculling$emptyFaces");
        FieldNode fHasTrans = findField(cnState, "moreculling$hasTextureTranslucency");
        if (fEmptyFaces == null || fHasTrans == null) {
            throw new IllegalStateException("Precondition failed: BlockStateBase_moreMixin missing expected fields");
        }

        FieldNode fCullShapes = findField(cnCull, "moreculling$cullingShapesByFace");
        if (fCullShapes == null || !VOXEL_SHAPE_ARR.equals(fCullShapes.desc)
                || findField(cnCull, "DIRECTIONS") == null
                || findField(cnCull, "EMPTY_OCCLUSION_SHAPES") == null) {
            throw new IllegalStateException(
                    "Precondition failed: BlockStateBase_cullShapeMixin missing expected fields");
        }
        MethodNode initCull = requireMethod(cnCull, "moreculling$initCustomCullingShape", "()V");
        MethodNode getFaceCull = requireMethod(
                cnCull,
                "moreculling$getFaceCullingShape",
                "(L" + DIRECTION + ";)L" + VOXEL_SHAPE + ";");

        boolean cacheDone = findField(cnCache, MC_FLAG) != null;
        boolean stateGuardDone = hasMethodCall(
                hasTrans, MC_STATE, "moreculling$hasQuadsOnSide", "(Lnet/minecraft/core/Direction;)Z");
        boolean stateVolDone = (fEmptyFaces.access & ACC_VOLATILE) != 0
                && (fHasTrans.access & ACC_VOLATILE) != 0;

        // Inspect BlockStateBase_cullShapeMixin.moreculling$initCustomCullingShape()
        // Original unsafe tail starts with:
        //   ALOAD 0; GETSTATIC DIRECTIONS; ARRAYLENGTH; ANEWARRAY VoxelShape; PUTFIELD cullingShapesByFace
        // Patched safe tail starts with:
        //   GETSTATIC DIRECTIONS; ARRAYLENGTH; ANEWARRAY VoxelShape; ASTORE 2
        //   ... and finishes with ALOAD 0; ALOAD 2; PUTFIELD cullingShapesByFace; RETURN
        AbstractInsnNode unsafeAllocStart = null;
        boolean initSafePatched = false;
        for (AbstractInsnNode n = initCull.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                AbstractInsnNode a1 = nextReal(n.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                if (a1 instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && MC_CULL.equals(fi.owner) && "DIRECTIONS".equals(fi.name)
                        && a2 instanceof InsnNode && a2.getOpcode() == ARRAYLENGTH
                        && a3 instanceof TypeInsnNode ti && ti.getOpcode() == ANEWARRAY
                        && VOXEL_SHAPE.equals(ti.desc)
                        && a4 instanceof FieldInsnNode pf && pf.getOpcode() == PUTFIELD
                        && MC_CULL.equals(pf.owner) && "moreculling$cullingShapesByFace".equals(pf.name)) {
                    if (unsafeAllocStart != null) {
                        throw new IllegalStateException("Multiple unsafe alloc sites in initCustomCullingShape");
                    }
                    unsafeAllocStart = n;
                }
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && MC_CULL.equals(fi.owner) && "DIRECTIONS".equals(fi.name)) {
                AbstractInsnNode a1 = nextReal(n.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                if (a1 instanceof InsnNode && a1.getOpcode() == ARRAYLENGTH
                        && a2 instanceof TypeInsnNode ti && ti.getOpcode() == ANEWARRAY
                        && VOXEL_SHAPE.equals(ti.desc)
                        && a3 instanceof VarInsnNode st && st.getOpcode() == ASTORE && st.var == 2) {
                    initSafePatched = true;
                }
            }
        }
        if ((unsafeAllocStart == null) == (!initSafePatched)) {
            throw new IllegalStateException(
                    "Precondition failed in initCustomCullingShape: unsafe="
                            + (unsafeAllocStart != null) + " patched=" + initSafePatched);
        }

        // Inspect BlockStateBase_cullShapeMixin.moreculling$getFaceCullingShape(Direction)
        boolean getFaceHasPreStore = false;
        boolean getFaceHasShapesEmpty = hasMethodCall(
                getFaceCull, SHAPES, "empty", "()L" + VOXEL_SHAPE + ";");
        boolean getFaceCallsInit = hasMethodCall(
                getFaceCull, MC_CULL, "moreculling$initCustomCullingShape", "()V");
        for (AbstractInsnNode n = getFaceCull.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && MC_CULL.equals(fi.owner) && "EMPTY_OCCLUSION_SHAPES".equals(fi.name)) {
                getFaceHasPreStore = true;
            }
        }
        if (!getFaceCallsInit) {
            throw new IllegalStateException(
                    "Precondition failed: getFaceCullingShape missing initCustomCullingShape call");
        }
        boolean getFaceDone = !getFaceHasPreStore && getFaceHasShapesEmpty;
        if (!getFaceDone && !getFaceHasPreStore) {
            throw new IllegalStateException(
                    "Precondition failed: unexpected getFaceCullingShape bytecode");
        }

        boolean cullVolDone = (fCullShapes.access & ACC_VOLATILE) != 0;
        boolean cullDone = cullVolDone && initSafePatched && getFaceDone;

        if (cacheDone && stateGuardDone && stateVolDone && cullDone) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!cacheDone) {
            cnCache.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, MC_FLAG, "Z", null, null));
            LabelNode lProceed = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new FieldInsnNode(GETSTATIC, MC_CACHE, MC_FLAG, "Z"));
            guard.add(new JumpInsnNode(IFNE, lProceed));
            guard.add(new InsnNode(ICONST_1));
            guard.add(new FieldInsnNode(PUTSTATIC, MC_CACHE, MC_FLAG, "Z"));
            guard.add(new FieldInsnNode(GETSTATIC, MC_MAIN, "LOGGER", "Lorg/slf4j/Logger;"));
            guard.add(new LdcInsnNode(
                    "Deferred initial MoreCulling cache init to lazy on-demand population"));
            guard.add(new MethodInsnNode(
                    INVOKEINTERFACE, "org/slf4j/Logger", "info", "(Ljava/lang/String;)V", true));
            guard.add(new InsnNode(RETURN));
            guard.add(lProceed);
            guard.add(new FrameNode(F_SAME, 0, null, 0, null));
            resetAll.instructions.insert(guard);
            writeClass(pCache, cnCache);
        }

        boolean stateModified = false;
        if (!stateVolDone) {
            fEmptyFaces.access |= ACC_VOLATILE;
            fHasTrans.access |= ACC_VOLATILE;
            stateModified = true;
        }
        if (!stateGuardDone) {
            LabelNode lReady = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new FieldInsnNode(GETFIELD, MC_STATE, "moreculling$emptyFaces", "B"));
            guard.add(new InsnNode(ICONST_M1));
            guard.add(new JumpInsnNode(IF_ICMPNE, lReady));
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new InsnNode(ACONST_NULL));
            guard.add(new MethodInsnNode(
                    INVOKEVIRTUAL,
                    MC_STATE,
                    "moreculling$hasQuadsOnSide",
                    "(Lnet/minecraft/core/Direction;)Z",
                    false));
            guard.add(new InsnNode(POP));
            guard.add(lReady);
            guard.add(new FrameNode(F_SAME, 0, null, 0, null));
            hasTrans.instructions.insert(guard);
            stateModified = true;
        }
        if (stateModified) {
            writeClass(pState, cnState);
        }

        if (!cullDone) {
            fCullShapes.access |= ACC_VOLATILE;

            if (!initSafePatched) {
                // Locate final RETURN (the shared exit target of the empty/full-block branches).
                AbstractInsnNode lastRet = null;
                for (AbstractInsnNode n = initCull.instructions.getLast(); n != null; n = n.getPrevious()) {
                    if (n.getOpcode() == RETURN) {
                        lastRet = n;
                        break;
                    }
                }
                if (lastRet == null) {
                    throw new IllegalStateException("Missing trailing RETURN in initCustomCullingShape");
                }
                // Walk backwards from lastRet to find the exit LabelNode (before its FrameNode).
                LabelNode exitLabel = null;
                for (AbstractInsnNode n = lastRet.getPrevious(); n != null; n = n.getPrevious()) {
                    if (n instanceof LabelNode ln) {
                        exitLabel = ln;
                        break;
                    }
                    if (n.getOpcode() >= 0) {
                        break;
                    }
                }
                if (exitLabel == null) {
                    throw new IllegalStateException("Missing exit LabelNode before RETURN in initCustomCullingShape");
                }

                // Remove every instruction from unsafeAllocStart up to (exclusive) exitLabel,
                // and remove any existing FrameNode between exitLabel and lastRet so we replace it
                // cleanly with an explicit F_FULL frame.
                AbstractInsnNode cur = unsafeAllocStart;
                while (cur != null && cur != exitLabel) {
                    AbstractInsnNode next = cur.getNext();
                    initCull.instructions.remove(cur);
                    cur = next;
                }
                cur = exitLabel.getNext();
                while (cur != null && cur != lastRet) {
                    AbstractInsnNode next = cur.getNext();
                    if (cur instanceof FrameNode) {
                        initCull.instructions.remove(cur);
                    }
                    cur = next;
                }
                if (initCull.localVariables != null) {
                    initCull.localVariables.clear();
                }

                // Emit race-free local array fill + volatile publish after loop:
                //   VoxelShape[] arr = new VoxelShape[DIRECTIONS.length]; // slot 2
                //   Direction[] dirs = DIRECTIONS;                        // slot 3
                //   int len = dirs.length;                                // slot 4
                //   int i = 0;                                            // slot 5
                //   while (i < len) {
                //       Direction d = dirs[i];                            // slot 6
                //       VoxelShape s = voxelShape.getFaceShape(d);        // slot 7
                //       if (s == null) s = Shapes.empty();
                //       arr[d.ordinal()] = s;
                //       i++;
                //   }
                //   this.moreculling$cullingShapesByFace = arr;
                LabelNode lLoop = new LabelNode();
                LabelNode lStore = new LabelNode();
                LabelNode lPublish = new LabelNode();
                Object[] loopLocals = new Object[] {
                    MC_CULL, VOXEL_SHAPE, VOXEL_SHAPE_ARR, DIRECTION_ARR, INTEGER, INTEGER
                };
                Object[] bodyLocals = new Object[] {
                    MC_CULL, VOXEL_SHAPE, VOXEL_SHAPE_ARR, DIRECTION_ARR, INTEGER, INTEGER, DIRECTION, VOXEL_SHAPE
                };
                InsnList safeTail = new InsnList();
                safeTail.add(new FieldInsnNode(GETSTATIC, MC_CULL, "DIRECTIONS", DIRECTION_ARR));
                safeTail.add(new InsnNode(ARRAYLENGTH));
                safeTail.add(new TypeInsnNode(ANEWARRAY, VOXEL_SHAPE));
                safeTail.add(new VarInsnNode(ASTORE, 2));
                safeTail.add(new FieldInsnNode(GETSTATIC, MC_CULL, "DIRECTIONS", DIRECTION_ARR));
                safeTail.add(new VarInsnNode(ASTORE, 3));
                safeTail.add(new VarInsnNode(ALOAD, 3));
                safeTail.add(new InsnNode(ARRAYLENGTH));
                safeTail.add(new VarInsnNode(ISTORE, 4));
                safeTail.add(new InsnNode(ICONST_0));
                safeTail.add(new VarInsnNode(ISTORE, 5));

                safeTail.add(lLoop);
                safeTail.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
                safeTail.add(new VarInsnNode(ILOAD, 5));
                safeTail.add(new VarInsnNode(ILOAD, 4));
                safeTail.add(new JumpInsnNode(IF_ICMPGE, lPublish));
                safeTail.add(new VarInsnNode(ALOAD, 3));
                safeTail.add(new VarInsnNode(ILOAD, 5));
                safeTail.add(new InsnNode(AALOAD));
                safeTail.add(new VarInsnNode(ASTORE, 6));
                safeTail.add(new VarInsnNode(ALOAD, 1));
                safeTail.add(new VarInsnNode(ALOAD, 6));
                safeTail.add(new MethodInsnNode(
                        INVOKEVIRTUAL, VOXEL_SHAPE, "getFaceShape",
                        "(L" + DIRECTION + ";)L" + VOXEL_SHAPE + ";", false));
                safeTail.add(new VarInsnNode(ASTORE, 7));
                safeTail.add(new VarInsnNode(ALOAD, 7));
                safeTail.add(new JumpInsnNode(IFNONNULL, lStore));
                safeTail.add(new MethodInsnNode(
                        INVOKESTATIC, SHAPES, "empty", "()L" + VOXEL_SHAPE + ";", false));
                safeTail.add(new VarInsnNode(ASTORE, 7));

                safeTail.add(lStore);
                safeTail.add(new FrameNode(F_FULL, bodyLocals.length, bodyLocals, 0, new Object[0]));
                safeTail.add(new VarInsnNode(ALOAD, 2));
                safeTail.add(new VarInsnNode(ALOAD, 6));
                safeTail.add(new MethodInsnNode(INVOKEVIRTUAL, DIRECTION, "ordinal", "()I", false));
                safeTail.add(new VarInsnNode(ALOAD, 7));
                safeTail.add(new InsnNode(AASTORE));
                safeTail.add(new IincInsnNode(5, 1));
                safeTail.add(new JumpInsnNode(GOTO, lLoop));

                safeTail.add(lPublish);
                safeTail.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
                safeTail.add(new VarInsnNode(ALOAD, 0));
                safeTail.add(new VarInsnNode(ALOAD, 2));
                safeTail.add(new FieldInsnNode(PUTFIELD, MC_CULL, "moreculling$cullingShapesByFace", VOXEL_SHAPE_ARR));

                initCull.instructions.insertBefore(exitLabel, safeTail);
                initCull.instructions.insert(
                        exitLabel,
                        new FrameNode(F_FULL, 2, new Object[] { MC_CULL, VOXEL_SHAPE }, 0, new Object[0]));
            }

            if (!getFaceDone) {
                getFaceCull.instructions.clear();
                getFaceCull.tryCatchBlocks.clear();
                if (getFaceCull.localVariables != null) {
                    getFaceCull.localVariables.clear();
                }
                LabelNode lHaveArr = new LabelNode();
                LabelNode lNonNull = new LabelNode();
                InsnList il = getFaceCull.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, MC_CULL, "moreculling$cullingShapesByFace", VOXEL_SHAPE_ARR));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new JumpInsnNode(IFNONNULL, lHaveArr));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, MC_CULL, "moreculling$initCustomCullingShape", "()V", false));
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new FieldInsnNode(GETFIELD, MC_CULL, "moreculling$cullingShapesByFace", VOXEL_SHAPE_ARR));
                il.add(new VarInsnNode(ASTORE, 2));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new JumpInsnNode(IFNONNULL, lHaveArr));
                il.add(new MethodInsnNode(INVOKESTATIC, SHAPES, "empty", "()L" + VOXEL_SHAPE + ";", false));
                il.add(new InsnNode(ARETURN));

                il.add(lHaveArr);
                il.add(new FrameNode(
                        F_FULL, 3, new Object[] { MC_CULL, DIRECTION, VOXEL_SHAPE_ARR }, 0, new Object[0]));
                il.add(new VarInsnNode(ALOAD, 2));
                il.add(new VarInsnNode(ALOAD, 1));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, DIRECTION, "ordinal", "()I", false));
                il.add(new InsnNode(AALOAD));
                il.add(new VarInsnNode(ASTORE, 3));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new JumpInsnNode(IFNONNULL, lNonNull));
                il.add(new MethodInsnNode(INVOKESTATIC, SHAPES, "empty", "()L" + VOXEL_SHAPE + ";", false));
                il.add(new InsnNode(ARETURN));

                il.add(lNonNull);
                il.add(new FrameNode(
                        F_FULL, 4, new Object[] { MC_CULL, DIRECTION, VOXEL_SHAPE_ARR, VOXEL_SHAPE },
                        0, new Object[0]));
                il.add(new VarInsnNode(ALOAD, 3));
                il.add(new InsnNode(ARETURN));
            }

            writeClass(pCull, cnCull);
        }

        return true;
    }

    private static boolean patchGoety(Path dir, boolean apply) throws IOException {
        Path pScreen = dir.resolve(GOETY_SCREEN + ".class");
        ClassNode cn = readClass(pScreen);
        if (findField(cn, "SOUL_BURN") == null) {
            throw new IllegalStateException("Precondition failed: ScreenEffectRendererMixin missing SOUL_BURN");
        }
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");

        LdcInsnNode targetLdc = null;
        int patchedMatches = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && SHEETS.equals(fi.owner) && "BLOCKS_MAPPER".equals(fi.name)) {
                AbstractInsnNode a1 = nextReal(n.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                if (a1 instanceof LdcInsnNode ldc
                        && a2 instanceof MethodInsnNode mLoc && mLoc.getOpcode() == INVOKESTATIC
                        && GOETY_MAIN.equals(mLoc.owner) && "location".equals(mLoc.name)
                        && a3 instanceof MethodInsnNode mApp && mApp.getOpcode() == INVOKEVIRTUAL
                        && SPRITE_MAPPER.equals(mApp.owner) && "apply".equals(mApp.name)
                        && a4 instanceof FieldInsnNode pf && pf.getOpcode() == PUTSTATIC
                        && GOETY_SCREEN.equals(pf.owner) && "SOUL_BURN".equals(pf.name)
                        && SPRITE_ID_DESC.equals(pf.desc)) {
                    if ("block/soul_burn".equals(ldc.cst)) {
                        if (targetLdc != null) {
                            throw new IllegalStateException("Multiple block/soul_burn sites in <clinit>");
                        }
                        targetLdc = ldc;
                    } else if ("soul_burn".equals(ldc.cst)) {
                        patchedMatches++;
                    }
                }
            }
        }

        if (targetLdc == null && patchedMatches == 1) {
            return false;
        }
        if (targetLdc == null || patchedMatches != 0) {
            throw new IllegalStateException(
                    "Precondition failed in ScreenEffectRendererMixin.<clinit>: orig="
                            + (targetLdc != null) + " patched=" + patchedMatches);
        }
        if (!apply) {
            return true;
        }
        targetLdc.cst = "soul_burn";
        writeClass(pScreen, cn);
        return true;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(target: str, mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "PolishAsmPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "PolishAsmPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes] | None = None,
) -> None:
    additions = additions or {}
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".polish_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def handle_asm_target(target: str, entries: tuple[str, ...], jar_path: pathlib.Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in entries:
            if entry not in names:
                print(f"ERROR: {jar_path.name} missing {entry}", file=sys.stderr)
                return 2
        extracted = {entry: zf.read(entry) for entry in entries}

    with tempfile.TemporaryDirectory(prefix=f"polish_{target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(target, "check", work_dir)
        if not apply:
            if rc_check == 0:
                print(f"{jar_path.name} [{target}]: up-to-date")
            elif rc_check == 1:
                print(f"{jar_path.name} [{target}]: pending")
            return rc_check

        if rc_check == 0:
            print(f"{jar_path.name} [{target}]: already up-to-date")
            return 0
        if rc_check != 1:
            return 2

        rc_apply = run_asm(target, "apply", work_dir)
        if rc_apply != 0:
            return 2

        replacements = {entry: (work_dir / entry).read_bytes() for entry in entries}
        rewrite_jar_deterministic(jar_path, replacements)
        print(f"{jar_path.name} [{target}]: patched")
        return 0


def handle_hexerei(jar_path: pathlib.Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if HEX_PARTICLE_JSON not in names or HEX_SRC_PNG not in names:
            print(f"ERROR: {jar_path.name} missing Hexerei cauldron_particle assets", file=sys.stderr)
            return 2
        src_bytes = zf.read(HEX_SRC_PNG)
        existing = zf.read(HEX_DST_PNG) if HEX_DST_PNG in names else None

    pending = existing != src_bytes
    if not apply:
        print(f"{jar_path.name} [hexerei]: {'pending' if pending else 'up-to-date'}")
        return 1 if pending else 0
    if not pending:
        print(f"{jar_path.name} [hexerei]: already up-to-date")
        return 0

    if existing is None:
        rewrite_jar_deterministic(jar_path, {}, additions={HEX_DST_PNG: src_bytes})
    else:
        rewrite_jar_deterministic(jar_path, {HEX_DST_PNG: src_bytes})
    print(f"{jar_path.name} [hexerei]: patched ({HEX_DST_PNG})")
    return 0


def handle_ie(jar_path: pathlib.Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if IE_SOUNDS_JSON not in names or IE_DIESEL_OGG not in names:
            print(f"ERROR: {jar_path.name} missing Immersive Petroleum sounds assets", file=sys.stderr)
            return 2
        obj = json.loads(zf.read(IE_SOUNDS_JSON).decode("utf-8"))

    missing_keys = [k for k in IE_MISSING_SOUNDS if k not in obj]
    if not apply:
        print(f"{jar_path.name} [ie]: {'pending' if missing_keys else 'up-to-date'} missing={missing_keys}")
        return 1 if missing_keys else 0
    if not missing_keys:
        print(f"{jar_path.name} [ie]: already up-to-date")
        return 0

    for k in missing_keys:
        obj[k] = IE_MISSING_SOUNDS[k]
    encoded = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
    rewrite_jar_deterministic(jar_path, {IE_SOUNDS_JSON: encoded})
    print(f"{jar_path.name} [ie]: patched added_sounds={missing_keys}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Patch DH disconnect spam, MoreCulling boot stall/race, Goety Soul Burn, Hexerei particle, and IE sounds"
    )
    parser.add_argument("--target", required=True, choices=("dh", "moreculling", "goety", "hexerei", "ie"))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.target == "dh":
        return handle_asm_target("dh", (DH_CLASS,), args.jar, args.apply)
    if args.target == "moreculling":
        return handle_asm_target(
            "moreculling", (MC_CACHE_CLASS, MC_STATE_MIXIN, MC_CULL_SHAPE_MIXIN), args.jar, args.apply
        )
    if args.target == "goety":
        return handle_asm_target("goety", (GOETY_SCREEN_MIXIN,), args.jar, args.apply)
    if args.target == "hexerei":
        return handle_hexerei(args.jar, args.apply)
    if args.target == "ie":
        return handle_ie(args.jar, args.apply)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
