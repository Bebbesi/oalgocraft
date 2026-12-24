#!/usr/bin/env python3
"""Swarm Run 4 (MC 26.4 / NeoForge 26.4.0.32-beta) login & Quark recipe patcher.

Deterministic, idempotent --apply / --check script covering ONLY:

1. tacz-neoforge-26.4-1.2.0-hotfix2.jar -> JiJ
   META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar [N2]:
   - com/github/mcmodderanchor/simplebedrockmodel/v1/particle/debug/ParticleDebugCommand:
     In MC 26.4, ClientCommandHandler.mergeServerCommands calls
     CustomSuggestion.unwrapOrThrow(provider) -> serializable().type() on every client
     command argument suggestion provider. ParticleDebugCommand passed a raw Brigadier
     SuggestionProvider lambda twice (onRegisterClientCommands pc 18->23, pc 91->96),
     aborting ClientboundLoginPacket and skipping 37/40 LoggingIn listeners.
     Fix:
       * Make ParticleDebugCommand implement the non-sealed subinterface
         net.minecraft.commands.suggestions.ServerOnlyCustomSuggestion
         (CustomSuggestion itself is sealed in module minecraft and rejects
         cross-module direct implementors; upgrades any prior direct
         CustomSuggestion interface entry).
       * Override public generate(CommandContext, SuggestionsBuilder) AND implement
         public generate(MinecraftServer, CommandContext, SuggestionsBuilder), both
         delegating to ParticleDebugCommand.suggestParticleEffects(ctx, builder) so
         it never dereferences SuggestionContext.server().
       * Override public serializable() returning new SuggestLiteralString(List.of()).
         (Using an actual SuggestLiteralString avoids any ClassCastException if ever
         serialized, and unlike AskServer.INSTANCE keeps
         ClientCommandHandler.lambda$mergeServerCommands$1 from routing through
         ClientCommandSourceStack — which does not implement SuggestionContext —
         so live TAB completion runs directly on SuggestionBox / ClientSuggestionContext.)
       * Replace both raw InvokeDynamic SuggestionProvider lambdas before
         RequiredArgumentBuilder.suggests with
         new ParticleDebugCommand().toBrigadier().
     Preserves all existing JiJ/outer edits (simplebedrockmodel.mixins.json,
     GunPegboardDyeRecipe, 9 loot tables) and writes nested .jar entries STORED
     with exact size and CRC32.

2. Quark-26.4-4.1-490.jar (36 RecipeManager WARNs: 18 rune_smithing_* x 2 reloads):
   - org/violetmoon/quark/content/tools/recipe/SmithingRuneRecipe:
     Extends SimpleSmithingRecipe (RecipeType.SMITHING, minecraft namespace) and
     returns PlacementInfo.NOT_PLACEABLE from createPlacementInfo() without overriding
     isSpecial(). Adds public boolean isSpecial() { return true; }, matching vanilla
     CustomRecipe semantics, eliminating all 36 RecipeManager WARNs, and allowing
     RecipeManager.lambda$finalizeRecipeLoading$1 to register rune template/base/
     addition ingredients into RecipePropertySet.SMITHING_*.
     Preserves all existing Quark patches.

3. Stale Moonlight dynamic-resource-pack-cache directories (in --apply mode when
   passed a `mods` directory):
   - Removes `<mods_dir>/../dynamic-resource-pack-cache/amendments-generated_pack`
     and `supplementaries-generated_pack` if present so Moonlight regenerates them
     on the next launch.

Usage:
  python port/tools/patch_swarm_run4_login_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run4_login_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import is_signature_entry

TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
QUARK_JAR = "Quark-26.4-4.1-490.jar"
SBM_NESTED = "META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar"

TARGET_JARS = (TACZ_JAR, QUARK_JAR)
TARGET_SET = set(TARGET_JARS)

STALE_CACHE_PACKS = (
    "amendments-generated_pack",
    "supplementaries-generated_pack",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayInputStream;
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
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun4LoginPatcher {
    private static final String TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar";
    private static final String QUARK_JAR = "Quark-26.4-4.1-490.jar";
    private static final String SBM_NESTED =
        "META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar";

    private static final String PDC_ENTRY =
        "com/github/mcmodderanchor/simplebedrockmodel/v1/particle/debug/ParticleDebugCommand.class";
    private static final String PDC_OWNER =
        "com/github/mcmodderanchor/simplebedrockmodel/v1/particle/debug/ParticleDebugCommand";
    private static final String CUSTOM_SUGGESTION =
        "net/minecraft/commands/suggestions/CustomSuggestion";
    private static final String SERVER_ONLY_SUGGESTION =
        "net/minecraft/commands/suggestions/ServerOnlyCustomSuggestion";
    private static final String SUGGEST_LITERAL =
        "net/minecraft/commands/suggestions/SuggestLiteralString";
    private static final String GENERATE_DESC =
        "(Lcom/mojang/brigadier/context/CommandContext;"
            + "Lcom/mojang/brigadier/suggestion/SuggestionsBuilder;)"
            + "Ljava/util/concurrent/CompletableFuture;";
    private static final String GENERATE_SERVER_DESC =
        "(Lnet/minecraft/server/MinecraftServer;"
            + "Lcom/mojang/brigadier/context/CommandContext;"
            + "Lcom/mojang/brigadier/suggestion/SuggestionsBuilder;)"
            + "Ljava/util/concurrent/CompletableFuture;";
    private static final String SERIALIZABLE_DESC =
        "()Lnet/minecraft/commands/suggestions/SerializableCustomSuggestion;";
    private static final String TO_BRIGADIER_DESC =
        "()Lcom/mojang/brigadier/suggestion/SuggestionProvider;";

    private static final String QUARK_RUNE_ENTRY =
        "org/violetmoon/quark/content/tools/recipe/SmithingRuneRecipe.class";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmRun4LoginPatcher <apply|check> <jar>...");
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
            if (TACZ_JAR.equals(jarName) || QUARK_JAR.equals(jarName)) {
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
            if (TACZ_JAR.equals(jarName)) {
                ZipEntry sbmZe = zf.getEntry(SBM_NESTED);
                if (sbmZe == null) {
                    System.err.println("MISSING_NESTED_JAR: " + jarName + " :: " + SBM_NESTED);
                    return 1;
                }
                byte[] sbmOrig = readEntry(zf, sbmZe);
                try {
                    byte[] sbmUpdated = processNestedSbm(sbmOrig, apply);
                    if (sbmUpdated != null) {
                        if (apply) {
                            replacements.put(SBM_NESTED, sbmUpdated);
                        } else {
                            System.err.println("UNPATCHED_NESTED_CLASS: " + jarName + " :: " + SBM_NESTED + " :: " + PDC_ENTRY);
                            problems++;
                        }
                    }
                } catch (RuntimeException ex) {
                    System.err.println("PATCH_ERROR: " + jarName + " :: " + SBM_NESTED + " -> " + ex.getMessage());
                    problems++;
                }
            } else if (QUARK_JAR.equals(jarName)) {
                ZipEntry ze = zf.getEntry(QUARK_RUNE_ENTRY);
                if (ze == null) {
                    System.err.println("MISSING_CLASS: " + jarName + " :: " + QUARK_RUNE_ENTRY);
                    return 1;
                }
                byte[] orig = readEntry(zf, ze);
                try {
                    byte[] updated = patchSmithingRuneRecipe(orig);
                    if (updated != null) {
                        if (apply) {
                            verifyClassStructure(updated, jarName + " :: " + QUARK_RUNE_ENTRY);
                            replacements.put(QUARK_RUNE_ENTRY, updated);
                        } else {
                            System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + QUARK_RUNE_ENTRY);
                            problems++;
                        }
                    } else if (!apply) {
                        verifyClassStructure(orig, jarName + " :: " + QUARK_RUNE_ENTRY);
                    }
                } catch (RuntimeException ex) {
                    System.err.println("PATCH_ERROR: " + jarName + " :: " + QUARK_RUNE_ENTRY + " -> " + ex.getMessage());
                    problems++;
                }
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun4.tmp");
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
                    boolean forceStored = name.endsWith(".jar") && in.getMethod() == ZipEntry.STORED;
                    writeEntry(zos, in, data, forceStored || in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    private static byte[] processNestedSbm(byte[] sbmBytes, boolean apply) throws IOException {
        boolean found = false;
        boolean changed = false;
        boolean hasSigs = false;

        Path tmpIn = Files.createTempFile("sbm_in_", ".jar");
        try {
            Files.write(tmpIn, sbmBytes);
            Map<String, byte[]> innerRep = new LinkedHashMap<>();
            try (ZipFile zf = new ZipFile(tmpIn.toFile(), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    if (isSignatureEntry(entries.nextElement().getName())) {
                        hasSigs = true;
                    }
                }
                ZipEntry pdcZe = zf.getEntry(PDC_ENTRY);
                if (pdcZe == null) {
                    throw new IllegalStateException("Missing " + PDC_ENTRY);
                }
                found = true;
                byte[] orig = readEntry(zf, pdcZe);
                byte[] updated = patchParticleDebugCommand(orig);
                if (updated != null) {
                    verifyClassStructure(updated, SBM_NESTED + " :: " + PDC_ENTRY);
                    innerRep.put(PDC_ENTRY, updated);
                    changed = true;
                } else {
                    verifyClassStructure(orig, SBM_NESTED + " :: " + PDC_ENTRY);
                }

                if (!found) {
                    throw new IllegalStateException("Missing " + PDC_ENTRY);
                }
                if (!changed && !hasSigs) {
                    return null;
                }
                if (!apply) {
                    return new byte[0];
                }

                ByteArrayOutputStream baos = new ByteArrayOutputStream(sbmBytes.length + 1024);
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

    // --- 1. ParticleDebugCommand: wrap SuggestionProvider lambdas as CustomSuggestion ---

    private static byte[] patchParticleDebugCommand(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean changed = false;

        if (cn.interfaces == null) {
            cn.interfaces = new ArrayList<>();
        }
        // Upgrade/reject legacy direct sealed CustomSuggestion implementation
        if (cn.interfaces.remove(CUSTOM_SUGGESTION)) {
            changed = true;
        }
        if (!cn.interfaces.contains(SERVER_ONLY_SUGGESTION)) {
            cn.interfaces.add(SERVER_ONLY_SUGGESTION);
            changed = true;
        }

        if (findMethod(cn, "suggestParticleEffects", GENERATE_DESC) == null) {
            throw new IllegalStateException("Missing ParticleDebugCommand.suggestParticleEffects");
        }
        if (findMethod(cn, "<init>", "()V") == null) {
            throw new IllegalStateException("Missing ParticleDebugCommand.<init>()");
        }

        if (findMethod(cn, "generate", GENERATE_DESC) == null) {
            MethodNode gen = new MethodNode(
                Opcodes.ACC_PUBLIC,
                "generate",
                GENERATE_DESC,
                null,
                new String[] {"com/mojang/brigadier/exceptions/CommandSyntaxException"});
            gen.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gen.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            gen.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, PDC_OWNER, "suggestParticleEffects", GENERATE_DESC, false));
            gen.instructions.add(new InsnNode(Opcodes.ARETURN));
            gen.maxStack = 2;
            gen.maxLocals = 3;
            cn.methods.add(gen);
            changed = true;
        }

        if (findMethod(cn, "generate", GENERATE_SERVER_DESC) == null) {
            MethodNode genSrv = new MethodNode(
                Opcodes.ACC_PUBLIC,
                "generate",
                GENERATE_SERVER_DESC,
                null,
                new String[] {"com/mojang/brigadier/exceptions/CommandSyntaxException"});
            genSrv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            genSrv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            genSrv.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, PDC_OWNER, "suggestParticleEffects", GENERATE_DESC, false));
            genSrv.instructions.add(new InsnNode(Opcodes.ARETURN));
            genSrv.maxStack = 2;
            genSrv.maxLocals = 4;
            cn.methods.add(genSrv);
            changed = true;
        }

        if (findMethod(cn, "serializable", SERIALIZABLE_DESC) == null) {
            MethodNode ser = new MethodNode(Opcodes.ACC_PUBLIC, "serializable", SERIALIZABLE_DESC, null, null);
            ser.instructions.add(new TypeInsnNode(Opcodes.NEW, SUGGEST_LITERAL));
            ser.instructions.add(new InsnNode(Opcodes.DUP));
            ser.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            ser.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, SUGGEST_LITERAL, "<init>", "(Ljava/util/List;)V", false));
            ser.instructions.add(new InsnNode(Opcodes.ARETURN));
            ser.maxStack = 3;
            ser.maxLocals = 1;
            cn.methods.add(ser);
            changed = true;
        }

        MethodNode reg = findMethod(
            cn,
            "onRegisterClientCommands",
            "(Lnet/neoforged/neoforge/client/event/RegisterClientCommandsEvent;)V");
        if (reg == null) {
            throw new IllegalStateException("Missing onRegisterClientCommands");
        }

        List<AbstractInsnNode> ops = realInsns(reg.instructions);
        int wrapped = 0;
        for (int i = 1; i < ops.size(); i++) {
            AbstractInsnNode cur = ops.get(i);
            if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "com/mojang/brigadier/builder/RequiredArgumentBuilder".equals(mi.owner)
                    && "suggests".equals(mi.name)
                    && "(Lcom/mojang/brigadier/suggestion/SuggestionProvider;)"
                        .concat("Lcom/mojang/brigadier/builder/RequiredArgumentBuilder;").equals(mi.desc)) {
                AbstractInsnNode prev = ops.get(i - 1);
                if (prev instanceof InvokeDynamicInsnNode indy
                        && "getSuggestions".equals(indy.name)
                        && TO_BRIGADIER_DESC.equals(indy.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, PDC_OWNER));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, PDC_OWNER, "<init>", "()V", false));
                    rep.add(new MethodInsnNode(
                        Opcodes.INVOKEINTERFACE, CUSTOM_SUGGESTION, "toBrigadier", TO_BRIGADIER_DESC, true));
                    reg.instructions.insertBefore(indy, rep);
                    reg.instructions.remove(indy);
                    changed = true;
                    wrapped++;
                } else if (prev instanceof MethodInsnNode pmi
                        && pmi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && CUSTOM_SUGGESTION.equals(pmi.owner)
                        && "toBrigadier".equals(pmi.name)
                        && TO_BRIGADIER_DESC.equals(pmi.desc)) {
                    wrapped++;
                }
            }
        }
        if (wrapped != 2) {
            throw new IllegalStateException("Expected 2 suggests() sites, found " + wrapped);
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 2. Quark SmithingRuneRecipe: override isSpecial() -> true ---

    private static byte[] patchSmithingRuneRecipe(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode existing = findMethod(cn, "isSpecial", "()Z");
        if (existing != null) {
            List<AbstractInsnNode> ops = realInsns(existing.instructions);
            if (ops.size() == 2
                    && ops.get(0).getOpcode() == Opcodes.ICONST_1
                    && ops.get(1).getOpcode() == Opcodes.IRETURN) {
                return null;
            }
            throw new IllegalStateException("Unexpected existing isSpecial() body in SmithingRuneRecipe");
        }

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "isSpecial", "()Z", null, null);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 1;
        mn.maxLocals = 1;
        cn.methods.add(mn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- Helpers ---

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
    with tempfile.TemporaryDirectory(prefix="swarm_run4_") as tmp:
        src = Path(tmp) / "SwarmRun4LoginPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmRun4LoginPatcher", mode] + [str(j) for j in jars]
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
                    if fname == TACZ_JAR and info.compress_type != zipfile.ZIP_STORED:
                        print(f"NESTED_JAR_NOT_STORED: {fname} :: {info.filename} (method={info.compress_type})", file=sys.stderr)
                        issues += 1
                    issues += check_nested_jar_bytes(f"{fname} :: {info.filename}", zf.read(info.filename))
    return issues


def clear_stale_moonlight_cache(mods_dirs: list[Path]) -> None:
    for md in mods_dirs:
        if md.name.lower() != "mods":
            continue
        cache_root = md.parent / "dynamic-resource-pack-cache"
        if not cache_root.is_dir():
            continue
        for pack in STALE_CACHE_PACKS:
            target = cache_root / pack
            if target.exists():
                shutil.rmtree(target)
                print(f"Removed stale cache dir {target}")


def collect_target_jars(paths: list[str]) -> tuple[list[Path], list[Path]]:
    jars: list[Path] = []
    seen: set[Path] = set()
    mods_dirs: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            mods_dirs.append(p)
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
    return jars, mods_dirs


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 4 (MC 26.4) login & Quark recipe patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars, mods_dirs = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        clear_stale_moonlight_cache(mods_dirs)
        print(f"Run 4 login --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
