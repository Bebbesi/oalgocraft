#!/usr/bin/env python3
"""p3t fix: Guard Moonlight clientbound login payloads against null client player (Dedicated-Server-safe) in MC 26.4.

Root cause (v3 client boot run12 on nerv + Dedicated Server v1.0.16 boot 2026-12-22):
  1. In NeoForge `26.4.0.32-beta`, `ClientPayloadContext.player()` throws
     `UnsupportedOperationException: Cannot retrieve the client player during the configuration phase.`
     whenever `Minecraft.getInstance().player` is null (e.g., when serverbound login/datapack-sync
     payloads arrive before `ClientboundLoginPacket` finishes creating `LocalPlayer`).
     Both `moonlight:s2c_finalize_fluids` (`ClientBoundFinalizeFluidsMessage.handle`) and
     `moonlight:s2c_sync_world_data` (`ClientBoundSyncWorldDataMessage.handle`) in
     `Supplementaries-Suite-26.4.jar` unconditionally call `ctx.getPlayer().level()`, failing during
     early login/configuration sync, and `GlobeData.onReassigned(Level)` unconditionally dereferences
     `level.isClientSide()`.
  2. Placing `Minecraft` / `ClientLevel` / `ClientPacketListener` fallback bytecode directly inside
     `ClientBoundFinalizeFluidsMessage` or `ClientBoundSyncWorldDataMessage` causes Dedicated Server
     class verification to throw `NoClassDefFoundError: net/minecraft/client/multiplayer/ClientLevel`
     during `ModNetworking.registerMessages` (`RegisterPayloadHandlersEvent`).

Fix (idempotent, deterministic, OW2 ASM 9.x, Dedicated-Server-safe):
  1. Emit a dedicated client-only helper class
     `net/mehvahdjukaar/moonlight/core/network/OalgoClientLoginHelper` containing
     `getRegistryAccess() -> RegistryAccess` and `getClientLevel() -> Level` (all `Minecraft` /
     `ClientLevel` / `ClientPacketListener` references isolated solely in this class, which is
     never loaded on Dedicated Server).
  2. `net/mehvahdjukaar/moonlight/core/network/ClientBoundFinalizeFluidsMessage`:
     private static `oalgo$getRegistryAccess(Message$Context)` tries `ctx.getPlayer().level().registryAccess()`,
     catches `UnsupportedOperationException`, and delegates to `OalgoClientLoginHelper.getRegistryAccess()`.
     Zero `net/minecraft/client/**` references remain in this class.
  3. `net/mehvahdjukaar/moonlight/core/network/ClientBoundSyncWorldDataMessage`:
     private static `oalgo$getClientLevel(Message$Context)` tries `ctx.getPlayer().level()`,
     catches `UnsupportedOperationException`, and delegates to `OalgoClientLoginHelper.getClientLevel()`.
     Zero `net/minecraft/client/**` references remain in this class.
  4. `net/mehvahdjukaar/supplementaries/common/misc/globe/GlobeData`:
     null-guard `level` at the start of `onReassigned(Level)` before calling `level.isClientSide()`.
  Supports both fresh unpatched JARs and idempotent upgrade from PR #228-patched JARs, enforces
  strict bytecode preconditions (exit code 2 on mismatch) + zero `net/minecraft/client/` assertion
  on all 3 shared classes, validates every class with `CheckClassAdapter` + `BasicVerifier`, strips
  JAR signatures, and preserves all `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_moonlight_login_payloads_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_moonlight_login_payloads_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

HELPER = "PatchMoonlightLoginPayloads"
TARGETS = (
    "net/mehvahdjukaar/moonlight/core/network/ClientBoundFinalizeFluidsMessage",
    "net/mehvahdjukaar/moonlight/core/network/ClientBoundSyncWorldDataMessage",
    "net/mehvahdjukaar/supplementaries/common/misc/globe/GlobeData",
)
MARKERS = {t + ".class" for t in TARGETS}
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMoonlightLoginPayloads {
    static final String FLUIDS_MSG = "net/mehvahdjukaar/moonlight/core/network/ClientBoundFinalizeFluidsMessage";
    static final String WORLD_MSG = "net/mehvahdjukaar/moonlight/core/network/ClientBoundSyncWorldDataMessage";
    static final String GLOBE_DATA = "net/mehvahdjukaar/supplementaries/common/misc/globe/GlobeData";
    static final String CLIENT_HELPER = "net/mehvahdjukaar/moonlight/core/network/OalgoClientLoginHelper";

    static final String CTX = "net/mehvahdjukaar/moonlight/api/platform/network/Message$Context";
    static final String PLAYER = "net/minecraft/world/entity/player/Player";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String FROZEN_REG_ACCESS = "net/minecraft/core/RegistryAccess$Frozen";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String CONN = "net/minecraft/client/multiplayer/ClientPacketListener";
    static final String UOE = "java/lang/UnsupportedOperationException";
    static final String OBJECTS = "java/util/Objects";

    static final String SF_INTERNAL = "net/mehvahdjukaar/moonlight/core/fluid/SoftFluidInternal";
    static final String SF_COLORS = "net/mehvahdjukaar/moonlight/api/fluids/client/SoftFluidColors";
    static final String HOLDER_REF = "net/mehvahdjukaar/moonlight/api/misc/HolderRef";
    static final String GLOBE_MGR = "net/mehvahdjukaar/supplementaries/client/GlobeManager";

    static final String HANDLE_DESC = "(L" + CTX + ";)V";
    static final String GET_REG_NAME = "oalgo$getRegistryAccess";
    static final String GET_REG_DESC = "(L" + CTX + ";)L" + REG_ACCESS + ";";
    static final String GET_LVL_NAME = "oalgo$getClientLevel";
    static final String GET_LVL_DESC = "(L" + CTX + ";)L" + LEVEL + ";";

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n != null ? n.getNext() : null;
        while (p != null && p.getOpcode() < 0) p = p.getNext();
        return p;
    }

    static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == var;
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static MethodNode findMethod(ClassNode c, String name, String desc) {
        for (MethodNode m : c.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean callsHelper(MethodNode m, String helperMethod, String helperDesc) {
        if (m == null) return false;
        boolean found = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethod(n, Opcodes.INVOKESTATIC, CLIENT_HELPER, helperMethod, helperDesc)) {
                found = true;
            }
            if (n instanceof MethodInsnNode mi && mi.owner.startsWith("net/minecraft/client/")) return false;
            if (n instanceof FieldInsnNode fi && (fi.owner.startsWith("net/minecraft/client/") || fi.desc.contains("net/minecraft/client/"))) return false;
        }
        return found;
    }

    static byte[] buildClientHelperClass() throws Exception {
        ClassNode c = new ClassNode();
        c.version = Opcodes.V21;
        c.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        c.name = CLIENT_HELPER;
        c.superName = "java/lang/Object";

        // private OalgoClientLoginHelper() {}
        MethodNode ctor = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        c.methods.add(ctor);

        // public static RegistryAccess getRegistryAccess()
        MethodNode getReg = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getRegistryAccess", "()L" + REG_ACCESS + ";", null, null);
        LabelNode rConn = new LabelNode();
        LabelNode rNull = new LabelNode();
        InsnList ri = getReg.instructions;
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new JumpInsnNode(Opcodes.IFNULL, rNull));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new JumpInsnNode(Opcodes.IFNULL, rConn));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "registryAccess", "()L" + REG_ACCESS + ";", false));
        ri.add(new InsnNode(Opcodes.ARETURN));
        ri.add(rConn);
        ri.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{MC}, 0, new Object[0]));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "getConnection", "()L" + CONN + ";", false));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new JumpInsnNode(Opcodes.IFNULL, rNull));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN, "registryAccess", "()L" + FROZEN_REG_ACCESS + ";", false));
        ri.add(new InsnNode(Opcodes.ARETURN));
        ri.add(rNull);
        ri.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new InsnNode(Opcodes.ARETURN));
        c.methods.add(getReg);

        // public static Level getClientLevel()
        MethodNode getLvl = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "getClientLevel", "()L" + LEVEL + ";", null, null);
        LabelNode lNull = new LabelNode();
        InsnList li = getLvl.instructions;
        li.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        li.add(new VarInsnNode(Opcodes.ASTORE, 0));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        li.add(new VarInsnNode(Opcodes.ALOAD, 0));
        li.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "level", "L" + CLIENT_LEVEL + ";"));
        li.add(new InsnNode(Opcodes.ARETURN));
        li.add(lNull);
        li.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
        li.add(new InsnNode(Opcodes.ACONST_NULL));
        li.add(new InsnNode(Opcodes.ARETURN));
        c.methods.add(getLvl);

        return verifyAndWrite(c, false);
    }

    static MethodNode buildGetRegistryAccess() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, GET_REG_NAME, GET_REG_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lFallback = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE));

        InsnList ins = m.instructions;
        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CTX, "getPlayer", "()L" + PLAYER + ";", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "registryAccess", "()L" + REG_ACCESS + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lTryEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 0, new Object[0]));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lFallback));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 1, new Object[]{UOE}));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lFallback);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 0, new Object[0]));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_HELPER, "getRegistryAccess", "()L" + REG_ACCESS + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static MethodNode buildGetClientLevel() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, GET_LVL_NAME, GET_LVL_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lFallback = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE));

        InsnList ins = m.instructions;
        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CTX, "getPlayer", "()L" + PLAYER + ";", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lTryEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(lTryEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 0, new Object[0]));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lFallback));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 1, new Object[]{UOE}));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lFallback);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 0, new Object[0]));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CLIENT_HELPER, "getClientLevel", "()L" + LEVEL + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static boolean patchFinalizeFluids(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("handle") || !m.desc.equals(HANDLE_DESC)) continue;
            List<AbstractInsnNode> r = realInsns(m.instructions);
            boolean patchedHandle = r.size() == 12
                    && isVar(r.get(0), Opcodes.ALOAD, 1)
                    && isMethod(r.get(1), Opcodes.INVOKESTATIC, FLUIDS_MSG, GET_REG_NAME, GET_REG_DESC)
                    && isVar(r.get(2), Opcodes.ASTORE, 2)
                    && isVar(r.get(3), Opcodes.ALOAD, 2)
                    && r.get(4).getOpcode() == Opcodes.IFNONNULL
                    && r.get(5).getOpcode() == Opcodes.RETURN
                    && isVar(r.get(6), Opcodes.ALOAD, 2)
                    && isMethod(r.get(7), Opcodes.INVOKESTATIC, SF_INTERNAL, "postInitClient", "(L" + REG_ACCESS + ";)V")
                    && isVar(r.get(8), Opcodes.ALOAD, 2)
                    && isMethod(r.get(9), Opcodes.INVOKESTATIC, SF_COLORS, "onFluidsSynced", "(L" + REG_ACCESS + ";)V")
                    && isMethod(r.get(10), Opcodes.INVOKESTATIC, HOLDER_REF, "clearCache", "()V")
                    && r.get(11).getOpcode() == Opcodes.RETURN;
            if (patchedHandle) {
                MethodNode existing = findMethod(c, GET_REG_NAME, GET_REG_DESC);
                if (existing == null) {
                    throw new IllegalStateException("patched handle without helper in " + c.name);
                }
                if (callsHelper(existing, "getRegistryAccess", "()L" + REG_ACCESS + ";")) {
                    return false;
                }
                // Upgrade from PR #228 (inline client refs) to Dedicated-Server-safe delegation
                c.methods.remove(existing);
                c.methods.add(buildGetRegistryAccess());
                return true;
            }
            boolean unpatched = r.size() == 13
                    && isVar(r.get(0), Opcodes.ALOAD, 1)
                    && isMethod(r.get(1), Opcodes.INVOKEINTERFACE, CTX, "getPlayer", "()L" + PLAYER + ";")
                    && isMethod(r.get(2), Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";")
                    && isMethod(r.get(3), Opcodes.INVOKESTATIC, OBJECTS, "requireNonNull", "(Ljava/lang/Object;)Ljava/lang/Object;")
                    && r.get(4) instanceof TypeInsnNode t4 && t4.getOpcode() == Opcodes.CHECKCAST && t4.desc.equals(LEVEL)
                    && isMethod(r.get(5), Opcodes.INVOKEVIRTUAL, LEVEL, "registryAccess", "()L" + REG_ACCESS + ";")
                    && isVar(r.get(6), Opcodes.ASTORE, 2)
                    && isVar(r.get(7), Opcodes.ALOAD, 2)
                    && isMethod(r.get(8), Opcodes.INVOKESTATIC, SF_INTERNAL, "postInitClient", "(L" + REG_ACCESS + ";)V")
                    && isVar(r.get(9), Opcodes.ALOAD, 2)
                    && isMethod(r.get(10), Opcodes.INVOKESTATIC, SF_COLORS, "onFluidsSynced", "(L" + REG_ACCESS + ";)V")
                    && isMethod(r.get(11), Opcodes.INVOKESTATIC, HOLDER_REF, "clearCache", "()V")
                    && r.get(12).getOpcode() == Opcodes.RETURN;
            if (!unpatched) {
                throw new IllegalStateException("unexpected bytecode in " + c.name + ".handle (len=" + r.size() + ")");
            }
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode lRun = new LabelNode();
            InsnList ins = m.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FLUIDS_MSG, GET_REG_NAME, GET_REG_DESC, false));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lRun));
            ins.add(new InsnNode(Opcodes.RETURN));
            ins.add(lRun);
            ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{FLUIDS_MSG, CTX, REG_ACCESS}, 0, new Object[0]));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SF_INTERNAL, "postInitClient", "(L" + REG_ACCESS + ";)V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SF_COLORS, "onFluidsSynced", "(L" + REG_ACCESS + ";)V", false));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER_REF, "clearCache", "()V", false));
            ins.add(new InsnNode(Opcodes.RETURN));
            MethodNode existing = findMethod(c, GET_REG_NAME, GET_REG_DESC);
            if (existing != null) c.methods.remove(existing);
            c.methods.add(buildGetRegistryAccess());
            return true;
        }
        throw new IllegalStateException("missing handle in " + c.name);
    }

    static boolean patchSyncWorldData(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("handle") || !m.desc.equals(HANDLE_DESC)) continue;
            int replaced = 0;
            int already = 0;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (isMethod(n, Opcodes.INVOKESTATIC, WORLD_MSG, GET_LVL_NAME, GET_LVL_DESC)) {
                    already++;
                    continue;
                }
                if (isVar(n, Opcodes.ALOAD, 1)) {
                    AbstractInsnNode n1 = nextReal(n);
                    AbstractInsnNode n2 = nextReal(n1);
                    if (isMethod(n1, Opcodes.INVOKEINTERFACE, CTX, "getPlayer", "()L" + PLAYER + ";")
                            && isMethod(n2, Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + LEVEL + ";")) {
                        m.instructions.insertBefore(n1, new MethodInsnNode(Opcodes.INVOKESTATIC, WORLD_MSG, GET_LVL_NAME, GET_LVL_DESC, false));
                        m.instructions.remove(n1);
                        m.instructions.remove(n2);
                        replaced++;
                    }
                }
            }
            if (replaced + already != 1) {
                throw new IllegalStateException("expected exactly 1 getPlayer().level() site in " + c.name + ".handle, replaced=" + replaced + " already=" + already);
            }
            MethodNode existing = findMethod(c, GET_LVL_NAME, GET_LVL_DESC);
            if (replaced > 0) {
                if (existing != null) c.methods.remove(existing);
                c.methods.add(buildGetClientLevel());
                return true;
            }
            if (existing == null) {
                throw new IllegalStateException("patched handle without helper in " + c.name);
            }
            if (callsHelper(existing, "getClientLevel", "()L" + LEVEL + ";")) {
                return false;
            }
            // Upgrade from PR #228 (inline client refs) to Dedicated-Server-safe delegation
            c.methods.remove(existing);
            c.methods.add(buildGetClientLevel());
            return true;
        }
        throw new IllegalStateException("missing handle in " + c.name);
    }

    static boolean patchGlobeData(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("onReassigned") || !m.desc.equals("(L" + LEVEL + ";)V")) continue;
            List<AbstractInsnNode> r = realInsns(m.instructions);
            boolean patched = r.size() == 7
                    && isVar(r.get(0), Opcodes.ALOAD, 1)
                    && r.get(1).getOpcode() == Opcodes.IFNULL
                    && isVar(r.get(2), Opcodes.ALOAD, 1)
                    && isMethod(r.get(3), Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z")
                    && r.get(4).getOpcode() == Opcodes.IFEQ
                    && isMethod(r.get(5), Opcodes.INVOKESTATIC, GLOBE_MGR, "refreshTextures", "()V")
                    && r.get(6).getOpcode() == Opcodes.RETURN;
            if (patched) return false;
            boolean unpatched = r.size() == 5
                    && isVar(r.get(0), Opcodes.ALOAD, 1)
                    && isMethod(r.get(1), Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z")
                    && r.get(2).getOpcode() == Opcodes.IFEQ
                    && isMethod(r.get(3), Opcodes.INVOKESTATIC, GLOBE_MGR, "refreshTextures", "()V")
                    && r.get(4).getOpcode() == Opcodes.RETURN;
            if (!unpatched) {
                throw new IllegalStateException("unexpected bytecode in " + c.name + ".onReassigned (len=" + r.size() + ")");
            }
            m.instructions.clear();
            m.tryCatchBlocks.clear();
            m.localVariables = null;
            LabelNode lRet = new LabelNode();
            InsnList ins = m.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GLOBE_MGR, "refreshTextures", "()V", false));
            ins.add(lRet);
            ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{GLOBE_DATA, LEVEL}, 0, new Object[0]));
            ins.add(new InsnNode(Opcodes.RETURN));
            return true;
        }
        throw new IllegalStateException("missing onReassigned in " + c.name);
    }

    static boolean containsAscii(byte[] haystack, String needle) {
        byte[] nb = needle.getBytes(StandardCharsets.UTF_8);
        outer:
        for (int i = 0; i <= haystack.length - nb.length; i++) {
            for (int j = 0; j < nb.length; j++) {
                if (haystack[i + j] != nb[j]) continue outer;
            }
            return true;
        }
        return false;
    }

    static byte[] verifyAndWrite(ClassNode c, boolean forbidClientRefs) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        c.accept(cw);
        byte[] out = cw.toByteArray();
        if (forbidClientRefs && containsAscii(out, "net/minecraft/client/")) {
            throw new IllegalStateException("Dedicated-Server safety violation: client class reference in " + c.name);
        }
        ClassNode checked = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checked, true), 0);
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(checked.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        List<String> targets = List.of(FLUIDS_MSG, WORLD_MSG, GLOBE_DATA);
        TreeMap<String, byte[]> changed = new TreeMap<>();
        byte[] helperBytes = buildClientHelperClass();
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : targets) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) {
                    throw new IllegalStateException("missing expected target class " + cn + ".class in " + args[0]);
                }
                byte[] raw = z.getInputStream(en).readAllBytes();
                ClassNode c = new ClassNode();
                new ClassReader(raw).accept(c, ClassReader.EXPAND_FRAMES);
                boolean mod = switch (cn) {
                    case FLUIDS_MSG -> patchFinalizeFluids(c);
                    case WORLD_MSG -> patchSyncWorldData(c);
                    case GLOBE_DATA -> patchGlobeData(c);
                    default -> throw new IllegalStateException("unexpected target " + cn);
                };
                if (!mod) {
                    if (containsAscii(raw, "net/minecraft/client/")) {
                        throw new IllegalStateException("existing " + cn + " still contains net/minecraft/client/ refs");
                    }
                    continue;
                }
                changed.put(cn + ".class", verifyAndWrite(c, true));
            }
            String helperEntry = CLIENT_HELPER + ".class";
            ZipEntry he = z.getEntry(helperEntry);
            if (he == null || !Arrays.equals(z.getInputStream(he).readAllBytes(), helperBytes)) {
                changed.put(helperEntry, helperBytes);
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
    }
}
"""


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    jars[prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([java_tool("javac"), "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return not MARKERS.isdisjoint(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
            for name in sorted(replace):
                if name not in seen:
                    put(name, replace[name], ENTRY_TIME, 0, False)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True)
    if res.returncode != 0:
        detail = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
        raise RuntimeError(f"{HELPER} failed on {jar}: {detail}")
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es))")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Supplementaries/Moonlight jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_moonlight_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
