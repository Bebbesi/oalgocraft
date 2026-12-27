#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for journeymap-neoforge-26.4-6.0.12.jar.

Fixes JourneyMap waypoint/death beacon beam depth-layering & duplicate-stage submission:
  1. WaypointBeaconRenderer (Defect A + Bliss-Vulkan inner beam clipping):
     - Adds private static emitBeamPart(..., int partMask) preserving exact JM beam math,
       coordinates, scroll/rotation flags (bit 0 = inner diamond, bit 1 = outer square),
       while leaving original emitBeam(...) untouched for binary compatibility.
     - Note: JM's original emitBeam(...) always renders BOTH parts regardless of
       showStaticBeam/showRotatingBeam (using those booleans only to control rotation).
       Splitting into emitBeamPart(..., 1) and emitBeamPart(..., 2) ensures each pass emits
       strictly its own geometry (no duplicate opaque outer wall).
     - Splits submitWaypointBeam(...) into two submitCustomGeometry calls:
       * Inner beam: RenderTypes.beaconBeam(JMRenderTypes.WAYPOINT_DEFAULT_BEAM, false)
         with a fresh RGB.floats(renderColor, 1.0f) array (ColorTargetState.DEFAULT,
         DepthStencilState.DEFAULT -> GREATER_THAN_OR_EQUAL, writeDepth=true, solid phase).
         Matches vanilla BeaconRenderer and satisfies Bliss-Vulkan's gl_Color.a >= 1.0 check.
       * Outer beam: RenderTypes.beaconBeam(JMRenderTypes.WAYPOINT_DEFAULT_BEAM, true)
         with the original RGB.floats(renderColor, fadeAlpha * 0.4f) array (translucent,
         writeDepth=false).
     - lambda$submitWaypointBeam$0 invokes emitBeamPart(..., 1); new
       lambda$submitWaypointBeam$1 invokes emitBeamPart(..., 2).
  2. NeoForgeRenderLevelStageEvent (duplicate submit guard):
     - Makes onRenderWorldLastEvent(RenderLevelStageEvent$AfterTranslucentBlocks) a no-op
       (keeping @SubscribeEvent intact) because AfterTranslucentParticles in the same
       LevelRenderer.executeClassicTransparency pass already submits unconditionally.
       (1-frame prepareFrame camera parallax lag is NOT patched here; it requires an
       oalgocraft-client mixin in port-26 running before prepareFrame.)

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, Opcodes.F_NEW,
CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
from jar_tools import AsmNotFoundError, JavaNotFoundError, find_asm_jars, find_java_tool

TMP_ROOT = Path(r"D:\Anti\tmp") if Path(r"D:\Anti\tmp").is_dir() else Path(tempfile.gettempdir())
FALLBACK_JDK_BIN = Path(r"D:\Anti\tools\jdk25\bin")
FALLBACK_ASM_CANDIDATES = [
    Path(r"D:\Anti\tmp\gradle-home\caches\modules-2\files-2.1\org.ow2.asm"),
]
ASM_MODULES = ("asm", "asm-commons", "asm-tree", "asm-analysis", "asm-util")

TARGETS = [
    "journeymap/client/render/ingame/WaypointBeaconRenderer.class",
    "journeymap/client/event/NeoForgeRenderLevelStageEvent.class",
]

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchJMBeaconDepth {
    static int pending = 0;
    static int already = 0;

    static final String WBR = "journeymap/client/render/ingame/WaypointBeaconRenderer";
    static final String EVENT_CLS = "journeymap/client/event/NeoForgeRenderLevelStageEvent";
    static final String SUBMIT_DESC = "(Lnet/minecraft/client/renderer/SubmitNodeCollector;Ljourneymap/client/waypoint/ClientWaypointImpl;ZZ)V";
    static final String EMIT_DESC = "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;FJII[FFFZZ)V";
    static final String EMIT_PART_DESC = "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;FJII[FFFZZI)V";
    static final String LAMBDA_DESC = "(FJ[FZZLcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V";
    static final String RENDER_PART_DESC = "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/mojang/blaze3d/vertex/VertexConsumer;FFFFIIFFFFFFFFFFFF)V";
    static final String AFTER_BLOCKS_DESC = "(Lnet/neoforged/neoforge/client/event/RenderLevelStageEvent$AfterTranslucentBlocks;)V";
    static final String BEACON_BEAM_OWNER = "net/minecraft/client/renderer/rendertype/RenderTypes";
    static final String BEACON_BEAM_DESC = "(Lnet/minecraft/resources/Identifier;Z)Lnet/minecraft/client/renderer/rendertype/RenderType;";
    static final String SUBMIT_GEOM_OWNER = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String SUBMIT_GEOM_NAME = "submitCustomGeometry";
    static final String SUBMIT_GEOM_DESC = "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/rendertype/RenderType;Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;)V";
    static final String RGB_OWNER = "journeymap/client/cartography/color/RGB";
    static final String JM_RT_OWNER = "journeymap/client/render/JMRenderTypes";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String POSE_CLASS = "com/mojang/blaze3d/vertex/PoseStack$Pose";
    static final String VC_CLASS = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String AXIS_CLASS = "com/mojang/math/Axis";

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && isMeta(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassReader vr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vr.accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e
                );
            }
        }
        return out;
    }

    static MethodNode buildEmitBeamPart() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "emitBeamPart", EMIT_PART_DESC, null, null);
        InsnList il = m.instructions;

        // float scale = 1.0f; (slot 13)
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new VarInsnNode(Opcodes.FSTORE, 13));

        // int maxY = minY + height; (slot 14)
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        // float yRot = (float) Math.floorMod(gameTime, 40L) + partialTick; (slot 15)
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new LdcInsnNode(40L));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorMod", "(JJ)J", false));
        il.add(new InsnNode(Opcodes.L2F));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new VarInsnNode(Opcodes.FSTORE, 15));

        // float scroll = -((float)(-gameTime) * 0.2f - (float)Mth.floor((float)(-gameTime) * 0.1f)) * 0.6f; (slot 16)
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new InsnNode(Opcodes.LNEG));
        il.add(new InsnNode(Opcodes.L2F));
        il.add(new LdcInsnNode(0.2f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new InsnNode(Opcodes.LNEG));
        il.add(new InsnNode(Opcodes.L2F));
        il.add(new LdcInsnNode(0.1f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(F)I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new LdcInsnNode(0.6f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new VarInsnNode(Opcodes.FSTORE, 16));

        // float r, g, b, a = color[0..3]; (slots 17..20)
        for (int i = 0; i < 4; i++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_0 + i));
            il.add(new InsnNode(Opcodes.FALOAD));
            il.add(new VarInsnNode(Opcodes.FSTORE, 17 + i));
        }

        // PoseStack ps = new PoseStack(); (slot 21)
        il.add(new TypeInsnNode(Opcodes.NEW, POSE_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSE_STACK, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 21));

        // ps.last().pose().set(pose.pose());
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "last", "()L" + POSE_CLASS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_CLASS, "pose", "()Lorg/joml/Matrix4f;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_CLASS, "pose", "()Lorg/joml/Matrix4f;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix4f", "set", "(Lorg/joml/Matrix4fc;)Lorg/joml/Matrix4f;", false));
        il.add(new InsnNode(Opcodes.POP));

        // ps.last().normal().set(pose.normal());
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "last", "()L" + POSE_CLASS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_CLASS, "normal", "()Lorg/joml/Matrix3f;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_CLASS, "normal", "()Lorg/joml/Matrix3f;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Matrix3f", "set", "(Lorg/joml/Matrix3fc;)Lorg/joml/Matrix3f;", false));
        il.add(new InsnNode(Opcodes.POP));

        // float v0 = -1.0f + scroll; (slot 22)
        il.add(new LdcInsnNode(-1.0f));
        il.add(new VarInsnNode(Opcodes.FLOAD, 16));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new VarInsnNode(Opcodes.FSTORE, 22));

        // Frame covering slots 0..22 (LONG occupies slots 3..4, so 22 array entries)
        Object[] baseFrame = new Object[] {
            POSE_CLASS,       // 0
            VC_CLASS,         // 1
            Opcodes.FLOAT,    // 2
            Opcodes.LONG,     // 3, 4
            Opcodes.INTEGER,  // 5
            Opcodes.INTEGER,  // 6
            "[F",             // 7
            Opcodes.FLOAT,    // 8
            Opcodes.FLOAT,    // 9
            Opcodes.INTEGER,  // 10
            Opcodes.INTEGER,  // 11
            Opcodes.INTEGER,  // 12
            Opcodes.FLOAT,    // 13
            Opcodes.INTEGER,  // 14
            Opcodes.FLOAT,    // 15
            Opcodes.FLOAT,    // 16
            Opcodes.FLOAT,    // 17
            Opcodes.FLOAT,    // 18
            Opcodes.FLOAT,    // 19
            Opcodes.FLOAT,    // 20
            POSE_STACK,       // 21
            Opcodes.FLOAT     // 22
        };
        Object[] outerWithV1 = Arrays.copyOf(baseFrame, baseFrame.length + 1);
        outerWithV1[baseFrame.length] = Opcodes.FLOAT; // 23 = v1Outer

        LabelNode innerRotateDone = new LabelNode();
        LabelNode innerDone = new LabelNode();
        LabelNode outerRotateDone = new LabelNode();
        LabelNode outerDone = new LabelNode();

        // if ((partMask & 1) != 0) { ... inner diamond ... }
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, innerDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));

        // if (!showStaticBeam) rotate
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNE, innerRotateDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, AXIS_CLASS, "YP", "L" + AXIS_CLASS + ";"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 15));
        il.add(new LdcInsnNode(2.25f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new LdcInsnNode(45.0f));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AXIS_CLASS, "rotationDegrees", "(F)Lorg/joml/Quaternionf;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "rotate", "(Lorg/joml/Quaternionfc;)V", false));

        il.add(innerRotateDone);
        il.add(new FrameNode(Opcodes.F_NEW, baseFrame.length, baseFrame, 0, new Object[0]));

        // float v1Inner = (float) height * scale * (0.5f / innerR) + v0; (slot 23)
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.FLOAD, 13));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new LdcInsnNode(0.5f));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new VarInsnNode(Opcodes.FLOAD, 22));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new VarInsnNode(Opcodes.FSTORE, 23));

        // renderPart(ps, vc, r, g, b, a, minY, maxY, 0, innerR, innerR, 0, -innerR, 0, 0, -innerR, 0, 1, v1Inner, v0)
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 17));
        il.add(new VarInsnNode(Opcodes.FLOAD, 18));
        il.add(new VarInsnNode(Opcodes.FLOAD, 19));
        il.add(new VarInsnNode(Opcodes.FLOAD, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 23));
        il.add(new VarInsnNode(Opcodes.FLOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WBR, "renderPart", RENDER_PART_DESC, false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));

        il.add(innerDone);
        il.add(new FrameNode(Opcodes.F_NEW, baseFrame.length, baseFrame, 0, new Object[0]));

        // if ((partMask & 2) != 0) { ... outer square ... }
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, outerDone));

        // float v1Outer = (float) height * scale + v0; (slot 23)
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new VarInsnNode(Opcodes.FLOAD, 13));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new VarInsnNode(Opcodes.FLOAD, 22));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new VarInsnNode(Opcodes.FSTORE, 23));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));

        // if (showRotatingBeam) rotate
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFEQ, outerRotateDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, AXIS_CLASS, "YP", "L" + AXIS_CLASS + ";"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 15));
        il.add(new LdcInsnNode(2.25f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new LdcInsnNode(45.0f));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, AXIS_CLASS, "rotationDegrees", "(F)Lorg/joml/Quaternionf;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "rotate", "(Lorg/joml/Quaternionfc;)V", false));

        il.add(outerRotateDone);
        il.add(new FrameNode(Opcodes.F_NEW, outerWithV1.length, outerWithV1, 0, new Object[0]));

        // renderPart(ps, vc, r, g, b, a, minY, maxY, -outerR, -outerR, outerR, -outerR, -outerR, outerR, outerR, outerR, 0, 1, v1Outer, v0)
        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 17));
        il.add(new VarInsnNode(Opcodes.FLOAD, 18));
        il.add(new VarInsnNode(Opcodes.FLOAD, 19));
        il.add(new VarInsnNode(Opcodes.FLOAD, 20));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new InsnNode(Opcodes.FNEG));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new VarInsnNode(Opcodes.FLOAD, 9));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 23));
        il.add(new VarInsnNode(Opcodes.FLOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WBR, "renderPart", RENDER_PART_DESC, false));

        il.add(new VarInsnNode(Opcodes.ALOAD, 21));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));

        il.add(outerDone);
        il.add(new FrameNode(Opcodes.F_NEW, baseFrame.length, baseFrame, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static MethodNode buildLambdaBody(String name, int partMask) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, LAMBDA_DESC, null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 360));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode(0.2f));
        il.add(new LdcInsnNode(0.25f));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(partMask == 1 ? Opcodes.ICONST_1 : Opcodes.ICONST_2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WBR, "emitBeamPart", EMIT_PART_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static boolean patchWaypointBeaconRenderer(ClassNode cn, boolean checkOnly) {
        MethodNode submit = reqMethod(cn, "submitWaypointBeam", SUBMIT_DESC);
        MethodNode lam0 = reqMethod(cn, "lambda$submitWaypointBeam$0", LAMBDA_DESC);
        reqMethod(cn, "emitBeam", EMIT_DESC);
        reqMethod(cn, "renderPart", RENDER_PART_DESC);

        boolean hasEmitPart = findMethod(cn, "emitBeamPart", EMIT_PART_DESC) != null;
        boolean hasLam1 = findMethod(cn, "lambda$submitWaypointBeam$1", LAMBDA_DESC) != null;

        int beaconCalls = 0;
        boolean sawOpaque = false;
        boolean sawTranslucent = false;
        int submitCalls = 0;
        MethodInsnNode firstBeacon = null;
        MethodInsnNode firstSubmit = null;
        InvokeDynamicInsnNode firstIndy = null;

        for (AbstractInsnNode n = submit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(BEACON_BEAM_OWNER) && mi.name.equals("beaconBeam") && mi.desc.equals(BEACON_BEAM_DESC)) {
                    beaconCalls++;
                    if (firstBeacon == null) firstBeacon = mi;
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) sawOpaque = true;
                    if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) sawTranslucent = true;
                } else if (mi.owner.equals(SUBMIT_GEOM_OWNER) && mi.name.equals(SUBMIT_GEOM_NAME) && mi.desc.equals(SUBMIT_GEOM_DESC)) {
                    submitCalls++;
                    if (firstSubmit == null) firstSubmit = mi;
                }
            } else if (n instanceof InvokeDynamicInsnNode indy && indy.name.equals("render") && indy.desc.equals("(FJ[FZZ)Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;")) {
                if (firstIndy == null) firstIndy = indy;
            }
        }

        if (hasEmitPart && hasLam1 && beaconCalls == 2 && sawOpaque && sawTranslucent && submitCalls == 2) {
            already++;
            return false;
        }
        if (hasEmitPart || hasLam1 || beaconCalls != 1 || !sawTranslucent || submitCalls != 1 || firstBeacon == null || firstSubmit == null || firstIndy == null) {
            throw new IllegalStateException(
                "Unexpected WaypointBeaconRenderer state: hasEmitPart=" + hasEmitPart + " hasLam1=" + hasLam1
                + " beaconCalls=" + beaconCalls + " sawOpaque=" + sawOpaque + " sawTranslucent=" + sawTranslucent
                + " submitCalls=" + submitCalls
            );
        }

        pending++;
        if (checkOnly) return false;

        // Verify exact instruction sequence before firstBeacon..firstSubmit:
        // aload 1; aload 19; getstatic WAYPOINT_DEFAULT_BEAM; iconst_1; invokestatic beaconBeam;
        // fload 10; lload 11; aload 13; iload 3; iload 4; invokedynamic render; invokeinterface submitCustomGeometry
        AbstractInsnNode iConst1 = prevReal(firstBeacon);
        AbstractInsnNode getStatic = prevReal(iConst1);
        AbstractInsnNode aload19 = prevReal(getStatic);
        AbstractInsnNode aload1 = prevReal(aload19);
        if (aload1 == null || aload1.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) aload1).var != 1
            || aload19.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) aload19).var != 19
            || !(getStatic instanceof FieldInsnNode gs) || gs.getOpcode() != Opcodes.GETSTATIC
            || !gs.owner.equals(JM_RT_OWNER) || !gs.name.equals("WAYPOINT_DEFAULT_BEAM")
            || iConst1.getOpcode() != Opcodes.ICONST_1) {
            throw new IllegalStateException("Unexpected instruction prefix before RenderTypes.beaconBeam in submitWaypointBeam");
        }
        AbstractInsnNode iload4 = prevReal(firstIndy);
        AbstractInsnNode iload3 = prevReal(iload4);
        AbstractInsnNode aload13 = prevReal(iload3);
        AbstractInsnNode lload11 = prevReal(aload13);
        AbstractInsnNode fload10 = prevReal(lload11);
        if (fload10 == null || fload10.getOpcode() != Opcodes.FLOAD || ((VarInsnNode) fload10).var != 10
            || lload11.getOpcode() != Opcodes.LLOAD || ((VarInsnNode) lload11).var != 11
            || aload13.getOpcode() != Opcodes.ALOAD || ((VarInsnNode) aload13).var != 13
            || iload3.getOpcode() != Opcodes.ILOAD || ((VarInsnNode) iload3).var != 3
            || iload4.getOpcode() != Opcodes.ILOAD || ((VarInsnNode) iload4).var != 4
            || nextReal(firstIndy) != firstSubmit) {
            throw new IllegalStateException("Unexpected instruction sequence around invokedynamic/submitCustomGeometry in submitWaypointBeam");
        }

        // Verify bootstrap args point to lambda$submitWaypointBeam$0
        if (firstIndy.bsmArgs == null || firstIndy.bsmArgs.length != 3 || !(firstIndy.bsmArgs[1] instanceof Handle origH)
            || !origH.getOwner().equals(WBR) || !origH.getName().equals("lambda$submitWaypointBeam$0")
            || !origH.getDesc().equals(LAMBDA_DESC)) {
            throw new IllegalStateException("Unexpected BootstrapMethod handle for submitWaypointBeam lambda");
        }

        // 1. Add emitBeamPart(..., int partMask)
        cn.methods.add(buildEmitBeamPart());

        // 2. Replace lambda$submitWaypointBeam$0 body to invoke emitBeamPart(..., 1) (inner only)
        MethodNode newLam0 = buildLambdaBody("lambda$submitWaypointBeam$0", 1);
        lam0.instructions = newLam0.instructions;
        lam0.tryCatchBlocks.clear();
        if (lam0.localVariables != null) lam0.localVariables.clear();

        // 3. Add lambda$submitWaypointBeam$1 invoking emitBeamPart(..., 2) (outer only)
        cn.methods.add(buildLambdaBody("lambda$submitWaypointBeam$1", 2));

        // 4. Insert opaque inner beam submission right before the translucent outer beam submission
        Object[] outerArgs = Arrays.copyOf(firstIndy.bsmArgs, firstIndy.bsmArgs.length);
        outerArgs[1] = new Handle(Opcodes.H_INVOKESTATIC, WBR, "lambda$submitWaypointBeam$1", LAMBDA_DESC, false);
        firstIndy.bsmArgs = outerArgs;

        InsnList inner = new InsnList();
        // float[] innerColor = RGB.floats(wp.getRenderColor(), 1.0f); (fresh slot 20)
        inner.add(new VarInsnNode(Opcodes.ALOAD, 2));
        inner.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "journeymap/client/waypoint/ClientWaypointImpl", "getRenderColor", "()I", false));
        inner.add(new InsnNode(Opcodes.FCONST_1));
        inner.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RGB_OWNER, "floats", "(IF)[F", false));
        inner.add(new VarInsnNode(Opcodes.ASTORE, 20));

        // collector.submitCustomGeometry(poseStack, RenderTypes.beaconBeam(WAYPOINT_DEFAULT_BEAM, false), lambda$submitWaypointBeam$0(...))
        inner.add(new VarInsnNode(Opcodes.ALOAD, 1));
        inner.add(new VarInsnNode(Opcodes.ALOAD, 19));
        inner.add(new FieldInsnNode(Opcodes.GETSTATIC, JM_RT_OWNER, "WAYPOINT_DEFAULT_BEAM", "Lnet/minecraft/resources/Identifier;"));
        inner.add(new InsnNode(Opcodes.ICONST_0));
        inner.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BEACON_BEAM_OWNER, "beaconBeam", BEACON_BEAM_DESC, false));
        inner.add(new VarInsnNode(Opcodes.FLOAD, 10));
        inner.add(new VarInsnNode(Opcodes.LLOAD, 11));
        inner.add(new VarInsnNode(Opcodes.ALOAD, 20));
        inner.add(new VarInsnNode(Opcodes.ILOAD, 3));
        inner.add(new VarInsnNode(Opcodes.ILOAD, 4));
        Object[] innerArgs = Arrays.copyOf(outerArgs, outerArgs.length);
        innerArgs[1] = origH;
        inner.add(new InvokeDynamicInsnNode("render", firstIndy.desc, firstIndy.bsm, innerArgs));
        inner.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUBMIT_GEOM_OWNER, SUBMIT_GEOM_NAME, SUBMIT_GEOM_DESC, true));

        submit.instructions.insertBefore(aload1, inner);
        if (submit.localVariables != null) submit.localVariables.clear();
        return true;
    }

    static boolean patchRenderLevelStageEvent(ClassNode cn, boolean checkOnly) {
        MethodNode m = reqMethod(cn, "onRenderWorldLastEvent", AFTER_BLOCKS_DESC);
        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isMeta(n)) real.add(n);
        }
        if (real.size() == 1 && real.get(0).getOpcode() == Opcodes.RETURN && m.tryCatchBlocks.isEmpty()) {
            already++;
            return false;
        }
        boolean sawUseShader = false;
        boolean sawOnRenderWorld = false;
        for (AbstractInsnNode n : real) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(EVENT_CLS) && mi.name.equals("useShaderTransparency") && mi.desc.equals("()Z")) {
                    sawUseShader = true;
                } else if (mi.owner.equals("journeymap/client/event/handlers/WaypointBeaconHandler") && mi.name.equals("onRenderWorld")) {
                    sawOnRenderWorld = true;
                }
            }
        }
        if (!sawUseShader || !sawOnRenderWorld) {
            throw new IllegalStateException(
                "Unexpected AfterTranslucentBlocks handler: sawUseShader=" + sawUseShader + " sawOnRenderWorld=" + sawOnRenderWorld
            );
        }
        pending++;
        if (checkOnly) return false;

        // Replace body with single RETURN while keeping @SubscribeEvent annotation intact
        m.instructions.clear();
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        return true;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("usage: <check|apply> <workdir>");
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);

        byte[] wbrBytes = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode wbr = readClass(wbrBytes);
        if (patchWaypointBeaconRenderer(wbr, checkOnly)) {
            Files.write(work.resolve("out_0.class"), writeAndVerify(wbr));
        }

        byte[] evtBytes = Files.readAllBytes(work.resolve("in_1.class"));
        ClassNode evt = readClass(evtBytes);
        if (patchRenderLevelStageEvent(evt, checkOnly)) {
            Files.write(work.resolve("out_1.class"), writeAndVerify(evt));
        }

        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


def _parse_ver(v: str) -> tuple[int, ...]:
    nums = [int(p) for p in re.findall(r"\d+", v)]
    return tuple(nums) if nums else (0,)


def _find_asm_jars(asm_dir: str | None) -> list[Path]:
    try:
        found = find_asm_jars(asm_dir)
        names = {re.sub(r"-\d.*$", "", p.stem) for p in found}
        if all(mod in names for mod in ASM_MODULES):
            return found
    except AsmNotFoundError:
        pass
    roots = [Path(asm_dir)] if asm_dir else [p for p in FALLBACK_ASM_CANDIDATES if p.is_dir()]
    for root in roots:
        if not root.is_dir():
            continue
        # Direct flat directory containing asm-*.jar
        direct = sorted(root.glob("asm*.jar"))
        if direct:
            by_mod: dict[str, Path] = {}
            for j in direct:
                m = re.match(r"^(asm(?:-(?:commons|tree|analysis|util))?)-\d", j.name)
                if m:
                    by_mod[m.group(1)] = j
            if all(mod in by_mod for mod in ASM_MODULES):
                return [by_mod[mod] for mod in ASM_MODULES]
        # Maven / Gradle repository layout: <root>/<module>/<version>/.../<module>-<version>.jar
        mod_versions: dict[str, dict[str, Path]] = {}
        for mod in ASM_MODULES:
            mdir = root / mod
            if not mdir.is_dir():
                continue
            vers: dict[str, Path] = {}
            for vdir in mdir.iterdir():
                if not vdir.is_dir():
                    continue
                expected = f"{mod}-{vdir.name}.jar"
                hits = [p for p in vdir.rglob(expected) if p.is_file()]
                if hits:
                    vers[vdir.name] = hits[0]
            if vers:
                mod_versions[mod] = vers
        if all(mod in mod_versions for mod in ASM_MODULES):
            common = set.intersection(*(set(mod_versions[m].keys()) for m in ASM_MODULES))
            if common:
                best = max(common, key=_parse_ver)
                return [mod_versions[m][best] for m in ASM_MODULES]
    raise FileNotFoundError(f"Could not find OW2 ASM 9.x ({', '.join(ASM_MODULES)}) in {[str(r) for r in roots]}")


def _find_jdk_tool(name: str) -> Path:
    try:
        return Path(find_java_tool(name))
    except JavaNotFoundError:
        pass
    exe = f"{name}.exe" if os.name == "nt" else name
    cand = FALLBACK_JDK_BIN / exe
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"JDK tool not found: {name} (install JDK 25 or set JAVA_HOME)")


def _build_asm_helper(work: Path, asm_dir: str | None) -> tuple[str, Path]:
    asm_jars = _find_asm_jars(asm_dir)
    javac = _find_jdk_tool("javac")
    java = _find_jdk_tool("java")
    src = work / "PatchJMBeaconDepth.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    cp_asm = os.pathsep.join(str(p) for p in asm_jars)
    r = subprocess.run(
        [str(javac), f"-J-Djava.io.tmpdir={work}", "-cp", cp_asm, "-d", str(work), str(src)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
    return cp_asm + os.pathsep + str(work), java


def _check_jij_stored(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        return [
            i.filename
            for i in z.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED
        ]


def verify_zip_integrity(jar_path: Path) -> str | None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        return zf.testzip()


def _rewrite_outer_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        bad_jij = _check_jij_stored(tmp_path)
        if bad_jij:
            raise ValueError(f"Compressed JiJ entries in output jar {jar_path.name}: {bad_jij}")
        last_err: Exception | None = None
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        assert last_err is not None
        raise last_err
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_patch(jar_path: Path, check_only: bool, asm_dir: str | None) -> tuple[int, int]:
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jm_beam_", dir=str(TMP_ROOT)) as td:
        work = Path(td)
        cp, java = _build_asm_helper(work, asm_dir)
        with zipfile.ZipFile(jar_path, "r") as z:
            for i, entry in enumerate(TARGETS):
                (work / f"in_{i}.class").write_bytes(z.read(entry))

        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [str(java), f"-Djava.io.tmpdir={work}", "-cp", cp, "PatchJMBeaconDepth", mode, str(work)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchJMBeaconDepth failed (rc={r.returncode}):\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
        pending = already = -1
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                parts = dict(kv.split("=") for kv in line.split()[1:])
                pending, already = int(parts["pending"]), int(parts["already"])
        if pending < 0:
            raise RuntimeError(f"Missing RESULT line: {r.stdout}")

        if not check_only and pending > 0:
            repl: dict[str, bytes] = {}
            for i, entry in enumerate(TARGETS):
                out_f = work / f"out_{i}.class"
                if out_f.exists():
                    repl[entry] = out_f.read_bytes()
            _rewrite_outer_jar(jar_path, repl)
        return pending, already


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="jm_beam_st_", dir=str(TMP_ROOT)) as td:
        t = Path(td)
        a = t / "a.jar"
        b = t / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        neg_p, neg_a = run_patch(a, True, asm_dir)
        neg_ok = neg_p == len(TARGETS) and neg_a == 0

        run_patch(a, False, asm_dir)
        sha_a1 = sha256_file(a)
        run_patch(a, False, asm_dir)
        sha_a2 = sha256_file(a)
        idem_ok = (sha_a1 == sha_a2)

        run_patch(b, False, asm_dir)
        sha_b = sha256_file(b)
        det_ok = (sha_a1 == sha_b)

        chk_p, chk_a = run_patch(a, True, asm_dir)
        tz = verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as z:
            names = z.namelist()
            dups = len(names) - len(set(names))
        bad_jij = _check_jij_stored(a)
        ok = (
            neg_ok
            and idem_ok
            and det_ok
            and chk_p == 0
            and chk_a == len(TARGETS)
            and tz is None
            and dups == 0
            and not bad_jij
        )
        print(
            f"SELF_TEST[jm-beam] IDEM={idem_ok} DET={det_ok} NEG={neg_ok} "
            f"(neg_pending={neg_p}, neg_already={neg_a}, post_pending={chk_p}, post_already={chk_a}) "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha_a1}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target", type=Path, help="Path to journeymap-neoforge-26.4-6.0.12.jar")
    args = ap.parse_args()
    jar = args.target
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jar, args.asm_dir)
    if args.check:
        p, a = run_patch(jar, True, args.asm_dir)
        if p == 0:
            print(f"ALREADY_PATCHED {jar.name} (already={a})")
            return 0
        print(f"NEEDS_PATCH {jar.name} (pending={p}, already={a})")
        return 1
    p, a = run_patch(jar, False, args.asm_dir)
    print(f"APPLIED {jar.name} pending={p} already={a} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
