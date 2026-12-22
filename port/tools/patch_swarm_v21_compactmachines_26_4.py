#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + lang patcher for Compact Machines 7.0.89 (MC 26.4).

Targets `compactmachines-neoforge-7.0.89.jar`:
1. Unconditionally disables Compact Machines 3D Gander room previews (which break under
   Vulkan/Iris and stall the server thread on large rooms such as 45x45x45 Soaryn) while
   keeping MachineRoomScreen (PSD enter button + room upgrades button), block rendering,
   and room entry/exit 100% intact:
   - `dev/compactmods/machines/client/config/ClientConfig.generateConfig()`: flips default
     of `enableRoomPreviews` from `true` (`iconst_1`) to `false` (`iconst_0`).
   - `dev/compactmods/machines/client/room/MachineRoomScreen.<init>`: replaces the
     `ENABLE_ROOM_PREVIEWS.get()` check with `iconst_0` so `roomPreviewEnabled` is always
     `false` and `PlayerStartedRoomTrackingPacket` is never sent.
   - `dev/compactmods/machines/client/machine/ClientMachinePacketHandler.openRoomPreviewScreen`:
     replaces the `ENABLE_ROOM_PREVIEWS.get()` check with `iconst_0` so Gander
     `VirtualLevel` / `LevelBakery.bakeVertices` is never scheduled asynchronously.
   - `dev/compactmods/machines/client/room/ClientRoomPacketHandler.handleBlockData`: no-ops
     the room-block preview bake handler as defense-in-depth.
   - `dev/compactmods/machines/machine/block/BoundCompactMachineBlock.lambda$useWithoutItem$1`:
     passes an empty `new StructureTemplate()` to `OpenMachinePreviewScreenPacket` instead
     of blocking the server thread in `RoomBlocks.getInternalBlocks(...).get()`.
2. Preserves anvil custom names (`DataComponents.CUSTOM_NAME`) on first bind of an unbound
   machine:
   - `dev/compactmods/machines/machine/block/BoundCompactMachineBlockEntity`: adds
     `public void oalgo$setCustomName(Component)`.
   - `dev/compactmods/machines/machine/block/UnboundCompactMachineBlock`: adds
     `private static void oalgo$copyCustomName(Level, BlockPos, UnboundCompactMachineEntity)`
     and invokes it inside `lambda$useItemOn$0` right after the bound machine block entity
     is initialized.
3. Adds missing template lang keys (`machine.compactmachines.farming` and
   `machine.compactmachines.soaryn`) to
   `data/compactmachines/datapacks/basic_templates/assets/compactmachines/lang/en_us.json`.
4. Fixes MC 26.4 `AttachmentHolder.deserializeAttachments(ValueInput)` reflection crash:
   - `dev/compactmods/machines/data/AttachmentBasedDataFile.<init>`: updates
     `ObfuscationReflectionHelper.findMethod` from `(HolderLookup$Provider, CompoundTag)`
     to `(ValueInput)` (NeoForge 26.4 API).
   - `dev/compactmods/machines/data/AttachmentBasedDataFile.lambda$makeCodec$2`: wraps the
     deserialized `CompoundTag` with
     `TagValueInput.create(ProblemReporter.DISCARDING, server.registryAccess(), tag)`.
5. Fixes `NullPointerException` in `SpawnManager.CODEC` during `saveAll()` / `serverStopping()`:
   - `dev/compactmods/machines/room/spawn/SpawnManager`: adds
     `private static RoomSpawn oalgo$resolveDefaultSpawn(SpawnManager)` and routes
     `lambda$static$3` (`default_spawn` getter) through it so an uninitialized `null`
     `defaultSpawn` lazily resolves from `getRoomInstance().boundaries().defaultSpawn()`
     (falling back to `new RoomSpawn(Vec3.ZERO, Vec2.ZERO)` if room registration is
     unavailable) instead of passing `null` into `RoomSpawn.CODEC`.

Uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only (no COMPUTE_FRAMES / EXPAND_FRAMES).
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "dev/compactmods/machines/client/config/ClientConfig.class",
    "dev/compactmods/machines/client/room/MachineRoomScreen.class",
    "dev/compactmods/machines/client/machine/ClientMachinePacketHandler.class",
    "dev/compactmods/machines/client/room/ClientRoomPacketHandler.class",
    "dev/compactmods/machines/machine/block/BoundCompactMachineBlock.class",
    "dev/compactmods/machines/machine/block/BoundCompactMachineBlockEntity.class",
    "dev/compactmods/machines/machine/block/UnboundCompactMachineBlock.class",
    "dev/compactmods/machines/data/AttachmentBasedDataFile.class",
    "dev/compactmods/machines/room/spawn/SpawnManager.class",
)

LANG_ENTRY = (
    "data/compactmachines/datapacks/basic_templates/"
    "assets/compactmachines/lang/en_us.json"
)
REQUIRED_LANG_KEYS = {
    "machine.compactmachines.farming": "Compact Machine (Farming)",
    "machine.compactmachines.soaryn": "Compact Machine (Soaryn)",
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CompactMachinesPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String CLIENT_CONFIG_REL = "dev/compactmods/machines/client/config/ClientConfig.class";
    static final String CLIENT_CONFIG_OWNER = "dev/compactmods/machines/client/config/ClientConfig";
    static final String SCREEN_REL = "dev/compactmods/machines/client/room/MachineRoomScreen.class";
    static final String SCREEN_OWNER = "dev/compactmods/machines/client/room/MachineRoomScreen";
    static final String MACHINE_PKT_REL = "dev/compactmods/machines/client/machine/ClientMachinePacketHandler.class";
    static final String ROOM_PKT_REL = "dev/compactmods/machines/client/room/ClientRoomPacketHandler.class";
    static final String BOUND_BLK_REL = "dev/compactmods/machines/machine/block/BoundCompactMachineBlock.class";
    static final String BOUND_BE_REL = "dev/compactmods/machines/machine/block/BoundCompactMachineBlockEntity.class";
    static final String BOUND_BE_OWNER = "dev/compactmods/machines/machine/block/BoundCompactMachineBlockEntity";
    static final String UNBOUND_BLK_REL = "dev/compactmods/machines/machine/block/UnboundCompactMachineBlock.class";
    static final String UNBOUND_BLK_OWNER = "dev/compactmods/machines/machine/block/UnboundCompactMachineBlock";
    static final String UNBOUND_BE_OWNER = "dev/compactmods/machines/machine/block/UnboundCompactMachineEntity";
    static final String ATTACHMENT_FILE_REL = "dev/compactmods/machines/data/AttachmentBasedDataFile.class";
    static final String SPAWN_MGR_REL = "dev/compactmods/machines/room/spawn/SpawnManager.class";
    static final String SPAWN_MGR_OWNER = "dev/compactmods/machines/room/spawn/SpawnManager";

    static final String COMPONENT_DESC = "Lnet/minecraft/network/chat/Component;";
    static final String LEVEL_OWNER = "net/minecraft/world/level/Level";
    static final String BLOCKPOS_OWNER = "net/minecraft/core/BlockPos";
    static final String BE_OWNER = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String TEMPLATE_OWNER = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
    static final String BUILDER_OWNER = "net/neoforged/neoforge/common/ModConfigSpec$Builder";
    static final String BOOLVAL_OWNER = "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue";
    static final String ATTACHMENT_HOLDER_OWNER = "net/neoforged/neoforge/attachment/AttachmentHolder";
    static final String HOLDER_LOOKUP_PROVIDER_OWNER = "net/minecraft/core/HolderLookup$Provider";
    static final String HOLDER_GETTER_PROVIDER_OWNER = "net/minecraft/core/HolderGetter$Provider";
    static final String COMPOUND_TAG_OWNER = "net/minecraft/nbt/CompoundTag";
    static final String VALUE_INPUT_OWNER = "net/minecraft/world/level/storage/ValueInput";
    static final String TAG_VALUE_INPUT_OWNER = "net/minecraft/world/level/storage/TagValueInput";
    static final String PROBLEM_REPORTER_OWNER = "net/minecraft/util/ProblemReporter";
    static final String OBF_REFLECT_OWNER = "net/neoforged/fml/util/ObfuscationReflectionHelper";
    static final String MC_SERVER_OWNER = "net/minecraft/server/MinecraftServer";
    static final String ROOM_SPAWN_OWNER = "dev/compactmods/machines/room/spawn/RoomSpawn";
    static final String ROOM_SPAWN_DESC = "L" + ROOM_SPAWN_OWNER + ";";
    static final String ROOM_INSTANCE_OWNER = "dev/compactmods/machines/api/room/RoomInstance";
    static final String ROOM_BOUNDARIES_OWNER = "dev/compactmods/machines/api/room/spatial/IRoomBoundaries";
    static final String VEC3_OWNER = "net/minecraft/world/phys/Vec3";
    static final String VEC2_OWNER = "net/minecraft/world/phys/Vec2";

    static final String SET_NAME_METHOD = "oalgo$setCustomName";
    static final String SET_NAME_DESC = "(" + COMPONENT_DESC + ")V";
    static final String COPY_NAME_METHOD = "oalgo$copyCustomName";
    static final String COPY_NAME_DESC = "(L" + LEVEL_OWNER + ";L" + BLOCKPOS_OWNER + ";L" + UNBOUND_BE_OWNER + ";)V";
    static final String RESOLVE_SPAWN_METHOD = "oalgo$resolveDefaultSpawn";
    static final String RESOLVE_SPAWN_DESC = "(L" + SPAWN_MGR_OWNER + ";)" + ROOM_SPAWN_DESC;

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21CompactMachinesPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int rc = RC_OK;
        rc = combine(rc, patchClientConfig(inDir, outDir, apply));
        rc = combine(rc, patchMachineRoomScreen(inDir, outDir, apply));
        rc = combine(rc, patchClientMachinePacketHandler(inDir, outDir, apply));
        rc = combine(rc, patchClientRoomPacketHandler(inDir, outDir, apply));
        rc = combine(rc, patchBoundCompactMachineBlock(inDir, outDir, apply));
        rc = combine(rc, patchBoundCompactMachineBlockEntity(inDir, outDir, apply));
        rc = combine(rc, patchUnboundCompactMachineBlock(inDir, outDir, apply));
        rc = combine(rc, patchAttachmentBasedDataFile(inDir, outDir, apply));
        rc = combine(rc, patchSpawnManager(inDir, outDir, apply));
        System.exit(rc);
    }

    static int combine(int cur, int next) {
        if (cur == RC_PRECOND_FAIL || next == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        if (cur == RC_NEEDS_PATCH || next == RC_NEEDS_PATCH) return RC_NEEDS_PATCH;
        return RC_OK;
    }

    static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            return null;
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path out = outDir.resolve(rel);
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static int patchClientConfig(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, CLIENT_CONFIG_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(cn, "generateConfig", "()V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ClientConfig.generateConfig()V missing");
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode targetConst = null;
        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "enableRoomPreviews".equals(ldc.cst)) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 != null && n2 instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && BUILDER_OWNER.equals(mi.owner)
                        && "define".equals(mi.name)
                        && ("(Ljava/lang/String;Z)L" + BOOLVAL_OWNER + ";").equals(mi.desc)) {
                    if (n1.getOpcode() == Opcodes.ICONST_1) {
                        unpatched++;
                        targetConst = n1;
                    } else if (n1.getOpcode() == Opcodes.ICONST_0) {
                        patched++;
                    }
                }
            }
        }
        if (patched == 1 && unpatched == 0) {
            return RC_OK;
        }
        if (unpatched != 1 || patched != 0) {
            System.err.println("PRECOND_FAIL: ClientConfig.generateConfig unexpected matches unpatched="
                    + unpatched + " patched=" + patched);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;
        mn.instructions.set(targetConst, new InsnNode(Opcodes.ICONST_0));
        writeClass(outDir, CLIENT_CONFIG_REL, cn);
        return RC_OK;
    }

    static int patchPreviewFlagGuard(
            Path inDir, Path outDir, boolean apply,
            String rel, String methodName, String methodDesc,
            String anchorKind, String anchorDetail) throws Exception {
        ClassNode cn = readClass(inDir, rel);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing " + rel + " " + methodName + methodDesc);
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode[]> unpatchedSeqs = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && CLIENT_CONFIG_OWNER.equals(fi.owner)
                    && "ENABLE_ROOM_PREVIEWS".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 instanceof MethodInsnNode m1 && m1.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && BOOLVAL_OWNER.equals(m1.owner) && "get".equals(m1.name)
                        && n2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST
                        && "java/lang/Boolean".equals(t2.desc)
                        && n3 instanceof MethodInsnNode m3 && m3.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/lang/Boolean".equals(m3.owner) && "booleanValue".equals(m3.name)
                        && n4 instanceof JumpInsnNode j4 && j4.getOpcode() == Opcodes.IFEQ) {
                    unpatchedSeqs.add(new AbstractInsnNode[]{fi, m1, t2, m3});
                } else {
                    System.err.println("PRECOND_FAIL: unexpected ENABLE_ROOM_PREVIEWS sequence in " + rel);
                    return RC_PRECOND_FAIL;
                }
            }
        }
        if (unpatchedSeqs.size() == 1) {
            if (!apply) return RC_NEEDS_PATCH;
            AbstractInsnNode[] seq = unpatchedSeqs.get(0);
            mn.instructions.set(seq[0], new InsnNode(Opcodes.ICONST_0));
            mn.instructions.remove(seq[1]);
            mn.instructions.remove(seq[2]);
            mn.instructions.remove(seq[3]);
            writeClass(outDir, rel, cn);
            return RC_OK;
        }
        if (unpatchedSeqs.size() > 1) {
            System.err.println("PRECOND_FAIL: multiple ENABLE_ROOM_PREVIEWS guards in " + rel);
            return RC_PRECOND_FAIL;
        }
        // Check idempotent patched state: anchor followed immediately by ICONST_0 + IFEQ
        int patchedCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean isAnchor = false;
            if ("PUTFIELD".equals(anchorKind) && n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && anchorDetail.equals(fi.name)) {
                isAnchor = true;
            } else if ("CHECKCAST_ASTORE".equals(anchorKind) && n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.CHECKCAST
                    && anchorDetail.equals(ti.desc)) {
                AbstractInsnNode store = nextReal(ti);
                if (store instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    n = store;
                    isAnchor = true;
                }
            }
            if (isAnchor) {
                AbstractInsnNode c = nextReal(n);
                AbstractInsnNode j = nextReal(c);
                if (c != null && c.getOpcode() == Opcodes.ICONST_0
                        && j instanceof JumpInsnNode && j.getOpcode() == Opcodes.IFEQ) {
                    patchedCount++;
                }
            }
        }
        if (patchedCount == 1) {
            return RC_OK;
        }
        System.err.println("PRECOND_FAIL: neither unpatched nor patched guard found in " + rel);
        return RC_PRECOND_FAIL;
    }

    static int patchMachineRoomScreen(Path inDir, Path outDir, boolean apply) throws Exception {
        return patchPreviewFlagGuard(
                inDir, outDir, apply,
                SCREEN_REL,
                "<init>",
                "(Lnet/minecraft/network/chat/Component;Lnet/minecraft/core/GlobalPos;Ljava/lang/String;)V",
                "PUTFIELD",
                "roomCode");
    }

    static int patchClientMachinePacketHandler(Path inDir, Path outDir, boolean apply) throws Exception {
        return patchPreviewFlagGuard(
                inDir, outDir, apply,
                MACHINE_PKT_REL,
                "openRoomPreviewScreen",
                "(Ldev/compactmods/machines/network/machine/OpenMachinePreviewScreenPacket;)V",
                "CHECKCAST_ASTORE",
                SCREEN_OWNER);
    }

    static int patchClientRoomPacketHandler(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, ROOM_PKT_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(cn, "handleBlockData", "(L" + TEMPLATE_OWNER + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ClientRoomPacketHandler.handleBlockData missing");
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> realInsns = new ArrayList<>();
        boolean hasLevelBakery = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
                continue;
            }
            realInsns.add(n);
            if (n instanceof MethodInsnNode mi && "dev/compactmods/gander/render/geometry/LevelBakery".equals(mi.owner)) {
                hasLevelBakery = true;
            }
        }
        if (realInsns.size() == 1 && realInsns.get(0).getOpcode() == Opcodes.RETURN) {
            return RC_OK;
        }
        if (!hasLevelBakery) {
            System.err.println("PRECOND_FAIL: ClientRoomPacketHandler.handleBlockData unexpected body");
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        writeClass(outDir, ROOM_PKT_REL, cn);
        return RC_OK;
    }

    static int patchBoundCompactMachineBlock(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, BOUND_BLK_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(
                cn,
                "lambda$useWithoutItem$1",
                "(Lnet/minecraft/world/entity/player/Player;"
                        + "L" + BOUND_BE_OWNER + ";"
                        + "L" + LEVEL_OWNER + ";"
                        + "L" + BLOCKPOS_OWNER + ";"
                        + "Ljava/lang/String;"
                        + "Ldev/compactmods/machines/api/room/RoomInstance;)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: BoundCompactMachineBlock.lambda$useWithoutItem$1 missing");
            return RC_PRECOND_FAIL;
        }
        // Check unpatched: ALOAD 6; INVOKEVIRTUAL level; INVOKEVIRTUAL getServer; ALOAD 5;
        // INVOKESTATIC RoomBlocks.getInternalBlocks; INVOKEVIRTUAL CompletableFuture.get; CHECKCAST StructureTemplate
        List<AbstractInsnNode[]> unpatchedSeqs = new ArrayList<>();
        int patchedEmptyTemplates = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "dev/compactmods/machines/room/RoomBlocks".equals(mi.owner)
                    && "getInternalBlocks".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(mi);      // ALOAD 5
                AbstractInsnNode p2 = prevReal(p1);      // INVOKEVIRTUAL getServer
                AbstractInsnNode p3 = prevReal(p2);      // INVOKEVIRTUAL level
                AbstractInsnNode p4 = prevReal(p3);      // ALOAD 6
                AbstractInsnNode n1 = nextReal(mi);      // INVOKEVIRTUAL CompletableFuture.get
                AbstractInsnNode n2 = nextReal(n1);      // CHECKCAST StructureTemplate
                if (p4 instanceof VarInsnNode v4 && v4.getOpcode() == Opcodes.ALOAD && v4.var == 6
                        && p3 instanceof MethodInsnNode m3 && "level".equals(m3.name)
                        && p2 instanceof MethodInsnNode m2 && "getServer".equals(m2.name)
                        && p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 5
                        && n1 instanceof MethodInsnNode m1 && "java/util/concurrent/CompletableFuture".equals(m1.owner)
                        && "get".equals(m1.name)
                        && n2 instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST
                        && TEMPLATE_OWNER.equals(t2.desc)) {
                    unpatchedSeqs.add(new AbstractInsnNode[]{p4, p3, p2, p1, mi, n1, n2});
                } else {
                    System.err.println("PRECOND_FAIL: unexpected RoomBlocks.getInternalBlocks sequence");
                    return RC_PRECOND_FAIL;
                }
            }
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && TEMPLATE_OWNER.equals(ti.desc)) {
                AbstractInsnNode d = nextReal(ti);
                AbstractInsnNode init = nextReal(d);
                AbstractInsnNode st = nextReal(init);
                if (d != null && d.getOpcode() == Opcodes.DUP
                        && init instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && TEMPLATE_OWNER.equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && "()V".equals(mi.desc)
                        && st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 7) {
                    patchedEmptyTemplates++;
                }
            }
        }
        if (unpatchedSeqs.isEmpty() && patchedEmptyTemplates == 1) {
            return RC_OK;
        }
        if (unpatchedSeqs.size() != 1 || patchedEmptyTemplates != 0) {
            System.err.println("PRECOND_FAIL: BoundCompactMachineBlock.lambda$useWithoutItem$1 unpatched="
                    + unpatchedSeqs.size() + " patched=" + patchedEmptyTemplates);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;
        AbstractInsnNode[] seq = unpatchedSeqs.get(0);
        InsnList repl = new InsnList();
        repl.add(new TypeInsnNode(Opcodes.NEW, TEMPLATE_OWNER));
        repl.add(new InsnNode(Opcodes.DUP));
        repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TEMPLATE_OWNER, "<init>", "()V", false));
        mn.instructions.insertBefore(seq[0], repl);
        for (AbstractInsnNode old : seq) {
            mn.instructions.remove(old);
        }
        writeClass(outDir, BOUND_BLK_REL, cn);
        return RC_OK;
    }

    static int patchBoundCompactMachineBlockEntity(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, BOUND_BE_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        boolean hasCustomNameField = false;
        for (FieldNode fn : cn.fields) {
            if ("customName".equals(fn.name) && COMPONENT_DESC.equals(fn.desc)) {
                hasCustomNameField = true;
                break;
            }
        }
        if (!hasCustomNameField) {
            System.err.println("PRECOND_FAIL: BoundCompactMachineBlockEntity.customName field missing");
            return RC_PRECOND_FAIL;
        }
        if (findMethod(cn, SET_NAME_METHOD, SET_NAME_DESC) != null) {
            return RC_OK;
        }
        if (!apply) return RC_NEEDS_PATCH;

        MethodNode setter = new MethodNode(Opcodes.ACC_PUBLIC, SET_NAME_METHOD, SET_NAME_DESC, null, null);
        setter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        setter.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, BOUND_BE_OWNER, "customName", COMPONENT_DESC));
        setter.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        setter.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOUND_BE_OWNER, "setChanged", "()V", false));
        setter.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(setter);

        writeClass(outDir, BOUND_BE_REL, cn);
        return RC_OK;
    }

    static int patchUnboundCompactMachineBlock(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, UNBOUND_BLK_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(
                cn,
                "lambda$useItemOn$0",
                "(L" + LEVEL_OWNER + ";"
                        + "Lnet/minecraft/server/MinecraftServer;"
                        + "Lnet/minecraft/server/level/ServerPlayer;"
                        + "Lnet/minecraft/world/entity/player/Player;"
                        + "L" + BLOCKPOS_OWNER + ";"
                        + "Lnet/minecraft/world/item/ItemStack;"
                        + "L" + UNBOUND_BE_OWNER + ";)V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: UnboundCompactMachineBlock.lambda$useItemOn$0 missing");
            return RC_PRECOND_FAIL;
        }
        boolean hasHelper = findMethod(cn, COPY_NAME_METHOD, COPY_NAME_DESC) != null;
        int callCount = 0;
        MethodInsnNode ifPresentInsn = null;
        int ifPresentCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi) {
                if (mi.getOpcode() == Opcodes.INVOKESTATIC
                        && UNBOUND_BLK_OWNER.equals(mi.owner)
                        && COPY_NAME_METHOD.equals(mi.name)
                        && COPY_NAME_DESC.equals(mi.desc)) {
                    callCount++;
                }
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/util/Optional".equals(mi.owner)
                        && "ifPresent".equals(mi.name)
                        && "(Ljava/util/function/Consumer;)V".equals(mi.desc)) {
                    ifPresentCount++;
                    ifPresentInsn = mi;
                }
            }
        }
        if (hasHelper && callCount == 1) {
            return RC_OK;
        }
        if (hasHelper || callCount != 0 || ifPresentCount != 1 || ifPresentInsn == null) {
            System.err.println("PRECOND_FAIL: UnboundCompactMachineBlock.lambda$useItemOn$0 hasHelper="
                    + hasHelper + " callCount=" + callCount + " ifPresentCount=" + ifPresentCount);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ALOAD, 4));
        call.add(new VarInsnNode(Opcodes.ALOAD, 6));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, UNBOUND_BLK_OWNER, COPY_NAME_METHOD, COPY_NAME_DESC, false));
        mn.instructions.insert(ifPresentInsn, call);

        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                COPY_NAME_METHOD, COPY_NAME_DESC, null, null);
        LabelNode lEnd = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, UNBOUND_BE_OWNER, "customName", "()" + COMPONENT_DESC, false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, LEVEL_OWNER, "getBlockEntity",
                "(L" + BLOCKPOS_OWNER + ";)L" + BE_OWNER + ";", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        helper.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, BOUND_BE_OWNER));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BOUND_BE_OWNER));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, BOUND_BE_OWNER, SET_NAME_METHOD, SET_NAME_DESC, false));
        helper.instructions.add(lEnd);
        helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        writeClass(outDir, UNBOUND_BLK_REL, cn);
        return RC_OK;
    }

    static boolean isTypeLdc(AbstractInsnNode n, String internalName) {
        return n instanceof LdcInsnNode ldc
                && ldc.cst instanceof Type t
                && t.getSort() == Type.OBJECT
                && internalName.equals(t.getInternalName());
    }

    static int patchAttachmentBasedDataFile(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, ATTACHMENT_FILE_REL);
        if (cn == null) return RC_PRECOND_FAIL;

        MethodNode initMn = findMethod(
                cn,
                "<init>",
                "(L" + MC_SERVER_OWNER + ";Lcom/mojang/serialization/MapCodec;Ljava/util/function/Function;)V");
        if (initMn == null) {
            System.err.println("PRECOND_FAIL: AttachmentBasedDataFile.<init> missing");
            return RC_PRECOND_FAIL;
        }
        MethodNode codecMn = findMethod(
                cn,
                "lambda$makeCodec$2",
                "(L" + MC_SERVER_OWNER + ";L" + COMPOUND_TAG_OWNER + ";Ljava/lang/Object;)L"
                        + ATTACHMENT_HOLDER_OWNER + ";");
        if (codecMn == null) {
            System.err.println("PRECOND_FAIL: AttachmentBasedDataFile.lambda$makeCodec$2 missing");
            return RC_PRECOND_FAIL;
        }

        // 1) Inspect <init> findMethod(AttachmentHolder.class, "deserializeAttachments", ...)
        List<AbstractInsnNode[]> initUnpatched = new ArrayList<>();
        int initPatched = 0;
        for (AbstractInsnNode n = initMn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && OBF_REFLECT_OWNER.equals(mi.owner)
                    && "findMethod".equals(mi.name)
                    && "(Ljava/lang/Class;Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                AbstractInsnNode p4 = prevReal(p3);
                AbstractInsnNode p5 = prevReal(p4);
                AbstractInsnNode p6 = prevReal(p5);
                AbstractInsnNode p7 = prevReal(p6);
                if (p1 != null && p1.getOpcode() == Opcodes.AASTORE
                        && isTypeLdc(p2, VALUE_INPUT_OWNER)
                        && p3 != null && p3.getOpcode() == Opcodes.ICONST_0
                        && p4 != null && p4.getOpcode() == Opcodes.DUP
                        && p5 instanceof TypeInsnNode t5 && t5.getOpcode() == Opcodes.ANEWARRAY
                        && "java/lang/Class".equals(t5.desc)
                        && p6 != null && p6.getOpcode() == Opcodes.ICONST_1
                        && p7 instanceof LdcInsnNode l7 && "deserializeAttachments".equals(l7.cst)) {
                    initPatched++;
                    continue;
                }
                AbstractInsnNode p8 = prevReal(p7);
                AbstractInsnNode p9 = prevReal(p8);
                AbstractInsnNode p10 = prevReal(p9);
                AbstractInsnNode p11 = prevReal(p10);
                if (p1 != null && p1.getOpcode() == Opcodes.AASTORE
                        && isTypeLdc(p2, COMPOUND_TAG_OWNER)
                        && p3 != null && p3.getOpcode() == Opcodes.ICONST_1
                        && p4 != null && p4.getOpcode() == Opcodes.DUP
                        && p5 != null && p5.getOpcode() == Opcodes.AASTORE
                        && isTypeLdc(p6, HOLDER_LOOKUP_PROVIDER_OWNER)
                        && p7 != null && p7.getOpcode() == Opcodes.ICONST_0
                        && p8 != null && p8.getOpcode() == Opcodes.DUP
                        && p9 instanceof TypeInsnNode t9 && t9.getOpcode() == Opcodes.ANEWARRAY
                        && "java/lang/Class".equals(t9.desc)
                        && p10 != null && p10.getOpcode() == Opcodes.ICONST_2
                        && p11 instanceof LdcInsnNode l11 && "deserializeAttachments".equals(l11.cst)) {
                    initUnpatched.add(new AbstractInsnNode[]{p10, p9, p8, p7, p6, p5, p4, p3, p2, p1});
                } else {
                    System.err.println("PRECOND_FAIL: unexpected findMethod sequence in AttachmentBasedDataFile.<init>");
                    return RC_PRECOND_FAIL;
                }
            }
        }
        boolean initNeedsPatch;
        if (initPatched == 1 && initUnpatched.isEmpty()) {
            initNeedsPatch = false;
        } else if (initUnpatched.size() == 1 && initPatched == 0) {
            initNeedsPatch = true;
        } else {
            System.err.println("PRECOND_FAIL: AttachmentBasedDataFile.<init> unpatched="
                    + initUnpatched.size() + " patched=" + initPatched);
            return RC_PRECOND_FAIL;
        }

        // 2) Inspect lambda$makeCodec$2 invoke(holder, ...)
        String createDesc = "(L" + PROBLEM_REPORTER_OWNER + ";L" + HOLDER_GETTER_PROVIDER_OWNER
                + ";L" + COMPOUND_TAG_OWNER + ";)L" + VALUE_INPUT_OWNER + ";";
        List<AbstractInsnNode[]> codecUnpatched = new ArrayList<>();
        int codecPatched = 0;
        for (AbstractInsnNode n = codecMn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/lang/reflect/Method".equals(mi.owner)
                    && "invoke".equals(mi.name)
                    && "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                AbstractInsnNode p3 = prevReal(p2);
                AbstractInsnNode p4 = prevReal(p3);
                AbstractInsnNode p5 = prevReal(p4);
                AbstractInsnNode p6 = prevReal(p5);
                AbstractInsnNode p7 = prevReal(p6);
                AbstractInsnNode p8 = prevReal(p7);
                AbstractInsnNode p9 = prevReal(p8);
                AbstractInsnNode p10 = prevReal(p9);
                if (p1 != null && p1.getOpcode() == Opcodes.AASTORE
                        && p2 instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKESTATIC
                        && TAG_VALUE_INPUT_OWNER.equals(m2.owner) && "create".equals(m2.name)
                        && createDesc.equals(m2.desc)
                        && p3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 2
                        && p4 instanceof MethodInsnNode m4 && m4.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && MC_SERVER_OWNER.equals(m4.owner) && "registryAccess".equals(m4.name)
                        && p5 instanceof VarInsnNode v5 && v5.getOpcode() == Opcodes.ALOAD && v5.var == 1
                        && p6 instanceof FieldInsnNode f6 && f6.getOpcode() == Opcodes.GETSTATIC
                        && PROBLEM_REPORTER_OWNER.equals(f6.owner) && "DISCARDING".equals(f6.name)
                        && p7 != null && p7.getOpcode() == Opcodes.ICONST_0
                        && p8 != null && p8.getOpcode() == Opcodes.DUP
                        && p9 instanceof TypeInsnNode t9 && t9.getOpcode() == Opcodes.ANEWARRAY
                        && "java/lang/Object".equals(t9.desc)
                        && p10 != null && p10.getOpcode() == Opcodes.ICONST_1) {
                    codecPatched++;
                    continue;
                }
                AbstractInsnNode p11 = prevReal(p10);
                if (p1 != null && p1.getOpcode() == Opcodes.AASTORE
                        && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 2
                        && p3 != null && p3.getOpcode() == Opcodes.ICONST_1
                        && p4 != null && p4.getOpcode() == Opcodes.DUP
                        && p5 != null && p5.getOpcode() == Opcodes.AASTORE
                        && p6 instanceof MethodInsnNode m6 && m6.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && MC_SERVER_OWNER.equals(m6.owner) && "registryAccess".equals(m6.name)
                        && p7 instanceof VarInsnNode v7 && v7.getOpcode() == Opcodes.ALOAD && v7.var == 1
                        && p8 != null && p8.getOpcode() == Opcodes.ICONST_0
                        && p9 != null && p9.getOpcode() == Opcodes.DUP
                        && p10 instanceof TypeInsnNode t10 && t10.getOpcode() == Opcodes.ANEWARRAY
                        && "java/lang/Object".equals(t10.desc)
                        && p11 != null && p11.getOpcode() == Opcodes.ICONST_2) {
                    codecUnpatched.add(new AbstractInsnNode[]{p11, p10, p9, p8, p7, p6, p5, p4, p3, p2, p1});
                } else {
                    System.err.println("PRECOND_FAIL: unexpected invoke sequence in AttachmentBasedDataFile.lambda$makeCodec$2");
                    return RC_PRECOND_FAIL;
                }
            }
        }
        boolean codecNeedsPatch;
        if (codecPatched == 1 && codecUnpatched.isEmpty()) {
            codecNeedsPatch = false;
        } else if (codecUnpatched.size() == 1 && codecPatched == 0) {
            codecNeedsPatch = true;
        } else {
            System.err.println("PRECOND_FAIL: AttachmentBasedDataFile.lambda$makeCodec$2 unpatched="
                    + codecUnpatched.size() + " patched=" + codecPatched);
            return RC_PRECOND_FAIL;
        }

        if (!initNeedsPatch && !codecNeedsPatch) {
            return RC_OK;
        }
        if (!apply) return RC_NEEDS_PATCH;

        if (initNeedsPatch) {
            AbstractInsnNode[] seq = initUnpatched.get(0);
            InsnList repl = new InsnList();
            repl.add(new InsnNode(Opcodes.ICONST_1));
            repl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            repl.add(new InsnNode(Opcodes.DUP));
            repl.add(new InsnNode(Opcodes.ICONST_0));
            repl.add(new LdcInsnNode(Type.getObjectType(VALUE_INPUT_OWNER)));
            repl.add(new InsnNode(Opcodes.AASTORE));
            initMn.instructions.insertBefore(seq[0], repl);
            for (AbstractInsnNode old : seq) {
                initMn.instructions.remove(old);
            }
        }
        if (codecNeedsPatch) {
            AbstractInsnNode[] seq = codecUnpatched.get(0);
            InsnList repl = new InsnList();
            repl.add(new InsnNode(Opcodes.ICONST_1));
            repl.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            repl.add(new InsnNode(Opcodes.DUP));
            repl.add(new InsnNode(Opcodes.ICONST_0));
            repl.add(new FieldInsnNode(
                    Opcodes.GETSTATIC, PROBLEM_REPORTER_OWNER, "DISCARDING",
                    "L" + PROBLEM_REPORTER_OWNER + ";"));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
            repl.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, MC_SERVER_OWNER, "registryAccess",
                    "()Lnet/minecraft/core/RegistryAccess$Frozen;", false));
            repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
            repl.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, TAG_VALUE_INPUT_OWNER, "create", createDesc, false));
            repl.add(new InsnNode(Opcodes.AASTORE));
            codecMn.instructions.insertBefore(seq[0], repl);
            for (AbstractInsnNode old : seq) {
                codecMn.instructions.remove(old);
            }
        }

        writeClass(outDir, ATTACHMENT_FILE_REL, cn);
        return RC_OK;
    }

    static int patchSpawnManager(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, SPAWN_MGR_REL);
        if (cn == null) return RC_PRECOND_FAIL;

        boolean hasDefaultSpawnField = false;
        for (FieldNode fn : cn.fields) {
            if ("defaultSpawn".equals(fn.name) && ROOM_SPAWN_DESC.equals(fn.desc)) {
                hasDefaultSpawnField = true;
                break;
            }
        }
        if (!hasDefaultSpawnField) {
            System.err.println("PRECOND_FAIL: SpawnManager.defaultSpawn field missing");
            return RC_PRECOND_FAIL;
        }
        if (findMethod(cn, "getRoomInstance", "()L" + ROOM_INSTANCE_OWNER + ";") == null) {
            System.err.println("PRECOND_FAIL: SpawnManager.getRoomInstance() missing");
            return RC_PRECOND_FAIL;
        }
        MethodNode getterMn = findMethod(cn, "lambda$static$3", RESOLVE_SPAWN_DESC);
        if (getterMn == null) {
            System.err.println("PRECOND_FAIL: SpawnManager.lambda$static$3 missing");
            return RC_PRECOND_FAIL;
        }

        List<AbstractInsnNode> realInsns = new ArrayList<>();
        for (AbstractInsnNode n = getterMn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) {
                continue;
            }
            realInsns.add(n);
        }
        boolean hasHelper = findMethod(cn, RESOLVE_SPAWN_METHOD, RESOLVE_SPAWN_DESC) != null;

        boolean isPatchedGetter = realInsns.size() == 3
                && realInsns.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && realInsns.get(1) instanceof MethodInsnNode m1 && m1.getOpcode() == Opcodes.INVOKESTATIC
                && SPAWN_MGR_OWNER.equals(m1.owner)
                && RESOLVE_SPAWN_METHOD.equals(m1.name)
                && RESOLVE_SPAWN_DESC.equals(m1.desc)
                && realInsns.get(2).getOpcode() == Opcodes.ARETURN;

        if (hasHelper && isPatchedGetter) {
            return RC_OK;
        }

        boolean isUnpatchedGetter = realInsns.size() == 3
                && realInsns.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                && realInsns.get(1) instanceof FieldInsnNode f1 && f1.getOpcode() == Opcodes.GETFIELD
                && SPAWN_MGR_OWNER.equals(f1.owner)
                && "defaultSpawn".equals(f1.name)
                && ROOM_SPAWN_DESC.equals(f1.desc)
                && realInsns.get(2).getOpcode() == Opcodes.ARETURN;

        if (hasHelper || !isUnpatchedGetter) {
            System.err.println("PRECOND_FAIL: SpawnManager.lambda$static$3 unexpected shape hasHelper="
                    + hasHelper + " realInsns=" + realInsns.size());
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        getterMn.instructions.set(
                realInsns.get(1),
                new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SPAWN_MGR_OWNER, RESOLVE_SPAWN_METHOD, RESOLVE_SPAWN_DESC, false));

        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                RESOLVE_SPAWN_METHOD, RESOLVE_SPAWN_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/RuntimeException"));

        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, SPAWN_MGR_OWNER, "defaultSpawn", ROOM_SPAWN_DESC));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lTryStart));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));

        helper.instructions.add(lTryStart);
        helper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 1, new Object[]{SPAWN_MGR_OWNER}, 0, new Object[]{}));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SPAWN_MGR_OWNER, "getRoomInstance",
                "()L" + ROOM_INSTANCE_OWNER + ";", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        helper.instructions.add(new TypeInsnNode(Opcodes.NEW, ROOM_SPAWN_OWNER));
        helper.instructions.add(new InsnNode(Opcodes.DUP));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ROOM_INSTANCE_OWNER, "boundaries",
                "()L" + ROOM_BOUNDARIES_OWNER + ";", false));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, ROOM_BOUNDARIES_OWNER, "defaultSpawn",
                "()L" + VEC3_OWNER + ";", true));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/util/Objects", "requireNonNull",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, VEC3_OWNER));
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, VEC2_OWNER, "ZERO", "L" + VEC2_OWNER + ";"));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, ROOM_SPAWN_OWNER, "<init>",
                "(L" + VEC3_OWNER + ";L" + VEC2_OWNER + ";)V", false));
        helper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, SPAWN_MGR_OWNER, "defaultSpawn", ROOM_SPAWN_DESC));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        helper.instructions.add(lTryEnd);
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));

        helper.instructions.add(lCatch);
        helper.instructions.add(new FrameNode(
                Opcodes.F_FULL, 1, new Object[]{SPAWN_MGR_OWNER},
                1, new Object[]{"java/lang/RuntimeException"}));
        helper.instructions.add(new InsnNode(Opcodes.POP));
        helper.instructions.add(new TypeInsnNode(Opcodes.NEW, ROOM_SPAWN_OWNER));
        helper.instructions.add(new InsnNode(Opcodes.DUP));
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, VEC3_OWNER, "ZERO", "L" + VEC3_OWNER + ";"));
        helper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, VEC2_OWNER, "ZERO", "L" + VEC2_OWNER + ";"));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, ROOM_SPAWN_OWNER, "<init>",
                "(L" + VEC3_OWNER + ";L" + VEC2_OWNER + ";)V", false));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(helper);
        writeClass(outDir, SPAWN_MGR_REL, cn);
        return RC_OK;
    }
}
'''


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    search_roots: list[pathlib.Path] = []
    if asm_dir is not None:
        search_roots.append(asm_dir)
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        search_roots.append(pathlib.Path(env_dir))
    search_roots.append(pathlib.Path.home() / ".gradle" / "caches")
    search_roots.append(pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    found: dict[str, list[pathlib.Path]] = {"asm": [], "asm-tree": [], "asm-commons": []}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*-9.*.jar"):
            name = p.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-9."):
                found["asm"].append(p)
            elif name.startswith("asm-tree-9."):
                found["asm-tree"].append(p)
            elif name.startswith("asm-commons-9."):
                found["asm-commons"].append(p)
        if found["asm"] and found["asm-tree"]:
            break

    if not found["asm"] or not found["asm-tree"]:
        raise FileNotFoundError(
            "Could not locate OW2 ASM 9.x jars (asm-9.*.jar and asm-tree-9.*.jar). "
            "Pass --asm-dir or set OALGO_ASM_DIR."
        )
    result = [sorted(found["asm"])[-1], sorted(found["asm-tree"])[-1]]
    if found["asm-commons"]:
        result.append(sorted(found["asm-commons"])[-1])
    return result


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[pathlib.Path]) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    src = work_dir / "V21CompactMachinesPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        ["javac", "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with exit code {res.returncode}")
    return work_dir


def check_or_patch_lang(raw: bytes) -> tuple[int, bytes]:
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        sys.stderr.write(f"PRECOND_FAIL: invalid JSON in {LANG_ENTRY}: {exc}\n")
        return 2, raw
    if not isinstance(data, dict) or "machine.compactmachines.tiny" not in data:
        sys.stderr.write(f"PRECOND_FAIL: unexpected lang map in {LANG_ENTRY}\n")
        return 2, raw
    needs = False
    for k, v in REQUIRED_LANG_KEYS.items():
        if data.get(k) != v:
            data[k] = v
            needs = True
    if not needs:
        return 0, raw
    encoded = (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    return 1, encoded


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def process_jar(
    jar_path: pathlib.Path,
    out_path: pathlib.Path | None,
    check_only: bool,
    asm_jars: list[pathlib.Path],
) -> int:
    if not jar_path.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {jar_path}\n")
        return 2

    with tempfile.TemporaryDirectory(prefix="cm_v21_patch_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        cls_dir = compile_java_patcher(tmp_dir / "cls", asm_jars)
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing entry {rel} in {jar_path}\n")
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))
            if LANG_ENTRY not in names:
                sys.stderr.write(f"PRECOND_FAIL: missing entry {LANG_ENTRY} in {jar_path}\n")
                return 2
            lang_raw = zin.read(LANG_ENTRY)

        lang_rc, lang_new = check_or_patch_lang(lang_raw)
        if lang_rc == 2:
            return 2

        cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            ["java", "-cp", cp, "V21CompactMachinesPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2

        if check_only:
            needs = (res.returncode == 1) or (lang_rc == 1)
            return 1 if needs else 0

        if res.returncode != 0:
            sys.stderr.write(f"PRECOND_FAIL: Java patcher exited with {res.returncode}\n")
            return 2

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            patched_file = out_dir / rel
            if patched_file.is_file():
                replacements[rel] = patched_file.read_bytes()
        if lang_rc == 1:
            replacements[LANG_ENTRY] = lang_new

        target_out = out_path if out_path is not None else jar_path
        if not replacements and target_out.resolve() == jar_path.resolve():
            print(f"[noop] already patched: {target_out} sha256={sha256_file(target_out)}")
            return 0

        target_out.parent.mkdir(parents=True, exist_ok=True)
        stage_zip = tmp_dir / "repacked.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(stage_zip, "w") as zout:
            infos = sorted(zin.infolist(), key=lambda i: i.filename)
            seen: set[str] = set()
            for info in infos:
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.filename.startswith("META-INF/") and info.filename.endswith((".SF", ".DSA", ".RSA", ".EC")):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(filename=info.filename, date_time=ZIP_DT)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

        shutil.move(str(stage_zip), str(target_out))
        print(
            f"[patched] {target_out} ({target_out.stat().st_size:,} B) "
            f"entries={len(replacements)} sha256={sha256_file(target_out)}"
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch Compact Machines 7.0.89 for MC 26.4 / Vulkan.")
    parser.add_argument("jar", type=pathlib.Path, help="Input compactmachines-neoforge-7.0.89.jar")
    parser.add_argument("--output", "-o", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--check", action="store_true", help="Exit 0 if already patched, 1 if unpatched, 2 on precondition fail")
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    try:
        asm_jars = find_asm_jars(args.asm_dir)
    except FileNotFoundError as exc:
        sys.stderr.write(f"PRECOND_FAIL: {exc}\n")
        return 2

    return process_jar(args.jar, args.output, args.check, asm_jars)


if __name__ == "__main__":
    raise SystemExit(main())
