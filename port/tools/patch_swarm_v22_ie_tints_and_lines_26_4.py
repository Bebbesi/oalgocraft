#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for ImmersiveEngineering-Suite-26.4.jar (MC 26.4).

Fixes two MC 26.4 visual/crash regressions in a single composable pass (preserving #325, #341, #365):

1. Missing ItemTintSource & item `tints` arrays for IE IColouredItem items (Shaders, Shader Bags,
   Earmuffs, Flare & Potion Bullets):
   - Generates `blusunrize/immersiveengineering/client/IEItemTintSource.class` implementing MC 26.4
     `net.minecraft.client.color.item.ItemTintSource`, delegating to
     `IEDefaultColourHandlers.INSTANCE.getColor(stack, index) | 0xFF000000` (guaranteed opaque alpha).
   - Hooks `blusunrize/immersiveengineering/client/ClientProxy.registerClientRegistries(RegisterEvent)`
     to register `immersiveengineering:item_color` under `ClientRegistries.ITEM_TINT_SOURCE_TYPE`.
   - Adds `"tints"` arrays to all 66 colored IE `assets/immersiveengineering/items/*.json` definitions:
     * 57 Shader items (`shader.json` + 56 `shader_*.json`): indices 0, 1, 2
     * 6 Shader Bag items (`shader_bag.json` + 5 `shader_bag_*.json`): index 0
     * 1 Earmuffs item (`earmuffs.json`): indices 0, 1
     * 2 Colored Bullet items (`bullet_flare.json`, `bullet_potion.json`): indices 0, 1

2. P0 Render Frame CTD (`IllegalStateException: Missing elements in vertex`) on MC 26.4 line renderers:
   - `IERenderTypes.LINES`, `IERenderTypes.CHUNK_MARKER`, `IERenderTypes.getParticleLines`, and
     `IPRenderTypes.TRANSLUCENT_LINE` use MC 26.4 `POSITION_COLOR_NORMAL_LINE_WIDTH`, which requires
     `.setLineWidth(float)` on every line vertex.
   - Appends `.setLineWidth(2.0f)` after every `VertexConsumer.setNormal(...)` across all 8 line-drawing
     methods in 4 classes (28 vertex sites total):
     * `blusunrize/immersiveengineering/client/BlockOverlayUtils` (6 sites: `lambda$drawQuadrantX$0`,
       `lambda$drawBlockOverlayArrow$1`, `lambda$drawCircularRotationArrows$0`)
     * `blusunrize/immersiveengineering/client/LevelStageRenders` (5 sites:
       `lambda$renderFailedConnections$0`, `lambda$renderMineralVeinDebug$0`)
     * `blusunrize/immersiveengineering/client/fx/FractalParticle` (1 site: `renderLinePoint`)
     * `flaxbeard/immersivepetroleum/client/render/debugging/DebugReservoirRender` (16 sites:
       `lambda$renderPolygon$0`, `lambda$renderReservoirBoundingBox$0`)

Exit codes:
  0: patched (or already patched)
  1: unpatched (under --check) or runtime error
  2: bytecode/JSON precondition mismatch (refuses to mutate unexpected content)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TINT_CLASS_ENTRY = "blusunrize/immersiveengineering/client/IEItemTintSource.class"
TINT_ANCHOR_ENTRY = "blusunrize/immersiveengineering/client/IEDefaultColourHandlers.class"
CLIENT_PROXY_ENTRY = "blusunrize/immersiveengineering/client/ClientProxy.class"

LINE_CLASS_ENTRIES = (
    "blusunrize/immersiveengineering/client/BlockOverlayUtils.class",
    "blusunrize/immersiveengineering/client/LevelStageRenders.class",
    "blusunrize/immersiveengineering/client/fx/FractalParticle.class",
    "flaxbeard/immersivepetroleum/client/render/debugging/DebugReservoirRender.class",
)

TINT_TYPE_ID = "immersiveengineering:item_color"

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchIeTintsAndLines implements Opcodes {
    private static final String TINT_CLS = "blusunrize/immersiveengineering/client/IEItemTintSource";
    private static final String TINT_IFACE = "net/minecraft/client/color/item/ItemTintSource";
    private static final String COLOUR_HANDLERS = "blusunrize/immersiveengineering/client/IEDefaultColourHandlers";
    private static final String IE_MAIN = "blusunrize/immersiveengineering/ImmersiveEngineering";
    private static final String CLIENT_PROXY = "blusunrize/immersiveengineering/client/ClientProxy";
    private static final String CLIENT_REGISTRIES = "net/minecraft/client/core/registries/ClientRegistries";
    private static final String REGISTER_EVENT = "net/neoforged/neoforge/registries/RegisterEvent";
    private static final String REGISTER_HELPER = "net/neoforged/neoforge/registries/RegisterEvent$RegisterHelper";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    private static final String CODEC = "com/mojang/serialization/Codec";
    private static final String PRIMITIVE_CODEC = "com/mojang/serialization/codecs/PrimitiveCodec";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String LAMBDA_META = "java/lang/invoke/LambdaMetafactory";
    private static final String LAMBDA_META_DESC =
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
        + "Ljava/lang/invoke/CallSite;";

    private static final Handle BSM_METAFACTORY = new Handle(
        H_INVOKESTATIC, LAMBDA_META, "metafactory", LAMBDA_META_DESC, false
    );

    private record LineSpec(String owner, String methodName, String methodDesc, int expectedSites) {}

    private static final List<LineSpec> LINE_SPECS = List.of(
        new LineSpec(
            "blusunrize/immersiveengineering/client/BlockOverlayUtils",
            "lambda$drawQuadrantX$0",
            "(FFFLcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            4
        ),
        new LineSpec(
            "blusunrize/immersiveengineering/client/BlockOverlayUtils",
            "lambda$drawBlockOverlayArrow$1",
            "([Lnet/minecraft/world/phys/Vec3;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            1
        ),
        new LineSpec(
            "blusunrize/immersiveengineering/client/BlockOverlayUtils",
            "lambda$drawCircularRotationArrows$0",
            "([Lnet/minecraft/world/phys/Vec2;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            1
        ),
        new LineSpec(
            "blusunrize/immersiveengineering/client/LevelStageRenders",
            "lambda$renderFailedConnections$0",
            "(ILblusunrize/immersiveengineering/api/wires/Connection;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            2
        ),
        new LineSpec(
            "blusunrize/immersiveengineering/client/LevelStageRenders",
            "lambda$renderMineralVeinDebug$0",
            "(ILorg/joml/Vector4f;IIDLcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            3
        ),
        new LineSpec(
            "blusunrize/immersiveengineering/client/fx/FractalParticle",
            "renderLinePoint",
            "(Lorg/joml/Matrix3f;Lorg/joml/Matrix4f;Lorg/joml/Vector3f;Lorg/joml/Vector3f;Lblusunrize/immersiveengineering/api/utils/Color4;Lcom/mojang/blaze3d/vertex/VertexConsumer;Z)V",
            1
        ),
        new LineSpec(
            "flaxbeard/immersivepetroleum/client/render/debugging/DebugReservoirRender",
            "lambda$renderPolygon$0",
            "(Ljava/util/List;FLnet/minecraft/core/BlockPos;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            8
        ),
        new LineSpec(
            "flaxbeard/immersivepetroleum/client/render/debugging/DebugReservoirRender",
            "lambda$renderReservoirBoundingBox$0",
            "(FFFFFLcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V",
            8
        )
    );

    private static void exit(int code, String msg) {
        (code == 2 ? System.err : System.out).println(msg);
        System.exit(code);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        do {
            n = n == null ? null : n.getNext();
        } while (n != null && n.getOpcode() < 0);
        return n;
    }

    /** Generates blusunrize/immersiveengineering/client/IEItemTintSource.class deterministically. */
    private static byte[] generateTintSourceClass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(
            V21,
            ACC_PUBLIC | ACC_FINAL | ACC_SUPER,
            TINT_CLS,
            null,
            "java/lang/Object",
            new String[] { TINT_IFACE }
        );
        cw.visitSource("IEItemTintSource.java", null);

        cw.visitField(
            ACC_PUBLIC | ACC_STATIC | ACC_FINAL,
            "MAP_CODEC",
            "L" + MAP_CODEC + ";",
            "L" + MAP_CODEC + "<L" + TINT_CLS + ";>;",
            null
        ).visitEnd();

        cw.visitField(ACC_PRIVATE | ACC_FINAL, "index", "I", null, null).visitEnd();

        // public IEItemTintSource(int index)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(I)V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitFieldInsn(PUTFIELD, TINT_CLS, "index", "I");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public int index()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "index", "()I", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public int calculate(ItemStack stack, ClientLevel level, LivingEntity entity)
        {
            MethodVisitor mv = cw.visitMethod(
                ACC_PUBLIC,
                "calculate",
                "(L" + ITEM_STACK + ";L" + CLIENT_LEVEL + ";L" + LIVING_ENTITY + ";)I",
                null,
                null
            );
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, COLOUR_HANDLERS, "INSTANCE", "L" + COLOUR_HANDLERS + ";");
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitMethodInsn(INVOKEVIRTUAL, COLOUR_HANDLERS, "getColor", "(L" + ITEM_STACK + ";I)I", false);
            mv.visitLdcInsn(Integer.valueOf(0xFF000000));
            mv.visitInsn(IOR);
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public MapCodec<IEItemTintSource> type()
        {
            MethodVisitor mv = cw.visitMethod(
                ACC_PUBLIC,
                "type",
                "()L" + MAP_CODEC + ";",
                "()L" + MAP_CODEC + "<L" + TINT_CLS + ";>;",
                null
            );
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, TINT_CLS, "MAP_CODEC", "L" + MAP_CODEC + ";");
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public boolean equals(Object o)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "equals", "(Ljava/lang/Object;)Z", null, null);
            mv.visitCode();
            Label notSame = new Label();
            Label notInst = new Label();
            Label diffVal = new Label();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IF_ACMPNE, notSame);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IRETURN);

            mv.visitLabel(notSame);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitTypeInsn(INSTANCEOF, TINT_CLS);
            mv.visitJumpInsn(IFEQ, notInst);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitTypeInsn(CHECKCAST, TINT_CLS);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitJumpInsn(IF_ICMPNE, diffVal);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IRETURN);

            mv.visitLabel(diffVal);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitInsn(ICONST_0);
            mv.visitInsn(IRETURN);

            mv.visitLabel(notInst);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitInsn(ICONST_0);
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public int hashCode()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "hashCode", "()I", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Integer", "hashCode", "(I)I", false);
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public String toString()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "toString", "()Ljava/lang/String;", null, null);
            mv.visitCode();
            mv.visitTypeInsn(NEW, "java/lang/StringBuilder");
            mv.visitInsn(DUP);
            mv.visitLdcInsn("IEItemTintSource[index=");
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false);
            mv.visitLdcInsn("]");
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private static IEItemTintSource fromIndex(Integer i)
        {
            MethodVisitor mv = cw.visitMethod(
                ACC_PRIVATE | ACC_STATIC,
                "fromIndex",
                "(Ljava/lang/Integer;)L" + TINT_CLS + ";",
                null,
                null
            );
            mv.visitCode();
            Label makeObj = new Label();
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 1);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitJumpInsn(IFNULL, makeObj);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false);
            mv.visitVarInsn(ISTORE, 1);

            mv.visitLabel(makeObj);
            mv.visitFrame(F_APPEND, 1, new Object[] { Opcodes.INTEGER }, 0, null);
            mv.visitTypeInsn(NEW, TINT_CLS);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitMethodInsn(INVOKESPECIAL, TINT_CLS, "<init>", "(I)V", false);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private static Integer toIndex(IEItemTintSource src)
        {
            MethodVisitor mv = cw.visitMethod(
                ACC_PRIVATE | ACC_STATIC,
                "toIndex",
                "(L" + TINT_CLS + ";)Ljava/lang/Integer;",
                null,
                null
            );
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, TINT_CLS, "index", "I");
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // private static void registerToHelper(RegisterEvent.RegisterHelper helper)
        {
            MethodVisitor mv = cw.visitMethod(
                ACC_PRIVATE | ACC_STATIC,
                "registerToHelper",
                "(L" + REGISTER_HELPER + ";)V",
                null,
                null
            );
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitLdcInsn("item_color");
            mv.visitMethodInsn(INVOKESTATIC, IE_MAIN, "rl", "(Ljava/lang/String;)L" + IDENTIFIER + ";", false);
            mv.visitFieldInsn(GETSTATIC, TINT_CLS, "MAP_CODEC", "L" + MAP_CODEC + ";");
            mv.visitMethodInsn(
                INVOKEINTERFACE,
                REGISTER_HELPER,
                "register",
                "(L" + IDENTIFIER + ";Ljava/lang/Object;)V",
                true
            );
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // public static void register(RegisterEvent event)
        {
            MethodVisitor mv = cw.visitMethod(
                ACC_PUBLIC | ACC_STATIC,
                "register",
                "(L" + REGISTER_EVENT + ";)V",
                null,
                null
            );
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETSTATIC, CLIENT_REGISTRIES, "ITEM_TINT_SOURCE_TYPE", "Lnet/minecraft/resources/ResourceKey;");
            mv.visitInvokeDynamicInsn(
                "accept",
                "()Ljava/util/function/Consumer;",
                BSM_METAFACTORY,
                Type.getType("(Ljava/lang/Object;)V"),
                new Handle(H_INVOKESTATIC, TINT_CLS, "registerToHelper", "(L" + REGISTER_HELPER + ";)V", false),
                Type.getType("(L" + REGISTER_HELPER + ";)V")
            );
            mv.visitMethodInsn(
                INVOKEVIRTUAL,
                REGISTER_EVENT,
                "register",
                "(Lnet/minecraft/resources/ResourceKey;Ljava/util/function/Consumer;)V",
                false
            );
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        // static { MAP_CODEC = Codec.INT.optionalFieldOf("index", 0).xmap(IEItemTintSource::fromIndex, IEItemTintSource::toIndex); }
        {
            MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, CODEC, "INT", "L" + PRIMITIVE_CODEC + ";");
            mv.visitLdcInsn("index");
            mv.visitInsn(ICONST_0);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false);
            mv.visitMethodInsn(
                INVOKEINTERFACE,
                CODEC,
                "optionalFieldOf",
                "(Ljava/lang/String;Ljava/lang/Object;)L" + MAP_CODEC + ";",
                true
            );
            mv.visitInvokeDynamicInsn(
                "apply",
                "()Ljava/util/function/Function;",
                BSM_METAFACTORY,
                Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                new Handle(H_INVOKESTATIC, TINT_CLS, "fromIndex", "(Ljava/lang/Integer;)L" + TINT_CLS + ";", false),
                Type.getType("(Ljava/lang/Integer;)L" + TINT_CLS + ";")
            );
            mv.visitInvokeDynamicInsn(
                "apply",
                "()Ljava/util/function/Function;",
                BSM_METAFACTORY,
                Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                new Handle(H_INVOKESTATIC, TINT_CLS, "toIndex", "(L" + TINT_CLS + ";)Ljava/lang/Integer;", false),
                Type.getType("(L" + TINT_CLS + ";)Ljava/lang/Integer;")
            );
            mv.visitMethodInsn(
                INVOKEVIRTUAL,
                MAP_CODEC,
                "xmap",
                "(Ljava/util/function/Function;Ljava/util/function/Function;)L" + MAP_CODEC + ";",
                false
            );
            mv.visitFieldInsn(PUTSTATIC, TINT_CLS, "MAP_CODEC", "L" + MAP_CODEC + ";");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    /** Returns: 0 = already patched, 1 = unpatched (mutated if !checkOnly), 2 = mismatch (exits). */
    private static int patchClientProxy(Path inFile, Path outFile, boolean checkOnly) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!CLIENT_PROXY.equals(cn.name)) {
            exit(2, "MISMATCH: unexpected class name for ClientProxy: " + cn.name);
        }
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("registerClientRegistries".equals(m.name) && ("(L" + REGISTER_EVENT + ";)V").equals(m.desc)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            exit(2, "MISMATCH: ClientProxy.registerClientRegistries(RegisterEvent) not found");
        }
        int regCalls = 0;
        int tintCalls = 0;
        AbstractInsnNode lastReturn = null;
        int returnCount = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode m) {
                if (REGISTER_EVENT.equals(m.owner) && "register".equals(m.name)) regCalls++;
                if (TINT_CLS.equals(m.owner) && "register".equals(m.name) && ("(L" + REGISTER_EVENT + ";)V").equals(m.desc)) {
                    tintCalls++;
                }
            }
            if (insn.getOpcode() == RETURN) {
                lastReturn = insn;
                returnCount++;
            }
        }
        if (regCalls < 4 || returnCount != 1 || lastReturn == null) {
            exit(2, "MISMATCH: ClientProxy.registerClientRegistries shape unexpected (regCalls=" + regCalls + ", returns=" + returnCount + ")");
        }
        if (tintCalls == 1) {
            return 0;
        }
        if (tintCalls > 1) {
            exit(2, "MISMATCH: duplicate IEItemTintSource.register calls in ClientProxy: " + tintCalls);
        }
        if (checkOnly) {
            return 1;
        }
        InsnList hook = new InsnList();
        hook.add(new VarInsnNode(ALOAD, 0));
        hook.add(new MethodInsnNode(INVOKESTATIC, TINT_CLS, "register", "(L" + REGISTER_EVENT + ";)V", false));
        mn.instructions.insertBefore(lastReturn, hook);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outFile, cw.toByteArray());
        return 1;
    }

    private static boolean hasFollowingSetLineWidth(AbstractInsnNode setNormalInsn) {
        AbstractInsnNode n1 = nextReal(setNormalInsn);
        AbstractInsnNode n2 = nextReal(n1);
        if (n1 == null || !(n2 instanceof MethodInsnNode m)) return false;
        boolean loadsFloat = (n1.getOpcode() == FCONST_2 || n1.getOpcode() == FCONST_1
            || (n1 instanceof LdcInsnNode ldc && ldc.cst instanceof Float));
        return loadsFloat && VERTEX_CONSUMER.equals(m.owner)
            && "setLineWidth".equals(m.name)
            && ("(F)L" + VERTEX_CONSUMER + ";").equals(m.desc);
    }

    /** Returns: 0 = already patched, 1 = unpatched (mutated if !checkOnly). Exits 2 on mismatch. */
    private static int patchLineClass(String owner, List<LineSpec> specs, Path inFile, Path outFile, boolean checkOnly) throws Exception {
        byte[] raw = Files.readAllBytes(inFile);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!owner.equals(cn.name)) {
            exit(2, "MISMATCH: unexpected class name: expected " + owner + ", got " + cn.name);
        }
        int totalPatched = 0;
        int totalUnpatched = 0;
        for (LineSpec spec : specs) {
            MethodNode mn = null;
            for (MethodNode m : cn.methods) {
                if (spec.methodName().equals(m.name) && spec.methodDesc().equals(m.desc)) {
                    mn = m;
                    break;
                }
            }
            if (mn == null) {
                exit(2, "MISMATCH: missing method " + spec.owner() + "." + spec.methodName() + spec.methodDesc());
            }
            List<MethodInsnNode> normalCalls = new ArrayList<>();
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode m
                        && VERTEX_CONSUMER.equals(m.owner)
                        && "setNormal".equals(m.name)
                        && m.desc.endsWith(")L" + VERTEX_CONSUMER + ";")) {
                    normalCalls.add(m);
                }
            }
            if (normalCalls.size() != spec.expectedSites()) {
                exit(2, "MISMATCH: " + spec.owner() + "." + spec.methodName()
                    + " setNormal count=" + normalCalls.size() + " expected=" + spec.expectedSites());
            }
            int already = 0;
            for (MethodInsnNode call : normalCalls) {
                if (hasFollowingSetLineWidth(call)) already++;
            }
            if (already == normalCalls.size()) {
                totalPatched += already;
            } else if (already == 0) {
                totalUnpatched += normalCalls.size();
                if (!checkOnly) {
                    for (MethodInsnNode call : normalCalls) {
                        InsnList add = new InsnList();
                        add.add(new InsnNode(FCONST_2));
                        add.add(new MethodInsnNode(
                            INVOKEINTERFACE,
                            VERTEX_CONSUMER,
                            "setLineWidth",
                            "(F)L" + VERTEX_CONSUMER + ";",
                            true
                        ));
                        mn.instructions.insert(call, add);
                    }
                }
            } else {
                exit(2, "MISMATCH: partially patched method " + spec.owner() + "." + spec.methodName()
                    + " (" + already + "/" + normalCalls.size() + ")");
            }
        }
        if (totalUnpatched == 0 && totalPatched > 0) {
            return 0;
        }
        if (!checkOnly) {
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outFile, cw.toByteArray());
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        // args: <check|patch> <workDir>
        boolean checkOnly = "check".equals(args[0]);
        Path work = Path.of(args[1]);

        byte[] expectedTintBytes = generateTintSourceClass();
        Path existingTintPath = work.resolve("existing_tint.class");
        boolean tintAlreadyPresent = Files.isRegularFile(existingTintPath)
            && Arrays.equals(Files.readAllBytes(existingTintPath), expectedTintBytes);
        if (!checkOnly) {
            Files.write(work.resolve("out_tint.class"), expectedTintBytes);
        }

        int proxyState = patchClientProxy(
            work.resolve("in_ClientProxy.class"),
            work.resolve("out_ClientProxy.class"),
            checkOnly
        );

        Map<String, List<LineSpec>> byOwner = new LinkedHashMap<>();
        for (LineSpec s : LINE_SPECS) {
            byOwner.computeIfAbsent(s.owner(), k -> new ArrayList<>()).add(s);
        }
        int lineUnpatched = 0;
        int idx = 0;
        for (Map.Entry<String, List<LineSpec>> e : byOwner.entrySet()) {
            int st = patchLineClass(
                e.getKey(),
                e.getValue(),
                work.resolve("in_line_" + idx + ".class"),
                work.resolve("out_line_" + idx + ".class"),
                checkOnly
            );
            if (st != 0) lineUnpatched++;
            idx++;
        }

        if (checkOnly) {
            if (tintAlreadyPresent && proxyState == 0 && lineUnpatched == 0) {
                exit(0, "ASM_ALREADY_PATCHED");
            }
            exit(1, "ASM_UNPATCHED tintPresent=" + tintAlreadyPresent + " proxyState=" + proxyState + " lineUnpatched=" + lineUnpatched);
        }
        exit(0, "ASM_PATCHED tintPresent=" + tintAlreadyPresent + " proxyState=" + proxyState + " lineUnpatched=" + lineUnpatched);
    }
}
"""


def find_java_bin(tool: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / (f"{tool}.exe" if os.name == "nt" else tool)
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if not found:
        raise RuntimeError(f"Could not locate {tool} (set JAVA_HOME to a JDK 21 or newer)")
    return found


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(Path.home() / ".gradle")))
    roots: list[Path] = []
    for d in (explicit_dir, os.environ.get("ASM_LIB_DIR")):
        if d:
            roots.append(Path(d))
    roots.append(gradle_home / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    for root in roots:
        if not root.exists():
            continue
        for core in sorted(root.rglob("asm-9.*.jar"), reverse=True):
            tree = next(iter(root.rglob(core.name.replace("asm-", "asm-tree-", 1))), None)
            if tree:
                return [core, tree]
    raise RuntimeError("Could not locate asm-9.*.jar with its asm-tree jar; set --asm-dir or ASM_LIB_DIR")


def expected_tints(layer_count: int) -> list[dict[str, object]]:
    return [{"type": TINT_TYPE_ID, "index": i} for i in range(layer_count)]


def collect_item_json_targets(names: list[str]) -> dict[str, int]:
    """Return {zip_entry: tint_layer_count} for all colored IE item definitions."""
    targets: dict[str, int] = {}
    name_set = set(names)
    shader_entries = sorted(
        n for n in names
        if n.startswith("assets/immersiveengineering/items/shader") and n.endswith(".json")
    )
    shader_count = 0
    bag_count = 0
    for entry in shader_entries:
        base = entry.rsplit("/", 1)[-1]
        if base == "shader_bag.json" or base.startswith("shader_bag_"):
            targets[entry] = 1
            bag_count += 1
        elif base == "shader.json" or base.startswith("shader_"):
            targets[entry] = 3
            shader_count += 1
    if shader_count < 50 or bag_count < 5:
        raise ValueError(f"MISMATCH: unexpected shader item counts (shaders={shader_count}, bags={bag_count})")

    for fixed_entry, layers in (
        ("assets/immersiveengineering/items/earmuffs.json", 2),
        ("assets/immersiveengineering/items/bullet_flare.json", 2),
        ("assets/immersiveengineering/items/bullet_potion.json", 2),
    ):
        if fixed_entry not in name_set:
            raise ValueError(f"MISMATCH: missing expected IE colored item definition: {fixed_entry}")
        targets[fixed_entry] = layers
    return targets


def check_or_build_item_jsons(zf: zipfile.ZipFile, targets: dict[str, int]) -> tuple[dict[str, bytes], int]:
    """Validate and build updated JSON payloads. Returns ({entry: bytes}, already_patched_count)."""
    updates: dict[str, bytes] = {}
    already = 0
    for entry, layers in targets.items():
        raw = zf.read(entry).decode("utf-8")
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"MISMATCH: invalid JSON in {entry}: {exc}") from exc
        if not isinstance(doc, dict) or not isinstance(doc.get("model"), dict):
            raise ValueError(f"MISMATCH: unexpected item model root in {entry}")
        model = doc["model"]
        if model.get("type") != "minecraft:model" or not isinstance(model.get("model"), str):
            raise ValueError(f"MISMATCH: unexpected model type in {entry}: {model.get('type')!r}")
        want_tints = expected_tints(layers)
        cur_tints = model.get("tints")
        if cur_tints == want_tints:
            already += 1
            continue
        if cur_tints is not None:
            raise ValueError(f"MISMATCH: unexpected pre-existing tints in {entry}: {cur_tints!r}")
        new_doc = {
            "model": {
                "type": model["type"],
                "model": model["model"],
                "tints": want_tints,
            }
        }
        # Preserve any extra keys on model/root deterministically if present
        for k, v in model.items():
            if k not in ("type", "model", "tints"):
                new_doc["model"][k] = v
        for k, v in doc.items():
            if k != "model":
                new_doc[k] = v
        updates[entry] = (json.dumps(new_doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return updates, already


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes], new_entry: tuple[str, bytes] | None) -> None:
    """Rewrite JAR deterministically, preserving untouched entries and placing new_entry cleanly."""
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=jar_path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            existing_names = {i.filename for i in zin.infolist()}
            insert_new = new_entry is not None and new_entry[0] not in existing_names
            if new_entry is not None and new_entry[0] in existing_names:
                replacements = dict(replacements)
                replacements[new_entry[0]] = new_entry[1]

            with zipfile.ZipFile(tmp_path, "w") as zout:
                inserted = False
                for info in zin.infolist():
                    changed = info.filename in replacements
                    out = zipfile.ZipInfo(info.filename, FIXED_ZIP_TIME if changed else info.date_time)
                    out.compress_type = info.compress_type
                    out.external_attr = info.external_attr
                    out.create_system = info.create_system
                    zout.writestr(out, replacements[info.filename] if changed else zin.read(info))
                    if insert_new and not inserted and info.filename == TINT_ANCHOR_ENTRY:
                        ninfo = zipfile.ZipInfo(new_entry[0], FIXED_ZIP_TIME)
                        ninfo.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(ninfo, new_entry[1])
                        inserted = True
                if insert_new and not inserted:
                    ninfo = zipfile.ZipInfo(new_entry[0], FIXED_ZIP_TIME)
                    ninfo.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ninfo, new_entry[1])

        with zipfile.ZipFile(tmp_path, "r") as check:
            bad = check.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
            names = check.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError("Duplicate ZIP entries detected after rewrite")
        os.replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run(jar_path: Path, check_only: bool, asm_dir: str | None) -> int:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = zf.namelist()
            name_set = set(names)
            for req in (TINT_ANCHOR_ENTRY, CLIENT_PROXY_ENTRY, *LINE_CLASS_ENTRIES):
                if req not in name_set:
                    print(f"MISMATCH: required entry missing: {req}", file=sys.stderr)
                    return 2
            targets = collect_item_json_targets(names)
            json_updates, json_already = check_or_build_item_jsons(zf, targets)
            existing_tint = zf.read(TINT_CLASS_ENTRY) if TINT_CLASS_ENTRY in name_set else None
            proxy_bytes = zf.read(CLIENT_PROXY_ENTRY)
            line_bytes = [zf.read(e) for e in LINE_CLASS_ENTRIES]
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid ZIP {jar_path}: {exc}", file=sys.stderr)
        return 1

    javac, java = find_java_bin("javac"), find_java_bin("java")
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(asm_dir))

    with tempfile.TemporaryDirectory(prefix="patch_ie_tints_lines_") as tmp_name:
        tmp = Path(tmp_name)
        src = tmp / "PatchIeTintsAndLines.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        if subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)]).returncode != 0:
            return 1

        if existing_tint is not None:
            (tmp / "existing_tint.class").write_bytes(existing_tint)
        (tmp / "in_ClientProxy.class").write_bytes(proxy_bytes)
        for idx, raw in enumerate(line_bytes):
            (tmp / f"in_line_{idx}.class").write_bytes(raw)

        proc = subprocess.run(
            [java, "-cp", os.pathsep.join((asm_cp, str(tmp))), "PatchIeTintsAndLines",
             "check" if check_only else "patch", str(tmp)],
            capture_output=True,
            text=True,
        )
        if proc.stdout.strip():
            print(proc.stdout.strip())
        if proc.stderr.strip():
            print(proc.stderr.strip(), file=sys.stderr)

        if proc.returncode == 2:
            return 2

        if check_only:
            if proc.returncode == 0 and not json_updates:
                print(f"ALREADY_PATCHED ie-tints-and-lines (items={json_already}/{len(targets)}, classes=5)")
                return 0
            print(
                f"UNPATCHED ie-tints-and-lines (asm_rc={proc.returncode}, "
                f"json_pending={len(json_updates)}/{len(targets)})"
            )
            return 1

        if proc.returncode != 0:
            return 1

        replacements: dict[str, bytes] = dict(json_updates)
        out_proxy = tmp / "out_ClientProxy.class"
        if out_proxy.is_file():
            replacements[CLIENT_PROXY_ENTRY] = out_proxy.read_bytes()
        for idx, entry in enumerate(LINE_CLASS_ENTRIES):
            out_line = tmp / f"out_line_{idx}.class"
            if out_line.is_file():
                replacements[entry] = out_line.read_bytes()

        out_tint = (tmp / "out_tint.class").read_bytes()
        need_tint = existing_tint != out_tint
        if replacements or need_tint:
            rewrite_jar(jar_path, replacements, (TINT_CLASS_ENTRY, out_tint) if need_tint else None)
            print(
                f"PATCHED ie-tints-and-lines (tint_class={need_tint}, "
                f"class_updates={sum(1 for k in replacements if k.endswith('.class'))}, "
                f"item_jsons={len(json_updates)}/{len(targets)})"
            )
        else:
            print(f"ALREADY_PATCHED ie-tints-and-lines (items={json_already}/{len(targets)}, classes=5)")
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fix IE ItemTintSource (shaders/bags/earmuffs/bullets) and MC 26.4 LINES setLineWidth CTDs."
    )
    parser.add_argument("--jar", required=True, type=Path, help="Path to ImmersiveEngineering-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Only report: 0=patched, 1=unpatched, 2=mismatch")
    parser.add_argument("--asm-dir", help="Directory with OW2 ASM 9.x jars (asm and asm-tree)")
    args = parser.parse_args(argv)
    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 1
    return run(args.jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
