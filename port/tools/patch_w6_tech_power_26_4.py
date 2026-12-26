#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 6 Tech Power & Endgame Suites (MC 26.4).

Patches 6 confirmed suites (Mekanism-Suite-26.4.jar passed clean static + log audit):
  1. Powah-26.4.0-alpha.jar (4 classes — C2S chunk force-loading):
     - NextEnergyConfigPacket.handleOnServer(ServerPlayer)
     - NextRedstoneModePacket.handleOnServer(ServerPlayer)
     - SetChannelPacket.handleOnServer(ServerPlayer)
     - SwitchGenModePacket.handleOnServer(ServerPlayer)
     Guard ServerLevel.getBlockEntity(BlockPos) with Level.isLoaded(BlockPos) via
     private static synthetic oalgo$getLoadedBlockEntity(Level, BlockPos) so C2S
     packets cannot force-load arbitrary unloaded chunks.

  2. FluxNetworks-26.4-8.1.0-SNAPSHOT.jar (3 classes — C2S chunk force-load + NBT crashes):
     - Messages.lambda$onTileNetwork$0: guard ServerLevel.getBlockEntity(BlockPos) with
       Level.isLoaded(BlockPos) (Wave 4 patched lambda$onDeviceBuffer$0 and missed this one).
     - FluxUtils.readGlobalPos(CompoundTag): use Identifier.tryParse with fallback to
       minecraft:overworld instead of throwing IdentifierException on malformed NBT.
     - PhantomFluxDevice.createDisplayItemStack(CompoundTag): use Identifier.tryParse
       with fallback to minecraft:air instead of throwing IdentifierException.

  3. Re-Avaritia-neoforge-26.4-1.4.4-release.jar (6 classes — P0/P1 crashes + logic bugs):
     - InfinityTridentItem.{getCurrentChanneling, getCurrentShockwave}: replace
       CompoundTag.getBoolean(...).orElseThrow() with .orElse(Boolean.FALSE).
     - SideConfigurationCardItem.loadConfigFromItem: replace
       CompoundTag.getCompound("SideConfig").orElseThrow() with getCompoundOrEmpty("SideConfig").
     - InfinityClockItem.{lambda$use$1, lambda$useOn$1}: replace
       CompoundTag.getInt("SpeedMultiplier").get() with .orElse(Integer.valueOf(1)).
     - NeutronCollectorTile.isEmpty() & NeutronCompressorTile.isEmpty(): check every
       ItemStack slot instead of fixed-size NonNullList.isEmpty() (always false).
     - InfinityClockMenu.quickMoveStack: return ItemStack.EMPTY cleanly (fixes broken
       duplicate <36 condition + empty [36,36) moveItemStackTo + System.out.println spam).

  4. McJty-Suite-26.4.jar (6 classes — C2S chunk force-load + Optional.get crash):
     - ShieldProjectorTileEntity.createEnchantedItem: guard Registry.get(...).get()
       with Optional.isPresent() so absent enchantments cannot throw NoSuchElementException.
     - PacketCloseContainerAndOpenCardGui.lambda$handle$0
     - PacketOpenBuilderGui.lambda$handle$0
     - PacketClickMover.lambda$handle$0
     - PacketNotifyServerClientReady.lambda$handle$0
     - PacketSendRecipe.lambda$handle$0
     Guard Level.getBlockEntity(BlockPos) with Level.isLoaded(BlockPos).

  5. Draconic-Suite-26.4.jar (4 classes — Identifier.parse crashes on NBT/spawner data):
     - SmeltingLogic.loadAdditionalNBT: skip malformed recipe keys via Identifier.tryParse.
     - TargetPos.readFromNBT: fall back to minecraft:overworld on malformed dim NBT.
     - WorldEntity.readWorldEntity: return null (entering existing Optional fallback) on
       malformed entity ID NBT.
     - ItemCore.useOn: rename original untouched to oalgo$useOnImpl + thin wrapper
       returning InteractionResult.FAIL on malformed spawner entity ID.

  6. compactmachines-neoforge-7.0.89.jar (1 class — client NPE / AssertionError):
     - ClientMachinePacketHandler.setMachineColor: rename original untouched to
       oalgo$setMachineColorImpl + thin wrapper returning early when client level,
       pos, dimension match, or target BlockEntity is null.

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (explicit
F_NEW frames in generated helpers; zero frame surgery on existing methods),
CheckClassAdapter (non-reflective), BasicVerifier, deterministic ZIP rewriting
preserving ZIP_STORED on nested jarjar JARs, signature stripping only on rewrite,
and atomic replacement.

Usage:
  py -B port/tools/patch_w6_tech_power_26_4.py --check <jar_or_dir> [...]
  py -B port/tools/patch_w6_tech_power_26_4.py --apply <jar_or_dir> [...]
Exit codes: 0 patched/up-to-date, 1 unpatched (--check), 2 error.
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

TARGET_JARS: dict[str, tuple[str, ...]] = {
    "Powah-26.4.0-alpha.jar": (
        "owmii/powah/network/packet/NextEnergyConfigPacket.class",
        "owmii/powah/network/packet/NextRedstoneModePacket.class",
        "owmii/powah/network/packet/SetChannelPacket.class",
        "owmii/powah/network/packet/SwitchGenModePacket.class",
    ),
    "FluxNetworks-26.4-8.1.0-SNAPSHOT.jar": (
        "sonar/fluxnetworks/register/Messages.class",
        "sonar/fluxnetworks/common/util/FluxUtils.class",
        "sonar/fluxnetworks/common/connection/PhantomFluxDevice.class",
    ),
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar": (
        "committee/nova/mods/avaritia/common/item/tools/infinity/InfinityTridentItem.class",
        "committee/nova/mods/avaritia/common/item/misc/SideConfigurationCardItem.class",
        "committee/nova/mods/avaritia/common/item/misc/InfinityClockItem.class",
        "committee/nova/mods/avaritia/common/tile/NeutronCollectorTile.class",
        "committee/nova/mods/avaritia/common/tile/NeutronCompressorTile.class",
        "committee/nova/mods/avaritia/common/menu/InfinityClockMenu.class",
    ),
    "McJty-Suite-26.4.jar": (
        "mcjty/rftoolsbuilder/modules/shield/blocks/ShieldProjectorTileEntity.class",
        "mcjty/rftoolsbuilder/modules/builder/network/PacketCloseContainerAndOpenCardGui.class",
        "mcjty/rftoolsbuilder/modules/builder/network/PacketOpenBuilderGui.class",
        "mcjty/rftoolsbuilder/modules/mover/network/PacketClickMover.class",
        "mcjty/rftoolsbuilder/modules/shield/network/PacketNotifyServerClientReady.class",
        "mcjty/rftoolsutility/compat/jei/PacketSendRecipe.class",
    ),
    "Draconic-Suite-26.4.jar": (
        "com/brandon3055/draconicevolution/blocks/tileentity/chest/SmeltingLogic.class",
        "com/brandon3055/brandonscore/utils/TargetPos.class",
        "com/brandon3055/brandonscore/worldentity/WorldEntity.class",
        "com/brandon3055/draconicevolution/items/ItemCore.class",
    ),
    "compactmachines-neoforge-7.0.89.jar": (
        "dev/compactmods/machines/client/machine/ClientMachinePacketHandler.class",
    ),
}

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW6TechPower {
    static final String OBJ = "java/lang/Object";
    static final String STR = "java/lang/String";
    static final String LIST = "java/util/List";
    static final String ITER = "java/util/Iterator";
    static final String OPT = "java/util/Optional";
    static final String BOOL = "java/lang/Boolean";
    static final String INT = "java/lang/Integer";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String COMPOUND_TAG = "net/minecraft/nbt/CompoundTag";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String ENCH_MUT = "net/minecraft/world/item/enchantment/ItemEnchantments$Mutable";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String O2I_MAP = "it/unimi/dsi/fastutil/objects/Object2IntOpenHashMap";
    static final String USE_ON_CTX = "net/minecraft/world/item/context/UseOnContext";
    static final String INT_RES = "net/minecraft/world/InteractionResult";
    static final String INT_RES_FAIL = "net/minecraft/world/InteractionResult$Fail";
    static final String SPAWNER_BE = "net/minecraft/world/level/block/entity/SpawnerBlockEntity";
    static final String BASE_SPAWNER = "net/minecraft/world/level/BaseSpawner";
    static final String SPAWN_DATA = "net/minecraft/world/level/SpawnData";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String GLOBAL_POS = "net/minecraft/core/GlobalPos";
    static final String MACHINE_COLOR = "dev/compactmods/machines/api/machine/MachineColor";
    static final String ITEM_STACK_WRAPPER = "committee/nova/mods/avaritia/api/common/wrapper/ItemStackWrapper";
    static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";

    static final String GET_LOADED_BE_NAME = "oalgo$getLoadedBlockEntity";
    static final String GET_LOADED_BE_DESC = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static void addGetLoadedBlockEntityHelper(ClassNode cn) {
        if (hasMethod(cn, GET_LOADED_BE_NAME, GET_LOADED_BE_DESC)) return;
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            GET_LOADED_BE_NAME,
            GET_LOADED_BE_DESC,
            null,
            null
        );
        LabelNode lRetNull = new LabelNode();
        LabelNode lLoaded = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
        h.instructions.add(lRetNull);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lLoaded);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);
    }

    static boolean patchGuardGetBlockEntity(ClassNode cn, String methodName, String methodDesc, boolean checkOnly) {
        MethodNode m = findMethod(cn, methodName, methodDesc);
        if (m == null) throw new IllegalStateException("Missing method " + cn.name + "." + methodName + methodDesc);
        if (hasMethod(cn, GET_LOADED_BE_NAME, GET_LOADED_BE_DESC)) return false;
        int replaced = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.name.equals("getBlockEntity")
                && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";")
                && (mi.owner.equals(LEVEL) || mi.owner.equals(SERVER_LEVEL))) {
                replaced++;
                if (!checkOnly) {
                    m.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, GET_LOADED_BE_NAME, GET_LOADED_BE_DESC, false
                    ));
                }
            }
        }
        if (replaced == 0) throw new IllegalStateException("Expected getBlockEntity in " + cn.name + "." + methodName);
        if (!checkOnly) addGetLoadedBlockEntityHelper(cn);
        return true;
    }

    static void addParseOrDefaultHelper(ClassNode cn, String helperName, String defaultPath) {
        String desc = "(L" + STR + ";)L" + IDENTIFIER + ";";
        if (hasMethod(cn, helperName, desc)) return;
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName,
            desc,
            null,
            null
        );
        LabelNode lFallback = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", desc, false));
        h.instructions.add(new InsnNode(Opcodes.DUP));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        // lFallback reached from IFNULL(aloa 0) with stack=[] or IFNULL(dup) with stack=[null] -> keep clean with VarInsn!
        // Rewrite cleanly with explicit local store so both branches enter with empty stack.
        h.instructions.clear();
        LabelNode lRet = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", desc, false));
        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        h.instructions.add(lFallback);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{STR}, 0, new Object[]{}));
        h.instructions.add(new LdcInsnNode(defaultPath));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "withDefaultNamespace", desc, false));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.instructions.add(lRet);
        h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{STR, IDENTIFIER}, 0, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new InsnNode(Opcodes.ARETURN));
        h.maxStack = 2;
        h.maxLocals = 2;
        cn.methods.add(h);
    }

    static boolean patchIdParseToDefault(ClassNode cn, String methodName, String methodDesc, String helperName, String defaultPath, boolean checkOnly) {
        MethodNode m = findMethod(cn, methodName, methodDesc);
        if (m == null) throw new IllegalStateException("Missing method " + cn.name + "." + methodName + methodDesc);
        String desc = "(L" + STR + ";)L" + IDENTIFIER + ";";
        if (hasMethod(cn, helperName, desc)) return false;
        int replaced = 0;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && mi.owner.equals(IDENTIFIER)
                && mi.name.equals("parse")
                && mi.desc.equals(desc)) {
                replaced++;
                if (!checkOnly) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, desc, false));
                }
            }
        }
        if (replaced == 0) throw new IllegalStateException("Expected Identifier.parse in " + cn.name + "." + methodName);
        if (!checkOnly) addParseOrDefaultHelper(cn, helperName, defaultPath);
        return true;
    }

    static boolean patchAvaritiaTrident(ClassNode cn, boolean checkOnly) {
        boolean dirty = false;
        for (String name : new String[]{"getCurrentChanneling", "getCurrentShockwave"}) {
            MethodNode m = findMethod(cn, name, "(L" + ITEM_STACK + ";)Z");
            if (m == null) throw new IllegalStateException("Missing " + cn.name + "." + name);
            boolean found = false;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(OPT)
                    && mi.name.equals("orElseThrow")
                    && mi.desc.equals("()L" + OBJ + ";")) {
                    found = true;
                    dirty = true;
                    if (!checkOnly) {
                        InsnList rep = new InsnList();
                        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, BOOL, "FALSE", "L" + BOOL + ";"));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "orElse", "(L" + OBJ + ";)L" + OBJ + ";", false));
                        m.instructions.insertBefore(mi, rep);
                        m.instructions.remove(mi);
                    }
                    break;
                }
            }
            if (!found) {
                boolean already = false;
                for (AbstractInsnNode n : m.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(OPT) && mi.name.equals("orElse")) {
                        already = true;
                        break;
                    }
                }
                if (!already) throw new IllegalStateException("Unexpected bytecode in " + cn.name + "." + name);
            }
        }
        return dirty;
    }

    static boolean patchSideConfigCard(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "loadConfigFromItem", null);
        if (m == null) throw new IllegalStateException("Missing loadConfigFromItem");
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                && mi.owner.equals(COMPOUND_TAG)
                && mi.name.equals("getCompound")
                && mi.desc.equals("(L" + STR + ";)L" + OPT + ";")) {
                AbstractInsnNode n1 = n.getNext();
                while (n1 != null && n1.getOpcode() == -1) n1 = n1.getNext();
                AbstractInsnNode n2 = (n1 != null) ? n1.getNext() : null;
                while (n2 != null && n2.getOpcode() == -1) n2 = n2.getNext();
                if (n1 instanceof MethodInsnNode m1 && m1.owner.equals(OPT) && m1.name.equals("orElseThrow")
                    && n2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && t2.desc.equals(COMPOUND_TAG)) {
                    if (!checkOnly) {
                        m.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getCompoundOrEmpty",
                            "(L" + STR + ";)L" + COMPOUND_TAG + ";", false
                        ));
                        m.instructions.remove(n1);
                        m.instructions.remove(n2);
                    }
                    return true;
                }
            }
        }
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(COMPOUND_TAG) && mi.name.equals("getCompoundOrEmpty")) {
                return false;
            }
        }
        throw new IllegalStateException("Unexpected bytecode in SideConfigurationCardItem.loadConfigFromItem");
    }

    static boolean patchInfinityClockItem(ClassNode cn, boolean checkOnly) {
        boolean dirty = false;
        for (String name : new String[]{"lambda$use$1", "lambda$useOn$1"}) {
            MethodNode m = findMethod(cn, name, null);
            if (m == null) throw new IllegalStateException("Missing " + cn.name + "." + name);
            boolean sawGet = false;
            boolean sawOrElse = false;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals(OPT) && mi.name.equals("get") && mi.desc.equals("()L" + OBJ + ";")) {
                    sawGet = true;
                    dirty = true;
                    if (!checkOnly) {
                        InsnList rep = new InsnList();
                        rep.add(new InsnNode(Opcodes.ICONST_1));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INT, "valueOf", "(I)L" + INT + ";", false));
                        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "orElse", "(L" + OBJ + ";)L" + OBJ + ";", false));
                        m.instructions.insertBefore(mi, rep);
                        m.instructions.remove(mi);
                    }
                } else if (n instanceof MethodInsnNode mi && mi.owner.equals(OPT) && mi.name.equals("orElse")) {
                    sawOrElse = true;
                }
            }
            if (!sawGet && !sawOrElse) {
                throw new IllegalStateException("Unexpected bytecode in " + cn.name + "." + name);
            }
        }
        return dirty;
    }

    static boolean patchTileIsEmpty(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "isEmpty", "()Z");
        if (m == null) throw new IllegalStateException("Missing " + cn.name + ".isEmpty()Z");
        if (hasMethod(cn, "oalgo$allEmpty", "(L" + LIST + ";)Z")) return false;
        boolean found = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(NON_NULL_LIST) && mi.name.equals("isEmpty")) {
                found = true;
                break;
            }
        }
        if (!found) throw new IllegalStateException("Expected NonNullList.isEmpty in " + cn.name + ".isEmpty");
        if (!checkOnly) {
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getInventory", "()L" + ITEM_STACK_WRAPPER + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK_WRAPPER, "getStacks", "()L" + NON_NULL_LIST + ";", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$allEmpty", "(L" + LIST + ";)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.maxStack = 1;
            m.maxLocals = 1;

            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$allEmpty",
                "(L" + LIST + ";)Z",
                null,
                null
            );
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            LabelNode lNext = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            h.instructions.add(lLoop);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LIST, ITER}, 0, new Object[]{}));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
            h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lNext);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LIST, ITER}, 0, new Object[]{}));
            h.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            h.instructions.add(lDone);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LIST, ITER}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_1));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 1;
            h.maxLocals = 2;
            cn.methods.add(h);
        }
        return true;
    }

    static boolean patchInfinityClockMenu(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)L" + ITEM_STACK + ";");
        if (m == null) throw new IllegalStateException("Missing InfinityClockMenu.quickMoveStack");
        boolean hasSysOut = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof FieldInsnNode f && f.owner.equals("java/lang/System") && f.name.equals("out")) {
                hasSysOut = true;
                break;
            }
        }
        if (!hasSysOut) {
            if (m.instructions.size() <= 4) return false;
            throw new IllegalStateException("Unexpected bytecode in InfinityClockMenu.quickMoveStack");
        }
        if (!checkOnly) {
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.maxStack = 1;
            m.maxLocals = 3;
        }
        return true;
    }

    static boolean patchShieldProjector(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "createEnchantedItem", null);
        if (m == null) throw new IllegalStateException("Missing ShieldProjectorTileEntity.createEnchantedItem");
        String hName = "oalgo$setEnchantmentIfPresent";
        String hDesc = "(L" + ENCH_MUT + ";L" + OPT + ";I)V";
        if (hasMethod(cn, hName, hDesc)) return false;

        AbstractInsnNode[] insns = m.instructions.toArray();
        for (int i = 0; i < insns.length; i++) {
            if (insns[i] instanceof MethodInsnNode mi && mi.owner.equals(OPT) && mi.name.equals("get") && mi.desc.equals("()L" + OBJ + ";")) {
                // Sequence: Optional.get(), CHECKCAST Holder, ILOAD 3, Mutable.set(Holder, int)V
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.CHECKCAST && t1.desc.equals(HOLDER)
                    && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                    && n3 instanceof MethodInsnNode m3 && m3.owner.equals(ENCH_MUT) && m3.name.equals("set")) {
                    if (!checkOnly) {
                        m.instructions.remove(mi);
                        m.instructions.remove(n1);
                        m.instructions.set(n3, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

                        MethodNode h = new MethodNode(
                            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            hName, hDesc, null, null
                        );
                        LabelNode lSkip = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
                        h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
                        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENCH_MUT, "set", "(L" + HOLDER + ";I)V", false));
                        h.instructions.add(lSkip);
                        h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ENCH_MUT, OPT, Opcodes.INTEGER}, 0, new Object[]{}));
                        h.instructions.add(new InsnNode(Opcodes.RETURN));
                        h.maxStack = 3;
                        h.maxLocals = 3;
                        cn.methods.add(h);
                    }
                    return true;
                }
            }
        }
        throw new IllegalStateException("Unexpected bytecode in ShieldProjectorTileEntity.createEnchantedItem");
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && n.getOpcode() == -1) n = n.getNext();
        return n;
    }

    static boolean patchSmeltingLogic(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "loadAdditionalNBT", "(L" + COMPOUND_TAG + ";)V");
        if (m == null) throw new IllegalStateException("Missing SmeltingLogic.loadAdditionalNBT");
        String hName = "oalgo$putIfValidId";
        String hDesc = "(L" + O2I_MAP + ";L" + OBJ + ";I)I";
        if (hasMethod(cn, hName, hDesc)) return false;

        MethodInsnNode parseNode = null;
        MethodInsnNode putNode = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER) && mi.name.equals("parse")) {
                parseNode = mi;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals(O2I_MAP) && mi.name.equals("put") && mi.desc.equals("(L" + OBJ + ";I)I")) {
                putNode = mi;
            }
        }
        if (parseNode == null || putNode == null) {
            throw new IllegalStateException("Unexpected bytecode in SmeltingLogic.loadAdditionalNBT");
        }
        if (!checkOnly) {
            m.instructions.remove(parseNode);
            m.instructions.set(putNode, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                hName, hDesc, null, null
            );
            LabelNode lSkip = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, STR));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(L" + STR + ";)L" + IDENTIFIER + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, O2I_MAP, "put", "(L" + OBJ + ";I)I", false));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.instructions.add(lSkip);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{O2I_MAP, OBJ, Opcodes.INTEGER, IDENTIFIER}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ICONST_0));
            h.instructions.add(new InsnNode(Opcodes.IRETURN));
            h.maxStack = 3;
            h.maxLocals = 4;
            cn.methods.add(h);
        }
        return true;
    }

    static boolean patchWorldEntity(ClassNode cn, boolean checkOnly) {
        MethodNode m = findMethod(cn, "readWorldEntity", "(L" + COMPOUND_TAG + ";)L" + cn.name + ";");
        if (m == null) throw new IllegalStateException("Missing WorldEntity.readWorldEntity");
        String hName = "oalgo$getValueByString";
        String hDesc = "(L" + REGISTRY + ";L" + STR + ";)L" + OBJ + ";";
        if (hasMethod(cn, hName, hDesc)) return false;

        MethodInsnNode parseNode = null;
        MethodInsnNode getValNode = null;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(IDENTIFIER) && mi.name.equals("parse")) {
                parseNode = mi;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals(REGISTRY) && mi.name.equals("getValue") && mi.desc.equals("(L" + IDENTIFIER + ";)L" + OBJ + ";")) {
                getValNode = mi;
            }
        }
        if (parseNode == null || getValNode == null) {
            throw new IllegalStateException("Unexpected bytecode in WorldEntity.readWorldEntity");
        }
        if (!checkOnly) {
            m.instructions.remove(parseNode);
            m.instructions.set(getValNode, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, hName, hDesc, false));

            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                hName, hDesc, null, null
            );
            LabelNode lNull = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(L" + STR + ";)L" + IDENTIFIER + ";", false));
            h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "getValue", "(L" + IDENTIFIER + ";)L" + OBJ + ";", true));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(lNull);
            h.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{REGISTRY, STR}, 0, new Object[]{}));
            h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.maxStack = 2;
            h.maxLocals = 3;
            cn.methods.add(h);
        }
        return true;
    }

    static boolean patchItemCore(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + USE_ON_CTX + ";)L" + INT_RES + ";";
        String implName = "oalgo$useOnImpl";
        if (hasMethod(cn, implName, desc)) return false;
        MethodNode orig = findMethod(cn, "useOn", desc);
        if (orig == null) throw new IllegalStateException("Missing ItemCore.useOn");
        if (!checkOnly) {
            orig.name = implName;
            orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

            MethodNode check = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isSpawnerIdValid",
                "(L" + USE_ON_CTX + ";)Z",
                null,
                null
            );
            LabelNode lTrue = new LabelNode();
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, USE_ON_CTX, "getLevel", "()L" + LEVEL + ";", false));
            check.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            check.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, USE_ON_CTX, "getClickedPos", "()L" + BLOCK_POS + ";", false));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            check.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            check.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, SPAWNER_BE));
            check.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            check.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SPAWNER_BE));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPAWNER_BE, "getSpawner", "()L" + BASE_SPAWNER + ";", false));
            check.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, BASE_SPAWNER, "nextSpawnData", "L" + SPAWN_DATA + ";"));
            check.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            check.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPAWN_DATA, "getEntityToSpawn", "()L" + COMPOUND_TAG + ";", false));
            check.instructions.add(new LdcInsnNode("id"));
            check.instructions.add(new LdcInsnNode(""));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COMPOUND_TAG, "getStringOr", "(L" + STR + ";L" + STR + ";)L" + STR + ";", false));
            check.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STR, "isEmpty", "()Z", false));
            check.instructions.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
            check.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            check.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IDENTIFIER, "tryParse", "(L" + STR + ";)L" + IDENTIFIER + ";", false));
            LabelNode lFalse = new LabelNode();
            check.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            check.instructions.add(lTrue);
            check.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{USE_ON_CTX}, 0, new Object[]{}));
            check.instructions.add(new InsnNode(Opcodes.ICONST_1));
            check.instructions.add(new InsnNode(Opcodes.IRETURN));
            check.instructions.add(lFalse);
            check.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{USE_ON_CTX, LEVEL, BLOCK_ENTITY, SPAWN_DATA, STR}, 0, new Object[]{}));
            check.instructions.add(new InsnNode(Opcodes.ICONST_0));
            check.instructions.add(new InsnNode(Opcodes.IRETURN));
            check.maxStack = 3;
            check.maxLocals = 5;
            cn.methods.add(check);

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC, "useOn", desc, null, null);
            LabelNode lOk = new LabelNode();
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isSpawnerIdValid", "(L" + USE_ON_CTX + ";)Z", false));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            wrap.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, INT_RES, "FAIL", "L" + INT_RES_FAIL + ";"));
            wrap.instructions.add(new InsnNode(Opcodes.ARETURN));
            wrap.instructions.add(lOk);
            wrap.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, USE_ON_CTX}, 0, new Object[]{}));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, implName, desc, false));
            wrap.instructions.add(new InsnNode(Opcodes.ARETURN));
            wrap.maxStack = 2;
            wrap.maxLocals = 2;
            cn.methods.add(wrap);
        }
        return true;
    }

    static boolean patchClientMachinePacketHandler(ClassNode cn, boolean checkOnly) {
        String desc = "(L" + GLOBAL_POS + ";L" + MACHINE_COLOR + ";)V";
        String implName = "oalgo$setMachineColorImpl";
        if (hasMethod(cn, implName, desc)) return false;
        MethodNode orig = findMethod(cn, "setMachineColor", desc);
        if (orig == null) throw new IllegalStateException("Missing ClientMachinePacketHandler.setMachineColor");
        if (!checkOnly) {
            orig.name = implName;
            orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

            MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "setMachineColor", desc, null, null);
            LabelNode lRet = new LabelNode();
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
            wrap.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "level", "L" + CLIENT_LEVEL + ";"));
            wrap.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLOBAL_POS, "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRet));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GLOBAL_POS, "pos", "()L" + BLOCK_POS + ";", false));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
            wrap.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            wrap.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            wrap.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, implName, desc, false));
            wrap.instructions.add(lRet);
            wrap.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{GLOBAL_POS, MACHINE_COLOR}, 0, new Object[]{}));
            wrap.instructions.add(new InsnNode(Opcodes.RETURN));
            wrap.maxStack = 2;
            wrap.maxLocals = 3;
            cn.methods.add(wrap);
        }
        return true;
    }

    static boolean applyTransform(String className, ClassNode cn, boolean checkOnly) {
        return switch (className) {
            case "owmii/powah/network/packet/NextEnergyConfigPacket",
                 "owmii/powah/network/packet/NextRedstoneModePacket",
                 "owmii/powah/network/packet/SetChannelPacket",
                 "owmii/powah/network/packet/SwitchGenModePacket" ->
                patchGuardGetBlockEntity(cn, "handleOnServer", "(Lnet/minecraft/server/level/ServerPlayer;)V", checkOnly);
            case "sonar/fluxnetworks/register/Messages" ->
                patchGuardGetBlockEntity(cn, "lambda$onTileNetwork$0", null, checkOnly);
            case "sonar/fluxnetworks/common/util/FluxUtils" ->
                patchIdParseToDefault(cn, "readGlobalPos", "(L" + COMPOUND_TAG + ";)L" + GLOBAL_POS + ";", "oalgo$parseDimOrOverworld", "overworld", checkOnly);
            case "sonar/fluxnetworks/common/connection/PhantomFluxDevice" ->
                patchIdParseToDefault(cn, "createDisplayItemStack", "(L" + COMPOUND_TAG + ";)L" + ITEM_STACK + ";", "oalgo$parseItemOrAir", "air", checkOnly);
            case "committee/nova/mods/avaritia/common/item/tools/infinity/InfinityTridentItem" ->
                patchAvaritiaTrident(cn, checkOnly);
            case "committee/nova/mods/avaritia/common/item/misc/SideConfigurationCardItem" ->
                patchSideConfigCard(cn, checkOnly);
            case "committee/nova/mods/avaritia/common/item/misc/InfinityClockItem" ->
                patchInfinityClockItem(cn, checkOnly);
            case "committee/nova/mods/avaritia/common/tile/NeutronCollectorTile",
                 "committee/nova/mods/avaritia/common/tile/NeutronCompressorTile" ->
                patchTileIsEmpty(cn, checkOnly);
            case "committee/nova/mods/avaritia/common/menu/InfinityClockMenu" ->
                patchInfinityClockMenu(cn, checkOnly);
            case "mcjty/rftoolsbuilder/modules/shield/blocks/ShieldProjectorTileEntity" ->
                patchShieldProjector(cn, checkOnly);
            case "mcjty/rftoolsbuilder/modules/builder/network/PacketCloseContainerAndOpenCardGui",
                 "mcjty/rftoolsbuilder/modules/builder/network/PacketOpenBuilderGui",
                 "mcjty/rftoolsbuilder/modules/mover/network/PacketClickMover",
                 "mcjty/rftoolsbuilder/modules/shield/network/PacketNotifyServerClientReady",
                 "mcjty/rftoolsutility/compat/jei/PacketSendRecipe" ->
                patchGuardGetBlockEntity(cn, "lambda$handle$0", null, checkOnly);
            case "com/brandon3055/draconicevolution/blocks/tileentity/chest/SmeltingLogic" ->
                patchSmeltingLogic(cn, checkOnly);
            case "com/brandon3055/brandonscore/utils/TargetPos" ->
                patchIdParseToDefault(cn, "readFromNBT", "(L" + COMPOUND_TAG + ";)L" + cn.name + ";", "oalgo$parseDimOrOverworld", "overworld", checkOnly);
            case "com/brandon3055/brandonscore/worldentity/WorldEntity" ->
                patchWorldEntity(cn, checkOnly);
            case "com/brandon3055/draconicevolution/items/ItemCore" ->
                patchItemCore(cn, checkOnly);
            case "dev/compactmods/machines/client/machine/ClientMachinePacketHandler" ->
                patchClientMachinePacketHandler(cn, checkOnly);
            default -> throw new IllegalArgumentException("Unknown target class: " + className);
        };
    }

    static void verifyBytes(byte[] data, String label) throws Exception {
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassNode vn = new ClassNode();
        new ClassReader(data).accept(new CheckClassAdapter(vn, false), 0);
        int okMethods = 0;
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            okMethods++;
        }
        String checkOut = sw.toString();
        if (!checkOut.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter errors on " + label + ":\n" + checkOut);
        }
    }

    public static void main(String[] args) throws Exception {
        // args[0] = "check" | "apply"
        // args[1] = inputDir (extracted .class files by relative path)
        // args[2] = outputDir (only written on apply)
        // args[3..] = relative .class paths
        boolean checkOnly = args[0].equals("check");
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        int pending = 0;
        int ok = 0;
        int fail = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            String internal = rel.substring(0, rel.length() - 6);
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean dirty = applyTransform(internal, cn, checkOnly);
            if (dirty) {
                pending++;
                if (!checkOnly) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    try {
                        verifyBytes(out, rel);
                        ok++;
                    } catch (Throwable t) {
                        fail++;
                        System.err.println("VERIFY_FAIL " + rel + ": " + t);
                        t.printStackTrace(System.err);
                        continue;
                    }
                    Path dest = outDir.resolve(rel);
                    Files.createDirectories(dest.getParent());
                    Files.write(dest, out);
                    System.out.println("PATCHED " + rel);
                } else {
                    System.out.println("PENDING " + rel);
                }
            } else {
                // Always verify existing bytes with CheckClassAdapter + BasicVerifier in check mode too
                if (checkOnly) {
                    try {
                        verifyBytes(raw, rel);
                        ok++;
                    } catch (Throwable t) {
                        fail++;
                        System.err.println("VERIFY_FAIL " + rel + ": " + t);
                    }
                }
            }
        }
        System.out.println("RESULT mode=" + args[0] + " pending=" + pending + " ok=" + ok + " fail=" + fail);
        if (fail > 0) System.exit(2);
        if (checkOnly && pending > 0) System.exit(1);
    }
}
"""


def compile_helper(tmp_dir: Path, asm_cp: str, javac: str) -> Path:
    src = tmp_dir / "PatchW6TechPower.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    out_dir = tmp_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(out_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise RuntimeError("javac failed compiling PatchW6TechPower.java")
    return out_dir


def resolve_inputs(items: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for item in items:
        p = Path(item)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
            else:
                raise FileNotFoundError(f"Unrecognized target JAR name: {p.name}")
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    if not found:
        raise FileNotFoundError("No Wave 6 tech-power target JARs found in inputs.")
    return [found[name] for name in TARGET_JARS if name in found]


def rewrite_jar_with_patches(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".w6tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                name = zi.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    continue
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                out_zi = zipfile.ZipInfo(name, date_time=zi.date_time)
                out_zi.compress_type = (
                    zipfile.ZIP_STORED
                    if (zi.is_dir() or name.endswith(".jar") or zi.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                out_zi.external_attr = zi.external_attr
                out_zi.internal_attr = zi.internal_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = zi.extra
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def process_jar(jar_path: Path, classes: tuple[str, ...], helper_dir: Path, asm_cp: str, java_exe: str, check_only: bool) -> int:
    with tempfile.TemporaryDirectory(prefix="w6tp_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in classes:
                if rel not in names:
                    raise RuntimeError(f"Missing expected class {rel} in {jar_path.name}")
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
        cmd = [
            java_exe,
            "-cp",
            f"{helper_dir}{os.pathsep}{asm_cp}",
            "PatchW6TechPower",
            "check" if check_only else "apply",
            str(in_dir),
            str(out_dir),
            *classes,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        print(f"=== {jar_path.name} ===")
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode == 2:
            return 2
        if check_only:
            return proc.returncode
        replacements: dict[str, bytes] = {}
        for rel in classes:
            cand = out_dir / rel
            if cand.is_file():
                replacements[rel] = cand.read_bytes()
        if replacements:
            rewrite_jar_with_patches(jar_path, replacements)
            print(f"WROTE {jar_path.name} ({len(replacements)} classes) sha256={sha256_file(jar_path)}")
        else:
            print(f"UNCHANGED {jar_path.name} sha256={sha256_file(jar_path)}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 6 tech-power OW2 ASM 9.x patcher (MC 26.4).")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if any pending.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically.")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars.")
    ap.add_argument("paths", nargs="+", help="JAR files or directory containing them.")
    args = ap.parse_args()

    try:
        jars = resolve_inputs(args.paths)
        javac, java_exe = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="w6tp_build_") as td:
        helper_dir = compile_helper(Path(td), asm_cp, javac)
        pending_any = False
        for jar_path in jars:
            rc = process_jar(
                jar_path,
                TARGET_JARS[jar_path.name],
                helper_dir,
                asm_cp,
                java_exe,
                check_only=args.check,
            )
            if rc == 2:
                return 2
            if rc == 1:
                pending_any = True
        return 1 if (args.check and pending_any) else 0


if __name__ == "__main__":
    sys.exit(main())
