#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Compact Machines 7.0.89 (MC 26.4).

Composes cleanly on top of `patch_swarm_v21_compactmachines_26_4.py` (preserving its
Gander room-preview disable, anvil custom-name preservation, template lang keys,
AttachmentBasedDataFile ValueInput fix, and SpawnManager defaultSpawn NPE fix).

Fixes two P0 issues in `compactmachines-neoforge-7.0.89.jar`:
1. P0 Client CTD (`IllegalStateException: Can only blur once per frame`) when
   empty-hand right-clicking any bound Compact Machine (`MachineRoomScreen`):
   - `dev/compactmods/machines/client/room/MachineRoomScreen.extractRenderState`:
     removes the duplicate `this.extractBackground(extractor)` call at method entry
     (in MC 26.4, `Screen.extractRenderStateWithTooltipAndSubtitles` already calls
     `extractBackground` before `extractRenderState`, so calling it a second time
     invokes `Screen.extractBlurredBackground` -> `GuiRenderState.blurBeforeThisStratum`
     twice in the same frame).
2. P0 Gameplay exit-teleport bugs (exiting via `/compactmachines eject` or after
   history loss returned players to Overworld spawn instead of right in front of
   the Compact Machine cube they entered from):
   - `dev/compactmods/machines/command/CMEjectSubcommand`: routes both
     `/compactmachines eject` (`execExecutingPlayer`) and `/compactmachines eject <player>`
     (`lambda$execSpecificPlayer$0`) through `oalgo$ejectPlayer`, which delegates to
     `RoomHelper.teleportPlayerOutOfRoom(player)` whenever the player is inside
     `compactmachines:compact_world` (returning them right in front of the Compact
     Machine cube they entered from, falling back to respawn/Overworld only if no
     entry point exists, and eliminating the off-thread `submitAsync` `HashMap` race).
   - `dev/compactmods/machines/room/RoomHelper`:
     * `teleportPlayerIntoRoom` + `lambda$teleportPlayerIntoRoom$0`: records
       `CMDataAttachments.LAST_ROOM_ENTRYPOINT` with the pre-entry `RoomEntryPoint`
       (when outside `compact_world`) via `oalgo$recordEntryPoint`, and removes the
       buggy post-teleport overwrite that captured inside-room `compact_world` coords.
     * `lambda$teleportPlayerOutOfRoom$0`: clears stale `CURRENT_ROOM_CODE` and
       `CURRENT_ROOM_DEBUG_INFO` when exiting to a non-compact dimension via
       `oalgo$clearRoomAttachmentsIfOutside`, and routes the empty-history branch
       through `oalgo$fallbackExitOrSpawn` so a persisted `LAST_ROOM_ENTRYPOINT`
       still returns the player in front of their machine cube even if in-memory
       history was lost, falling back to `PlayerUtil.teleportPlayerToRespawnOrOverworld`
       only when no valid non-compact entry point exists.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only
(no COMPUTE_FRAMES / EXPAND_FRAMES).
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, and ZIP_STORED
preserved on all nested `META-INF/jarjar/*.jar` entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "dev/compactmods/machines/client/room/MachineRoomScreen.class",
    "dev/compactmods/machines/command/CMEjectSubcommand.class",
    "dev/compactmods/machines/room/RoomHelper.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CmScreenAndExitPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SCREEN_REL = "dev/compactmods/machines/client/room/MachineRoomScreen.class";
    static final String SCREEN_OWNER = "dev/compactmods/machines/client/room/MachineRoomScreen";
    static final String EJECT_REL = "dev/compactmods/machines/command/CMEjectSubcommand.class";
    static final String EJECT_OWNER = "dev/compactmods/machines/command/CMEjectSubcommand";
    static final String ROOM_HELPER_REL = "dev/compactmods/machines/room/RoomHelper.class";
    static final String ROOM_HELPER_OWNER = "dev/compactmods/machines/room/RoomHelper";

    static final String GUI_EXTRACTOR_OWNER = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String GUI_EXTRACTOR_DESC = "L" + GUI_EXTRACTOR_OWNER + ";";
    static final String MATRIX_STACK_DESC = "Lorg/joml/Matrix3x2fStack;";

    static final String CMD_CTX_OWNER = "com/mojang/brigadier/context/CommandContext";
    static final String CMD_SRC_OWNER = "net/minecraft/commands/CommandSourceStack";
    static final String MC_SERVER_OWNER = "net/minecraft/server/MinecraftServer";
    static final String SERVER_PLAYER_OWNER = "net/minecraft/server/level/ServerPlayer";
    static final String SERVER_LEVEL_OWNER = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL_OWNER = "net/minecraft/world/level/Level";
    static final String PLAYER_OWNER = "net/minecraft/world/entity/player/Player";
    static final String RESOURCE_KEY_OWNER = "net/minecraft/resources/ResourceKey";
    static final String ITEM_COOLDOWNS_OWNER = "net/minecraft/world/item/ItemCooldowns";
    static final String ITEM_STACK_DESC = "Lnet/minecraft/world/item/ItemStack;";
    static final String TELEPORT_TRANSITION_DESC = "Lnet/minecraft/world/level/portal/TeleportTransition;";
    static final String VEC3_DESC = "Lnet/minecraft/world/phys/Vec3;";
    static final String VEC2_DESC = "Lnet/minecraft/world/phys/Vec2;";

    static final String CM_API_OWNER = "dev/compactmods/machines/api/CompactMachines";
    static final String COMPACT_DIM_OWNER = "dev/compactmods/machines/api/dimension/CompactDimension";
    static final String HISTORY_API_OWNER = "dev/compactmods/machines/api/room/history/IPlayerHistoryApi";
    static final String HISTORY_MGR_OWNER = "dev/compactmods/machines/api/room/history/IPlayerEntryPointHistoryManager";
    static final String ROOM_INSTANCE_OWNER = "dev/compactmods/machines/api/room/RoomInstance";
    static final String ROOM_ENTRY_POINT_OWNER = "dev/compactmods/machines/api/room/history/RoomEntryPoint";
    static final String ROOM_ENTRY_POINT_DESC = "L" + ROOM_ENTRY_POINT_OWNER + ";";
    static final String ROOM_ENTRY_RESULT_DESC = "Ldev/compactmods/machines/api/room/history/RoomEntryResult;";
    static final String ROOM_EXIT_RESULT_OWNER = "dev/compactmods/machines/api/room/history/RoomExitResult";
    static final String ROOM_EXIT_RESULT_DESC = "L" + ROOM_EXIT_RESULT_OWNER + ";";
    static final String GLOBAL_POS_ROT_OWNER = "dev/compactmods/machines/api/location/GlobalPosWithRotation";
    static final String GLOBAL_POS_ROT_DESC = "L" + GLOBAL_POS_ROT_OWNER + ";";
    static final String CM_ATTACHMENTS_OWNER = "dev/compactmods/machines/api/attachment/CMDataAttachments";
    static final String TRANSITIONS_OWNER = "dev/compactmods/machines/dimension/CompactDimensionTransitions";
    static final String PLAYER_UTIL_OWNER = "dev/compactmods/machines/util/PlayerUtil";

    static final String EJECT_HELPER_NAME = "oalgo$ejectPlayer";
    static final String EJECT_HELPER_DESC = "(L" + MC_SERVER_OWNER + ";L" + SERVER_PLAYER_OWNER + ";)V";

    static final String RECORD_EP_NAME = "oalgo$recordEntryPoint";
    static final String RECORD_EP_DESC = "(L" + SERVER_PLAYER_OWNER + ";" + ROOM_ENTRY_POINT_DESC + ")V";

    static final String CLEAR_ATTACH_NAME = "oalgo$clearRoomAttachmentsIfOutside";
    static final String CLEAR_ATTACH_DESC = "(L" + SERVER_PLAYER_OWNER + ";L" + SERVER_LEVEL_OWNER + ";)V";

    static final String FALLBACK_EXIT_NAME = "oalgo$fallbackExitOrSpawn";
    static final String FALLBACK_EXIT_DESC = "(L" + MC_SERVER_OWNER + ";L" + SERVER_PLAYER_OWNER + ";)" + ROOM_EXIT_RESULT_DESC;

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21CmScreenAndExitPatcher <check|apply> <inDir> <outDir>");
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
        rc = combine(rc, patchMachineRoomScreen(inDir, outDir, apply));
        rc = combine(rc, patchCMEjectSubcommand(inDir, outDir, apply));
        rc = combine(rc, patchRoomHelper(inDir, outDir, apply));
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

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && isMeta(cur)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && isMeta(cur)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isMeta(n)) {
                list.add(n);
            }
        }
        return list;
    }

    static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == var;
    }

    static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc);
    }

    static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
                && fi.getOpcode() == opcode
                && owner.equals(fi.owner)
                && name.equals(fi.name)
                && desc.equals(fi.desc);
    }

    static boolean isType(AbstractInsnNode n, int opcode, String desc) {
        return n instanceof TypeInsnNode ti && ti.getOpcode() == opcode && desc.equals(ti.desc);
    }

    // -------------------------------------------------------------------------
    // 1. MachineRoomScreen.extractRenderState: remove duplicate extractBackground
    // -------------------------------------------------------------------------
    static int patchMachineRoomScreen(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, SCREEN_REL);
        if (cn == null) return RC_PRECOND_FAIL;
        MethodNode mn = findMethod(cn, "extractRenderState", "(" + GUI_EXTRACTOR_DESC + ")V");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: MachineRoomScreen.extractRenderState missing");
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> insns = realInsns(mn);
        int bgCalls = 0;
        for (AbstractInsnNode n : insns) {
            if (n instanceof MethodInsnNode mi && "extractBackground".equals(mi.name)) {
                bgCalls++;
            }
        }
        boolean isPatched = bgCalls == 0
                && insns.size() >= 3
                && isVar(insns.get(0), Opcodes.ALOAD, 1)
                && isMethod(insns.get(1), Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR_OWNER, "pose", "()" + MATRIX_STACK_DESC)
                && isVar(insns.get(2), Opcodes.ASTORE, 2);
        if (isPatched) {
            return RC_OK;
        }

        boolean isUnpatched = bgCalls == 1
                && insns.size() >= 6
                && isVar(insns.get(0), Opcodes.ALOAD, 0)
                && isVar(insns.get(1), Opcodes.ALOAD, 1)
                && isMethod(insns.get(2), Opcodes.INVOKEVIRTUAL, SCREEN_OWNER, "extractBackground", "(" + GUI_EXTRACTOR_DESC + ")V")
                && isVar(insns.get(3), Opcodes.ALOAD, 1)
                && isMethod(insns.get(4), Opcodes.INVOKEVIRTUAL, GUI_EXTRACTOR_OWNER, "pose", "()" + MATRIX_STACK_DESC)
                && isVar(insns.get(5), Opcodes.ASTORE, 2);
        if (!isUnpatched) {
            System.err.println("PRECOND_FAIL: MachineRoomScreen.extractRenderState unexpected shape bgCalls="
                    + bgCalls + " size=" + insns.size());
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        mn.instructions.remove(insns.get(0));
        mn.instructions.remove(insns.get(1));
        mn.instructions.remove(insns.get(2));
        writeClass(outDir, SCREEN_REL, cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 2. CMEjectSubcommand: route /compactmachines eject through RoomHelper
    // -------------------------------------------------------------------------
    static int patchCMEjectSubcommand(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, EJECT_REL);
        if (cn == null) return RC_PRECOND_FAIL;

        MethodNode execSelf = findMethod(cn, "execExecutingPlayer", "(L" + CMD_CTX_OWNER + ";)I");
        MethodNode execOther = findMethod(cn, "lambda$execSpecificPlayer$0",
                "(L" + CMD_CTX_OWNER + ";L" + SERVER_PLAYER_OWNER + ";)V");
        if (execSelf == null || execOther == null) {
            System.err.println("PRECOND_FAIL: CMEjectSubcommand target methods missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasHelper = findMethod(cn, EJECT_HELPER_NAME, EJECT_HELPER_DESC) != null;
        List<AbstractInsnNode> sInsns = realInsns(execSelf);
        List<AbstractInsnNode> oInsns = realInsns(execOther);

        boolean selfPatched = sInsns.size() == 15
                && isVar(sInsns.get(0), Opcodes.ALOAD, 0)
                && isMethod(sInsns.get(1), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(sInsns.get(2), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(sInsns.get(3), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getPlayerOrException", "()L" + SERVER_PLAYER_OWNER + ";")
                && isVar(sInsns.get(4), Opcodes.ASTORE, 1)
                && isVar(sInsns.get(5), Opcodes.ALOAD, 0)
                && isMethod(sInsns.get(6), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(sInsns.get(7), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(sInsns.get(8), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getServer", "()L" + MC_SERVER_OWNER + ";")
                && isVar(sInsns.get(9), Opcodes.ASTORE, 2)
                && isVar(sInsns.get(10), Opcodes.ALOAD, 2)
                && isVar(sInsns.get(11), Opcodes.ALOAD, 1)
                && isMethod(sInsns.get(12), Opcodes.INVOKESTATIC, EJECT_OWNER, EJECT_HELPER_NAME, EJECT_HELPER_DESC)
                && sInsns.get(13).getOpcode() == Opcodes.ICONST_0
                && sInsns.get(14).getOpcode() == Opcodes.IRETURN;

        boolean otherPatched = oInsns.size() == 7
                && isVar(oInsns.get(0), Opcodes.ALOAD, 0)
                && isMethod(oInsns.get(1), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(oInsns.get(2), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(oInsns.get(3), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getServer", "()L" + MC_SERVER_OWNER + ";")
                && isVar(oInsns.get(4), Opcodes.ALOAD, 1)
                && isMethod(oInsns.get(5), Opcodes.INVOKESTATIC, EJECT_OWNER, EJECT_HELPER_NAME, EJECT_HELPER_DESC)
                && oInsns.get(6).getOpcode() == Opcodes.RETURN;

        if (hasHelper && selfPatched && otherPatched) {
            return RC_OK;
        }

        boolean selfUnpatched = sInsns.size() == 23
                && isVar(sInsns.get(0), Opcodes.ALOAD, 0)
                && isMethod(sInsns.get(1), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(sInsns.get(2), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(sInsns.get(3), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getPlayerOrException", "()L" + SERVER_PLAYER_OWNER + ";")
                && isVar(sInsns.get(4), Opcodes.ASTORE, 1)
                && isVar(sInsns.get(5), Opcodes.ALOAD, 0)
                && isMethod(sInsns.get(6), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(sInsns.get(7), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(sInsns.get(8), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getServer", "()L" + MC_SERVER_OWNER + ";")
                && isVar(sInsns.get(9), Opcodes.ASTORE, 2)
                && isVar(sInsns.get(10), Opcodes.ALOAD, 2)
                && isVar(sInsns.get(11), Opcodes.ALOAD, 1)
                && sInsns.get(12) instanceof InvokeDynamicInsnNode
                && isMethod(sInsns.get(13), Opcodes.INVOKEVIRTUAL, MC_SERVER_OWNER, "submitAsync",
                        "(Ljava/lang/Runnable;)Ljava/util/concurrent/CompletableFuture;")
                && sInsns.get(14).getOpcode() == Opcodes.POP
                && isVar(sInsns.get(15), Opcodes.ALOAD, 0)
                && isMethod(sInsns.get(16), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(sInsns.get(17), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(sInsns.get(18), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getServer", "()L" + MC_SERVER_OWNER + ";")
                && isVar(sInsns.get(19), Opcodes.ALOAD, 1)
                && isMethod(sInsns.get(20), Opcodes.INVOKESTATIC, PLAYER_UTIL_OWNER,
                        "teleportPlayerToRespawnOrOverworld", EJECT_HELPER_DESC)
                && sInsns.get(21).getOpcode() == Opcodes.ICONST_0
                && sInsns.get(22).getOpcode() == Opcodes.IRETURN;

        boolean otherUnpatched = oInsns.size() == 11
                && isMethod(oInsns.get(0), Opcodes.INVOKESTATIC, CM_API_OWNER, "playerHistoryApi",
                        "()L" + HISTORY_API_OWNER + ";")
                && isMethod(oInsns.get(1), Opcodes.INVOKEINTERFACE, HISTORY_API_OWNER, "entryPoints",
                        "()L" + HISTORY_MGR_OWNER + ";")
                && isVar(oInsns.get(2), Opcodes.ALOAD, 1)
                && isMethod(oInsns.get(3), Opcodes.INVOKEINTERFACE, HISTORY_MGR_OWNER, "clearHistory",
                        "(L" + SERVER_PLAYER_OWNER + ";)V")
                && isVar(oInsns.get(4), Opcodes.ALOAD, 0)
                && isMethod(oInsns.get(5), Opcodes.INVOKEVIRTUAL, CMD_CTX_OWNER, "getSource", "()Ljava/lang/Object;")
                && isType(oInsns.get(6), Opcodes.CHECKCAST, CMD_SRC_OWNER)
                && isMethod(oInsns.get(7), Opcodes.INVOKEVIRTUAL, CMD_SRC_OWNER, "getServer", "()L" + MC_SERVER_OWNER + ";")
                && isVar(oInsns.get(8), Opcodes.ALOAD, 1)
                && isMethod(oInsns.get(9), Opcodes.INVOKESTATIC, PLAYER_UTIL_OWNER,
                        "teleportPlayerToRespawnOrOverworld", EJECT_HELPER_DESC)
                && oInsns.get(10).getOpcode() == Opcodes.RETURN;

        if (hasHelper || !selfUnpatched || !otherUnpatched) {
            System.err.println("PRECOND_FAIL: CMEjectSubcommand unexpected state hasHelper=" + hasHelper
                    + " selfUnpatched=" + selfUnpatched + " otherUnpatched=" + otherUnpatched);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        // Replace offsets 10..20 in execExecutingPlayer with ALOAD 2; ALOAD 1; INVOKESTATIC oalgo$ejectPlayer
        InsnList selfRepl = new InsnList();
        selfRepl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        selfRepl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        selfRepl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, EJECT_OWNER, EJECT_HELPER_NAME, EJECT_HELPER_DESC, false));
        execSelf.instructions.insertBefore(sInsns.get(10), selfRepl);
        for (int i = 10; i <= 20; i++) {
            execSelf.instructions.remove(sInsns.get(i));
        }

        // Remove clearHistory preamble (0..3) and retarget call (9) in lambda$execSpecificPlayer$0
        for (int i = 0; i <= 3; i++) {
            execOther.instructions.remove(oInsns.get(i));
        }
        execOther.instructions.set(
                oInsns.get(9),
                new MethodInsnNode(Opcodes.INVOKESTATIC, EJECT_OWNER, EJECT_HELPER_NAME, EJECT_HELPER_DESC, false));

        // Add private static void oalgo$ejectPlayer(MinecraftServer, ServerPlayer)
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                EJECT_HELPER_NAME, EJECT_HELPER_DESC, null, null);
        LabelNode lNotCompact = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "level", "()L" + SERVER_LEVEL_OWNER + ";", false));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, COMPACT_DIM_OWNER, "isLevelCompact", "(L" + LEVEL_OWNER + ";)Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNotCompact));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, "teleportPlayerOutOfRoom",
                "(L" + SERVER_PLAYER_OWNER + ";)Ljava/util/concurrent/CompletableFuture;", false));
        helper.instructions.add(new InsnNode(Opcodes.POP));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));

        helper.instructions.add(lNotCompact);
        helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, CM_API_OWNER, "playerHistoryApi", "()L" + HISTORY_API_OWNER + ";", false));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, HISTORY_API_OWNER, "entryPoints", "()L" + HISTORY_MGR_OWNER + ";", true));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, HISTORY_MGR_OWNER, "clearHistory", "(L" + SERVER_PLAYER_OWNER + ";)V", true));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, PLAYER_UTIL_OWNER, "teleportPlayerToRespawnOrOverworld", EJECT_HELPER_DESC, false));
        helper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        writeClass(outDir, EJECT_REL, cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 3. RoomHelper: fix LAST_ROOM_ENTRYPOINT timing + exit cleanup & fallback
    // -------------------------------------------------------------------------
    static int patchRoomHelper(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, ROOM_HELPER_REL);
        if (cn == null) return RC_PRECOND_FAIL;

        MethodNode intoRoom = findMethod(cn, "teleportPlayerIntoRoom",
                "(L" + MC_SERVER_OWNER + ";L" + SERVER_PLAYER_OWNER + ";L" + ROOM_INSTANCE_OWNER + ";"
                        + ROOM_ENTRY_POINT_DESC + ")Ljava/util/concurrent/CompletableFuture;");
        MethodNode intoLambda = findMethod(cn, "lambda$teleportPlayerIntoRoom$0",
                "(L" + ROOM_INSTANCE_OWNER + ";L" + SERVER_PLAYER_OWNER + ";L" + SERVER_LEVEL_OWNER + ";"
                        + ROOM_ENTRY_RESULT_DESC + ")" + ROOM_ENTRY_RESULT_DESC);
        MethodNode outLambda = findMethod(cn, "lambda$teleportPlayerOutOfRoom$0",
                "(L" + HISTORY_MGR_OWNER + ";L" + SERVER_PLAYER_OWNER + ";L" + MC_SERVER_OWNER + ";)"
                        + ROOM_EXIT_RESULT_DESC);
        if (intoRoom == null || intoLambda == null || outLambda == null) {
            System.err.println("PRECOND_FAIL: RoomHelper target methods missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasRecordHelper = findMethod(cn, RECORD_EP_NAME, RECORD_EP_DESC) != null;
        boolean hasClearHelper = findMethod(cn, CLEAR_ATTACH_NAME, CLEAR_ATTACH_DESC) != null;
        boolean hasFallbackHelper = findMethod(cn, FALLBACK_EXIT_NAME, FALLBACK_EXIT_DESC) != null;

        // 3a) Inspect teleportPlayerIntoRoom around addCooldown
        MethodInsnNode addCooldownInsn = null;
        int addCooldownCount = 0;
        int recordCallCount = 0;
        for (AbstractInsnNode n = intoRoom.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, ITEM_COOLDOWNS_OWNER, "addCooldown", "(" + ITEM_STACK_DESC + "I)V")) {
                addCooldownCount++;
                addCooldownInsn = (MethodInsnNode) n;
            }
            if (isMethod(n, Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, RECORD_EP_NAME, RECORD_EP_DESC)) {
                recordCallCount++;
            }
        }
        if (addCooldownCount != 1 || addCooldownInsn == null) {
            System.err.println("PRECOND_FAIL: RoomHelper.teleportPlayerIntoRoom addCooldown count=" + addCooldownCount);
            return RC_PRECOND_FAIL;
        }
        boolean intoRoomPatched = recordCallCount == 1
                && isVar(nextReal(addCooldownInsn), Opcodes.ALOAD, 1)
                && isVar(nextReal(nextReal(addCooldownInsn)), Opcodes.ALOAD, 3)
                && isMethod(nextReal(nextReal(nextReal(addCooldownInsn))), Opcodes.INVOKESTATIC,
                        ROOM_HELPER_OWNER, RECORD_EP_NAME, RECORD_EP_DESC);
        boolean intoRoomUnpatched = recordCallCount == 0;

        // 3b) Inspect lambda$teleportPlayerIntoRoom$0 for post-teleport LAST_ROOM_ENTRYPOINT overwrite
        List<AbstractInsnNode[]> badEpSeqs = new ArrayList<>();
        int lastEpRefsInLambda = 0;
        int curRoomCodeRefs = 0;
        int debugInfoRefs = 0;
        for (AbstractInsnNode n = intoLambda.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isField(n, Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "CURRENT_ROOM_CODE", "Ljava/util/function/Supplier;")) {
                curRoomCodeRefs++;
            }
            if (isField(n, Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "CURRENT_ROOM_DEBUG_INFO", "Ljava/util/function/Supplier;")) {
                debugInfoRefs++;
            }
            if (isField(n, Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "LAST_ROOM_ENTRYPOINT", "Ljava/util/function/Supplier;")) {
                lastEpRefsInLambda++;
                AbstractInsnNode p1 = prevReal(n);
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (isVar(p1, Opcodes.ALOAD, 1)
                        && isVar(n1, Opcodes.ALOAD, 1)
                        && isMethod(n2, Opcodes.INVOKESTATIC, ROOM_ENTRY_POINT_OWNER, "playerEnteringMachine",
                                "(L" + PLAYER_OWNER + ";)" + ROOM_ENTRY_POINT_DESC)
                        && isMethod(n3, Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "setData",
                                "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;")
                        && n4 != null && n4.getOpcode() == Opcodes.POP) {
                    badEpSeqs.add(new AbstractInsnNode[]{p1, n, n1, n2, n3, n4});
                } else {
                    System.err.println("PRECOND_FAIL: unexpected LAST_ROOM_ENTRYPOINT sequence in lambda$teleportPlayerIntoRoom$0");
                    return RC_PRECOND_FAIL;
                }
            }
        }
        if (curRoomCodeRefs != 1 || debugInfoRefs != 1) {
            System.err.println("PRECOND_FAIL: lambda$teleportPlayerIntoRoom$0 unexpected attachment refs");
            return RC_PRECOND_FAIL;
        }
        boolean intoLambdaPatched = lastEpRefsInLambda == 0 && badEpSeqs.isEmpty();
        boolean intoLambdaUnpatched = lastEpRefsInLambda == 1 && badEpSeqs.size() == 1;

        // 3c) Inspect lambda$teleportPlayerOutOfRoom$0
        List<AbstractInsnNode> outInsns = realInsns(outLambda);
        int toCallIdx = -1;
        int toCallCount = 0;
        int clearCallCount = 0;
        int fallbackCallCount = 0;
        for (int i = 0; i < outInsns.size(); i++) {
            AbstractInsnNode n = outInsns.get(i);
            if (isMethod(n, Opcodes.INVOKESTATIC, TRANSITIONS_OWNER, "to",
                    "(L" + SERVER_LEVEL_OWNER + ";" + VEC3_DESC + VEC2_DESC + ")" + TELEPORT_TRANSITION_DESC)) {
                toCallCount++;
                toCallIdx = i;
            }
            if (isMethod(n, Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, CLEAR_ATTACH_NAME, CLEAR_ATTACH_DESC)) {
                clearCallCount++;
            }
            if (isMethod(n, Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, FALLBACK_EXIT_NAME, FALLBACK_EXIT_DESC)) {
                fallbackCallCount++;
            }
        }
        if (toCallCount != 1 || toCallIdx < 6 || toCallIdx + 1 >= outInsns.size()) {
            System.err.println("PRECOND_FAIL: lambda$teleportPlayerOutOfRoom$0 unexpected transition call count=" + toCallCount);
            return RC_PRECOND_FAIL;
        }
        // Verify the 6 instructions leading into CompactDimensionTransitions.to:
        // [toCallIdx-6]: ALOAD 1 (player)
        // [toCallIdx-5]: ALOAD 5 (targetLevel)
        // [toCallIdx-4]: ALOAD 4 (entryLocation)
        // [toCallIdx-3]: INVOKEVIRTUAL position
        // [toCallIdx-2]: ALOAD 4 (entryLocation)
        // [toCallIdx-1]: INVOKEVIRTUAL rotation
        // [toCallIdx]:   INVOKESTATIC CompactDimensionTransitions.to
        // [toCallIdx+1]: INVOKEVIRTUAL ServerPlayer.teleport
        boolean teleportPrefixOk = isVar(outInsns.get(toCallIdx - 6), Opcodes.ALOAD, 1)
                && isVar(outInsns.get(toCallIdx - 5), Opcodes.ALOAD, 5)
                && isVar(outInsns.get(toCallIdx - 4), Opcodes.ALOAD, 4)
                && isMethod(outInsns.get(toCallIdx - 3), Opcodes.INVOKEVIRTUAL, GLOBAL_POS_ROT_OWNER, "position", "()" + VEC3_DESC)
                && isVar(outInsns.get(toCallIdx - 2), Opcodes.ALOAD, 4)
                && isMethod(outInsns.get(toCallIdx - 1), Opcodes.INVOKEVIRTUAL, GLOBAL_POS_ROT_OWNER, "rotation", "()" + VEC2_DESC)
                && isMethod(outInsns.get(toCallIdx + 1), Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "teleport",
                        "(" + TELEPORT_TRANSITION_DESC + ")L" + SERVER_PLAYER_OWNER + ";");
        if (!teleportPrefixOk) {
            System.err.println("PRECOND_FAIL: lambda$teleportPlayerOutOfRoom$0 unexpected teleport sequence");
            return RC_PRECOND_FAIL;
        }

        int sz = outInsns.size();
        boolean outClearPatched = clearCallCount == 1
                && toCallIdx >= 9
                && isVar(outInsns.get(toCallIdx - 9), Opcodes.ALOAD, 1)
                && isVar(outInsns.get(toCallIdx - 8), Opcodes.ALOAD, 5)
                && isMethod(outInsns.get(toCallIdx - 7), Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, CLEAR_ATTACH_NAME, CLEAR_ATTACH_DESC);
        boolean outClearUnpatched = clearCallCount == 0;

        boolean outTailPatched = fallbackCallCount == 1
                && sz >= 4
                && isVar(outInsns.get(sz - 4), Opcodes.ALOAD, 2)
                && isVar(outInsns.get(sz - 3), Opcodes.ALOAD, 1)
                && isMethod(outInsns.get(sz - 2), Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, FALLBACK_EXIT_NAME, FALLBACK_EXIT_DESC)
                && outInsns.get(sz - 1).getOpcode() == Opcodes.ARETURN;

        boolean outTailUnpatched = fallbackCallCount == 0
                && sz >= 9
                && isVar(outInsns.get(sz - 9), Opcodes.ALOAD, 1)
                && isField(outInsns.get(sz - 8), Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "LAST_ROOM_ENTRYPOINT", "Ljava/util/function/Supplier;")
                && isMethod(outInsns.get(sz - 7), Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "removeData", "(Ljava/util/function/Supplier;)Ljava/lang/Object;")
                && outInsns.get(sz - 6).getOpcode() == Opcodes.POP
                && isVar(outInsns.get(sz - 5), Opcodes.ALOAD, 2)
                && isVar(outInsns.get(sz - 4), Opcodes.ALOAD, 1)
                && isMethod(outInsns.get(sz - 3), Opcodes.INVOKESTATIC, PLAYER_UTIL_OWNER, "teleportPlayerToRespawnOrOverworld", EJECT_HELPER_DESC)
                && isField(outInsns.get(sz - 2), Opcodes.GETSTATIC, ROOM_EXIT_RESULT_OWNER, "SUCCESS_WENT_TO_SPAWN", ROOM_EXIT_RESULT_DESC)
                && outInsns.get(sz - 1).getOpcode() == Opcodes.ARETURN;

        boolean allPatched = hasRecordHelper && hasClearHelper && hasFallbackHelper
                && intoRoomPatched && intoLambdaPatched && outClearPatched && outTailPatched;
        if (allPatched) {
            return RC_OK;
        }

        boolean allUnpatched = !hasRecordHelper && !hasClearHelper && !hasFallbackHelper
                && intoRoomUnpatched && intoLambdaUnpatched && outClearUnpatched && outTailUnpatched;
        if (!allUnpatched) {
            System.err.println("PRECOND_FAIL: RoomHelper inconsistent state"
                    + " helpers=(" + hasRecordHelper + "," + hasClearHelper + "," + hasFallbackHelper + ")"
                    + " unpatched=(" + intoRoomUnpatched + "," + intoLambdaUnpatched + "," + outClearUnpatched + "," + outTailUnpatched + ")"
                    + " patched=(" + intoRoomPatched + "," + intoLambdaPatched + "," + outClearPatched + "," + outTailPatched + ")");
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        // Apply 3a: insert oalgo$recordEntryPoint(player, entryPoint) after addCooldown
        InsnList recCall = new InsnList();
        recCall.add(new VarInsnNode(Opcodes.ALOAD, 1));
        recCall.add(new VarInsnNode(Opcodes.ALOAD, 3));
        recCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, RECORD_EP_NAME, RECORD_EP_DESC, false));
        intoRoom.instructions.insert(addCooldownInsn, recCall);

        // Apply 3b: remove post-teleport LAST_ROOM_ENTRYPOINT overwrite from lambda$teleportPlayerIntoRoom$0
        for (AbstractInsnNode old : badEpSeqs.get(0)) {
            intoLambda.instructions.remove(old);
        }

        // Apply 3c-1: insert oalgo$clearRoomAttachmentsIfOutside(player, targetLevel) before teleport
        InsnList clrCall = new InsnList();
        clrCall.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clrCall.add(new VarInsnNode(Opcodes.ALOAD, 5));
        clrCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, CLEAR_ATTACH_NAME, CLEAR_ATTACH_DESC, false));
        outLambda.instructions.insertBefore(outInsns.get(toCallIdx - 6), clrCall);

        // Apply 3c-2: replace null-entry tail (sz-9 .. end) with oalgo$fallbackExitOrSpawn(server, player)
        // Also strip orphaned LineNumberNodes after the new ARETURN so no LineNumberTable pc == code_length.
        AbstractInsnNode tailStart = outInsns.get(sz - 9);
        InsnList fbCall = new InsnList();
        fbCall.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fbCall.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ROOM_HELPER_OWNER, FALLBACK_EXIT_NAME, FALLBACK_EXIT_DESC, false));
        fbCall.add(new InsnNode(Opcodes.ARETURN));
        outLambda.instructions.insertBefore(tailStart, fbCall);
        for (AbstractInsnNode cur = tailStart; cur != null; ) {
            AbstractInsnNode next = cur.getNext();
            if (!(cur instanceof LabelNode)) {
                outLambda.instructions.remove(cur);
            }
            cur = next;
        }

        // Add helper 1: oalgo$recordEntryPoint(ServerPlayer, RoomEntryPoint)V
        MethodNode recHelper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                RECORD_EP_NAME, RECORD_EP_DESC, null, null);
        LabelNode lRecEnd = new LabelNode();
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        recHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRecEnd));
        recHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, ROOM_ENTRY_POINT_OWNER, "INVALID", ROOM_ENTRY_POINT_DESC));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        recHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        recHelper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRecEnd));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        recHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ROOM_ENTRY_POINT_OWNER, "entryLocation", "()" + GLOBAL_POS_ROT_DESC, false));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        recHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRecEnd));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        recHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, GLOBAL_POS_ROT_OWNER, "dimension", "()L" + RESOURCE_KEY_OWNER + ";", false));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        recHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRecEnd));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        recHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, COMPACT_DIM_OWNER, "isLevelCompact", "(L" + RESOURCE_KEY_OWNER + ";)Z", false));
        recHelper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRecEnd));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        recHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "LAST_ROOM_ENTRYPOINT", "Ljava/util/function/Supplier;"));
        recHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        recHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "setData",
                "(Ljava/util/function/Supplier;Ljava/lang/Object;)Ljava/lang/Object;", false));
        recHelper.instructions.add(new InsnNode(Opcodes.POP));
        recHelper.instructions.add(lRecEnd);
        recHelper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        recHelper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(recHelper);

        // Add helper 2: oalgo$clearRoomAttachmentsIfOutside(ServerPlayer, ServerLevel)V
        MethodNode clrHelper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                CLEAR_ATTACH_NAME, CLEAR_ATTACH_DESC, null, null);
        LabelNode lClrEnd = new LabelNode();
        clrHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        clrHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, COMPACT_DIM_OWNER, "isLevelCompact", "(L" + LEVEL_OWNER + ";)Z", false));
        clrHelper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lClrEnd));
        clrHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clrHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "CURRENT_ROOM_CODE", "Ljava/util/function/Supplier;"));
        clrHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "removeData",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        clrHelper.instructions.add(new InsnNode(Opcodes.POP));
        clrHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clrHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "CURRENT_ROOM_DEBUG_INFO", "Ljava/util/function/Supplier;"));
        clrHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "removeData",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        clrHelper.instructions.add(new InsnNode(Opcodes.POP));
        clrHelper.instructions.add(lClrEnd);
        clrHelper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        clrHelper.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clrHelper);

        // Add helper 3: oalgo$fallbackExitOrSpawn(MinecraftServer, ServerPlayer)RoomExitResult
        MethodNode fbHelper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                FALLBACK_EXIT_NAME, FALLBACK_EXIT_DESC, null, null);
        LabelNode lSpawn = new LabelNode();
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "LAST_ROOM_ENTRYPOINT", "Ljava/util/function/Supplier;"));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "getExistingData",
                "(Ljava/util/function/Supplier;)Ljava/util/Optional;", false));
        fbHelper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        fbHelper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ROOM_ENTRY_POINT_OWNER));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "LAST_ROOM_ENTRYPOINT", "Ljava/util/function/Supplier;"));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "removeData",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        fbHelper.instructions.add(new InsnNode(Opcodes.POP));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "CURRENT_ROOM_CODE", "Ljava/util/function/Supplier;"));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "removeData",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        fbHelper.instructions.add(new InsnNode(Opcodes.POP));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, CM_ATTACHMENTS_OWNER, "CURRENT_ROOM_DEBUG_INFO", "Ljava/util/function/Supplier;"));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "removeData",
                "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        fbHelper.instructions.add(new InsnNode(Opcodes.POP));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fbHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSpawn));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, ROOM_ENTRY_POINT_OWNER, "INVALID", ROOM_ENTRY_POINT_DESC));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        fbHelper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSpawn));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ROOM_ENTRY_POINT_OWNER, "entryLocation", "()" + GLOBAL_POS_ROT_DESC, false));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fbHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSpawn));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, GLOBAL_POS_ROT_OWNER, "dimension", "()L" + RESOURCE_KEY_OWNER + ";", false));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fbHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSpawn));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, COMPACT_DIM_OWNER, "isLevelCompact", "(L" + RESOURCE_KEY_OWNER + ";)Z", false));
        fbHelper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSpawn));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, MC_SERVER_OWNER, "getLevel",
                "(L" + RESOURCE_KEY_OWNER + ";)L" + SERVER_LEVEL_OWNER + ";", false));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fbHelper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSpawn));

        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, GLOBAL_POS_ROT_OWNER, "position", "()" + VEC3_DESC, false));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, GLOBAL_POS_ROT_OWNER, "rotation", "()" + VEC2_DESC, false));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, TRANSITIONS_OWNER, "to",
                "(L" + SERVER_LEVEL_OWNER + ";" + VEC3_DESC + VEC2_DESC + ")" + TELEPORT_TRANSITION_DESC, false));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, SERVER_PLAYER_OWNER, "teleport",
                "(" + TELEPORT_TRANSITION_DESC + ")L" + SERVER_PLAYER_OWNER + ";", false));
        fbHelper.instructions.add(new InsnNode(Opcodes.POP));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, ROOM_EXIT_RESULT_OWNER, "SUCCESS_WENT_TO_LAST_ENTRYPOINT", ROOM_EXIT_RESULT_DESC));
        fbHelper.instructions.add(new InsnNode(Opcodes.ARETURN));

        fbHelper.instructions.add(lSpawn);
        fbHelper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fbHelper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fbHelper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, PLAYER_UTIL_OWNER, "teleportPlayerToRespawnOrOverworld", EJECT_HELPER_DESC, false));
        fbHelper.instructions.add(new FieldInsnNode(
                Opcodes.GETSTATIC, ROOM_EXIT_RESULT_OWNER, "SUCCESS_WENT_TO_SPAWN", ROOM_EXIT_RESULT_DESC));
        fbHelper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fbHelper);

        writeClass(outDir, ROOM_HELPER_REL, cn);
        return RC_OK;
    }
}
'''


def find_jdk_tool(tool_name: str) -> str:
    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool_name)
    if found:
        return found
    raise FileNotFoundError(
        f"Could not locate {tool_name}. Set JAVA_HOME or ensure {tool_name} is on PATH."
    )


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    search_roots: list[pathlib.Path] = []
    if asm_dir is not None:
        search_roots.append(asm_dir)
    for env_key in ("OALGO_ASM_DIR", "ASM_JAR_DIR"):
        env_dir = os.environ.get(env_key)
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


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[pathlib.Path], javac_bin: str) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    src = work_dir / "V21CmScreenAndExitPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [javac_bin, "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with exit code {res.returncode}")
    return work_dir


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

    javac_bin = find_jdk_tool("javac")
    java_bin = find_jdk_tool("java")

    with tempfile.TemporaryDirectory(prefix="cm_screen_exit_v21_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        cls_dir = compile_java_patcher(tmp_dir / "cls", asm_jars, javac_bin)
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

        cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            [java_bin, "-cp", cp, "V21CmScreenAndExitPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2

        if check_only:
            return 1 if res.returncode == 1 else 0

        if res.returncode != 0:
            sys.stderr.write(f"PRECOND_FAIL: Java patcher exited with {res.returncode}\n")
            return 2

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            patched_file = out_dir / rel
            if patched_file.is_file():
                replacements[rel] = patched_file.read_bytes()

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
    parser = argparse.ArgumentParser(
        description="Patch Compact Machines 7.0.89 MachineRoomScreen double-blur CTD and exit-teleport bugs."
    )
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
