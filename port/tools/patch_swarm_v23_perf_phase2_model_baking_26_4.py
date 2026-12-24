#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Phase 2 cold-boot model-baking sinks (MC 26.4).

Eliminates three Phase 2 ModelEvent.ModifyBakingResult hotspots measured in Cold-Boot JFR (#2924):

1. Tinkers-Suite-26.4.jar :: slimeknights/mantle/client/model/util/ModelHelper.modifyBakingResult
   (183 samples / 5.7% of Phase 2):
   - Extracts the block-state model loop into `oalgo$processBlockModels(Map)` with:
     (a) `IdentityHashMap<BlockStateModel, Object>` result deduplication (skips repeated
         `getClass().getName()`, `collectParts`, and `DYNAMIC_BLOCK_MODELS` lookups across
         shared `BlockStateModel` instances).
     (b) `IdentityHashMap<Class<?>, Boolean>` class-prefix whitelist cache (replaces 500k x 3
         `String.startsWith` calls with ~10 total checks).
     (c) Indexed `ArrayList` loop (zero `ArrayList$Itr` allocations).
   - Preserves `DYNAMIC_ITEM_MODELS` processing untouched.

2. Titanium-Suite-26.4.jar :: com/buuz135/industrial/proxy/client/ClientProxy.modifyBakingResult
   (39 samples):
   - Replaces 500,000-entry `blockStateModels.replaceAll(...)` with direct lookup over ONLY
     `ModuleTransportStorage.CONVEYOR.getBlock().getStateDefinition().getPossibleStates()` and
     `ModuleTransportStorage.TRANSPORTER.getBlock().getStateDefinition().getPossibleStates()`
     (~20 Map lookups instead of 500,000 iterations + 1,000,000 `BlockWithTile.getBlock()` calls).

3. Titanium-Suite-26.4.jar :: com/buuz135/functionalstorage/client/loader/FramedModel.wrapModels
   (26 samples):
   - Replaces 500,000-entry `blockStateModels.replaceAll(...)` (with O(N) `FRAMED_BLOCKS.contains`
     linear scan per BlockState) with direct lookup over ONLY the possible states of each `Block`
     in `FunctionalStorage.FRAMED_BLOCKS` (~100 Map lookups instead of 7,500,000 comparisons).

Usage:
  python patch_swarm_v23_perf_phase2_model_baking_26_4.py --check <jar> [<jar2> ...]
  python patch_swarm_v23_perf_phase2_model_baking_26_4.py --apply <jar> [<jar2> ...]
"""

from __future__ import annotations

import argparse
import io
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

MANTLE_CLASS = "slimeknights/mantle/client/model/util/ModelHelper.class"
IF_CLASS = "com/buuz135/industrial/proxy/client/ClientProxy.class"
FS_CLASS = "com/buuz135/functionalstorage/client/loader/FramedModel.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchPhase2ModelBaking {
    private static final String MANTLE_OWNER = "slimeknights/mantle/client/model/util/ModelHelper";
    private static final String MANTLE_HELPER = "oalgo$processBlockModels";
    private static final String IF_OWNER = "com/buuz135/industrial/proxy/client/ClientProxy";
    private static final String FS_OWNER = "com/buuz135/functionalstorage/client/loader/FramedModel";

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) return true;
        }
        return false;
    }

    private static boolean hasInsnMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasChopFrame(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FrameNode fn && fn.type == Opcodes.F_CHOP) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // 1. Mantle ModelHelper.modifyBakingResult
    // =========================================================================
    private static byte[] patchMantle(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!MANTLE_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected Mantle class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("modifyBakingResult".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing ModelHelper.modifyBakingResult");
        }
        boolean helperPresent = hasMethod(cn, MANTLE_HELPER);
        boolean cleanFrames = !hasChopFrame(target);
        if (helperPresent && cleanFrames) {
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }

        // Cleanly rewrite modifyBakingResult with exact explicit F_FULL/F_SAME StackMapTable frames:
        //   ModelBakery.BakingResult result = event.getBakingResult();
        //   oalgo$processBlockModels(result.blockStateModels());
        //   if (!DYNAMIC_ITEM_MODELS.isEmpty()) {
        //       for (Map.Entry<?, ItemModel> entry : result.itemStackModels().entrySet()) {
        //           ItemModel orig = entry.getValue();
        //           ItemModel wrapped = wrapItemModel(orig);
        //           if (wrapped != orig) entry.setValue(wrapped);
        //       }
        //   }
        InsnList il = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "getBakingResult",
            "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/ModelBakery$BakingResult",
            "blockStateModels",
            "()Ljava/util/Map;",
            false
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            MANTLE_OWNER,
            MANTLE_HELPER,
            "(Ljava/util/Map;)V",
            false
        ));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MANTLE_OWNER, "DYNAMIC_ITEM_MODELS", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/ModelBakery$BakingResult",
            "itemStackModels",
            "()Ljava/util/Map;",
            false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        Object[] loopLocals = new Object[] {
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "net/minecraft/client/resources/model/ModelBakery$BakingResult",
            "java/util/Iterator"
        };
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/item/ItemModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            MANTLE_OWNER,
            "wrapItemModel",
            "(Lnet/minecraft/client/renderer/item/ItemModel;)Lnet/minecraft/client/renderer/item/ItemModel;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "setValue", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] {
                "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
                "net/minecraft/client/resources/model/ModelBakery$BakingResult"
            },
            0,
            new Object[0]
        ));
        il.add(new InsnNode(Opcodes.RETURN));

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) {
            target.localVariables.clear();
        }
        target.instructions.add(il);

        if (!helperPresent) {
            cn.methods.add(buildMantleHelper());
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode buildMantleHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MANTLE_HELPER,
            "(Ljava/util/Map;)V",
            null,
            null
        );
        InsnList il = mn.instructions;

        // Locals:
        //  0: Map models
        //  1: Map dynMap (DYNAMIC_BLOCK_MODELS)
        //  2: IdentityHashMap seen (BlockStateModel -> Object)
        //  3: IdentityHashMap allowedClasses (Class -> Boolean)
        //  4: Object UNCHANGED
        //  5: RandomSource random
        //  6: ArrayList parts
        //  7: Iterator entryIt
        //  8: Map.Entry entry
        //  9: BlockStateModel model
        // 10: Object cached
        // 11: Class cls / int n / Object[] out
        // 12: Boolean ok / int i
        // 13: BlockStateModelPart part / boolean hasDyn
        // 14: SimpleModelWrapper smw / DynamicBlockPartFactory factory

        LabelNode lNotEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lNotCached = new LabelNode();
        LabelNode lClassOkReady = new LabelNode();
        LabelNode lClassAllowed = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterTry = new LabelNode();
        LabelNode lScanLoop = new LabelNode();
        LabelNode lScanNext = new LabelNode();
        LabelNode lScanDone = new LabelNode();
        LabelNode lWrapLoop = new LabelNode();
        LabelNode lWrapDefault = new LabelNode();
        LabelNode lWrapNext = new LabelNode();
        LabelNode lWrapDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        Object[] baseLocals = new Object[] {
            "java/util/Map",
            "java/util/Map",
            "java/util/IdentityHashMap",
            "java/util/IdentityHashMap",
            "java/lang/Object",
            "net/minecraft/util/RandomSource",
            "java/util/ArrayList",
            "java/util/Iterator"
        };
        Object[] entryLocals = new Object[] {
            "java/util/Map",
            "java/util/Map",
            "java/util/IdentityHashMap",
            "java/util/IdentityHashMap",
            "java/lang/Object",
            "net/minecraft/util/RandomSource",
            "java/util/ArrayList",
            "java/util/Iterator",
            "java/util/Map$Entry",
            "net/minecraft/client/renderer/block/dispatch/BlockStateModel"
        };

        // if (DYNAMIC_BLOCK_MODELS.isEmpty() || models.isEmpty()) return;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MANTLE_OWNER, "DYNAMIC_BLOCK_MODELS", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lClassAllowed)); // reuse temp? No, use dedicated label!

        // Let's use clean dedicated label lInit
        LabelNode lInit = new LabelNode();
        // Replace that jump cleanly:
        il.clear();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MANTLE_OWNER, "DYNAMIC_BLOCK_MODELS", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInit));
        il.add(lNotEmpty);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { "java/util/Map" }, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lInit);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // 2: seen = new IdentityHashMap(Math.min(models.size(), 65536))
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new LdcInsnNode(65536));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // 3: allowedClasses = new IdentityHashMap(32)
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // 4: UNCHANGED = new Object()
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // 5: random = RandomSource.create(42L)
        il.add(new LdcInsnNode(Long.valueOf(42L)));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "net/minecraft/util/RandomSource",
            "create",
            "(J)Lnet/minecraft/util/RandomSource;",
            true
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // 6: parts = new ArrayList(8)
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // 7: it = models.entrySet().iterator()
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        // 8: entry = (Map.Entry) it.next()
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // 9: model = (BlockStateModel) entry.getValue()
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        // 10: cached = seen.get(model)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNotCached));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "setValue", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // Check allowedClasses cache
        il.add(lNotCached);
        il.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lClassOkReady));

        // Compute prefix match once per Class<?>
        LabelNode lClassFalse = new LabelNode();
        LabelNode lClassStore = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new LdcInsnNode("net.minecraft."));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClassAllowed));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new LdcInsnNode("net.neoforged.neoforge.client.model."));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClassAllowed));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new LdcInsnNode("slimeknights."));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lClassFalse));

        Object[] clsLocals = new Object[] {
            "java/util/Map", "java/util/Map", "java/util/IdentityHashMap", "java/util/IdentityHashMap",
            "java/lang/Object", "net/minecraft/util/RandomSource", "java/util/ArrayList", "java/util/Iterator",
            "java/util/Map$Entry", "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            Opcodes.TOP, "java/lang/Class", "java/lang/Boolean"
        };
        il.add(lClassAllowed);
        il.add(new FrameNode(Opcodes.F_FULL, clsLocals.length, clsLocals, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new JumpInsnNode(Opcodes.GOTO, lClassStore));

        il.add(lClassFalse);
        il.add(new FrameNode(Opcodes.F_FULL, clsLocals.length, clsLocals, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(lClassStore);
        il.add(new FrameNode(Opcodes.F_FULL, clsLocals.length, clsLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lClassOkReady);
        il.add(new FrameNode(Opcodes.F_FULL, clsLocals.length, clsLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTryStart));
        // Disallowed class -> cache UNCHANGED
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // try { parts.clear(); model.collectParts(random, parts); } catch (Throwable t) { seen.put(model, UNCHANGED); continue; }
        il.add(lTryStart);
        il.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            "collectParts",
            "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V",
            true
        ));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterTry));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // Indexed scan over parts: 11 = n, 12 = i, 13 = hasDyn (int 0/1)
        il.add(lAfterTry);
        il.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        Object[] scanLocals = new Object[] {
            "java/util/Map", "java/util/Map", "java/util/IdentityHashMap", "java/util/IdentityHashMap",
            "java/lang/Object", "net/minecraft/util/RandomSource", "java/util/ArrayList", "java/util/Iterator",
            "java/util/Map$Entry", "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lScanLoop);
        il.add(new FrameNode(Opcodes.F_FULL, scanLocals.length, scanLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lScanDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lScanNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/SimpleModelWrapper",
            "quads",
            "()Lnet/minecraft/client/resources/model/geometry/QuadCollection;",
            false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lScanNext));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new JumpInsnNode(Opcodes.GOTO, lScanDone));

        il.add(lScanNext);
        il.add(new FrameNode(Opcodes.F_FULL, scanLocals.length, scanLocals, 0, new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lScanLoop));

        il.add(lScanDone);
        il.add(new FrameNode(Opcodes.F_FULL, scanLocals.length, scanLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        LabelNode lBuildWrap = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lBuildWrap));
        // Unchanged -> seen.put(model, UNCHANGED); continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // Build replacement: 11 = n, 12 = i, 13 = Object[] out
        il.add(lBuildWrap);
        il.add(new FrameNode(Opcodes.F_FULL, scanLocals.length, scanLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        Object[] wrapLocals = new Object[] {
            "java/util/Map", "java/util/Map", "java/util/IdentityHashMap", "java/util/IdentityHashMap",
            "java/lang/Object", "net/minecraft/util/RandomSource", "java/util/ArrayList", "java/util/Iterator",
            "java/util/Map$Entry", "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/Object;"
        };
        il.add(lWrapLoop);
        il.add(new FrameNode(Opcodes.F_FULL, wrapLocals.length, wrapLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lWrapDone));

        // 14 = part
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lWrapDefault));

        // 15 = factory
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/SimpleModelWrapper",
            "quads",
            "()Lnet/minecraft/client/resources/model/geometry/QuadCollection;",
            false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "slimeknights/mantle/client/model/util/ModelHelper$DynamicBlockPartFactory"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lWrapDefault));

        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/SimpleModelWrapper"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "slimeknights/mantle/client/model/util/ModelHelper$DynamicBlockPartFactory",
            "create",
            "(Lnet/minecraft/client/resources/model/SimpleModelWrapper;)Lslimeknights/mantle/client/model/util/ModelHelper$DynamicBlockPart;",
            true
        ));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new JumpInsnNode(Opcodes.GOTO, lWrapNext));

        Object[] wrapDefLocals = new Object[] {
            "java/util/Map", "java/util/Map", "java/util/IdentityHashMap", "java/util/IdentityHashMap",
            "java/lang/Object", "net/minecraft/util/RandomSource", "java/util/ArrayList", "java/util/Iterator",
            "java/util/Map$Entry", "net/minecraft/client/renderer/block/dispatch/BlockStateModel",
            Opcodes.TOP, Opcodes.INTEGER, Opcodes.INTEGER, "[Ljava/lang/Object;", "java/lang/Object"
        };
        il.add(lWrapDefault);
        il.add(new FrameNode(Opcodes.F_FULL, wrapDefLocals.length, wrapDefLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new InsnNode(Opcodes.AASTORE));

        il.add(lWrapNext);
        il.add(new FrameNode(Opcodes.F_FULL, wrapLocals.length, wrapLocals, 0, new Object[0]));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lWrapLoop));

        il.add(lWrapDone);
        il.add(new FrameNode(Opcodes.F_FULL, wrapLocals.length, wrapLocals, 0, new Object[0]));
        // wrapped = new CompositeDynamicBlockStateModel(model, out)
        il.add(new TypeInsnNode(Opcodes.NEW, "slimeknights/mantle/client/model/util/ModelHelper$CompositeDynamicBlockStateModel"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            "slimeknights/mantle/client/model/util/ModelHelper$CompositeDynamicBlockStateModel",
            "<init>",
            "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;[Ljava/lang/Object;)V",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "setValue", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // =========================================================================
    // 2. IndustrialForegoing ClientProxy.modifyBakingResult
    // =========================================================================
    private static byte[] patchIndustrialForegoing(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!IF_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected IF class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("modifyBakingResult".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing ClientProxy.modifyBakingResult");
        }
        if (hasInsnMethodCall(target, "net/minecraft/world/level/block/Block", "getStateDefinition")) {
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }

        InsnList il = new InsnList();
        // 0: event, 1: Map models, 2: Block b, 3: List states, 4: int n, 5: int i, 6: BlockState s, 7: BlockStateModel m
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "getBakingResult",
            "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;",
            false
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/ModelBakery$BakingResult",
            "blockStateModels",
            "()Ljava/util/Map;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        emitWrapBlockStates(
            il,
            "CONVEYOR",
            "com/buuz135/industrial/proxy/client/model/ConveyorBlockModel"
        );
        emitWrapBlockStates(
            il,
            "TRANSPORTER",
            "com/buuz135/industrial/proxy/client/model/TransporterBlockModel"
        );
        il.add(new InsnNode(Opcodes.RETURN));

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();
        target.instructions.add(il);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void emitWrapBlockStates(InsnList il, String fieldName, String wrapperClass) {
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        Object[] doneLocals = new Object[] {
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map"
        };
        Object[] loopLocals = new Object[] {
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map",
            "net/minecraft/world/level/block/Block",
            "java/util/List",
            Opcodes.INTEGER,
            Opcodes.INTEGER
        };

        il.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "com/buuz135/industrial/module/ModuleTransportStorage",
            fieldName,
            "Lcom/hrznstudio/titanium/module/BlockWithTile;"
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "com/hrznstudio/titanium/module/BlockWithTile",
            "getBlock",
            "()Lnet/minecraft/world/level/block/Block;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/Block",
            "getStateDefinition",
            "()Lnet/minecraft/world/level/block/state/StateDefinition;",
            false
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/StateDefinition",
            "getPossibleStates",
            "()Lcom/google/common/collect/ImmutableList;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, wrapperClass));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            wrapperClass,
            "<init>",
            "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;)V",
            false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, doneLocals.length, doneLocals, 0, new Object[0]));
    }

    // =========================================================================
    // 3. FunctionalStorage FramedModel.wrapModels
    // =========================================================================
    private static byte[] patchFunctionalStorage(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!FS_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected FS class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("wrapModels".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing FramedModel.wrapModels");
        }
        if (hasInsnMethodCall(target, "net/minecraft/world/level/block/Block", "getStateDefinition")) {
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }

        InsnList il = new InsnList();
        LabelNode lBlockLoop = new LabelNode();
        LabelNode lBlockNext = new LabelNode();
        LabelNode lBlockDone = new LabelNode();
        LabelNode lStateLoop = new LabelNode();
        LabelNode lStateNext = new LabelNode();

        // Locals:
        // 0: event, 1: Map models, 2: List framed, 3: int bn, 4: int bi
        // 5: Block b, 6: List states, 7: int sn, 8: int si, 9: BlockState s, 10: BlockStateModel m
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "getBakingResult",
            "()Lnet/minecraft/client/resources/model/ModelBakery$BakingResult;",
            false
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/resources/model/ModelBakery$BakingResult",
            "blockStateModels",
            "()Ljava/util/Map;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "com/buuz135/functionalstorage/FunctionalStorage",
            "FRAMED_BLOCKS",
            "Ljava/util/List;"
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        Object[] blockLocals = new Object[] {
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map",
            "java/util/List",
            Opcodes.INTEGER,
            Opcodes.INTEGER
        };
        Object[] stateLocals = new Object[] {
            "net/neoforged/neoforge/client/event/ModelEvent$ModifyBakingResult",
            "java/util/Map",
            "java/util/List",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "net/minecraft/world/level/block/Block",
            "java/util/List",
            Opcodes.INTEGER,
            Opcodes.INTEGER
        };

        il.add(lBlockLoop);
        il.add(new FrameNode(Opcodes.F_FULL, blockLocals.length, blockLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBlockDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBlockNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/Block",
            "getStateDefinition",
            "()Lnet/minecraft/world/level/block/state/StateDefinition;",
            false
        ));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/StateDefinition",
            "getPossibleStates",
            "()Lcom/google/common/collect/ImmutableList;",
            false
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        il.add(lStateLoop);
        il.add(new FrameNode(Opcodes.F_FULL, stateLocals.length, stateLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBlockNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/block/dispatch/BlockStateModel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lStateNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FS_OWNER));
        il.add(new JumpInsnNode(Opcodes.IFNE, lStateNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new TypeInsnNode(Opcodes.NEW, FS_OWNER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            FS_OWNER,
            "<init>",
            "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;)V",
            false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lStateNext);
        il.add(new FrameNode(Opcodes.F_FULL, stateLocals.length, stateLocals, 0, new Object[0]));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStateLoop));

        il.add(lBlockNext);
        il.add(new FrameNode(Opcodes.F_FULL, blockLocals.length, blockLocals, 0, new Object[0]));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBlockLoop));

        il.add(lBlockDone);
        il.add(new FrameNode(Opcodes.F_FULL, blockLocals.length, blockLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) target.localVariables.clear();
        target.instructions.add(il);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        boolean checkOnly = "--check".equals(mode);
        if ("tinkers".equals(kind)) {
            byte[] res = patchMantle(Files.readAllBytes(Paths.get(args[2])), checkOnly);
            if (checkOnly) {
                System.out.println(res == null ? "PATCHED:tinkers" : "UNPATCHED:tinkers");
                System.exit(res == null ? 0 : 1);
            } else {
                if (res != null) {
                    Files.write(Paths.get(args[3]), res);
                    System.out.println("APPLIED:tinkers");
                } else {
                    System.out.println("ALREADY_PATCHED:tinkers");
                }
                System.exit(0);
            }
        } else if ("titanium".equals(kind)) {
            byte[] ifRes = patchIndustrialForegoing(Files.readAllBytes(Paths.get(args[2])), checkOnly);
            byte[] fsRes = patchFunctionalStorage(Files.readAllBytes(Paths.get(args[3])), checkOnly);
            if (checkOnly) {
                if (ifRes == null && fsRes == null) {
                    System.out.println("PATCHED:titanium");
                    System.exit(0);
                } else {
                    System.out.println("UNPATCHED:titanium if=" + (ifRes == null) + " fs=" + (fsRes == null));
                    System.exit(1);
                }
            } else {
                if (ifRes != null) Files.write(Paths.get(args[4]), ifRes);
                if (fsRes != null) Files.write(Paths.get(args[5]), fsRes);
                System.out.println("APPLIED:titanium if=" + (ifRes != null) + " fs=" + (fsRes != null));
                System.exit(0);
            }
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    candidates = [pathlib.Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{name}{ext}"]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.insert(0, pathlib.Path(java_home) / "bin" / f"{name}{ext}")
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate JDK tool: {name}")


def find_asm_jars() -> list[str]:
    roots = [
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path(r"C:\oalgocraft\_build\asm"),
    ]
    needed = {}
    for root in roots:
        if not root.exists():
            continue
        for artifact in ("asm", "asm-tree"):
            adir = root / artifact
            if not adir.exists():
                continue
            jars = sorted(
                (p for p in adir.rglob(f"{artifact}-9.*.jar") if not p.name.endswith(("-sources.jar", "-javadoc.jar"))),
                key=lambda p: p.name,
                reverse=True,
            )
            if jars and artifact not in needed:
                needed[artifact] = str(jars[0])
    if len(needed) < 2:
        raise RuntimeError(f"Could not find OW2 ASM 9.x asm + asm-tree jars (found: {needed})")
    return [needed["asm"], needed["asm-tree"]]


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    src_bytes = jar_path.read_bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(src_bytes), "r") as zin:
        with zipfile.ZipFile(buf, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename, zin.read(info.filename))
                new_info = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                if info.compress_type == zipfile.ZIP_STORED or info.filename.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    tmp_jar.write_bytes(buf.getvalue())
    os.replace(tmp_jar, jar_path)


def process_jar(jar_path: pathlib.Path, apply_mode: bool, helper_dir: pathlib.Path, java: str, asm_jars: list[str]) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    cp_sep = ";" if os.name == "nt" else ":"
    run_cp = cp_sep.join([str(helper_dir)] + asm_jars)
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            if MANTLE_CLASS in names:
                kind = "tinkers"
                raw_map = {MANTLE_CLASS: z.read(MANTLE_CLASS)}
            elif IF_CLASS in names and FS_CLASS in names:
                kind = "titanium"
                raw_map = {IF_CLASS: z.read(IF_CLASS), FS_CLASS: z.read(FS_CLASS)}
            else:
                print(f"ERROR: Target classes not found in {jar_path}", file=sys.stderr)
                return 2
    except zipfile.BadZipFile as exc:
        print(f"ERROR: Bad zip {jar_path}: {exc}", file=sys.stderr)
        return 2

    if kind == "tinkers":
        in_c = helper_dir / "mantle_in.class"
        out_c = helper_dir / "mantle_out.class"
        if out_c.exists():
            out_c.unlink()
        in_c.write_bytes(raw_map[MANTLE_CLASS])
        cmd = [java, "-cp", run_cp, "PatchPhase2ModelBaking", "tinkers", "--apply" if apply_mode else "--check", str(in_c)]
        if apply_mode:
            cmd.append(str(out_c))
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout.strip():
            print(res.stdout.strip())
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)
        if not apply_mode:
            return res.returncode
        if res.returncode != 0:
            return 2
        if out_c.is_file():
            rewrite_jar_deterministic(jar_path, {MANTLE_CLASS: out_c.read_bytes()})
        return 0
    else:
        if_in = helper_dir / "if_in.class"
        fs_in = helper_dir / "fs_in.class"
        if_out = helper_dir / "if_out.class"
        fs_out = helper_dir / "fs_out.class"
        for p in (if_out, fs_out):
            if p.exists():
                p.unlink()
        if_in.write_bytes(raw_map[IF_CLASS])
        fs_in.write_bytes(raw_map[FS_CLASS])
        cmd = [java, "-cp", run_cp, "PatchPhase2ModelBaking", "titanium", "--apply" if apply_mode else "--check", str(if_in), str(fs_in)]
        if apply_mode:
            cmd.extend([str(if_out), str(fs_out)])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout.strip():
            print(res.stdout.strip())
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)
        if not apply_mode:
            return res.returncode
        if res.returncode != 0:
            return 2
        repl: dict[str, bytes] = {}
        if if_out.is_file():
            repl[IF_CLASS] = if_out.read_bytes()
        if fs_out.is_file():
            repl[FS_CLASS] = fs_out.read_bytes()
        if repl:
            rewrite_jar_deterministic(jar_path, repl)
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Optimize Mantle, IndustrialForegoing, and FunctionalStorage Phase 2 model baking.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("jars", nargs="+", type=pathlib.Path, help="Path(s) to Tinkers-Suite-26.4.jar and/or Titanium-Suite-26.4.jar")
    args = parser.parse_args()

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    asm_jars = find_asm_jars()
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="p2_models_") as td:
        tmp = pathlib.Path(td)
        src = tmp / "PatchPhase2ModelBaking.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", cp_sep.join(asm_jars), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            print(comp.stdout, comp.stderr, file=sys.stderr)
            return 2

        overall = 0
        for jar in args.jars:
            rc = process_jar(jar, args.apply, tmp, java, asm_jars)
            if rc == 2:
                return 2
            if rc != 0:
                overall = rc
        return overall


if __name__ == "__main__":
    raise SystemExit(main())
