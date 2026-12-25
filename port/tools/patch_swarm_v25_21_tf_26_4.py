#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TwilightForest-Suite-26.4.jar (Slice 21).

Fixes (all verified against decompiled shipped JAR + MC 26.4 / NeoForge 26.4):
  1. SpawnerProcessor.processBlock:
     - Check CompoundTag.getCompound("SpawnData") instead of getList("SpawnData").
     - Replace Optional.orElseThrow() on "entity" / "attributes" with safe empty defaults
       (fixes guaranteed NoSuchElementException on Lich Tower spider/hedge spider spawners).
     - Rename legacy attribute ID "generic.scale" -> "minecraft:scale".
  2. UncraftingResultSlot.onTake:
     - Default null remainingItems to NonNullList.withSize(input.size(), ItemStack.EMPTY)
       (fixes guaranteed NPE on recraft/repair take).
  3. UncraftingMenu.slotsChanged:
     - Clear tinkerResult slot 0 when isValidMatchForInput(input, result) returns false
       (fixes 0-XP recraft bypass leaving illegal result item).
  4. GrowingBeanstalkBlockEntity.loadAdditional:
     - Read camelCase saveAdditional keys first with fallback to legacy snake_case keys
       for all 7 mismatched fields (isAreaClearEnough/clear, nextLeafY/next_leaf,
       yOffset/y_offset, cScale/spiral_scale, rScale/radius, maxY/max_y, blocksSkipped/blocks_skipped).
  5. CinderFurnaceBlockEntity.consumeFuel & canBurn:
     - Capture fuel.getCraftingRemainder() BEFORE fuel.shrink(1) (fixes Lava Bucket deletion).
     - Remove outer Math.min(burnResult.getMaxStackSize(), ...) in canBurn so output stops at maxStackSize.
  6. MazeMapItem.update:
     - Fix inverted searchID.is(Blocks.STONE) -> !searchID.is(Blocks.STONE).
  7. PlayerHelper.playerHasRequiredAdvancements:
     - Loop over ALL required advancements instead of returning after the first element.
  8. UncraftingScreen.mouseScrolled:
     - Use 4th parameter (scrollY) instead of 3rd parameter (scrollX) and widen hit X 33 -> 35.
  9. TFPortalBlock.tryToCreatePortal:
     - Fix inverted !TFConfig.checkPortalPlacement -> TFConfig.checkPortalPlacement.
 10. TFTeleporter.checkAdjacent:
     - Replace uncapped recursive DFS with iterative ArrayDeque BFS capped at 4096 blocks.
 11. GogglesZoomPacket.handle & GradualGlidePacket.handle:
     - Use ctx.player() directly on serverbound path instead of trusting client-supplied playerUUID.
 12. EntityUtil.properlyApplyCustomDamageSource:
     - Pass victim (aload_2) instead of attacker entity (aload_1) to EnchantmentHelper.modifyDamage.
 13. TFStructureComponent.placeBlock:
     - Add missing return; after logging null blockstateIn warning.
 14. AbstractSkullCandleBlock.candleToCandleColor:
     - Safe enum lookup falling back to PLAIN for modded candles in ItemTags.CANDLES.
 15. Hydra.readAdditionalSaveData:
     - Clamp HeadNames loop bound to Math.min(names.size(), 7).
 16. SlideBlock.readAdditionalSaveData:
     - Replace Optional.get() on BlockState with Optional.orElse(Blocks.AIR.defaultBlockState()).
 17. ClockDisplay.getGameTime:
     - Read level.getDefaultClockTime() (0L if null) and respect use24HourFormat.
 18. MasonJarBlock.handleEmptyHand:
     - Give resource.toStack(countExtracted) instead of full preview stack (fixes partial-extract dupe).
 19. KnightPhantom.giveKnightLoot:
     - Spawn ItemEntity if no empty slot is found after iterating available slots (fixes lost boss loot).
 20. MapBiomesCommand.createMap:
     - Swap width/height loop bounds, clamp progressUpdate >= 1, start biomeCount at 1 instead of 0.

Uses ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) (NO ClassWriter.COMPUTE_FRAMES)
and CheckClassAdapter structural verification.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\TwilightForest-Suite-26.4.jar")

TARGET_CLASSES = [
    "twilightforest/world/components/processors/SpawnerProcessor.class",
    "twilightforest/inventory/slot/UncraftingResultSlot.class",
    "twilightforest/inventory/UncraftingMenu.class",
    "twilightforest/block/entity/GrowingBeanstalkBlockEntity.class",
    "twilightforest/block/entity/CinderFurnaceBlockEntity.class",
    "twilightforest/item/MazeMapItem.class",
    "twilightforest/util/PlayerHelper.class",
    "twilightforest/client/UncraftingScreen.class",
    "twilightforest/block/TFPortalBlock.class",
    "twilightforest/world/TFTeleporter.class",
    "twilightforest/network/GogglesZoomPacket.class",
    "twilightforest/network/GradualGlidePacket.class",
    "twilightforest/util/entities/EntityUtil.class",
    "twilightforest/world/components/structures/TFStructureComponent.class",
    "twilightforest/block/AbstractSkullCandleBlock.class",
    "twilightforest/entity/boss/Hydra.class",
    "twilightforest/entity/SlideBlock.class",
    "twilightforest/client/overlay/display/ClockDisplay.class",
    "twilightforest/block/MasonJarBlock.class",
    "twilightforest/entity/boss/KnightPhantom.class",
    "twilightforest/command/MapBiomesCommand.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public class PatchS21Tf {
    private static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, 0);
        org.objectweb.asm.tree.analysis.Analyzer<org.objectweb.asm.tree.analysis.BasicValue> analyzer =
            new org.objectweb.asm.tree.analysis.Analyzer<>(new org.objectweb.asm.tree.analysis.BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("BasicVerifier failed for " + vcn.name + "." + mn.name + mn.desc, e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && c.getOpcode() < 0) c = c.getNext();
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c != null && c.getOpcode() < 0) c = c.getPrevious();
        return c;
    }

    private static void addHelperEmptyCompound(ClassNode cn) {
        String name = "oalgo$orElseNewCompound";
        String desc = "(Ljava/util/Optional;)Lnet/minecraft/nbt/CompoundTag;";
        if (hasMethod(cn, name, desc)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lNew = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNew));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNew);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/CompoundTag"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/CompoundTag", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);
    }

    private static void addHelperEmptyList(ClassNode cn) {
        String name = "oalgo$orElseNewList";
        String desc = "(Ljava/util/Optional;)Lnet/minecraft/nbt/ListTag;";
        if (hasMethod(cn, name, desc)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lNew = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNew));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/ListTag"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNew);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/nbt/ListTag"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/nbt/ListTag", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mn);
    }

    // 1. SpawnerProcessor
    private static int patchSpawnerProcessor(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "processBlock", null);
        if (mn == null) throw new IllegalStateException("Missing SpawnerProcessor.processBlock");
        boolean already = hasMethod(cn, "oalgo$orElseNewCompound", "(Ljava/util/Optional;)Lnet/minecraft/nbt/CompoundTag;");
        if (already) return 0;
        int hits = 0;
        List<AbstractInsnNode> toWrap = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "generic.scale".equals(ldc.cst)) {
                if (apply) ldc.cst = "minecraft:scale";
                hits++;
            } else if (n instanceof MethodInsnNode mi
                    && "net/minecraft/nbt/CompoundTag".equals(mi.owner)
                    && "getList".equals(mi.name)
                    && "(Ljava/lang/String;)Ljava/util/Optional;".equals(mi.desc)) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof LdcInsnNode ldc && "SpawnData".equals(ldc.cst)) {
                    if (apply) mi.name = "getCompound";
                    hits++;
                }
            } else if (n instanceof MethodInsnNode mi
                    && "java/util/Optional".equals(mi.owner)
                    && "orElseThrow".equals(mi.name)
                    && "()Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode pmi && "net/minecraft/nbt/CompoundTag".equals(pmi.owner)) {
                    if ("getCompound".equals(pmi.name) || "getList".equals(pmi.name)) {
                        toWrap.add(n);
                        hits++;
                    }
                }
            }
        }
        if (hits < 4) throw new IllegalStateException("SpawnerProcessor anchor mismatch: hits=" + hits);
        if (!apply) return 1;
        addHelperEmptyCompound(cn);
        addHelperEmptyList(cn);
        for (AbstractInsnNode n : toWrap) {
            MethodInsnNode pmi = (MethodInsnNode) prevReal(n);
            boolean isComp = "getCompound".equals(pmi.name);
            String hName = isComp ? "oalgo$orElseNewCompound" : "oalgo$orElseNewList";
            String hDesc = isComp
                    ? "(Ljava/util/Optional;)Lnet/minecraft/nbt/CompoundTag;"
                    : "(Ljava/util/Optional;)Lnet/minecraft/nbt/ListTag;";
            mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
        }
        return 1;
    }

    // 2. UncraftingResultSlot.onTake
    private static int patchUncraftingResultSlot(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "onTake", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/ItemStack;)V");
        if (mn == null) throw new IllegalStateException("Missing UncraftingResultSlot.onTake");
        String hName = "oalgo$safeRemaining";
        String hDesc = "(Lnet/minecraft/core/NonNullList;Lnet/minecraft/world/item/crafting/CraftingInput;)Lnet/minecraft/core/NonNullList;";
        if (hasMethod(cn, hName, hDesc)) return 0;

        AbstractInsnNode anchor = null;
        int inputVar = -1;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/crafting/CraftingInput".equals(mi.owner)
                    && "size".equals(mi.name)) {
                // ignore
            }
            if (n instanceof MethodInsnNode mi
                    && "net/neoforged/neoforge/common/CommonHooks".equals(mi.owner)
                    && "setCraftingPlayer".equals(mi.name)) {
                AbstractInsnNode p = prevReal(n);
                if (p != null && p.getOpcode() == Opcodes.ACONST_NULL) {
                    // Find preceding orElse(null) -> checkcast NonNullList
                    for (AbstractInsnNode b = p; b != null; b = b.getPrevious()) {
                        if (b instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                                && "net/minecraft/core/NonNullList".equals(ti.desc)) {
                            anchor = ti;
                            break;
                        }
                    }
                }
            }
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/item/crafting/CraftingInput$Positioned".equals(mi.owner)
                    && "input".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    inputVar = vi.var;
                }
            }
        }
        if (anchor == null || inputVar < 0) {
            throw new IllegalStateException("UncraftingResultSlot anchor mismatch: anchor=" + anchor + " inputVar=" + inputVar);
        }
        if (!apply) return 1;
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, inputVar));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));
        mn.instructions.insert(anchor, ins);

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, hName, hDesc, null, null);
        InsnList hi = h.instructions;
        LabelNode lRet = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lRet);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/CraftingInput", "size", "()I", false));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/NonNullList", "withSize", "(ILjava/lang/Object;)Lnet/minecraft/core/NonNullList;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return 1;
    }

    // 3. UncraftingMenu.slotsChanged
    private static int patchUncraftingMenu(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "slotsChanged", "(Lnet/minecraft/world/Container;)V");
        if (mn == null) throw new IllegalStateException("Missing UncraftingMenu.slotsChanged");
        String hName = "oalgo$clearIfInvalid";
        String hDesc = "(Lnet/minecraft/world/inventory/ResultContainer;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z";
        if (hasMethod(cn, hName, hDesc)) return 0;

        MethodInsnNode call = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)
                    && "isValidMatchForInput".equals(mi.name)
                    && "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z".equals(mi.desc)) {
                call = mi;
                break;
            }
        }
        if (call == null) throw new IllegalStateException("Missing UncraftingMenu.isValidMatchForInput call");
        if (!apply) return 1;

        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tinkerResult", "Lnet/minecraft/world/inventory/ResultContainer;"));
        pre.add(new InsnNode(Opcodes.DUP_X2));
        pre.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(call, pre);
        mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, hName, hDesc, null, null);
        InsnList hi = h.instructions;
        LabelNode lOk = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isValidMatchForInput", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/ResultContainer", "setItem", "(ILnet/minecraft/world/item/ItemStack;)V", false));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lOk);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
        return 1;
    }

    // 4. GrowingBeanstalkBlockEntity.loadAdditional
    private static int patchGrowingBeanstalk(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "loadAdditional", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) throw new IllegalStateException("Missing GrowingBeanstalkBlockEntity.loadAdditional");
        if (hasMethod(cn, "oalgo$getIntOr2", "(Lnet/minecraft/world/level/storage/ValueInput;Ljava/lang/String;Ljava/lang/String;I)I")) return 0;

        Map<String, String> keyMap = new LinkedHashMap<>();
        keyMap.put("clear", "isAreaClearEnough");
        keyMap.put("next_leaf", "nextLeafY");
        keyMap.put("y_offset", "yOffset");
        keyMap.put("spiral_scale", "cScale");
        keyMap.put("radius", "rScale");
        keyMap.put("max_y", "maxY");
        keyMap.put("blocks_skipped", "blocksSkipped");

        List<AbstractInsnNode[]> sites = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/storage/ValueInput".equals(mi.owner)
                    && (mi.name.equals("getIntOr") || mi.name.equals("getBooleanOr") || mi.name.equals("getFloatOr"))) {
                AbstractInsnNode p2 = prevReal(n);
                AbstractInsnNode p1 = prevReal(p2);
                if (p1 instanceof LdcInsnNode ldc && ldc.cst instanceof String s && keyMap.containsKey(s)) {
                    sites.add(new AbstractInsnNode[]{p1, n});
                }
            }
        }
        if (sites.size() != 7) throw new IllegalStateException("GrowingBeanstalk anchor mismatch: " + sites.size());
        if (!apply) return 1;

        for (AbstractInsnNode[] pair : sites) {
            LdcInsnNode ldc = (LdcInsnNode) pair[0];
            MethodInsnNode mi = (MethodInsnNode) pair[1];
            String oldKey = (String) ldc.cst;
            String newKey = keyMap.get(oldKey);
            mn.instructions.insertBefore(ldc, new LdcInsnNode(newKey));
            String helperName;
            String helperDesc;
            if (mi.name.equals("getBooleanOr")) {
                helperName = "oalgo$getBoolOr2";
                helperDesc = "(Lnet/minecraft/world/level/storage/ValueInput;Ljava/lang/String;Ljava/lang/String;Z)Z";
            } else if (mi.name.equals("getFloatOr")) {
                helperName = "oalgo$getFloatOr2";
                helperDesc = "(Lnet/minecraft/world/level/storage/ValueInput;Ljava/lang/String;Ljava/lang/String;F)F";
            } else {
                helperName = "oalgo$getIntOr2";
                helperDesc = "(Lnet/minecraft/world/level/storage/ValueInput;Ljava/lang/String;Ljava/lang/String;I)I";
            }
            mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        }

        // Helper: input.getXxxOr(newKey, input.getXxxOr(oldKey, def))
        String[][] specs = {
            {"oalgo$getIntOr2", "getIntOr", "I", "ILOAD", "IRETURN"},
            {"oalgo$getBoolOr2", "getBooleanOr", "Z", "ILOAD", "IRETURN"},
            {"oalgo$getFloatOr2", "getFloatOr", "F", "FLOAD", "FRETURN"},
        };
        for (String[] sp : specs) {
            String desc = "(Lnet/minecraft/world/level/storage/ValueInput;Ljava/lang/String;Ljava/lang/String;" + sp[2] + ")" + sp[2];
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, sp[0], desc, null, null);
            InsnList hi = h.instructions;
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(sp[3].equals("FLOAD") ? Opcodes.FLOAD : Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", sp[1], "(Ljava/lang/String;" + sp[2] + ")" + sp[2], true));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", sp[1], "(Ljava/lang/String;" + sp[2] + ")" + sp[2], true));
            hi.add(new InsnNode(sp[4].equals("FRETURN") ? Opcodes.FRETURN : Opcodes.IRETURN));
            cn.methods.add(h);
        }
        return 1;
    }

    // 5. CinderFurnaceBlockEntity.consumeFuel & canBurn
    private static int patchCinderFurnace(ClassNode cn, boolean apply) {
        MethodNode mFuel = findMethod(cn, "consumeFuel", "(Lnet/minecraft/core/NonNullList;Lnet/minecraft/world/item/ItemStack;)V");
        MethodNode mBurn = findMethod(cn, "canBurn", "(Lnet/minecraft/world/level/Level;ILnet/minecraft/world/item/ItemStack;)Z");
        if (mFuel == null || mBurn == null) throw new IllegalStateException("Missing CinderFurnace methods");
        if (hasMethod(cn, "oalgo$fuelDone", "()V")) return 0;

        // Verify consumeFuel pattern: shrink(1) -> isEmpty -> getCraftingRemainder
        boolean hasShrink = false;
        boolean hasRem = false;
        for (AbstractInsnNode n = mFuel.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "shrink".equals(mi.name)) hasShrink = true;
            if (n instanceof MethodInsnNode mi && "getCraftingRemainder".equals(mi.name)) hasRem = true;
        }
        // Verify canBurn pattern: outer Math.min(burnResult.getMaxStackSize(), ...)
        AbstractInsnNode burnMin = null;
        AbstractInsnNode burnMaxCall = null;
        for (AbstractInsnNode n = mBurn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getMaxOutputStacks".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi); // iadd
                AbstractInsnNode n2 = nextReal(n1); // Math.min(II)I
                if (n1 != null && n1.getOpcode() == Opcodes.IADD
                        && n2 instanceof MethodInsnNode minMi && "java/lang/Math".equals(minMi.owner) && "min".equals(minMi.name)) {
                    burnMin = n2;
                    // find preceding aload 3; invokevirtual getMaxStackSize
                    for (AbstractInsnNode b = mi; b != null; b = b.getPrevious()) {
                        if (b instanceof MethodInsnNode bmi && "getMaxStackSize".equals(bmi.name)) {
                            burnMaxCall = b;
                            break;
                        }
                    }
                    break;
                }
            }
        }
        if (!hasShrink || !hasRem || burnMin == null || burnMaxCall == null) {
            throw new IllegalStateException("CinderFurnace anchor mismatch");
        }
        if (!apply) return 1;

        // Replace consumeFuel body cleanly
        InsnList fi = mFuel.instructions;
        fi.clear();
        mFuel.tryCatchBlocks.clear();
        if (mFuel.localVariables != null) mFuel.localVariables.clear();
        LabelNode lEnd = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCraftingRemainder", "()Lnet/minecraft/world/item/ItemStackTemplate;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new InsnNode(Opcodes.ICONST_1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "shrink", "(I)V", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new InsnNode(Opcodes.ICONST_1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate", "create", "()Lnet/minecraft/world/item/ItemStack;", false));
        LabelNode lSet = new LabelNode();
        fi.add(new JumpInsnNode(Opcodes.GOTO, lSet));
        fi.add(lEmpty);
        fi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/core/NonNullList", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStackTemplate"}, 2, new Object[]{"net/minecraft/core/NonNullList", Opcodes.INTEGER}));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
        fi.add(lSet);
        fi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/core/NonNullList", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStackTemplate"}, 3, new Object[]{"net/minecraft/core/NonNullList", Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"}));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        fi.add(new InsnNode(Opcodes.POP));
        fi.add(lEnd);
        fi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/core/NonNullList", "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStackTemplate"}, 0, new Object[0]));
        fi.add(new InsnNode(Opcodes.RETURN));

        // Remove outer Math.min(burnResult.getMaxStackSize(), ...) in canBurn
        AbstractInsnNode aload3 = prevReal(burnMaxCall);
        mBurn.instructions.remove(aload3);
        mBurn.instructions.remove(burnMaxCall);
        mBurn.instructions.remove(burnMin);

        // Marker method for idempotence
        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$fuelDone", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return 1;
    }

    // 6. MazeMapItem.update
    private static int patchMazeMap(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "update", null);
        if (mn == null) throw new IllegalStateException("Missing MazeMapItem.update");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)
                    && "is".equals(mi.name) && "(Ljava/lang/Object;)Z".equals(mi.desc)) {
                AbstractInsnNode p = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (p instanceof FieldInsnNode fi && "STONE".equals(fi.name) && nx instanceof JumpInsnNode ji) {
                    AbstractInsnNode nx2 = nextReal(ji);
                    AbstractInsnNode nx3 = nextReal(nx2);
                    if (nx3 instanceof MethodInsnNode mi2 && "isAir".equals(mi2.name)) {
                        AbstractInsnNode ji2 = nextReal(mi2);
                        if (ji2 instanceof JumpInsnNode j2 && j2.getOpcode() == Opcodes.IFNE) {
                            if (ji.getOpcode() == Opcodes.IFNE) return 0;
                            if (ji.getOpcode() == Opcodes.IFEQ) {
                                if (apply) ji.setOpcode(Opcodes.IFNE);
                                return 1;
                            }
                        }
                    }
                }
            }
        }
        throw new IllegalStateException("MazeMapItem anchor not found");
    }

    // 7. PlayerHelper.playerHasRequiredAdvancements
    private static int patchPlayerHelper(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "playerHasRequiredAdvancements", "(Lnet/minecraft/world/entity/player/Player;Ljava/lang/Iterable;)Z");
        if (mn == null) throw new IllegalStateException("Missing PlayerHelper.playerHasRequiredAdvancements");
        boolean hasLoop = false;
        LabelNode hasNextLbl = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Iterator".equals(mi.owner) && "hasNext".equals(mi.name)) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                hasNextLbl = (LabelNode) p;
            }
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO && hasNextLbl != null && ji.label == hasNextLbl) {
                hasLoop = true;
            }
        }
        if (hasLoop) return 0;
        if (!apply) return 1;

        InsnList il = mn.instructions;
        il.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lLoop = new LabelNode();
        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lServer = new LabelNode();
        LabelNode lNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lServer));
        // Client branch
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/player/LocalPlayer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/player/LocalPlayer"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/player/LocalPlayer", "connection", "Lnet/minecraft/client/multiplayer/ClientPacketListener;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientPacketListener", "getAdvancements", "()Lnet/minecraft/client/multiplayer/ClientAdvancements;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientAdvancements", "get", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/advancements/AdvancementHolder;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/multiplayer/ClientAdvancements", "progress", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/advancements/AdvancementProgress"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/advancements/AdvancementProgress", "isDone", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNext));
        // Server branch
        il.add(lServer);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/resources/Identifier"}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerPlayer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getServer", "()Lnet/minecraft/server/MinecraftServer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getAdvancements", "()Lnet/minecraft/server/ServerAdvancementManager;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/ServerAdvancementManager", "get", "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/advancements/AdvancementHolder;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getAdvancements", "()Lnet/minecraft/server/PlayerAdvancements;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/PlayerAdvancements", "getOrStartProgress", "(Lnet/minecraft/advancements/AdvancementHolder;)Lnet/minecraft/advancements/AdvancementProgress;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/advancements/AdvancementProgress", "isDone", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/world/entity/player/Player", "java/lang/Iterable", "java/util/Iterator"}, 0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"net/minecraft/world/entity/player/Player", "java/lang/Iterable", "java/util/Iterator"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return 1;
    }

    // 8. UncraftingScreen.mouseScrolled
    private static int patchUncraftingScreen(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "mouseScrolled", "(DDDD)Z");
        if (mn == null) throw new IllegalStateException("Missing UncraftingScreen.mouseScrolled");
        int dload5 = 0;
        int dload7 = 0;
        int b33 = 0;
        int b35 = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DLOAD) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DCONST_0) {
                    if (vi.var == 5) {
                        if (apply) vi.var = 7;
                        dload5++;
                    } else if (vi.var == 7) {
                        dload7++;
                    }
                }
            } else if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH) {
                if (ii.operand == 33) {
                    if (apply) ii.operand = 35;
                    b33++;
                } else if (ii.operand == 35) {
                    b35++;
                }
            }
        }
        if (dload5 == 0 && dload7 == 3 && b33 == 0 && b35 >= 1) return 0;
        if (dload5 != 3 || b33 != 1) {
            throw new IllegalStateException("UncraftingScreen anchor mismatch: dload5=" + dload5 + " b33=" + b33);
        }
        return 1;
    }

    // 9. TFPortalBlock.tryToCreatePortal
    private static int patchTFPortalBlock(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "tryToCreatePortal", null);
        if (mn == null) throw new IllegalStateException("Missing TFPortalBlock.tryToCreatePortal");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && "twilightforest/config/TFConfig".equals(fi.owner)
                    && "checkPortalPlacement".equals(fi.name)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IFEQ) return 0;
                    if (ji.getOpcode() == Opcodes.IFNE) {
                        if (apply) ji.setOpcode(Opcodes.IFEQ);
                        return 1;
                    }
                }
            }
        }
        throw new IllegalStateException("TFPortalBlock anchor not found");
    }

    // 10. TFTeleporter.checkAdjacent (iterative BFS capped at 4096)
    private static int patchTFTeleporter(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "checkAdjacent", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Ljava/util/Set;Ljava/util/Set;)V");
        if (mn == null) throw new IllegalStateException("Missing TFTeleporter.checkAdjacent");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && "java/util/ArrayDeque".equals(ti.desc)) return 0;
        }
        if (!apply) return 1;

        InsnList il = mn.instructions;
        il.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lWhile = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lFor = new LabelNode();
        LabelNode lContinue = new LabelNode();
        LabelNode lElse = new LabelNode();
        // ArrayDeque<BlockPos> queue = new ArrayDeque<>(); queue.add(start);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayDeque"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayDeque", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        // int visited = 0;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // while (!queue.isEmpty() && visited < 4096)
        il.add(lWhile);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"java/util/Deque", Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new IincInsnNode(5, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "poll", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        // for (Direction facing : Plane.HORIZONTAL)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction$Plane", "HORIZONTAL", "Lnet/minecraft/core/Direction$Plane;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction$Plane", "iterator", "()Ljava/util/Iterator;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(lFor);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"net/minecraft/core/BlockPos", "java/util/Iterator"}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lWhile));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "relative", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isPortal", "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lElse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Deque", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lContinue));
        il.add(lElse);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "java/util/Set", "java/util/Set", "java/util/Deque", Opcodes.INTEGER,
                "net/minecraft/core/BlockPos", "java/util/Iterator",
                "net/minecraft/core/Direction", "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getCollisionShape", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction", "UP", "Lnet/minecraft/core/Direction;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "isFaceFull", "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/core/Direction;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "above", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getCollisionShape", "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lContinue);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "java/util/Set", "java/util/Set", "java/util/Deque", Opcodes.INTEGER,
                "net/minecraft/core/BlockPos", "java/util/Iterator"}, 0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFor));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                "net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos",
                "java/util/Set", "java/util/Set", "java/util/Deque", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return 1;
    }

    // 11. GogglesZoomPacket & GradualGlidePacket
    private static int patchPlayerUuidPacket(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        if (mn == null) throw new IllegalStateException("Missing lambda$handle$0 in " + cn.name);
        String hName = "oalgo$resolvePlayer";
        String hDesc = "(Lnet/minecraft/world/level/Level;Ljava/util/UUID;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)Lnet/minecraft/world/entity/player/Player;";
        if (hasMethod(cn, hName, hDesc)) return 0;

        MethodInsnNode call = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getPlayerByUUID".equals(mi.name)
                    && "net/minecraft/world/level/Level".equals(mi.owner)) {
                call = mi;
                break;
            }
        }
        if (call == null) throw new IllegalStateException("Missing getPlayerByUUID in " + cn.name);
        if (!apply) return 1;

        // First param of lambda$handle$0 is IPayloadContext (slot 0)
        mn.instructions.insertBefore(call, new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, hName, hDesc, null, null);
        InsnList hi = h.instructions;
        LabelNode lClient = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lClient));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lClient);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getPlayerByUUID", "(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return 1;
    }

    // 12. EntityUtil.properlyApplyCustomDamageSource
    private static int patchEntityUtil(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "properlyApplyCustomDamageSource", null);
        if (mn == null) throw new IllegalStateException("Missing EntityUtil.properlyApplyCustomDamageSource");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/item/enchantment/EnchantmentHelper".equals(mi.owner)
                    && "modifyDamage".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(n); // fload 5
                AbstractInsnNode p2 = prevReal(p1); // aload 3
                AbstractInsnNode p3 = prevReal(p2); // aload 1 (attacker) -> should be aload 2 (victim)
                if (p3 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) {
                    if (vi.var == 2) return 0;
                    if (vi.var == 1) {
                        if (apply) vi.var = 2;
                        return 1;
                    }
                }
            }
        }
        throw new IllegalStateException("EntityUtil.modifyDamage anchor not found");
    }

    // 13. TFStructureComponent.placeBlock
    private static int patchTFStructureComponent(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "placeBlock", "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/block/state/BlockState;IIILnet/minecraft/world/level/levelgen/structure/BoundingBox;)V");
        if (mn == null) throw new IllegalStateException("Missing TFStructureComponent.placeBlock");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s && s.contains("Ignoring!")) {
                for (AbstractInsnNode nx = n.getNext(); nx != null; nx = nx.getNext()) {
                    if (nx instanceof MethodInsnNode mi && "org/slf4j/Logger".equals(mi.owner) && "warn".equals(mi.name)) {
                        AbstractInsnNode after = nextReal(mi);
                        if (after != null && after.getOpcode() == Opcodes.RETURN) return 0;
                        if (apply) mn.instructions.insert(mi, new InsnNode(Opcodes.RETURN));
                        return 1;
                    }
                }
            }
        }
        throw new IllegalStateException("TFStructureComponent anchor not found");
    }

    // 14. AbstractSkullCandleBlock.candleToCandleColor
    private static int patchAbstractSkullCandleBlock(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "candleToCandleColor", "(Lnet/minecraft/world/item/Item;)Ltwilightforest/block/AbstractSkullCandleBlock$CandleColors;");
        if (mn == null) throw new IllegalStateException("Missing candleToCandleColor");
        if (hasMethod(cn, "oalgo$safeColor", "(Ljava/lang/String;)Ltwilightforest/block/AbstractSkullCandleBlock$CandleColors;")) return 0;
        MethodInsnNode valOf = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "twilightforest/block/AbstractSkullCandleBlock$CandleColors".equals(mi.owner)
                    && "valueOf".equals(mi.name)) {
                valOf = mi;
                break;
            }
        }
        if (valOf == null) throw new IllegalStateException("Missing CandleColors.valueOf");
        if (!apply) return 1;
        String hName = "oalgo$safeColor";
        String hDesc = "(Ljava/lang/String;)Ltwilightforest/block/AbstractSkullCandleBlock$CandleColors;";
        mn.instructions.set(valOf, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, hName, hDesc, null, null);
        InsnList hi = h.instructions;
        String ec = "twilightforest/block/AbstractSkullCandleBlock$CandleColors";
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFallback = new LabelNode();
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ec, "values", "()[L" + ec + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hi.add(lLoop);
        hi.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"[L" + ec + ";", Opcodes.INTEGER}, 0, null));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARRAYLENGTH));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFallback));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InsnNode(Opcodes.AALOAD));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ec, "name", "()Ljava/lang/String;", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lNext);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new IincInsnNode(2, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hi.add(lFallback);
        hi.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, ec, "PLAIN", "L" + ec + ";"));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);
        return 1;
    }

    // 15. Hydra.readAdditionalSaveData
    private static int patchHydra(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) throw new IllegalStateException("Missing Hydra.readAdditionalSaveData");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "size".equals(mi.name)) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 7) {
                    AbstractInsnNode nx2 = nextReal(nx);
                    if (nx2 instanceof MethodInsnNode m2 && "java/lang/Math".equals(m2.owner) && "min".equals(m2.name)) {
                        return 0;
                    }
                }
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                    if (apply) {
                        InsnList ins = new InsnList();
                        ins.add(new IntInsnNode(Opcodes.BIPUSH, 7));
                        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                        mn.instructions.insert(mi, ins);
                    }
                    return 1;
                }
            }
        }
        throw new IllegalStateException("Hydra.readAdditionalSaveData anchor not found");
    }

    // 16. SlideBlock.readAdditionalSaveData
    private static int patchSlideBlock(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "readAdditionalSaveData", "(Lnet/minecraft/world/level/storage/ValueInput;)V");
        if (mn == null) throw new IllegalStateException("Missing SlideBlock.readAdditionalSaveData");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Optional".equals(mi.owner)) {
                if ("orElse".equals(mi.name)) return 0;
                if ("get".equals(mi.name)) {
                    if (apply) {
                        InsnList ins = new InsnList();
                        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "Lnet/minecraft/world/level/block/Block;"));
                        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
                        mn.instructions.insertBefore(mi, ins);
                        mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    }
                    return 1;
                }
            }
        }
        throw new IllegalStateException("SlideBlock anchor not found");
    }

    // 17. ClockDisplay.getGameTime
    private static int patchClockDisplay(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "getGameTime", "(Lnet/minecraft/world/level/Level;Z)Lnet/minecraft/network/chat/Component;");
        if (mn == null) throw new IllegalStateException("Missing ClockDisplay.getGameTime");
        if (hasMethod(cn, "oalgo$clockTime", "(Lnet/minecraft/world/level/Level;)J")) return 0;
        AbstractInsnNode l0 = null;
        FieldInsnNode fmt = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.LCONST_0 && l0 == null) l0 = n;
            if (n instanceof FieldInsnNode fi && "FORMAT_12".equals(fi.name)) fmt = fi;
        }
        if (l0 == null || fmt == null) throw new IllegalStateException("ClockDisplay anchor mismatch");
        if (!apply) return 1;

        mn.instructions.insertBefore(l0, new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.set(l0, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$clockTime", "(Lnet/minecraft/world/level/Level;)J", false));

        mn.instructions.insertBefore(fmt, new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.set(fmt, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$pickFmt", "(Z)Ljava/time/format/DateTimeFormatter;", false));

        MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$clockTime", "(Lnet/minecraft/world/level/Level;)J", null, null);
        LabelNode lNull = new LabelNode();
        hc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hc.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        hc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getDefaultClockTime", "()J", false));
        hc.instructions.add(new InsnNode(Opcodes.LRETURN));
        hc.instructions.add(lNull);
        hc.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hc.instructions.add(new InsnNode(Opcodes.LCONST_0));
        hc.instructions.add(new InsnNode(Opcodes.LRETURN));
        cn.methods.add(hc);

        MethodNode hf = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$pickFmt", "(Z)Ljava/time/format/DateTimeFormatter;", null, null);
        LabelNode l12 = new LabelNode();
        hf.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hf.instructions.add(new JumpInsnNode(Opcodes.IFEQ, l12));
        hf.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FORMAT_24", "Ljava/time/format/DateTimeFormatter;"));
        hf.instructions.add(new InsnNode(Opcodes.ARETURN));
        hf.instructions.add(l12);
        hf.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hf.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FORMAT_12", "Ljava/time/format/DateTimeFormatter;"));
        hf.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hf);
        return 1;
    }

    // 18. MasonJarBlock.handleEmptyHand
    private static int patchMasonJarBlock(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "handleEmptyHand", null);
        if (mn == null) throw new IllegalStateException("Missing MasonJarBlock.handleEmptyHand");
        int resVar = -1;
        int cntVar = -1;
        AbstractInsnNode previewLoad = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getResource".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi); // checkcast ItemResource
                AbstractInsnNode n2 = nextReal(n1); // astore resVar
                if (n2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) resVar = vi.var;
            } else if (n instanceof MethodInsnNode mi && "extract".equals(mi.name)) {
                AbstractInsnNode n1 = nextReal(mi); // istore cntVar
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) cntVar = vi.var;
            } else if (n instanceof MethodInsnNode mi && "setItemInHand".equals(mi.name)) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof MethodInsnNode pmi && "toStack".equals(pmi.name)) return 0;
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD) previewLoad = vi;
            }
        }
        if (resVar < 0 || cntVar < 0 || previewLoad == null) {
            throw new IllegalStateException("MasonJarBlock anchor mismatch: res=" + resVar + " cnt=" + cntVar + " prev=" + previewLoad);
        }
        if (!apply) return 1;
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, resVar));
        ins.add(new VarInsnNode(Opcodes.ILOAD, cntVar));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource", "toStack", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        mn.instructions.insertBefore(previewLoad, ins);
        mn.instructions.remove(previewLoad);
        return 1;
    }

    // 19. KnightPhantom.giveKnightLoot
    private static int patchKnightPhantom(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "giveKnightLoot", "(Ltwilightforest/entity/boss/KnightPhantom;Lit/unimi/dsi/fastutil/objects/ObjectArrayList;Lnet/minecraft/server/level/ServerLevel;Ljava/util/List;Lnet/minecraft/world/phys/Vec3;)V");
        if (mn == null) throw new IllegalStateException("Missing KnightPhantom.giveKnightLoot");
        if (hasMethod(cn, "oalgo$lootFixed", "()V")) return 0;
        if (!apply) return 1;

        InsnList il = mn.instructions;
        il.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode lOuter = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lSpawn = new LabelNode();
        // for (ItemStack stack : items)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/objects/ObjectArrayList", "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectListIterator;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lOuter);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"it/unimi/dsi/fastutil/objects/ObjectListIterator"}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // boolean placed = false
        il.add(lInner);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{"net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSpawn));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "removeLast", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getItemStacks", "()Lnet/minecraft/core/NonNullList;", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInner));
        // clamp & store
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        LabelNode lNotEmpty = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, lNotEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNotEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "setCount", "(I)V", false));
        il.add(lNotEmpty);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getItemStacks", "()Lnet/minecraft/core/NonNullList;", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        // lSpawn: if (!placed) spawn ItemEntity
        il.add(lSpawn);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                cn.name, "it/unimi/dsi/fastutil/objects/ObjectArrayList",
                "net/minecraft/server/level/ServerLevel", "java/util/List",
                "net/minecraft/world/phys/Vec3",
                "it/unimi/dsi/fastutil/objects/ObjectListIterator",
                "net/minecraft/world/item/ItemStack", Opcodes.INTEGER}, 0, new Object[0]));
        LabelNode lEndIter = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEndIter));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/entity/item/ItemEntity"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "x", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "y", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "z", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/item/ItemEntity", "<init>", "(Lnet/minecraft/world/level/Level;DDDLnet/minecraft/world/item/ItemStack;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "setExtendedLifetime", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "setNoPickUpDelay", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "addFreshEntity", "(Lnet/minecraft/world/entity/Entity;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lEndIter);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "it/unimi/dsi/fastutil/objects/ObjectArrayList",
                "net/minecraft/server/level/ServerLevel", "java/util/List",
                "net/minecraft/world/phys/Vec3",
                "it/unimi/dsi/fastutil/objects/ObjectListIterator"}, 0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, lOuter));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$lootFixed", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return 1;
    }

    // 20. MapBiomesCommand.createMap
    private static int patchMapBiomesCommand(ClassNode cn, boolean apply) {
        MethodNode mn = findMethod(cn, "createMap", null);
        if (mn == null) throw new IllegalStateException("Missing MapBiomesCommand.createMap");
        if (hasMethod(cn, "oalgo$mapFixed", "()V")) return 0;

        AbstractInsnNode div8 = null;
        MethodInsnNode outerLoop = null;
        MethodInsnNode innerLoop = null;
        AbstractInsnNode putZero = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "com/mojang/blaze3d/platform/NativeImage".equals(mi.owner)) {
                if ("getHeight".equals(mi.name)) {
                    AbstractInsnNode n1 = nextReal(mi);
                    AbstractInsnNode n2 = nextReal(n1);
                    if (n1 instanceof IntInsnNode ii && ii.operand == 8 && n2 != null && n2.getOpcode() == Opcodes.IDIV) {
                        div8 = n2;
                    } else if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE && outerLoop == null) {
                        outerLoop = mi;
                    }
                } else if ("getWidth".equals(mi.name)) {
                    AbstractInsnNode n1 = nextReal(mi);
                    if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE && outerLoop != null && innerLoop == null) {
                        innerLoop = mi;
                    }
                }
            } else if (n.getOpcode() == Opcodes.ICONST_0) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 instanceof MethodInsnNode m1 && "java/lang/Integer".equals(m1.owner) && "valueOf".equals(m1.name)
                        && n2 instanceof MethodInsnNode m2 && "java/util/Map".equals(m2.owner) && "put".equals(m2.name)) {
                    putZero = n;
                }
            }
        }
        if (div8 == null || outerLoop == null || innerLoop == null || putZero == null) {
            throw new IllegalStateException("MapBiomesCommand anchor mismatch: div8=" + div8 + " outer=" + outerLoop + " inner=" + innerLoop + " putZero=" + putZero);
        }
        if (!apply) return 1;

        InsnList clamp = new InsnList();
        clamp.add(new InsnNode(Opcodes.ICONST_1));
        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        mn.instructions.insert(div8, clamp);
        outerLoop.name = "getWidth";
        innerLoop.name = "getHeight";
        mn.instructions.set(putZero, new InsnNode(Opcodes.ICONST_1));

        MethodNode marker = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$mapFixed", "()V", null, null);
        marker.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(marker);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        Path dir = Paths.get(args[1]);
        int need = 0;
        for (String name : new String[]{
            "twilightforest/world/components/processors/SpawnerProcessor.class",
            "twilightforest/inventory/slot/UncraftingResultSlot.class",
            "twilightforest/inventory/UncraftingMenu.class",
            "twilightforest/block/entity/GrowingBeanstalkBlockEntity.class",
            "twilightforest/block/entity/CinderFurnaceBlockEntity.class",
            "twilightforest/item/MazeMapItem.class",
            "twilightforest/util/PlayerHelper.class",
            "twilightforest/client/UncraftingScreen.class",
            "twilightforest/block/TFPortalBlock.class",
            "twilightforest/world/TFTeleporter.class",
            "twilightforest/network/GogglesZoomPacket.class",
            "twilightforest/network/GradualGlidePacket.class",
            "twilightforest/util/entities/EntityUtil.class",
            "twilightforest/world/components/structures/TFStructureComponent.class",
            "twilightforest/block/AbstractSkullCandleBlock.class",
            "twilightforest/entity/boss/Hydra.class",
            "twilightforest/entity/SlideBlock.class",
            "twilightforest/client/overlay/display/ClockDisplay.class",
            "twilightforest/block/MasonJarBlock.class",
            "twilightforest/entity/boss/KnightPhantom.class",
            "twilightforest/command/MapBiomesCommand.class"
        }) {
            Path p = dir.resolve(name);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = readClass(raw);
            int r;
            switch (cn.name) {
                case "twilightforest/world/components/processors/SpawnerProcessor" -> r = patchSpawnerProcessor(cn, apply);
                case "twilightforest/inventory/slot/UncraftingResultSlot" -> r = patchUncraftingResultSlot(cn, apply);
                case "twilightforest/inventory/UncraftingMenu" -> r = patchUncraftingMenu(cn, apply);
                case "twilightforest/block/entity/GrowingBeanstalkBlockEntity" -> r = patchGrowingBeanstalk(cn, apply);
                case "twilightforest/block/entity/CinderFurnaceBlockEntity" -> r = patchCinderFurnace(cn, apply);
                case "twilightforest/item/MazeMapItem" -> r = patchMazeMap(cn, apply);
                case "twilightforest/util/PlayerHelper" -> r = patchPlayerHelper(cn, apply);
                case "twilightforest/client/UncraftingScreen" -> r = patchUncraftingScreen(cn, apply);
                case "twilightforest/block/TFPortalBlock" -> r = patchTFPortalBlock(cn, apply);
                case "twilightforest/world/TFTeleporter" -> r = patchTFTeleporter(cn, apply);
                case "twilightforest/network/GogglesZoomPacket", "twilightforest/network/GradualGlidePacket" -> r = patchPlayerUuidPacket(cn, apply);
                case "twilightforest/util/entities/EntityUtil" -> r = patchEntityUtil(cn, apply);
                case "twilightforest/world/components/structures/TFStructureComponent" -> r = patchTFStructureComponent(cn, apply);
                case "twilightforest/block/AbstractSkullCandleBlock" -> r = patchAbstractSkullCandleBlock(cn, apply);
                case "twilightforest/entity/boss/Hydra" -> r = patchHydra(cn, apply);
                case "twilightforest/entity/SlideBlock" -> r = patchSlideBlock(cn, apply);
                case "twilightforest/client/overlay/display/ClockDisplay" -> r = patchClockDisplay(cn, apply);
                case "twilightforest/block/MasonJarBlock" -> r = patchMasonJarBlock(cn, apply);
                case "twilightforest/entity/boss/KnightPhantom" -> r = patchKnightPhantom(cn, apply);
                case "twilightforest/command/MapBiomesCommand" -> r = patchMapBiomesCommand(cn, apply);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            }
            if (r > 0) {
                need++;
                if (apply) {
                    byte[] out = writeAndVerify(cn);
                    Files.write(p, out);
                    System.out.println("PATCHED " + cn.name);
                } else {
                    System.out.println("PENDING " + cn.name);
                }
            }
        }
        System.out.println("SUMMARY need=" + need + " mode=" + mode);
        if (!apply && need > 0) System.exit(1);
    }
}
"""


def run_patcher(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="s21_tf_") as td:
        td_path = Path(td)
        cls_dir = td_path / "cls"
        cls_dir.mkdir()
        orig_bytes: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    print(f"ERROR: missing {tc} in {jar_path}", file=sys.stderr)
                    return 2
                data = z.read(tc)
                orig_bytes[tc] = data
                dst = cls_dir / tc
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(data)

        src = td_path / "PatchS21Tf.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if apply else "check"
        r_res = subprocess.run([java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchS21Tf", mode, str(cls_dir)], capture_output=True, text=True)
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.stderr.strip():
            print(r_res.stderr.strip(), file=sys.stderr)
        if r_res.returncode != 0:
            return r_res.returncode

        if apply:
            replacements: dict[str, bytes] = {}
            for tc in TARGET_CLASSES:
                new_b = (cls_dir / tc).read_bytes()
                if new_b != orig_bytes[tc]:
                    replacements[tc] = new_b
            if replacements:
                rewrite_jar_atomic(jar_path, replacements)
                verify_zip_integrity(jar_path)
                print(f"WROTE {len(replacements)} classes -> {jar_path}")
        return 0


def check_jar_health(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with zipfile.ZipFile(z.open(n), "r") as jz:
                    if jz.testzip() is not None:
                        bad_jij.append(n)
    return tz, dups, bad_jij


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s21_tf_st_") as td:
        td_path = Path(td)
        a = td_path / "a.jar"
        b = td_path / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        # Apply on a
        rc1 = run_patcher(a, True)
        if rc1 != 0:
            print(f"SELF_TEST FAIL: apply1 rc={rc1}", file=sys.stderr)
            return 2
        sha1 = sha256_file(a)
        # Idempotence on a
        rc2 = run_patcher(a, True)
        sha2 = sha256_file(a)
        rc_chk = run_patcher(a, False)
        idem = (rc2 == 0 and rc_chk == 0 and sha1 == sha2)
        # Determinism on b
        rc3 = run_patcher(b, True)
        shab = sha256_file(b)
        det = (rc3 == 0 and sha1 == shab)
        # Negative test: corrupt jar missing class
        neg_jar = td_path / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
        neg = (run_patcher(neg_jar, False) != 0)
        tz, dups, bad_jij = check_jar_health(a)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_patcher(args.jar, args.apply)


if __name__ == "__main__":
    sys.exit(main())
