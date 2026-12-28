#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice 9 network/sync/perf (MC 26.4).

Fixes 7 verified server-thread CPU, allocation, thread-safety, and unloaded-chunk
force-load bugs across 4 JARs (v1.0.42 baseline):

1. VoiceChat-Suite-26.4.jar
   - de/maxhenkel/voicechat/voice/server/Server.lambda$sendKeepAlives$0:
     Off-thread PlayerList.getPlayer + ServerVoiceEvents.initializePlayerConnection
     (fires compatibility events, PluginManager.getVoiceHost, and sends SecretPacket
     directly from VoiceChatPacketProcessingThread — confirmed live in latest.log).
     Marshals the player lookup and initializePlayerConnection onto server.execute(...)
     while re-checking player != null && player.connection != null &&
     player.connection.isAcceptingMessages().

2. journeymap-neoforge-26.4-6.0.12.jar
   - journeymap/common/events/ServerEventHandler.sendPlayerTrackingData:
     * Returns immediately if !viewer.connection.isAcceptingMessages().
     * Short-circuits self (other == viewer) at the top of the player loop before
       dimension/sneak/invisibility/isOp/hideSpectators/seeUnderground/isSelfHidden checks.
     * Replaces O(N) viewer.level().players().contains(other) inside the O(N^2) radar
       loop (O(N^3) total) with O(1) viewer.level() == other.level() && !other.isRemoved().

3. Curios-Suite-26.4.jar
   - top/theillusivec4/curios/common/CuriosCommonEvents.<clinit> & enderManAnger:
     * Upgrades enderManMaskCache from plain HashMap to ConcurrentHashMap.
     * Eliminates duplicate containsKey(uuid) + get(uuid) hash lookups per EndermanAngerEvent.

4. QoL-Bundle-26.4.jar
   - net/xalcon/torchmaster/events/TorchmasterEventHandler.onServerLevelTickEnd:
     Previously called Torchmaster.getRegistryForLevel(level).ifPresent(lambda) for ALL
     42 dimensions every tick (840/s), allocating Identifier + String + new SavedDataType
     + Optional + Consumer lambda AND calling computeIfAbsent (materializing empty
     FilteredLightManager SavedData in every empty dimension). Replaces with cached
     SavedDataType per ResourceKey<Level> + SavedDataStorage.get(type) (no creation,
     no allocs, skips dimensions without Torchmaster lights).
   - de/maxhenkel/easyvillagers/blocks/tileentity/SyncableTileentity.sync:
     Eliminates ServerLevel.getChunkAt(pos) force-load and Consumer lambda allocation by
     guarding with ServerLevel.isLoaded(pos), passing ChunkPos.containing(pos) to
     ChunkMap.getPlayers(cp, false), and calling syncContents in an indexed loop.
   - com/serilum/collective_common_neoforge/implementations/networking/api/Dispatcher.sendToClientsLoadingPos:
     Eliminates ServerLevel.getChunk(cx, cz) force-load by querying
     ((ServerChunkCache) level.getChunkSource()).chunkMap.getPlayers(chunkPos, false) directly.
   - com/serilum/collective_common_neoforge/networking/packets/EntityDataSyncPacket.syncToTrackers:
     Eliminates level.getChunkAt(blockPos) force-load by delegating to
     Dispatcher.sendToClientsLoadingPos(pkt, serverLevel, entity.chunkPosition()).
   - ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.tick:
     Prevents BlockMillionFurnaceTile generator loop from calling
     level.getChunkAt(pos).setLoaded(true) on unloaded linked furnace chunks every tick
     by guarding with level.isLoaded(pos) and skipping unloaded targets.

Usage:
  python -B port/tools/patch_srvhh_09_network_sync_26_4.py --check <mods_dir_or_jar>
  python -B port/tools/patch_srvhh_09_network_sync_26_4.py --apply <mods_dir_or_jar>
  python -B port/tools/patch_srvhh_09_network_sync_26_4.py --check <mods_dir> --asm-dir <dir>
Exit codes: 0 ok/patched, 1 pending (--check), 2 error.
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
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

VOICECHAT_JAR = "VoiceChat-Suite-26.4.jar"
JOURNEYMAP_JAR = "journeymap-neoforge-26.4-6.0.12.jar"
CURIOS_JAR = "Curios-Suite-26.4.jar"
QOL_JAR = "QoL-Bundle-26.4.jar"

ALL_JARS = (VOICECHAT_JAR, JOURNEYMAP_JAR, CURIOS_JAR, QOL_JAR)

TARGETS: dict[str, tuple[str, ...]] = {
    VOICECHAT_JAR: (
        "de/maxhenkel/voicechat/voice/server/Server.class",
    ),
    JOURNEYMAP_JAR: (
        "journeymap/common/events/ServerEventHandler.class",
    ),
    CURIOS_JAR: (
        "top/theillusivec4/curios/common/CuriosCommonEvents.class",
    ),
    QOL_JAR: (
        "net/xalcon/torchmaster/events/TorchmasterEventHandler.class",
        "de/maxhenkel/easyvillagers/blocks/tileentity/SyncableTileentity.class",
        "com/serilum/collective_common_neoforge/implementations/networking/api/Dispatcher.class",
        "com/serilum/collective_common_neoforge/networking/packets/EntityDataSyncPacket.class",
        "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class",
    ),
}

JAVA_HELPER = r"""
import java.io.*;
import java.lang.invoke.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSrvhh09NetworkSync {
    static final String MARKER_VC = "oalgo$scheduleReconnect";
    static final String MARKER_JM = "oalgo$inSameLevel";
    static final String MARKER_CURIOS = "oalgo$getMaskEntry";
    static final String MARKER_TM = "oalgo$tickLevel";
    static final String MARKER_EV = "oalgo$SRVH09_EV";
    static final String MARKER_COL_DISP = "oalgo$SRVH09_COL_DISP";
    static final String MARKER_COL_PKT = "oalgo$sendToTrackers";
    static final String MARKER_IF = "oalgo$SRVH09_IF";

    static final Handle LMF_HANDLE = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
        false
    );

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static void addMarkerField(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                name, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // =========================================================================
    // 1. VoiceChat: Server.lambda$sendKeepAlives$0 off-thread reconnect fix
    // =========================================================================
    static int patchVoiceChatServer(ClassNode cn) {
        if (hasMethod(cn, MARKER_VC)) return 0;
        MethodNode mn = findMethod(
            cn,
            "lambda$sendKeepAlives$0",
            "(JLde/maxhenkel/voicechat/voice/server/ClientConnection;)Z"
        );
        if (mn == null) throw new IllegalStateException("Missing Server.lambda$sendKeepAlives$0");

        AbstractInsnNode startInsn = null;
        AbstractInsnNode endInsn = null; // exclusive: first insn after the reconnect if/else
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (startInsn == null
                && insn.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) insn).var == 0) {
                AbstractInsnNode n1 = nextReal(insn.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && "server".equals(fi.name)
                    && "Lnet/minecraft/server/MinecraftServer;".equals(fi.desc)
                    && n2 instanceof MethodInsnNode mi && "getPlayerList".equals(mi.name)) {
                    startInsn = insn;
                }
            }
            if (startInsn != null && endInsn == null
                && insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && "de/maxhenkel/voicechat/intercompatibility/CommonCompatibilityManager".equals(fi.owner)
                && "INSTANCE".equals(fi.name)) {
                endInsn = insn;
                break;
            }
        }
        if (startInsn == null || endInsn == null) {
            throw new IllegalStateException("Could not match reconnect block in VoiceChat Server.lambda$sendKeepAlives$0");
        }

        // Remove everything between startInsn (inclusive) and endInsn (exclusive), keeping labels!
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        for (AbstractInsnNode cur = startInsn; cur != endInsn; cur = cur.getNext()) {
            if (!(cur instanceof LabelNode)) {
                toRemove.add(cur);
            }
        }
        // Remove any FrameNodes inside the removed range (we replaced the whole if/else with straight-line code).
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "server", "Lnet/minecraft/server/MinecraftServer;"));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "de/maxhenkel/voicechat/voice/server/ClientConnection",
            "getPlayerUUID", "()Ljava/util/UUID;", false));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            cn.name, MARKER_VC,
            "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)V", false));
        mn.instructions.insertBefore(startInsn, call);
        for (AbstractInsnNode r : toRemove) {
            mn.instructions.remove(r);
        }

        // Add private static void oalgo$scheduleReconnect(MinecraftServer, UUID)
        MethodNode sched = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_VC,
            "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)V",
            null, null
        );
        sched.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sched.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sched.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sched.instructions.add(new InvokeDynamicInsnNode(
            "run",
            "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)Ljava/lang/Runnable;",
            LMF_HANDLE,
            Type.getType("()V"),
            new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$doReconnect",
                "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)V", false),
            Type.getType("()V")
        ));
        sched.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/server/MinecraftServer",
            "execute", "(Ljava/lang/Runnable;)V", false
        ));
        sched.instructions.add(new InsnNode(Opcodes.RETURN));
        sched.maxStack = 4;
        sched.maxLocals = 2;
        cn.methods.add(sched);

        // Add private static void oalgo$doReconnect(MinecraftServer, UUID)
        MethodNode doRec = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$doReconnect",
            "(Lnet/minecraft/server/MinecraftServer;Ljava/util/UUID;)V",
            null, null
        );
        LabelNode lMissing = new LabelNode();
        LabelNode lEnd = new LabelNode();
        InsnList il = doRec.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer",
            "getPlayerList", "()Lnet/minecraft/server/players/PlayerList;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/players/PlayerList",
            "getPlayer", "(Ljava/util/UUID;)Lnet/minecraft/server/level/ServerPlayer;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMissing));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
            "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMissing));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
            "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl",
            "isAcceptingMessages", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lMissing));
        // LOGGER.info("Reconnecting player {}", player.getName().getString())
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/maxhenkel/voicechat/Voicechat",
            "LOGGER", "Lde/maxhenkel/voicechat/logging/VoicechatLogger;"));
        il.add(new LdcInsnNode("Reconnecting player {}"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "getName", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component",
            "getString", "()Ljava/lang/String;", true));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "de/maxhenkel/voicechat/logging/VoicechatLogger",
            "info", "(Ljava/lang/String;[Ljava/lang/Object;)V", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/maxhenkel/voicechat/Voicechat",
            "SERVER", "Lde/maxhenkel/voicechat/voice/server/ServerVoiceEvents;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/voicechat/voice/server/ServerVoiceEvents",
            "initializePlayerConnection", "(Lnet/minecraft/server/level/ServerPlayer;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        il.add(lMissing);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"net/minecraft/server/MinecraftServer", "java/util/UUID", "net/minecraft/server/level/ServerPlayer"},
            0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/maxhenkel/voicechat/Voicechat",
            "LOGGER", "Lde/maxhenkel/voicechat/logging/VoicechatLogger;"));
        il.add(new LdcInsnNode("Reconnecting player {} failed (Could not find player)"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "de/maxhenkel/voicechat/logging/VoicechatLogger",
            "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", true));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"net/minecraft/server/MinecraftServer", "java/util/UUID", "net/minecraft/server/level/ServerPlayer"},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        doRec.maxStack = 6;
        doRec.maxLocals = 3;
        cn.methods.add(doRec);
        return 1;
    }

    // =========================================================================
    // 2. JourneyMap: ServerEventHandler.sendPlayerTrackingData O(N^3)->O(N^2) + self/conn guard
    // =========================================================================
    static int patchJourneyMapServerEventHandler(ClassNode cn) {
        if (hasMethod(cn, MARKER_JM)) return 0;
        MethodNode mn = findMethod(
            cn,
            "sendPlayerTrackingData",
            "(Lnet/minecraft/server/level/ServerPlayer;Z)V"
        );
        if (mn == null) throw new IllegalStateException("Missing ServerEventHandler.sendPlayerTrackingData");

        // (a) Early return if viewer connection is null or not accepting messages
        LabelNode lStart = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
            "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lStart));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
            "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl",
            "isAcceptingMessages", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lStart));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lStart);
        // Copy exact entry frame state using F_NEW (matching EXPAND_FRAMES)
        guard.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{cn.name, "net/minecraft/server/level/ServerPlayer", Opcodes.INTEGER},
            0, new Object[]{}));
        mn.instructions.insert(guard);

        // (b) Find loop header label right before `aload 6; hasNext()` and `astore 7`
        LabelNode loopHeader = null;
        VarInsnNode storeOther = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LabelNode ln) {
                AbstractInsnNode n1 = nextReal(ln.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 6
                    && n2 instanceof MethodInsnNode mi && "java/util/Iterator".equals(mi.owner)
                    && "hasNext".equals(mi.name)) {
                    loopHeader = ln;
                }
            }
            if (loopHeader != null && storeOther == null
                && insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 7) {
                storeOther = vi;
                break;
            }
        }
        if (loopHeader == null || storeOther == null) {
            throw new IllegalStateException("Could not find player loop in sendPlayerTrackingData");
        }
        // Short-circuit if (other == viewer) continue; right after `astore 7`
        InsnList skipSelf = new InsnList();
        skipSelf.add(new VarInsnNode(Opcodes.ALOAD, 7));
        skipSelf.add(new VarInsnNode(Opcodes.ALOAD, 1));
        skipSelf.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, loopHeader));
        mn.instructions.insert(storeOther, skipSelf);

        // (c) Replace viewer.level().players().contains(other) with O(1) oalgo$inSameLevel(viewer, other)
        boolean replacedContains = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 1) {
                AbstractInsnNode m1 = nextReal(v0.getNext());
                AbstractInsnNode m2 = m1 != null ? nextReal(m1.getNext()) : null;
                AbstractInsnNode v3 = m2 != null ? nextReal(m2.getNext()) : null;
                AbstractInsnNode m4 = v3 != null ? nextReal(v3.getNext()) : null;
                if (m1 instanceof MethodInsnNode mi1 && "net/minecraft/server/level/ServerPlayer".equals(mi1.owner) && "level".equals(mi1.name)
                    && m2 instanceof MethodInsnNode mi2 && "net/minecraft/server/level/ServerLevel".equals(mi2.owner) && "players".equals(mi2.name)
                    && v3 instanceof VarInsnNode vi3 && vi3.getOpcode() == Opcodes.ALOAD && vi3.var == 7
                    && m4 instanceof MethodInsnNode mi4 && "java/util/List".equals(mi4.owner) && "contains".equals(mi4.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_JM,
                        "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/server/level/ServerPlayer;)Z", false));
                    mn.instructions.insertBefore(v0, rep);
                    mn.instructions.remove(v0);
                    mn.instructions.remove(m1);
                    mn.instructions.remove(m2);
                    mn.instructions.remove(v3);
                    mn.instructions.remove(m4);
                    replacedContains = true;
                    break;
                }
            }
        }
        if (!replacedContains) {
            throw new IllegalStateException("Could not find viewer.level().players().contains(other) in sendPlayerTrackingData");
        }

        // Add helper oalgo$inSameLevel(ServerPlayer, ServerPlayer)Z
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_JM,
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/server/level/ServerPlayer;)Z",
            null, null
        );
        LabelNode lFalse = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "level", "()Lnet/minecraft/server/level/ServerLevel;", false));
        hl.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "isRemoved", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        hl.add(new InsnNode(Opcodes.ICONST_1));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lFalse);
        hl.add(new FrameNode(Opcodes.F_NEW, 2,
            new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/server/level/ServerPlayer"},
            0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new InsnNode(Opcodes.IRETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);
        return 1;
    }

    // =========================================================================
    // 3. Curios: ConcurrentHashMap + single lookup in enderManAnger
    // =========================================================================
    static int patchCuriosCommonEvents(ClassNode cn) {
        if (hasMethod(cn, MARKER_CURIOS)) return 0;
        int changes = 0;

        // (a) Upgrade enderManMaskCache from HashMap to ConcurrentHashMap in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing CuriosCommonEvents.<clinit>");
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                changes++;
            } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changes++;
            }
        }
        if (changes != 2) {
            throw new IllegalStateException("Expected 2 HashMap->ConcurrentHashMap edits in CuriosCommonEvents.<clinit>, got " + changes);
        }

        // (b) Replace containsKey(uuid) + get(uuid) double lookup with single helper call
        MethodNode anger = findMethod(cn, "enderManAnger",
            "(Lnet/neoforged/neoforge/event/entity/living/EndermanAngerEvent;)V");
        if (anger == null) throw new IllegalStateException("Missing CuriosCommonEvents.enderManAnger");

        // Replace `containsKey` block with `oalgo$getMaskEntry(player, gameTime)` returning Boolean or null?
        // Actually match:
        //   GETSTATIC enderManMaskCache
        //   ALOAD 2
        //   INVOKEVIRTUAL Player.getUUID()
        //   INVOKEINTERFACE Map.containsKey(Object)Z
        //   IFEQ miss
        //   GETSTATIC enderManMaskCache
        //   ALOAD 2
        //   INVOKEVIRTUAL Player.getUUID()
        //   INVOKEINTERFACE Map.get(Object)Object
        //   CHECKCAST Pair
        //   ASTORE 5
        boolean matched = false;
        for (AbstractInsnNode insn = anger.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode f0 && f0.getOpcode() == Opcodes.GETSTATIC && "enderManMaskCache".equals(f0.name)) {
                AbstractInsnNode a1 = nextReal(f0.getNext());
                AbstractInsnNode a2 = a1 != null ? nextReal(a1.getNext()) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2.getNext()) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3.getNext()) : null;
                if (a1 instanceof VarInsnNode && a1.getOpcode() == Opcodes.ALOAD
                    && a2 instanceof MethodInsnNode m2 && "getUUID".equals(m2.name)
                    && a3 instanceof MethodInsnNode m3 && "containsKey".equals(m3.name)
                    && a4 instanceof JumpInsnNode j4 && j4.getOpcode() == Opcodes.IFEQ) {
                    AbstractInsnNode b0 = nextReal(j4.getNext());
                    AbstractInsnNode b1 = b0 != null ? nextReal(b0.getNext()) : null;
                    AbstractInsnNode b2 = b1 != null ? nextReal(b1.getNext()) : null;
                    AbstractInsnNode b3 = b2 != null ? nextReal(b2.getNext()) : null;
                    AbstractInsnNode b4 = b3 != null ? nextReal(b3.getNext()) : null;
                    AbstractInsnNode b5 = b4 != null ? nextReal(b4.getNext()) : null;
                    if (b0 instanceof FieldInsnNode fb && fb.getOpcode() == Opcodes.GETSTATIC && "enderManMaskCache".equals(fb.name)
                        && b1 instanceof VarInsnNode && b1.getOpcode() == Opcodes.ALOAD
                        && b2 instanceof MethodInsnNode mb2 && "getUUID".equals(mb2.name)
                        && b3 instanceof MethodInsnNode mb3 && "get".equals(mb3.name)
                        && b4 instanceof TypeInsnNode tb4 && tb4.getOpcode() == Opcodes.CHECKCAST
                        && b5 instanceof VarInsnNode vb5 && vb5.getOpcode() == Opcodes.ASTORE && vb5.var == 5) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ALOAD, ((VarInsnNode) a1).var));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_CURIOS,
                            "(Lnet/minecraft/world/entity/player/Player;)Lcom/mojang/datafixers/util/Pair;", false));
                        rep.add(new VarInsnNode(Opcodes.ASTORE, 5));
                        rep.add(new VarInsnNode(Opcodes.ALOAD, 5));
                        rep.add(new JumpInsnNode(Opcodes.IFNULL, j4.label));
                        anger.instructions.insertBefore(f0, rep);
                        AbstractInsnNode[] del = {f0, a1, a2, a3, a4, b0, b1, b2, b3, b4, b5};
                        for (AbstractInsnNode d : del) anger.instructions.remove(d);
                        matched = true;
                        break;
                    }
                }
            }
        }
        if (!matched) {
            throw new IllegalStateException("Could not match containsKey+get pattern in CuriosCommonEvents.enderManAnger");
        }

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_CURIOS,
            "(Lnet/minecraft/world/entity/player/Player;)Lcom/mojang/datafixers/util/Pair;",
            null, null
        );
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "enderManMaskCache", "Ljava/util/Map;"));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
            "getUUID", "()Ljava/util/UUID;", false));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map",
            "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 1;
        cn.methods.add(helper);
        return 1;
    }

    // =========================================================================
    // 4a. Torchmaster: TorchmasterEventHandler.onServerLevelTickEnd
    //     Caches SavedDataType per dim & uses SavedDataStorage.get() (no empty creation!)
    // =========================================================================
    static int patchTorchmasterEventHandler(ClassNode cn) {
        if (hasMethod(cn, MARKER_TM)) return 0;
        MethodNode mn = findMethod(cn, "onServerLevelTickEnd",
            "(Lnet/minecraft/server/MinecraftServer;Ljava/util/function/BooleanSupplier;)V");
        if (mn == null) throw new IllegalStateException("Missing TorchmasterEventHandler.onServerLevelTickEnd");

        boolean replaced = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 3) {
                AbstractInsnNode m1 = nextReal(v0.getNext());
                AbstractInsnNode v2 = m1 != null ? nextReal(m1.getNext()) : null;
                AbstractInsnNode id3 = v2 != null ? nextReal(v2.getNext()) : null;
                AbstractInsnNode m4 = id3 != null ? nextReal(id3.getNext()) : null;
                if (m1 instanceof MethodInsnNode mi1 && "net/xalcon/torchmaster/Torchmaster".equals(mi1.owner)
                    && "getRegistryForLevel".equals(mi1.name)
                    && v2 instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD && vi2.var == 3
                    && id3 instanceof InvokeDynamicInsnNode
                    && m4 instanceof MethodInsnNode mi4 && "java/util/Optional".equals(mi4.owner)
                    && "ifPresent".equals(mi4.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_TM,
                        "(Lnet/minecraft/server/level/ServerLevel;)V", false));
                    mn.instructions.insertBefore(v0, rep);
                    mn.instructions.remove(v0);
                    mn.instructions.remove(m1);
                    mn.instructions.remove(v2);
                    mn.instructions.remove(id3);
                    mn.instructions.remove(m4);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Could not match getRegistryForLevel().ifPresent() in TorchmasterEventHandler.onServerLevelTickEnd");
        }

        // Static cache field + initializer in <clinit>
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$TYPE_CACHE",
            "Ljava/util/concurrent/ConcurrentHashMap;",
            null, null
        ));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        init.add(new InsnNode(Opcodes.DUP));
        init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap",
            "<init>", "()V", false));
        init.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$TYPE_CACHE",
            "Ljava/util/concurrent/ConcurrentHashMap;"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            init.add(new InsnNode(Opcodes.RETURN));
            clinit.instructions.add(init);
            clinit.maxStack = 2;
            clinit.maxLocals = 0;
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(init);
            clinit.maxStack = Math.max(clinit.maxStack, 2);
        }

        // private static void oalgo$tickLevel(ServerLevel level)
        MethodNode tickLvl = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_TM,
            "(Lnet/minecraft/server/level/ServerLevel;)V",
            null, null
        );
        LabelNode lBuild = new LabelNode();
        LabelNode lHaveType = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList tl = tickLvl.instructions;
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TYPE_CACHE",
            "Ljava/util/concurrent/ConcurrentHashMap;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        tl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/saveddata/SavedDataType"));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveType));
        tl.add(lBuild);
        tl.add(new LdcInsnNode("torchmaster_"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey",
            "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
            "toDebugFileName", "()Ljava/lang/String;", false));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String",
            "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        tl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/xalcon/torchmaster/logic/entityblocking/FilteredLightManager",
            "typeFor", "(Ljava/lang/String;)Lnet/minecraft/world/level/saveddata/SavedDataType;", false));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        tl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$TYPE_CACHE",
            "Ljava/util/concurrent/ConcurrentHashMap;"));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        tl.add(new InsnNode(Opcodes.POP));
        tl.add(lHaveType);
        tl.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/resources/ResourceKey",
                "net/minecraft/world/level/saveddata/SavedDataType"
            }, 0, new Object[]{}));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getDataStorage", "()Lnet/minecraft/world/level/storage/SavedDataStorage;", false));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/storage/SavedDataStorage",
            "get", "(Lnet/minecraft/world/level/saveddata/SavedDataType;)Lnet/minecraft/world/level/saveddata/SavedData;", false));
        tl.add(new TypeInsnNode(Opcodes.CHECKCAST,
            "net/xalcon/torchmaster/logic/entityblocking/FilteredLightManager"));
        tl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tl.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        tl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        tl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/xalcon/torchmaster/logic/entityblocking/FilteredLightManager",
            "onGlobalTick", "(Lnet/minecraft/world/level/Level;)V", false));
        tl.add(lDone);
        tl.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/resources/ResourceKey",
                "net/minecraft/world/level/saveddata/SavedDataType",
                "net/xalcon/torchmaster/logic/entityblocking/FilteredLightManager"
            }, 0, new Object[]{}));
        tl.add(new InsnNode(Opcodes.RETURN));
        tickLvl.maxStack = 3;
        tickLvl.maxLocals = 4;
        cn.methods.add(tickLvl);
        return 1;
    }

    // =========================================================================
    // 4b. EasyVillagers: SyncableTileentity.sync() — no getChunkAt force-load, no lambda
    // =========================================================================
    static int patchEasyVillagersSyncable(ClassNode cn) {
        if (hasField(cn, MARKER_EV)) return 0;
        MethodNode mn = findMethod(cn, "sync", "()V");
        if (mn == null) throw new IllegalStateException("Missing SyncableTileentity.sync");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name,
            "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerChunkCache",
            "chunkMap", "Lnet/minecraft/server/level/ChunkMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos",
            "containing", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ChunkMap",
            "getPlayers", "(Lnet/minecraft/world/level/ChunkPos;Z)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8,
            new Object[]{
                cn.name,
                "net/minecraft/world/level/Level",
                "net/minecraft/server/level/ServerLevel",
                "net/minecraft/core/BlockPos",
                "net/minecraft/server/level/ServerChunkCache",
                "java/util/List",
                Opcodes.INTEGER,
                Opcodes.INTEGER
            }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List",
            "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name,
            "syncContents", "(Lnet/minecraft/server/level/ServerPlayer;)V", false));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lLoopEnd);
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 3;
        mn.maxLocals = 8;
        addMarkerField(cn, MARKER_EV);
        return 1;
    }

    // =========================================================================
    // 4c. Collective Dispatcher.sendToClientsLoadingPos — no getChunk force-load
    // =========================================================================
    static int patchCollectiveDispatcher(ClassNode cn) {
        if (hasField(cn, MARKER_COL_DISP)) return 0;
        MethodNode mn = findMethod(
            cn,
            "sendToClientsLoadingPos",
            "(Ljava/lang/Object;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/ChunkPos;)V"
        );
        if (mn == null) throw new IllegalStateException("Missing Collective Dispatcher.sendToClientsLoadingPos");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getChunkSource", "()Lnet/minecraft/server/level/ServerChunkCache;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerChunkCache",
            "chunkMap", "Lnet/minecraft/server/level/ChunkMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ChunkMap",
            "getPlayers", "(Lnet/minecraft/world/level/ChunkPos;Z)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name,
            "sendToClients", "(Ljava/lang/Object;Ljava/util/List;)V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{"java/lang/Object", "net/minecraft/server/level/ServerLevel",
                "net/minecraft/world/level/ChunkPos", "net/minecraft/server/level/ServerChunkCache"},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        addMarkerField(cn, MARKER_COL_DISP);
        return 1;
    }

    // =========================================================================
    // 4d. Collective EntityDataSyncPacket.syncToTrackers — no getChunkAt force-load
    // =========================================================================
    static int patchCollectiveEntityDataSyncPacket(ClassNode cn) {
        if (hasMethod(cn, MARKER_COL_PKT)) return 0;
        MethodNode mn = findMethod(cn, "syncToTrackers", "(Lnet/minecraft/world/entity/Entity;)V");
        if (mn == null) throw new IllegalStateException("Missing EntityDataSyncPacket.syncToTrackers");

        boolean replaced = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                AbstractInsnNode m1 = nextReal(v0.getNext());
                AbstractInsnNode v2 = m1 != null ? nextReal(m1.getNext()) : null;
                AbstractInsnNode m3 = v2 != null ? nextReal(v2.getNext()) : null;
                AbstractInsnNode m4 = m3 != null ? nextReal(m3.getNext()) : null;
                AbstractInsnNode m5 = m4 != null ? nextReal(m4.getNext()) : null;
                if (m1 instanceof MethodInsnNode mi1 && "level".equals(mi1.name)
                    && v2 instanceof VarInsnNode vi2 && vi2.getOpcode() == Opcodes.ALOAD && vi2.var == 0
                    && m3 instanceof MethodInsnNode mi3 && "blockPosition".equals(mi3.name)
                    && m4 instanceof MethodInsnNode mi4 && "getChunkAt".equals(mi4.name)
                    && m5 instanceof MethodInsnNode mi5 && "sendToClientsLoadingChunk".equals(mi5.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, MARKER_COL_PKT,
                        "(Ljava/lang/Object;Lnet/minecraft/world/entity/Entity;)V", false));
                    mn.instructions.insertBefore(v0, rep);
                    for (AbstractInsnNode d : new AbstractInsnNode[]{v0, m1, v2, m3, m4, m5}) {
                        mn.instructions.remove(d);
                    }
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Could not match getChunkAt+sendToClientsLoadingChunk in EntityDataSyncPacket.syncToTrackers");
        }

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            MARKER_COL_PKT,
            "(Ljava/lang/Object;Lnet/minecraft/world/entity/Entity;)V",
            null, null
        );
        LabelNode lRet = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
            "level", "()Lnet/minecraft/world/level/Level;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerLevel"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
            "chunkPosition", "()Lnet/minecraft/world/level/ChunkPos;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/serilum/collective_common_neoforge/implementations/networking/api/Dispatcher",
            "sendToClientsLoadingPos",
            "(Ljava/lang/Object;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/ChunkPos;)V", false));
        hl.add(lRet);
        hl.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{"java/lang/Object", "net/minecraft/world/entity/Entity", "net/minecraft/world/level/Level"},
            0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));
        helper.maxStack = 3;
        helper.maxLocals = 3;
        cn.methods.add(helper);
        return 1;
    }

    // =========================================================================
    // 4e. IronFurnaces: BlockIronFurnaceTileBase.tick — stop force-loading linked chunks
    // =========================================================================
    static int patchIronFurnacesTick(ClassNode cn) {
        if (hasField(cn, MARKER_IF)) return 0;
        MethodNode mn = findMethod(
            cn,
            "tick",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase;)V"
        );
        if (mn == null) throw new IllegalStateException("Missing BlockIronFurnaceTileBase.tick");

        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                && "net/minecraft/world/level/Level".equals(mi.owner)
                && "getChunkAt".equals(mi.name)
                && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/chunk/LevelChunk;".equals(mi.desc)) {
                AbstractInsnNode n1 = nextReal(mi.getNext());
                AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1
                    && n2 instanceof MethodInsnNode mi2
                    && "net/minecraft/world/level/chunk/LevelChunk".equals(mi2.owner)
                    && "setLoaded".equals(mi2.name)) {
                    // Find the continue label from the `ifnull` right after the subsequent `getBlockEntity`
                    LabelNode continueLabel = null;
                    AbstractInsnNode scan = n2.getNext();
                    for (int steps = 0; steps < 25 && scan != null; steps++, scan = scan.getNext()) {
                        if (scan instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNULL) {
                            continueLabel = ji.label;
                            break;
                        }
                    }
                    if (continueLabel == null) {
                        throw new IllegalStateException("Could not find continue label after getChunkAt().setLoaded(true)");
                    }
                    // Replace getChunkAt(pos); iconst_1; setLoaded(true) with:
                    //   isLoaded(pos); ifeq continueLabel
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/level/Level",
                        "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                    rep.add(new JumpInsnNode(Opcodes.IFEQ, continueLabel));
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException("Could not match getChunkAt().setLoaded(true) in BlockIronFurnaceTileBase.tick");
        }
        addMarkerField(cn, MARKER_IF);
        return 1;
    }

    static int patchOne(String clsPath, ClassNode cn) {
        return switch (clsPath) {
            case "de/maxhenkel/voicechat/voice/server/Server.class" -> patchVoiceChatServer(cn);
            case "journeymap/common/events/ServerEventHandler.class" -> patchJourneyMapServerEventHandler(cn);
            case "top/theillusivec4/curios/common/CuriosCommonEvents.class" -> patchCuriosCommonEvents(cn);
            case "net/xalcon/torchmaster/events/TorchmasterEventHandler.class" -> patchTorchmasterEventHandler(cn);
            case "de/maxhenkel/easyvillagers/blocks/tileentity/SyncableTileentity.class" -> patchEasyVillagersSyncable(cn);
            case "com/serilum/collective_common_neoforge/implementations/networking/api/Dispatcher.class" -> patchCollectiveDispatcher(cn);
            case "com/serilum/collective_common_neoforge/networking/packets/EntityDataSyncPacket.class" -> patchCollectiveEntityDataSyncPacket(cn);
            case "ironfurnaces/tileentity/furnaces/BlockIronFurnaceTileBase.class" -> patchIronFurnacesTick(cn);
            default -> throw new IllegalArgumentException("Unknown target class: " + clsPath);
        };
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        Path workDir = Paths.get(args[1]);
        boolean pending = false;
        int patchedCount = 0;

        for (int i = 2; i < args.length; i++) {
            String clsPath = args[i];
            Path inFile = workDir.resolve("in").resolve(clsPath);
            byte[] raw = Files.readAllBytes(inFile);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            int changed = patchOne(clsPath, cn);
            if (changed > 0) {
                pending = true;
                if ("apply".equals(mode)) {
                    byte[] out = writeClass(cn);
                    verifyClass(out, clsPath);
                    Path outFile = workDir.resolve("out").resolve(clsPath);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, out);
                    patchedCount++;
                    System.out.println("PATCHED " + clsPath + " (" + raw.length + " -> " + out.length + " bytes)");
                } else {
                    System.out.println("PENDING " + clsPath);
                }
            } else {
                System.out.println("CLEAN " + clsPath);
            }
        }

        if ("check".equals(mode)) {
            System.exit(pending ? 1 : 0);
        }
        System.out.println("DONE patched=" + patchedCount);
    }
}
"""


def _resolve_targets(path: Path) -> list[Path]:
    if path.is_file():
        if path.name not in TARGETS:
            raise ValueError(f"Unsupported jar: {path.name} (expected one of {ALL_JARS})")
        return [path]
    if path.is_dir():
        found = [path / name for name in ALL_JARS if (path / name).is_file()]
        if not found:
            raise FileNotFoundError(f"No Slice 9 target jars found in {path}")
        return found
    raise FileNotFoundError(f"Path not found: {path}")


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".srvhh09.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _run_on_jar(jar_path: Path, mode: str, javac: str, java: str, asm_cp: str, helper_dir: Path) -> int:
    classes = TARGETS[jar_path.name]
    with tempfile.TemporaryDirectory(prefix="srvhh09_") as td_str:
        td = Path(td_str)
        in_dir = td / "in"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [c for c in classes if c not in names]
            if missing:
                print(f"ERROR {jar_path.name}: missing classes {missing}", file=sys.stderr)
                return 2
            for c in classes:
                dest = in_dir / c
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(c))

        cmd = [java, "-cp", f"{asm_cp}{os.pathsep}{helper_dir}", "PatchSrvhh09NetworkSync", mode, str(td), *classes]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout.splitlines():
            print(f"[{jar_path.name}] {line}")
        if mode == "check":
            if proc.returncode not in (0, 1):
                return 2
            return proc.returncode
        if proc.returncode != 0:
            return 2

        out_dir = td / "out"
        replacements: dict[str, bytes] = {}
        for c in classes:
            out_file = out_dir / c
            if out_file.is_file():
                replacements[c] = out_file.read_bytes()
        if replacements:
            before_sha = sha256_file(jar_path)
            _rewrite_jar(jar_path, replacements)
            after_sha = sha256_file(jar_path)
            print(f"[{jar_path.name}] REWRITTEN {len(replacements)} class(es) {before_sha[:12]} -> {after_sha[:12]}")
        else:
            print(f"[{jar_path.name}] ALREADY_PATCHED sha256={sha256_file(jar_path)[:12]}")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true", help="Check whether patches are pending (exit 1 if pending, 0 if clean).")
    grp.add_argument("--apply", action="store_true", help="Apply patches atomically and verify bytecode.")
    parser.add_argument("--asm-dir", help="Optional folder containing OW2 ASM 9.x jars.")
    parser.add_argument("target", type=Path, help="Target JAR file or mods directory.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    try:
        jars = _resolve_targets(args.target)
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="srvhh09_helper_") as hd_str:
        hd = Path(hd_str)
        src = hd / "PatchSrvhh09NetworkSync.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if comp.returncode != 0:
            print(f"ERROR compiling helper:\n{comp.stdout}", file=sys.stderr)
            return 2

        any_pending = False
        for jar in jars:
            rc = _run_on_jar(jar, mode, javac, java, asm_cp, hd)
            if rc == 2:
                return 2
            if rc == 1:
                any_pending = True

        if mode == "check":
            return 1 if any_pending else 0
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
