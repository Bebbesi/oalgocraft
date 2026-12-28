#!/usr/bin/env python3
"""NM-15 (MC 26.4 / NeoForge 26.4.0.32-beta) heavy tech & space Create addon patcher.

Deterministic, idempotent --apply / --check OW2 ASM 9.x patcher for Create-Suite-26.4.jar
covering confirmed runtime/security/data bugs across the audited tech & space addons:
  1. createatomic (1 class)
     - com/mrh0/createatomic/network/ServerPayloadHandler:
       Guard lambda$handleObservePayload$0 (playBidirectional ObservePacketPayload)
       with instanceof ServerPlayer, non-null pos/level, level.isLoaded(pos), and
       isWithinBlockInteractionRange(pos, 16.0) to eliminate unchecked cast and
       prevent arbitrary unloaded-chunk force-loading / remote BE probing.
  2. electroenergetics (5 classes)
     - com/george_vi/electroenergetics/content/energy_meter/ChangeEnergyMeterStatePacket:
       Guard handle(ServerPlayer) with player != null, !isSpectator(), pos != null,
       level.isLoaded(pos), and isWithinBlockInteractionRange(pos, 16.0).
     - com/george_vi/electroenergetics/content/wire_spool/ChangeLengthWirePacket:
       Fix copy-paste bug where pos2 == null fell back to connection.node1() instead
       of connection.node2() (yielding distanceTo == 0), and guard handle(ServerPlayer)
       with !isSpectator(), loaded endpoints, and NaN-safe proximity check along the
       interpolated wire point (<= 24 blocks).
     - com/george_vi/electroenergetics/simulation/RequestVoltageDataPacket:
       Guard handle(ServerPlayer) against null SimulationTicker.lastResults (before
       first sim tick or while tick-frozen), null voltages/circuitBuilder/nodeIndexes,
       non-positive microTicks, and out-of-range node index before System.arraycopy.
     - com/george_vi/electroenergetics/content/wire/interaction/InteractDetachedNodePacket:
       Guard handle(ServerPlayer) with !isSpectator(), loaded node sourcePos, and
       isWithinBlockInteractionRange(sourcePos, 16.0).
     - com/george_vi/electroenergetics/content/wire/interaction/InteractWirePacket:
       Guard handle(ServerPlayer) with !isSpectator(), loaded wire endpoints, and
       NaN-safe proximity check along the interpolated wire point (<= 24 blocks).
  3. creatingspace (5 classes)
     - com/rae/creatingspace/content/rocket/engine/table/EngineerTableMenu:
       Fix off-by-one bug in quickMoveStack (index < 2 -> index < 1 and player slot
       range start 2 -> 1; menu has 1 table output slot at index 0) and add slot
       index bounds guard.
     - com/rae/creatingspace/content/life_support/spacesuit/UpgradableEquipmentMenu:
       Fix saveData(ItemStack) so DataComponents.CONTAINER stores only slot 0 (or
       removes the component when empty, matching UpgradableEquipment.setUpgrade)
       instead of serializing all 37 slots including the player's entire 36-slot
       inventory into the spacesuit ItemStack. Add slot index bounds guard to
       quickMoveStack.
     - com/rae/creatingspace/content/rocket/network/RocketContraptionDisassemblePacket:
       Guard handle(ServerPlayer) with !isSpectator() and passenger or proximity
       (<= 16 blocks) check on the target RocketContraptionEntity.
     - com/rae/creatingspace/content/rocket/network/RocketScheduleEditPacket:
       Guard handle(ServerPlayer) with !isSpectator(), non-null schedule, and
       passenger or proximity (<= 16 blocks) check on the target rocket entity.
     - com/rae/creatingspace/mixin/kinetics/BacktankBlockEntityMixin:
       Replace Objects.requireNonNull(this.getLevel()) crash in onTick with a clean
       early return when level == null (virtual/ponder/uninitialized BlockEntity).
  4. createmechanicalcompanion (1 class)
     - net/myr/createmechanicalcompanion/screen/WolfMenu:
       Guard quickMoveStack(Player, int) with index bounds check and slots.size() >= 45
       (prevents IndexOutOfBoundsException if wolf.getItemHandler() == null leaves
       only 36 player slots while quickMoveStack addresses slots 9..45).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit F_FULL FrameNodes, CheckClassAdapter + BasicVerifier verification,
STORED nested-jar preservation (size, compressedSize, CRC32), atomic replace,
and testzip().

Usage:
  py port/tools/patch_nm15_tech_space_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_nm15_tech_space_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]

Exit codes:
  0  patched / already patched
  1  unpatched (--check)
  2  error
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    verify_zip_integrity,
)

TARGET_JAR = "Create-Suite-26.4.jar"

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class Nm15TechSpacePatcher {
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String VEC3I = "net/minecraft/core/Vec3i";
    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String ENTITY = "net/minecraft/world/entity/Entity";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String SLOT = "net/minecraft/world/inventory/Slot";
    private static final String NON_NULL_LIST = "net/minecraft/core/NonNullList";
    private static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    private static final String DATA_COMPONENT_TYPE = "net/minecraft/core/component/DataComponentType";
    private static final String ITEM_CONTAINER_CONTENTS = "net/minecraft/world/item/component/ItemContainerContents";
    private static final String IPAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";

    private static final String OBSERVE_PAYLOAD = "com/mrh0/createatomic/network/ObservePacketPayload";
    private static final String IN_WORLD_NODE = "com/george_vi/electroenergetics/foundation/nodes/InWorldNode";
    private static final String IN_WORLD_NODE_CONN = "com/george_vi/electroenergetics/foundation/nodes/InWorldNodeConnection";
    private static final String NODE_CONN_POINT = "com/george_vi/electroenergetics/foundation/nodes/NodeConnectionPoint";
    private static final String INFRA_SD = "com/george_vi/electroenergetics/simulation/infrastructure/InfrastructureSavedData";
    private static final String SIM_TICKER = "com/george_vi/electroenergetics/simulation/simulator/SimulationTicker";
    private static final String SIM_RESULTS = "com/george_vi/electroenergetics/simulation/SimulationResults";
    private static final String CIRCUIT_BUILDER = "com/george_vi/electroenergetics/simulation/CircuitBuilder";
    private static final String OBJ2INT_MAP = "it/unimi/dsi/fastutil/objects/Object2IntMap";
    private static final String ROCKET_SCHEDULE = "com/rae/creatingspace/content/rocket/squedule/RocketSchedule";
    private static final String CALLBACK_INFO = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String CUSTOM_BIOME_TAGS = "com/rae/creatingspace/init/TagsInit$CustomBiomeTags";
    private static final String KINETIC_BE = "com/simibubi/create/content/kinetics/base/KineticBlockEntity";

    private static final String TARGET_ATOMIC_HANDLER = "com/mrh0/createatomic/network/ServerPayloadHandler.class";
    private static final String TARGET_ENERGY_METER_PKT = "com/george_vi/electroenergetics/content/energy_meter/ChangeEnergyMeterStatePacket.class";
    private static final String TARGET_CHANGE_LENGTH_PKT = "com/george_vi/electroenergetics/content/wire_spool/ChangeLengthWirePacket.class";
    private static final String TARGET_VOLTAGE_DATA_PKT = "com/george_vi/electroenergetics/simulation/RequestVoltageDataPacket.class";
    private static final String TARGET_DETACHED_NODE_PKT = "com/george_vi/electroenergetics/content/wire/interaction/InteractDetachedNodePacket.class";
    private static final String TARGET_INTERACT_WIRE_PKT = "com/george_vi/electroenergetics/content/wire/interaction/InteractWirePacket.class";
    private static final String TARGET_ENGINEER_MENU = "com/rae/creatingspace/content/rocket/engine/table/EngineerTableMenu.class";
    private static final String TARGET_UPGRADABLE_MENU = "com/rae/creatingspace/content/life_support/spacesuit/UpgradableEquipmentMenu.class";
    private static final String TARGET_ROCKET_DISASSEMBLE = "com/rae/creatingspace/content/rocket/network/RocketContraptionDisassemblePacket.class";
    private static final String TARGET_ROCKET_SCHEDULE = "com/rae/creatingspace/content/rocket/network/RocketScheduleEditPacket.class";
    private static final String TARGET_BACKTANK_MIXIN = "com/rae/creatingspace/mixin/kinetics/BacktankBlockEntityMixin.class";
    private static final String TARGET_WOLF_MENU = "net/myr/createmechanicalcompanion/screen/WolfMenu.class";

    private static final List<String> TARGET_CLASSES = List.of(
            TARGET_ATOMIC_HANDLER,
            TARGET_ENERGY_METER_PKT,
            TARGET_CHANGE_LENGTH_PKT,
            TARGET_VOLTAGE_DATA_PKT,
            TARGET_DETACHED_NODE_PKT,
            TARGET_INTERACT_WIRE_PKT,
            TARGET_ENGINEER_MENU,
            TARGET_UPGRADABLE_MENU,
            TARGET_ROCKET_DISASSEMBLE,
            TARGET_ROCKET_SCHEDULE,
            TARGET_BACKTANK_MIXIN,
            TARGET_WOLF_MENU
    );

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), 0);

        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(check.name, mn);
            } catch (Throwable t) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + t.getMessage(), t);
            }
        }
        String checkText = sw.toString();
        if (!checkText.isEmpty()) {
            throw new IllegalStateException("CheckClassAdapter output for " + check.name + ":\n" + checkText);
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase();
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static void moveAnnotations(MethodNode from, MethodNode to) {
        to.visibleAnnotations = from.visibleAnnotations;
        to.invisibleAnnotations = from.invisibleAnnotations;
        from.visibleAnnotations = null;
        from.invisibleAnnotations = null;
    }

    /**
     * 1. createatomic ServerPayloadHandler.lambda$handleObservePayload$0:
     *    Guard ctx/pkt/pos/ServerPlayer/level/isLoaded/isWithinBlockInteractionRange(pos, 16.0).
     */
    private static boolean patchAtomicServerPayloadHandler(ClassNode cn) {
        String name = "lambda$handleObservePayload$0";
        String desc = "(L" + IPAYLOAD_CTX + ";L" + OBSERVE_PAYLOAD + ";)V";
        String impl = "oalgo$handleObservePayloadImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();

        // if (ctx == null || pkt == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // BlockPos pos = pkt.pos(); if (pos == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBSERVE_PAYLOAD, "pos", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // Player raw = ctx.player(); if (!(raw instanceof ServerPlayer)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IPAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // ServerLevel level = sp.level(); if (level == null || !level.isLoaded(pos)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // if (!sp.isWithinBlockInteractionRange(pos, 16.0D)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode(16.0D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isWithinBlockInteractionRange", "(L" + BLOCK_POS + ";D)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // call impl(ctx, pkt)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, impl, desc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{IPAYLOAD_CTX, OBSERVE_PAYLOAD}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 6;
        wrap.maxStack = 4;
        cn.methods.add(wrap);
        return true;
    }

    /**
     * 2. electroenergetics ChangeEnergyMeterStatePacket.handle(ServerPlayer):
     *    Guard player != null, !isSpectator(), pos != null, level != null,
     *    level.isLoaded(pos), isWithinBlockInteractionRange(pos, 16.0).
     */
    private static boolean patchEnergyMeterPacket(ClassNode cn) {
        String name = "handle";
        String desc = "(L" + SERVER_PLAYER + ";)V";
        String impl = "oalgo$handleImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        moveAnnotations(orig, wrap);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();

        // if (player == null || player.isSpectator()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // BlockPos pos = this.pos; if (pos == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // ServerLevel level = player.level(); if (level == null || !level.isLoaded(pos)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // if (!player.isWithinBlockInteractionRange(pos, 16.0D)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode(16.0D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isWithinBlockInteractionRange", "(L" + BLOCK_POS + ";D)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // this.oalgo$handleImpl(player);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, desc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 4;
        wrap.maxStack = 4;
        cn.methods.add(wrap);
        return true;
    }

    /**
     * Shared guard builder for wire point packets (ChangeLengthWirePacket & InteractWirePacket):
     * Validates player != null, !isSpectator(), point != null, level != null,
     * n1/n2 & their sourcePos non-null and loaded, and player within 24 blocks (576.0 sq,
     * NaN-safe via DCMPG + IFGT) of lerp(atCenterOf(p1), atCenterOf(p2), clamp01(point.point())).
     */
    private static MethodNode buildWirePointGuardWrapper(ClassNode cn, int origAccess, String name, String desc, String impl) {
        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();

        // if (player == null || player.isSpectator()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // NodeConnectionPoint pt = this.point; if (pt == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "point", "L" + NODE_CONN_POINT + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // ServerLevel level = player.level(); if (level == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // InWorldNode n1 = pt.node1(), n2 = pt.node2(); if (n1 == null || n2 == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE_CONN_POINT, "node1", "()L" + IN_WORLD_NODE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE_CONN_POINT, "node2", "()L" + IN_WORLD_NODE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // BlockPos p1 = n1.sourcePos(), p2 = n2.sourcePos(); if (p1 == null || p2 == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IN_WORLD_NODE, "sourcePos", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IN_WORLD_NODE, "sourcePos", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // if (!level.isLoaded(p1) || !level.isLoaded(p2)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // double t = Math.max(0.0F, Math.min(1.0F, pt.point()));
        // Vec3 target = Vec3.atCenterOf(p1).lerp(Vec3.atCenterOf(p2), t);
        // if (!(player.distanceToSqr(target) <= 576.0D)) return; (DCMPG -> NaN yields +1 -> IFGT lRet)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(L" + VEC3I + ";)L" + VEC3 + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VEC3, "atCenterOf", "(L" + VEC3I + ";)L" + VEC3 + ";", false));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NODE_CONN_POINT, "point", "()F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "lerp", "(L" + VEC3 + ";D)L" + VEC3 + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "distanceToSqr", "(L" + VEC3 + ";)D", false));
        il.add(new LdcInsnNode(576.0D));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, lRet));

        // this.oalgo$handleImpl(player);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, desc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 8;
        wrap.maxStack = 8;
        return wrap;
    }

    /**
     * 3. electroenergetics ChangeLengthWirePacket.handle(ServerPlayer):
     *    Fix copy-paste bug (pos2 == null fallback used node1() instead of node2())
     *    AND wrap with wire-point loaded + reach guard.
     */
    private static boolean patchChangeLengthWirePacket(ClassNode cn) {
        String name = "handle";
        String desc = "(L" + SERVER_PLAYER + ";)V";
        String impl = "oalgo$handleImpl";

        boolean changed = false;
        MethodNode targetBody = findMethod(cn, impl, desc);
        if (targetBody == null) {
            targetBody = findMethod(cn, name, desc);
            if (targetBody == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
        }

        // Fix copy-paste bug: ALOAD 9; IFNONNULL ...; ALOAD 5; INVOKEVIRTUAL InWorldNodeConnection.node1()
        int fixedBug = 0;
        for (AbstractInsnNode n = targetBody.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v9 && v9.getOpcode() == Opcodes.ALOAD && v9.var == 9) {
                AbstractInsnNode j = v9.getNext();
                while (j != null && (j.getType() == AbstractInsnNode.LINE || j.getType() == AbstractInsnNode.LABEL || j.getType() == AbstractInsnNode.FRAME)) {
                    j = j.getNext();
                }
                if (j instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNONNULL) {
                    AbstractInsnNode a5 = jmp.getNext();
                    while (a5 != null && (a5.getType() == AbstractInsnNode.LINE || a5.getType() == AbstractInsnNode.LABEL || a5.getType() == AbstractInsnNode.FRAME)) {
                        a5 = a5.getNext();
                    }
                    if (a5 instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 5) {
                        AbstractInsnNode call = v5.getNext();
                        if (call instanceof MethodInsnNode mi
                                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                                && mi.owner.equals(IN_WORLD_NODE_CONN)
                                && mi.name.equals("node1")
                                && mi.desc.equals("()L" + IN_WORLD_NODE + ";")) {
                            mi.name = "node2";
                            fixedBug++;
                            changed = true;
                        }
                    }
                }
            }
        }

        if (!hasMethod(cn, impl, desc)) {
            if (fixedBug != 1) {
                throw new IllegalStateException("Expected 1 pos2-node1 bug site in ChangeLengthWirePacket, found " + fixedBug);
            }
            int origAccess = targetBody.access;
            targetBody.name = impl;
            targetBody.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
            MethodNode wrap = buildWirePointGuardWrapper(cn, origAccess, name, desc, impl);
            moveAnnotations(targetBody, wrap);
            cn.methods.add(wrap);
            changed = true;
        }
        return changed;
    }

    /**
     * 4. electroenergetics RequestVoltageDataPacket.handle(ServerPlayer):
     *    Guard against null lastResults / voltages / circuitBuilder / nodeIndexes,
     *    microTicks <= 0, and array-copy bounds before System.arraycopy.
     */
    private static boolean patchRequestVoltageDataPacket(ClassNode cn) {
        String name = "handle";
        String desc = "(L" + SERVER_PLAYER + ";)V";
        String impl = "oalgo$handleImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        moveAnnotations(orig, wrap);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lCall = new LabelNode();

        // if (player == null || this.node == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "node", "L" + IN_WORLD_NODE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // ServerLevel level = player.level(); if (level == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // InfrastructureSavedData sd = InfrastructureSavedData.load(level);
        // if (sd == null || sd.ticker == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INFRA_SD, "load", "(L" + SERVER_LEVEL + ";)L" + INFRA_SD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, INFRA_SD, "ticker", "L" + SIM_TICKER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // SimulationResults res = sd.ticker.lastResults; if (res == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SIM_TICKER, "lastResults", "L" + SIM_RESULTS + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // int microTicks = res.microTicks; if (microTicks <= 0) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SIM_RESULTS, "microTicks", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));

        // double[] voltages = res.voltages; if (voltages == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SIM_RESULTS, "voltages", "[D"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // CircuitBuilder cb = res.circuitBuilder; if (cb == null || cb.nodeIndexes == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SIM_RESULTS, "circuitBuilder", "L" + CIRCUIT_BUILDER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CIRCUIT_BUILDER, "nodeIndexes", "L" + OBJ2INT_MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // int idx = nodeIndexes.getInt(node);
        // if (idx == -1) goto lCall; // impl handles -1 by sending zeroed array
        // if (idx < 0 || (long)(idx + 1) * (long)microTicks > (long)voltages.length) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OBJ2INT_MAP, "getInt", "(Ljava/lang/Object;)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lCall));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRet));

        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LCONST_1));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGT, lRet));

        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, desc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 12;
        wrap.maxStack = 6;
        cn.methods.add(wrap);
        return true;
    }

    /**
     * 5. electroenergetics InteractDetachedNodePacket.handle(ServerPlayer):
     *    Guard !isSpectator(), node & sourcePos non-null, loaded, and within 16 blocks.
     */
    private static boolean patchInteractDetachedNodePacket(ClassNode cn) {
        String name = "handle";
        String desc = "(L" + SERVER_PLAYER + ";)V";
        String impl = "oalgo$handleImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        moveAnnotations(orig, wrap);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "node", "L" + IN_WORLD_NODE + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IN_WORLD_NODE, "sourcePos", "()L" + BLOCK_POS + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new LdcInsnNode(16.0D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isWithinBlockInteractionRange", "(L" + BLOCK_POS + ";D)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, desc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 5;
        wrap.maxStack = 4;
        cn.methods.add(wrap);
        return true;
    }

    /**
     * 6. electroenergetics InteractWirePacket.handle(ServerPlayer):
     *    Wrap with wire-point loaded + reach guard.
     */
    private static boolean patchInteractWirePacket(ClassNode cn) {
        String name = "handle";
        String desc = "(L" + SERVER_PLAYER + ";)V";
        String impl = "oalgo$handleImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        MethodNode wrap = buildWirePointGuardWrapper(cn, origAccess, name, desc, impl);
        moveAnnotations(orig, wrap);
        cn.methods.add(wrap);
        return true;
    }

    /**
     * Shared quickMoveStack bounds wrapper:
     * if (index < 0 || index >= this.slots.size() || (minSlots > 0 && this.slots.size() < minSlots)) return ItemStack.EMPTY;
     */
    private static MethodNode buildQuickMoveBoundsWrapper(ClassNode cn, int origAccess, String name, String desc, String impl, int minSlots) {
        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lEmpty = new LabelNode();

        // if (index < 0) return EMPTY;
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLT, lEmpty));

        // int sz = this.slots.size();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "L" + NON_NULL_LIST + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // if (index >= sz) return EMPTY;
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEmpty));

        if (minSlots > 0) {
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new IntInsnNode(Opcodes.BIPUSH, minSlots));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lEmpty));
        }

        // return this.oalgo$quickMoveStackImpl(player, index);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, desc, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, PLAYER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        wrap.maxLocals = 4;
        wrap.maxStack = 3;
        return wrap;
    }

    /**
     * 7. creatingspace EngineerTableMenu.quickMoveStack(Player, int):
     *    Fix off-by-one (iconst_2 -> iconst_1 for slot threshold and moveItemStackTo start)
     *    and wrap with slot index bounds guard.
     */
    private static boolean patchEngineerTableMenu(ClassNode cn) {
        String name = "quickMoveStack";
        String desc = "(L" + PLAYER + ";I)L" + ITEM_STACK + ";";
        String impl = "oalgo$quickMoveStackImpl";

        boolean changed = false;
        MethodNode body = findMethod(cn, impl, desc);
        if (body == null) {
            body = findMethod(cn, name, desc);
            if (body == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
        }

        int fixed = 0;
        for (AbstractInsnNode n = body.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 2) {
                AbstractInsnNode c2 = v2.getNext();
                if (c2 != null && c2.getOpcode() == Opcodes.ICONST_2) {
                    AbstractInsnNode jmp = c2.getNext();
                    if (jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPGE) {
                        body.instructions.set(c2, new InsnNode(Opcodes.ICONST_1));
                        fixed++;
                        changed = true;
                        // Next moveItemStackTo start index is also ICONST_2 right after ALOAD 0; ALOAD 4
                        AbstractInsnNode cur = ji.getNext();
                        for (int steps = 0; cur != null && steps < 8; steps++, cur = cur.getNext()) {
                            if (cur.getOpcode() == Opcodes.ICONST_2) {
                                body.instructions.set(cur, new InsnNode(Opcodes.ICONST_1));
                                fixed++;
                                break;
                            }
                        }
                    }
                }
            }
        }

        if (!hasMethod(cn, impl, desc)) {
            if (fixed != 2) {
                throw new IllegalStateException("Expected 2 off-by-one iconst_2 sites in EngineerTableMenu, found " + fixed);
            }
            int origAccess = body.access;
            body.name = impl;
            body.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
            MethodNode wrap = buildQuickMoveBoundsWrapper(cn, origAccess, name, desc, impl, 0);
            moveAnnotations(body, wrap);
            cn.methods.add(wrap);
            changed = true;
        }
        return changed;
    }

    /**
     * 8. creatingspace UpgradableEquipmentMenu:
     *    a) Fix saveData(ItemStack) to store only slot 0 (or remove CONTAINER when empty)
     *       instead of serializing all 37 menu slots (including the player's entire inventory).
     *    b) Guard quickMoveStack(Player, int) with slot index bounds check.
     */
    private static boolean patchUpgradableEquipmentMenu(ClassNode cn) {
        boolean changed = false;

        String saveDesc = "(L" + ITEM_STACK + ";)V";
        MethodNode save = findMethod(cn, "saveData", saveDesc);
        if (save == null) throw new IllegalStateException("Missing " + cn.name + ".saveData" + saveDesc);

        boolean hasBuggyGetItems = false;
        for (AbstractInsnNode n = save.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getItems")
                    && mi.desc.equals("()L" + NON_NULL_LIST + ";")) {
                hasBuggyGetItems = true;
                break;
            }
        }
        if (hasBuggyGetItems) {
            save.instructions.clear();
            save.tryCatchBlocks.clear();
            if (save.localVariables != null) save.localVariables.clear();

            InsnList il = save.instructions;
            LabelNode lRet = new LabelNode();
            LabelNode lRemove = new LabelNode();

            // if (stack == null || stack.isEmpty()) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            // if (this.slots == null || this.slots.isEmpty()) return;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "L" + NON_NULL_LIST + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NON_NULL_LIST, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            // ItemStack upgrade = this.getSlot(0).getItem();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSlot", "(I)L" + SLOT + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SLOT, "getItem", "()L" + ITEM_STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            // if (upgrade == null || upgrade.isEmpty()) { stack.remove(DataComponents.CONTAINER); return; }
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRemove));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRemove));

            // stack.set(DataComponents.CONTAINER, ItemContainerContents.fromItems(List.of(upgrade.copy())));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "CONTAINER", "L" + DATA_COMPONENT_TYPE + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ITEM_CONTAINER_CONTENTS, "fromItems", "(Ljava/util/List;)L" + ITEM_CONTAINER_CONTENTS + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "set", "(L" + DATA_COMPONENT_TYPE + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

            il.add(lRemove);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{cn.name, ITEM_STACK, NON_NULL_LIST, ITEM_STACK}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "CONTAINER", "L" + DATA_COMPONENT_TYPE + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "remove", "(L" + DATA_COMPONENT_TYPE + ";)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, ITEM_STACK}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
            save.maxLocals = 4;
            save.maxStack = 3;
            changed = true;
        }

        String qmName = "quickMoveStack";
        String qmDesc = "(L" + PLAYER + ";I)L" + ITEM_STACK + ";";
        String qmImpl = "oalgo$quickMoveStackImpl";
        if (!hasMethod(cn, qmImpl, qmDesc)) {
            MethodNode qm = findMethod(cn, qmName, qmDesc);
            if (qm == null) throw new IllegalStateException("Missing " + cn.name + "." + qmName + qmDesc);
            int origAccess = qm.access;
            qm.name = qmImpl;
            qm.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
            MethodNode wrap = buildQuickMoveBoundsWrapper(cn, origAccess, qmName, qmDesc, qmImpl, 0);
            moveAnnotations(qm, wrap);
            cn.methods.add(wrap);
            changed = true;
        }
        return changed;
    }

    /**
     * 9 & 10. creatingspace RocketContraptionDisassemblePacket & RocketScheduleEditPacket:
     *    Guard handle(ServerPlayer) with !isSpectator(), non-null schedule (when applicable),
     *    and passenger or proximity (<= 16 blocks, 256.0 sq, NaN-safe) check on the rocket entity.
     */
    private static boolean patchRocketEntityPacket(ClassNode cn, String entityIdField, boolean checkScheduleField) {
        String name = "handle";
        String desc = "(L" + SERVER_PLAYER + ";)V";
        String impl = "oalgo$handleImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, name, desc, null, null);
        moveAnnotations(orig, wrap);
        InsnList il = wrap.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lCall = new LabelNode();

        // if (player == null || player.isSpectator()) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "isSpectator", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        if (checkScheduleField) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "schedule", "L" + ROCKET_SCHEDULE + ";"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        }

        // ServerLevel level = player.level(); if (level == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level", "()L" + SERVER_LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // Entity e = level.getEntity(this.<entityIdField>); if (e == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, entityIdField, "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getEntity", "(I)L" + ENTITY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // if (e.hasPassenger(player)) goto lCall;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "hasPassenger", "(L" + ENTITY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCall));

        // if (!(player.distanceToSqr(e) <= 256.0D)) return; (DCMPG -> NaN yields +1 -> IFGT lRet)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "distanceToSqr", "(L" + ENTITY + ";)D", false));
        il.add(new LdcInsnNode(256.0D));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, lRet));

        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, impl, desc, false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        wrap.maxLocals = 4;
        wrap.maxStack = 4;
        cn.methods.add(wrap);
        return true;
    }

    /**
     * 11. creatingspace BacktankBlockEntityMixin.onTick(CallbackInfo):
     *     Replace Objects.requireNonNull(this.getLevel()) crash with null-level early return.
     */
    private static boolean patchBacktankBlockEntityMixin(ClassNode cn) {
        String name = "onTick";
        String desc = "(L" + CALLBACK_INFO + ";)V";
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        boolean hasRequireNonNull = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("requireNonNull")) {
                hasRequireNonNull = true;
                break;
            }
        }
        if (!hasRequireNonNull) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();

        // Level level = this.getLevel(); if (level == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getLevel", "()L" + LEVEL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // Holder<Biome> biome = level.getBiome(this.getBlockPos());
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getBlockPos", "()L" + BLOCK_POS + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBiome", "(L" + BLOCK_POS + ";)L" + HOLDER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (TagsInit.CustomBiomeTags.NO_OXYGEN.matches(biome)) { super.tick(); ci.cancel(); }
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CUSTOM_BIOME_TAGS, "NO_OXYGEN", "L" + CUSTOM_BIOME_TAGS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CUSTOM_BIOME_TAGS, "matches", "(L" + HOLDER + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, KINETIC_BE, "tick", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CALLBACK_INFO, "cancel", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, CALLBACK_INFO, LEVEL}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxLocals = 4;
        mn.maxStack = 2;
        return true;
    }

    /**
     * 12. createmechanicalcompanion WolfMenu.quickMoveStack(Player, int):
     *     Guard index bounds and slots.size() >= 45 (prevents IOOBE if wolf.getItemHandler() == null).
     */
    private static boolean patchWolfMenu(ClassNode cn) {
        String name = "quickMoveStack";
        String desc = "(L" + PLAYER + ";I)L" + ITEM_STACK + ";";
        String impl = "oalgo$quickMoveStackImpl";
        if (hasMethod(cn, impl, desc)) return false;

        MethodNode orig = findMethod(cn, name, desc);
        if (orig == null) throw new IllegalStateException("Missing " + cn.name + "." + name + desc);

        int origAccess = orig.access;
        orig.name = impl;
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;
        MethodNode wrap = buildQuickMoveBoundsWrapper(cn, origAccess, name, desc, impl, 45);
        moveAnnotations(orig, wrap);
        cn.methods.add(wrap);
        return true;
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int r;
        while ((r = in.read(buf)) >= 0) out.write(buf, 0, r);
        return out.toByteArray();
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".nm15tmp");
        Files.deleteIfExists(tmp);
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                zos.setLevel(6);
                Set<String> seen = new LinkedHashSet<>();
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry src = en.nextElement();
                    String name = src.getName();
                    if (isSignatureEntry(name)) continue;
                    if (!seen.add(name)) throw new IllegalStateException("Duplicate entry: " + name);
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readAll(zf.getInputStream(src));
                    ZipEntry dst = new ZipEntry(name);
                    dst.setTime(src.getTime());
                    if (src.getExtra() != null) dst.setExtra(src.getExtra());
                    if (src.getComment() != null) dst.setComment(src.getComment());
                    if (src.isDirectory() || src.getMethod() == ZipEntry.STORED) {
                        dst.setMethod(ZipEntry.STORED);
                        dst.setSize(data.length);
                        dst.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        dst.setCrc(crc.getValue());
                    } else {
                        dst.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(dst);
                    if (!src.isDirectory()) zos.write(data);
                    zos.closeEntry();
                }
            }
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException ignored) {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String name = jarPath.getFileName().toString();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        int pending = 0;
        int checkedClasses = 0;
        int checkedMethods = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entry : TARGET_CLASSES) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing " + entry + " in " + name);
                ClassNode cn = readClass(readAll(zf.getInputStream(ze)));
                boolean changed = switch (entry) {
                    case TARGET_ATOMIC_HANDLER -> patchAtomicServerPayloadHandler(cn);
                    case TARGET_ENERGY_METER_PKT -> patchEnergyMeterPacket(cn);
                    case TARGET_CHANGE_LENGTH_PKT -> patchChangeLengthWirePacket(cn);
                    case TARGET_VOLTAGE_DATA_PKT -> patchRequestVoltageDataPacket(cn);
                    case TARGET_DETACHED_NODE_PKT -> patchInteractDetachedNodePacket(cn);
                    case TARGET_INTERACT_WIRE_PKT -> patchInteractWirePacket(cn);
                    case TARGET_ENGINEER_MENU -> patchEngineerTableMenu(cn);
                    case TARGET_UPGRADABLE_MENU -> patchUpgradableEquipmentMenu(cn);
                    case TARGET_ROCKET_DISASSEMBLE -> patchRocketEntityPacket(cn, "entityID", false);
                    case TARGET_ROCKET_SCHEDULE -> patchRocketEntityPacket(cn, "rocketId", true);
                    case TARGET_BACKTANK_MIXIN -> patchBacktankBlockEntityMixin(cn);
                    case TARGET_WOLF_MENU -> patchWolfMenu(cn);
                    default -> throw new IllegalStateException("Unhandled target: " + entry);
                };

                checkedClasses++;
                checkedMethods += cn.methods.size();

                if (changed) {
                    pending++;
                    if (apply) {
                        byte[] out = writeAndVerify(cn);
                        replacements.put(entry, out);
                        System.out.println("PATCHED_CLASS " + name + " :: " + entry);
                    } else {
                        System.out.println("UNPATCHED_CLASS " + name + " :: " + entry);
                    }
                } else {
                    System.out.println("OK_CLASS " + name + " :: " + entry);
                }
            }
        }

        if (apply && !replacements.isEmpty()) {
            rewriteJar(jarPath, replacements);
            System.out.println("VERIFY_OK " + name + " classes=" + checkedClasses + " methods=" + checkedMethods + " changed=" + replacements.size() + " fail=0");
        } else if (apply) {
            System.out.println("ALREADY_PATCHED " + name + " classes=" + checkedClasses);
        }
        return pending;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: Nm15TechSpacePatcher <--check|--apply> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply;
        if ("--apply".equals(mode)) apply = true;
        else if ("--check".equals(mode)) apply = false;
        else throw new IllegalArgumentException("Unknown mode: " + mode);

        int totalPending = 0;
        for (int i = 1; i < args.length; i++) {
            totalPending += processJar(Path.of(args[i]), apply);
        }
        if (!apply && totalPending > 0) {
            System.out.println("CHECK_PENDING=" + totalPending);
            System.exit(1);
        }
        System.out.println(apply ? "APPLY_OK pending=" + totalPending : "CHECK_OK pending=0");
    }
}
"""


def collect_target_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if not p.exists():
            continue
        cand: Path | None = None
        if p.is_dir():
            c = p / TARGET_JAR
            if c.is_file():
                cand = c
        elif p.is_file() and p.name == TARGET_JAR:
            cand = p
        if cand is not None:
            rp = cand.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(cand)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="NM-15 OW2 ASM 9.x patcher for heavy tech & space Create addons.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 1 if any target class is unpatched, 0 if clean.")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently and verify bytecode.")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    parser.add_argument("paths", nargs="+", help="Mods directory or explicit Create-Suite-26.4.jar path(s).")
    args = parser.parse_args()

    jars = collect_target_jars(args.paths)
    if not jars:
        print(f"ERROR: {TARGET_JAR} not found in arguments.", file=sys.stderr)
        return 2

    javac, java = find_java_tools()
    asm_jars = find_asm_jars(args.asm_dir)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    mode = "--apply" if args.apply else "--check"

    with tempfile.TemporaryDirectory(prefix="nm15_tech_space_") as td:
        tdir = Path(td)
        src = tdir / "Nm15TechSpacePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            sys.stderr.write(c.stdout)
            sys.stderr.write(c.stderr)
            return 2
        r = subprocess.run(
            [java, "-cp", f"{asm_cp}{os.pathsep}{tdir}", "Nm15TechSpacePatcher", mode, *(str(j) for j in jars)],
            capture_output=True,
            text=True,
        )
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        if r.returncode != 0:
            return r.returncode

    if args.apply:
        for j in jars:
            verify_zip_integrity(j)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
