#!/usr/bin/env python3
"""Deterministic ASM RAM-reduction patcher for VS2-Suite and FerriteCore on MC 26.4.

Targets (--target):
  vs2         VS2-Suite-26.4.jar (preserves PR #322 MixinServerLevel):
              Interns immutable value-equal VS2 physics blockstate objects created for
              every one of the 2.13M+ BlockStates (BoxesBlockShapeImpl, SolidStateImpl,
              LiquidStateImpl, VsiBlockState) via bounded ConcurrentHashMap caches in
              OalgoVsInterner. Eliminates ~2.97M duplicate AABBi (113 MB), ~1.82M
              CollisionPoint (83 MB), ~2.12M SolidStateImpl (81 MB), ~2.13M
              VsiBlockState (49 MB), ~835K LiquidStateImpl (32 MB) + Vector3d (~32 MB),
              saving ~400-550 MB permanent Old-Gen heap on BOTH client and server.
  ferritecore ferritecore-9.0.0-neoforge.jar:
              Extends BlockStateCacheImpl.deduplicateCachePost to also deduplicate MC
              26.4's BlockStateBase.occlusionShape (via CACHE_COLLIDE) and
              BlockStateBase.occlusionShapesByFace (VoxelShape[6] via element-wise
              VoxelShapeHash.INSTANCE). Eliminates ~1.01M duplicate SubShape (54 MB),
              ~1.22M VoxelShape[] (47 MB), ~1.01M SliceShape (31 MB), ~472K
              ArrayVoxelShape (18 MB), and ~328K BitSetDiscreteVoxelShape (18 MB),
              saving ~160-200 MB permanent Old-Gen heap on BOTH client and server.

Zero mixins added; uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

VS2_MODIFIED_CLASSES = (
    "org/valkyrienskies/core/impl/api_impl/physics/blockstates/BoxesBlockShapeImpl$BuilderImpl.class",
    "org/valkyrienskies/core/impl/api_impl/physics/blockstates/SolidStateImpl$BuilderImpl.class",
    "org/valkyrienskies/core/impl/api_impl/physics/blockstates/LiquidStateImpl$BuilderImpl.class",
    "org/valkyrienskies/mod/api_impl/events/RegisterBlockStateEventImpl.class",
)
VS2_ADDED_CLASSES = (
    "org/valkyrienskies/core/impl/api_impl/physics/blockstates/OalgoVsInterner.class",
)

FC_MODIFIED_CLASSES = (
    "malte0811/ferritecore/impl/BlockStateCacheImpl.class",
)
FC_ADDED_CLASSES = (
    "malte0811/ferritecore/impl/OalgoVoxelShapeArrayHash.class",
    "malte0811/ferritecore/impl/OalgoOcclusionDedup.class",
)

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class RamReducePatcher implements Opcodes {
    // VS2 names
    private static final String VS_PKG = "org/valkyrienskies/core/impl/api_impl/physics/blockstates/";
    private static final String VS_BOXES = VS_PKG + "BoxesBlockShapeImpl";
    private static final String VS_BOXES_BUILDER = VS_BOXES + "$BuilderImpl";
    private static final String VS_SOLID = VS_PKG + "SolidStateImpl";
    private static final String VS_SOLID_BUILDER = VS_SOLID + "$BuilderImpl";
    private static final String VS_LIQUID = VS_PKG + "LiquidStateImpl";
    private static final String VS_LIQUID_BUILDER = VS_LIQUID + "$BuilderImpl";
    private static final String VS_BLOCKSTATE = "org/valkyrienskies/core/internal/physics/blockstates/VsiBlockState";
    private static final String VS_REG_EVENT = "org/valkyrienskies/mod/api_impl/events/RegisterBlockStateEventImpl";
    private static final String VS_INTERNER = VS_PKG + "OalgoVsInterner";

    // FerriteCore names
    private static final String FC_IMPL = "malte0811/ferritecore/impl/BlockStateCacheImpl";
    private static final String FC_ARR_HASH = "malte0811/ferritecore/impl/OalgoVoxelShapeArrayHash";
    private static final String FC_OCC_DEDUP = "malte0811/ferritecore/impl/OalgoOcclusionDedup";
    private static final String FC_VS_HASH = "malte0811/ferritecore/hash/VoxelShapeHash";
    private static final String FC_ARRAY_VS_ACCESS = "malte0811/ferritecore/mixin/accessors/ArrayVSAccess";
    private static final String MC_BS_BASE = "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase";
    private static final String MC_VOXEL_SHAPE = "net/minecraft/world/phys/shapes/VoxelShape";
    private static final String MC_ARRAY_VS = "net/minecraft/world/phys/shapes/ArrayVoxelShape";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: RamReducePatcher <vs2|ferritecore> <check|apply> <dir>");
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
        if ("vs2".equals(target)) {
            pending = patchVs2(dir, apply);
        } else if ("ferritecore".equals(target)) {
            pending = patchFerriteCore(dir, apply);
        } else {
            System.err.println("Unknown target: " + target);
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
        Files.createDirectories(path.getParent());
        Files.write(path, cw.toByteArray());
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

    // =========================================================================
    // Target 1: VS2-Suite-26.4.jar
    // =========================================================================

    private static boolean patchVs2(Path dir, boolean apply) throws IOException {
        Path pBoxes = dir.resolve(VS_BOXES_BUILDER + ".class");
        Path pSolid = dir.resolve(VS_SOLID_BUILDER + ".class");
        Path pLiquid = dir.resolve(VS_LIQUID_BUILDER + ".class");
        Path pReg = dir.resolve(VS_REG_EVENT + ".class");
        Path pIntern = dir.resolve(VS_INTERNER + ".class");

        ClassNode cnBoxes = readClass(pBoxes);
        ClassNode cnSolid = readClass(pSolid);
        ClassNode cnLiquid = readClass(pLiquid);
        ClassNode cnReg = readClass(pReg);

        MethodNode mBoxes = requireMethod(cnBoxes, "build", "()L" + VS_BOXES + ";");
        MethodNode mSolid = requireMethod(cnSolid, "build", "()L" + VS_SOLID + ";");
        MethodNode mLiquid = requireMethod(cnLiquid, "build", "()L" + VS_LIQUID + ";");
        MethodNode mRegSolid = requireMethod(
                cnReg,
                "register",
                "(Lnet/minecraft/world/level/block/state/BlockState;"
                        + "Lorg/valkyrienskies/core/api/physics/blockstates/SolidState;)V");
        MethodNode mRegLiquid = requireMethod(
                cnReg,
                "register",
                "(Lnet/minecraft/world/level/block/state/BlockState;"
                        + "Lorg/valkyrienskies/core/api/physics/blockstates/LiquidState;)V");
        MethodNode mRegBoth = requireMethod(
                cnReg,
                "register",
                "(Lnet/minecraft/world/level/block/state/BlockState;"
                        + "Lorg/valkyrienskies/core/api/physics/blockstates/LiquidState;"
                        + "Lorg/valkyrienskies/core/api/physics/blockstates/SolidState;)V");

        boolean boxesDone = hasMethodCall(mBoxes, VS_INTERNER, "internBoxes", "(L" + VS_BOXES + ";)L" + VS_BOXES + ";");
        boolean solidDone = hasMethodCall(mSolid, VS_INTERNER, "internSolid", "(L" + VS_SOLID + ";)L" + VS_SOLID + ";");
        boolean liquidDone = hasMethodCall(mLiquid, VS_INTERNER, "internLiquid", "(L" + VS_LIQUID + ";)L" + VS_LIQUID + ";");
        String bsDesc = "(L" + VS_BLOCKSTATE + ";)L" + VS_BLOCKSTATE + ";";
        boolean regDone = hasMethodCall(mRegSolid, VS_INTERNER, "internBlockState", bsDesc)
                && hasMethodCall(mRegLiquid, VS_INTERNER, "internBlockState", bsDesc)
                && hasMethodCall(mRegBoth, VS_INTERNER, "internBlockState", bsDesc);
        boolean internExists = Files.isRegularFile(pIntern);

        if (boxesDone && solidDone && liquidDone && regDone && internExists) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!boxesDone) {
            hookBeforeSingleAreturn(mBoxes, VS_INTERNER, "internBoxes", "(L" + VS_BOXES + ";)L" + VS_BOXES + ";");
            writeClass(pBoxes, cnBoxes);
        }
        if (!solidDone) {
            hookBeforeSingleAreturn(mSolid, VS_INTERNER, "internSolid", "(L" + VS_SOLID + ";)L" + VS_SOLID + ";");
            writeClass(pSolid, cnSolid);
        }
        if (!liquidDone) {
            hookBeforeSingleAreturn(mLiquid, VS_INTERNER, "internLiquid", "(L" + VS_LIQUID + ";)L" + VS_LIQUID + ";");
            writeClass(pLiquid, cnLiquid);
        }
        if (!regDone) {
            String initDesc = "(Lorg/valkyrienskies/core/api/physics/blockstates/SolidState;"
                    + "Lorg/valkyrienskies/core/api/physics/blockstates/LiquidState;)V";
            for (MethodNode mn : new MethodNode[]{mRegSolid, mRegLiquid, mRegBoth}) {
                if (!hasMethodCall(mn, VS_INTERNER, "internBlockState", bsDesc)) {
                    List<MethodInsnNode> inits = new ArrayList<>();
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n instanceof MethodInsnNode mi
                                && mi.getOpcode() == INVOKESPECIAL
                                && VS_BLOCKSTATE.equals(mi.owner)
                                && "<init>".equals(mi.name)
                                && initDesc.equals(mi.desc)) {
                            inits.add(mi);
                        }
                    }
                    if (inits.size() != 1) {
                        throw new IllegalStateException(
                                "Expected 1 VsiBlockState.<init> in " + mn.name + mn.desc + ", got " + inits.size());
                    }
                    mn.instructions.insert(
                            inits.get(0),
                            new MethodInsnNode(INVOKESTATIC, VS_INTERNER, "internBlockState", bsDesc, false));
                }
            }
            writeClass(pReg, cnReg);
        }

        writeClass(pIntern, buildVsInternerClass());
        return true;
    }

    private static void hookBeforeSingleAreturn(MethodNode mn, String owner, String name, String desc) {
        List<AbstractInsnNode> rets = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ARETURN) {
                rets.add(n);
            }
        }
        if (rets.size() != 1) {
            throw new IllegalStateException("Expected 1 ARETURN in " + mn.name + mn.desc + ", got " + rets.size());
        }
        mn.instructions.insertBefore(rets.get(0), new MethodInsnNode(INVOKESTATIC, owner, name, desc, false));
    }

    private static ClassNode buildVsInternerClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = VS_INTERNER;
        cn.superName = "java/lang/Object";

        String chmDesc = "Ljava/util/concurrent/ConcurrentHashMap;";
        String chmInternal = "java/util/concurrent/ConcurrentHashMap";
        String[] mapFields = {"BOXES", "SOLID", "LIQUID", "BLOCK_STATE"};
        for (String f : mapFields) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, f, chmDesc, null, null));
        }

        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        for (String f : mapFields) {
            clinit.instructions.add(new TypeInsnNode(NEW, chmInternal));
            clinit.instructions.add(new InsnNode(DUP));
            clinit.instructions.add(new IntInsnNode(SIPUSH, 1024));
            clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, chmInternal, "<init>", "(I)V", false));
            clinit.instructions.add(new FieldInsnNode(PUTSTATIC, VS_INTERNER, f, chmDesc));
        }
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // private static Object intern(ConcurrentHashMap map, Object value)
        // locals: 0=map, 1=value, 2=existing
        MethodNode intern = new MethodNode(
                ACC_PRIVATE | ACC_STATIC,
                "intern",
                "(" + chmDesc + "Ljava/lang/Object;)Ljava/lang/Object;",
                null,
                null);
        LabelNode lNotNull = new LabelNode();
        LabelNode lMiss = new LabelNode();
        LabelNode lRetVal = new LabelNode();
        InsnList il = intern.instructions;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lNotNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lNotNull);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chmInternal, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        il.add(lMiss);
        il.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{chmInternal, "java/lang/Object", "java/lang/Object"},
                0,
                new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chmInternal, "size", "()I", false));
        il.add(new LdcInsnNode(65536));
        il.add(new JumpInsnNode(IF_ICMPGE, lRetVal));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                chmInternal,
                "putIfAbsent",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRetVal));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        il.add(lRetVal);
        il.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{chmInternal, "java/lang/Object", "java/lang/Object"},
                0,
                new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(intern);

        addTypedIntern(cn, "internBoxes", "BOXES", VS_BOXES, chmDesc);
        addTypedIntern(cn, "internSolid", "SOLID", VS_SOLID, chmDesc);
        addTypedIntern(cn, "internLiquid", "LIQUID", VS_LIQUID, chmDesc);
        addTypedIntern(cn, "internBlockState", "BLOCK_STATE", VS_BLOCKSTATE, chmDesc);
        return cn;
    }

    private static void addTypedIntern(ClassNode cn, String methodName, String fieldName, String typeInternal, String chmDesc) {
        MethodNode mn = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                methodName,
                "(L" + typeInternal + ";)L" + typeInternal + ";",
                null,
                null);
        mn.instructions.add(new FieldInsnNode(GETSTATIC, VS_INTERNER, fieldName, chmDesc));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(
                INVOKESTATIC, VS_INTERNER, "intern", "(" + chmDesc + "Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, typeInternal));
        mn.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mn);
    }

    // =========================================================================
    // Target 2: ferritecore-9.0.0-neoforge.jar
    // =========================================================================

    private static boolean patchFerriteCore(Path dir, boolean apply) throws IOException {
        Path pImpl = dir.resolve(FC_IMPL + ".class");
        Path pArrHash = dir.resolve(FC_ARR_HASH + ".class");
        Path pDedup = dir.resolve(FC_OCC_DEDUP + ".class");

        ClassNode cnImpl = readClass(pImpl);
        String postDesc = "(L" + MC_BS_BASE + ";)V";
        MethodNode mPost = requireMethod(cnImpl, "deduplicateCachePost", postDesc);

        boolean hookDone = hasMethodCall(mPost, FC_OCC_DEDUP, "deduplicateOcclusion", postDesc);
        boolean helpersExist = Files.isRegularFile(pArrHash) && Files.isRegularFile(pDedup);
        if (hookDone && helpersExist) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!hookDone) {
            List<AbstractInsnNode> rets = new ArrayList<>();
            for (AbstractInsnNode n = mPost.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == RETURN) {
                    rets.add(n);
                }
            }
            if (rets.size() != 1) {
                throw new IllegalStateException("Expected 1 RETURN in deduplicateCachePost, got " + rets.size());
            }
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(ALOAD, 0));
            hook.add(new MethodInsnNode(INVOKESTATIC, FC_OCC_DEDUP, "deduplicateOcclusion", postDesc, false));
            mPost.instructions.insertBefore(rets.get(0), hook);
            writeClass(pImpl, cnImpl);
        }

        writeClass(pArrHash, buildVoxelShapeArrayHashClass());
        writeClass(pDedup, buildOcclusionDedupClass());
        return true;
    }

    private static ClassNode buildVoxelShapeArrayHashClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FC_ARR_HASH;
        cn.superName = "java/lang/Object";
        cn.interfaces.add("it/unimi/dsi/fastutil/Hash$Strategy");

        String selfDesc = "L" + FC_ARR_HASH + ";";
        String vsArrDesc = "[L" + MC_VOXEL_SHAPE + ";";
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "INSTANCE", selfDesc, null, null));

        MethodNode ctor = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(RETURN));
        cn.methods.add(ctor);

        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(NEW, FC_ARR_HASH));
        clinit.instructions.add(new InsnNode(DUP));
        clinit.instructions.add(new MethodInsnNode(INVOKESPECIAL, FC_ARR_HASH, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(PUTSTATIC, FC_ARR_HASH, "INSTANCE", selfDesc));
        clinit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // public int hashCode(Object o)
        // locals: 0=this, 1=o, 2=arr, 3=h(I), 4=i(I)
        MethodNode mHash = new MethodNode(ACC_PUBLIC, "hashCode", "(Ljava/lang/Object;)I", null, null);
        LabelNode lHNonNull = new LabelNode();
        LabelNode lHLoop = new LabelNode();
        LabelNode lHEnd = new LabelNode();
        InsnList hl = mHash.instructions;
        hl.add(new VarInsnNode(ALOAD, 1));
        hl.add(new JumpInsnNode(IFNONNULL, lHNonNull));
        hl.add(new InsnNode(ICONST_0));
        hl.add(new InsnNode(IRETURN));

        hl.add(lHNonNull);
        hl.add(new FrameNode(F_SAME, 0, null, 0, null));
        hl.add(new VarInsnNode(ALOAD, 1));
        hl.add(new TypeInsnNode(CHECKCAST, vsArrDesc));
        hl.add(new VarInsnNode(ASTORE, 2));
        hl.add(new InsnNode(ICONST_1));
        hl.add(new VarInsnNode(ISTORE, 3));
        hl.add(new InsnNode(ICONST_0));
        hl.add(new VarInsnNode(ISTORE, 4));

        hl.add(lHLoop);
        hl.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{FC_ARR_HASH, "java/lang/Object", vsArrDesc, INTEGER, INTEGER},
                0,
                new Object[]{}));
        hl.add(new VarInsnNode(ILOAD, 4));
        hl.add(new VarInsnNode(ALOAD, 2));
        hl.add(new InsnNode(ARRAYLENGTH));
        hl.add(new JumpInsnNode(IF_ICMPGE, lHEnd));
        hl.add(new IntInsnNode(BIPUSH, 31));
        hl.add(new VarInsnNode(ILOAD, 3));
        hl.add(new InsnNode(IMUL));
        hl.add(new FieldInsnNode(GETSTATIC, FC_VS_HASH, "INSTANCE", "L" + FC_VS_HASH + ";"));
        hl.add(new VarInsnNode(ALOAD, 2));
        hl.add(new VarInsnNode(ILOAD, 4));
        hl.add(new InsnNode(AALOAD));
        hl.add(new MethodInsnNode(INVOKEVIRTUAL, FC_VS_HASH, "hashCode", "(L" + MC_VOXEL_SHAPE + ";)I", false));
        hl.add(new InsnNode(IADD));
        hl.add(new VarInsnNode(ISTORE, 3));
        hl.add(new VarInsnNode(ILOAD, 4));
        hl.add(new InsnNode(ICONST_1));
        hl.add(new InsnNode(IADD));
        hl.add(new VarInsnNode(ISTORE, 4));
        hl.add(new JumpInsnNode(GOTO, lHLoop));

        hl.add(lHEnd);
        hl.add(new FrameNode(
                F_FULL,
                5,
                new Object[]{FC_ARR_HASH, "java/lang/Object", vsArrDesc, INTEGER, INTEGER},
                0,
                new Object[]{}));
        hl.add(new VarInsnNode(ILOAD, 3));
        hl.add(new InsnNode(IRETURN));
        cn.methods.add(mHash);

        // public boolean equals(Object a, Object b)
        // locals: 0=this, 1=a, 2=b, 3=aa, 4=bb, 5=i(I)
        MethodNode mEq = new MethodNode(ACC_PUBLIC, "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", null, null);
        LabelNode lNotSame = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lELoop = new LabelNode();
        LabelNode lTrue = new LabelNode();
        InsnList el = mEq.instructions;
        el.add(new VarInsnNode(ALOAD, 1));
        el.add(new VarInsnNode(ALOAD, 2));
        el.add(new JumpInsnNode(IF_ACMPNE, lNotSame));
        el.add(new InsnNode(ICONST_1));
        el.add(new InsnNode(IRETURN));

        el.add(lNotSame);
        el.add(new FrameNode(F_SAME, 0, null, 0, null));
        el.add(new VarInsnNode(ALOAD, 1));
        el.add(new JumpInsnNode(IFNULL, lFalse));
        el.add(new VarInsnNode(ALOAD, 2));
        el.add(new JumpInsnNode(IFNULL, lFalse));
        el.add(new VarInsnNode(ALOAD, 1));
        el.add(new TypeInsnNode(CHECKCAST, vsArrDesc));
        el.add(new VarInsnNode(ASTORE, 3));
        el.add(new VarInsnNode(ALOAD, 2));
        el.add(new TypeInsnNode(CHECKCAST, vsArrDesc));
        el.add(new VarInsnNode(ASTORE, 4));
        el.add(new VarInsnNode(ALOAD, 3));
        el.add(new InsnNode(ARRAYLENGTH));
        el.add(new VarInsnNode(ALOAD, 4));
        el.add(new InsnNode(ARRAYLENGTH));
        el.add(new JumpInsnNode(IF_ICMPNE, lFalse));
        el.add(new InsnNode(ICONST_0));
        el.add(new VarInsnNode(ISTORE, 5));

        el.add(lELoop);
        el.add(new FrameNode(
                F_FULL,
                6,
                new Object[]{FC_ARR_HASH, "java/lang/Object", "java/lang/Object", vsArrDesc, vsArrDesc, INTEGER},
                0,
                new Object[]{}));
        el.add(new VarInsnNode(ILOAD, 5));
        el.add(new VarInsnNode(ALOAD, 3));
        el.add(new InsnNode(ARRAYLENGTH));
        el.add(new JumpInsnNode(IF_ICMPGE, lTrue));
        el.add(new FieldInsnNode(GETSTATIC, FC_VS_HASH, "INSTANCE", "L" + FC_VS_HASH + ";"));
        el.add(new VarInsnNode(ALOAD, 3));
        el.add(new VarInsnNode(ILOAD, 5));
        el.add(new InsnNode(AALOAD));
        el.add(new VarInsnNode(ALOAD, 4));
        el.add(new VarInsnNode(ILOAD, 5));
        el.add(new InsnNode(AALOAD));
        el.add(new MethodInsnNode(
                INVOKEVIRTUAL,
                FC_VS_HASH,
                "equals",
                "(L" + MC_VOXEL_SHAPE + ";L" + MC_VOXEL_SHAPE + ";)Z",
                false));
        el.add(new JumpInsnNode(IFEQ, lFalse));
        el.add(new VarInsnNode(ILOAD, 5));
        el.add(new InsnNode(ICONST_1));
        el.add(new InsnNode(IADD));
        el.add(new VarInsnNode(ISTORE, 5));
        el.add(new JumpInsnNode(GOTO, lELoop));

        el.add(lTrue);
        el.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{FC_ARR_HASH, "java/lang/Object", "java/lang/Object"},
                0,
                new Object[]{}));
        el.add(new InsnNode(ICONST_1));
        el.add(new InsnNode(IRETURN));

        el.add(lFalse);
        el.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{FC_ARR_HASH, "java/lang/Object", "java/lang/Object"},
                0,
                new Object[]{}));
        el.add(new InsnNode(ICONST_0));
        el.add(new InsnNode(IRETURN));
        cn.methods.add(mEq);
        return cn;
    }

    private static ClassNode buildOcclusionDedupClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = FC_OCC_DEDUP;
        cn.superName = "java/lang/Object";

        String mapInternal = "it/unimi/dsi/fastutil/objects/Object2ObjectOpenCustomHashMap";
        String mapDesc = "L" + mapInternal + ";";
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "CACHE_OCCLUSION_FACES", mapDesc, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "F_OCC_SHAPE", "Ljava/lang/reflect/Field;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "F_OCC_FACES", "Ljava/lang/reflect/Field;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "EMPTY_FACES", "Ljava/lang/Object;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, "FULL_FACES", "Ljava/lang/Object;", null, null));

        // static { ... }
        // locals: 0=cls, 1=f
        MethodNode clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
        LabelNode lTry = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        clinit.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));

        InsnList ci = clinit.instructions;
        ci.add(new TypeInsnNode(NEW, mapInternal));
        ci.add(new InsnNode(DUP));
        ci.add(new FieldInsnNode(GETSTATIC, FC_ARR_HASH, "INSTANCE", "L" + FC_ARR_HASH + ";"));
        ci.add(new MethodInsnNode(
                INVOKESPECIAL, mapInternal, "<init>", "(Lit/unimi/dsi/fastutil/Hash$Strategy;)V", false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_OCC_DEDUP, "CACHE_OCCLUSION_FACES", mapDesc));

        ci.add(lTry);
        ci.add(new LdcInsnNode(org.objectweb.asm.Type.getObjectType(MC_BS_BASE)));
        ci.add(new VarInsnNode(ASTORE, 0));

        // F_OCC_SHAPE
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("occlusionShape"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_OCC_DEDUP, "F_OCC_SHAPE", "Ljava/lang/reflect/Field;"));

        // F_OCC_FACES
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("occlusionShapesByFace"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_OCC_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));

        // EMPTY_FACES
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("EMPTY_OCCLUSION_SHAPES"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ACONST_NULL));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_OCC_DEDUP, "EMPTY_FACES", "Ljava/lang/Object;"));

        // FULL_FACES
        ci.add(new VarInsnNode(ALOAD, 0));
        ci.add(new LdcInsnNode("FULL_BLOCK_OCCLUSION_SHAPES"));
        ci.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ci.add(new VarInsnNode(ASTORE, 1));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ICONST_1));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ci.add(new VarInsnNode(ALOAD, 1));
        ci.add(new InsnNode(ACONST_NULL));
        ci.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ci.add(new FieldInsnNode(PUTSTATIC, FC_OCC_DEDUP, "FULL_FACES", "Ljava/lang/Object;"));

        ci.add(lEnd);
        ci.add(new JumpInsnNode(GOTO, lDone));

        ci.add(lCatch);
        ci.add(new FrameNode(F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        ci.add(new InsnNode(POP));

        ci.add(lDone);
        ci.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ci.add(new InsnNode(RETURN));
        cn.methods.add(clinit);

        // private static synchronized Object internMap(Map map, Object key)
        // locals: 0=map, 1=key, 2=existing
        MethodNode mIntern = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED,
                "internMap",
                "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;",
                null,
                null);
        LabelNode lIMiss = new LabelNode();
        LabelNode lIRetKey = new LabelNode();
        InsnList mil = mIntern.instructions;
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new VarInsnNode(ALOAD, 1));
        mil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        mil.add(new VarInsnNode(ASTORE, 2));
        mil.add(new VarInsnNode(ALOAD, 2));
        mil.add(new JumpInsnNode(IFNULL, lIMiss));
        mil.add(new VarInsnNode(ALOAD, 2));
        mil.add(new InsnNode(ARETURN));

        mil.add(lIMiss);
        mil.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"},
                0,
                new Object[]{}));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        mil.add(new LdcInsnNode(131072));
        mil.add(new JumpInsnNode(IF_ICMPGE, lIRetKey));
        mil.add(new VarInsnNode(ALOAD, 0));
        mil.add(new VarInsnNode(ALOAD, 1));
        mil.add(new VarInsnNode(ALOAD, 1));
        mil.add(new MethodInsnNode(
                INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        mil.add(new InsnNode(POP));

        mil.add(lIRetKey);
        mil.add(new FrameNode(
                F_FULL,
                3,
                new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"},
                0,
                new Object[]{}));
        mil.add(new VarInsnNode(ALOAD, 1));
        mil.add(new InsnNode(ARETURN));
        cn.methods.add(mIntern);

        // public static void deduplicateOcclusion(BlockBehaviour$BlockStateBase state)
        // locals: 0=state, 1=occ, 2=canon, 3=faces, 4=canonFaces
        MethodNode mDedup = new MethodNode(
                ACC_PUBLIC | ACC_STATIC,
                "deduplicateOcclusion",
                "(L" + MC_BS_BASE + ";)V",
                null,
                null);
        LabelNode lRet = new LabelNode();
        LabelNode lDTry = new LabelNode();
        LabelNode lDEnd = new LabelNode();
        LabelNode lDCatch = new LabelNode();
        LabelNode lAfterShape = new LabelNode();
        mDedup.tryCatchBlocks.add(new TryCatchBlockNode(lDTry, lDEnd, lDCatch, "java/lang/Throwable"));

        InsnList dl = mDedup.instructions;
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new JumpInsnNode(IFNULL, lRet));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "F_OCC_SHAPE", "Ljava/lang/reflect/Field;"));
        dl.add(new JumpInsnNode(IFNULL, lRet));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));
        dl.add(new JumpInsnNode(IFNULL, lRet));

        dl.add(lDTry);
        // 1. Deduplicate occlusionShape via BlockStateCacheImpl.CACHE_COLLIDE
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "F_OCC_SHAPE", "Ljava/lang/reflect/Field;"));
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        dl.add(new VarInsnNode(ASTORE, 1));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new TypeInsnNode(INSTANCEOF, FC_ARRAY_VS_ACCESS));
        dl.add(new JumpInsnNode(IFEQ, lAfterShape));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new TypeInsnNode(INSTANCEOF, MC_ARRAY_VS));
        dl.add(new JumpInsnNode(IFEQ, lAfterShape));
        dl.add(new FieldInsnNode(GETSTATIC, FC_IMPL, "CACHE_COLLIDE", "Ljava/util/Map;"));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new MethodInsnNode(
                INVOKESTATIC, FC_OCC_DEDUP, "internMap", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;", false));
        dl.add(new VarInsnNode(ASTORE, 2));
        dl.add(new VarInsnNode(ALOAD, 2));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lAfterShape));
        dl.add(new VarInsnNode(ALOAD, 2));
        dl.add(new TypeInsnNode(CHECKCAST, MC_ARRAY_VS));
        dl.add(new VarInsnNode(ALOAD, 1));
        dl.add(new TypeInsnNode(CHECKCAST, MC_ARRAY_VS));
        dl.add(new MethodInsnNode(
                INVOKESTATIC, FC_IMPL, "replaceInternals", "(L" + MC_ARRAY_VS + ";L" + MC_ARRAY_VS + ";)V", false));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "F_OCC_SHAPE", "Ljava/lang/reflect/Field;"));
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new VarInsnNode(ALOAD, 2));
        dl.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));

        // 2. Deduplicate occlusionShapesByFace via CACHE_OCCLUSION_FACES
        dl.add(lAfterShape);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 0, new Object[]{}));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        dl.add(new VarInsnNode(ASTORE, 3));
        dl.add(new VarInsnNode(ALOAD, 3));
        dl.add(new JumpInsnNode(IFNULL, lDEnd));
        dl.add(new VarInsnNode(ALOAD, 3));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "EMPTY_FACES", "Ljava/lang/Object;"));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lDEnd));
        dl.add(new VarInsnNode(ALOAD, 3));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "FULL_FACES", "Ljava/lang/Object;"));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lDEnd));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "CACHE_OCCLUSION_FACES", mapDesc));
        dl.add(new VarInsnNode(ALOAD, 3));
        dl.add(new MethodInsnNode(
                INVOKESTATIC, FC_OCC_DEDUP, "internMap", "(Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;", false));
        dl.add(new VarInsnNode(ASTORE, 4));
        dl.add(new VarInsnNode(ALOAD, 4));
        dl.add(new VarInsnNode(ALOAD, 3));
        dl.add(new JumpInsnNode(IF_ACMPEQ, lDEnd));
        dl.add(new FieldInsnNode(GETSTATIC, FC_OCC_DEDUP, "F_OCC_FACES", "Ljava/lang/reflect/Field;"));
        dl.add(new VarInsnNode(ALOAD, 0));
        dl.add(new VarInsnNode(ALOAD, 4));
        dl.add(new MethodInsnNode(
                INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false));

        dl.add(lDEnd);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 0, new Object[]{}));
        dl.add(new JumpInsnNode(GOTO, lRet));

        dl.add(lDCatch);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 1, new Object[]{"java/lang/Throwable"}));
        dl.add(new InsnNode(POP));

        dl.add(lRet);
        dl.add(new FrameNode(F_FULL, 1, new Object[]{MC_BS_BASE}, 0, new Object[]{}));
        dl.add(new InsnNode(RETURN));
        cn.methods.add(mDedup);
        return cn;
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
    src = work_dir / "RamReducePatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "RamReducePatcher", target, mode, str(work_dir)],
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
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".ram_patch_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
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


def handle_target(
    target: str,
    modified: tuple[str, ...],
    added: tuple[str, ...],
    jar_path: pathlib.Path,
    apply: bool,
) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in modified:
            if entry not in names:
                print(f"ERROR: {jar_path.name} missing {entry}", file=sys.stderr)
                return 2
        extracted = {entry: zf.read(entry) for entry in modified}
        for entry in added:
            if entry in names:
                extracted[entry] = zf.read(entry)

    with tempfile.TemporaryDirectory(prefix=f"ram_{target}_") as td:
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

        replacements = {entry: (work_dir / entry).read_bytes() for entry in modified}
        additions = {entry: (work_dir / entry).read_bytes() for entry in added}
        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(f"{jar_path.name} [{target}]: patched")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Patch VS2 blockstate interning and FerriteCore occlusion dedup")
    parser.add_argument("--target", required=True, choices=("vs2", "ferritecore"))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    if args.target == "vs2":
        return handle_target("vs2", VS2_MODIFIED_CLASSES, VS2_ADDED_CLASSES, args.jar, args.apply)
    if args.target == "ferritecore":
        return handle_target("ferritecore", FC_MODIFIED_CLASSES, FC_ADDED_CLASSES, args.jar, args.apply)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
