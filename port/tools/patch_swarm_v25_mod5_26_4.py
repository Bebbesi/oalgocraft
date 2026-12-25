#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 3 Slice 05 (MC 26.4 / NeoForge 26.4):
  1. ImmersiveEngineering-Suite-26.4.jar
     - Adds blusunrize/immersiveengineering/api/compat/transfer/OalgoMutableItemAccess
       (SnapshotJournal<Object[]> + ItemAccess allowing item-type exchanges such as
       minecraft:bucket <-> water/lava/creosote/biodiesel/crudeoil buckets with full
       transactional rollback).
     - Rewrites the 3 OalgoEmptyItemAccess.forStack(ItemStack) calls in FluidUtil
       (getFluidHandler(ItemStack), tryPickUpFluid, tryPlaceFluid) to
       OalgoMutableItemAccess.forStack(ItemStack).
       Root cause: NeoForge 26.4 StackItemAccess.insert rejects any ItemResource whose
       Item differs from the initial Item and only mutates a private SimpleContainer array.
     - Replaces absent org/apache/commons/compress/utils/IOUtils.closeQuietly calls in
       blusunrize/immersiveengineering/client/ClientUtils.readBufferedImage with a
       dependency-free ClientUtils.oalgo$closeQuietly(Closeable) helper (fixes P0 NCDFE
       flagged by w3-log-5 #4248).
     - Replaces reference comparison `hit != FULL_MAX` (IF_ACMPEQ) with
       `!hit.equals(FULL_MAX)` in tech/muddykat/engineered_schematics/helper/SchematicRenderer
       (hit is a newly allocated MutableBlockPos copy of FULL_MAX, so != was always true).
  2. Powah-26.4.0-alpha.jar
     - Rewrites CuriosCompat.lambda$addCurioStacks$0 to emit
       ItemAccess.forHandlerIndex(stackHandler.getStacks(), i) instead of
       ItemAccess.forStack(stack).
       Root cause: StackItemAccess discards ItemAccessEnergyHandler.exchange writes,
       so Player Transmitter / Battery charging of Curio slots drained FE with 0 charge.
  3. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar
     - Adds sonar/fluxnetworks/common/device/OalgoWirelessAccess, adds
       CuriosIntegration.chargeAll(ServerPlayer, long, boolean), and rewrites
       FluxControllerHandler.chargeAllItems(long, boolean) to charge all 5 wireless
       modes (MAIN_HAND, OFF_HAND, HOT_BAR, ARMOR, CURIOS) via live mutable
       ItemAccess.forPlayerSlot / ItemAccess.forHandlerIndex (falling back to any
       non-ForgeEnergy IItemEnergyConnector).
       Root cause: FluxControllerHandler routed through FluxUtils.get(stack, Energy.ITEM)
       -> ItemAccess.forStack(stack), silently discarding 100% of charged energy.

Pure OW2 ASM 9.x: ClassReader.EXPAND_FRAMES, explicit F_NEW StackMapTable frames,
ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES), CheckClassAdapter + BasicVerifier.
Preserves ZIP entry order/compression (keeps nested JiJ jars ZIP_STORED), strips JAR
signatures when modified, and writes deterministically via atomic replacement.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
HELPER_CLASS_NAME = "PatchSwarmV25Mod5"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchSwarmV25Mod5 {
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_RESOURCE = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String RESOURCE_HANDLER = "net/neoforged/neoforge/transfer/ResourceHandler";
    static final String SNAPSHOT_JOURNAL = "net/neoforged/neoforge/transfer/transaction/SnapshotJournal";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    static final String CAPS_ENERGY = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    static final String ITEM_CAP = "net/neoforged/neoforge/capabilities/ItemCapability";
    static final String ENERGY_HANDLER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    static final String PREDICATE = "java/util/function/Predicate";

    // IE targets
    static final String IE_FLUID_UTIL = "blusunrize/immersiveengineering/api/compat/transfer/FluidUtil";
    static final String IE_EMPTY_ACCESS = "blusunrize/immersiveengineering/api/compat/transfer/OalgoEmptyItemAccess";
    static final String IE_MUTABLE_ACCESS = "blusunrize/immersiveengineering/api/compat/transfer/OalgoMutableItemAccess";
    static final String IE_CLIENT_UTILS = "blusunrize/immersiveengineering/client/ClientUtils";
    static final String IE_COMPRESS_IOUTILS = "org/apache/commons/compress/utils/IOUtils";
    static final String IE_SCHEM_RENDERER = "tech/muddykat/engineered_schematics/helper/SchematicRenderer";
    static final String MUTABLE_BLOCKPOS = "net/minecraft/core/BlockPos$MutableBlockPos";

    // Powah targets
    static final String POWAH_CURIOS = "owmii/powah/compat/curios/CuriosCompat";
    static final String CURIOS_STACKS_H = "top/theillusivec4/curios/api/type/inventory/ICurioStacksHandler";
    static final String CURIOS_DYN_H = "top/theillusivec4/curios/api/type/inventory/IDynamicStackHandler";
    static final String CURIOS_API = "top/theillusivec4/curios/api/CuriosApi";
    static final String CURIOS_INV = "top/theillusivec4/curios/api/type/capability/ICuriosItemHandler";

    // Flux targets
    static final String FLUX_MAIN = "sonar/fluxnetworks/FluxNetworks";
    static final String FLUX_CTRL = "sonar/fluxnetworks/common/device/FluxControllerHandler";
    static final String FLUX_TILE_CTRL = "sonar/fluxnetworks/common/device/TileFluxController";
    static final String FLUX_CURIOS = "sonar/fluxnetworks/common/integration/CuriosIntegration";
    static final String FLUX_WIRELESS = "sonar/fluxnetworks/common/device/OalgoWirelessAccess";
    static final String FLUX_UTILS = "sonar/fluxnetworks/common/util/FluxUtils";
    static final String FLUX_PLAYER_DATA = "sonar/fluxnetworks/common/data/FluxPlayerData";
    static final String FLUX_WTYPE = "sonar/fluxnetworks/api/network/WirelessType";
    static final String FLUX_EUTILS = "sonar/fluxnetworks/common/util/EnergyUtils";
    static final String FLUX_ICONN = "sonar/fluxnetworks/api/energy/IItemEnergyConnector";
    static final String FLUX_FE_CONN = "sonar/fluxnetworks/common/integration/energy/ForgeEnergyConnector";

    static void verify(byte[] bytes, String name) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out, cn.name);
        return out;
    }

    static FrameNode frame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] buildIeMutableAccess() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = IE_MUTABLE_ACCESS;
        cn.superName = SNAPSHOT_JOURNAL;
        cn.interfaces.add(ITEM_ACCESS);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "resource", "L" + ITEM_RESOURCE + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "amount", "I", null, null));

        // private <init>(ItemResource, int)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "(L" + ITEM_RESOURCE + ";I)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SNAPSHOT_JOURNAL, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static ItemAccess forStack(ItemStack)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "forStack",
                    "(L" + ITEM_STACK + ";)L" + ITEM_ACCESS + ";", null, null);
            InsnList il = m.instructions;
            LabelNode nonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, new LabelNode()));
            LabelNode isEmpty = ((JumpInsnNode) il.getLast()).label;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            il.add(isEmpty);
            il.add(frame(new Object[]{ITEM_STACK}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, IE_MUTABLE_ACCESS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_RESOURCE, "EMPTY", "L" + ITEM_RESOURCE + ";"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IE_MUTABLE_ACCESS, "<init>", "(L" + ITEM_RESOURCE + ";I)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(nonEmpty);
            il.add(frame(new Object[]{ITEM_STACK}, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, IE_MUTABLE_ACCESS));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_RESOURCE, "of", "(L" + ITEM_STACK + ";)L" + ITEM_RESOURCE + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IE_MUTABLE_ACCESS, "<init>", "(L" + ITEM_RESOURCE + ";I)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public ItemResource getResource()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "getResource", "()L" + ITEM_RESOURCE + ";", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // public int getAmount()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "getAmount", "()I", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public int insert(ItemResource res, int amt, TransactionContext tx)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "insert",
                    "(L" + ITEM_RESOURCE + ";IL" + TX_CTX + ";)I", null, null);
            InsnList il = m.instructions;
            LabelNode retZero = new LabelNode();
            LabelNode canAccept = new LabelNode();
            LabelNode maxOk = new LabelNode();
            Object[] baseLocals = new Object[]{IE_MUTABLE_ACCESS, ITEM_RESOURCE, Opcodes.INTEGER, TX_CTX};

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFLE, retZero));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, canAccept));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retZero));

            il.add(canAccept);
            il.add(frame(baseLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "getMaxStackSize", "()I", false));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFGT, maxOk));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(maxOk);
            il.add(frame(new Object[]{IE_MUTABLE_ACCESS, ITEM_RESOURCE, Opcodes.INTEGER, TX_CTX, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IE_MUTABLE_ACCESS, "updateSnapshots", "(L" + TX_CTX + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IADD));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(retZero);
            il.add(frame(baseLocals, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // public int extract(ItemResource res, int amt, TransactionContext tx)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "extract",
                    "(L" + ITEM_RESOURCE + ";IL" + TX_CTX + ";)I", null, null);
            InsnList il = m.instructions;
            LabelNode retZero = new LabelNode();
            LabelNode notEmpty = new LabelNode();
            Object[] baseLocals = new Object[]{IE_MUTABLE_ACCESS, ITEM_RESOURCE, Opcodes.INTEGER, TX_CTX};

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retZero));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retZero));

            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IE_MUTABLE_ACCESS, "updateSnapshots", "(L" + TX_CTX + ";)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.ISUB));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new JumpInsnNode(Opcodes.IFNE, notEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_RESOURCE, "EMPTY", "L" + ITEM_RESOURCE + ";"));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(notEmpty);
            il.add(frame(new Object[]{IE_MUTABLE_ACCESS, ITEM_RESOURCE, Opcodes.INTEGER, TX_CTX, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(retZero);
            il.add(frame(baseLocals, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }

        // protected Object createSnapshot()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PROTECTED, "createSnapshot", "()Ljava/lang/Object;", null, null);
            InsnList il = m.instructions;
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // protected void revertToSnapshot(Object)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PROTECTED, "revertToSnapshot", "(Ljava/lang/Object;)V", null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_RESOURCE));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "resource", "L" + ITEM_RESOURCE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, IE_MUTABLE_ACCESS, "amount", "I"));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        return writeClass(cn);
    }

    static byte[] patchIeFluidUtil(byte[] in, boolean[] changed, boolean hasHelper) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        int oldCalls = 0;
        int newCalls = 0;
        Set<String> targetMethods = Set.of(
                "getFluidHandler(L" + ITEM_STACK + ";)Ljava/util/Optional;",
                "tryPickUpFluid(L" + ITEM_STACK + ";Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Lblusunrize/immersiveengineering/api/compat/transfer/FluidActionResult;",
                "tryPlaceFluid(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/InteractionHand;Lnet/minecraft/core/BlockPos;L" + ITEM_STACK + ";Lnet/neoforged/neoforge/fluids/FluidStack;)Lblusunrize/immersiveengineering/api/compat/transfer/FluidActionResult;"
        );
        for (MethodNode mn : cn.methods) {
            if (!targetMethods.contains(mn.name + mn.desc)) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi) {
                    if (mi.name.equals("forStack") && mi.desc.equals("(L" + ITEM_STACK + ";)L" + ITEM_ACCESS + ";")) {
                        if (mi.owner.equals(IE_EMPTY_ACCESS)) {
                            mi.owner = IE_MUTABLE_ACCESS;
                            oldCalls++;
                        } else if (mi.owner.equals(IE_MUTABLE_ACCESS)) {
                            newCalls++;
                        }
                    }
                }
            }
        }
        if (oldCalls == 0 && newCalls == 3 && hasHelper) {
            changed[0] = false;
            return in;
        }
        if (oldCalls != 3 || newCalls != 0) {
            throw new IllegalStateException("IE FluidUtil precondition mismatch: oldCalls=" + oldCalls + " newCalls=" + newCalls + " hasHelper=" + hasHelper);
        }
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchIeClientUtils(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        int oldCalls = 0;
        int newCalls = 0;
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$closeQuietly") && mn.desc.equals("(Ljava/io/Closeable;)V")) {
                hasHelper = true;
            }
            if (!mn.name.equals("readBufferedImage")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                        && mi.name.equals("closeQuietly") && mi.desc.equals("(Ljava/io/Closeable;)V")) {
                    if (mi.owner.equals(IE_COMPRESS_IOUTILS)) {
                        mi.owner = IE_CLIENT_UTILS;
                        mi.name = "oalgo$closeQuietly";
                        oldCalls++;
                    }
                } else if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi
                        && mi.owner.equals(IE_CLIENT_UTILS) && mi.name.equals("oalgo$closeQuietly")
                        && mi.desc.equals("(Ljava/io/Closeable;)V")) {
                    newCalls++;
                }
            }
        }
        if (oldCalls == 0 && newCalls == 2 && hasHelper) {
            changed[0] = false;
            return in;
        }
        if (oldCalls != 2 || newCalls != 0) {
            throw new IllegalStateException("IE ClientUtils precondition mismatch: oldCalls=" + oldCalls + " newCalls=" + newCalls + " hasHelper=" + hasHelper);
        }
        if (!hasHelper) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$closeQuietly", "(Ljava/io/Closeable;)V", null, null);
            InsnList il = m.instructions;
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchBlk = new LabelNode();
            LabelNode done = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, done));
            il.add(tryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/io/Closeable", "close", "()V", true));
            il.add(tryEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, done));
            il.add(catchBlk);
            il.add(frame(new Object[]{"java/io/Closeable"}, new Object[]{"java/io/IOException"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(done);
            il.add(frame(new Object[]{"java/io/Closeable"}, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchBlk, "java/io/IOException"));
            cn.methods.add(m);
        }
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchIeSchematicRenderer(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        int fixed = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.GETSTATIC && n instanceof FieldInsnNode fi
                        && fi.owner.equals(IE_SCHEM_RENDERER) && fi.name.equals("FULL_MAX")
                        && fi.desc.equals("L" + MUTABLE_BLOCKPOS + ";")) {
                    AbstractInsnNode nxt = fi.getNext();
                    while (nxt != null && (nxt instanceof LineNumberNode || nxt instanceof LabelNode)) {
                        nxt = nxt.getNext();
                    }
                    if (nxt != null && nxt.getOpcode() == Opcodes.IF_ACMPEQ && nxt instanceof JumpInsnNode ji) {
                        InsnList repl = new InsnList();
                        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "equals", "(Ljava/lang/Object;)Z", false));
                        repl.add(new JumpInsnNode(Opcodes.IFNE, ji.label));
                        mn.instructions.insertBefore(ji, repl);
                        mn.instructions.remove(ji);
                        fixed++;
                    } else if (nxt != null && nxt.getOpcode() == Opcodes.INVOKEVIRTUAL && nxt instanceof MethodInsnNode mi
                            && mi.name.equals("equals") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                        AbstractInsnNode br = mi.getNext();
                        if (br != null && br.getOpcode() == Opcodes.IFNE) {
                            already++;
                        }
                    }
                }
            }
        }
        if (fixed == 0 && already >= 3) {
            changed[0] = false;
            return in;
        }
        if (fixed != 1) {
            throw new IllegalStateException("IE SchematicRenderer precondition mismatch: fixed=" + fixed + " already=" + already);
        }
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchPowahCurios(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        int replaced = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("lambda$addCurioStacks$0")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.INVOKESTATIC && n instanceof MethodInsnNode mi && mi.owner.equals(ITEM_ACCESS)) {
                    if (mi.name.equals("forStack") && mi.desc.equals("(L" + ITEM_STACK + ";)L" + ITEM_ACCESS + ";")) {
                        AbstractInsnNode prev = mi.getPrevious();
                        while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode)) {
                            prev = prev.getPrevious();
                        }
                        if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4)) {
                            throw new IllegalStateException("Powah CuriosCompat unexpected instruction before ItemAccess.forStack: " + prev);
                        }
                        InsnList repl = new InsnList();
                        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CURIOS_STACKS_H, "getStacks", "()L" + CURIOS_DYN_H + ";", true));
                        repl.add(new VarInsnNode(Opcodes.ILOAD, 3));
                        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forHandlerIndex",
                                "(L" + RESOURCE_HANDLER + ";I)L" + ITEM_ACCESS + ";", true));
                        mn.instructions.insertBefore(vi, repl);
                        mn.instructions.remove(vi);
                        mn.instructions.remove(mi);
                        replaced++;
                        break;
                    } else if (mi.name.equals("forHandlerIndex")) {
                        already++;
                    }
                }
            }
        }
        if (replaced == 0 && already == 1) {
            changed[0] = false;
            return in;
        }
        if (replaced != 1 || already != 0) {
            throw new IllegalStateException("Powah CuriosCompat precondition mismatch: replaced=" + replaced + " already=" + already);
        }
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] buildFluxWirelessAccess() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = FLUX_WIRELESS;
        cn.superName = "java/lang/Object";

        // private <init>()
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }

        // public static long chargeAccess(ItemAccess access, long remaining, boolean simulate)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "chargeAccess",
                    "(L" + ITEM_ACCESS + ";JZ)J", null, null);
            InsnList il = m.instructions;
            LabelNode retRem = new LabelNode();
            LabelNode nonEmpty = new LabelNode();
            LabelNode notFe = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode tryHandler = new LabelNode();
            LabelNode skipCommit = new LabelNode();

            Object[] baseLocals = new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER};
            // locals: 0=access, 1..2=remaining(J), 3=simulate(Z), 4=res, 5=amt, 6=stack, 7=conn, 8=handler, 9=toSend, 10=tx, 11=ins, 12=throwable

            // if (remaining <= 0L) return 0L;
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            LabelNode pos = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFGT, pos));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LRETURN));

            il.add(pos);
            il.add(frame(baseLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_ACCESS, "getResource", "()L" + ITEM_RESOURCE + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_ACCESS, "getAmount", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, retRem));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFGT, nonEmpty));
            il.add(retRem);
            il.add(frame(baseLocals, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));

            il.add(nonEmpty);
            il.add(frame(new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_RESOURCE, "toStack", "(I)L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_EUTILS, "getConnector",
                    "(L" + ITEM_STACK + ";)L" + FLUX_ICONN + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            LabelNode hasConn = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasConn));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));

            il.add(hasConn);
            il.add(frame(new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, ITEM_STACK, FLUX_ICONN}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_FE_CONN, "INSTANCE", "L" + FLUX_FE_CONN + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notFe));

            // ForgeEnergy path via mutable ItemAccess
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, CAPS_ENERGY, "ITEM", "L" + ITEM_CAP + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITEM_ACCESS, "getCapability",
                    "(L" + ITEM_CAP + ";)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, ENERGY_HANDLER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            LabelNode hasHandler = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasHandler));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));

            il.add(hasHandler);
            il.add(frame(new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, ITEM_STACK, FLUX_ICONN, ENERGY_HANDLER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new LdcInsnNode(2147483647L));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(JJ)J", false));
            il.add(new InsnNode(Opcodes.L2I));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX, "openRoot", "()L" + TX + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            Object[] txLocals = new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, ITEM_STACK, FLUX_ICONN, ENERGY_HANDLER, Opcodes.INTEGER, TX};
            il.add(tryStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ENERGY_HANDLER, "insert", "(IL" + TX_CTX + ";)I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, skipCommit));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFLE, skipCommit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
            il.add(skipCommit);
            il.add(frame(new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, ITEM_STACK, FLUX_ICONN, ENERGY_HANDLER, Opcodes.INTEGER, TX, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new InsnNode(Opcodes.I2L));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            il.add(tryEnd);
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));

            il.add(tryHandler);
            il.add(frame(txLocals, new Object[]{"java/lang/Throwable"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new InsnNode(Opcodes.ATHROW));
            m.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, tryHandler, "java/lang/Throwable"));

            // Non-FE connector fallback
            il.add(notFe);
            il.add(frame(new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, ITEM_STACK, FLUX_ICONN}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FLUX_ICONN, "canSendTo", "(L" + ITEM_STACK + ";)Z", true));
            LabelNode retFallback = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFEQ, retFallback));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FLUX_ICONN, "sendTo", "(JL" + ITEM_STACK + ";Z)J", true));
            il.add(new InsnNode(Opcodes.LSUB));
            il.add(new InsnNode(Opcodes.LRETURN));
            il.add(retFallback);
            il.add(frame(new Object[]{ITEM_ACCESS, Opcodes.LONG, Opcodes.INTEGER, ITEM_RESOURCE, Opcodes.INTEGER, ITEM_STACK, FLUX_ICONN}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));
            cn.methods.add(m);
        }

        // public static long chargePlayer(ServerPlayer player, long remaining, boolean simulate, int networkId)
        {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "chargePlayer",
                    "(L" + SERVER_PLAYER + ";JZI)J", null, null);
            InsnList il = m.instructions;
            // locals: 0=player, 1..2=remaining, 3=simulate, 4=networkId, 5=data, 6=mode, 7=inv, 8=selected, 9=i
            Object[] base = new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER};
            LabelNode retRem = new LabelNode();
            LabelNode checkOff = new LabelNode();
            LabelNode checkHot = new LabelNode();
            LabelNode hotLoop = new LabelNode();
            LabelNode hotNext = new LabelNode();
            LabelNode checkArmor = new LabelNode();
            LabelNode armorLoop = new LabelNode();
            LabelNode checkCurios = new LabelNode();
            LabelNode done = new LabelNode();

            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFLE, retRem));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retRem));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isAlive", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, retRem));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_UTILS, "getPlayerData",
                    "(L" + SERVER_PLAYER + ";)L" + FLUX_PLAYER_DATA + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_PLAYER_DATA, "getWirelessNetwork", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retRem));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_PLAYER_DATA, "getWirelessMode", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_WTYPE, "ENABLE_WIRELESS", "L" + FLUX_WTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_WTYPE, "isActivated", "(I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, new LabelNode()));
            LabelNode enabled = ((JumpInsnNode) il.getLast()).label;

            il.add(retRem);
            il.add(frame(base, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));

            Object[] withInv = new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, FLUX_PLAYER_DATA, Opcodes.INTEGER, INVENTORY, Opcodes.INTEGER};
            Object[] withIdx = new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, FLUX_PLAYER_DATA, Opcodes.INTEGER, INVENTORY, Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(enabled);
            il.add(frame(new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER, FLUX_PLAYER_DATA, Opcodes.INTEGER}, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "getInventory", "()L" + INVENTORY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INVENTORY, "getSelectedSlot", "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));

            // MAIN_HAND
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_WTYPE, "MAIN_HAND", "L" + FLUX_WTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_WTYPE, "isActivated", "(I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, checkOff));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forPlayerSlot", "(Lnet/minecraft/world/entity/player/Player;I)L" + ITEM_ACCESS + ";", true));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_WIRELESS, "chargeAccess", "(L" + ITEM_ACCESS + ";JZ)J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGT, checkOff));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LRETURN));

            // OFF_HAND (slot 40)
            il.add(checkOff);
            il.add(frame(withInv, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_WTYPE, "OFF_HAND", "L" + FLUX_WTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_WTYPE, "isActivated", "(I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, checkHot));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 40));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forPlayerSlot", "(Lnet/minecraft/world/entity/player/Player;I)L" + ITEM_ACCESS + ";", true));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_WIRELESS, "chargeAccess", "(L" + ITEM_ACCESS + ";JZ)J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGT, checkHot));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LRETURN));

            // HOT_BAR (0..getSelectionSize()-1, skipping selected)
            il.add(checkHot);
            il.add(frame(withInv, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_WTYPE, "HOT_BAR", "L" + FLUX_WTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_WTYPE, "isActivated", "(I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, checkArmor));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(hotLoop);
            il.add(frame(withIdx, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INVENTORY, "getSelectionSize", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, checkArmor));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, hotNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forPlayerSlot", "(Lnet/minecraft/world/entity/player/Player;I)L" + ITEM_ACCESS + ";", true));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_WIRELESS, "chargeAccess", "(L" + ITEM_ACCESS + ";JZ)J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            il.add(new JumpInsnNode(Opcodes.IFGT, hotNext));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LRETURN));
            il.add(hotNext);
            il.add(frame(withIdx, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, hotLoop));

            // ARMOR (slots 36..39)
            il.add(checkArmor);
            il.add(frame(withInv, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_WTYPE, "ARMOR", "L" + FLUX_WTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_WTYPE, "isActivated", "(I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, checkCurios));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 36));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(armorLoop);
            il.add(frame(withIdx, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 40));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, checkCurios));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forPlayerSlot", "(Lnet/minecraft/world/entity/player/Player;I)L" + ITEM_ACCESS + ";", true));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_WIRELESS, "chargeAccess", "(L" + ITEM_ACCESS + ";JZ)J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LCMP));
            LabelNode armorNext = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFGT, armorNext));
            il.add(new InsnNode(Opcodes.LCONST_0));
            il.add(new InsnNode(Opcodes.LRETURN));
            il.add(armorNext);
            il.add(frame(withIdx, new Object[]{}));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, armorLoop));

            // CURIOS
            il.add(checkCurios);
            il.add(frame(withInv, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUX_WTYPE, "CURIOS", "L" + FLUX_WTYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_WTYPE, "isActivated", "(I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_MAIN, "isCuriosLoaded", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_CURIOS, "chargeAll",
                    "(L" + SERVER_PLAYER + ";JZ)J", false));
            il.add(new VarInsnNode(Opcodes.LSTORE, 1));

            il.add(done);
            il.add(frame(withInv, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.LLOAD, 1));
            il.add(new InsnNode(Opcodes.LRETURN));
            cn.methods.add(m);
        }

        return writeClass(cn);
    }

    static byte[] patchFluxCurios(byte[] in, boolean[] changed) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("chargeAll") && mn.desc.equals("(L" + SERVER_PLAYER + ";JZ)J")) {
                changed[0] = false;
                return in;
            }
        }
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "chargeAll",
                "(L" + SERVER_PLAYER + ";JZ)J", null, null);
        InsnList il = m.instructions;
        // locals: 0=player, 1..2=remaining, 3=simulate, 4=opt, 5=it, 6=sh, 7=stacks, 8=i, 9=n
        Object[] base = new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER};
        LabelNode retRem = new LabelNode();
        LabelNode present = new LabelNode();
        LabelNode outerLoop = new LabelNode();
        LabelNode innerLoop = new LabelNode();
        LabelNode innerNext = new LabelNode();
        LabelNode outerEnd = new LabelNode();

        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, retRem));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CURIOS_API, "getCuriosInventory",
                "(Lnet/minecraft/world/entity/LivingEntity;)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, present));
        il.add(retRem);
        il.add(frame(base, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LRETURN));

        il.add(present);
        il.add(frame(new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, "java/util/Optional"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CURIOS_INV));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CURIOS_INV, "getCurios", "()Ljava/util/Map;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        Object[] outerLocals = new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, "java/util/Optional", "java/util/Iterator"};
        Object[] innerLocals = new Object[]{SERVER_PLAYER, Opcodes.LONG, Opcodes.INTEGER, "java/util/Optional", "java/util/Iterator", CURIOS_STACKS_H, CURIOS_DYN_H, Opcodes.INTEGER, Opcodes.INTEGER};

        il.add(outerLoop);
        il.add(frame(outerLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, outerEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CURIOS_STACKS_H));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CURIOS_STACKS_H, "getStacks", "()L" + CURIOS_DYN_H + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, outerLoop));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CURIOS_DYN_H, "getSlots", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(innerLoop);
        il.add(frame(innerLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, outerLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_ACCESS, "forHandlerIndex",
                "(L" + RESOURCE_HANDLER + ";I)L" + ITEM_ACCESS + ";", true));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_WIRELESS, "chargeAccess",
                "(L" + ITEM_ACCESS + ";JZ)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGT, innerNext));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LRETURN));
        il.add(innerNext);
        il.add(frame(innerLocals, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, innerLoop));

        il.add(outerEnd);
        il.add(frame(outerLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(m);
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchFluxController(byte[] in, boolean[] changed, boolean hasHelper) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("chargeAllItems") && mn.desc.equals("(JZ)J")) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("FluxControllerHandler.chargeAllItems(JZ)J not found");
        }
        boolean alreadyPatched = false;
        boolean hasOldCall = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.owner.equals(FLUX_WIRELESS) && mi.name.equals("chargePlayer")) alreadyPatched = true;
                if (mi.owner.equals(FLUX_CTRL + "$WirelessHandler") && mi.name.equals("chargeItems")) hasOldCall = true;
            }
        }
        if (alreadyPatched && !hasOldCall && hasHelper) {
            changed[0] = false;
            return in;
        }
        if (!hasOldCall || alreadyPatched) {
            throw new IllegalStateException("FluxControllerHandler precondition mismatch: hasOldCall=" + hasOldCall + " alreadyPatched=" + alreadyPatched + " hasHelper=" + hasHelper);
        }

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();
        InsnList il = target.instructions;
        // locals: 0=this, 1..2=energy, 3=simulate, 4..5=remaining, 6=it, 7=player
        LabelNode loop = new LabelNode();
        LabelNode cont = new LabelNode();
        LabelNode done = new LabelNode();
        Object[] loopLocals = new Object[]{FLUX_CTRL, Opcodes.LONG, Opcodes.INTEGER, Opcodes.LONG, "java/util/Iterator"};

        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.LSTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_CTRL, "mPlayers", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "keySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(loop);
        il.add(frame(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, FLUX_CTRL, "mDevice", "L" + FLUX_TILE_CTRL + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUX_TILE_CTRL, "getNetworkID", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUX_WIRELESS, "chargePlayer",
                "(L" + SERVER_PLAYER + ";JZI)J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 4));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGT, cont));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new InsnNode(Opcodes.LRETURN));
        il.add(cont);
        il.add(frame(loopLocals, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));

        il.add(done);
        il.add(frame(loopLocals, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.LLOAD, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 4));
        il.add(new InsnNode(Opcodes.LSUB));
        il.add(new InsnNode(Opcodes.LRETURN));

        changed[0] = true;
        return writeClass(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        boolean[] changed = new boolean[1];
        if (mode.equals("ie")) {
            boolean hasHelper = Files.exists(inDir.resolve("has_helper"));
            boolean[] c1 = new boolean[1];
            boolean[] c2 = new boolean[1];
            boolean[] c3 = new boolean[1];
            byte[] utilOut = patchIeFluidUtil(Files.readAllBytes(inDir.resolve("FluidUtil.class")), c1, hasHelper);
            byte[] cuOut = patchIeClientUtils(Files.readAllBytes(inDir.resolve("ClientUtils.class")), c2);
            byte[] srOut = patchIeSchematicRenderer(Files.readAllBytes(inDir.resolve("SchematicRenderer.class")), c3);
            if (c1[0] || c2[0] || c3[0] || !hasHelper) {
                Files.write(outDir.resolve("FluidUtil.class"), utilOut);
                Files.write(outDir.resolve("OalgoMutableItemAccess.class"), buildIeMutableAccess());
                Files.write(outDir.resolve("ClientUtils.class"), cuOut);
                Files.write(outDir.resolve("SchematicRenderer.class"), srOut);
                System.out.println("PENDING");
            } else {
                System.out.println("UP_TO_DATE");
            }
        } else if (mode.equals("powah")) {
            byte[] out = patchPowahCurios(Files.readAllBytes(inDir.resolve("CuriosCompat.class")), changed);
            if (changed[0]) {
                Files.write(outDir.resolve("CuriosCompat.class"), out);
                System.out.println("PENDING");
            } else {
                System.out.println("UP_TO_DATE");
            }
        } else if (mode.equals("flux")) {
            boolean hasHelper = Files.exists(inDir.resolve("has_helper"));
            boolean[] c1 = new boolean[1];
            boolean[] c2 = new boolean[1];
            byte[] ctrlOut = patchFluxController(Files.readAllBytes(inDir.resolve("FluxControllerHandler.class")), c1, hasHelper);
            byte[] curOut = patchFluxCurios(Files.readAllBytes(inDir.resolve("CuriosIntegration.class")), c2);
            if (c1[0] || c2[0] || !hasHelper) {
                Files.write(outDir.resolve("FluxControllerHandler.class"), ctrlOut);
                Files.write(outDir.resolve("CuriosIntegration.class"), curOut);
                Files.write(outDir.resolve("OalgoWirelessAccess.class"), buildFluxWirelessAccess());
                System.out.println("PENDING");
            } else {
                System.out.println("UP_TO_DATE");
            }
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }
}
"""

IE_FLUID_UTIL_ENTRY = "blusunrize/immersiveengineering/api/compat/transfer/FluidUtil.class"
IE_HELPER_ENTRY = "blusunrize/immersiveengineering/api/compat/transfer/OalgoMutableItemAccess.class"
IE_CLIENT_UTILS_ENTRY = "blusunrize/immersiveengineering/client/ClientUtils.class"
IE_SCHEM_RENDERER_ENTRY = "tech/muddykat/engineered_schematics/helper/SchematicRenderer.class"
POWAH_CURIOS_ENTRY = "owmii/powah/compat/curios/CuriosCompat.class"
FLUX_CTRL_ENTRY = "sonar/fluxnetworks/common/device/FluxControllerHandler.class"
FLUX_CURIOS_ENTRY = "sonar/fluxnetworks/common/integration/CuriosIntegration.class"
FLUX_HELPER_ENTRY = "sonar/fluxnetworks/common/device/OalgoWirelessAccess.class"


def _compile_helper(work: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    src = work / f"{HELPER_CLASS_NAME}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(work), str(src)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java, f"{work}{os.pathsep}{asm_cp}"


def _rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".v25tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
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
                        if out_info.compress_type == zipfile.ZIP_STORED:
                            out_info.file_size = len(data)
                            out_info.compress_size = len(data)
                            out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=out_info.compress_type)
                for name in sorted(additions):
                    if name in seen:
                        continue
                    data = additions[name]
                    out_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    out_info.external_attr = 0o644 << 16
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _check_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        for info in z.infolist():
            n = info.filename
            if (n.startswith("META-INF/jarjar/") or n.startswith("META-INF/jars/")) and n.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"NOT_STORED:{n}")
                import io
                with zipfile.ZipFile(io.BytesIO(z.read(n))) as nz:
                    tz = nz.testzip()
                    if tz is not None:
                        bad.append(f"CORRUPT:{n}:{tz}")
    return bad


def _process_one(mode: str, jar_path: Path, apply: bool, java: str, cp: str, work: Path) -> int:
    in_dir = work / f"{mode}_in"
    out_dir = work / f"{mode}_out"
    shutil.rmtree(in_dir, ignore_errors=True)
    shutil.rmtree(out_dir, ignore_errors=True)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    repl: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if mode == "ie":
            for entry, fname in (
                (IE_FLUID_UTIL_ENTRY, "FluidUtil.class"),
                (IE_CLIENT_UTILS_ENTRY, "ClientUtils.class"),
                (IE_SCHEM_RENDERER_ENTRY, "SchematicRenderer.class"),
            ):
                if entry not in names:
                    raise RuntimeError(f"Missing {entry} in {jar_path}")
                (in_dir / fname).write_bytes(z.read(entry))
            if IE_HELPER_ENTRY in names:
                (in_dir / "has_helper").write_bytes(b"1")
        elif mode == "powah":
            if POWAH_CURIOS_ENTRY not in names:
                raise RuntimeError(f"Missing {POWAH_CURIOS_ENTRY} in {jar_path}")
            (in_dir / "CuriosCompat.class").write_bytes(z.read(POWAH_CURIOS_ENTRY))
        elif mode == "flux":
            if FLUX_CTRL_ENTRY not in names or FLUX_CURIOS_ENTRY not in names:
                raise RuntimeError(f"Missing Flux target classes in {jar_path}")
            (in_dir / "FluxControllerHandler.class").write_bytes(z.read(FLUX_CTRL_ENTRY))
            (in_dir / "CuriosIntegration.class").write_bytes(z.read(FLUX_CURIOS_ENTRY))
            if FLUX_HELPER_ENTRY in names:
                (in_dir / "has_helper").write_bytes(b"1")

    proc = subprocess.run(
        [java, "-cp", cp, HELPER_CLASS_NAME, mode, str(in_dir), str(out_dir)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        print(f"ERROR [{mode}] {jar_path.name}:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
        return 2
    status = proc.stdout.strip().splitlines()[-1]
    if status == "UP_TO_DATE":
        print(f"UP_TO_DATE [{mode}] {jar_path.name}")
        return 0
    if not apply:
        print(f"PENDING [{mode}] {jar_path.name}")
        return 1

    if mode == "ie":
        repl[IE_FLUID_UTIL_ENTRY] = (out_dir / "FluidUtil.class").read_bytes()
        repl[IE_CLIENT_UTILS_ENTRY] = (out_dir / "ClientUtils.class").read_bytes()
        repl[IE_SCHEM_RENDERER_ENTRY] = (out_dir / "SchematicRenderer.class").read_bytes()
        helper_bytes = (out_dir / "OalgoMutableItemAccess.class").read_bytes()
        with zipfile.ZipFile(jar_path, "r") as z:
            if IE_HELPER_ENTRY in z.namelist():
                repl[IE_HELPER_ENTRY] = helper_bytes
            else:
                adds[IE_HELPER_ENTRY] = helper_bytes
    elif mode == "powah":
        repl[POWAH_CURIOS_ENTRY] = (out_dir / "CuriosCompat.class").read_bytes()
    elif mode == "flux":
        repl[FLUX_CTRL_ENTRY] = (out_dir / "FluxControllerHandler.class").read_bytes()
        repl[FLUX_CURIOS_ENTRY] = (out_dir / "CuriosIntegration.class").read_bytes()
        helper_bytes = (out_dir / "OalgoWirelessAccess.class").read_bytes()
        with zipfile.ZipFile(jar_path, "r") as z:
            if FLUX_HELPER_ENTRY in z.namelist():
                repl[FLUX_HELPER_ENTRY] = helper_bytes
            else:
                adds[FLUX_HELPER_ENTRY] = helper_bytes

    _rewrite_jar_with_additions(jar_path, repl, adds)
    bad_jij = _check_jij(jar_path)
    if bad_jij:
        raise RuntimeError(f"Bad JiJ in {jar_path.name}: {bad_jij}")
    print(f"APPLIED [{mode}] {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


def _resolve_targets(args: argparse.Namespace) -> list[tuple[str, Path]]:
    targets: list[tuple[str, Path]] = []
    if args.mods:
        mods_dir = Path(args.mods)
        for mode, fname in (
            ("ie", "ImmersiveEngineering-Suite-26.4.jar"),
            ("powah", "Powah-26.4.0-alpha.jar"),
            ("flux", "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar"),
        ):
            p = mods_dir / fname
            if p.is_file():
                targets.append((mode, p))
    if args.ie:
        targets.append(("ie", Path(args.ie)))
    if args.powah:
        targets.append(("powah", Path(args.powah)))
    if args.flux:
        targets.append(("flux", Path(args.flux)))
    if not targets:
        raise SystemExit("No target JARs specified (pass --ie/--powah/--flux or --mods).")
    return targets


def _run_self_test(targets: list[tuple[str, Path]], java: str, cp: str, work: Path) -> int:
    ok = True
    for mode, src in targets:
        a = work / f"st_{mode}_a.jar"
        b = work / f"st_{mode}_b.jar"
        shutil.copy2(src, a)
        shutil.copy2(src, b)
        rc1 = _process_one(mode, a, True, java, cp, work)
        sha_a1 = sha256_file(a)
        rc_chk = _process_one(mode, a, False, java, cp, work)
        rc2 = _process_one(mode, a, True, java, cp, work)
        sha_a2 = sha256_file(a)
        rc_b = _process_one(mode, b, True, java, cp, work)
        sha_b = sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
        bad_jij = _check_jij(a)
        # Negative test: corrupt jar missing target class
        neg_jar = work / f"st_{mode}_neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n")
        neg_failed = False
        try:
            rc_neg = _process_one(mode, neg_jar, True, java, cp, work)
            neg_failed = rc_neg == 2
        except RuntimeError:
            neg_failed = True
        idem = (rc1 == 0 and rc_chk == 0 and rc2 == 0 and sha_a1 == sha_a2)
        det = (rc_b == 0 and sha_a1 == sha_b)
        print(f"SELF_TEST [{mode}] IDEM={idem} DET={det} NEG={neg_failed} testzip={tz} dups={dups} bad_jij={bad_jij}")
        if not (idem and det and neg_failed and tz is None and dups == 0 and not bad_jij):
            ok = False
    return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mods", help="Directory containing the target JARs")
    ap.add_argument("--ie", help="Path to ImmersiveEngineering-Suite-26.4.jar")
    ap.add_argument("--powah", help="Path to Powah-26.4.0-alpha.jar")
    ap.add_argument("--flux", help="Path to FluxNetworks-26.4-8.1.0-SNAPSHOT.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 1 if pending)")
    ap.add_argument("--apply", action="store_true", help="Apply patches in place")
    ap.add_argument("--self-test", action="store_true", help="Run IDEM/DET/NEG self-tests in temp dir")
    args = ap.parse_args()

    targets = _resolve_targets(args)
    with tempfile.TemporaryDirectory(prefix="v25_mod5_") as td:
        work = Path(td)
        java, cp = _compile_helper(work)
        if args.self_test:
            return _run_self_test(targets, java, cp, work)
        apply = not args.check
        rc_max = 0
        for mode, jar_path in targets:
            rc = _process_one(mode, jar_path, apply, java, cp, work)
            rc_max = max(rc_max, rc)
        return rc_max


if __name__ == "__main__":
    raise SystemExit(main())
