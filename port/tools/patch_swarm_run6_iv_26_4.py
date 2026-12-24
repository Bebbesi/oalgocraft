#!/usr/bin/env python3
"""Swarm Run 6 (MC 26.4 / NeoForge 26.4.0.32-beta) Immersive Vehicles N8 patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/Immersive-Vehicles-26.4-24.0.0.jar

Root cause (N8):
  In MC 26.4, Entity.getId() throws IllegalStateException
  ("Tried to access entity ID before ID assignment") while Entity.id == 0, and
  both Entity.hashCode() and Entity.equals(Object) call getId().

Changes (only 2 classes modified; WrapperWorld & InterfaceSound from #14 untouched):
1. mcinterface261/WrapperPlayer.class:
   - <clinit>: switch playerClientWrappers and playerServerWrappers from
     java/util/HashMap to java/util/IdentityHashMap (both typed java/util/Map,
     strictly split by level.isClientSide()).
   - getLeashedEntity(): replace `this.player.equals(mob.getLeashHolder())`
     (`invokevirtual Player.equals` + `ifeq`) with reference comparison
     (`if_acmpne`), matching same-level identity and avoiding Entity.getId().
2. mcinterface261/WrapperEntity.class:
   - <clinit>: switch entityClientWrappers and entityServerWrappers from
     java/util/HashMap to java/util/IdentityHashMap (both typed java/util/Map,
     strictly split by level.isClientSide()).
   - hashCode(): return System.identityHashCode(this.entity) instead of
     this.entity.hashCode() (stable across Entity.setId() and never throws).
   - equals(Object): return this.entity == (o instanceof WrapperEntity w ? w.entity : o)
     instead of delegating to Entity.equals(Object), protecting all 5 MTS
     HashMap/HashSet<IWrapperEntity|IWrapperPlayer> collections
     (AEntityD_Definable.playersInteracting, PartEffector.entityItems, and
     ItemRoadComponent.lastRoadGen{Position,Rotation,Clicked}*) as well as any
     wrapper equality checks without touching MTS classes.

All other 16 mcinterface261 classes with Hash*/Map/Set (including the 8 listed in
swarm_verify_report.md) were audited and hold non-Entity keys (or already use
IdentityHashMap).

Usage:
  python port/tools/patch_swarm_run6_iv_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run6_iv_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

from jar_tools import is_signature_entry

IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
TARGET_JARS = (IV_JAR,)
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
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun6IvPatcher {
    private static final String IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar";

    private static final String WP_ENTRY = "mcinterface261/WrapperPlayer.class";
    private static final String WP_OWNER = "mcinterface261/WrapperPlayer";
    private static final String WE_ENTRY = "mcinterface261/WrapperEntity.class";
    private static final String WE_OWNER = "mcinterface261/WrapperEntity";

    private static final String HASH_MAP = "java/util/HashMap";
    private static final String IDENTITY_HASH_MAP = "java/util/IdentityHashMap";
    private static final String MAP_DESC = "Ljava/util/Map;";
    private static final String MC_ENTITY = "net/minecraft/world/entity/Entity";
    private static final String MC_ENTITY_DESC = "Lnet/minecraft/world/entity/Entity;";
    private static final String MC_PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String MC_PLAYER_DESC = "Lnet/minecraft/world/entity/player/Player;";
    private static final String MC_MOB = "net/minecraft/world/entity/Mob";
    private static final String OBJECT = "java/lang/Object";
    private static final String IWRAPPER_ENTITY_DESC = "Lminecrafttransportsimulator/mcinterface/IWrapperEntity;";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun6IvPatcher <apply|check> <jar>...");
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
            if (IV_JAR.equals(jarName)) {
                problems += processJar(jarPath, jarName, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original);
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
            problems += handleEntry(zf, jarName, WP_ENTRY, apply, replacements, SwarmRun6IvPatcher::patchWrapperPlayer);
            problems += handleEntry(zf, jarName, WE_ENTRY, apply, replacements, SwarmRun6IvPatcher::patchWrapperEntity);
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun6iv.tmp");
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
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED || name.endsWith(".jar"));
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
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

    // --- 1. WrapperPlayer ---

    private static byte[] patchWrapperPlayer(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;

        changed |= swapStaticMapInitsToIdentity(
            cn, WP_OWNER, Set.of("playerClientWrappers", "playerServerWrappers"));
        changed |= patchGetLeashedEntity(cn);

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean patchGetLeashedEntity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getLeashedEntity", "()" + IWRAPPER_ENTITY_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing WrapperPlayer.getLeashedEntity()");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        for (int i = 0; i + 5 < ops.size(); i++) {
            if (isVar(ops.get(i), Opcodes.ALOAD, 0)
                    && isField(ops.get(i + 1), Opcodes.GETFIELD, WP_OWNER, "player", MC_PLAYER_DESC)
                    && isVar(ops.get(i + 2), Opcodes.ALOAD, 2)
                    && isMethod(ops.get(i + 3), Opcodes.INVOKEVIRTUAL, MC_MOB, "getLeashHolder", "()" + MC_ENTITY_DESC)) {
                AbstractInsnNode n4 = ops.get(i + 4);
                if (isMethod(n4, Opcodes.INVOKEVIRTUAL, MC_PLAYER, "equals", "(Ljava/lang/Object;)Z")
                        && ops.get(i + 5) instanceof JumpInsnNode jmp
                        && jmp.getOpcode() == Opcodes.IFEQ) {
                    mn.instructions.insertBefore(n4, new JumpInsnNode(Opcodes.IF_ACMPNE, jmp.label));
                    mn.instructions.remove(n4);
                    mn.instructions.remove(jmp);
                    return true;
                }
                if (n4 instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IF_ACMPNE) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("Unexpected WrapperPlayer.getLeashedEntity() leash-holder check");
    }

    // --- 2. WrapperEntity ---

    private static byte[] patchWrapperEntity(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean changed = false;

        changed |= swapStaticMapInitsToIdentity(
            cn, WE_OWNER, Set.of("entityClientWrappers", "entityServerWrappers"));
        changed |= patchWrapperEntityHashCode(cn);
        changed |= patchWrapperEntityEquals(cn);

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean patchWrapperEntityHashCode(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hashCode", "()I");
        if (mn == null) {
            throw new IllegalStateException("Missing WrapperEntity.hashCode()");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        if (ops.size() != 4
                || !isVar(ops.get(0), Opcodes.ALOAD, 0)
                || !isField(ops.get(1), Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC)
                || ops.get(3).getOpcode() != Opcodes.IRETURN) {
            throw new IllegalStateException("Unexpected WrapperEntity.hashCode() bytecode");
        }
        AbstractInsnNode call = ops.get(2);
        if (isMethod(call, Opcodes.INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I")) {
            return false;
        }
        if (isMethod(call, Opcodes.INVOKEVIRTUAL, MC_ENTITY, "hashCode", "()I")) {
            mn.instructions.set(
                call,
                new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/lang/System", "identityHashCode", "(Ljava/lang/Object;)I", false));
            return true;
        }
        throw new IllegalStateException("Unexpected WrapperEntity.hashCode() invoke instruction");
    }

    private static boolean patchWrapperEntityEquals(ClassNode cn) {
        MethodNode mn = findMethod(cn, "equals", "(Ljava/lang/Object;)Z");
        if (mn == null) {
            throw new IllegalStateException("Missing WrapperEntity.equals(Object)");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        if (isPatchedWrapperEntityEquals(ops)) {
            return false;
        }
        if (!isOriginalWrapperEntityEquals(ops)) {
            throw new IllegalStateException("Unexpected WrapperEntity.equals(Object) bytecode");
        }

        InsnList insns = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lRaw = new LabelNode();
        LabelNode lCmp = new LabelNode();
        LabelNode lFalse = new LabelNode();

        insns.add(lStart);
        insns.add(new LineNumberNode(92, lStart));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, WE_OWNER));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRaw));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, WE_OWNER));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lCmp));

        insns.add(lRaw);
        insns.add(new FrameNode(
            Opcodes.F_FULL, 2, new Object[] {WE_OWNER, OBJECT}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        insns.add(lCmp);
        insns.add(new FrameNode(
            Opcodes.F_FULL, 3, new Object[] {WE_OWNER, OBJECT, OBJECT}, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IRETURN));

        insns.add(lFalse);
        insns.add(new FrameNode(
            Opcodes.F_FULL, 3, new Object[] {WE_OWNER, OBJECT, OBJECT}, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.maxStack = 2;
        mn.maxLocals = 3;
        return true;
    }

    private static boolean isOriginalWrapperEntityEquals(List<AbstractInsnNode> ops) {
        return ops.size() == 12
            && isVar(ops.get(0), Opcodes.ALOAD, 0)
            && isField(ops.get(1), Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC)
            && isVar(ops.get(2), Opcodes.ALOAD, 1)
            && (ops.get(3) instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.INSTANCEOF && WE_OWNER.equals(t1.desc))
            && ops.get(4).getOpcode() == Opcodes.IFEQ
            && isVar(ops.get(5), Opcodes.ALOAD, 1)
            && (ops.get(6) instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && WE_OWNER.equals(t2.desc))
            && isField(ops.get(7), Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC)
            && ops.get(8).getOpcode() == Opcodes.GOTO
            && isVar(ops.get(9), Opcodes.ALOAD, 1)
            && isMethod(ops.get(10), Opcodes.INVOKEVIRTUAL, MC_ENTITY, "equals", "(Ljava/lang/Object;)Z")
            && ops.get(11).getOpcode() == Opcodes.IRETURN;
    }

    private static boolean isPatchedWrapperEntityEquals(List<AbstractInsnNode> ops) {
        return ops.size() == 18
            && isVar(ops.get(0), Opcodes.ALOAD, 1)
            && (ops.get(1) instanceof TypeInsnNode t1 && t1.getOpcode() == Opcodes.INSTANCEOF && WE_OWNER.equals(t1.desc))
            && ops.get(2).getOpcode() == Opcodes.IFEQ
            && isVar(ops.get(3), Opcodes.ALOAD, 1)
            && (ops.get(4) instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.CHECKCAST && WE_OWNER.equals(t2.desc))
            && isField(ops.get(5), Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC)
            && isVar(ops.get(6), Opcodes.ASTORE, 2)
            && ops.get(7).getOpcode() == Opcodes.GOTO
            && isVar(ops.get(8), Opcodes.ALOAD, 1)
            && isVar(ops.get(9), Opcodes.ASTORE, 2)
            && isVar(ops.get(10), Opcodes.ALOAD, 0)
            && isField(ops.get(11), Opcodes.GETFIELD, WE_OWNER, "entity", MC_ENTITY_DESC)
            && isVar(ops.get(12), Opcodes.ALOAD, 2)
            && ops.get(13).getOpcode() == Opcodes.IF_ACMPNE
            && ops.get(14).getOpcode() == Opcodes.ICONST_1
            && ops.get(15).getOpcode() == Opcodes.IRETURN
            && ops.get(16).getOpcode() == Opcodes.ICONST_0
            && ops.get(17).getOpcode() == Opcodes.IRETURN;
    }

    // --- Shared <clinit> HashMap -> IdentityHashMap helper ---

    private static boolean swapStaticMapInitsToIdentity(ClassNode cn, String owner, Set<String> fieldNames) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            throw new IllegalStateException("Missing <clinit> in " + owner);
        }
        List<AbstractInsnNode> ops = realInsns(clinit.instructions);
        boolean changed = false;
        int matched = 0;

        for (int i = 0; i + 3 < ops.size(); i++) {
            AbstractInsnNode n0 = ops.get(i);
            AbstractInsnNode n1 = ops.get(i + 1);
            AbstractInsnNode n2 = ops.get(i + 2);
            AbstractInsnNode n3 = ops.get(i + 3);
            if (!(n3 instanceof FieldInsnNode fi)
                    || fi.getOpcode() != Opcodes.PUTSTATIC
                    || !owner.equals(fi.owner)
                    || !fieldNames.contains(fi.name)
                    || !MAP_DESC.equals(fi.desc)) {
                continue;
            }
            if (!(n0 instanceof TypeInsnNode ti)
                    || ti.getOpcode() != Opcodes.NEW
                    || n1.getOpcode() != Opcodes.DUP
                    || !(n2 instanceof MethodInsnNode mi)
                    || mi.getOpcode() != Opcodes.INVOKESPECIAL
                    || !"<init>".equals(mi.name)
                    || !"()V".equals(mi.desc)) {
                throw new IllegalStateException("Unexpected initializer for " + owner + "." + fi.name);
            }
            if (IDENTITY_HASH_MAP.equals(ti.desc) && IDENTITY_HASH_MAP.equals(mi.owner)) {
                matched++;
            } else if (HASH_MAP.equals(ti.desc) && HASH_MAP.equals(mi.owner)) {
                ti.desc = IDENTITY_HASH_MAP;
                mi.owner = IDENTITY_HASH_MAP;
                changed = true;
                matched++;
            } else {
                throw new IllegalStateException(
                    "Unexpected map type " + ti.desc + " for " + owner + "." + fi.name);
            }
        }
        if (matched != fieldNames.size()) {
            throw new IllegalStateException(
                "Expected " + fieldNames.size() + " static Map inits in " + owner + ", matched " + matched);
        }
        return changed;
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
    with tempfile.TemporaryDirectory(prefix="swarm_run6_iv_") as tmp:
        src = Path(tmp) / "SwarmRun6IvPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun6IvPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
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
                if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                    print(f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename}", file=sys.stderr)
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
    parser = argparse.ArgumentParser(description="Swarm Run 6 (MC 26.4) Immersive Vehicles N8 patcher.")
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
        print(f"Run 6 IV --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
