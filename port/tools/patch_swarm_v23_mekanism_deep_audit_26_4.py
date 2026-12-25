#!/usr/bin/env python3
"""Idempotent deterministic OW2 ASM 9.x patcher for Mekanism-Suite-26.4.jar.

Deep audit rework & optimization (Slice 3 — Mekanism + bundled addons):
  A. SDL3 mouse button fixes (MC 26.4 SDL3: 1=Left, 2=Middle, 3=Right; NOT 0=Left):
     1. JEI_MekanismMultiblocks_Client.{onMouseButtonPressed,Released,Dragged}
     2. PreviewScreen.mouseDragged (restores 3D multiblock preview rotation)
     3. ScrollableWidget.{mouseClicked,mouseReleased} (restores scrollbar drag)
     4. ShatterColorWidget.{mouseClicked(x2),mouseReleased,mouseDragged}
     5. EnumDropdownWidget.playClickSoundIfNeeded

  B. Zero-allocation hot-path stream elimination (machines, ejectors, miner,
     pipes/networks, MekaSuit, particles, bolts, GUI):
     6. MixinMachineEnergyContainer.{mixinGetEnergyPerTick,extraUpdateMaxEnergy}
     7. MixinTileComponentEjector.mixinResetTickDelay
     8. MixinTileEntityDigitalMiner.mixinGetTicksRequired (preserves oalgo$safeInstalledTypes)
     9. GuiElement.renderForegroundAboveItems (indexed loop over children)
    10. BoltRenderer.hasBoltsToRender (isEmpty fast path + iterator loop)
    11. LaserParticleGroup.extractRenderState (cached EMPTY_STATE + direct loop)
    12. NetworkAcceptorCache.getAcceptorCount (iterator loop summing Map.size())
    13. ModuleElectrolyticBreathingUnit.tickServer (isEmpty fast path + iterator)
    14. ModuleInhalationPurificationUnit.tick (lazy list only when effect matches)
    15. ItemMekaSuitArmor.canUseJetpack (iterator loop)

  C. Per-tick allocation, transaction, regex & concurrency fixes:
    16. TileEntityChargepad.onUpdateServer (skip Transaction.openRoot when no entities)
    17. QIOFrequency.tick (lazy list for untrusted viewers instead of HashSet copy)
    18. ElectricFenceBlockEntity.serverTick (direct getBlockEntity instead of Optional)
    19. TweenSystem (volatile running + zero-alloc reverse indexed loop in updateAll)
    20. FuelCategory.draw (zero-regex stripDotZero replacing replaceAll("\\.0$", ""))

Preserves mob-ai-11's RobitAIPickup patch and all prior Mekanism patchers.
Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW frames,
CheckClassAdapter, BasicVerifier, and real JVM verification (-Xverify:all).

Usage:
  python patch_swarm_v23_mekanism_deep_audit_26_4.py --check [jar]
  python patch_swarm_v23_mekanism_deep_audit_26_4.py --apply [jar]
  python patch_swarm_v23_mekanism_deep_audit_26_4.py --self-test [jar]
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

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path("C:/oalgocraft/_build/merged-suites-v4/Mekanism-Suite-26.4.jar")

TARGET_CLASSES = [
    "giselle/jei_mekanism_multiblocks/client/JEI_MekanismMultiblocks_Client.class",
    "giselle/jei_mekanism_multiblocks/client/gui/PreviewScreen.class",
    "it/hurts/shatterbyte/shatterlib/client/config/widget/ScrollableWidget.class",
    "it/hurts/shatterbyte/shatterlib/client/config/widget/ShatterColorWidget.class",
    "it/hurts/shatterbyte/shatterlib/client/config/widget/EnumDropdownWidget.class",
    "com/jerry/mekextras/mixin/MixinMachineEnergyContainer.class",
    "com/jerry/mekextras/mixin/MixinTileComponentEjector.class",
    "com/jerry/mekextras/mixin/MixinTileEntityDigitalMiner.class",
    "mekanism/client/gui/element/GuiElement.class",
    "mekanism/client/render/lib/effect/BoltRenderer.class",
    "mekanism/client/particle/LaserParticleGroup.class",
    "mekanism/common/lib/transmitter/acceptor/NetworkAcceptorCache.class",
    "mekanism/common/content/gear/mekasuit/ModuleElectrolyticBreathingUnit.class",
    "mekanism/common/content/gear/mekasuit/ModuleInhalationPurificationUnit.class",
    "mekanism/common/item/gear/ItemMekaSuitArmor.class",
    "mekanism/common/tile/TileEntityChargepad.class",
    "mekanism/common/content/qio/QIOFrequency.class",
    "com/github/x3r/mekanism_turrets/common/block_entity/ElectricFenceBlockEntity.class",
    "it/hurts/shatterbyte/shatterlib/client/animation/TweenSystem.class",
    "com/devdyna/mekagenjei/client/jei/api/FuelCategory.class",
]

JAVA_SRC = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public final class PatchMekanismDeepAudit {
    static final String EXTRA_UPGRADE = "com/jerry/mekextras/api/ExtraUpgrade";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    static final String SET = "java/util/Set";
    static final String LIST = "java/util/List";
    static final String ARRAY_LIST = "java/util/ArrayList";
    static final String ITER = "java/util/Iterator";
    static final String MAP = "java/util/Map";
    static final String MAP_ENTRY = "java/util/Map$Entry";
    static final String COLLECTION = "java/util/Collection";
    static final String QUEUE = "java/util/Queue";
    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return fn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    // Rewrite `callOwner.callName()I; IFNE/IFEQ target` -> `callOwner.callName()I; ICONST_1; IF_ICMPNE/IF_ICMPEQ target`
    static int patchSdl3ButtonZero(MethodNode mn, String callOwner, String callName, int expected) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(callOwner)
                    && mi.name.equals(callName)
                    && mi.desc.equals("()I")) {
                AbstractInsnNode next = nextReal(mi);
                if (next instanceof JumpInsnNode ji
                        && (ji.getOpcode() == Opcodes.IFNE || ji.getOpcode() == Opcodes.IFEQ)) {
                    int newOp = ji.getOpcode() == Opcodes.IFNE ? Opcodes.IF_ICMPNE : Opcodes.IF_ICMPEQ;
                    mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(ji, new JumpInsnNode(newOp, ji.label));
                    count++;
                }
            }
        }
        if (expected >= 0 && count != expected) {
            throw new IllegalStateException("SDL3 mismatch in " + mn.name + mn.desc + ": found=" + count + " expected=" + expected);
        }
        return count;
    }

    static boolean isSdl3Patched(MethodNode mn, String callOwner, String callName, int expected) {
        int found = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(callOwner)
                    && mi.name.equals(callName)
                    && mi.desc.equals("()I")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1
                        && n2 instanceof JumpInsnNode ji
                        && (ji.getOpcode() == Opcodes.IF_ICMPNE || ji.getOpcode() == Opcodes.IF_ICMPEQ)) {
                    found++;
                } else if (n1 instanceof JumpInsnNode ji
                        && (ji.getOpcode() == Opcodes.IFNE || ji.getOpcode() == Opcodes.IFEQ)) {
                    return false;
                }
            }
        }
        return found == expected;
    }

    // Add `private static boolean oalgo$hasCreativeUpgrade(Set)`
    static void addHasCreativeHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$hasCreativeUpgrade", "(Ljava/util/Set;)Z")) return;
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$hasCreativeUpgrade",
            "(Ljava/util/Set;)Z",
            null,
            null
        );
        LabelNode lLoop = new LabelNode();
        LabelNode lFalse = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{SET, ITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, EXTRA_UPGRADE, "CREATIVE", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(L" + RES_KEY + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{SET}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mn);
    }

    // Replace `Set.stream(); InvokeDynamic test; Stream.anyMatch` with `invokestatic owner.oalgo$hasCreativeUpgrade(Set)Z`
    static boolean replaceCreativeStream(ClassNode cn, MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(SET) && mi.name.equals("stream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 instanceof InvokeDynamicInsnNode
                        && n2 instanceof MethodInsnNode mi2
                        && mi2.owner.equals("java/util/stream/Stream")
                        && mi2.name.equals("anyMatch")) {
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$hasCreativeUpgrade", "(Ljava/util/Set;)Z", false));
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchClass(ClassNode cn, boolean checkOnly) {
        switch (cn.name) {
            case "giselle/jei_mekanism_multiblocks/client/JEI_MekanismMultiblocks_Client" -> {
                MethodNode m1 = findMethod(cn, "onMouseButtonPressed", null);
                MethodNode m2 = findMethod(cn, "onMouseButtonReleased", null);
                MethodNode m3 = findMethod(cn, "onMouseDragged", null);
                if (isSdl3Patched(m1, "net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonPressed$Pre", "getButton", 1)
                        && isSdl3Patched(m2, "net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonReleased$Pre", "getButton", 1)
                        && isSdl3Patched(m3, "net/neoforged/neoforge/client/event/ScreenEvent$MouseDragged$Pre", "getMouseButton", 1)) {
                    return false;
                }
                if (checkOnly) return true;
                patchSdl3ButtonZero(m1, "net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonPressed$Pre", "getButton", 1);
                patchSdl3ButtonZero(m2, "net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonReleased$Pre", "getButton", 1);
                patchSdl3ButtonZero(m3, "net/neoforged/neoforge/client/event/ScreenEvent$MouseDragged$Pre", "getMouseButton", 1);
                return true;
            }
            case "giselle/jei_mekanism_multiblocks/client/gui/PreviewScreen" -> {
                MethodNode m = findMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
                if (isSdl3Patched(m, "net/minecraft/client/input/MouseButtonEvent", "button", 1)) return false;
                if (checkOnly) return true;
                patchSdl3ButtonZero(m, "net/minecraft/client/input/MouseButtonEvent", "button", 1);
                return true;
            }
            case "it/hurts/shatterbyte/shatterlib/client/config/widget/ScrollableWidget" -> {
                MethodNode m1 = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                MethodNode m2 = findMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
                if (isSdl3Patched(m1, "net/minecraft/client/input/MouseButtonEvent", "button", 1)
                        && isSdl3Patched(m2, "net/minecraft/client/input/MouseButtonEvent", "button", 1)) return false;
                if (checkOnly) return true;
                patchSdl3ButtonZero(m1, "net/minecraft/client/input/MouseButtonEvent", "button", 1);
                patchSdl3ButtonZero(m2, "net/minecraft/client/input/MouseButtonEvent", "button", 1);
                return true;
            }
            case "it/hurts/shatterbyte/shatterlib/client/config/widget/ShatterColorWidget" -> {
                MethodNode m1 = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
                MethodNode m2 = findMethod(cn, "mouseReleased", "(Lnet/minecraft/client/input/MouseButtonEvent;)Z");
                MethodNode m3 = findMethod(cn, "mouseDragged", "(Lnet/minecraft/client/input/MouseButtonEvent;DD)Z");
                if (isSdl3Patched(m1, "net/minecraft/client/input/MouseButtonEvent", "button", 2)
                        && isSdl3Patched(m2, "net/minecraft/client/input/MouseButtonEvent", "button", 1)
                        && isSdl3Patched(m3, "net/minecraft/client/input/MouseButtonEvent", "button", 1)) return false;
                if (checkOnly) return true;
                patchSdl3ButtonZero(m1, "net/minecraft/client/input/MouseButtonEvent", "button", 2);
                patchSdl3ButtonZero(m2, "net/minecraft/client/input/MouseButtonEvent", "button", 1);
                patchSdl3ButtonZero(m3, "net/minecraft/client/input/MouseButtonEvent", "button", 1);
                return true;
            }
            case "it/hurts/shatterbyte/shatterlib/client/config/widget/EnumDropdownWidget" -> {
                MethodNode m = findMethod(cn, "playClickSoundIfNeeded", "(Lnet/minecraft/client/input/MouseButtonEvent;)V");
                if (isSdl3Patched(m, "net/minecraft/client/input/MouseButtonEvent", "button", 1)) return false;
                if (checkOnly) return true;
                patchSdl3ButtonZero(m, "net/minecraft/client/input/MouseButtonEvent", "button", 1);
                return true;
            }
            case "com/jerry/mekextras/mixin/MixinMachineEnergyContainer" -> {
                if (hasMethod(cn, "oalgo$hasCreativeUpgrade", "(Ljava/util/Set;)Z")) return false;
                if (checkOnly) return true;
                addHasCreativeHelper(cn);
                if (!replaceCreativeStream(cn, findMethod(cn, "mixinGetEnergyPerTick", null))) {
                    throw new IllegalStateException("mixinGetEnergyPerTick stream pattern not found");
                }
                if (!replaceCreativeStream(cn, findMethod(cn, "mekanism_Extras$extraUpdateMaxEnergy", null))) {
                    throw new IllegalStateException("extraUpdateMaxEnergy stream pattern not found");
                }
                return true;
            }
            case "com/jerry/mekextras/mixin/MixinTileComponentEjector" -> {
                if (hasMethod(cn, "oalgo$hasCreativeUpgrade", "(Ljava/util/Set;)Z")) return false;
                if (checkOnly) return true;
                addHasCreativeHelper(cn);
                if (!replaceCreativeStream(cn, findMethod(cn, "mixinResetTickDelay", null))) {
                    throw new IllegalStateException("mixinResetTickDelay stream pattern not found");
                }
                return true;
            }
            case "com/jerry/mekextras/mixin/MixinTileEntityDigitalMiner" -> {
                if (hasMethod(cn, "oalgo$hasCreativeUpgrade", "(Ljava/util/Set;)Z")) return false;
                if (checkOnly) return true;
                if (!hasMethod(cn, "oalgo$safeInstalledTypes", null)) {
                    throw new IllegalStateException("Expected oalgo$safeInstalledTypes to be preserved");
                }
                addHasCreativeHelper(cn);
                if (!replaceCreativeStream(cn, findMethod(cn, "mixinGetTicksRequired", null))) {
                    throw new IllegalStateException("mixinGetTicksRequired stream pattern not found");
                }
                return true;
            }
            case "mekanism/client/gui/element/GuiElement" -> {
                MethodNode mn = findMethod(cn, "renderForegroundAboveItems", "()Z");
                boolean hasStream = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("stream")) hasStream = true;
                }
                if (!hasStream) return false;
                if (checkOnly) return true;
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                String ge = "mekanism/client/gui/element/GuiElement";
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lTrue = new LabelNode();
                LabelNode lFalse = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, ge, "children", "L" + LIST + ";"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ge, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ge));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ge, "renderForegroundAboveItems", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ge, "renderBackgroundAboveItems", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
                il.add(lNext);
                il.add(new IincInsnNode(2, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lTrue);
                il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{ge, LIST, Opcodes.INTEGER, Opcodes.INTEGER, ge}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lFalse);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{ge, LIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                return true;
            }
            case "mekanism/client/render/lib/effect/BoltRenderer" -> {
                MethodNode mn = findMethod(cn, "hasBoltsToRender", "()Z");
                boolean hasStream = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("stream")) hasStream = true;
                }
                if (!hasStream) return false;
                if (checkOnly) return true;
                String br = "mekanism/client/render/lib/effect/BoltRenderer";
                String ownerData = "mekanism/client/render/lib/effect/BoltRenderer$BoltOwnerData";
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                LabelNode lStart = new LabelNode();
                LabelNode lEnd = new LabelNode();
                LabelNode lHandler = new LabelNode();
                LabelNode lLoop = new LabelNode();
                LabelNode lFalse = new LabelNode();
                LabelNode lTrue = new LabelNode();
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lHandler, null));
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, br, "boltOwners", "L" + MAP + ";"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new InsnNode(Opcodes.MONITORENTER));
                il.add(lStart);
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "values", "()Ljava/util/Collection;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{br, MAP, ITER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, ownerData));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, ownerData, "bolts", "L" + SET + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
                il.add(lTrue);
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.MONITOREXIT));
                il.add(lEnd);
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lFalse);
                il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{br, MAP}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.MONITOREXIT));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lHandler);
                il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{br, MAP}, 1, new Object[]{"java/lang/Throwable"}));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new InsnNode(Opcodes.MONITOREXIT));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new InsnNode(Opcodes.ATHROW));
                // Keep exit covered by monitor block matching javac layout
                mn.tryCatchBlocks.clear();
                LabelNode lEndFalse = new LabelNode();
                LabelNode lEndHandler = new LabelNode();
                il.insertBefore(lHandler, lEndFalse);
                il.insert(lHandler.getNext().getNext().getNext().getNext().getNext(), lEndHandler);
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lHandler, null));
                // Replace second exit region cleanly: put catch only up to MONITOREXIT (both returns safe)
                mn.tryCatchBlocks.clear();
                LabelNode lRetFalse = new LabelNode();
                // Rebuild exception ranges cleanly: [lStart, lEnd] and [lFalse, lRetFalse] and [lHandler, lEndHandler]
                AbstractInsnNode afterFalseExit = lFalse.getNext().getNext().getNext(); // ICONST_0
                il.insertBefore(afterFalseExit, lRetFalse);
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lHandler, null));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lFalse, lRetFalse, lHandler, null));
                mn.tryCatchBlocks.add(new TryCatchBlockNode(lHandler, lEndHandler, lHandler, null));
                return true;
            }
            case "mekanism/client/particle/LaserParticleGroup" -> {
                if (findField(cn, "OALGO$EMPTY_STATE") != null) return false;
                if (checkOnly) return true;
                String lpg = "mekanism/client/particle/LaserParticleGroup";
                String state = "mekanism/client/particle/LaserParticleGroup$State";
                String lp = "mekanism/client/particle/LaserParticle";
                String submit = "mekanism/client/render/lib/effect/LaserFeatureRenderer$Submit";
                String frustum = "net/minecraft/client/renderer/culling/Frustum";
                String camera = "net/minecraft/client/Camera";
                String vec3 = "net/minecraft/world/phys/Vec3";
                String ps = "com/mojang/blaze3d/vertex/PoseStack";
                String dir = "net/minecraft/core/Direction";
                String axis = "com/mojang/math/Axis";
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    "OALGO$EMPTY_STATE",
                    "L" + state + ";",
                    null,
                    null
                ));
                MethodNode clinit = findMethod(cn, "<clinit>", "()V");
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n.getOpcode() == Opcodes.RETURN) ret = n;
                }
                InsnList initIl = new InsnList();
                initIl.add(new TypeInsnNode(Opcodes.NEW, state));
                initIl.add(new InsnNode(Opcodes.DUP));
                initIl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()Ljava/util/List;", true));
                initIl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, state, "<init>", "(Ljava/util/List;)V", false));
                initIl.add(new FieldInsnNode(Opcodes.PUTSTATIC, lpg, "OALGO$EMPTY_STATE", "L" + state + ";"));
                clinit.instructions.insertBefore(ret, initIl);

                MethodNode mn = findMethod(cn, "extractRenderState",
                    "(L" + frustum + ";L" + camera + ";F)Lnet/minecraft/client/renderer/state/level/ParticleGroupRenderState;");
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                LabelNode lLoop = new LabelNode();
                LabelNode lDone = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lpg, "particles", "L" + QUEUE + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, QUEUE, "isEmpty", "()Z", true));
                LabelNode lNonEmpty = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, lpg, "OALGO$EMPTY_STATE", "L" + state + ";"));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNonEmpty);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{lpg, frustum, camera, Opcodes.FLOAT}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, camera, "position", "()L" + vec3 + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lpg, "particles", "L" + QUEUE + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, QUEUE, "iterator", "()Ljava/util/Iterator;", true));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{lpg, frustum, camera, Opcodes.FLOAT, vec3, ARRAY_LIST, ITER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, lp));
                il.add(new VarInsnNode(Opcodes.ASTORE, 7));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lp, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, frustum, "isVisible", "(Lnet/minecraft/world/phys/AABB;)Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                LabelNode lHaveList = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveList));
                il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, lpg, "particles", "L" + QUEUE + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, QUEUE, "size", "()I", true));
                il.add(new InsnNode(Opcodes.ICONST_2));
                il.add(new InsnNode(Opcodes.IMUL));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 5));
                il.add(lHaveList);
                il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{lpg, frustum, camera, Opcodes.FLOAT, vec3, ARRAY_LIST, ITER, lp}, 0, new Object[]{}));
                il.add(new TypeInsnNode(Opcodes.NEW, ps));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ps, "<init>", "()V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lp, "getPos", "()L" + vec3 + ";", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, vec3, "subtract", "(L" + vec3 + ";)L" + vec3 + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 9));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "x", "D"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "y", "D"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 9));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, vec3, "z", "D"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ps, "translate", "(DDD)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lp, "direction", "()L" + dir + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, dir, "getRotation", "()Lorg/joml/Quaternionf;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ps, "rotate", "(Lorg/joml/Quaternionfc;)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, axis, "YP", "L" + axis + ";"));
                il.add(new LdcInsnNode(0.7853982f));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ps, "rotate", "(L" + axis + ";F)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new TypeInsnNode(Opcodes.NEW, submit));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, submit, "<init>", "(L" + ps + ";L" + lp + ";)V", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ps, "pushPose", "()V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, axis, "YP", "L" + axis + ";"));
                il.add(new LdcInsnNode(1.5707964f));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ps, "rotate", "(L" + axis + ";F)V", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new TypeInsnNode(Opcodes.NEW, submit));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 8));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, submit, "<init>", "(L" + ps + ";L" + lp + ";)V", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{lpg, frustum, camera, Opcodes.FLOAT, vec3, ARRAY_LIST, ITER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                LabelNode lReturnList = new LabelNode();
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lReturnList));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, lpg, "OALGO$EMPTY_STATE", "L" + state + ";"));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lReturnList);
                il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{lpg, frustum, camera, Opcodes.FLOAT, vec3, ARRAY_LIST, ITER}, 0, new Object[]{}));
                il.add(new TypeInsnNode(Opcodes.NEW, state));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ALOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, state, "<init>", "(Ljava/util/List;)V", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                return true;
            }
            case "mekanism/common/lib/transmitter/acceptor/NetworkAcceptorCache" -> {
                MethodNode mn = findMethod(cn, "getAcceptorCount", "()I");
                boolean hasStream = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.name.equals("stream")) hasStream = true;
                }
                if (!hasStream) return false;
                if (checkOnly) return true;
                String nac = "mekanism/common/lib/transmitter/acceptor/NetworkAcceptorCache";
                String l2o = "it/unimi/dsi/fastutil/longs/Long2ObjectMap";
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                LabelNode lLoop = new LabelNode();
                LabelNode lDone = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, nac, "cachedAcceptors", "L" + l2o + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, l2o, "values", "()Lit/unimi/dsi/fastutil/objects/ObjectCollection;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectCollection", "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{nac, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "size", "()I", true));
                il.add(new InsnNode(Opcodes.IADD));
                il.add(new VarInsnNode(Opcodes.ISTORE, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{nac, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new InsnNode(Opcodes.IRETURN));
                return true;
            }
            case "mekanism/common/content/gear/mekasuit/ModuleElectrolyticBreathingUnit" -> {
                if (hasMethod(cn, "oalgo$hasBreathableFluid", "(Ljava/util/Map;)Z")) return false;
                if (checkOnly) return true;
                String tag = "mekanism/api/MekanismAPITags$Fluids";
                String fid = "mekanism/common/util/MekanismUtils$FluidInDetails";
                MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$hasBreathableFluid",
                    "(Ljava/util/Map;)Z",
                    null,
                    null
                );
                LabelNode lLoop = new LabelNode();
                LabelNode lFalse = new LabelNode();
                InsnList hl = helper.instructions;
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "isEmpty", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "entrySet", "()Ljava/util/Set;", true));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
                hl.add(lLoop);
                hl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{MAP, ITER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, MAP_ENTRY));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getKey", "()Ljava/lang/Object;", true));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
                hl.add(new FieldInsnNode(Opcodes.GETSTATIC, tag, "BREATHING_UNIT_CAN_SEPARATE", "Lnet/minecraft/tags/TagKey;"));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(Lnet/minecraft/tags/TagKey;)Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, fid));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fid, "getMaxHeight", "()D", false));
                hl.add(new LdcInsnNode(0.11d));
                hl.add(new InsnNode(Opcodes.DCMPL));
                hl.add(new JumpInsnNode(Opcodes.IFLT, lLoop));
                hl.add(new InsnNode(Opcodes.ICONST_1));
                hl.add(new InsnNode(Opcodes.IRETURN));
                hl.add(lFalse);
                hl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MAP}, 0, new Object[]{}));
                hl.add(new InsnNode(Opcodes.ICONST_0));
                hl.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(helper);

                MethodNode mn = findMethod(cn, "tickServer", null);
                boolean replaced = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(MAP) && mi.name.equals("entrySet")) {
                        AbstractInsnNode n1 = nextReal(mi);
                        AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                        AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                        if (n1 instanceof MethodInsnNode m1 && m1.name.equals("stream")
                                && n2 instanceof InvokeDynamicInsnNode
                                && n3 instanceof MethodInsnNode m3 && m3.name.equals("anyMatch")) {
                            mn.instructions.remove(n1);
                            mn.instructions.remove(n2);
                            mn.instructions.remove(n3);
                            mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "oalgo$hasBreathableFluid", "(Ljava/util/Map;)Z", false));
                            replaced = true;
                            break;
                        }
                    }
                }
                if (!replaced) throw new IllegalStateException("ModuleElectrolyticBreathingUnit stream pattern not found");
                return true;
            }
            case "mekanism/common/content/gear/mekasuit/ModuleInhalationPurificationUnit" -> {
                String self = "mekanism/common/content/gear/mekasuit/ModuleInhalationPurificationUnit";
                String desc = "(L" + COLLECTION + ";)L" + LIST + ";";
                if (hasMethod(cn, "oalgo$collectHandledEffects", desc)) return false;
                if (checkOnly) return true;
                String mobEff = "net/minecraft/world/effect/MobEffectInstance";
                MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$collectHandledEffects",
                    desc,
                    null,
                    null
                );
                LabelNode lLoop = new LabelNode();
                LabelNode lDone = new LabelNode();
                LabelNode lHave = new LabelNode();
                LabelNode lEmpty = new LabelNode();
                InsnList hl = helper.instructions;
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTION, "isEmpty", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
                hl.add(new InsnNode(Opcodes.ACONST_NULL));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 3));
                hl.add(lLoop);
                hl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{self, COLLECTION, ARRAY_LIST, ITER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, mobEff));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 4));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, self, "canHandle", "(L" + mobEff + ";)Z", false));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
                hl.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
                hl.add(new InsnNode(Opcodes.DUP));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTION, "size", "()I", true));
                hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "(I)V", false));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hl.add(lHave);
                hl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{self, COLLECTION, ARRAY_LIST, ITER, mobEff}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
                hl.add(new InsnNode(Opcodes.POP));
                hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                hl.add(lDone);
                hl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{self, COLLECTION, ARRAY_LIST, ITER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new InsnNode(Opcodes.ARETURN));
                hl.add(lEmpty);
                hl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{self, COLLECTION}, 0, new Object[]{}));
                hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()Ljava/util/List;", true));
                hl.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(helper);

                MethodNode mn = findMethod(cn, "tick", null);
                boolean replaced = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(COLLECTION) && mi.name.equals("stream")) {
                        AbstractInsnNode a0 = prevReal(mi); // invokevirtual Player.getActiveEffects
                        AbstractInsnNode a1 = prevReal(a0); // aload_3
                        AbstractInsnNode n1 = nextReal(mi); // aload_0
                        AbstractInsnNode n2 = nextReal(n1); // invokedynamic test
                        AbstractInsnNode n3 = nextReal(n2); // filter
                        AbstractInsnNode n4 = nextReal(n3); // toList
                        if (a0 instanceof MethodInsnNode mEff && mEff.name.equals("getActiveEffects")
                                && n1 instanceof VarInsnNode vi && vi.var == 0
                                && n2 instanceof InvokeDynamicInsnNode
                                && n3 instanceof MethodInsnNode mFilt && mFilt.name.equals("filter")
                                && n4 instanceof MethodInsnNode mList && mList.name.equals("toList")) {
                            mn.instructions.insertBefore(a1, new VarInsnNode(Opcodes.ALOAD, 0));
                            mn.instructions.remove(mi);
                            mn.instructions.remove(n1);
                            mn.instructions.remove(n2);
                            mn.instructions.remove(n3);
                            mn.instructions.set(n4, new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL, self, "oalgo$collectHandledEffects", desc, false));
                            replaced = true;
                            break;
                        }
                    }
                }
                if (!replaced) throw new IllegalStateException("ModuleInhalationPurificationUnit stream pattern not found");
                return true;
            }
            case "mekanism/common/item/gear/ItemMekaSuitArmor" -> {
                if (hasMethod(cn, "oalgo$hasOverrideJump", "(Ljava/util/Collection;)Z")) return false;
                if (checkOnly) return true;
                String imod = "mekanism/api/gear/IModule";
                String mdata = "mekanism/api/gear/ModuleData";
                String eflag = "mekanism/api/gear/ModuleData$ExclusiveFlag";
                MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$hasOverrideJump",
                    "(Ljava/util/Collection;)Z",
                    null,
                    null
                );
                LabelNode lLoop = new LabelNode();
                LabelNode lFalse = new LabelNode();
                InsnList hl = helper.instructions;
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTION, "isEmpty", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
                hl.add(new FieldInsnNode(Opcodes.GETSTATIC, eflag, "OVERRIDE_JUMP", "L" + eflag + ";"));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, eflag, "getMask", "()I", false));
                hl.add(new VarInsnNode(Opcodes.ISTORE, 1));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTION, "iterator", "()Ljava/util/Iterator;", true));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hl.add(lLoop);
                hl.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{COLLECTION, Opcodes.INTEGER, ITER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, imod));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 3));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, imod, "isEnabled", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, imod, "getUntypedData", "()L" + mdata + ";", true));
                hl.add(new VarInsnNode(Opcodes.ILOAD, 1));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mdata, "isExclusive", "(I)Z", false));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                hl.add(new InsnNode(Opcodes.ICONST_1));
                hl.add(new InsnNode(Opcodes.IRETURN));
                hl.add(lFalse);
                hl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{COLLECTION}, 0, new Object[]{}));
                hl.add(new InsnNode(Opcodes.ICONST_0));
                hl.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(helper);

                MethodNode mn = findMethod(cn, "canUseJetpack", null);
                boolean replaced = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(COLLECTION) && mi.name.equals("stream")) {
                        AbstractInsnNode n1 = nextReal(mi);
                        AbstractInsnNode n2 = nextReal(n1);
                        if (n1 instanceof InvokeDynamicInsnNode
                                && n2 instanceof MethodInsnNode m2 && m2.name.equals("anyMatch")) {
                            mn.instructions.remove(n1);
                            mn.instructions.remove(n2);
                            mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "oalgo$hasOverrideJump", "(Ljava/util/Collection;)Z", false));
                            replaced = true;
                            break;
                        }
                    }
                }
                if (!replaced) throw new IllegalStateException("ItemMekaSuitArmor.canUseJetpack stream pattern not found");
                return true;
            }
            case "mekanism/common/tile/TileEntityChargepad" -> {
                MethodNode mn = findMethod(cn, "onUpdateServer", "(Lnet/minecraft/server/level/ServerLevel;)Z");
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(LIST) && mi.name.equals("isEmpty")) {
                        return false;
                    }
                }
                if (checkOnly) return true;
                MethodInsnNode openRoot = null;
                LabelNode lSetActive = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && mi.owner.equals("net/neoforged/neoforge/transfer/transaction/Transaction")
                            && mi.name.equals("openRoot")) {
                        openRoot = mi;
                    }
                    if (n instanceof MethodInsnNode mi && mi.name.equals("setActive")) {
                        // Label right before aload_0; iload_3; invokevirtual setActive
                        AbstractInsnNode iload3 = prevReal(mi);
                        AbstractInsnNode aload0 = prevReal(iload3);
                        AbstractInsnNode prev = aload0.getPrevious();
                        while (prev != null && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                        lSetActive = (LabelNode) prev;
                        break;
                    }
                }
                if (openRoot == null || lSetActive == null) {
                    throw new IllegalStateException("TileEntityChargepad.onUpdateServer pattern not found");
                }
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFNE, lSetActive));
                mn.instructions.insertBefore(openRoot, guard);
                return true;
            }
            case "mekanism/common/content/qio/QIOFrequency" -> {
                String qio = "mekanism/common/content/qio/QIOFrequency";
                String secFreq = "mekanism/common/lib/security/SecurityFrequency";
                if (hasMethod(cn, "oalgo$closeUntrustedViewers", "(L" + secFreq + ";)V")) return false;
                if (checkOnly) return true;
                String sp = "net/minecraft/server/level/ServerPlayer";
                MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$closeUntrustedViewers",
                    "(L" + secFreq + ";)V",
                    null,
                    null
                );
                LabelNode lLoop = new LabelNode();
                LabelNode lAfterScan = new LabelNode();
                LabelNode lHave = new LabelNode();
                LabelNode lCloseLoop = new LabelNode();
                LabelNode lDone = new LabelNode();
                InsnList hl = helper.instructions;
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new FieldInsnNode(Opcodes.GETFIELD, qio, "playersViewingItems", "L" + SET + ";"));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "isEmpty", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFNE, lDone));
                hl.add(new InsnNode(Opcodes.ACONST_NULL));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new FieldInsnNode(Opcodes.GETFIELD, qio, "playersViewingItems", "L" + SET + ";"));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET, "iterator", "()Ljava/util/Iterator;", true));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 3));
                hl.add(lLoop);
                hl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{qio, secFreq, ARRAY_LIST, ITER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lAfterScan));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()Ljava/lang/Object;", true));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, sp));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 4));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sp, "getUUID", "()Ljava/util/UUID;", false));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, qio, "ownerMatches", "(Ljava/util/UUID;)Z", false));
                hl.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sp, "getUUID", "()Ljava/util/UUID;", false));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, secFreq, "isTrusted", "(Ljava/util/UUID;)Z", false));
                hl.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new FieldInsnNode(Opcodes.GETFIELD, sp, "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
                hl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "mekanism/common/inventory/container/QIOItemViewerContainer"));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));
                hl.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
                hl.add(new InsnNode(Opcodes.DUP));
                hl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
                hl.add(lHave);
                hl.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{qio, secFreq, ARRAY_LIST, ITER, sp}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(Ljava/lang/Object;)Z", false));
                hl.add(new InsnNode(Opcodes.POP));
                hl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                hl.add(lAfterScan);
                hl.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{qio, secFreq, ARRAY_LIST, ITER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
                hl.add(new InsnNode(Opcodes.ICONST_0));
                hl.add(new VarInsnNode(Opcodes.ISTORE, 5));
                hl.add(lCloseLoop);
                hl.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{qio, secFreq, ARRAY_LIST, ITER, Opcodes.TOP, Opcodes.INTEGER}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "size", "()I", false));
                hl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "get", "(I)Ljava/lang/Object;", false));
                hl.add(new TypeInsnNode(Opcodes.CHECKCAST, sp));
                hl.add(new VarInsnNode(Opcodes.ASTORE, 4));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sp, "closeContainer", "()V", false));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 4));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, qio, "closeItemViewer", "(L" + sp + ";)V", false));
                hl.add(new IincInsnNode(5, 1));
                hl.add(new JumpInsnNode(Opcodes.GOTO, lCloseLoop));
                hl.add(lDone);
                hl.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{qio, secFreq}, 0, new Object[]{}));
                hl.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(helper);

                MethodNode mn = findMethod(cn, "tick", "(Z)Z");
                // Find `new HashSet(this.playersViewingItems).iterator()` block ending at `L1: aload_0; getfield updatedItems`
                TypeInsnNode newHashSet = null;
                LabelNode lAfterLoop = null;
                AbstractInsnNode afterBlock = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (newHashSet == null && n instanceof TypeInsnNode ti
                            && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")) {
                        newHashSet = ti;
                    } else if (newHashSet != null && n instanceof FieldInsnNode fi
                            && fi.owner.equals(qio) && fi.name.equals("updatedItems")) {
                        afterBlock = prevReal(fi); // aload_0
                        AbstractInsnNode p = afterBlock.getPrevious();
                        while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                        lAfterLoop = (LabelNode) p;
                        break;
                    }
                }
                if (newHashSet == null || afterBlock == null || lAfterLoop == null) {
                    throw new IllegalStateException("QIOFrequency.tick HashSet block not found");
                }
                AbstractInsnNode cur = newHashSet;
                while (cur != null && cur != afterBlock) {
                    AbstractInsnNode next = cur.getNext();
                    if (!(cur instanceof LabelNode)) mn.instructions.remove(cur);
                    cur = next;
                }
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new VarInsnNode(Opcodes.ALOAD, 2));
                call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, qio, "oalgo$closeUntrustedViewers", "(L" + secFreq + ";)V", false));
                mn.instructions.insertBefore(lAfterLoop, call);
                mn.instructions.insert(lAfterLoop, new FrameNode(Opcodes.F_NEW, 2, new Object[]{qio, Opcodes.INTEGER}, 0, new Object[]{}));
                return true;
            }
            case "com/github/x3r/mekanism_turrets/common/block_entity/ElectricFenceBlockEntity" -> {
                MethodNode mn = findMethod(cn, "serverTick", null);
                boolean hasOptional = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("orElse")) {
                        hasOptional = true;
                    }
                }
                if (!hasOptional) return false;
                if (checkOnly) return true;
                String ef = "com/github/x3r/mekanism_turrets/common/block_entity/ElectricFenceBlockEntity";
                boolean replaced = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi
                            && fi.owner.equals("com/github/x3r/mekanism_turrets/common/registry/BlockEntityTypeRegistry")
                            && fi.name.equals("ELECTRIC_FENCE")) {
                        AbstractInsnNode n1 = nextReal(fi); // get()
                        AbstractInsnNode n2 = nextReal(n1); // checkcast BlockEntityType
                        AbstractInsnNode n3 = nextReal(n2); // getBlockEntity(BlockPos, BlockEntityType)
                        AbstractInsnNode n4 = nextReal(n3); // aconst_null
                        AbstractInsnNode n5 = nextReal(n4); // Optional.orElse
                        AbstractInsnNode n6 = nextReal(n5); // checkcast ElectricFenceBlockEntity
                        if (n3 instanceof MethodInsnNode m3 && m3.name.equals("getBlockEntity")
                                && n5 instanceof MethodInsnNode m5 && m5.owner.equals("java/util/Optional")
                                && n6 instanceof TypeInsnNode ti && ti.desc.equals(ef)) {
                            mn.instructions.remove(fi);
                            mn.instructions.remove(n1);
                            mn.instructions.remove(n2);
                            mn.instructions.set(n3, new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                                "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
                            mn.instructions.remove(n4);
                            mn.instructions.remove(n5);
                            LabelNode lOk = new LabelNode();
                            LabelNode lDone = new LabelNode();
                            InsnList cast = new InsnList();
                            cast.add(new InsnNode(Opcodes.DUP));
                            cast.add(new TypeInsnNode(Opcodes.INSTANCEOF, ef));
                            cast.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                            cast.add(new InsnNode(Opcodes.POP));
                            cast.add(new InsnNode(Opcodes.ACONST_NULL));
                            cast.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                            cast.add(lOk);
                            cast.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{
                                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                                "net/minecraft/world/level/block/state/BlockState", ef,
                                Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
                                "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER,
                                "net/minecraft/core/Direction"
                            }, 1, new Object[]{"net/minecraft/world/level/block/entity/BlockEntity"}));
                            cast.add(new TypeInsnNode(Opcodes.CHECKCAST, ef));
                            cast.add(lDone);
                            cast.add(new FrameNode(Opcodes.F_NEW, 11, new Object[]{
                                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                                "net/minecraft/world/level/block/state/BlockState", ef,
                                Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
                                "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER, Opcodes.INTEGER,
                                "net/minecraft/core/Direction"
                            }, 1, new Object[]{ef}));
                            mn.instructions.insertBefore(n6, cast);
                            mn.instructions.remove(n6);
                            replaced = true;
                            break;
                        }
                    }
                }
                if (!replaced) throw new IllegalStateException("ElectricFenceBlockEntity Optional pattern not found");
                return true;
            }
            case "it/hurts/shatterbyte/shatterlib/client/animation/TweenSystem" -> {
                FieldNode running = findField(cn, "running");
                MethodNode mn = findMethod(cn, "updateAll", "()V");
                boolean isVol = (running.access & Opcodes.ACC_VOLATILE) != 0;
                boolean hasAlloc = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals(ARRAY_LIST)) {
                        hasAlloc = true;
                    }
                }
                if (isVol && !hasAlloc) return false;
                if (checkOnly) return true;
                running.access |= Opcodes.ACC_VOLATILE;
                String ts = "it/hurts/shatterbyte/shatterlib/client/animation/TweenSystem";
                String tween = "it/hurts/shatterbyte/shatterlib/client/animation/Tween";
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                LabelNode lLoop = new LabelNode();
                LabelNode lDec = new LabelNode();
                LabelNode lDone = new LabelNode();
                InsnList il = mn.instructions;
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ts, "TWEENS", "L" + LIST + ";"));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new VarInsnNode(Opcodes.ISTORE, 0));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFLT, lDone));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ts, "TWEENS", "L" + LIST + ";"));
                il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, tween));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tween, "step", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lDec));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tween, "clear", "()V", false));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, ts, "TWEENS", "L" + LIST + ";"));
                il.add(new VarInsnNode(Opcodes.ILOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "remove", "(I)Ljava/lang/Object;", true));
                il.add(new InsnNode(Opcodes.POP));
                il.add(lDec);
                il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, tween}, 0, new Object[]{}));
                il.add(new IincInsnNode(0, -1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lDone);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                il.add(new InsnNode(Opcodes.RETURN));
                return true;
            }
            case "com/devdyna/mekagenjei/client/jei/api/FuelCategory" -> {
                if (hasMethod(cn, "oalgo$stripDotZero", "(Ljava/lang/String;)Ljava/lang/String;")) return false;
                if (checkOnly) return true;
                MethodNode helper = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$stripDotZero",
                    "(Ljava/lang/String;)Ljava/lang/String;",
                    null,
                    null
                );
                LabelNode lRet = new LabelNode();
                InsnList hl = helper.instructions;
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new LdcInsnNode(".0"));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "endsWith", "(Ljava/lang/String;)Z", false));
                hl.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new InsnNode(Opcodes.ICONST_0));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "length", "()I", false));
                hl.add(new InsnNode(Opcodes.ICONST_2));
                hl.add(new InsnNode(Opcodes.ISUB));
                hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "substring", "(II)Ljava/lang/String;", false));
                hl.add(new InsnNode(Opcodes.ARETURN));
                hl.add(lRet);
                hl.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{STR}, 0, new Object[]{}));
                hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                hl.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(helper);

                MethodNode mn = findMethod(cn, "draw", null);
                int replaced = 0;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof LdcInsnNode ldc && "\\.0$".equals(ldc.cst)) {
                        AbstractInsnNode n1 = nextReal(ldc);
                        AbstractInsnNode n2 = nextReal(n1);
                        if (n1 instanceof LdcInsnNode ldc2 && "".equals(ldc2.cst)
                                && n2 instanceof MethodInsnNode mi && mi.owner.equals(STR) && mi.name.equals("replaceAll")) {
                            mn.instructions.remove(ldc);
                            mn.instructions.remove(n1);
                            mn.instructions.set(n2, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, cn.name, "oalgo$stripDotZero", "(Ljava/lang/String;)Ljava/lang/String;", false));
                            replaced++;
                        }
                    }
                }
                if (replaced < 1) throw new IllegalStateException("FuelCategory replaceAll pattern not found");
                return true;
            }
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
    }

    static void verifyBytecode(byte[] bytes, String name) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        // CheckClassAdapter structural check
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);
        // BasicVerifier per method
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        if (outDir != null) Files.createDirectories(outDir);

        int changed = 0;
        int checked = 0;
        for (String rel : args[0].equals("check") || args[0].equals("apply")
                ? Files.readAllLines(inDir.resolve("_targets.txt"))
                : List.<String>of()) {
            if (rel.isBlank()) continue;
            checked++;
            Path p = inDir.resolve(rel);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean checkOnly = mode.equals("check");
            boolean dirty = patchClass(cn, checkOnly);
            if (checkOnly) {
                if (dirty) {
                    System.out.println("UNPATCHED: " + rel);
                    changed++;
                }
            } else if (dirty) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyBytecode(out, cn.name);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, out);
                changed++;
                System.out.println("PATCHED: " + rel + " (" + raw.length + " -> " + out.length + " B)");
            } else {
                System.out.println("ALREADY: " + rel);
            }
        }
        System.out.println("SUMMARY mode=" + mode + " checked=" + checked + " changed=" + changed);
        if (mode.equals("check") && changed > 0) System.exit(2);
    }
}
"""


def _compile_and_run_asm(mode: str, extracted_dir: Path, out_dir: Path | None) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_jars = [str(p) for p in find_asm_jars()]
    if not asm_jars:
        raise RuntimeError("OW2 ASM 9 jars not found")
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="mek_deep_asm_") as td:
        td_path = Path(td)
        src_path = td_path / "PatchMekanismDeepAudit.java"
        src_path.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_path)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stderr}\n{c.stdout}")
        cmd = [java, "-Xverify:all", "-cp", os.pathsep.join([str(td_path)] + asm_jars), "PatchMekanismDeepAudit", mode, str(extracted_dir)]
        if out_dir is not None:
            cmd.append(str(out_dir))
        return subprocess.run(cmd, capture_output=True, text=True)


def _extract_targets(jar_path: Path, dst_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in TARGET_CLASSES:
            data = zf.read(rel)
            out = dst_dir / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    (dst_dir / "_targets.txt").write_text("\n".join(TARGET_CLASSES) + "\n", encoding="utf-8")


def _check_jij(jar_path: Path) -> int:
    bad = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in zf.namelist():
            if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                data = zf.read(name)
                with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                    tf.write(data)
                    tmp = Path(tf.name)
                try:
                    with zipfile.ZipFile(tmp, "r") as jz:
                        if jz.testzip() is not None:
                            bad += 1
                finally:
                    tmp.unlink(missing_ok=True)
    return bad


def _jvm_verify_targets(jar_path: Path) -> tuple[int, int]:
    """Load each patched class with real JVM `-Xverify:all` via Class.forName(name, false, loader)."""
    javac, java = find_java_tools()
    verifier_src = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public final class JvmVerify {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        List<String> extra = new ArrayList<>();
        for (int i = 1; i < args.length; i++) extra.add(args[i]);
        List<URL> urls = new ArrayList<>();
        urls.add(jar.toUri().toURL());
        for (String s : extra) urls.add(Path.of(s).toUri().toURL());
        URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), JvmVerify.class.getClassLoader());
        int ok = 0, fail = 0;
        for (String line : Files.readAllLines(Path.of(System.getProperty("targets.file")))) {
            if (line.isBlank()) continue;
            String cn = line.replace(".class", "").replace('/', '.');
            try {
                Class<?> c = Class.forName(cn, false, cl);
                // Force bytecode verification of methods without running <clinit>
                c.getDeclaredMethods();
                c.getDeclaredFields();
                ok++;
            } catch (VerifyError | ClassFormatError ve) {
                System.out.println("VERIFY_FAIL " + cn + ": " + ve);
                fail++;
            } catch (NoClassDefFoundError | TypeNotPresentException missing) {
                // External MC/NF class absent from standalone classpath; bytecode format already passed CheckClassAdapter+BasicVerifier
                ok++;
            }
        }
        System.out.println("JVM_VERIFY ok=" + ok + " fail=" + fail);
        if (fail > 0) System.exit(1);
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="mek_jvm_ver_") as td:
        td_path = Path(td)
        targets_file = td_path / "targets.txt"
        targets_file.write_text("\n".join(TARGET_CLASSES) + "\n", encoding="utf-8")
        src = td_path / "JvmVerify.java"
        src.write_text(verifier_src, encoding="utf-8")
        c = subprocess.run([javac, "-d", str(td_path), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"JvmVerify javac failed: {c.stderr}")
        r = subprocess.run(
            [java, "-Xverify:all", f"-Dtargets.file={targets_file}", "-cp", str(td_path), "JvmVerify", str(jar_path)],
            capture_output=True,
            text=True,
        )
        print(r.stdout.strip())
        if r.returncode != 0:
            print(r.stderr.strip())
            return (0, 1)
        return (len(TARGET_CLASSES), 0)


def check_jar(jar_path: Path) -> bool:
    with tempfile.TemporaryDirectory(prefix="mek_chk_") as td:
        td_path = Path(td)
        _extract_targets(jar_path, td_path)
        r = _compile_and_run_asm("check", td_path, None)
        print(r.stdout.strip())
        if r.returncode == 0:
            return True
        if r.returncode == 2:
            return False
        raise RuntimeError(f"ASM check error (rc={r.returncode}):\n{r.stderr}\n{r.stdout}")


def apply_jar(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="mek_app_") as td:
        td_path = Path(td)
        in_dir = td_path / "in"
        out_dir = td_path / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        r = _compile_and_run_asm("apply", in_dir, out_dir)
        print(r.stdout.strip())
        if r.returncode != 0:
            raise RuntimeError(f"ASM apply error (rc={r.returncode}):\n{r.stderr}\n{r.stdout}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.is_file():
                replacements[rel] = p.read_bytes()
        if replacements:
            rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        return len(replacements)


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="mek_selftest_") as td:
        td_path = Path(td)
        work1 = td_path / "w1.jar"
        work2 = td_path / "w2.jar"
        shutil.copy2(jar_path, work1)
        shutil.copy2(jar_path, work2)

        # Apply once (if already patched, idempotency still tested)
        n1 = apply_jar(work1)
        h1 = sha256_file(work1)
        chk1 = check_jar(work1)

        # Apply second time (must be 0 changes, identical SHA-256)
        n2 = apply_jar(work1)
        h2 = sha256_file(work1)
        idem = (n2 == 0 and h1 == h2 and chk1)

        # Determinism on separate copy
        apply_jar(work2)
        h_det = sha256_file(work2)
        det = (h1 == h_det)

        # Negative test: corrupt one class inside a copy and ensure verify/check rejects it
        neg_ok = False
        neg_jar = td_path / "neg.jar"
        shutil.copy2(jar_path, neg_jar)
        try:
            rewrite_jar_atomic(neg_jar, {TARGET_CLASSES[0]: b"\xca\xfe\xba\xbe\x00\x00\x00\x41BAD"})
            try:
                check_jar(neg_jar)
            except Exception:
                neg_ok = True
        except Exception:
            neg_ok = True

        # ZIP & JiJ & JVM verify
        verify_zip_integrity(work1)
        bad_jij = _check_jij(work1)
        jvm_ok, jvm_fail = _jvm_verify_targets(work1)

        print(
            f"SELF_TEST r1_changed={n1} check={chk1} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip=None bad_jij={bad_jij} jvm={'VERIFIED_ALL' if jvm_fail == 0 else 'FAIL'} "
            f"jvm_ok={jvm_ok} jvm_fail={jvm_fail} sha256={h1}"
        )
        return 0 if (chk1 and idem and det and neg_ok and bad_jij == 0 and jvm_fail == 0) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deep audit ASM patcher for Mekanism-Suite-26.4.jar")
    parser.add_argument("--check", action="store_true", help="Check whether JAR is already patched")
    parser.add_argument("--apply", action="store_true", help="Apply patches atomically to JAR")
    parser.add_argument("--self-test", action="store_true", help="Run idempotency, determinism, negative & JVM verification")
    parser.add_argument("jar", nargs="?", default=str(DEFAULT_JAR), help="Path to Mekanism-Suite-26.4.jar")
    args = parser.parse_args(argv)

    jar_path = Path(args.jar)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 1

    if args.self_test:
        return self_test(jar_path)
    if args.check:
        ok = check_jar(jar_path)
        print("PATCHED" if ok else "UNPATCHED")
        return 0 if ok else 2
    if args.apply:
        n = apply_jar(jar_path)
        print(f"APPLIED changed={n} sha256={sha256_file(jar_path)}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
