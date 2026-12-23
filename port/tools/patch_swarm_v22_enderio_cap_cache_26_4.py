#!/usr/bin/env python3
"""
v22 P0 dedicated-server crash fix for EnderIO-Suite-26.4.jar:
`IllegalStateException: Do not call getCapability on an invalid cache or from the invalidation listener!`

Root cause (caught in live Superflat Tech Lab, crash-2026-12-23_20.33.03-server.txt):
  NeoForge 26.4's `BlockCapabilityCache` permanently sets `canQuery = false` when an
  invalidation fires while its `isValid` supplier (`() -> !this.isRemoved()`) returns
  `false` (e.g., when breaking/replacing/unloading a Capacitor Bank, Solar Panel, or
  Conduit Bundle). Subsequent calls to `BlockCapabilityCache.getCapability()` throw
  `IllegalStateException` and crash the server tick loop:
    BlockCapabilityCache.getCapability (BlockCapabilityCache.java:139)
    <- CapacitorBankBlockEntity.getValidPushTargets (CapacitorBankBlockEntity.java:185)
    <- CapacitorBankNetwork.distributeEnergy (CapacitorBankNetwork.java:262)

Fix (idempotent, deterministic, 4 classes — ALL BlockCapabilityCache users in EnderIO-Suite):
  1. `CapacitorBankBlockEntity.getValidPushTargets()`:
     - Early-return `Set.of()` if `this.isRemoved() || !(this.level instanceof ServerLevel)`.
     - Route `BlockCapabilityCache.getCapability()` through `oalgo$safeGetCapability(cache, energyStorageCaches, side)`,
       catching `IllegalStateException`, evicting the stale cache entry so next tick rebuilds cleanly, and returning `null`.
  2. `SolarPanelBlockEntity.getValidPushTargets()` (preserving existing `oalgo$getSolarSoul`):
     - Same `isRemoved() || !(level instanceof ServerLevel)` guard + `oalgo$safeGetCapability(cache, energyHandlerCaches, side)`.
  3. `ConduitBundleBlockEntity$NeighboringCapabilityCaches.getCapability(...)`:
     - Early-return `null` if `this$0.isRemoved()`.
     - Route `BlockCapabilityCache.getCapability()` through `oalgo$safeGetCapability(cache, contextMap, context)`.
  4. `EnderBlockEntity.{getSelfCapability,getNeighbouringCapability}`:
     - Early-return `null` if `this.isRemoved()`.
     - Route both `BlockCapabilityCache.getCapability()` calls through `oalgo$safeGetCapability(cache)`.

All transforms use ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit
FrameNodes only (BasicVerifier-checked before writing).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGET_JAR = "EnderIO-Suite-26.4.jar"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchEnderIoCapCache {
    static final String CAP_BANK_ENTRY =
            "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankBlockEntity.class";
    static final String CAP_BANK_OWNER =
            "com/enderio/enderio/content/machines/capacitor_bank/CapacitorBankBlockEntity";
    static final String SOLAR_ENTRY =
            "com/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity.class";
    static final String SOLAR_OWNER =
            "com/enderio/enderio/content/machines/solar_panel/SolarPanelBlockEntity";
    static final String CONDUIT_ENTRY =
            "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity$NeighboringCapabilityCaches.class";
    static final String CONDUIT_OWNER =
            "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity$NeighboringCapabilityCaches";
    static final String CONDUIT_OUTER =
            "com/enderio/enderio/content/conduits/bundle/ConduitBundleBlockEntity";
    static final String ENDER_BE_ENTRY =
            "com/enderio/core/common/blockentity/EnderBlockEntity.class";
    static final String ENDER_BE_OWNER =
            "com/enderio/core/common/blockentity/EnderBlockEntity";

    static final String CAP_CACHE = "net/neoforged/neoforge/capabilities/BlockCapabilityCache";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String LEVEL_DESC = "Lnet/minecraft/world/level/Level;";
    static final String MAP_DESC = "Ljava/util/Map;";
    static final String ISE = "java/lang/IllegalStateException";

    static final String HELPER_NAME = "oalgo$safeGetCapability";
    static final String HELPER_MAP_DESC = "(L" + CAP_CACHE + ";Ljava/util/Map;Ljava/lang/Object;)Ljava/lang/Object;";
    static final String HELPER_SIMPLE_DESC = "(L" + CAP_CACHE + ";)Ljava/lang/Object;";

    static final String PUSH_TARGETS_NAME = "getValidPushTargets";
    static final String PUSH_TARGETS_DESC = "()Ljava/util/Set;";
    static final String CONDUIT_GET_CAP_NAME = "getCapability";
    static final String CONDUIT_GET_CAP_DESC =
            "(Lnet/neoforged/neoforge/capabilities/BlockCapability;Lnet/minecraft/core/Direction;Ljava/lang/Object;)Ljava/lang/Object;";
    static final String SELF_CAP_NAME = "getSelfCapability";
    static final String NEIGHBOUR_CAP_NAME = "getNeighbouringCapability";
    static final String BE_CAP_DESC =
            "(Lnet/neoforged/neoforge/capabilities/BlockCapability;Lnet/minecraft/core/Direction;)Ljava/lang/Object;";

    static AbstractInsnNode firstReal(MethodNode m) {
        AbstractInsnNode cur = m.instructions.getFirst();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur.getType() == AbstractInsnNode.LABEL
                || cur.getType() == AbstractInsnNode.LINE
                || cur.getType() == AbstractInsnNode.FRAME)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static int countRawGetCapCalls(MethodNode m) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CAP_CACHE) && mi.name.equals("getCapability")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                count++;
            }
        }
        return count;
    }

    static int countHelperCalls(MethodNode m, String owner, String desc) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(owner) && mi.name.equals(HELPER_NAME) && mi.desc.equals(desc)) {
                count++;
            }
        }
        return count;
    }

    static boolean hasIsRemovedHeadGuard(MethodNode m, String targetOwner, boolean viaThis0) {
        AbstractInsnNode cur = firstReal(m);
        if (!(cur instanceof VarInsnNode v0) || v0.getOpcode() != Opcodes.ALOAD || v0.var != 0) return false;
        cur = nextReal(cur);
        if (viaThis0) {
            if (!(cur instanceof FieldInsnNode fi) || fi.getOpcode() != Opcodes.GETFIELD
                    || !fi.name.equals("this$0")) return false;
            cur = nextReal(cur);
        }
        return cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals(targetOwner) && mi.name.equals("isRemoved") && mi.desc.equals("()Z");
    }

    static MethodNode buildMapHelper() {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_MAP_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNull = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));

        InsnList ins = h.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
        ins.add(lTryEnd);
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{ISE}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));

        h.maxStack = 2;
        h.maxLocals = 3;
        return h;
    }

    static MethodNode buildSimpleHelper() {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_SIMPLE_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNull = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, ISE));

        InsnList ins = h.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_CACHE, "getCapability", "()Ljava/lang/Object;", false));
        ins.add(lTryEnd);
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{ISE}));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new InsnNode(Opcodes.ARETURN));

        h.maxStack = 1;
        h.maxLocals = 1;
        return h;
    }

    static boolean checkPushTargetClass(ClassNode cn, String owner) {
        MethodNode m = findMethod(cn, PUSH_TARGETS_NAME, PUSH_TARGETS_DESC);
        if (m == null) {
            System.err.println("ERROR: missing " + PUSH_TARGETS_NAME + " in " + owner);
            System.exit(2);
        }
        boolean hasHead = hasIsRemovedHeadGuard(m, owner, false);
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_MAP_DESC) != null;
        int raw = countRawGetCapCalls(m);
        int patched = countHelperCalls(m, owner, HELPER_MAP_DESC);
        if (hasHead && hasHelper && raw == 0 && patched == 1) return true;
        if (!hasHead && !hasHelper && raw == 1 && patched == 0) return false;
        System.err.println("ERROR: unexpected state in " + owner + ".getValidPushTargets"
                + " (head=" + hasHead + " helper=" + hasHelper + " raw=" + raw + " patched=" + patched + ")");
        System.exit(2);
        return false;
    }

    static void patchPushTargetClass(ClassNode cn, String owner, String cacheMapField) {
        MethodNode m = findMethod(cn, PUSH_TARGETS_NAME, PUSH_TARGETS_DESC);
        AbstractInsnNode headAnchor = firstReal(m);

        // Guard: if (this.isRemoved() || !(this.level instanceof ServerLevel)) return Set.of();
        LabelNode lEmpty = new LabelNode();
        LabelNode lContinue = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "isRemoved", "()Z", false));
        head.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", LEVEL_DESC));
        head.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_LEVEL));
        head.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        head.add(lEmpty);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        head.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(lContinue);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insertBefore(headAnchor, head);

        // Replace cache.getCapability() -> oalgo$safeGetCapability(cache, this.<cacheMapField>, dir[local 5])
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CAP_CACHE) && mi.name.equals("getCapability")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 0));
                call.add(new FieldInsnNode(Opcodes.GETFIELD, owner, cacheMapField, MAP_DESC));
                call.add(new VarInsnNode(Opcodes.ALOAD, 5));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, HELPER_NAME, HELPER_MAP_DESC, false));
                m.instructions.insertBefore(mi, call);
                m.instructions.remove(mi);
                replaced++;
            }
            n = next;
        }
        if (replaced != 1) {
            System.err.println("ERROR: expected 1 getCapability call in " + owner + ", found " + replaced);
            System.exit(2);
        }
        cn.methods.add(buildMapHelper());
    }

    static boolean checkConduitClass(ClassNode cn) {
        MethodNode m = findMethod(cn, CONDUIT_GET_CAP_NAME, CONDUIT_GET_CAP_DESC);
        if (m == null) {
            System.err.println("ERROR: missing getCapability in " + CONDUIT_OWNER);
            System.exit(2);
        }
        boolean hasHead = hasIsRemovedHeadGuard(m, CONDUIT_OUTER, true);
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_MAP_DESC) != null;
        int raw = countRawGetCapCalls(m);
        int patched = countHelperCalls(m, CONDUIT_OWNER, HELPER_MAP_DESC);
        if (hasHead && hasHelper && raw == 0 && patched == 1) return true;
        if (!hasHead && !hasHelper && raw == 1 && patched == 0) return false;
        System.err.println("ERROR: unexpected state in " + CONDUIT_OWNER + ".getCapability");
        System.exit(2);
        return false;
    }

    static void patchConduitClass(ClassNode cn) {
        MethodNode m = findMethod(cn, CONDUIT_GET_CAP_NAME, CONDUIT_GET_CAP_DESC);
        AbstractInsnNode headAnchor = firstReal(m);

        // Guard: if (this.this$0.isRemoved()) return null;
        LabelNode lContinue = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, CONDUIT_OWNER, "this$0", "L" + CONDUIT_OUTER + ";"));
        head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONDUIT_OUTER, "isRemoved", "()Z", false));
        head.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        head.add(new InsnNode(Opcodes.ACONST_NULL));
        head.add(new InsnNode(Opcodes.ARETURN));
        head.add(lContinue);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        m.instructions.insertBefore(headAnchor, head);

        // Replace cache.getCapability() -> oalgo$safeGetCapability(cache, contextMap[local 6], context[local 3])
        int replaced = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(CAP_CACHE) && mi.name.equals("getCapability")
                    && mi.desc.equals("()Ljava/lang/Object;")) {
                InsnList call = new InsnList();
                call.add(new VarInsnNode(Opcodes.ALOAD, 6));
                call.add(new VarInsnNode(Opcodes.ALOAD, 3));
                call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CONDUIT_OWNER, HELPER_NAME, HELPER_MAP_DESC, false));
                m.instructions.insertBefore(mi, call);
                m.instructions.remove(mi);
                replaced++;
            }
            n = next;
        }
        if (replaced != 1) {
            System.err.println("ERROR: expected 1 getCapability call in " + CONDUIT_OWNER + ", found " + replaced);
            System.exit(2);
        }
        cn.methods.add(buildMapHelper());
    }

    static boolean checkEnderBeClass(ClassNode cn) {
        MethodNode mSelf = findMethod(cn, SELF_CAP_NAME, BE_CAP_DESC);
        MethodNode mNeigh = findMethod(cn, NEIGHBOUR_CAP_NAME, BE_CAP_DESC);
        if (mSelf == null || mNeigh == null) {
            System.err.println("ERROR: missing capability getters in " + ENDER_BE_OWNER);
            System.exit(2);
        }
        boolean hSelf = hasIsRemovedHeadGuard(mSelf, ENDER_BE_OWNER, false);
        boolean hNeigh = hasIsRemovedHeadGuard(mNeigh, ENDER_BE_OWNER, false);
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_SIMPLE_DESC) != null;
        int raw = countRawGetCapCalls(mSelf) + countRawGetCapCalls(mNeigh);
        int patched = countHelperCalls(mSelf, ENDER_BE_OWNER, HELPER_SIMPLE_DESC)
                + countHelperCalls(mNeigh, ENDER_BE_OWNER, HELPER_SIMPLE_DESC);
        if (hSelf && hNeigh && hasHelper && raw == 0 && patched == 2) return true;
        if (!hSelf && !hNeigh && !hasHelper && raw == 2 && patched == 0) return false;
        System.err.println("ERROR: unexpected state in " + ENDER_BE_OWNER);
        System.exit(2);
        return false;
    }

    static void patchEnderBeClass(ClassNode cn) {
        for (String name : new String[]{SELF_CAP_NAME, NEIGHBOUR_CAP_NAME}) {
            MethodNode m = findMethod(cn, name, BE_CAP_DESC);
            AbstractInsnNode headAnchor = firstReal(m);
            LabelNode lContinue = new LabelNode();
            InsnList head = new InsnList();
            head.add(new VarInsnNode(Opcodes.ALOAD, 0));
            head.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENDER_BE_OWNER, "isRemoved", "()Z", false));
            head.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
            head.add(new InsnNode(Opcodes.ACONST_NULL));
            head.add(new InsnNode(Opcodes.ARETURN));
            head.add(lContinue);
            head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            m.instructions.insertBefore(headAnchor, head);

            int replaced = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(CAP_CACHE) && mi.name.equals("getCapability")
                        && mi.desc.equals("()Ljava/lang/Object;")) {
                    m.instructions.insertBefore(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, ENDER_BE_OWNER, HELPER_NAME, HELPER_SIMPLE_DESC, false));
                    m.instructions.remove(mi);
                    replaced++;
                }
                n = next;
            }
            if (replaced != 1) {
                System.err.println("ERROR: expected 1 getCapability call in " + ENDER_BE_OWNER + "." + name);
                System.exit(2);
            }
        }
        cn.methods.add(buildSimpleHelper());
    }

    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int r;
        while ((r = in.read(buf)) >= 0) out.write(buf, 0, r);
        return out.toByteArray();
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode verifyCn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(verifyCn), 0);
        for (MethodNode vm : verifyCn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(verifyCn.name, vm);
        }
        return bytes;
    }

    static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/")
                && (u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC"));
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        boolean checkOnly = mode.equals("check");

        String[] entries = {CAP_BANK_ENTRY, SOLAR_ENTRY, CONDUIT_ENTRY, ENDER_BE_ENTRY};
        Map<String, byte[]> orig = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String e : entries) {
                ZipEntry ze = zf.getEntry(e);
                if (ze == null) {
                    System.err.println("ERROR: missing " + e + " in " + jarPath);
                    System.exit(2);
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    orig.put(e, readAll(is));
                }
            }
        }

        Map<String, ClassNode> nodes = new LinkedHashMap<>();
        for (String e : entries) {
            ClassNode cn = new ClassNode();
            new ClassReader(orig.get(e)).accept(cn, 0);
            nodes.put(e, cn);
        }

        boolean capDone = checkPushTargetClass(nodes.get(CAP_BANK_ENTRY), CAP_BANK_OWNER);
        boolean solarDone = checkPushTargetClass(nodes.get(SOLAR_ENTRY), SOLAR_OWNER);
        boolean conduitDone = checkConduitClass(nodes.get(CONDUIT_ENTRY));
        boolean enderBeDone = checkEnderBeClass(nodes.get(ENDER_BE_ENTRY));
        boolean allDone = capDone && solarDone && conduitDone && enderBeDone;

        if (checkOnly) {
            if (allDone) {
                System.out.println("CHECK OK: " + jarPath.getFileName()
                        + " (capacitorBank=ok solarPanel=ok conduitBundle=ok enderBlockEntity=ok, 0 problem(s)).");
                System.exit(0);
            } else {
                System.out.println("CHECK FAILED: " + jarPath.getFileName()
                        + " (capacitorBank=" + capDone
                        + " solarPanel=" + solarDone
                        + " conduitBundle=" + conduitDone
                        + " enderBlockEntity=" + enderBeDone + ").");
                System.exit(1);
            }
        }

        if (allDone) {
            System.out.println("ALREADY_PATCHED: " + jarPath.getFileName() + " (0 changes).");
            System.exit(0);
        }

        Map<String, byte[]> replacements = new HashMap<>();
        if (!capDone) {
            patchPushTargetClass(nodes.get(CAP_BANK_ENTRY), CAP_BANK_OWNER, "energyStorageCaches");
            replacements.put(CAP_BANK_ENTRY, emitAndVerify(nodes.get(CAP_BANK_ENTRY)));
        }
        if (!solarDone) {
            patchPushTargetClass(nodes.get(SOLAR_ENTRY), SOLAR_OWNER, "energyHandlerCaches");
            replacements.put(SOLAR_ENTRY, emitAndVerify(nodes.get(SOLAR_ENTRY)));
        }
        if (!conduitDone) {
            patchConduitClass(nodes.get(CONDUIT_ENTRY));
            replacements.put(CONDUIT_ENTRY, emitAndVerify(nodes.get(CONDUIT_ENTRY)));
        }
        if (!enderBeDone) {
            patchEnderBeClass(nodes.get(ENDER_BE_ENTRY));
            replacements.put(ENDER_BE_ENTRY, emitAndVerify(nodes.get(ENDER_BE_ENTRY)));
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        try {
            try (ZipFile zin = new ZipFile(jarPath.toFile());
                 ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Set<String> seen = new HashSet<>();
                Enumeration<? extends ZipEntry> en = zin.entries();
                while (en.hasMoreElements()) {
                    ZipEntry ze = en.nextElement();
                    String name = ze.getName();
                    if (isSigEntry(name) || !seen.add(name)) continue;
                    byte[] payload = replacements.get(name);
                    if (payload == null) {
                        try (InputStream is = zin.getInputStream(ze)) {
                            payload = readAll(is);
                        }
                    }
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(ze.getTime());
                    if (ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + replacements.size() + " classes updated).");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Guard all EnderIO BlockCapabilityCache.getCapability() call sites against invalidated caches."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or EnderIO-Suite jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or EnderIO-Suite jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2
    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v22_enderio_cap_") as td:
        src = Path(td) / "PatchEnderIoCapCache.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchEnderIoCapCache", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
