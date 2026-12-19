#!/usr/bin/env python3
"""Swarm Phase 2m gameplay & log-noise patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.

Target jars (5):
1. `compactmachines-neoforge-7.0.89.jar`:
   - `dev/compactmods/machines/feature/CMFeaturePacks.addOptionalRoomTemplateDataPack`:
     flips `alwaysActive` (`PackSelectionConfig.required`) from `iconst_0` (`false`) to
     `iconst_1` (`true`) so the bundled `basic_templates` datapack (8 room templates:
     colossal, farming, giant, large, normal, small, soaryn, tiny + recipes + advancements,
     `pack.mcmeta` `min_format=129, max_format=129`) is selected automatically by
     `PackRepository.rebuildSelected` on both new and existing worlds.
   - Leaves `addOptionalFeaturePack` (`room_upgrades`) untouched (`iconst_0`).
2. `jegn-1.8.5+neoforge26.4.jar`:
   - `ttv/migami/jeg/event/GunEvents.sendAvailableCommands(ServerPlayer)`:
     replaces the hardcoded 6-line login chat spam body with a single `return;` (no-op).
   - Verifies all other `GunEvents.onPlayerLogin` calls (`MagazineModeServer.login`,
     `grantStartingManual`, `NetworkHandler.sendUiConfig`, `NetworkHandler.sendVehicleData`,
     `restoreVehicleSeat`) remain intact.
3. `waystones-neoforge-26.4-26.4.0.1.jar`:
   - `data/waystones/rs_pieces_spawn_counts/village_ocean.json`:
     changes `"always_spawn_this_many": 1` -> `0` for
     `waystones:village/common/waystone_waterlogged` (keeping
     `"never_spawn_more_than_this_many": 1` and `rs_pool_additions` weight `3`), eliminating
     the terrain-dependent Repurposed Structures `ERROR` when an ocean village cannot fit
     the piece.
4. `neapolitan-26.4-6.1.0.jar`:
   - `data/neapolitan/worldgen/biome/strawberry_fields.json`:
     swaps `minecraft:patch_sugar_cane` and `minecraft:patch_pumpkin` in `features[9]`
     (`vegetal_decoration`) so `patch_pumpkin` precedes `patch_sugar_cane`, matching vanilla
     `plains`/`forest`/`river` order and eliminating the `biolith` feature-order cycle WARN.
5. `trashcans-1.1.2-neoforge-mc26.4.jar`:
   - `com/supermartijn642/trashcans/compat/jei/TrashCansJEIPlugin.getPluginUid()`:
     inlines `net/minecraft/resources/Identifier.fromNamespaceAndPath("trashcans", "jei_plugin")`
     instead of calling `TrashCans.identifier("jei_plugin")`, preventing eager initialization
     of `TrashCans.<clinit>` (`PacketChannel.create("trashcans")`) while `jei` is the active
     mod container (eliminating the `supermartijn642corelib` WARN).

Preserves `ZipEntry.STORED` + exact CRC32 + size on existing `STORED` entries and directory
entries, uses explicit `DEFLATE` level 6 for compressed entries, validates modified bytecode
with `CheckClassAdapter(..., true)`, verifies full stream/CRC and 0 duplicate entries before
`8x500ms` atomic replace, and checks `testzip()`.

Usage:
    python port/tools/patch_swarm_p2m_gameplay_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2m_gameplay_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

COMPACT_MACHINES_JAR = "compactmachines-neoforge-7.0.89.jar"
JEGN_JAR = "jegn-1.8.5+neoforge26.4.jar"
WAYSTONES_JAR = "waystones-neoforge-26.4-26.4.0.1.jar"
NEAPOLITAN_JAR = "neapolitan-26.4-6.1.0.jar"
TRASHCANS_JAR = "trashcans-1.1.2-neoforge-mc26.4.jar"

WAYSTONES_ENTRY = "data/waystones/rs_pieces_spawn_counts/village_ocean.json"
NEAPOLITAN_ENTRY = "data/neapolitan/worldgen/biome/strawberry_fields.json"

ALL_JARS: tuple[str, ...] = (
    COMPACT_MACHINES_JAR,
    JEGN_JAR,
    WAYSTONES_JAR,
    NEAPOLITAN_JAR,
    TRASHCANS_JAR,
)

DEFLATE_LEVEL = 6
REPLACE_ATTEMPTS = 8
REPLACE_SLEEP_S = 0.5

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2mGameplayAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;
    private static final int IO_BUF = 65536;

    // 1. CompactMachines
    private static final String CM_JAR = "compactmachines-neoforge-7.0.89.jar";
    private static final String CM_CLASS = "dev/compactmods/machines/feature/CMFeaturePacks";
    private static final String CM_DESC =
        "(Lnet/neoforged/neoforge/event/AddPackFindersEvent;"
        + "Lnet/minecraft/resources/Identifier;"
        + "Lnet/minecraft/network/chat/Component;)V";
    private static final String PACK_SOURCE_DESC = "Lnet/minecraft/server/packs/repository/PackSource;";
    private static final String PACK_POS = "net/minecraft/server/packs/repository/Pack$Position";
    private static final String PACK_POS_DESC = "L" + PACK_POS + ";";
    private static final String ADD_PACK_EVENT = "net/neoforged/neoforge/event/AddPackFindersEvent";
    private static final String ADD_PACK_DESC =
        "(Lnet/minecraft/resources/Identifier;"
        + "Lnet/minecraft/server/packs/PackType;"
        + "Lnet/minecraft/network/chat/Component;"
        + PACK_SOURCE_DESC + "Z" + PACK_POS_DESC + ")V";

    // 2. Just Enough Guns (jegn)
    private static final String JEGN_JAR = "jegn-1.8.5+neoforge26.4.jar";
    private static final String GUN_EVENTS = "ttv/migami/jeg/event/GunEvents";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String SP_VOID_DESC = "(L" + SERVER_PLAYER + ";)V";
    private static final String LOGIN_DESC =
        "(Lnet/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerLoggedInEvent;)V";

    // 3. TrashCans
    private static final String TRASH_JAR = "trashcans-1.1.2-neoforge-mc26.4.jar";
    private static final String TRASH_JEI = "com/supermartijn642/trashcans/compat/jei/TrashCansJEIPlugin";
    private static final String TRASH_MAIN = "com/supermartijn642/trashcans/TrashCans";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String ID_DESC = "L" + IDENTIFIER + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2mGameplayAsmPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path modsDir = Path.of(args[1]);
        int issues = 0;
        issues += handleJar(modsDir.resolve(CM_JAR), CM_CLASS + ".class", apply,
            SwarmP2mGameplayAsmPatcher::patchCompactMachines);
        issues += handleJar(modsDir.resolve(JEGN_JAR), GUN_EVENTS + ".class", apply,
            SwarmP2mGameplayAsmPatcher::patchGunEvents);
        issues += handleJar(modsDir.resolve(TRASH_JAR), TRASH_JEI + ".class", apply,
            SwarmP2mGameplayAsmPatcher::patchTrashCansJei);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    @FunctionalInterface
    private interface ClassPatcher {
        byte[] patch(byte[] raw, List<String> notes, boolean apply);
    }

    private static int handleJar(Path jarPath, String entryName, boolean apply, ClassPatcher fn)
        throws Exception {
        String fname = jarPath.getFileName().toString();
        if (!Files.isRegularFile(jarPath)) {
            throw new FileNotFoundException("Missing jar: " + jarPath);
        }
        byte[] original;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) {
                throw new FileNotFoundException("Missing " + entryName + " in " + fname);
            }
            original = readAll(zf.getInputStream(ze));
        }
        List<String> notes = new ArrayList<>();
        byte[] updated = fn.patch(original, notes, apply);
        if (!apply) {
            if (notes.isEmpty()) {
                // Validate existing patched class bytes with CheckClassAdapter(..., true)
                new ClassReader(original).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                System.out.println("OK " + fname + " :: " + entryName);
            } else {
                for (String note : notes) {
                    System.out.println("ASM_ISSUE: " + fname + " :: " + note);
                }
            }
            return notes.size();
        }
        if (updated == null) {
            System.out.println("ALREADY_PATCHED " + fname + " :: " + entryName);
            return 0;
        }
        rewriteJarSingleEntry(jarPath, entryName, updated);
        System.out.println("PATCHED " + fname + " :: " + entryName + " (" + String.join("; ", notes) + ")");
        return 0;
    }

    // 1. CompactMachines: flip iconst_0 -> iconst_1 in addOptionalRoomTemplateDataPack
    private static byte[] patchCompactMachines(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);

        // Ensure sibling addOptionalFeaturePack (room_upgrades) stays untouched (iconst_0)
        MethodNode featMethod = requireMethod(cn, "addOptionalFeaturePack", CM_DESC);
        AbstractInsnNode featFlag = findAddPackAlwaysActiveInsn(
            featMethod, "net/minecraft/server/packs/repository/PackSource", "FEATURE");
        if (featFlag.getOpcode() != Opcodes.ICONST_0) {
            throw new IllegalStateException(
                "Unexpected opcode in CMFeaturePacks.addOptionalFeaturePack alwaysActive: "
                    + featFlag.getOpcode());
        }

        MethodNode tplMethod = requireMethod(cn, "addOptionalRoomTemplateDataPack", CM_DESC);
        AbstractInsnNode tplFlag = findAddPackAlwaysActiveInsn(
            tplMethod, CM_CLASS, "OPTIONAL_ROOM_TEMPLATES");
        int op = tplFlag.getOpcode();
        if (op == Opcodes.ICONST_1) {
            return null;
        }
        if (op != Opcodes.ICONST_0) {
            throw new IllegalStateException(
                "Unexpected opcode in CMFeaturePacks.addOptionalRoomTemplateDataPack alwaysActive: " + op);
        }
        notes.add("CMFeaturePacks.addOptionalRoomTemplateDataPack alwaysActive: iconst_0 -> iconst_1");
        if (!apply) {
            return null;
        }
        tplMethod.instructions.set(tplFlag, new InsnNode(Opcodes.ICONST_1));
        return emitClass(cr, cn);
    }

    private static AbstractInsnNode findAddPackAlwaysActiveInsn(
        MethodNode mn, String sourceOwner, String sourceField) {
        List<AbstractInsnNode> real = realInsns(mn);
        AbstractInsnNode match = null;
        for (int i = 0; i + 3 < real.size(); i++) {
            AbstractInsnNode a = real.get(i);
            AbstractInsnNode b = real.get(i + 1);
            AbstractInsnNode c = real.get(i + 2);
            AbstractInsnNode d = real.get(i + 3);
            if (a instanceof FieldInsnNode fa
                && fa.getOpcode() == Opcodes.GETSTATIC
                && sourceOwner.equals(fa.owner)
                && sourceField.equals(fa.name)
                && PACK_SOURCE_DESC.equals(fa.desc)
                && (b.getOpcode() == Opcodes.ICONST_0 || b.getOpcode() == Opcodes.ICONST_1)
                && c instanceof FieldInsnNode fc
                && fc.getOpcode() == Opcodes.GETSTATIC
                && PACK_POS.equals(fc.owner)
                && "TOP".equals(fc.name)
                && PACK_POS_DESC.equals(fc.desc)
                && d instanceof MethodInsnNode md
                && md.getOpcode() == Opcodes.INVOKEVIRTUAL
                && ADD_PACK_EVENT.equals(md.owner)
                && "addPackFinders".equals(md.name)
                && ADD_PACK_DESC.equals(md.desc)) {
                if (match != null) {
                    throw new IllegalStateException("Multiple addPackFinders matches in " + mn.name);
                }
                match = b;
            }
        }
        if (match == null) {
            throw new IllegalStateException("Expected addPackFinders sequence not found in " + mn.name);
        }
        return match;
    }

    // 2. jegn: replace GunEvents.sendAvailableCommands body with return;
    private static byte[] patchGunEvents(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);

        // Guard: verify onPlayerLogin retains all non-chat login logic
        MethodNode login = requireMethod(cn, "onPlayerLogin", LOGIN_DESC);
        requireCall(login, Opcodes.INVOKESTATIC, "ttv/migami/jeg/gun/MagazineModeServer", "login", SP_VOID_DESC);
        requireCall(login, Opcodes.INVOKESTATIC, GUN_EVENTS, "grantStartingManual", SP_VOID_DESC);
        requireCall(login, Opcodes.INVOKESTATIC, "ttv/migami/jeg/network/NetworkHandler", "sendUiConfig", SP_VOID_DESC);
        requireCall(login, Opcodes.INVOKESTATIC, "ttv/migami/jeg/network/NetworkHandler", "sendVehicleData", SP_VOID_DESC);
        requireCall(login, Opcodes.INVOKESTATIC, GUN_EVENTS, "restoreVehicleSeat", SP_VOID_DESC);

        MethodNode mn = requireMethod(cn, "sendAvailableCommands", SP_VOID_DESC);
        if ((mn.access & Opcodes.ACC_STATIC) == 0) {
            throw new IllegalStateException("GunEvents.sendAvailableCommands is not static");
        }
        List<AbstractInsnNode> real = realInsns(mn);
        boolean noTryCatch = mn.tryCatchBlocks == null || mn.tryCatchBlocks.isEmpty();
        if (real.size() == 1 && real.get(0).getOpcode() == Opcodes.RETURN && noTryCatch) {
            return null;
        }
        boolean sendsChat = hasCall(mn, Opcodes.INVOKEVIRTUAL, SERVER_PLAYER,
            "sendSystemMessage", "(Lnet/minecraft/network/chat/Component;)V");
        if (!sendsChat || real.isEmpty() || real.get(real.size() - 1).getOpcode() != Opcodes.RETURN) {
            throw new IllegalStateException("Unexpected GunEvents.sendAvailableCommands body");
        }
        notes.add("GunEvents.sendAvailableCommands: replace " + real.size() + " insns with return");
        if (!apply) {
            return null;
        }
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 1;
        return emitClass(cr, cn);
    }

    // 3. TrashCans: inline Identifier.fromNamespaceAndPath("trashcans", "jei_plugin")
    private static byte[] patchTrashCansJei(byte[] raw, List<String> notes, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM_API);
        cr.accept(cn, 0);

        MethodNode mn = requireMethod(cn, "getPluginUid", "()" + ID_DESC);
        List<AbstractInsnNode> real = realInsns(mn);

        if (real.size() == 4
            && isStringLdc(real.get(0), "trashcans")
            && isStringLdc(real.get(1), "jei_plugin")
            && isMethod(real.get(2), Opcodes.INVOKESTATIC, IDENTIFIER,
                "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)" + ID_DESC)
            && real.get(3).getOpcode() == Opcodes.ARETURN) {
            return null;
        }
        if (real.size() != 3
            || !isStringLdc(real.get(0), "jei_plugin")
            || !isMethod(real.get(1), Opcodes.INVOKESTATIC, TRASH_MAIN,
                "identifier", "(Ljava/lang/String;)" + ID_DESC)
            || real.get(2).getOpcode() != Opcodes.ARETURN) {
            throw new IllegalStateException(
                "Unexpected TrashCansJEIPlugin.getPluginUid body (real insns=" + real.size() + ")");
        }
        notes.add("TrashCansJEIPlugin.getPluginUid: inline Identifier.fromNamespaceAndPath(\"trashcans\", \"jei_plugin\")");
        if (!apply) {
            return null;
        }
        mn.instructions.insertBefore(real.get(0), new LdcInsnNode("trashcans"));
        mn.instructions.set(real.get(1), new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            IDENTIFIER,
            "fromNamespaceAndPath",
            "(Ljava/lang/String;Ljava/lang/String;)" + ID_DESC,
            false));
        mn.maxStack = Math.max(mn.maxStack, 2);
        return emitClass(cr, cn);
    }

    private static byte[] emitClass(ClassReader cr, ClassNode cn) {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        return out;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() >= 0) {
                out.add(insn);
            }
        }
        return out;
    }

    private static boolean isStringLdc(AbstractInsnNode insn, String expected) {
        return insn instanceof LdcInsnNode ldc && expected.equals(ldc.cst);
    }

    private static boolean isMethod(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof MethodInsnNode mi
            && mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc);
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (isMethod(insn, opcode, owner, name, desc)) return true;
        }
        return false;
    }

    private static void requireCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        if (!hasCall(mn, opcode, owner, name, desc)) {
            throw new IllegalStateException(
                "Missing expected call " + owner + "." + name + desc + " in " + mn.name);
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static void rewriteJarSingleEntry(Path jarPath, String targetEntry, byte[] newBytes)
        throws IOException, InterruptedException {
        String fname = jarPath.getFileName().toString();
        Path tmp = jarPath.resolveSibling(fname + ".swarmp2mgameplay.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(
                     new BufferedOutputStream(Files.newOutputStream(tmp), IO_BUF))) {
                zos.setLevel(DEFLATE_LEVEL);
                boolean hadSig = false;
                Enumeration<? extends ZipEntry> scan = zf.entries();
                while (scan.hasMoreElements()) {
                    if (isSignatureFile(scan.nextElement().getName())) {
                        hadSig = true;
                        break;
                    }
                }
                Set<String> seen = new HashSet<>();
                byte[] copyBuf = new byte[IO_BUF];
                boolean replaced = false;
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (!seen.add(name)) {
                        throw new IOException("Duplicate ZIP entry in " + fname + ": " + name);
                    }
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    if (targetEntry.equals(name)) {
                        writeEntryBytes(zos, name, newBytes, in.getMethod(), in.getTime());
                        replaced = true;
                    } else if (hadSig && "META-INF/MANIFEST.MF".equals(name)) {
                        byte[] stripped = stripManifestDigests(readAll(zf.getInputStream(in)));
                        writeEntryBytes(zos, name, stripped, in.getMethod(), in.getTime());
                    } else if (in.getMethod() == ZipEntry.STORED || name.endsWith("/")) {
                        byte[] data = name.endsWith("/") ? new byte[0] : readAll(zf.getInputStream(in));
                        writeEntryBytes(zos, name, data, ZipEntry.STORED, in.getTime());
                    } else {
                        ZipEntry out = new ZipEntry(name);
                        if (in.getTime() >= 0) out.setTime(in.getTime());
                        out.setMethod(ZipEntry.DEFLATED);
                        zos.putNextEntry(out);
                        try (InputStream is = zf.getInputStream(in)) {
                            int n;
                            while ((n = is.read(copyBuf)) >= 0) {
                                zos.write(copyBuf, 0, n);
                            }
                        }
                        zos.closeEntry();
                    }
                }
                if (!replaced) {
                    throw new IOException("Target entry not written: " + targetEntry);
                }
            }
            verifyZip(tmp);
            moveWithRetry(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void verifyZip(Path path) throws IOException {
        Set<String> seen = new HashSet<>();
        byte[] buf = new byte[IO_BUF];
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) {
                    throw new IOException("Duplicate ZIP entry after rewrite: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    while (is.read(buf) >= 0) {
                        // full stream + CRC verification
                    }
                }
            }
        }
    }

    private static void writeEntryBytes(ZipOutputStream zos, String name, byte[] data, int origMethod, long time)
        throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) out.setTime(time);
        if (origMethod == ZipEntry.STORED || name.endsWith("/")) {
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
        if (data.length > 0) zos.write(data);
        zos.closeEntry();
    }

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) return false;
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) continue;
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) continue;
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) continue;
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[IO_BUF];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable.")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    required = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in required:
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in required):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = [info.filename for info in zf.infolist()]
        if len(names) != len(set(names)):
            seen: set[str] = set()
            dups = [n for n in names if n in seen or seen.add(n)]
            raise RuntimeError(f"DUPLICATE_ZIP_ENTRIES: {jar_path.name} -> {dups[:5]}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def is_signature_file(name: str) -> bool:
    up = name.upper()
    return up.startswith("META-INF/") and up.endswith((".SF", ".DSA", ".RSA", ".EC"))


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    blocks = [b for b in text.split("\n\n") if b.strip()]
    out_blocks: list[str] = []
    for idx, block in enumerate(blocks):
        lines = block.split("\n")
        if idx == 0:
            kept = [ln for ln in lines if "-Digest-Manifest" not in ln]
            out_blocks.append("\r\n".join(kept))
        elif not any("-Digest:" in ln or "-Digest-Manifest" in ln for ln in lines):
            out_blocks.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_blocks) + "\r\n\r\n").encode("utf-8")


def replace_with_retry(src: Path, dst: Path) -> None:
    last_err: OSError | None = None
    for _ in range(REPLACE_ATTEMPTS):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            last_err = exc
            time.sleep(REPLACE_SLEEP_S)
    assert last_err is not None
    raise last_err


def rewrite_jar_json(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp = jar_path.with_name(jar_path.name + ".swarmp2mgameplay.tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            infos = zin.infolist()
            had_sig = any(is_signature_file(i.filename) for i in infos)
            seen: set[str] = set()
            replaced = False
            with zipfile.ZipFile(
                tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
            ) as zout:
                for info in infos:
                    name = info.filename
                    if name in seen:
                        raise RuntimeError(f"Duplicate ZIP entry in {jar_path.name}: {name}")
                    seen.add(name)
                    if is_signature_file(name):
                        continue
                    if name == entry_name:
                        data = new_bytes
                        replaced = True
                    elif had_sig and name == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(zin.read(info))
                    elif info.is_dir():
                        data = b""
                    else:
                        data = zin.read(info)
                    out_info = zipfile.ZipInfo(filename=name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    if info.compress_type == zipfile.ZIP_STORED or info.is_dir():
                        out_info.compress_type = zipfile.ZIP_STORED
                        zout.writestr(out_info, data)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compresslevel=DEFLATE_LEVEL)
            if not replaced:
                raise RuntimeError(f"Missing target entry {entry_name} in {jar_path.name}")
        verify_zip_integrity(tmp)
        replace_with_retry(tmp, jar_path)
    finally:
        if tmp.exists():
            tmp.unlink()


def patch_waystones_village_ocean(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(WAYSTONES_ENTRY)
    text = raw.decode("utf-8")
    obj = json.loads(text)
    if obj.get("target_structure") != "repurposed_structures:village_ocean":
        raise RuntimeError(f"Unexpected target_structure in {WAYSTONES_ENTRY}")
    counts = obj.get("pieces_spawn_counts")
    if not isinstance(counts, list):
        raise RuntimeError(f"Missing pieces_spawn_counts list in {WAYSTONES_ENTRY}")
    matches = [
        item for item in counts
        if isinstance(item, dict)
        and item.get("nbt_piece_name") == "waystones:village/common/waystone_waterlogged"
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Expected 1 waystone_waterlogged entry, found {len(matches)}")
    entry = matches[0]
    if entry.get("never_spawn_more_than_this_many") != 1:
        raise RuntimeError(
            f"Unexpected never_spawn_more_than_this_many={entry.get('never_spawn_more_than_this_many')}"
        )
    cur = entry.get("always_spawn_this_many")
    if cur == 0:
        tag = "ALREADY_PATCHED" if apply else "OK"
        print(f"{tag} {jar_path.name} :: {WAYSTONES_ENTRY}")
        return 0
    if cur != 1:
        raise RuntimeError(f"Unexpected always_spawn_this_many={cur}")
    if not apply:
        print(
            f"JSON_ISSUE: {jar_path.name} :: {WAYSTONES_ENTRY} "
            "always_spawn_this_many is 1 (expected 0)"
        )
        return 1
    needle = '"always_spawn_this_many": 1'
    if text.count(needle) == 1:
        new_text = text.replace(needle, '"always_spawn_this_many": 0', 1)
    else:
        entry["always_spawn_this_many"] = 0
        nl = "\r\n" if "\r\n" in text else "\n"
        new_text = json.dumps(obj, indent=2).replace("\n", nl)
        if text.endswith("\n"):
            new_text += nl
    parsed = json.loads(new_text)
    if parsed["pieces_spawn_counts"][counts.index(entry)]["always_spawn_this_many"] != 0:
        raise RuntimeError("Post-edit verification failed for waystones village_ocean.json")
    rewrite_jar_json(jar_path, WAYSTONES_ENTRY, new_text.encode("utf-8"))
    print(f"PATCHED {jar_path.name} :: {WAYSTONES_ENTRY} (always_spawn_this_many: 1 -> 0)")
    return 0


def patch_neapolitan_strawberry_fields(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(NEAPOLITAN_ENTRY)
    text = raw.decode("utf-8")
    obj = json.loads(text)
    features = obj.get("features")
    if not isinstance(features, list) or len(features) <= 9 or not isinstance(features[9], list):
        raise RuntimeError(f"Unexpected features structure in {NEAPOLITAN_ENTRY}")
    step9 = features[9]
    sugar = "minecraft:patch_sugar_cane"
    pumpkin = "minecraft:patch_pumpkin"
    if step9.count(sugar) != 1 or step9.count(pumpkin) != 1:
        raise RuntimeError(f"Expected 1 occurrence each of {sugar} and {pumpkin} in features[9]")
    idx_sugar = step9.index(sugar)
    idx_pumpkin = step9.index(pumpkin)
    if idx_pumpkin < idx_sugar:
        tag = "ALREADY_PATCHED" if apply else "OK"
        print(f"{tag} {jar_path.name} :: {NEAPOLITAN_ENTRY}")
        return 0
    if not apply:
        print(
            f"JSON_ISSUE: {jar_path.name} :: {NEAPOLITAN_ENTRY} "
            f"features[9]: patch_sugar_cane[{idx_sugar}] precedes patch_pumpkin[{idx_pumpkin}]"
        )
        return 1
    nl = "\r\n" if "\r\n" in text else "\n"
    expected_step9 = list(step9)
    expected_step9[idx_sugar], expected_step9[idx_pumpkin] = pumpkin, sugar
    pair_old = f'      "{sugar}",{nl}      "{pumpkin}",'
    pair_new = f'      "{pumpkin}",{nl}      "{sugar}",'
    if idx_sugar + 1 == idx_pumpkin and text.count(pair_old) == 1:
        new_text = text.replace(pair_old, pair_new, 1)
    else:
        features[9] = expected_step9
        new_text = json.dumps(obj, indent=2).replace("\n", nl)
        if text.endswith("\n"):
            new_text += nl
    parsed = json.loads(new_text)
    if parsed["features"][9] != expected_step9:
        raise RuntimeError("Post-edit verification failed for neapolitan strawberry_fields.json")
    rewrite_jar_json(jar_path, NEAPOLITAN_ENTRY, new_text.encode("utf-8"))
    print(
        f"PATCHED {jar_path.name} :: {NEAPOLITAN_ENTRY} "
        f"(swapped features[9][{idx_sugar}]/{idx_pumpkin}: patch_pumpkin before patch_sugar_cane)"
    )
    return 0


def run_asm_tool(mode: str, mods_dir: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2m_gameplay_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2mGameplayAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            check=False,
        )
        if comp.returncode != 0:
            err = (comp.stdout + comp.stderr).decode("utf-8", errors="replace")
            print("javac failed:\n" + err, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2mGameplayAsmPatcher", mode, str(mods_dir)],
            check=False,
        )
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2m gameplay & log-noise patcher (MC 26.4)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    apply = bool(args.apply)
    mode = "apply" if apply else "check"
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"MISSING_MODS_DIR: {mods_dir}", file=sys.stderr)
        return 1
    for jar_name in ALL_JARS:
        jp = mods_dir / jar_name
        if not jp.is_file():
            print(f"MISSING_JAR: {jp}", file=sys.stderr)
            return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, mods_dir, args.asm_dir)
    if rc != 0:
        if mode == "check":
            # Also report any JSON issues in the same check pass
            patch_waystones_village_ocean(mods_dir / WAYSTONES_JAR, False)
            patch_neapolitan_strawberry_fields(mods_dir / NEAPOLITAN_JAR, False)
        return rc

    issues = 0
    issues += patch_waystones_village_ocean(mods_dir / WAYSTONES_JAR, apply)
    issues += patch_neapolitan_strawberry_fields(mods_dir / NEAPOLITAN_JAR, apply)
    if issues > 0:
        return 1

    if not apply:
        for jar_name in ALL_JARS:
            verify_zip_integrity(mods_dir / jar_name)
        dt = time.monotonic() - t0
        print(f"Checked {len(ALL_JARS)} jars: 0 problem(s) ({dt:.2f}s).")
    else:
        dt = time.monotonic() - t0
        print(f"Apply complete across {len(ALL_JARS)} jars ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
