#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar
Create Schematics & Catnip World Overlay Rendering (MC 26.4 Vulkan).

Fixes two critical MC 26.4 port bugs that completely broke Create Schematics
(preview hologram invisible, zero-size bounds, instant print / Schematicannon
empty, selection & bounding outlines invisible):

Root causes:
  1. Discarded StructureTemplate.load(...) return value:
     MC 26.4 changed StructureTemplate.load(HolderGetter, CompoundTag) from a
     mutating void instance method to a static factory returning a new
     StructureTemplate. Both SchematicItem.loadSchematic(Level, ItemStack) and
     PonderSceneRegistry.loadSchematic(InputStream) called StructureTemplate.load
     and POPped the return value, returning the empty `new StructureTemplate()`
     (Vec3i.ZERO size, 0 blocks). This caused SchematicItem.writeSize to stamp
     (0,0,0) bounds, SchematicHandler.setupRenderer to return early without
     creating renderers, and SchematicPrinter / Schematicannon / Instant Print
     to load 0 blocks.
  2. No-op DefaultSuperRenderTypeBuffer & skipped RenderLevelStageEvent:
     - Catnip's DefaultSuperRenderTypeBuffer.draw() called
       SuperRenderTypeBufferPhase.clear(), which built each BufferBuilder and
       immediately closed MeshData without drawing anything.
     - Create's ClientEvents.onRenderWorld, Catnip's
       CatnipNeoforgeClient$ClientEvents.onRenderLevel, and
       SymmetryClientHandler.onRenderWorld subscribed to
       RenderLevelStageEvent.AfterTranslucentParticles /
       AfterTranslucentFeatures, which are skipped entirely under MC 26.4
       Improved Transparency (OIT) and have no SubmitNodeCollector.
     - MultiBufferSource.wrap(DefaultSuperRenderTypeBuffer) returned null for
       getCollector()/getCameraState(), causing BlockEntityRenderHelper to
       submit schematic BlockEntities into a discarded SubmitNodeStorage.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
  1. SchematicItem.loadSchematic: replace POP after StructureTemplate.load with
     ASTORE 2 (assign loaded StructureTemplate to local slot 2).
  2. PonderSceneRegistry.loadSchematic(InputStream): replace POP after
     StructureTemplate.load with ASTORE 1.
  3. SchematicHandler.loadSettings: repair legacy pre-fix schematic items whose
     SCHEMATIC_BOUNDS component is null or Vec3i.ZERO by reloading size via
     oalgo$resolveBounds(ItemStack, Vec3i).
  4. DefaultSuperRenderTypeBuffer: add active SubmitNodeCollector /
     CameraRenderState bridge (oalgo$beginSubmit / oalgo$endSubmit /
     oalgo$getActiveCollector / oalgo$getActiveCameraState) backed by three
     CreateSubmitNodeBufferSource phases (early, default, late) flushed on
     draw() / oalgo$endSubmit().
  5. MultiBufferSource$1: override getCollector() and getCameraState() to
     delegate to DefaultSuperRenderTypeBuffer.oalgo$getActiveCollector() /
     oalgo$getActiveCameraState() so BlockEntityRenderHelper renders schematic
     BlockEntities cleanly.
  6. ClientEvents.onRenderWorld, CatnipNeoforgeClient$ClientEvents.onRenderLevel,
     and SymmetryClientHandler.onRenderWorld: migrate @SubscribeEvent listener
     parameter to NeoForge's SubmitCustomGeometryEvent (works under OIT,
     Classic Transparency, and Iris shaders) and bind
     DefaultSuperRenderTypeBuffer around rendering in try/finally.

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
    "com/simibubi/create/content/schematics/SchematicItem.class",
    "net/createmod/ponder/impl/client/registration/PonderSceneRegistry.class",
    "com/simibubi/create/content/schematics/client/SchematicHandler.class",
    "net/createmod/catnip/api/client/render/DefaultSuperRenderTypeBuffer.class",
    "com/simibubi/create/foundation/render/MultiBufferSource$1.class",
    "com/simibubi/create/foundation/events/ClientEvents.class",
    "net/createmod/catnip/impl/neoforge/CatnipNeoforgeClient$ClientEvents.class",
    "com/simibubi/create/content/equipment/symmetryWand/SymmetryClientHandler.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreateSchematicsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SCHEM_ITEM_REL = "com/simibubi/create/content/schematics/SchematicItem.class";
    static final String SCHEM_ITEM_OWNER = "com/simibubi/create/content/schematics/SchematicItem";
    static final String PONDER_REG_REL = "net/createmod/ponder/impl/client/registration/PonderSceneRegistry.class";
    static final String SCHEM_HANDLER_REL = "com/simibubi/create/content/schematics/client/SchematicHandler.class";
    static final String SCHEM_HANDLER_OWNER = "com/simibubi/create/content/schematics/client/SchematicHandler";
    static final String DSRTB_REL = "net/createmod/catnip/api/client/render/DefaultSuperRenderTypeBuffer.class";
    static final String DSRTB_OWNER = "net/createmod/catnip/api/client/render/DefaultSuperRenderTypeBuffer";
    static final String MBS1_REL = "com/simibubi/create/foundation/render/MultiBufferSource$1.class";
    static final String CREATE_CE_REL = "com/simibubi/create/foundation/events/ClientEvents.class";
    static final String CREATE_CE_OWNER = "com/simibubi/create/foundation/events/ClientEvents";
    static final String CATNIP_CE_REL = "net/createmod/catnip/impl/neoforge/CatnipNeoforgeClient$ClientEvents.class";
    static final String SYM_REL = "com/simibubi/create/content/equipment/symmetryWand/SymmetryClientHandler.class";
    static final String SYM_OWNER = "com/simibubi/create/content/equipment/symmetryWand/SymmetryClientHandler";

    static final String ST_OWNER = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
    static final String ST_LOAD_DESC = "(Lnet/minecraft/core/HolderGetter;Lnet/minecraft/nbt/CompoundTag;)L" + ST_OWNER + ";";

    static final String SNC_OWNER = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String CRS_OWNER = "net/minecraft/client/renderer/state/level/CameraRenderState";
    static final String LRS_OWNER = "net/minecraft/client/renderer/state/level/LevelRenderState";
    static final String CSNBS_OWNER = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource";
    static final String SCGE_OWNER = "net/neoforged/neoforge/client/event/SubmitCustomGeometryEvent";
    static final String SCGE_DESC = "(L" + SCGE_OWNER + ";)V";
    static final String RLSE_ATP_OWNER = "net/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentParticles";
    static final String RLSE_ATP_DESC = "(L" + RLSE_ATP_OWNER + ";)V";
    static final String RLSE_ATF_OWNER = "net/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentFeatures";
    static final String RLSE_ATF_DESC = "(L" + RLSE_ATF_OWNER + ";)V";
    static final String RT_OWNER = "net/minecraft/client/renderer/rendertype/RenderType";
    static final String VC_OWNER = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String POSE_OWNER = "com/mojang/blaze3d/vertex/PoseStack";
    static final String MC_OWNER = "net/minecraft/client/Minecraft";
    static final String LR_OWNER = "net/minecraft/client/renderer/LevelRenderer";

    static final String F_ACTIVE_COLLECTOR = "oalgo$activeCollector";
    static final String F_ACTIVE_CAMERA = "oalgo$activeCameraState";
    static final String F_EARLY_SUBMIT = "oalgo$earlySubmit";
    static final String F_DEFAULT_SUBMIT = "oalgo$defaultSubmit";
    static final String F_LATE_SUBMIT = "oalgo$lateSubmit";

    static final String M_BEGIN_SUBMIT = "oalgo$beginSubmit";
    static final String M_BEGIN_SUBMIT_DESC = "(L" + SNC_OWNER + ";L" + CRS_OWNER + ";)V";
    static final String M_END_SUBMIT = "oalgo$endSubmit";
    static final String M_GET_COLLECTOR = "oalgo$getActiveCollector";
    static final String M_GET_CAMERA = "oalgo$getActiveCameraState";
    static final String M_RESOLVE_BOUNDS = "oalgo$resolveBounds";
    static final String M_RESOLVE_BOUNDS_DESC = "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/Vec3i;)Lnet/minecraft/core/Vec3i;";
    static final String M_RENDER_BODY = "oalgo$renderWorldBody";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21CreateSchematicsPatcher <check|apply> <inDir> <outDir>");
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

        int[] statuses = new int[8];
        statuses[0] = processTemplateLoadStore(
            inDir, outDir, checkOnly, SCHEM_ITEM_REL,
            "loadSchematic",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)L" + ST_OWNER + ";",
            2
        );
        statuses[1] = processTemplateLoadStore(
            inDir, outDir, checkOnly, PONDER_REG_REL,
            "loadSchematic",
            "(Ljava/io/InputStream;)L" + ST_OWNER + ";",
            1
        );
        statuses[2] = processSchematicHandler(inDir, outDir, checkOnly);
        statuses[3] = processDefaultSuperRenderTypeBuffer(inDir, outDir, checkOnly);
        statuses[4] = processMultiBufferSource1(inDir, outDir, checkOnly);
        statuses[5] = processWorldRenderEventWrapper(
            inDir, outDir, checkOnly, CREATE_CE_REL, CREATE_CE_OWNER,
            "onRenderWorld", RLSE_ATP_OWNER, RLSE_ATP_DESC
        );
        statuses[6] = processCatnipClientEvents(inDir, outDir, checkOnly);
        statuses[7] = processWorldRenderEventWrapper(
            inDir, outDir, checkOnly, SYM_REL, SYM_OWNER,
            "onRenderWorld", RLSE_ATP_OWNER, RLSE_ATP_DESC
        );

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
                System.out.println("CHECK_OK: all 8 Create/Catnip schematic classes already patched");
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

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return f;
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

    // 1 & 2: Replace POP after StructureTemplate.load(...) with ASTORE targetSlot
    static int processTemplateLoadStore(
        Path inDir, Path outDir, boolean checkOnly, String rel,
        String methodName, String methodDesc, int targetSlot
    ) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing " + rel + " " + methodName + methodDesc);
            return RC_PRECOND_FAIL;
        }
        List<MethodInsnNode> loadCalls = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && ST_OWNER.equals(mi.owner)
                && "load".equals(mi.name)
                && ST_LOAD_DESC.equals(mi.desc)) {
                loadCalls.add(mi);
            }
        }
        if (loadCalls.size() != 1) {
            System.err.println("PRECOND_FAIL: expected 1 StructureTemplate.load in " + rel + ", got " + loadCalls.size());
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode after = nextRealInsn(loadCalls.get(0));
        if (after instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == targetSlot) {
            return RC_OK;
        }
        if (after == null || after.getOpcode() != Opcodes.POP) {
            System.err.println("PRECOND_FAIL: expected POP after StructureTemplate.load in " + rel);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;
        mn.instructions.set(after, new VarInsnNode(Opcodes.ASTORE, targetSlot));
        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // 3: SchematicHandler.loadSettings -> repair zero/null bounds on legacy schematic items
    static int processSchematicHandler(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(SCHEM_HANDLER_REL), crBox);
        MethodNode mn = findMethod(cn, "loadSettings", "(Lnet/minecraft/world/item/ItemStack;)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing SchematicHandler.loadSettings");
            return RC_PRECOND_FAIL;
        }
        boolean hasHelper = findMethod(cn, M_RESOLVE_BOUNDS, M_RESOLVE_BOUNDS_DESC) != null;
        boolean hasCall = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi
                && SCHEM_HANDLER_OWNER.equals(mi.owner)
                && M_RESOLVE_BOUNDS.equals(mi.name)
                && M_RESOLVE_BOUNDS_DESC.equals(mi.desc)) {
                hasCall = true;
            }
        }
        if (hasHelper && hasCall) return RC_OK;
        if (hasHelper != hasCall) {
            System.err.println("PRECOND_FAIL: inconsistent SchematicHandler patch state");
            return RC_PRECOND_FAIL;
        }

        // Locate: GETSTATIC AllDataComponents.SCHEMATIC_BOUNDS -> INVOKEVIRTUAL ItemStack.get -> CHECKCAST Vec3i -> ASTORE 4
        AbstractInsnNode astore4 = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && "com/simibubi/create/AllDataComponents".equals(fi.owner)
                && "SCHEMATIC_BOUNDS".equals(fi.name)) {
                AbstractInsnNode n1 = nextRealInsn(fi);
                AbstractInsnNode n2 = nextRealInsn(n1);
                AbstractInsnNode n3 = nextRealInsn(n2);
                if (n1 instanceof MethodInsnNode m1 && "get".equals(m1.name)
                    && n2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && "net/minecraft/core/Vec3i".equals(t2.desc)
                    && n3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ASTORE && v3.var == 4) {
                    astore4 = n3;
                    break;
                }
            }
        }
        if (astore4 == null) {
            System.err.println("PRECOND_FAIL: SchematicHandler.loadSettings SCHEMATIC_BOUNDS pattern not found");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCHEM_HANDLER_OWNER, M_RESOLVE_BOUNDS, M_RESOLVE_BOUNDS_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.insert(astore4, ins);

        // Add private static Vec3i oalgo$resolveBounds(ItemStack stack, Vec3i size)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            M_RESOLVE_BOUNDS, M_RESOLVE_BOUNDS_DESC, null, null
        );
        LabelNode lCompute = new LabelNode();
        LabelNode lRetOrig = new LabelNode();
        Object[] fBase = new Object[]{"net/minecraft/world/item/ItemStack", "net/minecraft/core/Vec3i"};

        // if (size != null && !size.equals(Vec3i.ZERO)) return size;
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lCompute));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Vec3i", "ZERO", "Lnet/minecraft/core/Vec3i;"));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Vec3i", "equals", "(Ljava/lang/Object;)Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lCompute));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));

        helper.instructions.add(lCompute);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, fBase.length, fBase, 0, new Object[0]));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, SCHEM_ITEM_OWNER, "loadSchematic",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)L" + ST_OWNER + ";", false
        ));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ST_OWNER, "getSize", "()Lnet/minecraft/core/Vec3i;", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Vec3i", "ZERO", "Lnet/minecraft/core/Vec3i;"));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Vec3i", "equals", "(Ljava/lang/Object;)Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRetOrig));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/simibubi/create/AllDataComponents", "SCHEMATIC_BOUNDS", "Lnet/minecraft/core/component/DataComponentType;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "set", "(Lnet/minecraft/core/component/DataComponentType;Ljava/lang/Object;)Ljava/lang/Object;", false));
        helper.instructions.add(new InsnNode(Opcodes.POP));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));

        helper.instructions.add(lRetOrig);
        helper.instructions.add(new FrameNode(Opcodes.F_FULL, fBase.length, fBase, 0, new Object[0]));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(helper);
        writeClass(outDir, SCHEM_HANDLER_REL, crBox[0], cn);
        return RC_OK;
    }

    // 4: DefaultSuperRenderTypeBuffer -> real SubmitNodeCollector bridge
    static int processDefaultSuperRenderTypeBuffer(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(DSRTB_REL), crBox);

        MethodNode mEarly = findMethod(cn, "getEarlyBuffer", "(L" + RT_OWNER + ";)L" + VC_OWNER + ";");
        MethodNode mDef = findMethod(cn, "getBuffer", "(L" + RT_OWNER + ";)L" + VC_OWNER + ";");
        MethodNode mLate = findMethod(cn, "getLateBuffer", "(L" + RT_OWNER + ";)L" + VC_OWNER + ";");
        MethodNode mDraw0 = findMethod(cn, "draw", "()V");
        MethodNode mDraw1 = findMethod(cn, "draw", "(L" + RT_OWNER + ";)V");
        if (mEarly == null || mDef == null || mLate == null || mDraw0 == null || mDraw1 == null) {
            System.err.println("PRECOND_FAIL: missing expected methods in DefaultSuperRenderTypeBuffer");
            return RC_PRECOND_FAIL;
        }

        boolean hasFields = findField(cn, F_ACTIVE_COLLECTOR) != null
            && findField(cn, F_ACTIVE_CAMERA) != null
            && findField(cn, F_EARLY_SUBMIT) != null
            && findField(cn, F_DEFAULT_SUBMIT) != null
            && findField(cn, F_LATE_SUBMIT) != null;
        boolean hasHelpers = findMethod(cn, M_BEGIN_SUBMIT, M_BEGIN_SUBMIT_DESC) != null
            && findMethod(cn, M_END_SUBMIT, "()V") != null
            && findMethod(cn, M_GET_COLLECTOR, "()L" + SNC_OWNER + ";") != null
            && findMethod(cn, M_GET_CAMERA, "()L" + CRS_OWNER + ";") != null;

        if (hasFields && hasHelpers) return RC_OK;
        if (hasFields || hasHelpers) {
            System.err.println("PRECOND_FAIL: partial DefaultSuperRenderTypeBuffer patch state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // Add static fields
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_ACTIVE_COLLECTOR, "L" + SNC_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_ACTIVE_CAMERA, "L" + CRS_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_EARLY_SUBMIT, "L" + CSNBS_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_DEFAULT_SUBMIT, "L" + CSNBS_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, F_LATE_SUBMIT, "L" + CSNBS_OWNER + ";", null, null));

        // Add oalgo$beginSubmit(SubmitNodeCollector, CameraRenderState)
        MethodNode mBegin = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_BEGIN_SUBMIT, M_BEGIN_SUBMIT_DESC, null, null);
        LabelNode lNullCol = new LabelNode();
        Object[] fBegin = new Object[]{SNC_OWNER, CRS_OWNER};
        mBegin.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mBegin.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, F_ACTIVE_COLLECTOR, "L" + SNC_OWNER + ";"));
        mBegin.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mBegin.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, F_ACTIVE_CAMERA, "L" + CRS_OWNER + ";"));
        mBegin.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mBegin.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNullCol));
        for (String fld : new String[]{F_EARLY_SUBMIT, F_DEFAULT_SUBMIT, F_LATE_SUBMIT}) {
            mBegin.instructions.add(new TypeInsnNode(Opcodes.NEW, CSNBS_OWNER));
            mBegin.instructions.add(new InsnNode(Opcodes.DUP));
            mBegin.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mBegin.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mBegin.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CSNBS_OWNER, "<init>", "(L" + SNC_OWNER + ";L" + CRS_OWNER + ";)V", false));
            mBegin.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, fld, "L" + CSNBS_OWNER + ";"));
        }
        mBegin.instructions.add(new InsnNode(Opcodes.RETURN));
        mBegin.instructions.add(lNullCol);
        mBegin.instructions.add(new FrameNode(Opcodes.F_FULL, fBegin.length, fBegin, 0, new Object[0]));
        for (String fld : new String[]{F_EARLY_SUBMIT, F_DEFAULT_SUBMIT, F_LATE_SUBMIT}) {
            mBegin.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            mBegin.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, fld, "L" + CSNBS_OWNER + ";"));
        }
        mBegin.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mBegin);

        // Add oalgo$endSubmit()
        MethodNode mEnd = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_END_SUBMIT, "()V", null, null);
        for (String fld : new String[]{F_EARLY_SUBMIT, F_DEFAULT_SUBMIT, F_LATE_SUBMIT}) {
            LabelNode lSkip = new LabelNode();
            mEnd.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DSRTB_OWNER, fld, "L" + CSNBS_OWNER + ";"));
            mEnd.instructions.add(new InsnNode(Opcodes.DUP));
            mEnd.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            mEnd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSNBS_OWNER, "flush", "()V", false));
            LabelNode lAfter = new LabelNode();
            mEnd.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
            mEnd.instructions.add(lSkip);
            mEnd.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 1, new Object[]{CSNBS_OWNER}));
            mEnd.instructions.add(new InsnNode(Opcodes.POP));
            mEnd.instructions.add(lAfter);
            mEnd.instructions.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            mEnd.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            mEnd.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, fld, "L" + CSNBS_OWNER + ";"));
        }
        mEnd.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mEnd.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, F_ACTIVE_COLLECTOR, "L" + SNC_OWNER + ";"));
        mEnd.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mEnd.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, DSRTB_OWNER, F_ACTIVE_CAMERA, "L" + CRS_OWNER + ";"));
        mEnd.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mEnd);

        // Add oalgo$getActiveCollector() and oalgo$getActiveCameraState()
        MethodNode mGetCol = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_GET_COLLECTOR, "()L" + SNC_OWNER + ";", null, null);
        mGetCol.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DSRTB_OWNER, F_ACTIVE_COLLECTOR, "L" + SNC_OWNER + ";"));
        mGetCol.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mGetCol);

        MethodNode mGetCam = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, M_GET_CAMERA, "()L" + CRS_OWNER + ";", null, null);
        mGetCam.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, DSRTB_OWNER, F_ACTIVE_CAMERA, "L" + CRS_OWNER + ";"));
        mGetCam.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mGetCam);

        // Guard getEarlyBuffer / getBuffer / getLateBuffer
        prependBufferDelegate(mEarly, F_EARLY_SUBMIT);
        prependBufferDelegate(mDef, F_DEFAULT_SUBMIT);
        prependBufferDelegate(mLate, F_LATE_SUBMIT);

        // Guard draw() and draw(RenderType)
        prependDrawDelegate(mDraw0, new Object[]{DSRTB_OWNER});
        prependDrawDelegate(mDraw1, new Object[]{DSRTB_OWNER, RT_OWNER});

        writeClass(outDir, DSRTB_REL, crBox[0], cn);
        return RC_OK;
    }

    static void prependBufferDelegate(MethodNode mn, String fieldName) {
        LabelNode lOrig = new LabelNode();
        Object[] locals = new Object[]{DSRTB_OWNER, RT_OWNER};
        InsnList p = new InsnList();
        p.add(new FieldInsnNode(Opcodes.GETSTATIC, DSRTB_OWNER, fieldName, "L" + CSNBS_OWNER + ";"));
        p.add(new InsnNode(Opcodes.DUP));
        p.add(new JumpInsnNode(Opcodes.IFNULL, lOrig));
        p.add(new VarInsnNode(Opcodes.ALOAD, 1));
        p.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSNBS_OWNER, "getBuffer", "(L" + RT_OWNER + ";)L" + VC_OWNER + ";", false));
        p.add(new InsnNode(Opcodes.ARETURN));
        p.add(lOrig);
        p.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 1, new Object[]{CSNBS_OWNER}));
        p.add(new InsnNode(Opcodes.POP));
        mn.instructions.insert(p);
    }

    static void prependDrawDelegate(MethodNode mn, Object[] locals) {
        LabelNode lOrig = new LabelNode();
        InsnList p = new InsnList();
        p.add(new FieldInsnNode(Opcodes.GETSTATIC, DSRTB_OWNER, F_ACTIVE_COLLECTOR, "L" + SNC_OWNER + ";"));
        p.add(new JumpInsnNode(Opcodes.IFNULL, lOrig));
        for (String fld : new String[]{F_EARLY_SUBMIT, F_DEFAULT_SUBMIT, F_LATE_SUBMIT}) {
            LabelNode lSkip = new LabelNode();
            LabelNode lNext = new LabelNode();
            p.add(new FieldInsnNode(Opcodes.GETSTATIC, DSRTB_OWNER, fld, "L" + CSNBS_OWNER + ";"));
            p.add(new InsnNode(Opcodes.DUP));
            p.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            p.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CSNBS_OWNER, "flush", "()V", false));
            p.add(new JumpInsnNode(Opcodes.GOTO, lNext));
            p.add(lSkip);
            p.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 1, new Object[]{CSNBS_OWNER}));
            p.add(new InsnNode(Opcodes.POP));
            p.add(lNext);
            p.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        }
        p.add(new InsnNode(Opcodes.RETURN));
        p.add(lOrig);
        p.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]));
        mn.instructions.insert(p);
    }

    // 5: MultiBufferSource$1 -> expose active SubmitNodeCollector & CameraRenderState
    static int processMultiBufferSource1(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(MBS1_REL), crBox);
        boolean hasCol = findMethod(cn, "getCollector", "()L" + SNC_OWNER + ";") != null;
        boolean hasCam = findMethod(cn, "getCameraState", "()L" + CRS_OWNER + ";") != null;
        if (hasCol && hasCam) return RC_OK;
        if (hasCol || hasCam) {
            System.err.println("PRECOND_FAIL: partial MultiBufferSource$1 patch state");
            return RC_PRECOND_FAIL;
        }
        if (findMethod(cn, "getBuffer", "(L" + RT_OWNER + ";)L" + VC_OWNER + ";") == null) {
            System.err.println("PRECOND_FAIL: MultiBufferSource$1 missing getBuffer");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        MethodNode mCol = new MethodNode(Opcodes.ACC_PUBLIC, "getCollector", "()L" + SNC_OWNER + ";", null, null);
        mCol.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_GET_COLLECTOR, "()L" + SNC_OWNER + ";", false));
        mCol.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mCol);

        MethodNode mCam = new MethodNode(Opcodes.ACC_PUBLIC, "getCameraState", "()L" + CRS_OWNER + ";", null, null);
        mCam.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_GET_CAMERA, "()L" + CRS_OWNER + ";", false));
        mCam.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mCam);

        writeClass(outDir, MBS1_REL, crBox[0], cn);
        return RC_OK;
    }

    // 6 & 8: Migrate @SubscribeEvent RenderLevelStageEvent -> SubmitCustomGeometryEvent with try/finally delegate wrapper
    static int processWorldRenderEventWrapper(
        Path inDir, Path outDir, boolean checkOnly, String rel, String owner,
        String methodName, String oldEventOwner, String oldEventDesc
    ) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);

        MethodNode patchedWrap = findMethod(cn, methodName, SCGE_DESC);
        MethodNode patchedBody = findMethod(cn, M_RENDER_BODY, SCGE_DESC);
        if (patchedWrap != null && patchedBody != null) return RC_OK;
        if (patchedWrap != null || patchedBody != null) {
            System.err.println("PRECOND_FAIL: partial patch state in " + rel);
            return RC_PRECOND_FAIL;
        }

        MethodNode orig = findMethod(cn, methodName, oldEventDesc);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + methodName + oldEventDesc + " in " + rel);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // Move annotations from orig to new @SubscribeEvent wrapper
        List<AnnotationNode> visAnns = orig.visibleAnnotations;
        List<AnnotationNode> invisAnns = orig.invisibleAnnotations;
        orig.visibleAnnotations = null;
        orig.invisibleAnnotations = null;

        // Rename orig -> private static oalgo$renderWorldBody(SubmitCustomGeometryEvent)
        orig.name = M_RENDER_BODY;
        orig.desc = SCGE_DESC;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
        orig.signature = null;
        if (orig.localVariables != null) {
            for (LocalVariableNode lv : orig.localVariables) {
                if (lv.desc != null && lv.desc.equals("L" + oldEventOwner + ";")) {
                    lv.desc = "L" + SCGE_OWNER + ";";
                }
            }
        }
        int rewrites = 0;
        for (AbstractInsnNode insn : orig.instructions) {
            if (insn instanceof MethodInsnNode mi && oldEventOwner.equals(mi.owner)) {
                if ("getPoseStack".equals(mi.name) && ("()L" + POSE_OWNER + ";").equals(mi.desc)) {
                    mi.owner = SCGE_OWNER;
                    rewrites++;
                } else {
                    System.err.println("PRECOND_FAIL: unexpected call on " + oldEventOwner + "." + mi.name + " in " + rel);
                    return RC_PRECOND_FAIL;
                }
            } else if (insn instanceof FrameNode fn && fn.local != null) {
                for (int i = 0; i < fn.local.size(); i++) {
                    if (oldEventOwner.equals(fn.local.get(i))) {
                        fn.local.set(i, SCGE_OWNER);
                    }
                }
            }
        }
        if (rewrites < 1) {
            System.err.println("PRECOND_FAIL: no getPoseStack call rewritten in " + rel);
            return RC_PRECOND_FAIL;
        }

        // Build @SubscribeEvent wrapper:
        // DefaultSuperRenderTypeBuffer.oalgo$beginSubmit(event.getSubmitNodeCollector(), event.getLevelRenderState().cameraRenderState);
        // try { oalgo$renderWorldBody(event); } finally { DefaultSuperRenderTypeBuffer.oalgo$endSubmit(); }
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, methodName, SCGE_DESC, null, null);
        wrapper.visibleAnnotations = visAnns;
        wrapper.invisibleAnnotations = invisAnns;

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        wrapper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getSubmitNodeCollector", "()L" + SNC_OWNER + ";", false));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getLevelRenderState", "()L" + LRS_OWNER + ";", false));
        wrapper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, LRS_OWNER, "cameraRenderState", "L" + CRS_OWNER + ";"));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_BEGIN_SUBMIT, M_BEGIN_SUBMIT_DESC, false));

        wrapper.instructions.add(lTryStart);
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, M_RENDER_BODY, SCGE_DESC, false));
        wrapper.instructions.add(lTryEnd);
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_END_SUBMIT, "()V", false));
        wrapper.instructions.add(new InsnNode(Opcodes.RETURN));

        wrapper.instructions.add(lCatch);
        wrapper.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SCGE_OWNER}, 1, new Object[]{"java/lang/Throwable"}));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        wrapper.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_END_SUBMIT, "()V", false));
        wrapper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wrapper.instructions.add(new InsnNode(Opcodes.ATHROW));

        cn.methods.add(wrapper);
        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // 7: CatnipNeoforgeClient$ClientEvents.onRenderLevel -> SubmitCustomGeometryEvent + bind DefaultSuperRenderTypeBuffer
    static int processCatnipClientEvents(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(CATNIP_CE_REL), crBox);

        if (findMethod(cn, "onRenderLevel", SCGE_DESC) != null) return RC_OK;
        MethodNode orig = findMethod(cn, "onRenderLevel", RLSE_ATF_DESC);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing CatnipNeoforgeClient$ClientEvents.onRenderLevel");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        orig.desc = SCGE_DESC;
        orig.signature = null;
        orig.localVariables = null;
        orig.instructions.clear();
        orig.tryCatchBlocks.clear();

        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        orig.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        orig.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getSubmitNodeCollector", "()L" + SNC_OWNER + ";", false));
        orig.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getLevelRenderState", "()L" + LRS_OWNER + ";", false));
        orig.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, LRS_OWNER, "cameraRenderState", "L" + CRS_OWNER + ";"));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_BEGIN_SUBMIT, M_BEGIN_SUBMIT_DESC, false));

        orig.instructions.add(lTryStart);
        orig.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "net/createmod/catnip/api/client/event/LevelRenderCallback",
            "AFTER_TRANSLUCENT_FEATURES",
            "Lnet/createmod/catnip/api/event/CatnipEvent;"
        ));
        orig.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "net/createmod/catnip/api/event/CatnipEvent",
            "invoker", "()Ljava/lang/Object;", true
        ));
        orig.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/createmod/catnip/api/client/event/LevelRenderCallback"));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        orig.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "levelRenderer", "L" + LR_OWNER + ";"));
        orig.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getLevelRenderState", "()L" + LRS_OWNER + ";", false));
        orig.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCGE_OWNER, "getPoseStack", "()L" + POSE_OWNER + ";", false));
        orig.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "net/createmod/catnip/api/client/event/LevelRenderCallback",
            "onRender",
            "(L" + LR_OWNER + ";L" + LRS_OWNER + ";L" + POSE_OWNER + ";)V", true
        ));
        orig.instructions.add(lTryEnd);
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_END_SUBMIT, "()V", false));
        orig.instructions.add(new InsnNode(Opcodes.RETURN));

        orig.instructions.add(lCatch);
        orig.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{SCGE_OWNER}, 1, new Object[]{"java/lang/Throwable"}));
        orig.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        orig.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DSRTB_OWNER, M_END_SUBMIT, "()V", false));
        orig.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        orig.instructions.add(new InsnNode(Opcodes.ATHROW));

        writeClass(outDir, CATNIP_CE_REL, crBox[0], cn);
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
    java_src = work_dir / "V21CreateSchematicsPatcher.java"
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
        description="Patch Create-Suite-26.4.jar Create Schematics loading and MC 26.4 Vulkan world overlay rendering."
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

    with tempfile.TemporaryDirectory(prefix="v21_create_schematics_") as td:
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
            [java_exe, "-cp", cp, "V21CreateSchematicsPatcher", mode, str(in_dir), str(out_dir)],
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
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
