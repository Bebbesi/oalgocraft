#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Titanium-Suite-26.4.jar
SavedData / ItemStack serialization null HolderGetter$Provider NPE fix.

Fixes server tick crash during world save:
  java.lang.NullPointerException: Cannot invoke
  "net.minecraft.core.HolderGetter$Provider.createSerializationContext(DynamicOps)"
  because "provider" is null
    at com.buuz135.industrial.utils.ItemStackUtils.writeStack(ItemStackUtils.java:46)
    at com.buuz135.industrial.worlddata.BackpackDataManager$SlotDefinition.serializeNBT
    at com.buuz135.industrial.worlddata.BackpackDataManager$BackpackItemHandler.serializeNBT
    at com.buuz135.industrial.worlddata.BackpackDataManager.lambda$save$0
    at com.buuz135.industrial.worlddata.BackpackDataManager.save

Root cause:
MC 26.4 SavedDataType Codec.xmap lambdas in Titanium-Suite pass literal null for
HolderGetter$Provider into save()/load() on BackpackDataManager, EnderSavedData,
MycelialDataManager, and RewardWorldStorage, and ItemStackUtils /
ItemStackSerialization / functionalstorage Utils call
provider.createSerializationContext(NbtOps.INSTANCE) or
RegistryOps.create(NbtOps.INSTANCE, provider) without null resolution.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes, ZERO COMPUTE_FRAMES):
- Adds public static ItemStackSerialization.oalgo$resolveProvider(HolderGetter$Provider)
  returning:
    1) provider unchanged when non-null
    2) ServerLifecycleHooks.getCurrentServer().registryAccess() when server is running
       (full live RegistryAccess$Frozen so backpacks/drawers serialize with zero data loss)
    3) RegistryAccess.EMPTY as safe non-null dedicated-server-safe fallback
- Guards null HolderGetter$Provider in:
  - com/hrznstudio/titanium/util/ItemStackSerialization.{save,load}
  - com/buuz135/industrial/utils/ItemStackUtils.{writeStack,readStack}
  - com/buuz135/industrial/worlddata/BackpackDataManager.{save,load,lambda$static$0,lambda$static$1}
  - com/buuz135/functionalstorage/util/Utils.{serialize,deserialize,deserializeFluid}
  - com/buuz135/functionalstorage/world/EnderSavedData.{save,lambda$static$2}
  - com/buuz135/functionalstorage/inventory/EnderInventoryHandler.{serializeNBT,deserializeNBT}
  - com/buuz135/functionalstorage/fluid/BigFluidHandler.{serializeNBT,deserializeNBT}
  - com/buuz135/industrial/worlddata/MycelialDataManager.{save,load,lambda$static$0,lambda$static$1}
  - com/hrznstudio/titanium/reward/storage/RewardWorldStorage.{save,load,lambda$static$0,lambda$static$1}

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
    "com/hrznstudio/titanium/util/ItemStackSerialization.class",
    "com/buuz135/industrial/utils/ItemStackUtils.class",
    "com/buuz135/industrial/worlddata/BackpackDataManager.class",
    "com/buuz135/functionalstorage/util/Utils.class",
    "com/buuz135/functionalstorage/world/EnderSavedData.class",
    "com/buuz135/functionalstorage/inventory/EnderInventoryHandler.class",
    "com/buuz135/functionalstorage/fluid/BigFluidHandler.class",
    "com/buuz135/industrial/worlddata/MycelialDataManager.class",
    "com/hrznstudio/titanium/reward/storage/RewardWorldStorage.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21TitaniumBackpackNpePatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String PROVIDER = "net/minecraft/core/HolderGetter$Provider";
    static final String PROVIDER_DESC = "L" + PROVIDER + ";";
    static final String COMPOUND_DESC = "Lnet/minecraft/nbt/CompoundTag;";
    static final String ITEMSTACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    static final String FLUIDSTACK_DESC = "Lnet/neoforged/neoforge/fluids/FluidStack;";
    static final String REGISTRY_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String REGISTRY_ACCESS_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    static final String REGISTRY_ACCESS_FROZEN_DESC = "L" + REGISTRY_ACCESS_FROZEN + ";";
    static final String SERVER_HOOKS = "net/neoforged/neoforge/server/ServerLifecycleHooks";
    static final String MC_SERVER = "net/minecraft/server/MinecraftServer";

    static final String HELPER_OWNER = "com/hrznstudio/titanium/util/ItemStackSerialization";
    static final String HELPER_NAME = "oalgo$resolveProvider";
    static final String HELPER_DESC = "(" + PROVIDER_DESC + ")" + PROVIDER_DESC;

    static final String ISS_REL = HELPER_OWNER + ".class";
    static final String ISU_REL = "com/buuz135/industrial/utils/ItemStackUtils.class";
    static final String BDM_REL = "com/buuz135/industrial/worlddata/BackpackDataManager.class";
    static final String FS_UTILS_REL = "com/buuz135/functionalstorage/util/Utils.class";
    static final String ENDER_SD_REL = "com/buuz135/functionalstorage/world/EnderSavedData.class";
    static final String ENDER_IH_REL = "com/buuz135/functionalstorage/inventory/EnderInventoryHandler.class";
    static final String BIG_FH_REL = "com/buuz135/functionalstorage/fluid/BigFluidHandler.class";
    static final String MYC_DM_REL = "com/buuz135/industrial/worlddata/MycelialDataManager.class";
    static final String RWD_WS_REL = "com/hrznstudio/titanium/reward/storage/RewardWorldStorage.class";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21TitaniumBackpackNpePatcher <check|apply> <inDir> <outDir>");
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

        int[] rcs = new int[] {
            processItemStackSerialization(inDir, outDir, checkOnly),
            processItemStackUtils(inDir, outDir, checkOnly),
            processBackpackDataManager(inDir, outDir, checkOnly),
            processFsUtils(inDir, outDir, checkOnly),
            processEnderSavedData(inDir, outDir, checkOnly),
            processEnderInventoryHandler(inDir, outDir, checkOnly),
            processBigFluidHandler(inDir, outDir, checkOnly),
            processMycelialDataManager(inDir, outDir, checkOnly),
            processRewardWorldStorage(inDir, outDir, checkOnly),
        };

        boolean needsPatch = false;
        for (int rc : rcs) {
            if (rc == RC_PRECOND_FAIL) {
                System.exit(RC_PRECOND_FAIL);
            }
            if (rc == RC_NEEDS_PATCH) {
                needsPatch = true;
            }
        }
        if (checkOnly) {
            if (!needsPatch) {
                System.out.println("CHECK_OK: all 9 Titanium-Suite serialization/SavedData classes already patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: states=" + Arrays.toString(rcs));
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode firstRealInsn(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    static boolean isResolverCall(AbstractInsnNode n) {
        if (n instanceof MethodInsnNode mi) {
            return mi.getOpcode() == Opcodes.INVOKESTATIC
                && HELPER_OWNER.equals(mi.owner)
                && HELPER_NAME.equals(mi.name)
                && HELPER_DESC.equals(mi.desc);
        }
        return false;
    }

    static boolean hasEntryGuard(MethodNode m, int localIdx) {
        AbstractInsnNode a = firstRealInsn(m);
        if (!(a instanceof VarInsnNode v1) || v1.getOpcode() != Opcodes.ALOAD || v1.var != localIdx) {
            return false;
        }
        AbstractInsnNode b = nextReal(a);
        if (!isResolverCall(b)) {
            return false;
        }
        AbstractInsnNode c = nextReal(b);
        return (c instanceof VarInsnNode v2) && v2.getOpcode() == Opcodes.ASTORE && v2.var == localIdx;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n.getNext(); cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    static boolean hasMethodCall(MethodNode m, String owner, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if ((owner == null || owner.equals(mi.owner)) && name.equals(mi.name)) {
                    return true;
                }
            }
        }
        return false;
    }

    static void injectEntryGuard(MethodNode m, int localIdx) {
        AbstractInsnNode first = firstRealInsn(m);
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, localIdx));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, HELPER_NAME, HELPER_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, localIdx));
        m.instructions.insertBefore(first, il);
    }

    // Returns 0 if already patched, 1 if unpatched & valid, 2 if precondition mismatch.
    static int checkOrPatchNullLambda(MethodNode m, String expectedCallOwner, String expectedCallName, boolean apply) {
        if (m == null) {
            return RC_PRECOND_FAIL;
        }
        if (!hasMethodCall(m, expectedCallOwner, expectedCallName)) {
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> nullNodes = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ACONST_NULL) {
                nullNodes.add(n);
            }
        }
        if (nullNodes.size() != 1) {
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode nullNode = nullNodes.get(0);
        AbstractInsnNode after = nextReal(nullNode);
        if (isResolverCall(after)) {
            return RC_OK;
        }
        if (apply) {
            m.instructions.insert(
                nullNode,
                new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, HELPER_NAME, HELPER_DESC, false)
            );
        }
        return RC_NEEDS_PATCH;
    }

    static MethodNode buildResolveProviderMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            HELPER_NAME,
            HELPER_DESC,
            null,
            null
        );
        InsnList il = m.instructions;
        LabelNode lNull = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        // if (provider != null) return provider;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));

        // MinecraftServer server = ServerLifecycleHooks.getCurrentServer();
        // if (server != null) {
        //     RegistryAccess.Frozen access = server.registryAccess();
        //     if (access != null) return access;
        // }
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{PROVIDER}, 0, new Object[]{}));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            SERVER_HOOKS,
            "getCurrentServer",
            "()L" + MC_SERVER + ";",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            MC_SERVER,
            "registryAccess",
            "()" + REGISTRY_ACCESS_FROZEN_DESC,
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        // return RegistryAccess.EMPTY;
        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{PROVIDER}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRY_ACCESS, "EMPTY", REGISTRY_ACCESS_FROZEN_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));

        m.maxStack = 2;
        m.maxLocals = 3;
        return m;
    }

    static byte[] readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) return null;
        return Files.readAllBytes(p);
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static int processItemStackSerialization(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, ISS_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + ISS_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode mSave = findMethod(cn, "save", "(" + PROVIDER_DESC + ITEMSTACK_DESC + ")" + COMPOUND_DESC);
        MethodNode mLoad = findMethod(cn, "load", "(" + PROVIDER_DESC + COMPOUND_DESC + ")" + ITEMSTACK_DESC);
        if (mSave == null || mLoad == null
                || !hasMethodCall(mSave, PROVIDER, "createSerializationContext")
                || !hasMethodCall(mLoad, PROVIDER, "createSerializationContext")) {
            System.err.println("PRECOND_FAIL: ItemStackSerialization signature/body mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        boolean saveGuarded = hasEntryGuard(mSave, 0);
        boolean loadGuarded = hasEntryGuard(mLoad, 0);
        if (hasHelper && saveGuarded && loadGuarded) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!hasHelper) {
            cn.methods.add(buildResolveProviderMethod());
        }
        if (!saveGuarded) {
            injectEntryGuard(mSave, 0);
        }
        if (!loadGuarded) {
            injectEntryGuard(mLoad, 0);
        }
        writeClass(outDir, ISS_REL, cr, cn);
        return RC_OK;
    }

    static int processItemStackUtils(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, ISU_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + ISU_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode mWrite = findMethod(cn, "writeStack", "(" + PROVIDER_DESC + ITEMSTACK_DESC + ")" + COMPOUND_DESC);
        MethodNode mRead = findMethod(cn, "readStack", "(" + PROVIDER_DESC + COMPOUND_DESC + ")" + ITEMSTACK_DESC);
        if (mWrite == null || mRead == null
                || !hasMethodCall(mWrite, PROVIDER, "createSerializationContext")
                || !hasMethodCall(mRead, PROVIDER, "createSerializationContext")) {
            System.err.println("PRECOND_FAIL: ItemStackUtils writeStack/readStack mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean wGuarded = hasEntryGuard(mWrite, 0);
        boolean rGuarded = hasEntryGuard(mRead, 0);
        if (wGuarded && rGuarded) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!wGuarded) injectEntryGuard(mWrite, 0);
        if (!rGuarded) injectEntryGuard(mRead, 0);
        writeClass(outDir, ISU_REL, cr, cn);
        return RC_OK;
    }

    static int processBackpackDataManager(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, BDM_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + BDM_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String owner = "com/buuz135/industrial/worlddata/BackpackDataManager";
        MethodNode mSave = findMethod(cn, "save", "(" + COMPOUND_DESC + PROVIDER_DESC + ")" + COMPOUND_DESC);
        MethodNode mLoad = findMethod(cn, "load", "(" + PROVIDER_DESC + COMPOUND_DESC + ")L" + owner + ";");
        MethodNode mL1 = findMethod(cn, "lambda$static$1", "(L" + owner + ";)" + COMPOUND_DESC);
        MethodNode mL0 = findMethod(cn, "lambda$static$0", "(" + COMPOUND_DESC + ")L" + owner + ";");
        if (mSave == null || mLoad == null || mL1 == null || mL0 == null) {
            System.err.println("PRECOND_FAIL: BackpackDataManager method mismatch");
            return RC_PRECOND_FAIL;
        }
        int rcL1 = checkOrPatchNullLambda(mL1, owner, "save", false);
        int rcL0 = checkOrPatchNullLambda(mL0, owner, "load", false);
        if (rcL1 == RC_PRECOND_FAIL || rcL0 == RC_PRECOND_FAIL) {
            System.err.println("PRECOND_FAIL: BackpackDataManager lambda mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean saveGuarded = hasEntryGuard(mSave, 2);
        boolean loadGuarded = hasEntryGuard(mLoad, 0);
        if (saveGuarded && loadGuarded && rcL1 == RC_OK && rcL0 == RC_OK) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!saveGuarded) injectEntryGuard(mSave, 2);
        if (!loadGuarded) injectEntryGuard(mLoad, 0);
        if (rcL1 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL1, owner, "save", true);
        if (rcL0 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL0, owner, "load", true);
        writeClass(outDir, BDM_REL, cr, cn);
        return RC_OK;
    }

    static int processFsUtils(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, FS_UTILS_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + FS_UTILS_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode mSer = findMethod(cn, "serialize", "(" + PROVIDER_DESC + ITEMSTACK_DESC + ")" + COMPOUND_DESC);
        MethodNode mDes = findMethod(cn, "deserialize", "(" + PROVIDER_DESC + COMPOUND_DESC + ")" + ITEMSTACK_DESC);
        MethodNode mDesF = findMethod(cn, "deserializeFluid", "(" + PROVIDER_DESC + COMPOUND_DESC + ")" + FLUIDSTACK_DESC);
        if (mSer == null || mDes == null || mDesF == null
                || !hasMethodCall(mSer, "net/minecraft/resources/RegistryOps", "create")
                || !hasMethodCall(mDes, "net/minecraft/resources/RegistryOps", "create")
                || !hasMethodCall(mDesF, "net/minecraft/resources/RegistryOps", "create")) {
            System.err.println("PRECOND_FAIL: functionalstorage Utils signature/body mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean g1 = hasEntryGuard(mSer, 0);
        boolean g2 = hasEntryGuard(mDes, 0);
        boolean g3 = hasEntryGuard(mDesF, 0);
        if (g1 && g2 && g3) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!g1) injectEntryGuard(mSer, 0);
        if (!g2) injectEntryGuard(mDes, 0);
        if (!g3) injectEntryGuard(mDesF, 0);
        writeClass(outDir, FS_UTILS_REL, cr, cn);
        return RC_OK;
    }

    static int processEnderSavedData(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, ENDER_SD_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + ENDER_SD_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String owner = "com/buuz135/functionalstorage/world/EnderSavedData";
        MethodNode mSave = findMethod(cn, "save", "(" + COMPOUND_DESC + PROVIDER_DESC + ")" + COMPOUND_DESC);
        MethodNode mL2 = findMethod(cn, "lambda$static$2", "(L" + owner + ";)" + COMPOUND_DESC);
        if (mSave == null || mL2 == null) {
            System.err.println("PRECOND_FAIL: EnderSavedData method mismatch");
            return RC_PRECOND_FAIL;
        }
        int rcL2 = checkOrPatchNullLambda(mL2, owner, "save", false);
        if (rcL2 == RC_PRECOND_FAIL) {
            System.err.println("PRECOND_FAIL: EnderSavedData lambda mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean saveGuarded = hasEntryGuard(mSave, 2);
        if (saveGuarded && rcL2 == RC_OK) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!saveGuarded) injectEntryGuard(mSave, 2);
        if (rcL2 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL2, owner, "save", true);
        writeClass(outDir, ENDER_SD_REL, cr, cn);
        return RC_OK;
    }

    static int processNbtSerializablePair(Path inDir, Path outDir, String rel, String label, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, rel);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode mSer = findMethod(cn, "serializeNBT", "(" + PROVIDER_DESC + ")" + COMPOUND_DESC);
        MethodNode mDes = findMethod(cn, "deserializeNBT", "(" + PROVIDER_DESC + COMPOUND_DESC + ")V");
        if (mSer == null || mDes == null) {
            System.err.println("PRECOND_FAIL: " + label + " serializeNBT/deserializeNBT mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean g1 = hasEntryGuard(mSer, 1);
        boolean g2 = hasEntryGuard(mDes, 1);
        if (g1 && g2) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!g1) injectEntryGuard(mSer, 1);
        if (!g2) injectEntryGuard(mDes, 1);
        writeClass(outDir, rel, cr, cn);
        return RC_OK;
    }

    static int processEnderInventoryHandler(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        return processNbtSerializablePair(inDir, outDir, ENDER_IH_REL, "EnderInventoryHandler", checkOnly);
    }

    static int processBigFluidHandler(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        return processNbtSerializablePair(inDir, outDir, BIG_FH_REL, "BigFluidHandler", checkOnly);
    }

    static int processMycelialDataManager(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, MYC_DM_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + MYC_DM_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String owner = "com/buuz135/industrial/worlddata/MycelialDataManager";
        MethodNode mSave = findMethod(cn, "save", "(" + COMPOUND_DESC + PROVIDER_DESC + ")" + COMPOUND_DESC);
        MethodNode mLoad = findMethod(cn, "load", "(" + PROVIDER_DESC + COMPOUND_DESC + ")L" + owner + ";");
        MethodNode mL1 = findMethod(cn, "lambda$static$1", "(L" + owner + ";)" + COMPOUND_DESC);
        MethodNode mL0 = findMethod(cn, "lambda$static$0", "(" + COMPOUND_DESC + ")L" + owner + ";");
        if (mSave == null || mLoad == null || mL1 == null || mL0 == null) {
            System.err.println("PRECOND_FAIL: MycelialDataManager method mismatch");
            return RC_PRECOND_FAIL;
        }
        int rcL1 = checkOrPatchNullLambda(mL1, owner, "save", false);
        int rcL0 = checkOrPatchNullLambda(mL0, owner, "load", false);
        if (rcL1 == RC_PRECOND_FAIL || rcL0 == RC_PRECOND_FAIL) {
            System.err.println("PRECOND_FAIL: MycelialDataManager lambda mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean saveGuarded = hasEntryGuard(mSave, 2);
        boolean loadGuarded = hasEntryGuard(mLoad, 0);
        if (saveGuarded && loadGuarded && rcL1 == RC_OK && rcL0 == RC_OK) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!saveGuarded) injectEntryGuard(mSave, 2);
        if (!loadGuarded) injectEntryGuard(mLoad, 0);
        if (rcL1 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL1, owner, "save", true);
        if (rcL0 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL0, owner, "load", true);
        writeClass(outDir, MYC_DM_REL, cr, cn);
        return RC_OK;
    }

    static int processRewardWorldStorage(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = readClass(inDir, RWD_WS_REL);
        if (orig == null) {
            System.err.println("PRECOND_FAIL: missing " + RWD_WS_REL);
            return RC_PRECOND_FAIL;
        }
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String owner = "com/hrznstudio/titanium/reward/storage/RewardWorldStorage";
        MethodNode mSave = findMethod(cn, "save", "(" + COMPOUND_DESC + PROVIDER_DESC + ")" + COMPOUND_DESC);
        MethodNode mLoad = findMethod(cn, "load", "(" + COMPOUND_DESC + PROVIDER_DESC + ")L" + owner + ";");
        MethodNode mL1 = findMethod(cn, "lambda$static$1", "(L" + owner + ";)" + COMPOUND_DESC);
        MethodNode mL0 = findMethod(cn, "lambda$static$0", "(" + COMPOUND_DESC + ")L" + owner + ";");
        if (mSave == null || mLoad == null || mL1 == null || mL0 == null) {
            System.err.println("PRECOND_FAIL: RewardWorldStorage method mismatch");
            return RC_PRECOND_FAIL;
        }
        int rcL1 = checkOrPatchNullLambda(mL1, owner, "save", false);
        int rcL0 = checkOrPatchNullLambda(mL0, owner, "load", false);
        if (rcL1 == RC_PRECOND_FAIL || rcL0 == RC_PRECOND_FAIL) {
            System.err.println("PRECOND_FAIL: RewardWorldStorage lambda mismatch");
            return RC_PRECOND_FAIL;
        }
        boolean saveGuarded = hasEntryGuard(mSave, 2);
        boolean loadGuarded = hasEntryGuard(mLoad, 2);
        if (saveGuarded && loadGuarded && rcL1 == RC_OK && rcL0 == RC_OK) {
            return RC_OK;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }
        if (!saveGuarded) injectEntryGuard(mSave, 2);
        if (!loadGuarded) injectEntryGuard(mLoad, 2);
        if (rcL1 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL1, owner, "save", true);
        if (rcL0 == RC_NEEDS_PATCH) checkOrPatchNullLambda(mL0, owner, "load", true);
        writeClass(outDir, RWD_WS_REL, cr, cn);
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

    out_jar.parent.mkdir(parents=True, exist_ok=True)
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
    java_src = work_dir / "V21TitaniumBackpackNpePatcher.java"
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
        description="Patch Titanium-Suite-26.4.jar to resolve null HolderGetter$Provider in SavedData/ItemStack serialization."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Titanium-Suite-26.4.jar")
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

    with tempfile.TemporaryDirectory(prefix="v21_titanium_npe_") as td:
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
            [java_exe, "-cp", cp, "V21TitaniumBackpackNpePatcher", mode, str(in_dir), str(out_dir)],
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
                out_jar.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
