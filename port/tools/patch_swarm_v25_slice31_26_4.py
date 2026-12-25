#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Wave 3 Slice 31 (MC 26.4).

Targets:
  1. Titanium-Suite-26.4.jar:
     - FacingHandlerScreenAddon$1.mouseClicked: SDL3 left-click button 0 -> 1.
     - MaterialStoneWorkFactoryTile.lambda$new$0: SDL3 left-click button 0 -> 1.
     - ItemInfinity.consumeFuel: fix integer division 1 / (level + 1) -> (int)(c * (1.0 / (level + 1))).
     - ItemInfinityBackpack.{enoughFuel,consumeFuel}: fix same integer division (3 sites).
     - ProcessExplosion.detonate: execute entity-damage runnable on server thread instead of raw Thread.
     - DrawerPriorityGuiAddon.onPriorityChanged: catch NumberFormatException on partial/invalid input (e.g. "-").
     - TankScreenAddon.getCarriedHandler & TankInteractionBundle.getOutputStack: use mutable
       ItemAccess.forHandlerIndex(VanillaContainerWrapper.ofUncached(new SimpleContainer(stack)))
       instead of ItemAccess.forStack (which rejects item swaps like bucket <-> fluid_bucket in NeoForge 26.4).
     - FungusBlockMixin & HugeFungusFeatureMixin: update @WrapOperation target from
       BlockState;is(Block;)Z to BlockState;is(Ljava/lang/Object;)Z (MC 26.4), update param 2
       type to Object, and update @Local(name="blockstate") -> @Local(name="belowState") in FungusBlockMixin.
     - assets/industrialforegoing/models/block/infinity_backpack_block.json: point missing block texture to existing 64x64 item/infinity_backpack.
     - assets/industrialforegoing/patchouli_books/industrial_foregoing/{en_us,ja_jp}/entries/tools/infinity_backpack.json:
       fix stale dissolution recipe ref to actual crafting recipe industrialforegoing:infinity_backpack.
  2. EnderIO-Suite-26.4.jar:
     - EnderSkullRenderer$EnderSkullBlockRenderState: add public boolean oalgo$active.
     - EnderSkullRenderer.{extractRenderState,submit}: null-guard Minecraft.getInstance().player,
       remove per-frame client level.setBlock(...) chunk-remesh mutation (update renderState.transformation instead),
       and copy active flag via renderState.oalgo$active.
  3. CC-Suite-26.4.jar:
     - AdvancedPeripherals FluidUtil.getHandlerFromDirection: query neighbor with dir.getOpposite().
     - AdvancedPeripherals ChemicalUtil.getHandlerFromDirection: query neighbor with dir.getOpposite().
  4. productivebees-26.4-13.13.0.jar:
     - BottlerBlockEntity.tickFluidTank: use mutable ItemAccess.forHandlerIndex(VanillaContainerWrapper.ofUncached(...))
       so empty buckets can swap to filled buckets, wrap ResourceHandlerUtil.moveFirst in Transaction.openRoot(),
       and commit only when container is full AND slot 11 accepts the filled item (prevents fluid/item loss).
     - SolitaryNestFeature.place: preserve origin BlockPos across iterations, bound Y < level.getMaxY(),
       and guard level.ensureCanWrite(...) before reading/writing blocks.
     - GlowstoneNestFeature.{place,lambda$place$3}: guard empty positionsWithAir, recipes, and output lists.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, explicit FrameNode(F_NEW, ...),
ClassWriter.COMPUTE_MAXS (no frame recomputation), and CheckClassAdapter/BasicVerifier.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

JAR_TITANIUM = "Titanium-Suite-26.4.jar"
JAR_ENDERIO = "EnderIO-Suite-26.4.jar"
JAR_CC = "CC-Suite-26.4.jar"
JAR_PB = "productivebees-26.4-13.13.0.jar"

ALL_JARS = (JAR_TITANIUM, JAR_ENDERIO, JAR_CC, JAR_PB)

PATCH_JSON_REPLACEMENTS = {
    JAR_TITANIUM: {
        "assets/industrialforegoing/models/block/infinity_backpack_block.json": [
            (
                '"industrialforegoing:block/infinity_backpack"',
                '"industrialforegoing:item/infinity_backpack"',
            ),
        ],
        "assets/industrialforegoing/patchouli_books/industrial_foregoing/en_us/entries/tools/infinity_backpack.json": [
            (
                '"type": "industrialforegoing:dissolution"',
                '"type": "crafting"',
            ),
            (
                '"recipe": "industrialforegoing:dissolution_chamber/infinity_backpack"',
                '"recipe": "industrialforegoing:infinity_backpack"',
            ),
        ],
        "assets/industrialforegoing/patchouli_books/industrial_foregoing/ja_jp/entries/tools/infinity_backpack.json": [
            (
                '"type": "industrialforegoing:dissolution"',
                '"type": "crafting"',
            ),
            (
                '"recipe": "industrialforegoing:dissolution_chamber/infinity_backpack"',
                '"recipe": "industrialforegoing:infinity_backpack"',
            ),
        ],
    },
    JAR_PB: {
        "assets/productivebees/models/block/comb/ghostly.json": [
            (
                '    "render_type": "translucent",\r\n    "textures": {\r\n        "all": "productivebees:block/comb/ghostly"\r\n    },\r\n    "render_type": "translucent"',
                '    "render_type": "translucent",\r\n    "textures": {\r\n        "all": "productivebees:block/comb/ghostly"\r\n    }',
            ),
        ],
    },
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class Slice31AsmPatcher implements Opcodes {
    private static final String MODE_CHECK = "check";
    private static final String MODE_APPLY = "apply";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            throw new IllegalArgumentException("Usage: <check|apply> <kind> <inDir> [outDir]");
        }
        String mode = args[0];
        String kind = args[1];
        Path inDir = Paths.get(args[2]);
        Path outDir = args.length >= 4 ? Paths.get(args[3]) : null;

        Map<String, byte[]> results = new LinkedHashMap<>();
        int pending = 0;

        switch (kind) {
            case "titanium":
                pending += process(inDir, outDir, mode, results,
                        "com/hrznstudio/titanium/client/screen/addon/FacingHandlerScreenAddon$1.class",
                        Slice31AsmPatcher::patchFacingHandler);
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/industrial/block/resourceproduction/tile/MaterialStoneWorkFactoryTile.class",
                        Slice31AsmPatcher::patchMaterialStoneWork);
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/industrial/item/infinity/ItemInfinity.class",
                        Slice31AsmPatcher::patchItemInfinity);
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack.class",
                        Slice31AsmPatcher::patchItemInfinityBackpack);
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/industrial/utils/explosion/ProcessExplosion.class",
                        Slice31AsmPatcher::patchProcessExplosion);
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/functionalstorage/client/gui/DrawerPriorityGuiAddon.class",
                        Slice31AsmPatcher::patchDrawerPriority);
                pending += process(inDir, outDir, mode, results,
                        "com/hrznstudio/titanium/client/screen/addon/TankScreenAddon.class",
                        cn -> patchMutableItemAccess(cn, "getCarriedHandler", true));
                pending += process(inDir, outDir, mode, results,
                        "com/hrznstudio/titanium/component/bundle/TankInteractionBundle.class",
                        cn -> patchMutableItemAccess(cn, "getOutputStack", false));
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/industrial/mixin/FungusBlockMixin.class",
                        cn -> patchBlockStateIsObjectMixin(cn, "allowBonemealOnHydroponicBed", "blockstate", "belowState"));
                pending += process(inDir, outDir, mode, results,
                        "com/buuz135/industrial/mixin/HugeFungusFeatureMixin.class",
                        cn -> patchBlockStateIsObjectMixin(cn, "allowPlacementOnHydroponicBed", null, null));
                break;
            case "enderio":
                pending += process(inDir, outDir, mode, results,
                        "com/enderio/enderio/client/content/misc_blocks/EnderSkullRenderer$EnderSkullBlockRenderState.class",
                        Slice31AsmPatcher::patchEnderSkullState);
                pending += process(inDir, outDir, mode, results,
                        "com/enderio/enderio/client/content/misc_blocks/EnderSkullRenderer.class",
                        Slice31AsmPatcher::patchEnderSkullRenderer);
                break;
            case "cc":
                pending += process(inDir, outDir, mode, results,
                        "de/srendi/advancedperipherals/common/util/inventory/FluidUtil.class",
                        cn -> patchGetHandlerOpposite(cn, "de/srendi/advancedperipherals/common/util/inventory/FluidUtil"));
                pending += process(inDir, outDir, mode, results,
                        "de/srendi/advancedperipherals/common/util/inventory/ChemicalUtil.class",
                        cn -> patchGetHandlerOpposite(cn, "de/srendi/advancedperipherals/common/util/inventory/ChemicalUtil"));
                break;
            case "productivebees":
                pending += process(inDir, outDir, mode, results,
                        "cy/jdkdigital/productivebees/common/block/entity/BottlerBlockEntity.class",
                        Slice31AsmPatcher::patchBottler);
                pending += process(inDir, outDir, mode, results,
                        "cy/jdkdigital/productivebees/gen/feature/SolitaryNestFeature.class",
                        Slice31AsmPatcher::patchSolitaryNest);
                pending += process(inDir, outDir, mode, results,
                        "cy/jdkdigital/productivebees/gen/feature/GlowstoneNestFeature.class",
                        Slice31AsmPatcher::patchGlowstoneNest);
                break;
            default:
                throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if (MODE_CHECK.equals(mode)) {
            System.out.println("PENDING=" + pending);
            if (pending != 0) {
                System.exit(2);
            }
        } else {
            System.out.println("PATCHED=" + results.size());
        }
    }

    @FunctionalInterface
    interface Transform {
        boolean apply(ClassNode cn);
    }

    private static int process(Path inDir, Path outDir, String mode, Map<String, byte[]> results,
                               String entry, Transform tx) throws Exception {
        Path p = inDir.resolve(entry);
        byte[] orig = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = tx.apply(cn);
        if (!changed) {
            return 0;
        }
        if (MODE_CHECK.equals(mode)) {
            System.out.println("UNPATCHED: " + entry);
            return 1;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(entry, out);
        Path target = outDir.resolve(entry);
        Files.createDirectories(target.getParent());
        Files.write(target, out);
        results.put(entry, out);
        System.out.println("OK: " + entry + " (" + orig.length + " -> " + out.length + ")");
        return 1;
    }

    private static void verifyBytes(String entry, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + cn.name + "." + mn.name + mn.desc, e);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n.getOpcode() == -1)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n.getOpcode() == -1)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    // 1a. FacingHandlerScreenAddon$1.mouseClicked(DDI)Z: mouse == 0 -> mouse == 1 (SDL3 Left click)
    private static boolean patchFacingHandler(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(DDI)Z");
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 5) {
                AbstractInsnNode n1 = nextReal(vi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == ICONST_1 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE) {
                    return false; // already patched
                }
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    AbstractInsnNode nAfter = nextReal(ji);
                    AbstractInsnNode nAfter2 = nAfter == null ? null : nextReal(nAfter);
                    if (nAfter != null && nAfter.getOpcode() == ICONST_1
                            && nAfter2 instanceof JumpInsnNode g && g.getOpcode() == GOTO) {
                        mn.instructions.set(ji, new JumpInsnNode(IF_ICMPNE, ji.label));
                        mn.instructions.insert(vi, new InsnNode(ICONST_1));
                        return true;
                    }
                }
            }
        }
        throw new IllegalStateException("Pattern not found in FacingHandlerScreenAddon$1.mouseClicked");
    }

    // 1b. MaterialStoneWorkFactoryTile.lambda$new$0: button == 0 -> button == 1 (SDL3 Left click)
    private static boolean patchMaterialStoneWork(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$new$0", "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/nbt/CompoundTag;)V");
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 3) {
                AbstractInsnNode n1 = nextReal(vi);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == ICONST_1 && n2 instanceof JumpInsnNode ji && ji.getOpcode() == IF_ICMPNE) {
                    return false;
                }
                if (n1 instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                    mn.instructions.insert(vi, new InsnNode(ICONST_1));
                    mn.instructions.set(ji, new JumpInsnNode(IF_ICMPNE, ji.label));
                    return true;
                }
            }
        }
        throw new IllegalStateException("Pattern not found in MaterialStoneWorkFactoryTile.lambda$new$0");
    }

    // 1c/1d. Replace <GETFIELD/GETSTATIC count:I>, ICONST_1, ILOAD 2, ICONST_1, IADD, IDIV, IMUL
    //        with <GETFIELD/GETSTATIC count:I>, I2D, DCONST_1, ILOAD 2, ICONST_1, IADD, I2D, DDIV, DMUL, D2I
    private static int replaceIntDivFuel(MethodNode mn, int fieldOp, String owner, String fieldName) {
        int replaced = 0;
        int already = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == fieldOp
                    && fi.owner.equals(owner) && fi.name.equals(fieldName) && fi.desc.equals("I")) {
                AbstractInsnNode a1 = nextReal(fi);
                AbstractInsnNode a2 = a1 == null ? null : nextReal(a1);
                AbstractInsnNode a3 = a2 == null ? null : nextReal(a2);
                AbstractInsnNode a4 = a3 == null ? null : nextReal(a3);
                AbstractInsnNode a5 = a4 == null ? null : nextReal(a4);
                AbstractInsnNode a6 = a5 == null ? null : nextReal(a5);
                if (a1 != null && a1.getOpcode() == I2D
                        && a2 != null && a2.getOpcode() == DCONST_1
                        && a3 instanceof VarInsnNode v && v.getOpcode() == ILOAD && v.var == 2
                        && a4 != null && a4.getOpcode() == ICONST_1
                        && a5 != null && a5.getOpcode() == IADD
                        && a6 != null && a6.getOpcode() == I2D) {
                    already++;
                    continue;
                }
                if (a1 != null && a1.getOpcode() == ICONST_1
                        && a2 instanceof VarInsnNode v && v.getOpcode() == ILOAD && v.var == 2
                        && a3 != null && a3.getOpcode() == ICONST_1
                        && a4 != null && a4.getOpcode() == IADD
                        && a5 != null && a5.getOpcode() == IDIV
                        && a6 != null && a6.getOpcode() == IMUL) {
                    InsnNode dmul = new InsnNode(DMUL);
                    mn.instructions.insert(fi, new InsnNode(I2D));
                    mn.instructions.set(a1, new InsnNode(DCONST_1));
                    mn.instructions.insert(a4, new InsnNode(I2D));
                    mn.instructions.set(a5, new InsnNode(DDIV));
                    mn.instructions.set(a6, dmul);
                    mn.instructions.insert(dmul, new InsnNode(D2I));
                    replaced++;
                }
            }
        }
        if (replaced == 0 && already == 0) {
            throw new IllegalStateException("Fuel int-div pattern not found in " + owner + "." + mn.name);
        }
        return replaced;
    }

    private static boolean patchItemInfinity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "consumeFuel", "(Lnet/minecraft/world/item/ItemStack;)V");
        int n = replaceIntDivFuel(mn, GETFIELD, "com/buuz135/industrial/item/infinity/ItemInfinity", "biofuelConsumption");
        return n > 0;
    }

    private static boolean patchItemInfinityBackpack(ClassNode cn) {
        String owner = "com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack";
        int n = 0;
        n += replaceIntDivFuel(findMethod(cn, "enoughFuel", "(Lnet/minecraft/world/item/ItemStack;)Z"), GETSTATIC, owner, "FUEL_CONSUMPTION");
        n += replaceIntDivFuel(findMethod(cn, "consumeFuel", "(Lnet/minecraft/world/item/ItemStack;)V"), GETSTATIC, owner, "FUEL_CONSUMPTION");
        return n > 0;
    }

    // 1e. ProcessExplosion.detonate: execute entity-damage runnable on server thread
    private static boolean patchProcessExplosion(ClassNode cn) {
        String helperName = "oalgo$runOnServer";
        String helperDesc = "(Lnet/minecraft/server/MinecraftServer;Ljava/lang/Runnable;)V";
        if (hasMethod(cn, helperName, helperDesc)) {
            return false;
        }
        MethodNode mn = findMethod(cn, "detonate", "()Z");
        boolean replaced = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/lang/Thread")) {
                AbstractInsnNode dup = nextReal(ti);
                AbstractInsnNode aload0 = dup == null ? null : nextReal(dup);
                AbstractInsnNode aload3 = aload0 == null ? null : nextReal(aload0);
                AbstractInsnNode indy = aload3 == null ? null : nextReal(aload3);
                AbstractInsnNode init = indy == null ? null : nextReal(indy);
                AbstractInsnNode start = init == null ? null : nextReal(init);
                if (dup != null && dup.getOpcode() == DUP
                        && aload0 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                        && aload3 instanceof VarInsnNode v3 && v3.getOpcode() == ALOAD && v3.var == 3
                        && indy instanceof InvokeDynamicInsnNode idy && idy.name.equals("run")
                        && init instanceof MethodInsnNode miInit && miInit.owner.equals("java/lang/Thread") && miInit.name.equals("<init>")
                        && start instanceof MethodInsnNode miStart && miStart.owner.equals("java/lang/Thread") && miStart.name.equals("start")) {
                    mn.instructions.set(ti, new VarInsnNode(ALOAD, 0));
                    mn.instructions.set(dup, new FieldInsnNode(GETFIELD, cn.name, "server", "Lnet/minecraft/server/MinecraftServer;"));
                    mn.instructions.remove(init);
                    mn.instructions.set(start, new MethodInsnNode(INVOKESTATIC, cn.name, helperName, helperDesc, false));
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("new Thread(...).start() pattern not found in ProcessExplosion.detonate");
        }
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lRunNow = new LabelNode();
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(IFNULL, lRunNow));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "isSameThread", "()Z", false));
        helper.instructions.add(new JumpInsnNode(IFNE, lRunNow));
        helper.instructions.add(new VarInsnNode(ALOAD, 0));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "execute", "(Ljava/lang/Runnable;)V", false));
        helper.instructions.add(new InsnNode(RETURN));
        helper.instructions.add(lRunNow);
        helper.instructions.add(new FrameNode(F_NEW, 2, new Object[]{"net/minecraft/server/MinecraftServer", "java/lang/Runnable"}, 0, new Object[]{}));
        helper.instructions.add(new VarInsnNode(ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
        helper.instructions.add(new InsnNode(RETURN));
        cn.methods.add(helper);
        return true;
    }

    // 1f. DrawerPriorityGuiAddon.onPriorityChanged(String)V: guard NumberFormatException
    private static boolean patchDrawerPriority(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onPriorityChanged", "(Ljava/lang/String;)V");
        if (!mn.tryCatchBlocks.isEmpty()) {
            for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
                if ("java/lang/NumberFormatException".equals(tcb.type)) {
                    return false;
                }
            }
        }
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        LabelNode lSend = new LabelNode();

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        if (mn.visibleLocalVariableAnnotations != null) {
            mn.visibleLocalVariableAnnotations.clear();
        }
        if (mn.invisibleLocalVariableAnnotations != null) {
            mn.invisibleLocalVariableAnnotations.clear();
        }
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/NumberFormatException"));

        InsnList il = mn.instructions;
        // if (value.isEmpty()) { parsed = 0; } else { try { parsed = Integer.parseInt(value); } catch (NFE) { return; } }
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lEmpty));
        il.add(lTryStart);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "parseInt", "(Ljava/lang/String;)I", false));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(GOTO, lSend));

        il.add(lEmpty);
        il.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, "java/lang/String"}, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new JumpInsnNode(GOTO, lSend));

        il.add(lCatch);
        il.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, "java/lang/String"}, 1, new Object[]{"java/lang/NumberFormatException"}));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        il.add(lSend);
        il.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, "java/lang/String", INTEGER}, 0, new Object[]{}));
        il.add(new FieldInsnNode(GETSTATIC, "com/buuz135/functionalstorage/FunctionalStorage", "NETWORK", "Lcom/hrznstudio/titanium/network/NetworkHandler;"));
        il.add(new TypeInsnNode(NEW, "com/buuz135/functionalstorage/network/DrawerPriorityMessage"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "pos", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/BlockPos"));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, "com/buuz135/functionalstorage/network/DrawerPriorityMessage", "<init>", "(Lnet/minecraft/core/BlockPos;I)V", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "com/hrznstudio/titanium/network/NetworkHandler", "sendToServer", "(Lcom/hrznstudio/titanium/network/Message;)V", false));
        il.add(new InsnNode(RETURN));
        return true;
    }

    // 2a. EnderSkullBlockRenderState: add public boolean oalgo$active
    private static boolean patchEnderSkullState(ClassNode cn) {
        if (hasField(cn, "oalgo$active", "Z")) {
            return false;
        }
        cn.fields.add(new FieldNode(ACC_PUBLIC, "oalgo$active", "Z", null, null));
        return true;
    }

    // 2b. EnderSkullRenderer: null-guard player, remove client level.setBlock, isolate active via renderState.oalgo$active
    private static boolean patchEnderSkullRenderer(ClassNode cn) {
        String stateCls = "com/enderio/enderio/client/content/misc_blocks/EnderSkullRenderer$EnderSkullBlockRenderState";
        String modelCls = "com/enderio/enderio/client/content/misc_blocks/EnderSkullRenderer$EnderSkullModel";
        MethodNode mExtract = findMethod(cn, "extractRenderState",
                "(Lcom/enderio/enderio/foundation/block/entity/EnderSkullBlockEntity;" +
                "L" + stateCls + ";FLnet/minecraft/world/phys/Vec3;" +
                "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        MethodNode mSubmit = findMethod(cn, "submit",
                "(L" + stateCls + ";Lcom/mojang/blaze3d/vertex/PoseStack;" +
                "Lnet/minecraft/client/renderer/SubmitNodeCollector;" +
                "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V");

        // Idempotency check
        for (AbstractInsnNode insn = mExtract.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.name.equals("oalgo$active")) {
                return false;
            }
        }

        // Rewrite extractRenderState cleanly:
        // Replace:
        //  (a) player = mc.player; -> set renderState.oalgo$active = false; if (player == null) goto lEnd;
        //  (b) this.skullmodelbase.active = false/true -> renderState.oalgo$active = false/true
        //  (c) player.level().setBlock(...) -> renderState.transformation = SkullBlockRenderer.TRANSFORMATIONS.freeTransformations(rotation)
        AbstractInsnNode playerStore = null;
        for (AbstractInsnNode insn = mExtract.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("player")) {
                AbstractInsnNode next = nextReal(fi);
                if (next instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 9) {
                    playerStore = vi;
                    break;
                }
            }
        }
        if (playerStore == null) {
            throw new IllegalStateException("Could not locate playerStore in EnderSkullRenderer.extractRenderState");
        }

        // First find and replace both putfield EnderSkullModel.active with putfield stateCls.oalgo$active
        int activeReplaced = 0;
        for (AbstractInsnNode insn = mExtract.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof FieldInsnNode fi && fi.owner.equals(modelCls) && fi.name.equals("active") && fi.desc.equals("Z")) {
                // Stack before is [..., this.skullmodelbase, int(0|1)].
                // Preceding insns are: aload 0; getfield skullmodelbase; iconst_0|iconst_1; putfield active
                AbstractInsnNode pConst = prevReal(fi);
                AbstractInsnNode pGet = pConst == null ? null : prevReal(pConst);
                AbstractInsnNode pAload0 = pGet == null ? null : prevReal(pGet);
                if (pConst == null || pGet == null || pAload0 == null
                        || pGet.getOpcode() != GETFIELD || pAload0.getOpcode() != ALOAD) {
                    throw new IllegalStateException("Unexpected active putfield sequence");
                }
                mExtract.instructions.set(pAload0, new VarInsnNode(ALOAD, 2));
                mExtract.instructions.remove(pGet);
                mExtract.instructions.set(fi, new FieldInsnNode(PUTFIELD, stateCls, "oalgo$active", "Z"));
                activeReplaced++;
            }
            insn = next;
        }
        if (activeReplaced != 2) {
            throw new IllegalStateException("Expected 2 active putfields, replaced " + activeReplaced);
        }

        // Remove player.level().setBlock(...) and replace with renderState.transformation = SkullBlockRenderer.TRANSFORMATIONS.freeTransformations(rotation)
        boolean setBlockReplaced = false;
        for (AbstractInsnNode insn = mExtract.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level") && mi.name.equals("setBlock")) {
                // Walk backwards to `aload 9` starting the setBlock call
                AbstractInsnNode start = insn;
                while (start != null) {
                    if (start instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 9) {
                        break;
                    }
                    start = start.getPrevious();
                }
                AbstractInsnNode pop = nextReal(insn);
                if (start == null || pop == null || pop.getOpcode() != POP) {
                    throw new IllegalStateException("Unexpected setBlock sequence in EnderSkullRenderer");
                }
                // Remove [start .. pop] and insert renderState.transformation = freeTransformations(iload 13)
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(ALOAD, 2));
                repl.add(new FieldInsnNode(GETSTATIC, "net/minecraft/client/renderer/blockentity/SkullBlockRenderer",
                        "TRANSFORMATIONS", "Lnet/minecraft/client/renderer/blockentity/WallAndGroundTransformations;"));
                repl.add(new VarInsnNode(ILOAD, 13));
                repl.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/renderer/blockentity/WallAndGroundTransformations",
                        "freeTransformations", "(I)Ljava/lang/Object;", false));
                repl.add(new TypeInsnNode(CHECKCAST, "com/mojang/math/Transformation"));
                repl.add(new FieldInsnNode(PUTFIELD, stateCls, "transformation", "Lcom/mojang/math/Transformation;"));
                mExtract.instructions.insertBefore(start, repl);
                AbstractInsnNode cur = start;
                while (cur != pop) {
                    AbstractInsnNode nx = cur.getNext();
                    mExtract.instructions.remove(cur);
                    cur = nx;
                }
                mExtract.instructions.remove(pop);
                setBlockReplaced = true;
                break;
            }
        }
        if (!setBlockReplaced) {
            throw new IllegalStateException("Level.setBlock not found in EnderSkullRenderer.extractRenderState");
        }

        // Insert `renderState.oalgo$active = false; if (player == null) goto lEnd;` after playerStore
        LabelNode lHasPlayer = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new InsnNode(ICONST_0));
        guard.add(new FieldInsnNode(PUTFIELD, stateCls, "oalgo$active", "Z"));
        guard.add(new VarInsnNode(ALOAD, 9));
        guard.add(new JumpInsnNode(IFNONNULL, lHasPlayer));
        guard.add(new FieldInsnNode(GETSTATIC, "com/enderio/enderio/content/misc_blocks/skull/EnderSkullBlock$EIOSkulls",
                "ENDERMAN", "Lcom/enderio/enderio/content/misc_blocks/skull/EnderSkullBlock$EIOSkulls;"));
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new InsnNode(SWAP));
        guard.add(new FieldInsnNode(PUTFIELD, stateCls, "skullType", "Lnet/minecraft/world/level/block/SkullBlock$Type;"));
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new FieldInsnNode(GETSTATIC, cn.name, "RENDERTYPE", "Lnet/minecraft/client/renderer/rendertype/RenderType;"));
        guard.add(new FieldInsnNode(PUTFIELD, stateCls, "renderType", "Lnet/minecraft/client/renderer/rendertype/RenderType;"));
        guard.add(new InsnNode(RETURN));
        guard.add(lHasPlayer);
        guard.add(new FrameNode(F_NEW, 10, new Object[]{
                cn.name,
                "com/enderio/enderio/foundation/block/entity/EnderSkullBlockEntity",
                stateCls,
                FLOAT,
                "net/minecraft/world/phys/Vec3",
                "net/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay",
                "net/minecraft/world/level/block/state/BlockState",
                FLOAT,
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/client/player/LocalPlayer"
        }, 0, new Object[]{}));
        mExtract.instructions.insert(playerStore, guard);

        // Update submit(...): null-guard mc.player before getRandom(), and set this.skullmodelbase.active = renderState.oalgo$active before submitSkull
        boolean submitPlayerGuarded = false;
        boolean submitActiveSet = false;
        for (AbstractInsnNode insn = mSubmit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (!submitPlayerGuarded && insn instanceof FieldInsnNode fi
                    && fi.owner.equals("net/minecraft/client/Minecraft") && fi.name.equals("player")) {
                AbstractInsnNode prev = prevReal(fi); // invokestatic getInstance
                AbstractInsnNode next = nextReal(fi); // invokevirtual getRandom
                if (prev != null && next != null) {
                    // Find target label of `ifle 74` before prev
                    AbstractInsnNode scan = prev;
                    LabelNode skipShake = null;
                    while (scan != null) {
                        if (scan instanceof JumpInsnNode ji && ji.getOpcode() == IFLE) {
                            skipShake = ji.label;
                            break;
                        }
                        scan = scan.getPrevious();
                    }
                    if (skipShake == null) {
                        throw new IllegalStateException("Could not locate skipShake label in EnderSkullRenderer.submit");
                    }
                    InsnList pGuard = new InsnList();
                    pGuard.add(new InsnNode(DUP));
                    pGuard.add(new JumpInsnNode(IFNULL, skipShake));
                    // Wait: if NULL, stack still has [null] -> need POP! Use a clean trampoline label.
                    pGuard.clear();
                    LabelNode lNull = new LabelNode();
                    LabelNode lOk = new LabelNode();
                    pGuard.add(new InsnNode(DUP));
                    pGuard.add(new JumpInsnNode(IFNULL, lNull));
                    pGuard.add(new JumpInsnNode(GOTO, lOk));
                    pGuard.add(lNull);
                    pGuard.add(new FrameNode(F_NEW, 6, new Object[]{
                            cn.name, stateCls, "com/mojang/blaze3d/vertex/PoseStack",
                            "net/minecraft/client/renderer/SubmitNodeCollector",
                            "net/minecraft/client/renderer/state/level/CameraRenderState",
                            "com/mojang/math/Transformation"
                    }, 1, new Object[]{"net/minecraft/client/player/LocalPlayer"}));
                    pGuard.add(new InsnNode(POP));
                    pGuard.add(new JumpInsnNode(GOTO, skipShake));
                    pGuard.add(lOk);
                    pGuard.add(new FrameNode(F_NEW, 6, new Object[]{
                            cn.name, stateCls, "com/mojang/blaze3d/vertex/PoseStack",
                            "net/minecraft/client/renderer/SubmitNodeCollector",
                            "net/minecraft/client/renderer/state/level/CameraRenderState",
                            "com/mojang/math/Transformation"
                    }, 1, new Object[]{"net/minecraft/client/player/LocalPlayer"}));
                    mSubmit.instructions.insert(fi, pGuard);
                    submitPlayerGuarded = true;
                }
            }
            if (!submitActiveSet && insn instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/client/renderer/blockentity/SkullBlockRenderer") && mi.name.equals("submitSkull")) {
                // Find the `aload 1` starting submitSkull's argument list
                AbstractInsnNode callStart = mi;
                for (int k = 0; k < 20 && callStart != null; k++) {
                    if (callStart instanceof MethodInsnNode prevMi && prevMi.name.equals("mulPose")) {
                        callStart = callStart.getNext();
                        break;
                    }
                    callStart = callStart.getPrevious();
                }
                if (callStart == null) {
                    throw new IllegalStateException("Could not locate callStart before submitSkull");
                }
                InsnList setAct = new InsnList();
                setAct.add(new VarInsnNode(ALOAD, 0));
                setAct.add(new FieldInsnNode(GETFIELD, cn.name, "skullmodelbase", "L" + modelCls + ";"));
                setAct.add(new VarInsnNode(ALOAD, 1));
                setAct.add(new FieldInsnNode(GETFIELD, stateCls, "oalgo$active", "Z"));
                setAct.add(new FieldInsnNode(PUTFIELD, modelCls, "active", "Z"));
                mSubmit.instructions.insertBefore(callStart, setAct);
                submitActiveSet = true;
                break;
            }
        }
        if (!submitPlayerGuarded || !submitActiveSet) {
            throw new IllegalStateException("Failed to patch EnderSkullRenderer.submit");
        }
        return true;
    }

    // 3. AdvancedPeripherals FluidUtil / ChemicalUtil getHandlerFromDirection: var3 -> var3.getOpposite()
    private static boolean patchGetHandlerOpposite(ClassNode cn, String owner) {
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getHandlerFromDirection")) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing getHandlerFromDirection in " + owner);
        }
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.owner.equals(owner) && mi.name.equals("extractHandler")) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof MethodInsnNode pm && pm.owner.equals("net/minecraft/core/Direction") && pm.name.equals("getOpposite")) {
                    return false; // already patched
                }
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 3) {
                    mn.instructions.insert(vi, new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/Direction",
                            "getOpposite", "()Lnet/minecraft/core/Direction;", false));
                    return true;
                }
                throw new IllegalStateException("Unexpected arg before extractHandler in " + owner);
            }
        }
        throw new IllegalStateException("extractHandler call not found in " + owner);
    }

    private static boolean patchBlockStateIsObjectMixin(ClassNode cn, String methodName, String oldLocal, String newLocal) {
        String oldTarget = "Lnet/minecraft/world/level/block/state/BlockState;is(Lnet/minecraft/world/level/block/Block;)Z";
        String newTarget = "Lnet/minecraft/world/level/block/state/BlockState;is(Ljava/lang/Object;)Z";
        String oldParam = "Lnet/minecraft/world/level/block/Block;";
        String newParam = "Ljava/lang/Object;";
        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(methodName)) {
                mn = m;
                break;
            }
        }
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + methodName);
        }
        boolean changed = false;
        if (mn.desc.contains(oldParam)) {
            mn.desc = mn.desc.replaceFirst("Lnet/minecraft/world/level/block/Block;", newParam);
            changed = true;
        }
        if (mn.signature != null && mn.signature.contains(oldParam)) {
            mn.signature = mn.signature.replaceFirst("Lnet/minecraft/world/level/block/Block;", newParam);
            changed = true;
        }
        if (mn.localVariables != null) {
            for (LocalVariableNode lv : mn.localVariables) {
                if (lv.index == 2 && lv.desc.equals(oldParam)) {
                    lv.desc = newParam;
                    changed = true;
                }
            }
        }
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FrameNode fn && fn.local != null && fn.local.size() > 2
                    && "net/minecraft/world/level/block/Block".equals(fn.local.get(2))) {
                fn.local.set(2, "java/lang/Object");
                changed = true;
            }
        }
        if (mn.visibleAnnotations != null) {
            for (AnnotationNode an : mn.visibleAnnotations) {
                if ("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;".equals(an.desc) && an.values != null) {
                    for (int i = 0; i < an.values.size() - 1; i += 2) {
                        if ("at".equals(an.values.get(i))) {
                            Object atVal = an.values.get(i + 1);
                            List<AnnotationNode> atNodes = new ArrayList<>();
                            if (atVal instanceof AnnotationNode singleAt) {
                                atNodes.add(singleAt);
                            } else if (atVal instanceof List<?> listAt) {
                                for (Object o : listAt) {
                                    if (o instanceof AnnotationNode a) atNodes.add(a);
                                }
                            }
                            for (AnnotationNode atNode : atNodes) {
                                if (atNode.values == null) continue;
                                for (int j = 0; j < atNode.values.size() - 1; j += 2) {
                                    if ("target".equals(atNode.values.get(j)) && oldTarget.equals(atNode.values.get(j + 1))) {
                                        atNode.values.set(j + 1, newTarget);
                                        changed = true;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if (oldLocal != null && newLocal != null && mn.invisibleParameterAnnotations != null) {
            for (List<AnnotationNode> list : mn.invisibleParameterAnnotations) {
                if (list == null) continue;
                for (AnnotationNode an : list) {
                    if ("Lcom/llamalad7/mixinextras/sugar/Local;".equals(an.desc) && an.values != null) {
                        for (int i = 0; i < an.values.size() - 1; i += 2) {
                            if ("name".equals(an.values.get(i)) && oldLocal.equals(an.values.get(i + 1))) {
                                an.values.set(i + 1, newLocal);
                                changed = true;
                            }
                        }
                    }
                }
            }
        }
        return changed;
    }

    private static void addMutableStackHelper(ClassNode cn, boolean copyStack) {
        String name = "oalgo$mutableStack";
        String desc = "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;";
        if (hasMethod(cn, name, desc)) return;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, name, desc, null, null);
        InsnList hi = h.instructions;
        hi.add(new TypeInsnNode(NEW, "net/minecraft/world/SimpleContainer"));
        hi.add(new InsnNode(DUP));
        hi.add(new InsnNode(ICONST_1));
        hi.add(new TypeInsnNode(ANEWARRAY, "net/minecraft/world/item/ItemStack"));
        hi.add(new InsnNode(DUP));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new VarInsnNode(ALOAD, 0));
        if (copyStack) {
            hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                    "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        }
        hi.add(new InsnNode(AASTORE));
        hi.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/SimpleContainer",
                "<init>", "([Lnet/minecraft/world/item/ItemStack;)V", false));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/item/VanillaContainerWrapper",
                "ofUncached", "(Lnet/minecraft/world/Container;)Lnet/neoforged/neoforge/transfer/ResourceHandler;", false));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/access/ItemAccess",
                "forHandlerIndex", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;I)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", true));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
    }

    private static boolean patchMutableItemAccess(ClassNode cn, String methodName, boolean copyStack) {
        String helperName = "oalgo$mutableStack";
        String helperDesc = "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;";
        if (hasMethod(cn, helperName, helperDesc)) {
            return false;
        }
        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(methodName)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + methodName);
        }
        boolean replaced = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.name.equals("forStack")
                    && (mi.owner.equals("com/hrznstudio/titanium/util/OalgoEmptyItemAccess")
                        || mi.owner.equals("net/neoforged/neoforge/transfer/access/ItemAccess"))) {
                target.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, helperName, helperDesc, false));
                replaced = true;
            }
        }
        if (!replaced) {
            throw new IllegalStateException("forStack call not found in " + cn.name + "." + methodName);
        }
        addMutableStackHelper(cn, copyStack);
        return true;
    }

    // 4a. ProductiveBees BottlerBlockEntity.tickFluidTank: mutable ItemAccess + transactional container fill + output space check
    private static boolean patchBottler(ClassNode cn) {
        String helperName = "oalgo$fillFluidContainer";
        String helperDesc = "(" +
                "Lcy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$SingleFluidTank;" +
                "Lcy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$BlockEntityItemStackHandler;" +
                "Lnet/neoforged/neoforge/fluids/FluidStack;" +
                "Lnet/neoforged/neoforge/transfer/access/ItemAccess;" +
                "Lnet/neoforged/neoforge/transfer/ResourceHandler;" +
                "Ljava/util/function/Predicate;)V";
        if (hasMethod(cn, helperName, helperDesc)) {
            return false;
        }
        MethodNode mn = findMethod(cn, "tickFluidTank",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;" +
                "Lnet/minecraft/world/level/block/state/BlockState;" +
                "Lcy/jdkdigital/productivelib/common/block/entity/FluidTankBlockEntity;)V");
        // Replace ItemAccess.forStack(...) with oalgo$mutableStack(...) so bucket item swaps succeed
        boolean swappedAccess = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && mi.owner.equals("net/neoforged/neoforge/transfer/access/ItemAccess") && mi.name.equals("forStack")) {
                mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$mutableStack",
                        "(Lnet/minecraft/world/item/ItemStack;)Lnet/neoforged/neoforge/transfer/access/ItemAccess;", false));
                swappedAccess = true;
                break;
            }
        }
        if (!swappedAccess) {
            throw new IllegalStateException("ItemAccess.forStack not found in BottlerBlockEntity.tickFluidTank");
        }
        addMutableStackHelper(cn, false);

        // Locate invokedynamic predicate passed into ResourceHandlerUtil.moveFirst
        InvokeDynamicInsnNode predIndy = null;
        AbstractInsnNode callStart = null;
        AbstractInsnNode callEnd = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/neoforge/transfer/ResourceHandlerUtil")
                    && mi.name.equals("moveFirst")) {
                AbstractInsnNode p = prevReal(mi); // aconst_null
                AbstractInsnNode p2 = p == null ? null : prevReal(p); // ldc MAX_VALUE
                AbstractInsnNode p3 = p2 == null ? null : prevReal(p2); // invokedynamic predicate
                if (p3 instanceof InvokeDynamicInsnNode idy) {
                    predIndy = idy;
                }
                // Walk back to `aload 0; getfield fluidHandler`
                AbstractInsnNode s = p3;
                while (s != null) {
                    if (s instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD && fi.name.equals("fluidHandler")) {
                        callStart = prevReal(fi);
                        break;
                    }
                    s = s.getPrevious();
                }
                // Walk forward to the RETURN at end of method
                AbstractInsnNode e = mi;
                while (e != null) {
                    if (e.getOpcode() == RETURN) {
                        callEnd = e;
                        break;
                    }
                    e = e.getNext();
                }
                break;
            }
        }
        if (predIndy == null || callStart == null || callEnd == null) {
            throw new IllegalStateException("Could not locate moveFirst fallback block in BottlerBlockEntity.tickFluidTank");
        }
        // Build replacement call before callStart and delete [callStart .. callEnd) keeping RETURN
        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new FieldInsnNode(GETFIELD, cn.name, "fluidHandler",
                "Lcy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$SingleFluidTank;"));
        call.add(new VarInsnNode(ALOAD, 7));
        call.add(new VarInsnNode(ALOAD, 5));
        call.add(new VarInsnNode(ALOAD, 11));
        call.add(new VarInsnNode(ALOAD, 12));
        call.add(new InvokeDynamicInsnNode(predIndy.name, predIndy.desc, predIndy.bsm, predIndy.bsmArgs));
        call.add(new MethodInsnNode(INVOKESTATIC, cn.name, helperName, helperDesc, false));
        // Collect all labels in [callStart .. callEnd) first so redirecting cannot loop
        Set<LabelNode> deadLabels = new HashSet<>();
        for (AbstractInsnNode scan = callStart; scan != callEnd; scan = scan.getNext()) {
            if (scan instanceof LabelNode ln) {
                deadLabels.add(ln);
            }
        }
        boolean needsRetLabel = false;
        LabelNode lRet = new LabelNode();
        for (AbstractInsnNode q = mn.instructions.getFirst(); q != null; q = q.getNext()) {
            if (q instanceof JumpInsnNode ji && deadLabels.contains(ji.label)) {
                ji.label = lRet;
                needsRetLabel = true;
            }
        }
        AbstractInsnNode cur = callStart;
        while (cur != callEnd) {
            AbstractInsnNode nx = cur.getNext();
            mRemove(mn, cur);
            cur = nx;
        }
        mn.instructions.insertBefore(callEnd, call);
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        if (mn.visibleLocalVariableAnnotations != null) {
            mn.visibleLocalVariableAnnotations.clear();
        }
        if (mn.invisibleLocalVariableAnnotations != null) {
            mn.invisibleLocalVariableAnnotations.clear();
        }
        if (needsRetLabel) {
            mn.instructions.insertBefore(callEnd, lRet);
            mn.instructions.insertBefore(callEnd, new FrameNode(F_NEW, 6, new Object[]{
                    cn.name,
                    "net/minecraft/world/level/Level",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/block/state/BlockState",
                    "cy/jdkdigital/productivelib/common/block/entity/FluidTankBlockEntity",
                    "net/neoforged/neoforge/fluids/FluidStack"
            }, 0, new Object[]{}));
        }

        // Also note: keep original `if (fluidStack.getAmount() >= 0 ...)` jump targets intact — those jumped to `callEnd` (bci 402)!
        // Ensure there's a valid FrameNode on any pre-existing label at callEnd (it's already on the original bci 402 label before callEnd!).

        // Build helper method:
        // try (Transaction tx = Transaction.openRoot()) {
        //   ResourceStack moved = ResourceHandlerUtil.moveFirst(tank, itemFluidHandler, pred, Integer.MAX_VALUE, tx);
        //   if (moved != null && moved.amount() > 0) {
        //     FluidStack remaining = FluidUtil.getStack(itemFluidHandler, 0);
        //     ItemStack filled = itemAccess.getResource().toStack(1);
        //     if (remaining.getAmount() >= itemFluidHandler.getCapacityAsInt(0, FluidResource.of(fluidStack))
        //         && invHandler.insertItem(11, filled, true).isEmpty()) {
        //       tx.commit();
        //       invHandler.getStackInSlot(0).shrink(1);
        //       invHandler.insertItem(11, filled, false);
        //     }
        //   }
        // }
        String tankCls = "cy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$SingleFluidTank";
        String invCls = "cy/jdkdigital/productivelib/common/block/entity/InventoryHandlerHelper$BlockEntityItemStackHandler";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC, helperName, helperDesc, null, null);
        LabelNode lTryS = new LabelNode();
        LabelNode lTryE = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseOk = new LabelNode();
        LabelNode lCloseExS = new LabelNode();
        LabelNode lCloseExE = new LabelNode();
        LabelNode lCloseExC = new LabelNode();
        LabelNode lRethrow = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lEnd = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryS, lTryE, lCatch, null));
        h.tryCatchBlocks.add(new TryCatchBlockNode(lCloseExS, lCloseExE, lCloseExC, null));

        Object[] baseLocals = new Object[]{
                tankCls, invCls, "net/neoforged/neoforge/fluids/FluidStack",
                "net/neoforged/neoforge/transfer/access/ItemAccess",
                "net/neoforged/neoforge/transfer/ResourceHandler",
                "java/util/function/Predicate"
        };
        Object[] txLocals = new Object[]{
                tankCls, invCls, "net/neoforged/neoforge/fluids/FluidStack",
                "net/neoforged/neoforge/transfer/access/ItemAccess",
                "net/neoforged/neoforge/transfer/ResourceHandler",
                "java/util/function/Predicate",
                "net/neoforged/neoforge/transfer/transaction/Transaction"
        };

        InsnList hi = h.instructions;
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/transaction/Transaction",
                "openRoot", "()Lnet/neoforged/neoforge/transfer/transaction/Transaction;", false));
        hi.add(new VarInsnNode(ASTORE, 6));
        hi.add(lTryS);
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new VarInsnNode(ALOAD, 5));
        hi.add(new LdcInsnNode(Integer.MAX_VALUE));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/ResourceHandlerUtil",
                "moveFirst",
                "(Lnet/neoforged/neoforge/transfer/ResourceHandler;Lnet/neoforged/neoforge/transfer/ResourceHandler;" +
                "Ljava/util/function/Predicate;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)" +
                "Lnet/neoforged/neoforge/transfer/resource/ResourceStack;", false));
        hi.add(new VarInsnNode(ASTORE, 7));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new JumpInsnNode(IFNULL, lCloseOk));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/resource/ResourceStack", "amount", "()I", false));
        hi.add(new JumpInsnNode(IFLE, lCloseOk));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/fluid/FluidUtil",
                "getStack", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;I)Lnet/neoforged/neoforge/fluids/FluidStack;", false));
        hi.add(new VarInsnNode(ASTORE, 8));
        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/neoforge/transfer/access/ItemAccess",
                "getResource", "()Lnet/neoforged/neoforge/transfer/item/ItemResource;", true));
        hi.add(new InsnNode(ICONST_1));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/item/ItemResource",
                "toStack", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        hi.add(new VarInsnNode(ASTORE, 9));
        hi.add(new VarInsnNode(ALOAD, 8));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/fluids/FluidStack", "getAmount", "()I", false));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/neoforged/neoforge/transfer/fluid/FluidResource",
                "of", "(Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/neoforged/neoforge/transfer/fluid/FluidResource;", false));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/neoforge/transfer/ResourceHandler",
                "getCapacityAsInt", "(ILnet/neoforged/neoforge/transfer/resource/Resource;)I", true));
        hi.add(new JumpInsnNode(IF_ICMPLT, lCloseOk));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new IntInsnNode(BIPUSH, 11));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new InsnNode(ICONST_1));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, invCls, "insertItem",
                "(ILnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;", false));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(IFEQ, lCloseOk));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "commit", "()V", false));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, invCls, "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", false));
        hi.add(new InsnNode(ICONST_1));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "shrink", "(I)V", false));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new IntInsnNode(BIPUSH, 11));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, invCls, "insertItem",
                "(ILnet/minecraft/world/item/ItemStack;Z)Lnet/minecraft/world/item/ItemStack;", false));
        hi.add(new InsnNode(POP));

        hi.add(lCloseOk);
        hi.add(new FrameNode(F_NEW, txLocals.length, txLocals, 0, new Object[]{}));
        hi.add(lTryE);
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new JumpInsnNode(IFNULL, lEnd));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
        hi.add(new JumpInsnNode(GOTO, lEnd));

        hi.add(lCatch);
        hi.add(new FrameNode(F_NEW, txLocals.length, txLocals, 1, new Object[]{"java/lang/Throwable"}));
        hi.add(new VarInsnNode(ASTORE, 7));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new JumpInsnNode(IFNULL, lRethrow));
        hi.add(lCloseExS);
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/Transaction", "close", "()V", false));
        hi.add(lCloseExE);
        hi.add(new JumpInsnNode(GOTO, lRethrow));
        hi.add(lCloseExC);
        hi.add(new FrameNode(F_NEW, 8, new Object[]{
                tankCls, invCls, "net/neoforged/neoforge/fluids/FluidStack",
                "net/neoforged/neoforge/transfer/access/ItemAccess",
                "net/neoforged/neoforge/transfer/ResourceHandler",
                "java/util/function/Predicate",
                "net/neoforged/neoforge/transfer/transaction/Transaction",
                "java/lang/Throwable"
        }, 1, new Object[]{"java/lang/Throwable"}));
        hi.add(new VarInsnNode(ASTORE, 8));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new VarInsnNode(ALOAD, 8));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        hi.add(lRethrow);
        hi.add(new FrameNode(F_NEW, 8, new Object[]{
                tankCls, invCls, "net/neoforged/neoforge/fluids/FluidStack",
                "net/neoforged/neoforge/transfer/access/ItemAccess",
                "net/neoforged/neoforge/transfer/ResourceHandler",
                "java/util/function/Predicate",
                "net/neoforged/neoforge/transfer/transaction/Transaction",
                "java/lang/Throwable"
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 7));
        hi.add(new InsnNode(ATHROW));
        hi.add(lDone);
        hi.add(lEnd);
        hi.add(new FrameNode(F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        hi.add(new InsnNode(RETURN));
        cn.methods.add(h);
        return true;
    }

    private static void mRemove(MethodNode mn, AbstractInsnNode n) {
        mn.instructions.remove(n);
    }

    // 4b. ProductiveBees SolitaryNestFeature.place: preserve origin, bound Y < level.getMaxY(), ensureCanWrite
    private static boolean patchSolitaryNest(ClassNode cn) {
        MethodNode mn = findMethod(cn, "place",
                "(Lnet/minecraft/world/level/WorldGenLevel;" +
                "Lnet/minecraft/world/level/chunk/ChunkGenerator;" +
                "Lnet/minecraft/util/RandomSource;" +
                "Lnet/minecraft/core/BlockPos;)Z");
        boolean hasEnsure = false;
        MethodInsnNode badRuleTest = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.name.equals("ensureCanWrite")) {
                    hasEnsure = true;
                } else if (mi.owner.equals("net/minecraft/world/level/levelgen/structure/templatesystem/RuleTest")
                        && mi.name.equals("test")
                        && (mi.getOpcode() != INVOKEINTERFACE || !mi.itf)) {
                    badRuleTest = mi;
                }
            }
        }
        if (hasEnsure) {
            if (badRuleTest != null) {
                badRuleTest.setOpcode(INVOKEINTERFACE);
                badRuleTest.itf = true;
                return true;
            }
            return false;
        }
        // Replace place() completely with clean bounded, origin-preserving version
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        if (mn.visibleLocalVariableAnnotations != null) {
            mn.visibleLocalVariableAnnotations.clear();
        }
        if (mn.invisibleLocalVariableAnnotations != null) {
            mn.invisibleLocalVariableAnnotations.clear();
        }

        LabelNode lLoop = new LabelNode();
        LabelNode lNoConfig = new LabelNode();
        LabelNode lYLoop = new LabelNode();
        LabelNode lYCheckEmpty = new LabelNode();
        LabelNode lYStep = new LabelNode();
        LabelNode lYDone = new LabelNode();
        LabelNode lCheckOk = new LabelNode();
        LabelNode lAfterOntop = new LabelNode();
        LabelNode lAfterCheck = new LabelNode();
        LabelNode lContinue = new LabelNode();
        LabelNode lFalse = new LabelNode();

        String self = cn.name;
        String wgl = "net/minecraft/world/level/WorldGenLevel";
        String bp = "net/minecraft/core/BlockPos";
        String rs = "net/minecraft/util/RandomSource";
        String br = "net/minecraft/world/level/levelgen/feature/BlockReplacement";

        Object[] loopLocals = new Object[]{
                self, wgl, "net/minecraft/world/level/chunk/ChunkGenerator", rs, bp, "java/util/Iterator"
        };
        Object[] iterLocals = new Object[]{
                self, wgl, "net/minecraft/world/level/chunk/ChunkGenerator", rs, bp, "java/util/Iterator", br
        };
        Object[] candLocals = new Object[]{
                self, wgl, "net/minecraft/world/level/chunk/ChunkGenerator", rs, bp, "java/util/Iterator", br, bp, INTEGER
        };

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "targetStates", "Ljava/util/List;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(lLoop);
        il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lFalse));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, br));
        il.add(new VarInsnNode(ASTORE, 6));

        // config chance check (same semantics as original)
        il.add(new FieldInsnNode(GETSTATIC, "cy/jdkdigital/productivebees/ProductiveBeesConfig", "WORLD_GEN",
                "Lcy/jdkdigital/productivebees/ProductiveBeesConfig$WorldGen;"));
        il.add(new FieldInsnNode(GETFIELD, "cy/jdkdigital/productivebees/ProductiveBeesConfig$WorldGen",
                "nestConfigs", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "configKey", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFEQ, lNoConfig));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, rs, "nextFloat", "()F", true));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "configKey", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(INVOKESTATIC, "cy/jdkdigital/productivebees/ProductiveBeesConfig",
                "getNestChance", "(Ljava/lang/String;)F", false));
        il.add(new InsnNode(FCMPL));
        il.add(new JumpInsnNode(IFLE, lNoConfig));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        // BlockPos candidate = origin.south(rand.nextInt(14)).east(rand.nextInt(14));
        il.add(lNoConfig);
        il.add(new FrameNode(F_NEW, iterLocals.length, iterLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new IntInsnNode(BIPUSH, 14));
        il.add(new MethodInsnNode(INVOKEINTERFACE, rs, "nextInt", "(I)I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "south", "(I)L" + bp + ";", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new IntInsnNode(BIPUSH, 14));
        il.add(new MethodInsnNode(INVOKEINTERFACE, rs, "nextInt", "(I)I", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "east", "(I)L" + bp + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));

        // int maxY = level.getMaxY();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "getMaxY", "()I", true));
        il.add(new VarInsnNode(ISTORE, 8));

        // while (candidate.getY() < maxY && (candidate.getY() < 50 || (level.ensureCanWrite(candidate) && !level.isEmptyBlock(candidate))))
        il.add(lYLoop);
        il.add(new FrameNode(F_NEW, candLocals.length, candLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getY", "()I", false));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IF_ICMPGE, lYDone));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getY", "()I", false));
        il.add(new IntInsnNode(BIPUSH, 50));
        il.add(new JumpInsnNode(IF_ICMPLT, lYStep));
        il.add(lYCheckEmpty);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "ensureCanWrite", "(L" + bp + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lContinue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "isEmptyBlock", "(L" + bp + ";)Z", true));
        il.add(new JumpInsnNode(IFNE, lYDone));
        il.add(lYStep);
        il.add(new FrameNode(F_NEW, candLocals.length, candLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "above", "()L" + bp + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new JumpInsnNode(GOTO, lYLoop));

        il.add(lYDone);
        il.add(new FrameNode(F_NEW, candLocals.length, candLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getY", "()I", false));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IF_ICMPGE, lContinue));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "placeOntop", "Z"));
        il.add(new JumpInsnNode(IFNE, lAfterOntop));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "below", "()L" + bp + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(lAfterOntop);
        il.add(new FrameNode(F_NEW, candLocals.length, candLocals, 0, new Object[]{}));
        // BlockPos checkPos = placeOntop ? candidate.below() : candidate;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "placeOntop", "Z"));
        il.add(new JumpInsnNode(IFEQ, lCheckOk));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "below", "()L" + bp + ";", false));
        il.add(new JumpInsnNode(GOTO, lAfterCheck));
        il.add(lCheckOk);
        il.add(new FrameNode(F_NEW, candLocals.length, candLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(lAfterCheck);
        il.add(new FrameNode(F_NEW, candLocals.length, candLocals, 1, new Object[]{bp}));
        il.add(new VarInsnNode(ASTORE, 9));

        // Guard minY + ensureCanWrite on both candidate (nestPos) and checkPos
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getY", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "getMinY", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPLT, lContinue));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getY", "()I", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "getMinY", "()I", true));
        il.add(new JumpInsnNode(IF_ICMPLT, lContinue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "ensureCanWrite", "(L" + bp + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lContinue));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "ensureCanWrite", "(L" + bp + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lContinue));

        // BlockState state = level.getBlockState(checkPos);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, wgl, "getBlockState",
                "(L" + bp + ";)Lnet/minecraft/world/level/block/state/BlockState;", true));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, br, "target",
                "()Lnet/minecraft/world/level/levelgen/structure/templatesystem/RuleTest;", false));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE,
                "net/minecraft/world/level/levelgen/structure/templatesystem/RuleTest", "test",
                "(Lnet/minecraft/world/level/block/state/BlockState;L" + bp + ";L" + rs + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lContinue));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, br, "state", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, self, "placeNest",
                "(L" + wgl + ";L" + bp + ";Lnet/minecraft/world/level/block/state/BlockState;L" + rs + ";)Z", false));
        il.add(new InsnNode(IRETURN));

        il.add(lContinue);
        il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lFalse);
        il.add(new FrameNode(F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return true;
    }

    // 4c. ProductiveBees GlowstoneNestFeature: guard empty positionsWithAir, recipes, output
    private static boolean patchGlowstoneNest(ClassNode cn) {
        boolean changed = false;
        MethodNode mPlace = findMethod(cn, "place",
                "(Lnet/minecraft/world/level/WorldGenLevel;" +
                "Lnet/minecraft/world/level/chunk/ChunkGenerator;" +
                "Lnet/minecraft/util/RandomSource;" +
                "Lnet/minecraft/core/BlockPos;)Z");
        for (AbstractInsnNode insn = mPlace.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 10) {
                AbstractInsnNode prev = prevReal(vi);
                if (prev instanceof MethodInsnNode mi && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("toList")) {
                    AbstractInsnNode next = nextReal(vi);
                    AbstractInsnNode next2 = next == null ? null : nextReal(next);
                    if (!(next instanceof VarInsnNode nvi && nvi.getOpcode() == ALOAD && nvi.var == 10
                            && next2 instanceof MethodInsnNode nmi && nmi.name.equals("isEmpty"))) {
                        LabelNode lOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, 10));
                        g.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                        g.add(new JumpInsnNode(IFEQ, lOk));
                        g.add(new InsnNode(ICONST_1));
                        g.add(new InsnNode(IRETURN));
                        g.add(lOk);
                        g.add(new FrameNode(F_NEW, 11, new Object[]{
                                cn.name,
                                "net/minecraft/world/level/WorldGenLevel",
                                "net/minecraft/world/level/chunk/ChunkGenerator",
                                "net/minecraft/util/RandomSource",
                                "net/minecraft/core/BlockPos",
                                "net/minecraft/world/level/block/state/BlockState",
                                "net/minecraft/world/level/block/state/BlockState",
                                "java/util/Set",
                                "java/util/function/BiConsumer",
                                "java/util/List",
                                "java/util/List"
                        }, 0, new Object[]{}));
                        mPlace.instructions.insert(vi, g);
                        changed = true;
                    }
                    break;
                }
            }
        }

        MethodNode mLam = findMethod(cn, "lambda$place$3",
                "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;" +
                "Lnet/minecraft/util/RandomSource;" +
                "Lcy/jdkdigital/productivebees/common/block/entity/SolitaryNestBlockEntity;)V");
        // Guard recipes.isEmpty() after astore 6
        for (AbstractInsnNode insn = mLam.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 6) {
                AbstractInsnNode prev = prevReal(vi);
                if (prev instanceof MethodInsnNode mi && mi.name.equals("getSpawningRecipes")) {
                    AbstractInsnNode next = nextReal(vi);
                    AbstractInsnNode next2 = next == null ? null : nextReal(next);
                    if (!(next instanceof VarInsnNode nvi && nvi.var == 6
                            && next2 instanceof MethodInsnNode nmi && nmi.name.equals("isEmpty"))) {
                        LabelNode lOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, 6));
                        g.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                        g.add(new JumpInsnNode(IFEQ, lOk));
                        g.add(new InsnNode(RETURN));
                        g.add(lOk);
                        g.add(new FrameNode(F_NEW, 7, new Object[]{
                                "net/minecraft/world/level/WorldGenLevel",
                                "net/minecraft/core/BlockPos",
                                "net/minecraft/util/RandomSource",
                                "cy/jdkdigital/productivebees/common/block/entity/SolitaryNestBlockEntity",
                                "net/minecraft/world/level/block/state/BlockState",
                                "cy/jdkdigital/productivebees/common/block/SolitaryNest",
                                "java/util/List"
                        }, 0, new Object[]{}));
                        mLam.instructions.insert(vi, g);
                        changed = true;
                    }
                    break;
                }
            }
        }
        // Guard output.isEmpty() after astore 7
        for (AbstractInsnNode insn = mLam.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 7) {
                AbstractInsnNode prev = prevReal(vi);
                if (prev instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST
                        && ti.desc.equals("net/minecraft/world/item/crafting/RecipeHolder")) {
                    AbstractInsnNode next = nextReal(vi);
                    boolean guarded = false;
                    AbstractInsnNode q = next;
                    for (int k = 0; k < 6 && q != null; k++) {
                        if (q instanceof MethodInsnNode m && m.name.equals("isEmpty")) {
                            guarded = true;
                            break;
                        }
                        q = nextReal(q);
                    }
                    if (!guarded) {
                        LabelNode lOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(ALOAD, 7));
                        g.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder",
                                "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
                        g.add(new TypeInsnNode(CHECKCAST, "cy/jdkdigital/productivebees/common/recipe/BeeSpawningRecipe"));
                        g.add(new FieldInsnNode(GETFIELD, "cy/jdkdigital/productivebees/common/recipe/BeeSpawningRecipe",
                                "output", "Ljava/util/List;"));
                        g.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                        g.add(new JumpInsnNode(IFEQ, lOk));
                        g.add(new InsnNode(RETURN));
                        g.add(lOk);
                        g.add(new FrameNode(F_NEW, 8, new Object[]{
                                "net/minecraft/world/level/WorldGenLevel",
                                "net/minecraft/core/BlockPos",
                                "net/minecraft/util/RandomSource",
                                "cy/jdkdigital/productivebees/common/block/entity/SolitaryNestBlockEntity",
                                "net/minecraft/world/level/block/state/BlockState",
                                "cy/jdkdigital/productivebees/common/block/SolitaryNest",
                                "java/util/List",
                                "net/minecraft/world/item/crafting/RecipeHolder"
                        }, 0, new Object[]{}));
                        mLam.instructions.insert(vi, g);
                        changed = true;
                    }
                    break;
                }
            }
        }
        return changed;
    }
}
"""


def find_asm_cp() -> str:
    env_dir = os.environ.get("OALGO_ASM_DIR")
    roots = []
    if env_dir:
        roots.append(Path(env_dir))
    roots.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    pkgs = ("asm", "asm-tree", "asm-commons", "asm-util", "asm-analysis")
    jars = []
    for pkg in pkgs:
        found = None
        for r in roots:
            pd = r / pkg
            if not pd.exists():
                continue
            candidates = sorted(
                [p for p in pd.rglob("*.jar") if "sources" not in p.name and "javadoc" not in p.name],
                key=lambda p: p.parent.parent.name,
            )
            if candidates:
                found = candidates[-1]
                break
        if found is None:
            raise FileNotFoundError(f"Could not locate OW2 ASM jar for {pkg} under {roots}")
        jars.append(str(found))
    return os.pathsep.join(jars)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    seen: dict[str, int] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        for inf in z.infolist():
            seen[inf.filename] = seen.get(inf.filename, 0) + 1
            if inf.filename.startswith("META-INF/jarjar/") and inf.filename.endswith(".jar"):
                if inf.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(f"{inf.filename}:compress={inf.compress_type}")
                nested_bytes = z.read(inf.filename)
                with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                    tf.write(nested_bytes)
                    tmp_p = Path(tf.name)
                try:
                    with zipfile.ZipFile(tmp_p, "r") as nz:
                        if nz.testzip() is not None:
                            bad_jij.append(f"{inf.filename}:bad_crc")
                finally:
                    tmp_p.unlink(missing_ok=True)
    dups = sum(1 for v in seen.values() if v > 1)
    return tz, dups, bad_jij


def compile_asm_helper(work: Path) -> tuple[Path, str]:
    cp = find_asm_cp()
    src = work / "Slice31AsmPatcher.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    cls_dir = work / "classes"
    cls_dir.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["javac", "-cp", cp, "-d", str(cls_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return cls_dir, cp


TARGET_CLASSES = {
    JAR_TITANIUM: (
        "titanium",
        [
            "com/hrznstudio/titanium/client/screen/addon/FacingHandlerScreenAddon$1.class",
            "com/buuz135/industrial/block/resourceproduction/tile/MaterialStoneWorkFactoryTile.class",
            "com/buuz135/industrial/item/infinity/ItemInfinity.class",
            "com/buuz135/industrial/item/infinity/item/ItemInfinityBackpack.class",
            "com/buuz135/industrial/utils/explosion/ProcessExplosion.class",
            "com/buuz135/functionalstorage/client/gui/DrawerPriorityGuiAddon.class",
            "com/hrznstudio/titanium/client/screen/addon/TankScreenAddon.class",
            "com/hrznstudio/titanium/component/bundle/TankInteractionBundle.class",
            "com/buuz135/industrial/mixin/FungusBlockMixin.class",
            "com/buuz135/industrial/mixin/HugeFungusFeatureMixin.class",
        ],
    ),
    JAR_ENDERIO: (
        "enderio",
        [
            "com/enderio/enderio/client/content/misc_blocks/EnderSkullRenderer$EnderSkullBlockRenderState.class",
            "com/enderio/enderio/client/content/misc_blocks/EnderSkullRenderer.class",
        ],
    ),
    JAR_CC: (
        "cc",
        [
            "de/srendi/advancedperipherals/common/util/inventory/FluidUtil.class",
            "de/srendi/advancedperipherals/common/util/inventory/ChemicalUtil.class",
        ],
    ),
    JAR_PB: (
        "productivebees",
        [
            "cy/jdkdigital/productivebees/common/block/entity/BottlerBlockEntity.class",
            "cy/jdkdigital/productivebees/gen/feature/SolitaryNestFeature.class",
            "cy/jdkdigital/productivebees/gen/feature/GlowstoneNestFeature.class",
        ],
    ),
}


def patch_json_entries(jar_name: str, data_map: dict[str, bytes], mode: str) -> int:
    rules = PATCH_JSON_REPLACEMENTS.get(jar_name, {})
    pending = 0
    for entry, replacements in rules.items():
        if entry not in data_map:
            raise KeyError(f"Missing expected JSON entry {entry} in {jar_name}")
        raw = data_map[entry].decode("utf-8")
        updated = raw
        for old, new in replacements:
            if old in updated:
                updated = updated.replace(old, new)
            elif new not in updated:
                raise RuntimeError(f"Expected substring {old!r} or {new!r} not found in {jar_name}:{entry}")
        if updated != raw:
            pending += 1
            if mode == "apply":
                # Validate valid JSON
                json.loads(updated)
                data_map[entry] = updated.encode("utf-8")
                print(f"OK JSON: {jar_name}:{entry}")
            else:
                print(f"UNPATCHED JSON: {jar_name}:{entry}")
    return pending


def run_on_jar(jar_path: Path, jar_name: str, mode: str, cls_dir: Path, asm_cp: str) -> int:
    kind, entries = TARGET_CLASSES[jar_name]
    with tempfile.TemporaryDirectory(prefix="s31_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        json_rules = PATCH_JSON_REPLACEMENTS.get(jar_name, {})
        json_data: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as z:
            for e in entries:
                dst = in_dir / e
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(z.read(e))
            for je in json_rules:
                json_data[je] = z.read(je)

        cp = f"{cls_dir}{os.pathsep}{asm_cp}"
        res = subprocess.run(
            ["java", "-cp", cp, "Slice31AsmPatcher", mode, kind, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            print(res.stdout.strip())
        if res.stderr:
            print(res.stderr.strip(), file=sys.stderr)

        asm_pending = 0
        if mode == "check":
            if res.returncode == 2:
                asm_pending = 1
            elif res.returncode != 0:
                raise RuntimeError(f"ASM check failed for {jar_name} rc={res.returncode}")
            json_pending = patch_json_entries(jar_name, json_data, "check")
            return asm_pending + json_pending

        if res.returncode != 0:
            raise RuntimeError(f"ASM apply failed for {jar_name} rc={res.returncode}")

        replacements: dict[str, bytes] = {}
        for e in entries:
            out_file = out_dir / e
            if out_file.exists():
                replacements[e] = out_file.read_bytes()

        json_changed = patch_json_entries(jar_name, json_data, "apply")
        if json_changed:
            for je, jb in json_data.items():
                replacements[je] = jb

        if not replacements:
            print(f"SKIP (already patched): {jar_path.name}")
            return 0

        tmp_jar = jar_path.with_suffix(".jar.s31tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            for inf in zin.infolist():
                new_inf = zipfile.ZipInfo(inf.filename, date_time=inf.date_time)
                new_inf.compress_type = (
                    zipfile.ZIP_STORED
                    if inf.filename.startswith("META-INF/jarjar/") and inf.filename.endswith(".jar")
                    else inf.compress_type
                )
                new_inf.external_attr = inf.external_attr
                new_inf.create_system = inf.create_system
                payload = replacements.get(inf.filename)
                if payload is None:
                    payload = zin.read(inf.filename)
                zout.writestr(new_inf, payload)
        tz, dups, bad_jij = check_jar_integrity(tmp_jar)
        if tz is not None or dups != 0 or bad_jij:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"Integrity failure on {tmp_jar}: tz={tz} dups={dups} bad_jij={bad_jij}")
        os.replace(tmp_jar, jar_path)
        print(f"WROTE {jar_path.name}: size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
        return len(replacements)


def self_test(mods_dir: Path, cls_dir: Path, asm_cp: str) -> None:
    all_ok = True
    for jar_name in ALL_JARS:
        src = mods_dir / jar_name
        with tempfile.TemporaryDirectory(prefix="s31test_") as td:
            t = Path(td)
            j1 = t / "j1.jar"
            j2 = t / "j2.jar"
            shutil.copy2(src, j1)
            shutil.copy2(src, j2)

            neg = run_on_jar(j1, jar_name, "check", cls_dir, asm_cp) > 0
            run_on_jar(j1, jar_name, "apply", cls_dir, asm_cp)
            h1 = sha256_file(j1)
            chk = run_on_jar(j1, jar_name, "check", cls_dir, asm_cp) == 0
            run_on_jar(j1, jar_name, "apply", cls_dir, asm_cp)
            h_idem = sha256_file(j1)
            idem = h1 == h_idem

            run_on_jar(j2, jar_name, "apply", cls_dir, asm_cp)
            h2 = sha256_file(j2)
            det = h1 == h2

            tz, dups, bad_jij = check_jar_integrity(j1)
            print(
                f"SELF-TEST {jar_name}: IDEM={idem} DET={det} NEG={neg} CHECK_OK={chk} "
                f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1[:16]}",
                flush=True,
            )
            if not (idem and det and chk and tz is None and dups == 0 and not bad_jij):
                all_ok = False
    if not all_ok:
        sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(description="Wave 3 Slice 31 deterministic patcher")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("mods_dir", nargs="?", help="Directory containing the 4 Slice 31 JARs")
    ap.add_argument("--mods", dest="mods_opt", help="Directory containing the 4 Slice 31 JARs")
    args = ap.parse_args()

    mods = args.mods_opt or args.mods_dir
    if not mods:
        ap.error("mods directory is required")
    mods_dir = Path(mods)
    for jar_name in ALL_JARS:
        if not (mods_dir / jar_name).is_file():
            raise FileNotFoundError(mods_dir / jar_name)

    with tempfile.TemporaryDirectory(prefix="s31asm_") as td:
        cls_dir, asm_cp = compile_asm_helper(Path(td))
        if args.self_test:
            self_test(mods_dir, cls_dir, asm_cp)
            return
        mode = "check" if args.check else "apply"
        pending = 0
        for jar_name in ALL_JARS:
            pending += run_on_jar(mods_dir / jar_name, jar_name, mode, cls_dir, asm_cp)
        if args.check and pending > 0:
            sys.exit(2)


if __name__ == "__main__":
    main()
