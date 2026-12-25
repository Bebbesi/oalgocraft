#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 19 (MC 26.4).

Covers all 4 canonical JARs in Slice 19 (zero overlap with patch_swarm_v25_19_26_4.py):
1. `pneumaticcraft-repressurized-8.2.25+mc26.4.jar` (3 runtime bugs, 3 classes):
   - `AmadronOfferManager.maybeNotifyPlayerOfUpdates(Player)`:
     null-guard `player` (called from `syncOffers` with `ClientUtils.getClientPlayer()`,
     which can be null during login/dimension switch before `PlayerInventoryWrapper.of`).
   - `AmadronOfferManager.lambda$discoverVillagerTrades$1(...)`:
     use `Registry.get(ResourceKey)` + null check instead of `Registry.getOrThrow`, so
     a modded villager profession referencing a missing/disabled TradeSet cannot crash
     Amadron offer rebuild.
   - `MachineAirHandler.handleAirLeak(BlockEntity, Direction)`:
     fix negative-pressure (vacuum) clamp sign bug `if (getAir() > leakedAmount)` ->
     `if (-getAir() >= leakedAmount)` so leaking vacuum converges cleanly to 0 instead
     of overshooting to positive air.
   - `PressureChamberValveBlockEntity.tickClient()`:
     null-guard `ClientUtils.getClientPlayer()` before calling `.distanceToSqr(...)`.
2. `oritech-2.0.0-exp18.jar` (5 runtime bugs, 5 classes):
   - `CyberneticAugmentationCenterScreenHandler.<init>(int, Inventory, BlockEntity)` &
     `broadcastChanges()`:
     null-guard `blockEntity.getLevel()` in constructor and `this.blockEntity` in
     `broadcastChanges()` (the constructor explicitly permits `blockEntity == null`).
   - `SpawnerControllerBlockEntity.lambda$spawnMob$0(Entity)`:
     cap `HAPPY_VILLAGER` spawn particle count to `Math.min(this.maxSouls, 25)` instead
     of sending raw `this.maxSouls` (default 100,000) in one packet.
   - `SimpleInventoryStorage.handleDeltaUpdate(List<ItemStack>)`:
     bounds-check loop count against `this.stacks.size()` to avoid
     `IndexOutOfBoundsException` when NBT/packet slot count exceeds inventory size.
   - `NetworkManager.<clinit>()`:
     back `AUTO_CODECS` and `CACHED_FIELDS` with `ConcurrentHashMap` instead of `HashMap`
     (concurrent server `encodeFields` + client `decodeFields` in singleplayer).
   - `ItemFilterBlockEntity.getBackingStorage()`:
     return `null` if `!(this.level instanceof ServerLevel)` instead of casting blindly.
3. `Super Factory Manager (SFM)-MC26.4-4.34.0.jar` (6 runtime bugs, 6 classes):
   - `RegistryBackedResourceType.getItemFromRegistryKey(Identifier)`:
     return `null` when registry lookup `Optional` is empty (honors `@Nullable` instead
     of throwing `NoSuchElementException`).
   - `ManagerBlockEntity.setItems(NonNullList)` & `isEmpty()`:
     replace fixed-size `NonNullList.addAll` (`UnsupportedOperationException`) with
     element-wise `set(...)`; replace `ITEMS.isEmpty()` (always `false`) with slot scan.
   - `TestBarrelTankBlockEntity.isEmpty()`:
     replace `items.isEmpty()` (always `false`) with slot scan.
   - `RegexCache.<clinit>()`, `ResourceIdentifier.<clinit>()`, `ShapeCache.<clinit>()`:
     back `patternCache`, `expansionCache`, and `STORAGE` with `ConcurrentHashMap`
     instead of unsynchronized `Object2ObjectOpenHashMap` / `HashMap`.
4. `compactmachines-neoforge-7.0.89.jar` (2 runtime bugs, 2 classes):
   - `RoomUpgradeEventHandlers.doRoomUpgradeLoop` & `handleBasicEvent`:
     null-guard `ROOM_DATA_ATTACHMENTS` capability holder; change `return;` to
     `continue;` on empty upgrade item cleanup so remaining room upgrades still run.
   - `CMServerRoomUpgradeManager.removeInstance(UUID)` & `get(UUID)`:
     null-guard `ACCESSORS.get(roomCode)` before dereferencing.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` with
explicit `F_NEW` frames + `CheckClassAdapter` + `BasicVerifier`).
Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and strips JAR signature entries.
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

from jar_tools import find_asm_classpath, find_java_tools, is_signature_entry, sha256_file

MOD_TARGETS = {
    "pnc": (
        "me/desht/pneumaticcraft/common/amadron/AmadronOfferManager.class",
        "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.class",
        "me/desht/pneumaticcraft/common/block/entity/processing/PressureChamberValveBlockEntity.class",
    ),
    "oritech": (
        "rearth/oritech/client/ui/CyberneticAugmentationCenterScreenHandler.class",
        "rearth/oritech/block/entity/arcane/SpawnerControllerBlockEntity.class",
        "rearth/oritech/api/transfer/item/SimpleInventoryStorage.class",
        "rearth/oritech/api/networking/NetworkManager.class",
        "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity.class",
    ),
    "sfm": (
        "ca/teamdman/sfm/common/resourcetype/RegistryBackedResourceType.class",
        "ca/teamdman/sfm/common/blockentity/ManagerBlockEntity.class",
        "ca/teamdman/sfm/common/blockentity/TestBarrelTankBlockEntity.class",
        "ca/teamdman/sfm/common/program/RegexCache.class",
        "ca/teamdman/sfml/ast/ResourceIdentifier.class",
        "ca/teamdman/sfm/common/block/shape/ShapeCache.class",
    ),
    "cm": (
        "dev/compactmods/machines/room/upgrade/RoomUpgradeEventHandlers.class",
        "dev/compactmods/machines/server/service/CMServerRoomUpgradeManager.class",
    ),
}

MOD_NEG_PROBES = {
    "pnc": "me/desht/pneumaticcraft/PneumaticCraftRepressurized.class",
    "sfm": "ca/teamdman/sfm/SFM.class",
    "oritech": "rearth/oritech/Oritech.class",
    "cm": "dev/compactmods/machines/LoggingUtil.class",
}

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class W4Mod19Patch {
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String target = args[1];
        byte[] input = Files.readAllBytes(Path.of(args[2]));
        ClassNode cn = new ClassNode();
        new ClassReader(input).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed = switch (target) {
            case "me/desht/pneumaticcraft/common/amadron/AmadronOfferManager.class" -> patchAmadron(cn);
            case "me/desht/pneumaticcraft/common/capabilities/MachineAirHandler.class" -> patchAirHandler(cn);
            case "me/desht/pneumaticcraft/common/block/entity/processing/PressureChamberValveBlockEntity.class" -> patchPressureValve(cn);
            case "rearth/oritech/client/ui/CyberneticAugmentationCenterScreenHandler.class" -> patchAugmentHandler(cn);
            case "rearth/oritech/block/entity/arcane/SpawnerControllerBlockEntity.class" -> patchSpawner(cn);
            case "rearth/oritech/api/transfer/item/SimpleInventoryStorage.class" -> patchSimpleInv(cn);
            case "rearth/oritech/api/networking/NetworkManager.class" -> patchOritechNetMgr(cn);
            case "rearth/oritech/block/entity/pipes/ItemFilterBlockEntity.class" -> patchItemFilter(cn);
            case "ca/teamdman/sfm/common/resourcetype/RegistryBackedResourceType.class" -> patchRegBacked(cn);
            case "ca/teamdman/sfm/common/blockentity/ManagerBlockEntity.class" -> patchSfmManager(cn);
            case "ca/teamdman/sfm/common/blockentity/TestBarrelTankBlockEntity.class" -> patchSfmBarrel(cn);
            case "ca/teamdman/sfm/common/program/RegexCache.class" -> patchMapToChm(cn, "it/unimi/dsi/fastutil/objects/Object2ObjectOpenHashMap", "patternCache", 1);
            case "ca/teamdman/sfml/ast/ResourceIdentifier.class" -> patchMapToChm(cn, "it/unimi/dsi/fastutil/objects/Object2ObjectOpenHashMap", "expansionCache", 1);
            case "ca/teamdman/sfm/common/block/shape/ShapeCache.class" -> patchMapToChm(cn, "java/util/HashMap", "STORAGE", 1);
            case "dev/compactmods/machines/room/upgrade/RoomUpgradeEventHandlers.class" -> patchCmUpgradeEvents(cn);
            case "dev/compactmods/machines/server/service/CMServerRoomUpgradeManager.class" -> patchCmUpgradeMgr(cn);
            default -> throw new IllegalArgumentException("Unexpected target: " + target);
        };

        if ("check".equals(mode)) {
            System.out.println(changed ? "UNPATCHED" : "PATCHED");
            return;
        }
        if (!changed) {
            System.out.println("ALREADY_PATCHED");
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] out = cw.toByteArray();

        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(new StringWriter()));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(verifyNode.name, mn);
        }
        Files.write(Path.of(args[3]), out);
        System.out.println("PATCHED");
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode firstReal(MethodNode mn) {
        AbstractInsnNode n = mn.instructions.getFirst();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    // 1a/1b. PNC AmadronOfferManager
    private static boolean patchAmadron(ClassNode cn) {
        boolean changed = false;

        MethodNode m1 = reqMethod(cn, "maybeNotifyPlayerOfUpdates", "(Lnet/minecraft/world/entity/player/Player;)V");
        AbstractInsnNode f1 = firstReal(m1);
        boolean already1 = f1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1
                && nextReal(f1) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL;
        if (!already1) {
            LabelNode cont = new LabelNode();
            InsnList il = new InsnList();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(cont);
            il.add(new FrameNode(Opcodes.F_NEW, 2,
                    new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[0]));
            m1.instructions.insertBefore(f1, il);
            changed = true;
        }

        MethodNode m2 = reqMethod(cn, "lambda$discoverVillagerTrades$1",
                "(Lnet/minecraft/core/Registry;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Holder$Reference;Ljava/util/Set;ILnet/minecraft/resources/ResourceKey;)V");
        boolean hasGetOrThrow = false;
        boolean hasSafeGet = false;
        for (AbstractInsnNode n : m2.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/Registry")
                    && mi.desc.equals("(Lnet/minecraft/resources/ResourceKey;)Lnet/minecraft/core/Holder$Reference;")
                    && mi.name.equals("getOrThrow")) {
                hasGetOrThrow = true;
                LabelNode ok = new LabelNode();
                InsnList rep = new InsnList();
                rep.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "get",
                        "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
                rep.add(new InsnNode(Opcodes.ACONST_NULL));
                rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse",
                        "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder$Reference"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                rep.add(new InsnNode(Opcodes.POP));
                rep.add(new InsnNode(Opcodes.RETURN));
                rep.add(ok);
                rep.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                        cn.name,
                        "net/minecraft/core/Registry",
                        "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/core/Holder$Reference",
                        "java/util/Set",
                        Opcodes.INTEGER,
                        "net/minecraft/resources/ResourceKey"
                }, 1, new Object[]{"net/minecraft/core/Holder$Reference"}));
                m2.instructions.insertBefore(n, rep);
                m2.instructions.remove(n);
                changed = true;
                break;
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/Registry") && mi.name.equals("get")
                    && mi.desc.equals("(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;")) {
                hasSafeGet = true;
            }
        }
        if (!hasGetOrThrow && !hasSafeGet) {
            throw new IllegalStateException("AmadronOfferManager.lambda$discoverVillagerTrades$1 pattern not found");
        }
        return changed;
    }

    // 2. PNC MachineAirHandler.handleAirLeak vacuum clamp sign bug
    private static boolean patchAirHandler(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "handleAirLeak",
                "(Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/minecraft/core/Direction;)V");
        AbstractInsnNode[] arr = mn.instructions.toArray();
        // Match: aload_0; invokevirtual getAir()I; iload 6; if_icmple L; aload_0; invokevirtual getAir()I; ineg; istore 6
        for (int i = 0; i < arr.length - 8; i++) {
            AbstractInsnNode a0 = realAt(arr, i);
            if (!(a0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)) continue;
            AbstractInsnNode a1 = nextReal(a0);
            if (!(a1 instanceof MethodInsnNode m1 && m1.name.equals("getAir") && m1.desc.equals("()I"))) continue;
            AbstractInsnNode a2 = nextReal(a1);
            if (!(a2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 6)) continue;
            AbstractInsnNode a3 = nextReal(a2);
            if (!(a3 instanceof JumpInsnNode j3)) continue;
            AbstractInsnNode a4 = nextReal(a3);
            if (!(a4 instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ALOAD && v4.var == 0)) continue;
            AbstractInsnNode a5 = nextReal(a4);
            if (!(a5 instanceof MethodInsnNode m5 && m5.name.equals("getAir") && m5.desc.equals("()I"))) continue;
            AbstractInsnNode a6 = nextReal(a5);
            if (!(a6 != null && a6.getOpcode() == Opcodes.INEG)) continue;
            AbstractInsnNode a7 = nextReal(a6);
            if (!(a7 instanceof VarInsnNode v7 && v7.getOpcode() == Opcodes.ISTORE && v7.var == 6)) continue;
            if (j3.getOpcode() == Opcodes.IF_ICMPLE) {
                mn.instructions.insert(a1, new InsnNode(Opcodes.INEG));
                j3.setOpcode(Opcodes.IF_ICMPGE);
                return true;
            }
        }
        // Check already patched: getAir()I; ineg; iload 6; if_icmpge
        for (int i = 0; i < arr.length - 5; i++) {
            AbstractInsnNode a1 = realAt(arr, i);
            if (a1 instanceof MethodInsnNode m1 && m1.name.equals("getAir") && m1.desc.equals("()I")) {
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                AbstractInsnNode a4 = nextReal(a3);
                if (a2 != null && a2.getOpcode() == Opcodes.INEG
                        && a3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ILOAD && v3.var == 6
                        && a4 instanceof JumpInsnNode j4 && j4.getOpcode() == Opcodes.IF_ICMPGE) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("MachineAirHandler.handleAirLeak pattern not found");
    }

    // 3. PNC PressureChamberValveBlockEntity.tickClient null-guard ClientUtils.getClientPlayer()
    private static boolean patchPressureValve(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tickClient", "()V");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("me/desht/pneumaticcraft/client/util/ClientUtils")
                    && mi.name.equals("getClientPlayer")
                    && mi.desc.equals("()Lnet/minecraft/world/entity/player/Player;")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DUP && nextReal(nx) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    return false;
                }
                LabelNode ok = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(ok);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name},
                        1, new Object[]{"net/minecraft/world/entity/player/Player"}));
                mn.instructions.insert(n, il);
                return true;
            }
        }
        throw new IllegalStateException("PressureChamberValveBlockEntity.tickClient getClientPlayer not found");
    }

    // 4. Oritech CyberneticAugmentationCenterScreenHandler
    private static boolean patchAugmentHandler(ClassNode cn) {
        boolean changed = false;
        MethodNode ctor = reqMethod(cn, "<init>",
                "(ILnet/minecraft/world/entity/player/Inventory;Lnet/minecraft/world/level/block/entity/BlockEntity;)V");
        for (AbstractInsnNode n : ctor.instructions) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/level/block/entity/BlockEntity")
                    && mi.name.equals("getLevel")
                    && mi.desc.equals("()Lnet/minecraft/world/level/Level;")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DUP && nextReal(nx) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    break;
                }
                LabelNode ok = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(ok);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                        cn.name, Opcodes.INTEGER, "net/minecraft/world/entity/player/Inventory",
                        "net/minecraft/world/level/block/entity/BlockEntity"
                }, 1, new Object[]{"net/minecraft/world/level/Level"}));
                ctor.instructions.insert(n, il);
                changed = true;
                break;
            }
        }

        MethodNode bc = reqMethod(cn, "broadcastChanges", "()V");
        for (AbstractInsnNode n : bc.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("blockEntity")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DUP && nextReal(nx) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    break;
                }
                LabelNode ok = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                il.add(ok);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name},
                        1, new Object[]{"rearth/oritech/block/entity/augmenter/CyberneticAugmentationCenterEntity"}));
                bc.instructions.insert(n, il);
                changed = true;
                break;
            }
        }
        return changed;
    }

    // 5. Oritech SpawnerControllerBlockEntity cap particle count to 25
    private static boolean patchSpawner(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "lambda$spawnMob$0", "(Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/world/entity/Entity;");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("maxSouls") && fi.desc.equals("I")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 25) {
                    return false;
                }
                InsnList il = new InsnList();
                il.add(new IntInsnNode(Opcodes.BIPUSH, 25));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                mn.instructions.insert(n, il);
                return true;
            }
        }
        throw new IllegalStateException("SpawnerControllerBlockEntity.lambda$spawnMob$0 maxSouls not found");
    }

    // 6. Oritech SimpleInventoryStorage.handleDeltaUpdate bounds check
    private static boolean patchSimpleInv(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "handleDeltaUpdate", "(Ljava/util/List;)V");
        String stacksOwner = null;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("stacks")
                    && fi.desc.equals("Lnet/minecraft/core/NonNullList;")) {
                stacksOwner = fi.owner;
                break;
            }
        }
        if (stacksOwner == null) throw new IllegalStateException("stacks field not found");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List")
                    && mi.name.equals("size") && mi.desc.equals("()I")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    return false;
                }
                InsnList il = new InsnList();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD, stacksOwner, "stacks", "Lnet/minecraft/core/NonNullList;"));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                mn.instructions.insert(n, il);
                return true;
            }
        }
        throw new IllegalStateException("List.size() not found in handleDeltaUpdate");
    }

    // 7. Oritech NetworkManager AUTO_CODECS & CACHED_FIELDS HashMap -> ConcurrentHashMap
    private static boolean patchOritechNetMgr(ClassNode cn) {
        return patchMapToChm(cn, "java/util/HashMap", "AUTO_CODECS", 2)
                | patchMapToChm(cn, "java/util/HashMap", "CACHED_FIELDS", 2);
    }

    private static boolean patchMapToChm(ClassNode cn, String oldMapType, String fieldName, int expectedFields) {
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        AbstractInsnNode[] arr = clinit.instructions.toArray();
        for (int i = 0; i < arr.length; i++) {
            AbstractInsnNode n = arr[i];
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(cn.name) && fi.name.equals(fieldName)
                    && fi.desc.equals("Ljava/util/Map;")) {
                // Walk backwards to find NEW oldMapType and INVOKESPECIAL oldMapType.<init>()V
                AbstractInsnNode pInit = prevReal(n);
                AbstractInsnNode pDup = prevReal(pInit);
                AbstractInsnNode pNew = prevReal(pDup);
                if (pNew instanceof TypeInsnNode tn && tn.getOpcode() == Opcodes.NEW && tn.desc.equals(CHM)
                        && pInit instanceof MethodInsnNode mi && mi.owner.equals(CHM)) {
                    return false;
                }
                if (pNew instanceof TypeInsnNode tn && tn.getOpcode() == Opcodes.NEW && tn.desc.equals(oldMapType)
                        && pDup != null && pDup.getOpcode() == Opcodes.DUP
                        && pInit instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && mi.owner.equals(oldMapType) && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                    tn.desc = CHM;
                    mi.owner = CHM;
                    return true;
                }
                throw new IllegalStateException("Unexpected init pattern for " + cn.name + "." + fieldName);
            }
        }
        throw new IllegalStateException("Field PUTSTATIC not found: " + cn.name + "." + fieldName);
    }

    // 8. Oritech ItemFilterBlockEntity.getBackingStorage guard instanceof ServerLevel
    private static boolean patchItemFilter(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getBackingStorage", "()Lnet/neoforged/neoforge/transfer/ResourceHandler;");
        String levelOwner = null;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals("level")
                    && fi.desc.equals("Lnet/minecraft/world/level/Level;")) {
                levelOwner = fi.owner;
                break;
            }
        }
        if (levelOwner == null) throw new IllegalStateException("level field not found in getBackingStorage");
        AbstractInsnNode f = firstReal(mn);
        if (f instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0
                && nextReal(f) instanceof FieldInsnNode fi && fi.name.equals("level")
                && nextReal(fi) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF) {
            return false;
        }
        LabelNode isSrv = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, levelOwner, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFNE, isSrv));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(isSrv);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        mn.instructions.insertBefore(f, il);
        return true;
    }

    // 9. SFM RegistryBackedResourceType.getItemFromRegistryKey return null if empty
    private static boolean patchRegBacked(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "getItemFromRegistryKey", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/Object;");
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional")
                    && mi.name.equals("get") && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode p = prevReal(n);
                if (p instanceof FrameNode || (p != null && p.getOpcode() == Opcodes.IFEQ) || p instanceof LabelNode) {
                    return false;
                }
                // Check if already patched earlier in method
                for (AbstractInsnNode x : mn.instructions) {
                    if (x instanceof MethodInsnNode xm && xm.owner.equals("java/util/Optional") && xm.name.equals("isEmpty")) {
                        return false;
                    }
                }
                LabelNode present = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, present));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.ACONST_NULL));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(present);
                il.add(new FrameNode(Opcodes.F_NEW, 2,
                        new Object[]{cn.name, "net/minecraft/resources/Identifier"},
                        1, new Object[]{"java/util/Optional"}));
                mn.instructions.insertBefore(n, il);
                return true;
            }
        }
        throw new IllegalStateException("Optional.get() not found in getItemFromRegistryKey");
    }

    // 10. SFM ManagerBlockEntity.isEmpty() and setItems(NonNullList)
    private static boolean patchSfmManager(ClassNode cn) {
        boolean c1 = patchNonNullListIsEmpty(cn, "ITEMS");
        boolean c2 = false;
        MethodNode si = reqMethod(cn, "setItems", "(Lnet/minecraft/core/NonNullList;)V");
        boolean hasAddAll = false;
        for (AbstractInsnNode n : si.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/NonNullList") && mi.name.equals("addAll")) {
                hasAddAll = true;
                break;
            }
        }
        if (hasAddAll) {
            si.instructions.clear();
            si.tryCatchBlocks.clear();
            if (si.localVariables != null) si.localVariables.clear();
            LabelNode loop = new LabelNode();
            LabelNode useEmpty = new LabelNode();
            LabelNode doSet = new LabelNode();
            LabelNode done = new LabelNode();
            InsnList il = si.instructions;
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(loop);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                    new Object[]{cn.name, "net/minecraft/core/NonNullList", Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "ITEMS", "Lnet/minecraft/core/NonNullList;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "ITEMS", "Lnet/minecraft/core/NonNullList;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, useEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            il.add(new JumpInsnNode(Opcodes.GOTO, doSet));
            il.add(useEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                    new Object[]{cn.name, "net/minecraft/core/NonNullList", Opcodes.INTEGER},
                    2, new Object[]{"net/minecraft/core/NonNullList", Opcodes.INTEGER}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
            il.add(doSet);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                    new Object[]{cn.name, "net/minecraft/core/NonNullList", Opcodes.INTEGER},
                    3, new Object[]{"net/minecraft/core/NonNullList", Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"}));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, loop));
            il.add(done);
            il.add(new FrameNode(Opcodes.F_NEW, 3,
                    new Object[]{cn.name, "net/minecraft/core/NonNullList", Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.RETURN));
            c2 = true;
        }
        return c1 || c2;
    }

    // 11. SFM TestBarrelTankBlockEntity.isEmpty()
    private static boolean patchSfmBarrel(ClassNode cn) {
        return patchNonNullListIsEmpty(cn, "items");
    }

    private static boolean patchNonNullListIsEmpty(ClassNode cn, String fieldName) {
        MethodNode mn = reqMethod(cn, "isEmpty", "()Z");
        boolean callsItemStackIsEmpty = false;
        boolean callsListIsEmpty = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("isEmpty")) {
                callsItemStackIsEmpty = true;
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/NonNullList") && mi.name.equals("isEmpty")) {
                callsListIsEmpty = true;
            }
        }
        if (callsItemStackIsEmpty && !callsListIsEmpty) return false;
        if (!callsListIsEmpty) throw new IllegalStateException("Unexpected isEmpty in " + cn.name);

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        LabelNode loop = new LabelNode();
        LabelNode next = new LabelNode();
        LabelNode retTrue = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(loop);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, fieldName, "Lnet/minecraft/core/NonNullList;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, fieldName, "Lnet/minecraft/core/NonNullList;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, next));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(next);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new IincInsnNode(1, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loop));
        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // 12. CM RoomUpgradeEventHandlers
    private static boolean patchCmUpgradeEvents(ClassNode cn) {
        boolean changed = false;
        MethodNode loopM = reqMethod(cn, "doRoomUpgradeLoop", "(Lnet/minecraft/server/MinecraftServer;Ljava/util/function/BiConsumer;)V");
        LabelNode loopHead = null;
        for (AbstractInsnNode n : loopM.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                loopHead = (LabelNode) prev;
                break;
            }
        }
        if (loopHead == null) throw new IllegalStateException("loopHead not found in doRoomUpgradeLoop");
        for (AbstractInsnNode n : loopM.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && ti.desc.equals("net/neoforged/neoforge/attachment/IAttachmentHolder")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DUP && nextReal(nx) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    break;
                }
                LabelNode hasHolder = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasHolder));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
                il.add(hasHolder);
                il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                        "net/minecraft/server/MinecraftServer",
                        "java/util/function/BiConsumer",
                        "dev/compactmods/machines/api/room/registration/IRoomRegistrar",
                        "java/util/Set",
                        "java/util/Iterator",
                        "dev/compactmods/machines/api/room/RoomInstance"
                }, 1, new Object[]{"net/neoforged/neoforge/attachment/IAttachmentHolder"}));
                loopM.instructions.insert(n, il);
                changed = true;
                break;
            }
        }

        MethodNode hb = reqMethod(cn, "handleBasicEvent",
                "(Ldev/compactmods/machines/api/room/RoomInstance;Ldev/compactmods/machines/api/room/upgrade/inventory/RoomUpgradeInventory;Ljava/lang/Class;)V");
        LabelNode hbLoop = null;
        for (AbstractInsnNode n : hb.instructions) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                hbLoop = (LabelNode) prev;
                break;
            }
        }
        if (hbLoop == null) throw new IllegalStateException("hbLoop not found");
        for (AbstractInsnNode n : hb.instructions) {
            if (n.getOpcode() == Opcodes.RETURN) {
                // Only replace the early return right after ItemStack.remove(...) pop (not the final return)
                AbstractInsnNode p = prevReal(n);
                if (p != null && p.getOpcode() == Opcodes.POP && prevReal(p) instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/world/item/ItemStack") && mi.name.equals("remove")) {
                    hb.instructions.insertBefore(n, new JumpInsnNode(Opcodes.GOTO, hbLoop));
                    hb.instructions.remove(n);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    // 13. CM CMServerRoomUpgradeManager
    private static boolean patchCmUpgradeMgr(ClassNode cn) {
        boolean changed = false;
        MethodNode rm = reqMethod(cn, "removeInstance", "(Ljava/util/UUID;)V");
        for (AbstractInsnNode n : rm.instructions) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("remove")
                    && mi.owner.equals("dev/compactmods/machines/server/service/CMServerRoomUpgradeAccessor")) {
                AbstractInsnNode pAload1 = prevReal(n);
                AbstractInsnNode pAload3 = prevReal(pAload1);
                AbstractInsnNode pStore3 = prevReal(pAload3);
                if (pStore3 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 3) {
                    // Check if already guarded right before pAload3
                    AbstractInsnNode nx = prevReal(pAload3);
                    // Wait: guard sits between astore 3 and aload 3; check for IFNULL
                    boolean already = false;
                    for (AbstractInsnNode x : rm.instructions) {
                        if (x instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                            already = true; break;
                        }
                    }
                    if (!already) {
                        LabelNode ok = new LabelNode();
                        InsnList il = new InsnList();
                        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                        il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                        il.add(new InsnNode(Opcodes.RETURN));
                        il.add(ok);
                        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                                cn.name, "java/util/UUID", "java/lang/String",
                                "dev/compactmods/machines/server/service/CMServerRoomUpgradeAccessor"
                        }, 0, new Object[0]));
                        rm.instructions.insertBefore(pAload3, il);
                        changed = true;
                        break;
                    }
                } else {
                    // Already guarded (prev of pAload3 is FrameNode/LabelNode)
                    break;
                }
            }
        }

        MethodNode gm = reqMethod(cn, "get", "(Ljava/util/UUID;)Ljava/util/Optional;");
        for (AbstractInsnNode n : gm.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && ti.desc.equals("dev/compactmods/machines/server/service/CMServerRoomUpgradeAccessor")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx != null && nx.getOpcode() == Opcodes.DUP && nextReal(nx) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                    break;
                }
                LabelNode ok = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(ok);
                il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                        cn.name, "java/util/UUID", "java/lang/String"
                }, 1, new Object[]{"dev/compactmods/machines/server/service/CMServerRoomUpgradeAccessor"}));
                gm.instructions.insert(n, il);
                changed = true;
                break;
            }
        }
        return changed;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode realAt(AbstractInsnNode[] arr, int i) {
        AbstractInsnNode cur = arr[i];
        if (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode) return null;
        return cur;
    }
}
"""


def detect_mod_key(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    for key, targets in MOD_TARGETS.items():
        if all(t in names for t in targets):
            return key
    raise RuntimeError(f"Unrecognized JAR or missing target classes: {jar_path}")


def compile_helper(wd: Path, asm_cp: str, javac_bin: str) -> None:
    src = wd / "W4Mod19Patch.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    proc = subprocess.run([javac_bin, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")


def run_helper(wd: Path, asm_cp: str, java_bin: str, mode: str, target: str, in_file: Path, out_file: Path | None = None) -> str:
    cp = f"{wd}{os.pathsep}{asm_cp}"
    cmd = [java_bin, "-cp", cp, "W4Mod19Patch", mode, target, str(in_file)]
    if out_file is not None:
        cmd.append(str(out_file))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"helper failed ({mode} {target}):\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def check_jar(jar_path: Path, wd: Path, asm_cp: str, java_bin: str) -> str:
    mod_key = detect_mod_key(jar_path)
    states = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, entry in enumerate(MOD_TARGETS[mod_key]):
            in_f = wd / f"chk_{mod_key}_{i}.class"
            in_f.write_bytes(zf.read(entry))
            states.append(run_helper(wd, asm_cp, java_bin, "check", entry, in_f))
    if all(s == "PATCHED" for s in states):
        return "PATCHED"
    if all(s == "UNPATCHED" for s in states):
        return "UNPATCHED"
    return "PARTIAL:" + ",".join(states)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str, java_bin: str) -> str:
    mod_key = detect_mod_key(jar_path)
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, entry in enumerate(MOD_TARGETS[mod_key]):
            in_f = wd / f"in_{mod_key}_{i}.class"
            out_f = wd / f"out_{mod_key}_{i}.class"
            in_f.write_bytes(zf.read(entry))
            res = run_helper(wd, asm_cp, java_bin, "apply", entry, in_f, out_f)
            if res == "PATCHED":
                replacements[entry] = out_f.read_bytes()

    if not replacements:
        return "ALREADY_PATCHED"

    tmp_jar = jar_path.with_name(jar_path.name + ".w4m19.tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename) or zi.filename in seen:
                    continue
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.compress_type = zipfile.ZIP_STORED if (zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar")) else zi.compress_type
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b""
                zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt output zip entry: {bad}")
        os.replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    return f"PATCHED({len(replacements)})"


def inspect_zip(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        bad_crc = zf.testzip()
        dups = len(names) - len(set(names))
        bad_jij = [
            zi.filename for zi in zf.infolist()
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar")
            and zi.compress_type != zipfile.ZIP_STORED
        ]
    return bad_crc, dups, bad_jij


def self_test(jar_path: Path) -> int:
    mod_key = detect_mod_key(jar_path)
    asm_cp = find_asm_classpath()
    javac_bin, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="w4m19_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp, javac_bin)
        c1 = wd / f"c1_{jar_path.name}"
        c2 = wd / f"c2_{jar_path.name}"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r1 = apply_jar(c1, wd, asm_cp, java_bin)
        h1 = sha256_file(c1)
        r2 = apply_jar(c1, wd, asm_cp, java_bin)
        h1_idem = sha256_file(c1)
        idem = (r2 == "ALREADY_PATCHED" and h1 == h1_idem)

        apply_jar(c2, wd, asm_cp, java_bin)
        h2 = sha256_file(c2)
        det = (h1 == h2)

        st = check_jar(c1, wd, asm_cp, java_bin)
        bad_crc, dups, bad_jij = inspect_zip(c1)

        with zipfile.ZipFile(c1, "r") as zf:
            nf = wd / "neg.class"
            nf.write_bytes(zf.read(MOD_NEG_PROBES[mod_key]))
        neg = False
        try:
            run_helper(wd, asm_cp, java_bin, "check", MOD_TARGETS[mod_key][0], nf)
        except RuntimeError:
            neg = True

        ok = idem and det and neg and st == "PATCHED" and bad_crc is None and dups == 0 and not bad_jij
        print(
            f"SELF_TEST [{mod_key}] {jar_path.name}: r1={r1} check={st} "
            f"IDEM={idem} DET={det} NEG={neg} testzip={bad_crc} dups={dups} bad_jij={bad_jij} "
            f"sha256={h1[:12]} ok={ok}"
        )
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", dest="jars", action="append", type=Path, default=None)
    ap.add_argument("pos_jars", nargs="*", type=Path)
    args = ap.parse_args()

    jars: list[Path] = []
    if args.jars:
        jars.extend(args.jars)
    if args.pos_jars:
        jars.extend(args.pos_jars)
    if not jars:
        print("ERROR: specify at least one --jar", file=sys.stderr)
        return 2

    for jp in jars:
        if not jp.exists():
            print(f"ERROR: JAR not found: {jp}", file=sys.stderr)
            return 2

    if args.self_test:
        rc = 0
        for jp in jars:
            rc |= self_test(jp)
        return rc

    asm_cp = find_asm_classpath()
    javac_bin, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="w4m19_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp, javac_bin)
        rc = 0
        for jp in jars:
            if args.check:
                st = check_jar(jp, wd, asm_cp, java_bin)
                print(f"CHECK {jp.name}: {st}")
                if st != "PATCHED":
                    rc = 1
            else:
                res = apply_jar(jp, wd, asm_cp, java_bin)
                print(f"APPLY {jp.name}: {res} sha256={sha256_file(jp)}")
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
