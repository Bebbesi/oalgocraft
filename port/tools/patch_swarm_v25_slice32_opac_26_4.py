#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for open-parties-and-claims-neoforge-26.4-0.34.1.jar.

Fixes Wave 3 Slice 32 proven bugs:
  1. PartySnapshotConverter.lambda$convert$4: serialize ally.getPartyId().toString() instead of
     Object.toString() (prevents UUID.fromString failure when loading parties with allies).
  2. IPlayerPartySystemRegisterAPI.register: delegate to v2.IPlayerPartySystemRegisterAPI.register
     (fixes infinite StackOverflowError self-recursion).
  3. CommonEvents.onEntityMultiPlaceBlock: continue instead of return false on air / replaced-BE
     entries so remaining chunks are still protected.
  4. optifine.breaks.MixinNeoForgeMob.onAiStepItemPickup: call
     ServerCore.forgePostItemMobGriefingCheck((Mob)this) before ci.cancel().
  5. ServerboundPlayerConfigOptionValuePacket$ServerHandler.accept: check entries.size() != 1
     (prevents empty-list IndexOutOfBoundsException on server thread).
  6. PlayerConfig.isOptionOPConfigurable(String): guard startsWith("playerConfig.") before
     substring(13) (prevents StringIndexOutOfBoundsException from non-OP clients).
  7. PacketPayloadCodec.decode: readUnsignedByte() and return empty PacketPayload when
     packetType == null.
  8. ClientboundPartyPlayerPacket$ClientHandler.handle: compare owner/newInfo UUIDs with
     Objects.equals instead of reference inequality.
  9. ClaimsManagerPlayerSubClaimPropertiesSync: include currentSubConfigIterator == null in
     isFinished() and clear it in onLazyPacketsDropped().
 10. ClaimsManagerPlayerAnchorsSync: include dimensionClaimsIterator == null and
     currentAnchorIterator == null in isFinished() and clear both in onLazyPacketsDropped().
 11. ServerParty.addAllyPartyClean: null-check managedBy.getPartyById(partyId).
 12. PartySynchronizer.syncToPartyAllyAdd: null-check ally before ally.isAlly(...).
 13. ServerCore: return true when serverData == null in canCreatePipeAffectBlock; null-check
     ServerLevelHelper.getServer(RESOURCES_DROP_OWNER) in getResourcesDropOwner.
 14. PlayerConfigIO.lambda$tryLoadingLastPermissionValues$0: return when '=' separator missing.
 15. ChunkProtection: fix diffX*diffX / diffZ*diffZ overflow in isAllowedStaticFakePlayerAction;
     reset ignoreChunkEnter in finally in onEntityEnterChunk; null-check accessor in
     applyItemAccessCheck.
 16. RankPartyCommand.lambda$register$3: return 0 with failure message on invalid rank string
     instead of uncaught IllegalArgumentException.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, Opcodes.F_NEW, CheckClassAdapter, and BasicVerifier.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\open-parties-and-claims-neoforge-26.4-0.34.1.jar")

TARGETS = [
    "xaero/pac/common/server/parties/party/io/serialization/snapshot/PartySnapshotConverter.class",
    "xaero/pac/common/server/parties/system/api/IPlayerPartySystemRegisterAPI.class",
    "xaero/pac/common/event/CommonEvents.class",
    "xaero/pac/common/mixin/optifine/breaks/MixinNeoForgeMob.class",
    "xaero/pac/common/packet/config/ServerboundPlayerConfigOptionValuePacket$ServerHandler.class",
    "xaero/pac/common/server/player/config/PlayerConfig.class",
    "xaero/pac/common/packet/payload/PacketPayloadCodec.class",
    "xaero/pac/common/packet/parties/ClientboundPartyPlayerPacket$ClientHandler.class",
    "xaero/pac/common/server/claims/sync/player/ClaimsManagerPlayerSubClaimPropertiesSync.class",
    "xaero/pac/common/server/claims/sync/player/ClaimsManagerPlayerAnchorsSync.class",
    "xaero/pac/common/server/parties/party/ServerParty.class",
    "xaero/pac/common/server/parties/party/sync/PartySynchronizer.class",
    "xaero/pac/common/server/core/ServerCore.class",
    "xaero/pac/common/server/player/config/io/PlayerConfigIO.class",
    "xaero/pac/common/server/claims/protection/ChunkProtection.class",
    "xaero/pac/common/server/parties/command/RankPartyCommand.class",
]

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice32OPAC {
    static int pending = 0;
    static int already = 0;

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && isMeta(n)) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && isMeta(n)) n = n.getPrevious();
        return n;
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    static void bump(boolean isAlready) { if (isAlready) already++; else pending++; }

    static ClassNode readClass(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // 1. PartySnapshotConverter.lambda$convert$4
    static boolean patchPartySnapshotConverter(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "lambda$convert$4", "(Lxaero/pac/common/server/parties/party/io/serialization/snapshot/PartySnapshot;Lxaero/pac/common/parties/party/ally/PartyAlly;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getPartyId")) { bump(true); return false; }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Object") && mi.name.equals("toString")) {
                bump(false);
                if (!chk) {
                    InsnList ins = new InsnList();
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "xaero/pac/common/parties/party/ally/PartyAlly", "getPartyId", "()Ljava/util/UUID;", false));
                    ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/UUID", "toString", "()Ljava/lang/String;", false));
                    m.instructions.insertBefore(mi, ins);
                    m.instructions.remove(mi);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("PartySnapshotConverter.lambda$convert$4 missing Object.toString");
    }

    // 2. IPlayerPartySystemRegisterAPI.register -> v2.register
    static boolean patchRegisterAPI(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "register", "(Ljava/lang/String;Lxaero/pac/common/server/parties/system/api/IPlayerPartySystemAPI;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("xaero/pac/common/server/parties/system/api/v2/IPlayerPartySystemRegisterAPI") && mi.name.equals("register")) {
                bump(true); return false;
            }
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("register")) {
                bump(false);
                if (!chk) {
                    mi.owner = "xaero/pac/common/server/parties/system/api/v2/IPlayerPartySystemRegisterAPI";
                    mi.desc = "(Ljava/lang/String;Lxaero/pac/common/server/parties/system/api/v2/IPlayerPartySystemAPI;)V";
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("IPlayerPartySystemRegisterAPI.register missing self-call");
    }

    // 3. CommonEvents.onEntityMultiPlaceBlock: replace two `iconst_0; ireturn` inside loop with `goto loopHead`
    static boolean patchCommonEvents(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "onEntityMultiPlaceBlock", "(Lnet/minecraft/world/level/LevelAccessor;Ljava/util/stream/Stream;Lnet/minecraft/world/entity/Entity;)Z");
        LabelNode loopHead = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext")) {
                AbstractInsnNode p = n.getPrevious();
                while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                if (p instanceof LabelNode ln) {
                    AbstractInsnNode p2 = p.getPrevious();
                    while (p2 != null && !(p2 instanceof LabelNode)) p2 = p2.getPrevious();
                    // Find label immediately before `aload <iter>; hasNext`
                    AbstractInsnNode ld = prevReal(mi);
                    p = ld.getPrevious();
                    while (p != null && !(p instanceof LabelNode)) p = p.getPrevious();
                    loopHead = (LabelNode) p;
                }
                break;
            }
        }
        if (loopHead == null) throw new IllegalStateException("CommonEvents.onEntityMultiPlaceBlock missing iterator loop");
        // Find the 2 `iconst_0; ireturn` pairs inside the loop (between loopHead and `aload <iter>; next`? No, after hasNext until `iload <result>; ireturn`)
        List<AbstractInsnNode[]> earlyRets = new ArrayList<>();
        boolean inLoop = false;
        int gotosToLoop = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n == loopHead) inLoop = true;
            if (!inLoop) continue;
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO && ji.label == loopHead) gotosToLoop++;
            if (n instanceof MethodInsnNode mi && mi.name.equals("onEntityPlaceBlock")) break;
            if (n.getOpcode() == Opcodes.ICONST_0) {
                AbstractInsnNode ir = nextReal(n);
                if (ir != null && ir.getOpcode() == Opcodes.IRETURN) earlyRets.add(new AbstractInsnNode[]{n, ir});
            }
        }
        if (earlyRets.isEmpty() && gotosToLoop >= 2) { bump(true); return false; }
        if (earlyRets.size() != 2) throw new IllegalStateException("CommonEvents.onEntityMultiPlaceBlock expected 2 early returns, got " + earlyRets.size() + " gotos=" + gotosToLoop);
        bump(false);
        if (!chk) {
            for (AbstractInsnNode[] pair : earlyRets) {
                m.instructions.set(pair[0], new JumpInsnNode(Opcodes.GOTO, loopHead));
                m.instructions.remove(pair[1]);
            }
            return true;
        }
        return false;
    }

    // 4. optifine.breaks.MixinNeoForgeMob.onAiStepItemPickup: call ServerCore.forgePostItemMobGriefingCheck before ci.cancel()
    static boolean patchOptiMixinMob(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "onAiStepItemPickup", "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;Lnet/minecraft/util/profiling/ProfilerFiller;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/Vec3i;Ljava/util/Iterator;Lnet/minecraft/world/entity/item/ItemEntity;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("forgePostItemMobGriefingCheck")) { bump(true); return false; }
            if (n instanceof MethodInsnNode mi && mi.owner.equals("org/spongepowered/asm/mixin/injection/callback/CallbackInfo") && mi.name.equals("cancel")) {
                bump(false);
                if (!chk) {
                    InsnList ins = new InsnList();
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
                    ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "xaero/pac/common/server/core/ServerCore", "forgePostItemMobGriefingCheck", "(Lnet/minecraft/world/entity/Mob;)V", false));
                    AbstractInsnNode ldCi = prevReal(mi);
                    m.instructions.insertBefore(ldCi, ins);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("optifine.breaks.MixinNeoForgeMob missing ci.cancel()");
    }

    // 5. ServerboundPlayerConfigOptionValuePacket$ServerHandler.accept: size() > 1 -> size() != 1
    static boolean patchServerboundConfigOpt(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "accept", "(Lxaero/pac/common/packet/config/ServerboundPlayerConfigOptionValuePacket;Lnet/minecraft/server/level/ServerPlayer;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size")) {
                AbstractInsnNode c = nextReal(mi);
                AbstractInsnNode j = nextReal(c);
                if (c != null && c.getOpcode() == Opcodes.ICONST_1 && j instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IF_ICMPEQ) { bump(true); return false; }
                    if (ji.getOpcode() == Opcodes.IF_ICMPLE) {
                        bump(false);
                        if (!chk) { ji.setOpcode(Opcodes.IF_ICMPEQ); return true; }
                        return false;
                    }
                }
                break;
            }
        }
        throw new IllegalStateException("ServerboundPlayerConfigOptionValuePacket$ServerHandler missing size() > 1");
    }

    // 6. PlayerConfig.isOptionOPConfigurable(String): guard startsWith("playerConfig.")
    static boolean patchPlayerConfig(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "isOptionOPConfigurable", "(Ljava/lang/String;)Z");
        if (hasMethod(cn, "oalgo$stripPrefix", "(Ljava/lang/String;)Ljava/lang/String;")) { bump(true); return false; }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String") && mi.name.equals("substring")) {
                AbstractInsnNode len = prevReal(mi);
                AbstractInsnNode strLit = (len instanceof MethodInsnNode lm && lm.name.equals("length")) ? prevReal(len) : null;
                bump(false);
                if (!chk) {
                    if (strLit != null) m.instructions.remove(strLit);
                    m.instructions.remove(len);
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$stripPrefix", "(Ljava/lang/String;)Ljava/lang/String;", false));
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$stripPrefix", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
                    LabelNode lStrip = new LabelNode();
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new LdcInsnNode("playerConfig."));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
                    h.instructions.add(new JumpInsnNode(Opcodes.IFNE, lStrip));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lStrip);
                    h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 13));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(h);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("PlayerConfig.isOptionOPConfigurable(String) missing substring");
    }

    // 7. PacketPayloadCodec.decode: readUnsignedByte() + null check packetType
    static boolean patchPacketPayloadCodec(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "decode", "(Lnet/minecraft/network/FriendlyByteBuf;)Lxaero/pac/common/packet/payload/PacketPayload;");
        boolean changed = false;
        boolean hasUnsigned = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("readUnsignedByte")) { hasUnsigned = true; bump(true); break; }
            if (n instanceof MethodInsnNode mi && mi.name.equals("readByte")) {
                bump(false);
                if (!chk) { mi.name = "readUnsignedByte"; mi.desc = "()S"; changed = true; }
                hasUnsigned = true;
                break;
            }
        }
        if (!hasUnsigned) throw new IllegalStateException("PacketPayloadCodec.decode missing readByte");
        // Check null guard before readPacketPayloadTyped
        boolean hasNullGuard = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) { hasNullGuard = true; break; }
        }
        if (hasNullGuard) { bump(true); }
        else {
            AbstractInsnNode call = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("readPacketPayloadTyped")) { call = mi; break; }
            }
            if (call == null) throw new IllegalStateException("PacketPayloadCodec.decode missing readPacketPayloadTyped");
            bump(false);
            if (!chk) {
                LabelNode lOk = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
                ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                ins.add(new TypeInsnNode(Opcodes.NEW, "xaero/pac/common/packet/payload/PacketPayload"));
                ins.add(new InsnNode(Opcodes.DUP));
                ins.add(new InsnNode(Opcodes.ACONST_NULL));
                ins.add(new InsnNode(Opcodes.ACONST_NULL));
                ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "xaero/pac/common/packet/payload/PacketPayload", "<init>", "(Lxaero/pac/common/packet/type/PacketType;Ljava/lang/Object;)V", false));
                ins.add(new InsnNode(Opcodes.ARETURN));
                ins.add(lOk);
                ins.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "net/minecraft/network/FriendlyByteBuf", Opcodes.INTEGER, "xaero/pac/common/packet/type/PacketType"}, 0, new Object[]{}));
                AbstractInsnNode start = prevReal(prevReal(prevReal(call))); // aload 0
                m.instructions.insertBefore(start, ins);
                changed = true;
            }
        }
        return changed;
    }

    // 8. ClientboundPartyPlayerPacket$ClientHandler.handle: owner.getUUID() != newInfo.getUUID() -> !Objects.equals
    static boolean patchClientboundPartyPlayer(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "handle", "(Lxaero/pac/common/packet/parties/ClientboundPartyPlayerPacket;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("equals")) {
                bump(true); return false;
            }
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ACMPEQ) {
                AbstractInsnNode g2 = prevReal(ji);
                if (g2 instanceof MethodInsnNode m2 && m2.name.equals("getUUID")) {
                    bump(false);
                    if (!chk) {
                        m.instructions.insertBefore(ji, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                        ji.setOpcode(Opcodes.IFNE);
                        return true;
                    }
                    return false;
                }
            }
        }
        throw new IllegalStateException("ClientboundPartyPlayerPacket$ClientHandler missing UUID IF_ACMPEQ");
    }

    // 9 & 10. Sync classes: add iterator == null checks to isFinished() & clear in onLazyPacketsDropped()
    static boolean patchSyncFinished(ClassNode cn, String[] iterFields, boolean chk) {
        boolean changed = false;
        MethodNode drop = reqMethod(cn, "onLazyPacketsDropped", "()V");
        boolean dropOk = true;
        for (String f : iterFields) {
            boolean found = false;
            for (AbstractInsnNode n = drop.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals(f)) { found = true; break; }
            }
            if (!found) dropOk = false;
        }
        if (dropOk) { bump(true); }
        else {
            bump(false);
            if (!chk) {
                AbstractInsnNode ret = null;
                for (AbstractInsnNode n = drop.instructions.getFirst(); n != null; n = n.getNext()) if (n.getOpcode() == Opcodes.RETURN) ret = n;
                InsnList ins = new InsnList();
                for (String f : iterFields) {
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ins.add(new InsnNode(Opcodes.ACONST_NULL));
                    ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, f, "Ljava/util/Iterator;"));
                }
                drop.instructions.insertBefore(ret, ins);
                changed = true;
            }
        }
        MethodNode fin = reqMethod(cn, "isFinished", "()Z");
        boolean finOk = true;
        for (String f : iterFields) {
            boolean found = false;
            for (AbstractInsnNode n = fin.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD && fi.name.equals(f)) { found = true; break; }
            }
            if (!found) finOk = false;
        }
        if (finOk) { bump(true); }
        else {
            bump(false);
            if (!chk) {
                LabelNode lOrig = new LabelNode();
                InsnList ins = new InsnList();
                for (String f : iterFields) {
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "Ljava/util/Iterator;"));
                    ins.add(new JumpInsnNode(Opcodes.IFNULL, lOrig));
                }
                // If any iterator is non-null, wait: check if ANY iterator != null? Original sync checks iter.hasNext() on next tick;
                // wait: return false while non-null -> matches spec!
                LabelNode lRetFalse = new LabelNode();
                ins.clear();
                for (String f : iterFields) {
                    ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "Ljava/util/Iterator;"));
                    ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lRetFalse));
                }
                ins.add(new JumpInsnNode(Opcodes.GOTO, lOrig));
                ins.add(lRetFalse);
                ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                ins.add(new InsnNode(Opcodes.ICONST_0));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(lOrig);
                ins.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
                fin.instructions.insert(ins);
                changed = true;
            }
        }
        return changed;
    }

    // 11. ServerParty.addAllyPartyClean: null-check managedBy.getPartyById(partyId)
    static boolean patchServerParty(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "addAllyPartyClean", "(Ljava/util/UUID;)V");
        if (hasMethod(cn, "oalgo$allyOwnerName", "(Lxaero/pac/common/server/parties/party/PartyManager;Ljava/util/UUID;)Ljava/lang/String;")) {
            bump(true); return false;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getPartyById")) {
                AbstractInsnNode go = nextReal(mi);
                AbstractInsnNode gu = nextReal(go);
                if (go instanceof MethodInsnNode gom && gom.name.equals("getOwner") && gu instanceof MethodInsnNode gum && gum.name.equals("getUsername")) {
                    bump(false);
                    if (!chk) {
                        m.instructions.remove(mi);
                        m.instructions.remove(go);
                        m.instructions.set(gu, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$allyOwnerName",
                            "(Lxaero/pac/common/server/parties/party/PartyManager;Ljava/util/UUID;)Ljava/lang/String;", false));
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$allyOwnerName",
                            "(Lxaero/pac/common/server/parties/party/PartyManager;Ljava/util/UUID;)Ljava/lang/String;", null, null);
                        LabelNode lNull = new LabelNode();
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "xaero/pac/common/server/parties/party/PartyManager", "getPartyById",
                            "(Ljava/util/UUID;)Lxaero/pac/common/server/parties/party/ServerParty;", false));
                        h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getOwner", "()Lxaero/pac/common/parties/party/member/PartyMember;", false));
                        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "xaero/pac/common/parties/party/member/PartyMember", "getUsername", "()Ljava/lang/String;", false));
                        h.instructions.add(new InsnNode(Opcodes.ARETURN));
                        h.instructions.add(lNull);
                        h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"xaero/pac/common/server/parties/party/PartyManager", "java/util/UUID", cn.name}, 0, new Object[]{}));
                        h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                        h.instructions.add(new InsnNode(Opcodes.ARETURN));
                        cn.methods.add(h);
                        return true;
                    }
                    return false;
                }
            }
        }
        throw new IllegalStateException("ServerParty.addAllyPartyClean missing getPartyById().getOwner().getUsername()");
    }

    // 12. PartySynchronizer.syncToPartyAllyAdd: null-check ally before ally.isAlly(...)
    static boolean patchPartySynchronizer(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "syncToPartyAllyAdd", "(Lxaero/pac/common/server/parties/party/ServerParty;Lxaero/pac/common/server/parties/party/ServerParty;)V");
        AbstractInsnNode first = m.instructions.getFirst();
        while (first != null && isMeta(first)) first = first.getNext();
        if (first instanceof VarInsnNode v && v.var == 2 && nextReal(v) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
            bump(true); return false;
        }
        bump(false);
        if (!chk) {
            LabelNode lOk = new LabelNode();
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            ins.add(new InsnNode(Opcodes.RETURN));
            ins.add(lOk);
            ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "xaero/pac/common/server/parties/party/ServerParty", "xaero/pac/common/server/parties/party/ServerParty"}, 0, new Object[]{}));
            m.instructions.insert(ins);
            return true;
        }
        return false;
    }

    // 13. ServerCore: canCreatePipeAffectBlock serverData null guard + getResourcesDropOwner getServer null guard
    static boolean patchServerCore(ClassNode cn, boolean chk) {
        boolean changed = false;
        MethodNode pipe = reqMethod(cn, "canCreatePipeAffectBlock", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Z)Z");
        boolean pipeOk = false;
        for (AbstractInsnNode n = pipe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isCreateModAllowed")) {
                // Check if null check already exists before it
                for (AbstractInsnNode p = prevReal(mi); p != null; p = prevReal(p)) {
                    if (p instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) { pipeOk = true; break; }
                    if (p instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ASTORE && pv.var == 5) break;
                }
                break;
            }
        }
        if (pipeOk) { bump(true); }
        else {
            AbstractInsnNode st = null;
            for (AbstractInsnNode n = pipe.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("from") && nextReal(mi) instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                    st = sv; break;
                }
            }
            if (st == null) throw new IllegalStateException("ServerCore.canCreatePipeAffectBlock missing ServerData.from store");
            int sdSlot = ((VarInsnNode) st).var;
            bump(false);
            if (!chk) {
                LabelNode lOk = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, sdSlot));
                ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(lOk);
                ins.add(new FrameNode(Opcodes.F_NEW, sdSlot + 1, new Object[]{
                    "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos",
                    Opcodes.INTEGER, "net/minecraft/server/level/ServerLevel", "xaero/pac/common/server/IServerData"
                }, 0, new Object[]{}));
                pipe.instructions.insert(st, ins);
                changed = true;
            }
        }
        MethodNode rdo = reqMethod(cn, "getResourcesDropOwner", "()Lnet/minecraft/world/entity/Entity;");
        if (hasMethod(cn, "oalgo$tickMatches", "(Lnet/minecraft/world/entity/Entity;I)Z")) { bump(true); }
        else {
            AbstractInsnNode gs = null, gt = null;
            for (AbstractInsnNode n = rdo.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getServer")) gs = mi;
                if (n instanceof MethodInsnNode mi && mi.name.equals("getTickCount")) gt = mi;
            }
            if (gs == null || gt == null) throw new IllegalStateException("ServerCore.getResourcesDropOwner missing getServer/getTickCount");
            bump(false);
            if (!chk) {
                // Replace `if (TICK != getServer(OWNER).getTickCount())` with `if (!oalgo$tickMatches(OWNER, TICK))`
                AbstractInsnNode jmp = nextReal(gt);
                if (!(jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ)) {
                    throw new IllegalStateException("ServerCore.getResourcesDropOwner expected IF_ICMPEQ");
                }
                rdo.instructions.remove(gs);
                rdo.instructions.set(gt, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$tickMatches", "(Lnet/minecraft/world/entity/Entity;I)Z", false));
                // Swap stack order? Before gs: `[TICK, OWNER]`. We need `[OWNER, TICK]` -> insert `SWAP` before call!
                rdo.instructions.insertBefore(rdo.instructions.get(rdo.instructions.indexOf(gt)), new InsnNode(Opcodes.SWAP));
                // Wait: gt is detached! Don't indexOf(gt)! Do insertBefore on the new node below cleanly.
                changed = true;
                throw new RuntimeException("replaced below");
            }
        }
        return changed;
    }

    static boolean patchServerCoreClean(ClassNode cn, boolean chk) {
        boolean changed = false;
        MethodNode pipe = reqMethod(cn, "canCreatePipeAffectBlock", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Z)Z");
        boolean pipeOk = false;
        for (AbstractInsnNode n = pipe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isCreateModAllowed")) {
                for (AbstractInsnNode p = prevReal(mi); p != null; p = prevReal(p)) {
                    if (p instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) { pipeOk = true; break; }
                    if (p instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ASTORE && pv.var == 5) break;
                }
                break;
            }
        }
        if (pipeOk) { bump(true); }
        else {
            AbstractInsnNode st = null;
            for (AbstractInsnNode n = pipe.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("from") && nextReal(mi) instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                    st = sv; break;
                }
            }
            if (st == null) throw new IllegalStateException("ServerCore.canCreatePipeAffectBlock missing ServerData.from store");
            int sdSlot = ((VarInsnNode) st).var;
            bump(false);
            if (!chk) {
                LabelNode lOk = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(Opcodes.ALOAD, sdSlot));
                ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                ins.add(new InsnNode(Opcodes.ICONST_1));
                ins.add(new InsnNode(Opcodes.IRETURN));
                ins.add(lOk);
                ins.add(new FrameNode(Opcodes.F_NEW, sdSlot + 1, new Object[]{
                    "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos",
                    Opcodes.INTEGER, "net/minecraft/server/level/ServerLevel", "xaero/pac/common/server/IServerData"
                }, 0, new Object[]{}));
                pipe.instructions.insert(st, ins);
                changed = true;
            }
        }
        MethodNode rdo = reqMethod(cn, "getResourcesDropOwner", "()Lnet/minecraft/world/entity/Entity;");
        MethodNode matches = hasMethod(cn, "oalgo$tickMatches", "(ILnet/minecraft/world/entity/Entity;)Z")
                ? reqMethod(cn, "oalgo$tickMatches", "(ILnet/minecraft/world/entity/Entity;)Z") : null;
        if (matches != null) {
            // An earlier version of this patch named a class that does not exist: the package is "world", not "level".
            boolean wrong = false;
            for (AbstractInsnNode n : matches.instructions) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("xaero/pac/common/server/level/ServerLevelHelper")) {
                    wrong = true;
                    if (!chk) mi.owner = "xaero/pac/common/server/world/ServerLevelHelper";
                }
            }
            bump(!wrong);
            changed |= wrong && !chk;
        } else {
            AbstractInsnNode gs = null, gt = null;
            for (AbstractInsnNode n = rdo.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("getServer")) gs = mi;
                if (n instanceof MethodInsnNode mi && mi.name.equals("getTickCount")) gt = mi;
            }
            if (gs == null || gt == null) throw new IllegalStateException("ServerCore.getResourcesDropOwner missing getServer/getTickCount");
            AbstractInsnNode jmp = nextReal(gt);
            if (!(jmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ)) {
                throw new IllegalStateException("ServerCore.getResourcesDropOwner expected IF_ICMPEQ");
            }
            bump(false);
            if (!chk) {
                rdo.instructions.remove(gs);
                rdo.instructions.set(gt, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$tickMatches", "(ILnet/minecraft/world/entity/Entity;)Z", false));
                ji.setOpcode(Opcodes.IFNE);
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$tickMatches", "(ILnet/minecraft/world/entity/Entity;)Z", null, null);
                LabelNode lFalse = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "xaero/pac/common/server/world/ServerLevelHelper", "getServer", "(Lnet/minecraft/world/entity/Entity;)Lnet/minecraft/server/MinecraftServer;", false));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/MinecraftServer", "getTickCount", "()I", false));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(lFalse);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{Opcodes.INTEGER, "net/minecraft/world/entity/Entity", "net/minecraft/server/MinecraftServer"}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);
                changed = true;
            }
        }
        return changed;
    }

    // 14. PlayerConfigIO.lambda$tryLoadingLastPermissionValues$0: guard separatorIndex == -1
    static boolean patchPlayerConfigIO(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "lambda$tryLoadingLastPermissionValues$0", "(Lxaero/pac/common/server/player/config/PlayerConfig;Ljava/lang/String;)V");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("indexOf")) {
                AbstractInsnNode st = nextReal(mi);
                AbstractInsnNode nxt = nextReal(st);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 3 && nextReal(v) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFGE) {
                    bump(true); return false;
                }
                if (st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ISTORE) {
                    bump(false);
                    if (!chk) {
                        LabelNode lOk = new LabelNode();
                        InsnList ins = new InsnList();
                        ins.add(new VarInsnNode(Opcodes.ILOAD, sv.var));
                        ins.add(new JumpInsnNode(Opcodes.IFGE, lOk));
                        ins.add(new InsnNode(Opcodes.RETURN));
                        ins.add(lOk);
                        ins.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, "xaero/pac/common/server/player/config/PlayerConfig", "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
                        m.instructions.insert(st, ins);
                        return true;
                    }
                    return false;
                }
            }
        }
        throw new IllegalStateException("PlayerConfigIO lambda missing indexOf");
    }

    // 15. ChunkProtection (3 fixes)
    static boolean patchChunkProtection(ClassNode cn, boolean chk) {
        boolean changed = false;
        // 15a. isAllowedStaticFakePlayerAction: replace diffX*diffX <= 1 && diffZ*diffZ <= 1 via oalgo$isNear(II)Z
        MethodNode fp = reqMethod(cn, "isAllowedStaticFakePlayerAction", "(Lxaero/pac/common/server/IServerData;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Z");
        if (hasMethod(cn, "oalgo$isNear", "(II)Z")) { bump(true); }
        else {
            List<AbstractInsnNode> imuls = new ArrayList<>();
            for (AbstractInsnNode n = fp.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IMUL) {
                    AbstractInsnNode a = prevReal(n), b = prevReal(prevReal(n));
                    AbstractInsnNode c1 = nextReal(n), jmp = nextReal(c1);
                    if (a instanceof VarInsnNode va && b instanceof VarInsnNode vb && va.var == vb.var
                            && c1 != null && c1.getOpcode() == Opcodes.ICONST_1 && jmp instanceof JumpInsnNode) {
                        imuls.add(n);
                    }
                }
            }
            if (imuls.size() != 2) throw new IllegalStateException("ChunkProtection.isAllowedStaticFakePlayerAction expected 2 diff*diff imuls, got " + imuls.size());
            bump(false);
            if (!chk) {
                for (AbstractInsnNode im : imuls) {
                    AbstractInsnNode a = prevReal(im);
                    AbstractInsnNode c1 = nextReal(im);
                    AbstractInsnNode jmp = nextReal(c1);
                    JumpInsnNode ji = (JumpInsnNode) jmp;
                    fp.instructions.remove(a);
                    fp.instructions.remove(c1);
                    // Wait: original is `diff * diff <= 1`: replaces `iload d; iload d; imul; iconst_1; if_icmpgt` with `iload d; invokestatic oalgo$absLe1(I)Z; ifeq`
                    fp.instructions.set(im, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$absLe1", "(I)Z", false));
                    if (ji.getOpcode() == Opcodes.IF_ICMPGT) ji.setOpcode(Opcodes.IFEQ);
                    else if (ji.getOpcode() == Opcodes.IF_ICMPLE) ji.setOpcode(Opcodes.IFNE);
                    else throw new IllegalStateException("Unexpected jump after diff*diff: " + ji.getOpcode());
                }
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$absLe1", "(I)Z", null, null);
                LabelNode lF = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                h.instructions.add(new InsnNode(Opcodes.ICONST_M1));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lF));
                h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lF));
                h.instructions.add(new InsnNode(Opcodes.ICONST_1));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                h.instructions.add(lF);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(Opcodes.ICONST_0));
                h.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(h);
                // sentinel
                MethodNode s = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isNear", "(II)Z", null, null);
                s.instructions.add(new InsnNode(Opcodes.ICONST_0)); s.instructions.add(new InsnNode(Opcodes.IRETURN));
                cn.methods.add(s);
                changed = true;
            }
        }
        // 15b. onEntityEnterChunk: reset ignoreChunkEnter = false in finally
        MethodNode ec = reqMethod(cn, "onEntityEnterChunk", "(Lxaero/pac/common/server/IServerData;Lnet/minecraft/world/entity/Entity;DDLnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/level/ChunkPos;)V");
        if (!ec.tryCatchBlocks.isEmpty()) { bump(true); }
        else {
            AbstractInsnNode setTrue = null, setFalse = null;
            for (AbstractInsnNode n = ec.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("ignoreChunkEnter")) {
                    AbstractInsnNode p = prevReal(fi);
                    if (p != null && p.getOpcode() == Opcodes.ICONST_1) setTrue = fi;
                    if (p != null && p.getOpcode() == Opcodes.ICONST_0) setFalse = fi;
                }
            }
            if (setTrue == null || setFalse == null) throw new IllegalStateException("ChunkProtection.onEntityEnterChunk missing ignoreChunkEnter");
            bump(false);
            if (!chk) {
                LabelNode lTry = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
                ec.instructions.insert(setTrue, lTry);
                ec.instructions.insert(setFalse, lEnd);
                ec.instructions.add(lCatch);
                ec.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                    cn.name, "xaero/pac/common/server/IServerData", "net/minecraft/world/entity/Entity",
                    Opcodes.DOUBLE, Opcodes.DOUBLE, "net/minecraft/world/level/ChunkPos", "net/minecraft/world/level/ChunkPos"
                }, 1, new Object[]{"java/lang/Throwable"}));
                ec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                ec.instructions.add(new InsnNode(Opcodes.ICONST_0));
                ec.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "ignoreChunkEnter", "Z"));
                ec.instructions.add(new InsnNode(Opcodes.ATHROW));
                ec.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, null));
                changed = true;
            }
        }
        // 15c. applyItemAccessCheck: null-safe accessor.getUUID()
        MethodNode ia = reqMethod(cn, "applyItemAccessCheck", "(Lxaero/pac/common/server/IServerData;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;)Z");
        if (hasMethod(cn, "oalgo$safeUUID", "(Lnet/minecraft/world/entity/Entity;)Ljava/util/UUID;")) { bump(true); }
        else {
            AbstractInsnNode gu = null;
            for (AbstractInsnNode n = ia.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/entity/Entity") && mi.name.equals("getUUID")) { gu = mi; break; }
            }
            if (gu == null) throw new IllegalStateException("ChunkProtection.applyItemAccessCheck missing accessor.getUUID()");
            bump(false);
            if (!chk) {
                ia.instructions.set(gu, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeUUID", "(Lnet/minecraft/world/entity/Entity;)Ljava/util/UUID;", false));
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeUUID", "(Lnet/minecraft/world/entity/Entity;)Ljava/util/UUID;", null, null);
                LabelNode lN = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lN));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getUUID", "()Ljava/util/UUID;", false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                h.instructions.add(lN);
                h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/entity/Entity"}, 0, new Object[]{}));
                h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
                changed = true;
            }
        }
        return changed;
    }

    // 16. RankPartyCommand.lambda$register$3: safe parseRank returning 0 on invalid rank
    static boolean patchRankPartyCommand(ClassNode cn, boolean chk) {
        MethodNode m = reqMethod(cn, "lambda$register$3", "(Lcom/mojang/brigadier/context/CommandContext;)I");
        if (hasMethod(cn, "oalgo$parseRank", "(Ljava/lang/String;)Lxaero/pac/common/parties/party/member/PartyMemberRank;")) {
            bump(true); return false;
        }
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("xaero/pac/common/parties/party/member/PartyMemberRank") && mi.name.equals("valueOf")) {
                AbstractInsnNode st = nextReal(mi);
                if (!(st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE)) throw new IllegalStateException("RankPartyCommand expected ASTORE after valueOf");
                bump(false);
                if (!chk) {
                    m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$parseRank", "(Ljava/lang/String;)Lxaero/pac/common/parties/party/member/PartyMemberRank;", false));
                    LabelNode lNull = new LabelNode();
                    InsnList guard = new InsnList();
                    guard.add(new VarInsnNode(Opcodes.ALOAD, sv.var));
                    guard.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                    m.instructions.insert(st, guard);
                    m.instructions.add(lNull);
                    m.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/mojang/brigadier/context/CommandContext"}, 0, new Object[]{}));
                    m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/brigadier/context/CommandContext", "getSource", "()Ljava/lang/Object;", false));
                    m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/commands/CommandSourceStack"));
                    m.instructions.add(new LdcInsnNode("Invalid party member rank."));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/Component", "literal", "(Ljava/lang/String;)Lnet/minecraft/network/chat/MutableComponent;", true));
                    m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/commands/CommandSourceStack", "sendFailure", "(Lnet/minecraft/network/chat/Component;)V", false));
                    m.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    m.instructions.add(new InsnNode(Opcodes.IRETURN));

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$parseRank", "(Ljava/lang/String;)Lxaero/pac/common/parties/party/member/PartyMemberRank;", null, null);
                    LabelNode lT = new LabelNode(), lE = new LabelNode(), lC = new LabelNode();
                    h.instructions.add(lT);
                    h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "xaero/pac/common/parties/party/member/PartyMemberRank", "valueOf", "(Ljava/lang/String;)Lxaero/pac/common/parties/party/member/PartyMemberRank;", false));
                    h.instructions.add(lE);
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.instructions.add(lC);
                    h.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/String"}, 1, new Object[]{"java/lang/IllegalArgumentException"}));
                    h.instructions.add(new InsnNode(Opcodes.POP));
                    h.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
                    h.instructions.add(new InsnNode(Opcodes.ARETURN));
                    h.tryCatchBlocks.add(new TryCatchBlockNode(lT, lE, lC, "java/lang/IllegalArgumentException"));
                    cn.methods.add(h);
                    return true;
                }
                return false;
            }
        }
        throw new IllegalStateException("RankPartyCommand missing PartyMemberRank.valueOf");
    }

    static boolean dispatch(ClassNode cn, boolean chk) {
        return switch (cn.name) {
            case "xaero/pac/common/server/parties/party/io/serialization/snapshot/PartySnapshotConverter" -> patchPartySnapshotConverter(cn, chk);
            case "xaero/pac/common/server/parties/system/api/IPlayerPartySystemRegisterAPI" -> patchRegisterAPI(cn, chk);
            case "xaero/pac/common/event/CommonEvents" -> patchCommonEvents(cn, chk);
            case "xaero/pac/common/mixin/optifine/breaks/MixinNeoForgeMob" -> patchOptiMixinMob(cn, chk);
            case "xaero/pac/common/packet/config/ServerboundPlayerConfigOptionValuePacket$ServerHandler" -> patchServerboundConfigOpt(cn, chk);
            case "xaero/pac/common/server/player/config/PlayerConfig" -> patchPlayerConfig(cn, chk);
            case "xaero/pac/common/packet/payload/PacketPayloadCodec" -> patchPacketPayloadCodec(cn, chk);
            case "xaero/pac/common/packet/parties/ClientboundPartyPlayerPacket$ClientHandler" -> patchClientboundPartyPlayer(cn, chk);
            case "xaero/pac/common/server/claims/sync/player/ClaimsManagerPlayerSubClaimPropertiesSync" -> patchSyncFinished(cn, new String[]{"currentSubConfigIterator"}, chk);
            case "xaero/pac/common/server/claims/sync/player/ClaimsManagerPlayerAnchorsSync" -> patchSyncFinished(cn, new String[]{"dimensionClaimsIterator", "currentAnchorIterator"}, chk);
            case "xaero/pac/common/server/parties/party/ServerParty" -> patchServerParty(cn, chk);
            case "xaero/pac/common/server/parties/party/sync/PartySynchronizer" -> patchPartySynchronizer(cn, chk);
            case "xaero/pac/common/server/core/ServerCore" -> patchServerCoreClean(cn, chk);
            case "xaero/pac/common/server/player/config/io/PlayerConfigIO" -> patchPlayerConfigIO(cn, chk);
            case "xaero/pac/common/server/claims/protection/ChunkProtection" -> patchChunkProtection(cn, chk);
            case "xaero/pac/common/server/parties/command/RankPartyCommand" -> patchRankPartyCommand(cn, chk);
            default -> throw new IllegalStateException("Unexpected class " + cn.name);
        };
    }

    public static void main(String[] args) throws Exception {
        boolean chk = args[0].equals("check");
        Path work = Path.of(args[1]);
        int count = Integer.parseInt(args[2]);
        for (int i = 0; i < count; i++) {
            ClassNode cn = readClass(Files.readAllBytes(work.resolve("in_" + i + ".class")));
            boolean changed = dispatch(cn, chk);
            if (!chk && changed) Files.write(work.resolve("out_" + i + ".class"), writeAndVerify(cn));
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def _build_helper(work: Path, asm_dir: str | None) -> tuple[str, Path]:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    src = work / "PatchSlice32OPAC.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    subprocess.check_call([find_java_tool("javac"), "-cp", cp, str(src)], cwd=work)
    return f"{work}{os.pathsep}{cp}", Path(find_java_tool("java"))


def _rewrite_jar(jar_path: Path, repl: dict[str, bytes]) -> None:
    with tempfile.TemporaryDirectory(prefix="opac_rw_") as td:
        tmp = Path(td) / jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if name in seen:
                    continue
                seen.add(name)
                data = repl.get(name, zin.read(name))
                ctype = zipfile.ZIP_STORED if (name.startswith("META-INF/jarjar/") and name.endswith(".jar")) else info.compress_type
                ni = zipfile.ZipInfo(name, date_time=info.date_time)
                ni.compress_type = ctype
                ni.external_attr = info.external_attr
                zout.writestr(ni, data)
        shutil.move(str(tmp), str(jar_path))


def _bad_jij(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        return [i.filename for i in z.infolist() if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED]


def run_patch(jar_path: Path, check_only: bool, asm_dir: str | None) -> tuple[int, int]:
    with tempfile.TemporaryDirectory(prefix="s32_opac_") as td:
        work = Path(td)
        cp, java = _build_helper(work, asm_dir)
        with zipfile.ZipFile(jar_path, "r") as z:
            for i, entry in enumerate(TARGETS):
                (work / f"in_{i}.class").write_bytes(z.read(entry))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", cp, "PatchSlice32OPAC", mode, str(work), str(len(TARGETS))], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchSlice32OPAC failed (rc={r.returncode}):\n{r.stdout}\n{r.stderr}")
        p = a = -1
        for line in r.stdout.splitlines():
            if line.startswith("RESULT "):
                kv = dict(x.split("=") for x in line.split()[1:])
                p, a = int(kv["pending"]), int(kv["already"])
        if p < 0:
            raise RuntimeError(f"Missing RESULT: {r.stdout}")
        if not check_only and p > 0:
            repl = {entry: (work / f"out_{i}.class").read_bytes() for i, entry in enumerate(TARGETS) if (work / f"out_{i}.class").exists()}
            _rewrite_jar(jar_path, repl)
        return p, a


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="s32_opac_st_") as td:
        t = Path(td)
        a = t / "a.jar"
        b = t / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg_p, neg_a = run_patch(a, True, asm_dir)
        run_patch(a, False, asm_dir)
        sha1 = sha256_file(a)
        run_patch(a, False, asm_dir)
        sha2 = sha256_file(a)
        run_patch(b, False, asm_dir)
        shab = sha256_file(b)
        chk_p, chk_a = run_patch(a, True, asm_dir)
        tz = verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as z:
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
        bj = _bad_jij(a)
        ok = (neg_p > 0) and (sha1 == sha2) and (sha1 == shab) and (chk_p == 0) and (tz is None) and (dups == 0) and (not bj)
        print(f"SELF_TEST[opac] IDEM={sha1 == sha2} DET={sha1 == shab} NEG={neg_p > 0} (neg_p={neg_p}, neg_a={neg_a}, post_p={chk_p}, post_a={chk_a}) testzip={tz} dups={dups} bad_jij={bj} sha256={sha1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.target)
    if args.self_test:
        return self_test(jar, args.asm_dir)
    if args.check:
        p, a = run_patch(jar, True, args.asm_dir)
        print(f"{'ALREADY_PATCHED' if p == 0 else 'NEEDS_PATCH'} {jar.name} (pending={p}, already={a})")
        return 0 if p == 0 else 1
    p, a = run_patch(jar, False, args.asm_dir)
    print(f"APPLIED {jar.name} pending={p} already={a} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
