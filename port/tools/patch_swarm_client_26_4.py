#!/usr/bin/env python3
"""Swarm Slice A (MC 26.4 / NeoForge 26.4.0.32-beta) client patcher & verifier.

Deterministic, idempotent --apply / --check script covering the 5 Slice A jars:

Bytecode fixes (OW2 ASM 9.x, ClassWriter.COMPUTE_MAXS):
  1. supplementaries-26.1.2-4.0.3-neoforge.jar [C1]:
     - net/mehvahdjukaar/supplementaries/mixins/neoforge/compat/CompatSodiumFluidRendererMixin:
       Retargets @WrapOperation supplementaries$modifyLumiseneHeight from removed
       Fluid;isSame(Fluid)Z to java/lang/Object;equals(Ljava/lang/Object;)Z
       (ordinal = 1, remap = false — the second Object.equals call checking the
       fluid above in Sodium 0.9.4+mc26.4 DefaultFluidRenderer.sampleFluidHeight)
       and widens its first two parameter descriptors from Fluid to Object to match
       Object.equals while keeping the exact Lumisene height, emissivity, and light
       compat mixins intact.
  2. Immersive-Vehicles-26.4-24.0.0.jar [C5]:
     - mcinterface261/WrapperWorld.<init>(Level):
       Caches InterfaceManager.clientInterface.getClientPlayer() in local slot 2
       and skips sendToServer(new PacketWorldSavedDataRequest(player)) when player
       is null (jumps to the existing post-if label before EVENT_BUS.register),
       preventing APacketPlayer.<init> NPE (including TOCTOU races from Server thread).
     - mcinterface261/InterfaceSound.update():
       Short-circuits to the existing stop-sounds branch when getClientPlayer() is
       null BEFORE calling getClientWorld(), preventing spurious WrapperWorld
       construction and EVENT_BUS registration during stopServer / disconnect.
  3. pointblank-neoforge-26.4-2.2.0.jar [E2]:
     - com/vicmatskiv/pointblank/registry/ExtensionRegistry.scanExtensions(Path, boolean):
       Calls Files.createDirectories(extensionsPath) inside the existing
       try/catch (IOException) block before Files.newDirectoryStream, eliminating
       the NoSuchFileException stacktrace on stderr when game/pointblank/ is absent.
     - Note on playerAnimator overwrite conflict (latest.log):
       HumanoidModelPlayerAnimatorMixin is intentionally left untouched. In
       player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar,
       BipedEntityModelMixin implements IMutableModel.playerAnimator$setAnimation
       writing an unread field and completely omits playerAnimator$getAnimation().
       PointBlank's priority-900 mixin supplies BOTH methods backed by the same
       field, preventing AbstractMethodError / broken player animations.

Resource / JSON fixes:
  4. jegn-1.8.5+neoforge26.4.jar [E1]:
     - Repairs the 5 GeckoLib 5.6 animation JSONs under assets/jeg/geckolib/animations/
       (phantom_gunner, terror_phantom, primitive_bow, rocket_launcher, typhoonee —
       28 occurrences total) where keyframe "vector" contains a repeated easing-name
       3-tuple (e.g. ["easeInSine", "easeInSine", "easeInSine"]). Replaces "vector"
       with [1, 1, 1] for "scale" channels and [0, 0, 0] for "rotation"/"position",
       and moves the easing name into "easing" if not already present.
  5. incantation-0.10.6+26.4-neoforge.jar:
     - Updates pack.mcmeta from legacy format 80 (which triggers 3x
       ResourcePackLoader warnings about missing supported_formats for 15..81) to
       MC 26.4's min_format: [104, 0], max_format: [129, 0] (covering both
       CLIENT_RESOURCES 104.0 and SERVER_DATA 129.0) and removes legacy
       pack_format / supported_formats keys.

Filesystem:
  - In --apply mode, when invoked on a `mods` directory containing PointBlank,
    also ensures `<mods_dir>/../pointblank` exists on disk.

Packaging safety:
  - Preserves ZipEntry compression method (including STORED + size + CRC32 on any
    STORED nested .jar entries) and only rewrites a jar when bytes actually change.
  - Strips META-INF/*.SF, *.RSA, *.DSA, *.EC signature entries and manifest digests
    if any are present.

Usage:
  python port/tools/patch_swarm_client_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_client_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

from jar_tools import is_signature_entry

SUPP_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar"
MTS_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
JEGN_JAR = "jegn-1.8.5+neoforge26.4.jar"
PB_JAR = "pointblank-neoforge-26.4-2.2.0.jar"
INCANT_JAR = "incantation-0.10.6+26.4-neoforge.jar"

SLICE_A_JARS = (
    SUPP_JAR,
    MTS_JAR,
    JEGN_JAR,
    PB_JAR,
    INCANT_JAR,
)
SLICE_A_SET = set(SLICE_A_JARS)
ASM_TARGET_SET = {SUPP_JAR, MTS_JAR, PB_JAR}

JEGN_ANIM_PREFIX = "assets/jeg/geckolib/animations/"
EASING_RE = re.compile(r"^ease[A-Za-z]+$")
BARE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;
import java.util.Enumeration;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmClientPatcher {
    private static final String SUPP_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar";
    private static final String MTS_JAR = "Immersive-Vehicles-26.4-24.0.0.jar";
    private static final String PB_JAR = "pointblank-neoforge-26.4-2.2.0.jar";

    private static final String SUPP_MIXIN =
        "net/mehvahdjukaar/supplementaries/mixins/neoforge/compat/CompatSodiumFluidRendererMixin.class";
    private static final String MTS_WORLD = "mcinterface261/WrapperWorld.class";
    private static final String MTS_SOUND = "mcinterface261/InterfaceSound.class";
    private static final String PB_EXT = "com/vicmatskiv/pointblank/registry/ExtensionRegistry.class";

    private static final String OLD_SUPP_DESC =
        "(Lnet/minecraft/world/level/material/Fluid;Lnet/minecraft/world/level/material/Fluid;"
            + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z";
    private static final String NEW_SUPP_DESC =
        "(Ljava/lang/Object;Ljava/lang/Object;"
            + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z";
    private static final String NEW_SUPP_SIG =
        "(Ljava/lang/Object;Ljava/lang/Object;"
            + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation<Ljava/lang/Boolean;>;)Z";
    private static final String OLD_SUPP_TARGET =
        "Lnet/minecraft/world/level/material/Fluid;isSame(Lnet/minecraft/world/level/material/Fluid;)Z";
    private static final String NEW_SUPP_TARGET =
        "Ljava/lang/Object;equals(Ljava/lang/Object;)Z";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmClientPatcher <apply|check> <jar>...");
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
            if (SUPP_JAR.equals(jarName) || MTS_JAR.equals(jarName) || PB_JAR.equals(jarName)) {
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
                ZipEntry ze = entries.nextElement();
                String name = ze.getName();
                if (isSignatureEntry(name)) {
                    hasSignatures = true;
                }
            }

            if (SUPP_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, SUPP_MIXIN, apply, replacements,
                    SwarmClientPatcher::patchSupplementariesSodiumMixin);
            } else if (MTS_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, MTS_WORLD, apply, replacements,
                    SwarmClientPatcher::patchWrapperWorld);
                problems += handleEntry(zf, jarName, MTS_SOUND, apply, replacements,
                    SwarmClientPatcher::patchInterfaceSound);
            } else if (PB_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, PB_EXT, apply, replacements,
                    SwarmClientPatcher::patchExtensionRegistry);
            }
        }

        if (!apply) {
            return problems;
        }
        if (replacements.isEmpty() && !hasSignatures) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmclient.tmp");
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
                    boolean replaced = data != null;
                    if (!replaced) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                        replaced = true;
                    }

                    ZipEntry out = new ZipEntry(name);
                    if (in.getLastModifiedTime() != null) {
                        out.setLastModifiedTime(in.getLastModifiedTime());
                    } else if (in.getTime() != -1L) {
                        out.setTime(in.getTime());
                    }
                    if (in.getComment() != null) {
                        out.setComment(in.getComment());
                    }
                    if (in.getExtra() != null) {
                        out.setExtra(in.getExtra());
                    }
                    if (in.getMethod() == ZipEntry.STORED) {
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
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original) throws IOException;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return 1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                } else {
                    System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                    return 1;
                }
            } else if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 1;
        }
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

    // --- C1: Supplementaries CompatSodiumFluidRendererMixin ---

    private static byte[] patchSupplementariesSodiumMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("supplementaries$modifyLumiseneHeight".equals(mn.name)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method supplementaries$modifyLumiseneHeight");
        }
        AnnotationNode wrapOp = findVisibleAnnotation(
            target, "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;");
        if (wrapOp == null) {
            throw new IllegalStateException("Missing @WrapOperation annotation");
        }
        AnnotationNode atNode = findFirstAtAnnotation(wrapOp);
        if (atNode == null) {
            throw new IllegalStateException("Missing @At annotation inside @WrapOperation");
        }

        Object curTarget = getAnnValue(atNode, "target");
        Object curRemap = getAnnValue(atNode, "remap");
        Object curOrdinal = getAnnValue(atNode, "ordinal");

        boolean descPatched = NEW_SUPP_DESC.equals(target.desc);
        boolean annPatched = NEW_SUPP_TARGET.equals(curTarget)
            && Boolean.FALSE.equals(curRemap)
            && Integer.valueOf(1).equals(curOrdinal);
        if (descPatched && annPatched) {
            return null;
        }

        if (!OLD_SUPP_DESC.equals(target.desc) || !OLD_SUPP_TARGET.equals(curTarget)) {
            throw new IllegalStateException(
                "Unexpected signature/target: desc=" + target.desc + " target=" + curTarget);
        }

        setAnnValue(atNode, "target", NEW_SUPP_TARGET);
        setAnnValue(atNode, "remap", Boolean.FALSE);
        setAnnValue(atNode, "ordinal", Integer.valueOf(1));

        target.desc = NEW_SUPP_DESC;
        target.signature = NEW_SUPP_SIG;
        if (target.localVariables != null) {
            for (LocalVariableNode lv : target.localVariables) {
                if ((lv.index == 1 || lv.index == 2)
                        && "Lnet/minecraft/world/level/material/Fluid;".equals(lv.desc)) {
                    lv.desc = "Ljava/lang/Object;";
                }
            }
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- C5a: Immersive Vehicles WrapperWorld.<init> ---

    private static byte[] patchWrapperWorld(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/world/level/Level;)V");
        if (init == null) {
            throw new IllegalStateException("Missing WrapperWorld.<init>(Level)");
        }

        List<AbstractInsnNode> ops = realInsns(init.instructions);

        // Check already-patched form:
        //   getstatic clientInterface
        //   invokeinterface getClientPlayer
        //   astore 2
        //   aload 2
        //   ifnull L_after
        //   getstatic packetInterface
        //   new PacketWorldSavedDataRequest
        //   dup
        //   aload 2
        //   invokespecial PacketWorldSavedDataRequest.<init>
        //   invokeinterface sendToServer
        //   goto L_after
        for (int i = 0; i + 11 < ops.size(); i++) {
            if (isClientInterface(ops.get(i))
                    && isGetClientPlayer(ops.get(i + 1))
                    && isVar(ops.get(i + 2), Opcodes.ASTORE, 2)
                    && isVar(ops.get(i + 3), Opcodes.ALOAD, 2)
                    && ops.get(i + 4).getOpcode() == Opcodes.IFNULL
                    && isPacketInterface(ops.get(i + 5))
                    && isNewSavedDataReq(ops.get(i + 6))
                    && ops.get(i + 7).getOpcode() == Opcodes.DUP
                    && isVar(ops.get(i + 8), Opcodes.ALOAD, 2)
                    && isInitSavedDataReq(ops.get(i + 9))
                    && isSendToServer(ops.get(i + 10))
                    && ops.get(i + 11).getOpcode() == Opcodes.GOTO) {
                LabelNode l1 = ((JumpInsnNode) ops.get(i + 4)).label;
                LabelNode l2 = ((JumpInsnNode) ops.get(i + 11)).label;
                if (l1 == l2) {
                    return null;
                }
            }
        }

        // Find original 8-instruction sequence:
        //   getstatic packetInterface
        //   new PacketWorldSavedDataRequest
        //   dup
        //   getstatic clientInterface
        //   invokeinterface getClientPlayer
        //   invokespecial PacketWorldSavedDataRequest.<init>
        //   invokeinterface sendToServer
        //   goto L_after
        int match = -1;
        for (int i = 0; i + 7 < ops.size(); i++) {
            if (isPacketInterface(ops.get(i))
                    && isNewSavedDataReq(ops.get(i + 1))
                    && ops.get(i + 2).getOpcode() == Opcodes.DUP
                    && isClientInterface(ops.get(i + 3))
                    && isGetClientPlayer(ops.get(i + 4))
                    && isInitSavedDataReq(ops.get(i + 5))
                    && isSendToServer(ops.get(i + 6))
                    && ops.get(i + 7).getOpcode() == Opcodes.GOTO) {
                match = i;
                break;
            }
        }
        if (match < 0) {
            throw new IllegalStateException("Could not locate PacketWorldSavedDataRequest send sequence");
        }

        AbstractInsnNode getClientIface = ops.get(match + 3);
        AbstractInsnNode getClientPlayer = ops.get(match + 4);
        AbstractInsnNode getPacketIface = ops.get(match);
        LabelNode afterLabel = ((JumpInsnNode) ops.get(match + 7)).label;

        // Hoist getClientPlayer() into local 2 and jump to existing afterLabel (which already
        // carries an F_SAME frame with locals=[WrapperWorld, Level], stack=[]).
        InsnList prefix = new InsnList();
        prefix.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "minecrafttransportsimulator/mcinterface/InterfaceManager",
            "clientInterface",
            "Lminecrafttransportsimulator/mcinterface/IInterfaceClient;"));
        prefix.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "minecrafttransportsimulator/mcinterface/IInterfaceClient",
            "getClientPlayer",
            "()Lminecrafttransportsimulator/mcinterface/IWrapperPlayer;",
            true));
        prefix.add(new VarInsnNode(Opcodes.ASTORE, 2));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 2));
        prefix.add(new JumpInsnNode(Opcodes.IFNULL, afterLabel));

        init.instructions.insertBefore(getPacketIface, prefix);
        init.instructions.set(getClientIface, new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.remove(getClientPlayer);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- C5b: Immersive Vehicles InterfaceSound.update ---

    private static byte[] patchInterfaceSound(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode update = findMethod(cn, "update", "()V");
        if (update == null) {
            throw new IllegalStateException("Missing InterfaceSound.update()");
        }

        List<AbstractInsnNode> ops = realInsns(update.instructions);

        // Already patched:
        //   getstatic clientInterface
        //   invokeinterface getClientPlayer
        //   astore 0
        //   aload 0
        //   ifnull L_stop
        //   getstatic clientInterface
        //   invokeinterface getClientWorld
        //   ifnull L_stop
        for (int i = 0; i + 7 < ops.size(); i++) {
            if (isClientInterface(ops.get(i))
                    && isGetClientPlayer(ops.get(i + 1))
                    && isVar(ops.get(i + 2), Opcodes.ASTORE, 0)
                    && isVar(ops.get(i + 3), Opcodes.ALOAD, 0)
                    && ops.get(i + 4).getOpcode() == Opcodes.IFNULL
                    && isClientInterface(ops.get(i + 5))
                    && isGetClientWorld(ops.get(i + 6))
                    && ops.get(i + 7).getOpcode() == Opcodes.IFNULL) {
                LabelNode l1 = ((JumpInsnNode) ops.get(i + 4)).label;
                LabelNode l2 = ((JumpInsnNode) ops.get(i + 7)).label;
                if (l1 == l2) {
                    return null;
                }
            }
        }

        // Original:
        //   getstatic clientInterface
        //   invokeinterface getClientPlayer
        //   astore 0
        //   getstatic clientInterface
        //   invokeinterface getClientWorld
        //   ifnull L_stop
        int match = -1;
        for (int i = 0; i + 5 < ops.size(); i++) {
            if (isClientInterface(ops.get(i))
                    && isGetClientPlayer(ops.get(i + 1))
                    && isVar(ops.get(i + 2), Opcodes.ASTORE, 0)
                    && isClientInterface(ops.get(i + 3))
                    && isGetClientWorld(ops.get(i + 4))
                    && ops.get(i + 5).getOpcode() == Opcodes.IFNULL) {
                match = i;
                break;
            }
        }
        if (match < 0) {
            throw new IllegalStateException("Could not locate getClientPlayer/getClientWorld sequence");
        }

        AbstractInsnNode astore0 = ops.get(match + 2);
        LabelNode stopLabel = ((JumpInsnNode) ops.get(match + 5)).label;

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, stopLabel));
        update.instructions.insert(astore0, guard);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- E2: PointBlank ExtensionRegistry.scanExtensions ---

    private static byte[] patchExtensionRegistry(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode scan = findMethod(cn, "scanExtensions", "(Ljava/nio/file/Path;Z)Ljava/util/List;");
        if (scan == null) {
            throw new IllegalStateException("Missing ExtensionRegistry.scanExtensions(Path, boolean)");
        }

        List<AbstractInsnNode> ops = realInsns(scan.instructions);
        for (AbstractInsnNode insn : ops) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/nio/file/Files".equals(mi.owner)
                    && "createDirectories".equals(mi.name)
                    && "(Ljava/nio/file/Path;[Ljava/nio/file/attribute/FileAttribute;)Ljava/nio/file/Path;".equals(mi.desc)) {
                return null;
            }
        }

        int match = -1;
        for (int i = 0; i + 1 < ops.size(); i++) {
            if (isVar(ops.get(i), Opcodes.ALOAD, 0)
                    && ops.get(i + 1) instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/nio/file/Files".equals(mi.owner)
                    && "newDirectoryStream".equals(mi.name)
                    && "(Ljava/nio/file/Path;)Ljava/nio/file/DirectoryStream;".equals(mi.desc)) {
                match = i;
                break;
            }
        }
        if (match < 0) {
            throw new IllegalStateException("Could not locate Files.newDirectoryStream(extensionsPath)");
        }

        // Insert directly before aload 0 (which sits after the try-block start LabelNode, so
        // any IOException from createDirectories is handled by the existing catch (IOException)).
        AbstractInsnNode aload0 = ops.get(match);
        InsnList mkdirs = new InsnList();
        mkdirs.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mkdirs.add(new InsnNode(Opcodes.ICONST_0));
        mkdirs.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/attribute/FileAttribute"));
        mkdirs.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "java/nio/file/Files",
            "createDirectories",
            "(Ljava/nio/file/Path;[Ljava/nio/file/attribute/FileAttribute;)Ljava/nio/file/Path;",
            false));
        mkdirs.add(new InsnNode(Opcodes.POP));
        scan.instructions.insertBefore(aload0, mkdirs);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- Helpers ---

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

    private static AnnotationNode findVisibleAnnotation(MethodNode mn, String desc) {
        if (mn.visibleAnnotations == null) {
            return null;
        }
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (desc.equals(an.desc)) {
                return an;
            }
        }
        return null;
    }

    private static AnnotationNode findFirstAtAnnotation(AnnotationNode wrapOp) {
        Object atVal = getAnnValue(wrapOp, "at");
        if (atVal instanceof AnnotationNode an) {
            return an;
        }
        if (atVal instanceof List<?> list && !list.isEmpty() && list.get(0) instanceof AnnotationNode an) {
            return an;
        }
        return null;
    }

    private static Object getAnnValue(AnnotationNode an, String key) {
        if (an.values == null) {
            return null;
        }
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                return an.values.get(i + 1);
            }
        }
        return null;
    }

    private static void setAnnValue(AnnotationNode an, String key, Object value) {
        if (an.values == null) {
            an.values = new ArrayList<>();
        }
        for (int i = 0; i + 1 < an.values.size(); i += 2) {
            if (key.equals(an.values.get(i))) {
                an.values.set(i + 1, value);
                return;
            }
        }
        an.values.add(key);
        an.values.add(value);
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isClientInterface(AbstractInsnNode n) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == Opcodes.GETSTATIC
            && "minecrafttransportsimulator/mcinterface/InterfaceManager".equals(f.owner)
            && "clientInterface".equals(f.name)
            && "Lminecrafttransportsimulator/mcinterface/IInterfaceClient;".equals(f.desc);
    }

    private static boolean isPacketInterface(AbstractInsnNode n) {
        return n instanceof FieldInsnNode f
            && f.getOpcode() == Opcodes.GETSTATIC
            && "minecrafttransportsimulator/mcinterface/InterfaceManager".equals(f.owner)
            && "packetInterface".equals(f.name)
            && "Lminecrafttransportsimulator/mcinterface/IInterfacePacket;".equals(f.desc);
    }

    private static boolean isGetClientPlayer(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEINTERFACE
            && "minecrafttransportsimulator/mcinterface/IInterfaceClient".equals(m.owner)
            && "getClientPlayer".equals(m.name)
            && "()Lminecrafttransportsimulator/mcinterface/IWrapperPlayer;".equals(m.desc);
    }

    private static boolean isGetClientWorld(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEINTERFACE
            && "minecrafttransportsimulator/mcinterface/IInterfaceClient".equals(m.owner)
            && "getClientWorld".equals(m.name)
            && "()Lminecrafttransportsimulator/mcinterface/AWrapperWorld;".equals(m.desc);
    }

    private static boolean isNewSavedDataReq(AbstractInsnNode n) {
        return n instanceof TypeInsnNode t
            && t.getOpcode() == Opcodes.NEW
            && "minecrafttransportsimulator/packets/instances/PacketWorldSavedDataRequest".equals(t.desc);
    }

    private static boolean isInitSavedDataReq(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKESPECIAL
            && "minecrafttransportsimulator/packets/instances/PacketWorldSavedDataRequest".equals(m.owner)
            && "<init>".equals(m.name)
            && "(Lminecrafttransportsimulator/mcinterface/IWrapperPlayer;)V".equals(m.desc);
    }

    private static boolean isSendToServer(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == Opcodes.INVOKEINTERFACE
            && "minecrafttransportsimulator/mcinterface/IInterfacePacket".equals(m.owner)
            && "sendToServer".equals(m.name)
            && "(Lminecrafttransportsimulator/packets/components/APacketBase;)V".equals(m.desc);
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
    asm_jars = [j for j in jars if j.name in ASM_TARGET_SET]
    if not asm_jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    javac_fallbacks = [
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe"),
    ]
    java_fallbacks = [
        Path(local_app_data) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe",
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe"),
    ]
    javac_bin = find_executable("javac", javac_fallbacks)
    java_bin = find_executable("java", java_fallbacks)

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_client_") as tmp:
        src = Path(tmp) / "SwarmClientPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmClientPatcher", mode] + [str(j) for j in asm_jars]
        return subprocess.run(cmd).returncode


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for i, sec in enumerate(sections):
        if i == 0:
            kept.append(sec.strip("\n"))
            continue
        lines = [
            ln for ln in sec.splitlines()
            if ln and not re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
        ]
        if any(ln.startswith("Name:") for ln in lines) and len(lines) > 1:
            kept.append("\r\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")


def write_zip_entry(zout: zipfile.ZipFile, info: zipfile.ZipInfo, data: bytes) -> None:
    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
    zi.compress_type = info.compress_type
    zi.external_attr = info.external_attr
    zi.flag_bits = info.flag_bits & ~0x08
    zi.comment = info.comment
    zi.extra = info.extra
    if zi.compress_type == zipfile.ZIP_STORED:
        zi.file_size = len(data)
        zi.compress_size = len(data)
        zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
    zout.writestr(zi, data, compress_type=zi.compress_type)


def fix_jeg_animation_obj(node: Any, channel: str | None = None) -> int:
    fixes = 0
    if isinstance(node, dict):
        vec = node.get("vector")
        if (
            isinstance(vec, list)
            and len(vec) == 3
            and all(isinstance(e, str) and EASING_RE.fullmatch(e.strip()) for e in vec)
            and vec[0].strip() == vec[1].strip() == vec[2].strip()
        ):
            easing_name = vec[0].strip()
            node["vector"] = [1, 1, 1] if channel == "scale" else [0, 0, 0]
            if "easing" not in node:
                node["easing"] = easing_name
            fixes += 1
        for k, v in node.items():
            if k in ("rotation", "position", "scale"):
                next_ch: str | None = k
            elif k in ("animations", "bones"):
                next_ch = None
            else:
                next_ch = channel
            fixes += fix_jeg_animation_obj(v, next_ch)
    elif isinstance(node, list):
        for item in node:
            fixes += fix_jeg_animation_obj(item, channel)
    return fixes


def find_bare_ident_triplets(node: Any, path: str = "") -> list[tuple[str, list[Any]]]:
    hits: list[tuple[str, list[Any]]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            hits.extend(find_bare_ident_triplets(v, f"{path}.{k}"))
    elif isinstance(node, list):
        if len(node) == 3 and any(isinstance(e, str) and BARE_IDENT_RE.fullmatch(e.strip()) for e in node):
            hits.append((path, node))
        for i, item in enumerate(node):
            hits.extend(find_bare_ident_triplets(item, f"{path}[{i}]"))
    return hits


def patch_incantation_mcmeta(obj: dict[str, Any]) -> bool:
    pack = obj.get("pack")
    if not isinstance(pack, dict):
        raise ValueError("pack.mcmeta missing 'pack' object")
    changed = False
    if "pack_format" in pack:
        del pack["pack_format"]
        changed = True
    if "supported_formats" in pack:
        del pack["supported_formats"]
        changed = True
    if pack.get("min_format") != [104, 0]:
        pack["min_format"] = [104, 0]
        changed = True
    if pack.get("max_format") != [129, 0]:
        pack["max_format"] = [129, 0]
        changed = True
    return changed


def patch_resources(jars: list[Path]) -> int:
    modified = 0
    for jp in jars:
        fname = jp.name
        if fname not in (JEGN_JAR, INCANT_JAR):
            continue

        replacements: dict[str, bytes] = {}
        has_sigs = False
        jeg_total_fixes = 0

        with zipfile.ZipFile(jp, "r") as zin:
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    has_sigs = True
                    continue
                if fname == JEGN_JAR and name.startswith(JEGN_ANIM_PREFIX) and name.endswith(".animation.json"):
                    raw = zin.read(name)
                    obj = json.loads(raw.decode("utf-8-sig"))
                    fixes = fix_jeg_animation_obj(obj)
                    if fixes > 0:
                        replacements[name] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
                        jeg_total_fixes += fixes
                elif fname == INCANT_JAR and name == "pack.mcmeta":
                    raw = zin.read(name)
                    obj = json.loads(raw.decode("utf-8-sig"))
                    if patch_incantation_mcmeta(obj):
                        replacements[name] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")

        if not replacements and not has_sigs:
            continue

        tmp = jp.with_name(jp.name + ".swarmres.tmp")
        try:
            with zipfile.ZipFile(jp, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    if has_sigs and name == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                    write_zip_entry(zout, info, data)
            os.replace(tmp, jp)
            modified += 1
            if fname == JEGN_JAR:
                print(f"Resource-patched {fname} ({len(replacements)} animation files, {jeg_total_fixes} keyframes)")
            else:
                print(f"Resource-patched {fname} ({', '.join(sorted(replacements))})")
        finally:
            tmp.unlink(missing_ok=True)
    return modified


def check_resources(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            infos = zf.infolist()
            names = {i.filename for i in infos}
            for info in infos:
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    nested_bytes = zf.read(info.filename)
                    try:
                        with zipfile.ZipFile(io.BytesIO(nested_bytes), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {info.filename} :: {nbad}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {info.filename} -> {exc}", file=sys.stderr)
                        issues += 1

            if fname == SUPP_JAR:
                mcfg = json.loads(zf.read("supplementaries.mixins.json").decode("utf-8-sig"))
                if "compat.CompatSodiumFluidRendererMixin" not in mcfg.get("client", []):
                    print(f"MISSING_MIXIN_ENTRY: {fname} :: compat.CompatSodiumFluidRendererMixin", file=sys.stderr)
                    issues += 1
            elif fname == PB_JAR:
                pcfg = json.loads(zf.read("pointblank.mixins.compat.playeranimator.json").decode("utf-8-sig"))
                if "HumanoidModelPlayerAnimatorMixin" not in pcfg.get("client", []):
                    print(f"MISSING_MIXIN_ENTRY: {fname} :: HumanoidModelPlayerAnimatorMixin", file=sys.stderr)
                    issues += 1
            elif fname == JEGN_JAR:
                expected_anims = (
                    "assets/jeg/geckolib/animations/entity/phantom_gunner.animation.json",
                    "assets/jeg/geckolib/animations/entity/terror_phantom.animation.json",
                    "assets/jeg/geckolib/animations/item/primitive_bow.animation.json",
                    "assets/jeg/geckolib/animations/item/rocket_launcher.animation.json",
                    "assets/jeg/geckolib/animations/item/typhoonee.animation.json",
                )
                for ea in expected_anims:
                    if ea not in names:
                        print(f"MISSING_ENTRY: {fname} :: {ea}", file=sys.stderr)
                        issues += 1
                for n in sorted(names):
                    if n.endswith(".animation.json"):
                        try:
                            obj = json.loads(zf.read(n).decode("utf-8-sig"))
                        except ValueError as exc:
                            print(f"INVALID_JSON: {fname} :: {n} -> {exc}", file=sys.stderr)
                            issues += 1
                            continue
                        hits = find_bare_ident_triplets(obj)
                        if hits:
                            print(
                                f"UNPATCHED_ANIM: {fname} :: {n} ({len(hits)} bare-identifier 3-tuple(s), "
                                f"first={hits[0][0]}={hits[0][1]})",
                                file=sys.stderr,
                            )
                            issues += 1
            elif fname == INCANT_JAR:
                if "pack.mcmeta" not in names:
                    print(f"MISSING_ENTRY: {fname} :: pack.mcmeta", file=sys.stderr)
                    issues += 1
                else:
                    try:
                        obj = json.loads(zf.read("pack.mcmeta").decode("utf-8-sig"))
                    except ValueError as exc:
                        print(f"INVALID_JSON: {fname} :: pack.mcmeta -> {exc}", file=sys.stderr)
                        issues += 1
                        continue
                    pack = obj.get("pack", {})
                    if (
                        "pack_format" in pack
                        or "supported_formats" in pack
                        or pack.get("min_format") != [104, 0]
                        or pack.get("max_format") != [129, 0]
                    ):
                        print(f"UNPATCHED_MCMETA: {fname} :: pack={pack}", file=sys.stderr)
                        issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> tuple[list[Path], list[Path]]:
    jars: list[Path] = []
    seen: set[Path] = set()
    mods_dirs: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            mods_dirs.append(p)
            for name in SLICE_A_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in SLICE_A_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars, mods_dirs


def ensure_pointblank_dir(mods_dirs: list[Path], jars: list[Path]) -> None:
    if not any(j.name == PB_JAR for j in jars):
        return
    for md in mods_dirs:
        if md.name.lower() == "mods" and (md / PB_JAR).is_file():
            pb_dir = md.parent / "pointblank"
            if not pb_dir.exists():
                pb_dir.mkdir(parents=True, exist_ok=True)
                print(f"Created directory {pb_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Slice A (MC 26.4) client patcher & verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Slice A jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify Slice A jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars, mods_dirs = collect_target_jars(args.apply)
        if not jars:
            print("No Slice A .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        patch_resources(jars)
        ensure_pointblank_dir(mods_dirs, jars)
        print(f"Slice A --apply completed on {len(jars)} jar(s).")
        return 0

    jars, _ = collect_target_jars(args.check)
    if not jars:
        print("No Slice A .jar files found.", file=sys.stderr)
        return 1
    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_res = check_resources(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_res
    print(f"Checked {len(jars)} Slice A jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
