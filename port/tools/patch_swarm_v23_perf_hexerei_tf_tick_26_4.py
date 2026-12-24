#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Hexerei & Twilight Forest client-tick hotspots (MC 26.4).

Eliminates two Render-thread client-tick hotspots measured in 60s active JFR (#2850):

1. hexerei-26.4.jar :: net/joefoxe/hexerei/data/books/PageDrawingEvents.clientTickEvent (23 samples / 0.7%)
   - After the BookReloadListener.askForUpdate server sync check, adds an early exit
     `if (!oalgo$hasActiveBook()) return;` when the player is neither viewing
     BookOfShadowsScreen nor holding a HexereiBookItem in main/off hand.
   - Eliminates per-tick nested iteration over all Book locations / chapters / pages /
     BookEntities when no Book of Shadows is active.

2. TwilightForest-Suite-26.4.jar :: twilightforest/client/event/CloudEvents.tickWeatherEffects (10 samples)
   - Right after clearing RENDER_HELPER and computing the scan bounds on `gameTime % 10 == 0`,
     adds a fast chunk-section palette pre-check `oalgo$hasNearbyCloudBlock(...)` using
     `LevelChunkSection.hasOnlyAir()` + `LevelChunkSection.maybeHas(s -> s.getBlock() instanceof CloudBlock)`.
   - In Overworld/Nether/End (and any TF chunks without CloudBlocks), skips the ~23,000-block
     triple-nested `level.getBlockState()` scan (~46,000 calls every 0.5s) in ~20 O(1) palette checks
     while preserving 100% vanilla behavior whenever any CloudBlock is present in any dimension.

Usage:
  python patch_swarm_v23_perf_hexerei_tf_tick_26_4.py --check <jar> [<jar2> ...]
  python patch_swarm_v23_perf_hexerei_tf_tick_26_4.py --apply <jar> [<jar2> ...]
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

HEXEREI_CLASS = "net/joefoxe/hexerei/data/books/PageDrawingEvents.class"
TF_CLASS = "twilightforest/client/event/CloudEvents.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchHexereiTfTick {
    private static final String HEX_OWNER = "net/joefoxe/hexerei/data/books/PageDrawingEvents";
    private static final String HEX_HELPER = "oalgo$hasActiveBook";

    private static final String TF_OWNER = "twilightforest/client/event/CloudEvents";
    private static final String TF_HELPER = "oalgo$hasNearbyCloudBlock";
    private static final String TF_PRED_METHOD = "oalgo$isCloudBlock";
    private static final String TF_PRED_FIELD = "OALGO$CLOUD_PRED";

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) return true;
        }
        return false;
    }

    private static byte[] patchHexerei(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!HEX_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected Hexerei class: " + cn.name);
        }
        if (hasMethod(cn, HEX_HELPER)) {
            return null;
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("clientTickEvent".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Pre;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing PageDrawingEvents.clientTickEvent");
        }
        if (checkOnly) {
            return new byte[0];
        }

        // Find `iconst_0; istore_1; invokestatic BookManager.getBookLocations`
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/joefoxe/hexerei/data/books/BookManager".equals(mi.owner)
                    && "getBookLocations".equals(mi.name)) {
                // Walk back past istore_1 and iconst_0
                AbstractInsnNode prev1 = mi.getPrevious();
                while (prev1 != null && (prev1 instanceof LineNumberNode || prev1 instanceof LabelNode)) {
                    prev1 = prev1.getPrevious();
                }
                if (prev1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 1) {
                    AbstractInsnNode prev2 = prev1.getPrevious();
                    while (prev2 != null && (prev2 instanceof LineNumberNode || prev2 instanceof LabelNode)) {
                        prev2 = prev2.getPrevious();
                    }
                    if (prev2 != null && prev2.getOpcode() == Opcodes.ICONST_0) {
                        anchor = prev2;
                        break;
                    }
                }
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Could not locate BookManager.getBookLocations anchor in clientTickEvent");
        }

        // Insert right before `iconst_0` (after bci 49's F_SAME frame):
        //   if (!oalgo$hasActiveBook()) return;
        LabelNode lContinue = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HEX_OWNER, HEX_HELPER, "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lContinue);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        target.instructions.insertBefore(anchor, guard);

        // Add private static boolean oalgo$hasActiveBook()
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HEX_HELPER,
            "()Z",
            null,
            null
        );
        InsnList hi = helper.instructions;
        LabelNode lCheckGui = new LabelNode();
        LabelNode lCheckPlayer = new LabelNode();
        LabelNode lCheckHands = new LabelNode();
        LabelNode lCheckOffhand = new LabelNode();

        // Minecraft mc = Minecraft.getInstance();
        hi.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "net/minecraft/client/Minecraft",
            "getInstance",
            "()Lnet/minecraft/client/Minecraft;",
            false
        ));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckGui));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(lCheckGui);
        hi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { "net/minecraft/client/Minecraft" }, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            "net/minecraft/client/Minecraft",
            "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"
        ));
        LabelNode lHasLevel = new LabelNode();
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasLevel));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(lHasLevel);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            "net/minecraft/client/Minecraft",
            "gui",
            "Lnet/minecraft/client/gui/Gui;"
        ));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lCheckPlayer));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            "net/minecraft/client/Minecraft",
            "gui",
            "Lnet/minecraft/client/gui/Gui;"
        ));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/gui/Gui",
            "screen",
            "()Lnet/minecraft/client/gui/screens/Screen;",
            false
        ));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/joefoxe/hexerei/screen/BookOfShadowsScreen"));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lCheckPlayer));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(lCheckPlayer);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            "net/minecraft/client/Minecraft",
            "player",
            "Lnet/minecraft/client/player/LocalPlayer;"
        ));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckHands));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(lCheckHands);
        hi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { "net/minecraft/client/player/LocalPlayer" }, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/player/LocalPlayer",
            "getMainHandItem",
            "()Lnet/minecraft/world/item/ItemStack;",
            false
        ));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/ItemStack",
            "getItem",
            "()Lnet/minecraft/world/item/Item;",
            false
        ));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/joefoxe/hexerei/data/books/HexereiBookItem"));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lCheckOffhand));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(lCheckOffhand);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/player/LocalPlayer",
            "getOffhandItem",
            "()Lnet/minecraft/world/item/ItemStack;",
            false
        ));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/ItemStack",
            "getItem",
            "()Lnet/minecraft/world/item/Item;",
            false
        ));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/joefoxe/hexerei/data/books/HexereiBookItem"));
        hi.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(helper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchTwilightForest(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!TF_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected TF class: " + cn.name);
        }
        if (hasMethod(cn, TF_HELPER)) {
            return null;
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("tickWeatherEffects".equals(mn.name)
                    && "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Post;)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing CloudEvents.tickWeatherEffects");
        }
        if (checkOnly) {
            return new byte[0];
        }

        // Locate `invokestatic TFConfig.getClientCloudBlockPrecipitationDistance()I` followed by `istore 14`
        AbstractInsnNode istore14 = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "twilightforest/config/TFConfig".equals(mi.owner)
                    && "getClientCloudBlockPrecipitationDistance".equals(mi.name)) {
                AbstractInsnNode nxt = mi.getNext();
                while (nxt != null && (nxt instanceof LineNumberNode || nxt instanceof LabelNode)) {
                    nxt = nxt.getNext();
                }
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 14) {
                    istore14 = vi;
                    break;
                }
            }
        }
        if (istore14 == null) {
            throw new IllegalStateException("Could not locate precipDist istore 14 anchor in tickWeatherEffects");
        }

        // Insert right after istore 14:
        //   if (!oalgo$hasNearbyCloudBlock(mc.level, camX, camY, camZ, radius, precipDist)) return;
        LabelNode lContinue = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            "net/minecraft/client/Minecraft",
            "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"
        ));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 10));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 11));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 12));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 13));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 14));
        guard.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            TF_OWNER,
            TF_HELPER,
            "(Lnet/minecraft/client/multiplayer/ClientLevel;IIIII)Z",
            false
        ));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lContinue);
        guard.add(new FrameNode(
            Opcodes.F_FULL,
            12,
            new Object[] {
                TF_OWNER,
                "net/neoforged/neoforge/client/event/ClientTickEvent$Post",
                "net/minecraft/client/Minecraft",
                "net/minecraft/world/phys/Vec3",
                Opcodes.DOUBLE,
                Opcodes.DOUBLE,
                Opcodes.DOUBLE,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                Opcodes.INTEGER
            },
            0,
            new Object[0]
        ));
        target.instructions.insert(istore14, guard);

        // Add private static Predicate OALGO$CLOUD_PRED
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            TF_PRED_FIELD,
            "Ljava/util/function/Predicate;",
            null,
            null
        ));

        // Add private static boolean oalgo$isCloudBlock(BlockState state)
        MethodNode predMethod = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            TF_PRED_METHOD,
            "(Lnet/minecraft/world/level/block/state/BlockState;)Z",
            null,
            null
        );
        predMethod.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        predMethod.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/block/state/BlockState",
            "getBlock",
            "()Lnet/minecraft/world/level/block/Block;",
            false
        ));
        predMethod.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "twilightforest/block/CloudBlock"));
        predMethod.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(predMethod);

        // Add private static boolean oalgo$hasNearbyCloudBlock(ClientLevel, int, int, int, int, int)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            TF_HELPER,
            "(Lnet/minecraft/client/multiplayer/ClientLevel;IIIII)Z",
            null,
            null
        );
        InsnList hi = helper.instructions;

        LabelNode lPredReady = new LabelNode();
        LabelNode lCxLoop = new LabelNode();
        LabelNode lCxEnd = new LabelNode();
        LabelNode lCzLoop = new LabelNode();
        LabelNode lCzNext = new LabelNode();
        LabelNode lCzEnd = new LabelNode();
        LabelNode lS0Done = new LabelNode();
        LabelNode lS1Done = new LabelNode();
        LabelNode lSLoop = new LabelNode();
        LabelNode lSNext = new LabelNode();

        // Predicate pred = OALGO$CLOUD_PRED; if (pred == null) { pred = CloudEvents::oalgo$isCloudBlock; OALGO$CLOUD_PRED = pred; }
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, TF_OWNER, TF_PRED_FIELD, "Ljava/util/function/Predicate;"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lPredReady));
        Handle bsm = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false
        );
        Handle impl = new Handle(
            Opcodes.H_INVOKESTATIC,
            TF_OWNER,
            TF_PRED_METHOD,
            "(Lnet/minecraft/world/level/block/state/BlockState;)Z",
            false
        );
        hi.add(new InvokeDynamicInsnNode(
            "test",
            "()Ljava/util/function/Predicate;",
            bsm,
            Type.getMethodType("(Ljava/lang/Object;)Z"),
            impl,
            Type.getMethodType("(Lnet/minecraft/world/level/block/state/BlockState;)Z")
        ));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new FieldInsnNode(Opcodes.PUTSTATIC, TF_OWNER, TF_PRED_FIELD, "Ljava/util/function/Predicate;"));

        hi.add(lPredReady);
        hi.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { "java/util/function/Predicate" }, 0, null));

        // 7: minCX = (camX - radius) >> 4
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new InsnNode(Opcodes.ISHR));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 7));

        // 8: maxCX = (camX + radius) >> 4
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new InsnNode(Opcodes.ISHR));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // 9: minCZ = (camZ - radius) >> 4
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new InsnNode(Opcodes.ISHR));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // 10: maxCZ = (camZ + radius) >> 4
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new InsnNode(Opcodes.ICONST_4));
        hi.add(new InsnNode(Opcodes.ISHR));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // 11: minSec = level.getSectionIndex(camY - radius)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/multiplayer/ClientLevel",
            "getSectionIndex",
            "(I)I",
            false
        ));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // 12: maxSec = level.getSectionIndex(camY + precipDist + radius)
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/multiplayer/ClientLevel",
            "getSectionIndex",
            "(I)I",
            false
        ));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 12));

        // 13: ClientChunkCache cs = level.getChunkSource();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/multiplayer/ClientLevel",
            "getChunkSource",
            "()Lnet/minecraft/client/multiplayer/ClientChunkCache;",
            false
        ));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // 14: cx = minCX
        hi.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 14));

        Object[] cxLocals = new Object[] {
            "net/minecraft/client/multiplayer/ClientLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/function/Predicate",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/client/multiplayer/ClientChunkCache",
            Opcodes.INTEGER
        };

        hi.add(lCxLoop);
        hi.add(new FrameNode(Opcodes.F_FULL, cxLocals.length, cxLocals, 0, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 14));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 8));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCxEnd));

        // 15: cz = minCZ
        hi.add(new VarInsnNode(Opcodes.ILOAD, 9));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 15));

        Object[] czLocals = new Object[] {
            "net/minecraft/client/multiplayer/ClientLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/function/Predicate",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/client/multiplayer/ClientChunkCache",
            Opcodes.INTEGER, Opcodes.INTEGER
        };

        hi.add(lCzLoop);
        hi.add(new FrameNode(Opcodes.F_FULL, czLocals.length, czLocals, 0, new Object[0]));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 15));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 10));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzEnd));

        // 16: LevelChunk chunk = cs.getChunkNow(cx, cz); if (chunk == null) continue;
        hi.add(new VarInsnNode(Opcodes.ALOAD, 13));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 14));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 15));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/multiplayer/ClientChunkCache",
            "getChunkNow",
            "(II)Lnet/minecraft/world/level/chunk/LevelChunk;",
            false
        ));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 16));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 16));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lCzNext));

        // 17: LevelChunkSection[] sections = chunk.getSections();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 16));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/chunk/LevelChunk",
            "getSections",
            "()[Lnet/minecraft/world/level/chunk/LevelChunkSection;",
            false
        ));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 17));

        // 18: s = minSec < 0 ? 0 : minSec
        hi.add(new VarInsnNode(Opcodes.ILOAD, 11));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 18));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 18));
        hi.add(new JumpInsnNode(Opcodes.IFGE, lS0Done));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 18));

        Object[] s0Locals = new Object[] {
            "net/minecraft/client/multiplayer/ClientLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/function/Predicate",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/client/multiplayer/ClientChunkCache",
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/level/chunk/LevelChunk",
            "[Lnet/minecraft/world/level/chunk/LevelChunkSection;",
            Opcodes.INTEGER
        };
        hi.add(lS0Done);
        hi.add(new FrameNode(Opcodes.F_FULL, s0Locals.length, s0Locals, 0, new Object[0]));

        // 19: sEnd = maxSec >= sections.length ? sections.length - 1 : maxSec
        hi.add(new VarInsnNode(Opcodes.ILOAD, 12));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 19));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 19));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 17));
        hi.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lS1Done));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 17));
        hi.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 19));

        Object[] sLoopLocals = new Object[] {
            "net/minecraft/client/multiplayer/ClientLevel",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/function/Predicate",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/client/multiplayer/ClientChunkCache",
            Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/world/level/chunk/LevelChunk",
            "[Lnet/minecraft/world/level/chunk/LevelChunkSection;",
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        hi.add(lS1Done);
        hi.add(new FrameNode(Opcodes.F_FULL, sLoopLocals.length, sLoopLocals, 0, new Object[0]));

        hi.add(lSLoop);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 18));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 19));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lCzNext));

        // 20: LevelChunkSection sec = sections[s];
        hi.add(new VarInsnNode(Opcodes.ALOAD, 17));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 18));
        hi.add(new InsnNode(Opcodes.AALOAD));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 20));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 20));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lSNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 20));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/chunk/LevelChunkSection",
            "hasOnlyAir",
            "()Z",
            false
        ));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lSNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 20));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/chunk/LevelChunkSection",
            "maybeHas",
            "(Ljava/util/function/Predicate;)Z",
            false
        ));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lSNext));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));

        hi.add(lSNext);
        hi.add(new FrameNode(Opcodes.F_FULL, sLoopLocals.length, sLoopLocals, 0, new Object[0]));
        hi.add(new IincInsnNode(18, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lSLoop));

        hi.add(lCzNext);
        hi.add(new FrameNode(Opcodes.F_FULL, czLocals.length, czLocals, 0, new Object[0]));
        hi.add(new IincInsnNode(15, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lCzLoop));

        hi.add(lCzEnd);
        hi.add(new FrameNode(Opcodes.F_FULL, cxLocals.length, cxLocals, 0, new Object[0]));
        hi.add(new IincInsnNode(14, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lCxLoop));

        hi.add(lCxEnd);
        hi.add(new FrameNode(Opcodes.F_FULL, cxLocals.length, cxLocals, 0, new Object[0]));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));

        cn.methods.add(helper);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        Path inPath = Paths.get(args[2]);
        boolean checkOnly = "--check".equals(mode);
        byte[] inBytes = Files.readAllBytes(inPath);
        byte[] outBytes = "hexerei".equals(kind)
            ? patchHexerei(inBytes, checkOnly)
            : patchTwilightForest(inBytes, checkOnly);
        if (checkOnly) {
            if (outBytes == null) {
                System.out.println("PATCHED:" + kind);
                System.exit(0);
            } else {
                System.out.println("UNPATCHED:" + kind);
                System.exit(1);
            }
        } else {
            if (outBytes != null) {
                Files.write(Paths.get(args[3]), outBytes);
                System.out.println("APPLIED:" + kind);
            } else {
                System.out.println("ALREADY_PATCHED:" + kind);
            }
            System.exit(0);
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
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            if HEXEREI_CLASS in names:
                kind = "hexerei"
                target_entry = HEXEREI_CLASS
                raw = z.read(HEXEREI_CLASS)
            elif TF_CLASS in names:
                kind = "tf"
                target_entry = TF_CLASS
                raw = z.read(TF_CLASS)
            else:
                print(f"ERROR: Neither Hexerei nor TwilightForest target class found in {jar_path}", file=sys.stderr)
                return 2
    except zipfile.BadZipFile as exc:
        print(f"ERROR: Bad zip {jar_path}: {exc}", file=sys.stderr)
        return 2

    cp_sep = ";" if os.name == "nt" else ":"
    run_cp = cp_sep.join([str(helper_dir)] + asm_jars)
    in_cls = helper_dir / f"{kind}_in.class"
    out_cls = helper_dir / f"{kind}_out.class"
    if out_cls.exists():
        out_cls.unlink()
    in_cls.write_bytes(raw)

    cmd = [java, "-cp", run_cp, "PatchHexereiTfTick", kind, "--apply" if apply_mode else "--check", str(in_cls)]
    if apply_mode:
        cmd.append(str(out_cls))
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.stdout.strip():
        print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    if not apply_mode:
        return res.returncode
    if res.returncode != 0:
        return 2
    if out_cls.is_file():
        rewrite_jar_deterministic(jar_path, {target_entry: out_cls.read_bytes()})
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch Hexerei PageDrawingEvents & TwilightForest CloudEvents.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    parser.add_argument("jars", nargs="+", type=pathlib.Path, help="Path(s) to hexerei-26.4.jar and/or TwilightForest-Suite-26.4.jar")
    args = parser.parse_args()

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    asm_jars = find_asm_jars()
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="hex_tf_tick_") as td:
        tmp = pathlib.Path(td)
        src = tmp / "PatchHexereiTfTick.java"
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
