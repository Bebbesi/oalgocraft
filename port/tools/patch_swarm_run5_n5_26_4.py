#!/usr/bin/env python3
"""Swarm Run 5 (MC 26.4 / NeoForge 26.4.0.32-beta) N5 client-payload guard patcher.

Deterministic, idempotent --apply / --check script covering ONLY the 4 N5 jars:

1. Immersive-Suite-26.4.jar:
   - immersive_aircraft/neoforge/cobalt/network/NetworkHandlerImpl$MessageRegistration
     :: handle(CobaltPayload, IPayloadContext)V:
     NeoForge 26.4 ClientPayloadContext.player() throws UnsupportedOperationException
     ("Cannot retrieve the client player during the configuration phase.") whenever
     Minecraft.getInstance().player == null (early login or disconnect race, hitting
     immersive_aircraft:vehicle_upgrades and immersive_aircraft:aircraft_data).
     All 5 CLIENTBOUND Message subclasses (VehicleUpgradesMessage, AircraftDataMessage,
     FireResponse, InventoryUpdateMessage, OpenGuiRequest) ignore the Player argument
     and guard Minecraft.level/player internally, while the two registry sync packets
     must still execute when player == null.
     Fix: wrap context.player() in try/catch (UnsupportedOperationException); on catch,
     return immediately if this.direction != Direction.CLIENTBOUND (protecting all 7
     serverbound messages), otherwise pass player = null to payload.message().receive(null).

2. All 3 JiJ META-INF/jarjar/l2serial-3.0.9+5.jar carriers (patched identically so
   JarSelector always loads identical bytes):
   - barbequesdelight-1.3.0.jar
   - cuisinedelight-1.2.11.jar
   - fruitsdelight-1.2.14+2.jar
   - Inside l2serial-3.0.9+5.jar :: dev/xkmc/l2serial/network/SerialPacketBase
     :: lambda$handle$0(IPayloadContext)V:
     Among all 5 SerialPacketBase implementations in the pack, SyncPacket ignores player
     and updates PacketHandlerWithConfig.INTERNAL, whereas PlayerCapToClient dereferences
     player.level().registryAccess().
     Fix: wrap context.player() in try/catch (UnsupportedOperationException); on catch,
     only pass player = null to this.handle(null) when context.flow() == PacketFlow.CLIENTBOUND
     and this.getClass().getName().equals("dev.xkmc.l2core.serial.config.SyncPacket");
     otherwise return cleanly without throwing NPE or UnsupportedOperationException.
   - Preserves ZipEntry STORED + exact size + CRC32 on all nested .jar entries in the
     3 delight carriers (and preserves original entry method/metadata on all other
     entries, including MathParser.org-mXparser-5.2.1.jar in Immersive-Suite).

Usage:
  python port/tools/patch_swarm_run5_n5_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run5_n5_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import is_signature_entry

IMMERSIVE_SUITE_JAR = "Immersive-Suite-26.4.jar"
BBQ_JAR = "barbequesdelight-1.3.0.jar"
CUISINE_JAR = "cuisinedelight-1.2.11.jar"
FRUITS_JAR = "fruitsdelight-1.2.14+2.jar"

L2SERIAL_NESTED = "META-INF/jarjar/l2serial-3.0.9+5.jar"
L2SERIAL_CARRIERS = (BBQ_JAR, CUISINE_JAR, FRUITS_JAR)
L2SERIAL_CARRIER_SET = set(L2SERIAL_CARRIERS)

TARGET_JARS = (IMMERSIVE_SUITE_JAR, BBQ_JAR, CUISINE_JAR, FRUITS_JAR)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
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
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun5N5Patcher {
    private static final String IMMERSIVE_SUITE_JAR = "Immersive-Suite-26.4.jar";
    private static final Set<String> L2SERIAL_CARRIERS = Set.of(
        "barbequesdelight-1.3.0.jar",
        "cuisinedelight-1.2.11.jar",
        "fruitsdelight-1.2.14+2.jar"
    );
    private static final String L2SERIAL_NESTED = "META-INF/jarjar/l2serial-3.0.9+5.jar";

    private static final String UOE = "java/lang/UnsupportedOperationException";
    private static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String PLAYER_DESC = "()Lnet/minecraft/world/entity/player/Player;";
    private static final String PACKET_FLOW = "net/minecraft/network/protocol/PacketFlow";
    private static final String PACKET_FLOW_DESC = "()Lnet/minecraft/network/protocol/PacketFlow;";
    private static final String PACKET_FLOW_FIELD_DESC = "Lnet/minecraft/network/protocol/PacketFlow;";

    private static final String IA_MR_ENTRY =
        "immersive_aircraft/neoforge/cobalt/network/NetworkHandlerImpl$MessageRegistration.class";
    private static final String IA_MR_OWNER =
        "immersive_aircraft/neoforge/cobalt/network/NetworkHandlerImpl$MessageRegistration";
    private static final String IA_CP_OWNER =
        "immersive_aircraft/neoforge/cobalt/network/NetworkHandlerImpl$CobaltPayload";
    private static final String IA_MSG_OWNER =
        "immersive_aircraft/cobalt/network/Message";
    private static final String IA_DIR_OWNER =
        "immersive_aircraft/cobalt/network/NetworkHandler$Direction";
    private static final String IA_DIR_DESC =
        "Limmersive_aircraft/cobalt/network/NetworkHandler$Direction;";
    private static final String IA_HANDLE_DESC =
        "(Limmersive_aircraft/neoforge/cobalt/network/NetworkHandlerImpl$CobaltPayload;"
            + "Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V";

    private static final String L2_SPB_ENTRY =
        "dev/xkmc/l2serial/network/SerialPacketBase.class";
    private static final String L2_SPB_OWNER =
        "dev/xkmc/l2serial/network/SerialPacketBase";
    private static final String L2_LAMBDA_DESC =
        "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V";
    private static final String L2_SYNC_PACKET_NAME =
        "dev.xkmc.l2core.serial.config.SyncPacket";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun5N5Patcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (IMMERSIVE_SUITE_JAR.equals(jarName) || L2SERIAL_CARRIERS.contains(jarName)) {
                problems += processJar(jarPath, jarName, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }

            if (IMMERSIVE_SUITE_JAR.equals(jarName)) {
                ZipEntry ze = zf.getEntry(IA_MR_ENTRY);
                if (ze == null) {
                    System.err.println("MISSING_CLASS: " + jarName + " :: " + IA_MR_ENTRY);
                    return 1;
                }
                byte[] orig = readEntry(zf, ze);
                try {
                    byte[] updated = patchMessageRegistration(orig);
                    if (updated != null) {
                        if (apply) {
                            verifyClassStructure(updated, jarName + " :: " + IA_MR_ENTRY);
                            replacements.put(IA_MR_ENTRY, updated);
                        } else {
                            System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + IA_MR_ENTRY);
                            problems++;
                        }
                    } else if (!apply) {
                        verifyClassStructure(orig, jarName + " :: " + IA_MR_ENTRY);
                    }
                } catch (RuntimeException ex) {
                    System.err.println("PATCH_ERROR: " + jarName + " :: " + IA_MR_ENTRY + " -> " + ex.getMessage());
                    problems++;
                }
            } else if (L2SERIAL_CARRIERS.contains(jarName)) {
                ZipEntry l2Ze = zf.getEntry(L2SERIAL_NESTED);
                if (l2Ze == null) {
                    System.err.println("MISSING_NESTED_JAR: " + jarName + " :: " + L2SERIAL_NESTED);
                    return 1;
                }
                byte[] l2Orig = readEntry(zf, l2Ze);
                try {
                    byte[] l2Updated = processNestedL2Serial(l2Orig, apply);
                    if (l2Updated != null) {
                        if (apply) {
                            replacements.put(L2SERIAL_NESTED, l2Updated);
                        } else {
                            System.err.println(
                                "UNPATCHED_NESTED_CLASS: " + jarName + " :: " + L2SERIAL_NESTED + " :: " + L2_SPB_ENTRY);
                            problems++;
                        }
                    }
                } catch (RuntimeException ex) {
                    System.err.println("PATCH_ERROR: " + jarName + " :: " + L2SERIAL_NESTED + " -> " + ex.getMessage());
                    problems++;
                }
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        boolean forceAllNestedStored = L2SERIAL_CARRIERS.contains(jarName);
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun5.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    boolean stored = in.getMethod() == ZipEntry.STORED
                        || (forceAllNestedStored && name.endsWith(".jar"));
                    writeEntry(zos, in, data, stored);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    private static byte[] processNestedL2Serial(byte[] l2Bytes, boolean apply) throws IOException {
        boolean changed = false;
        boolean hasSigs = false;

        Path tmpIn = Files.createTempFile("l2serial_in_", ".jar");
        try {
            Files.write(tmpIn, l2Bytes);
            Map<String, byte[]> innerRep = new LinkedHashMap<>();
            try (ZipFile zf = new ZipFile(tmpIn.toFile(), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    if (isSignatureEntry(entries.nextElement().getName())) {
                        hasSigs = true;
                    }
                }
                ZipEntry spbZe = zf.getEntry(L2_SPB_ENTRY);
                if (spbZe == null) {
                    throw new IllegalStateException("Missing " + L2_SPB_ENTRY);
                }
                byte[] orig = readEntry(zf, spbZe);
                byte[] updated = patchSerialPacketBase(orig);
                if (updated != null) {
                    verifyClassStructure(updated, L2SERIAL_NESTED + " :: " + L2_SPB_ENTRY);
                    innerRep.put(L2_SPB_ENTRY, updated);
                    changed = true;
                } else {
                    verifyClassStructure(orig, L2SERIAL_NESTED + " :: " + L2_SPB_ENTRY);
                }

                if (!changed && !hasSigs) {
                    return null;
                }
                if (!apply) {
                    return new byte[0];
                }

                ByteArrayOutputStream baos = new ByteArrayOutputStream(l2Bytes.length + 1024);
                try (ZipOutputStream zos = new ZipOutputStream(baos, StandardCharsets.UTF_8)) {
                    Enumeration<? extends ZipEntry> outEntries = zf.entries();
                    while (outEntries.hasMoreElements()) {
                        ZipEntry in = outEntries.nextElement();
                        String name = in.getName();
                        if (isSignatureEntry(name)) {
                            continue;
                        }
                        byte[] data = innerRep.get(name);
                        if (data == null) {
                            data = readEntry(zf, in);
                        }
                        if (hasSigs && "META-INF/MANIFEST.MF".equals(name)) {
                            data = stripManifestDigests(data);
                        }
                        writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                    }
                }
                return baos.toByteArray();
            }
        } finally {
            Files.deleteIfExists(tmpIn);
        }
    }

    // --- 1. Immersive Aircraft: NetworkHandlerImpl$MessageRegistration.handle ---

    private static byte[] patchMessageRegistration(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode mn = findMethod(cn, "handle", IA_HANDLE_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing MessageRegistration.handle");
        }

        if (isPatchedMessageRegistration(mn)) {
            return null;
        }
        if (!isOriginalMessageRegistration(mn)) {
            throw new IllegalStateException("Unexpected MessageRegistration.handle bytecode");
        }

        InsnList insns = new InsnList();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNullPlayer = new LabelNode();
        LabelNode lDispatch = new LabelNode();

        insns.add(lTryStart);
        insns.add(new LineNumberNode(93, lTryStart));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", PLAYER_DESC, true));
        insns.add(lTryEnd);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lDispatch));

        insns.add(lCatch);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] {IA_MR_OWNER, IA_CP_OWNER, PAYLOAD_CTX},
            1,
            new Object[] {UOE}
        ));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, IA_MR_OWNER, "direction", IA_DIR_DESC));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, IA_DIR_OWNER, "CLIENTBOUND", IA_DIR_DESC));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNullPlayer));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lNullPlayer);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] {IA_MR_OWNER, IA_CP_OWNER, PAYLOAD_CTX},
            0,
            new Object[0]
        ));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(lDispatch);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[] {IA_MR_OWNER, IA_CP_OWNER, PAYLOAD_CTX, PLAYER},
            0,
            new Object[0]
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, IA_CP_OWNER, "message", "()L" + IA_MSG_OWNER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, IA_MSG_OWNER, "receive", "(L" + PLAYER + ";)V", false));
        insns.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE));
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.maxStack = 2;
        mn.maxLocals = 4;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isOriginalMessageRegistration(MethodNode mn) {
        if (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty()) {
            return false;
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() == 6
            && isVar(ops.get(0), Opcodes.ALOAD, 1)
            && isMethod(ops.get(1), Opcodes.INVOKEVIRTUAL, IA_CP_OWNER, "message", "()L" + IA_MSG_OWNER + ";")
            && isVar(ops.get(2), Opcodes.ALOAD, 2)
            && isMethod(ops.get(3), Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", PLAYER_DESC)
            && isMethod(ops.get(4), Opcodes.INVOKEVIRTUAL, IA_MSG_OWNER, "receive", "(L" + PLAYER + ";)V")
            && ops.get(5).getOpcode() == Opcodes.RETURN;
    }

    private static boolean isPatchedMessageRegistration(MethodNode mn) {
        if (mn.tryCatchBlocks == null || mn.tryCatchBlocks.size() != 1
                || !UOE.equals(mn.tryCatchBlocks.get(0).type)) {
            return false;
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() == 17
            && isVar(ops.get(0), Opcodes.ALOAD, 2)
            && isMethod(ops.get(1), Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", PLAYER_DESC)
            && isVar(ops.get(2), Opcodes.ASTORE, 3)
            && ops.get(3).getOpcode() == Opcodes.GOTO
            && ops.get(4).getOpcode() == Opcodes.POP
            && isVar(ops.get(5), Opcodes.ALOAD, 0)
            && isField(ops.get(6), Opcodes.GETFIELD, IA_MR_OWNER, "direction", IA_DIR_DESC)
            && isField(ops.get(7), Opcodes.GETSTATIC, IA_DIR_OWNER, "CLIENTBOUND", IA_DIR_DESC)
            && ops.get(8).getOpcode() == Opcodes.IF_ACMPEQ
            && ops.get(9).getOpcode() == Opcodes.RETURN
            && ops.get(10).getOpcode() == Opcodes.ACONST_NULL
            && isVar(ops.get(11), Opcodes.ASTORE, 3)
            && isVar(ops.get(12), Opcodes.ALOAD, 1)
            && isMethod(ops.get(13), Opcodes.INVOKEVIRTUAL, IA_CP_OWNER, "message", "()L" + IA_MSG_OWNER + ";")
            && isVar(ops.get(14), Opcodes.ALOAD, 3)
            && isMethod(ops.get(15), Opcodes.INVOKEVIRTUAL, IA_MSG_OWNER, "receive", "(L" + PLAYER + ";)V")
            && ops.get(16).getOpcode() == Opcodes.RETURN;
    }

    // --- 2. l2serial: SerialPacketBase.lambda$handle$0 ---

    private static byte[] patchSerialPacketBase(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode mn = findMethod(cn, "lambda$handle$0", L2_LAMBDA_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing SerialPacketBase.lambda$handle$0");
        }

        if (isPatchedSerialPacketBase(mn)) {
            return null;
        }
        if (!isOriginalSerialPacketBase(mn)) {
            throw new IllegalStateException("Unexpected SerialPacketBase.lambda$handle$0 bytecode");
        }

        InsnList insns = new InsnList();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lReturn = new LabelNode();
        LabelNode lDispatch = new LabelNode();

        insns.add(lTryStart);
        insns.add(new LineNumberNode(10, lTryStart));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", PLAYER_DESC, true));
        insns.add(lTryEnd);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lDispatch));

        insns.add(lCatch);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] {L2_SPB_OWNER, PAYLOAD_CTX},
            1,
            new Object[] {UOE}
        ));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "flow", PACKET_FLOW_DESC, true));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, PACKET_FLOW, "CLIENTBOUND", PACKET_FLOW_FIELD_DESC));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lReturn));
        insns.add(new LdcInsnNode(L2_SYNC_PACKET_NAME));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lReturn));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lDispatch));

        insns.add(lReturn);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] {L2_SPB_OWNER, PAYLOAD_CTX},
            0,
            new Object[0]
        ));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lDispatch);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] {L2_SPB_OWNER, PAYLOAD_CTX, PLAYER},
            0,
            new Object[0]
        ));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, L2_SPB_OWNER, "handle", "(L" + PLAYER + ";)V", true));
        insns.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, UOE));
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.maxStack = 2;
        mn.maxLocals = 3;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isOriginalSerialPacketBase(MethodNode mn) {
        if (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty()) {
            return false;
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() == 5
            && isVar(ops.get(0), Opcodes.ALOAD, 0)
            && isVar(ops.get(1), Opcodes.ALOAD, 1)
            && isMethod(ops.get(2), Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", PLAYER_DESC)
            && isMethod(ops.get(3), Opcodes.INVOKEINTERFACE, L2_SPB_OWNER, "handle", "(L" + PLAYER + ";)V")
            && ops.get(4).getOpcode() == Opcodes.RETURN;
    }

    private static boolean isPatchedSerialPacketBase(MethodNode mn) {
        if (mn.tryCatchBlocks == null || mn.tryCatchBlocks.size() != 1
                || !UOE.equals(mn.tryCatchBlocks.get(0).type)) {
            return false;
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        return ops.size() == 23
            && isVar(ops.get(0), Opcodes.ALOAD, 1)
            && isMethod(ops.get(1), Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", PLAYER_DESC)
            && isVar(ops.get(2), Opcodes.ASTORE, 2)
            && ops.get(3).getOpcode() == Opcodes.GOTO
            && ops.get(4).getOpcode() == Opcodes.POP
            && isVar(ops.get(5), Opcodes.ALOAD, 1)
            && isMethod(ops.get(6), Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "flow", PACKET_FLOW_DESC)
            && isField(ops.get(7), Opcodes.GETSTATIC, PACKET_FLOW, "CLIENTBOUND", PACKET_FLOW_FIELD_DESC)
            && ops.get(8).getOpcode() == Opcodes.IF_ACMPNE
            && (ops.get(9) instanceof LdcInsnNode ldc && L2_SYNC_PACKET_NAME.equals(ldc.cst))
            && isVar(ops.get(10), Opcodes.ALOAD, 0)
            && isMethod(ops.get(11), Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;")
            && isMethod(ops.get(12), Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getName", "()Ljava/lang/String;")
            && isMethod(ops.get(13), Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z")
            && ops.get(14).getOpcode() == Opcodes.IFEQ
            && ops.get(15).getOpcode() == Opcodes.ACONST_NULL
            && isVar(ops.get(16), Opcodes.ASTORE, 2)
            && ops.get(17).getOpcode() == Opcodes.GOTO
            && ops.get(18).getOpcode() == Opcodes.RETURN
            && isVar(ops.get(19), Opcodes.ALOAD, 0)
            && isVar(ops.get(20), Opcodes.ALOAD, 2)
            && isMethod(ops.get(21), Opcodes.INVOKEINTERFACE, L2_SPB_OWNER, "handle", "(L" + PLAYER + ";)V")
            && ops.get(22).getOpcode() == Opcodes.RETURN;
    }

    // --- Helpers ---

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
    }

    private static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == opcode
            && owner.equals(f.owner)
            && name.equals(f.name)
            && desc.equals(f.desc);
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry in, byte[] data, boolean stored) throws IOException {
        ZipEntry out = new ZipEntry(in.getName());
        if (in.getExtra() != null) {
            out.setExtra(in.getExtra());
        }
        if (in.getLastModifiedTime() != null) {
            out.setLastModifiedTime(in.getLastModifiedTime());
        } else if (in.getTime() != -1L) {
            out.setTime(in.getTime());
        }
        if (in.getComment() != null) {
            out.setComment(in.getComment());
        }
        if (stored) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(data.length);
            out.setCompressedSize(data.length);
            CRC32 crc = new CRC32();
            crc.update(data);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        if (data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_executable(name: str, fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for cand in fallbacks:
        if cand.is_file():
            return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    if not jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    javac_bin = find_executable(
        "javac",
        [Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe")],
    )
    java_bin = find_executable(
        "java",
        [
            Path(local_app_data) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe",
            Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe"),
        ],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_run5_n5_") as tmp:
        src = Path(tmp) / "SwarmRun5N5Patcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun5N5Patcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_nested_jar_bytes(label: str, raw: bytes) -> int:
    issues = 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as nzf:
            bad = nzf.testzip()
            if bad is not None:
                print(f"CORRUPT_NESTED_JAR: {label} :: {bad}", file=sys.stderr)
                return 1
            for info in nzf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {label} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    issues += check_nested_jar_bytes(f"{label} :: {info.filename}", nzf.read(info.filename))
    except zipfile.BadZipFile as exc:
        print(f"BAD_NESTED_JAR: {label} -> {exc}", file=sys.stderr)
        issues += 1
    return issues


def check_archives(jars: list[Path]) -> int:
    issues = 0
    l2serial_hashes: dict[str, str] = {}
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            for info in zf.infolist():
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    if fname in L2SERIAL_CARRIER_SET:
                        if info.compress_type != zipfile.ZIP_STORED or info.file_size != info.compress_size:
                            print(
                                f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename} "
                                f"(method={info.compress_type}, size={info.file_size}, csize={info.compress_size})",
                                file=sys.stderr,
                            )
                            issues += 1
                    raw = zf.read(info.filename)
                    if info.filename == L2SERIAL_NESTED:
                        l2serial_hashes[fname] = hashlib.sha256(raw).hexdigest()
                    issues += check_nested_jar_bytes(f"{fname} :: {info.filename}", raw)

    if len(l2serial_hashes) > 1 and len(set(l2serial_hashes.values())) != 1:
        print(f"L2SERIAL_SHA256_MISMATCH: {l2serial_hashes}", file=sys.stderr)
        issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 5 (MC 26.4) N5 client-payload guard patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Run 5 N5 --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
