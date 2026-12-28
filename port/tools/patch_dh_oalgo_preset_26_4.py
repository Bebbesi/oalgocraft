#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher adding the dedicated OALGO preset
to Distant Horizons 3.4.1 (MC 26.4 / NeoForge 26.4).

Targets `DistantHorizons-3.4.1-26.4-fabric-neoforge.jar`:
  1. `EDhApiQualityPreset`: adds enum constant `OALGO` (ordinal 6) and sets
     `Config$Client.qualityPresetSetting` default to `EDhApiQualityPreset.OALGO`.
  2. `RenderQualityPresetConfigEventHandler$1..$13`: maps `EDhApiQualityPreset.OALGO`
     to OalgoCraft's Bliss-Vulkan-safe, high-FPS/high-detail values:
       - maxHorizontalResolution       = BLOCK
       - verticalQuality               = HIGH
       - horizontalQuality             = HIGH
       - transparency                  = COMPLETE
       - enableSsao                    = false  (avoids Vulkan ssao_render & double SSAO)
       - vanillaFadeMode               = SINGLE_PASS
       - enableAntiAliasing            = false
       - ditherDhFade                  = true
       - enableCaveCulling             = true   (saves 30-45% VRAM vs HIGH/EXTREME)
       - lodBiomeBlending              = 1      (3x3 smooth blend, 9x faster than 3)
       - enableBlockModels             = true
       - enableNonCollidingBlockModels = false  (skips distant grass/flower quad bloat)
       - grassSideRendering            = GRASS_TOP_BLOCK
  3. `EDhApiThreadPreset`: adds enum constant `OALGO` (ordinal 6) and sets
     `Config$Client.threadPresetSetting` default to `EDhApiThreadPreset.OALGO`.
  4. `ThreadPresetConfigEventHandler$1..$2`: maps `EDhApiThreadPreset.OALGO` to
     35% CPU threads with `threadRunTimeRatio = 0.60` (unique pair, zero collision
     with built-in presets, scales cleanly from 4-core laptops to 16C/32T CPUs).
  5. `assets/distanthorizons/lang/{en_us,it_it}.json`: adds localized labels
     `distanthorizons.config.enum.EDhApiQualityPreset.OALGO = "OALGO"` and
     `distanthorizons.config.enum.EDhApiThreadPreset.OALGO = "OALGO"`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
CheckClassAdapter + BasicVerifier verification, ZIP_STORED preservation, signature
stripping, deterministic ZIP timestamps/order, atomic replace, and testzip().

Usage:
  py -B port/tools/patch_dh_oalgo_preset_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
  py -B port/tools/patch_dh_oalgo_preset_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
Exit codes: 0 up-to-date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import (
    find_asm_jars,
    find_java_tools,
    verify_zip_integrity,
)

DH_JAR = "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar"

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
import java.util.Collections;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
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
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.AnalyzerException;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class DhOalgoPresetPatcher implements Opcodes {
    private static final String QUALITY_ENUM =
        "com/seibel/distanthorizons/api/enums/config/quickOptions/EDhApiQualityPreset";
    private static final String THREAD_ENUM =
        "com/seibel/distanthorizons/api/enums/config/quickOptions/EDhApiThreadPreset";
    private static final String CONFIG_CLIENT =
        "com/seibel/distanthorizons/core/config/Config$Client";
    private static final String RQ_HANDLER =
        "com/seibel/distanthorizons/core/config/eventHandlers/presets/RenderQualityPresetConfigEventHandler";
    private static final String TH_HANDLER =
        "com/seibel/distanthorizons/core/config/eventHandlers/presets/ThreadPresetConfigEventHandler";

    private static final String QUALITY_KEY =
        "distanthorizons.config.enum.EDhApiQualityPreset.OALGO";
    private static final String THREAD_KEY =
        "distanthorizons.config.enum.EDhApiThreadPreset.OALGO";

    private static final String[] LANG_ENTRIES = new String[] {
        "assets/distanthorizons/lang/en_us.json",
        "assets/distanthorizons/lang/it_it.json"
    };

    private static final Pattern SIG_PATTERN = Pattern.compile(
        "^META-INF/[^/]+\\.(SF|DSA|RSA|EC)$", Pattern.CASE_INSENSITIVE);

    private static final long FIXED_DOS_TIME = 315532800000L; // 1980-01-01T00:00:00Z

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: DhOalgoPresetPatcher <--check|--apply> <jarPath>");
            System.exit(2);
        }
        boolean apply = "--apply".equals(args[0]);
        if (!apply && !"--check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path jarPath = Path.of(args[1]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("Missing JAR: " + jarPath);
            System.exit(2);
        }

        int pending = 0;
        Map<String, byte[]> replacements = new LinkedHashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            // 1. Quality enum
            pending += processEnum(zf, QUALITY_ENUM, replacements);
            // 2. Thread enum
            pending += processEnum(zf, THREAD_ENUM, replacements);
            // 3. RenderQualityPresetConfigEventHandler$1..$13
            for (int i = 1; i <= 13; i++) {
                pending += processQualityMap(zf, RQ_HANDLER + "$" + i, i, replacements);
            }
            // 4. ThreadPresetConfigEventHandler$1..$2
            pending += processThreadMap(zf, TH_HANDLER + "$1", true, replacements);
            pending += processThreadMap(zf, TH_HANDLER + "$2", false, replacements);
            // 5. Config$Client defaults
            pending += processConfigClient(zf, replacements);
            // 6. Lang JSONs
            for (String langEntry : LANG_ENTRIES) {
                pending += processLangJson(zf, langEntry, replacements);
            }
        }

        if (!apply) {
            if (pending == 0) {
                System.out.println("OK: " + jarPath.getFileName() + " (OALGO preset already applied)");
                System.exit(0);
            } else {
                System.out.println("PENDING: " + jarPath.getFileName() + " (" + pending + " targets)");
                System.exit(1);
            }
        }

        if (pending == 0) {
            System.out.println("NOOP: " + jarPath.getFileName() + " (already up-to-date)");
            System.exit(0);
        }

        rewriteJarDeterministically(jarPath, replacements);
        System.out.println("APPLIED: " + jarPath.getFileName() + " (" + replacements.size() + " entries updated)");
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) {
            throw new IOException("Missing required entry in JAR: " + name);
        }
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) >= 0) {
                baos.write(buf, 0, n);
            }
            return baos.toByteArray();
        }
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerifyClass(ClassNode cn) throws AnalyzerException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Verify with CheckClassAdapter + BasicVerifier (never reflective)
        ClassNode checkNode = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkNode, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : checkNode.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(checkNode.name, mn);
        }
        return out;
    }

    private static int processEnum(ZipFile zf, String internalName, Map<String, byte[]> replacements)
            throws Exception {
        String entry = internalName + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        String desc = "L" + internalName + ";";

        for (FieldNode fn : cn.fields) {
            if ("OALGO".equals(fn.name) && desc.equals(fn.desc)) {
                return 0; // already patched
            }
        }

        // Add public static final enum OALGO field before $VALUES
        FieldNode oalgoField = new FieldNode(
            ACC_PUBLIC | ACC_STATIC | ACC_FINAL | ACC_ENUM,
            "OALGO", desc, null, null);
        int insertIdx = cn.fields.size();
        for (int i = 0; i < cn.fields.size(); i++) {
            if ("$VALUES".equals(cn.fields.get(i).name)) {
                insertIdx = i;
                break;
            }
        }
        cn.fields.add(insertIdx, oalgoField);

        // Update <clinit>: instantiate OALGO (ordinal 6) right before $values() call
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodInsnNode valuesCall = null;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && internalName.equals(mi.owner)
                    && "$values".equals(mi.name)) {
                valuesCall = mi;
                break;
            }
        }
        if (valuesCall == null) {
            throw new IllegalStateException("Could not find $values() call in " + internalName + ".<clinit>");
        }
        InsnList initOalgo = new InsnList();
        initOalgo.add(new TypeInsnNode(NEW, internalName));
        initOalgo.add(new InsnNode(DUP));
        initOalgo.add(new LdcInsnNode("OALGO"));
        initOalgo.add(new IntInsnNode(BIPUSH, 6));
        initOalgo.add(new MethodInsnNode(INVOKESPECIAL, internalName, "<init>", "(Ljava/lang/String;I)V", false));
        initOalgo.add(new FieldInsnNode(PUTSTATIC, internalName, "OALGO", desc));
        clinit.instructions.insertBefore(valuesCall, initOalgo);

        // Update $values(): change array length 6 -> 7 and store index 6 = OALGO before ARETURN
        MethodNode valuesFn = findMethod(cn, "$values", "()[" + desc);
        boolean resized = false;
        AbstractInsnNode areturn = null;
        for (AbstractInsnNode insn = valuesFn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (!resized && insn instanceof IntInsnNode ii
                    && ii.getOpcode() == BIPUSH && ii.operand == 6
                    && insn.getNext() instanceof TypeInsnNode ti
                    && ti.getOpcode() == ANEWARRAY && internalName.equals(ti.desc)) {
                ii.operand = 7;
                resized = true;
            }
            if (insn.getOpcode() == ARETURN) {
                areturn = insn;
            }
        }
        if (!resized || areturn == null) {
            throw new IllegalStateException("Could not patch $values() in " + internalName);
        }
        InsnList addElem = new InsnList();
        addElem.add(new InsnNode(DUP));
        addElem.add(new IntInsnNode(BIPUSH, 6));
        addElem.add(new FieldInsnNode(GETSTATIC, internalName, "OALGO", desc));
        addElem.add(new InsnNode(AASTORE));
        valuesFn.instructions.insertBefore(areturn, addElem);

        replacements.put(entry, writeAndVerifyClass(cn));
        return 1;
    }

    private static boolean containsOalgoKey(MethodNode mn, String enumOwner) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETSTATIC
                    && enumOwner.equals(fi.owner)
                    && "OALGO".equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static int processQualityMap(ZipFile zf, String internalName, int index,
            Map<String, byte[]> replacements) throws Exception {
        String entry = internalName + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        MethodNode init = findMethod(cn, "<init>", "(L" + RQ_HANDLER + ";)V");
        if (containsOalgoKey(init, QUALITY_ENUM)) {
            return 0;
        }

        AbstractInsnNode ret = findReturn(init);
        InsnList put = new InsnList();
        put.add(new VarInsnNode(ALOAD, 0));
        put.add(new FieldInsnNode(GETSTATIC, QUALITY_ENUM, "OALGO", "L" + QUALITY_ENUM + ";"));

        switch (index) {
            case 1 -> put.add(new FieldInsnNode(GETSTATIC,
                "com/seibel/distanthorizons/api/enums/config/EDhApiMaxHorizontalResolution",
                "BLOCK",
                "Lcom/seibel/distanthorizons/api/enums/config/EDhApiMaxHorizontalResolution;"));
            case 2 -> put.add(new FieldInsnNode(GETSTATIC,
                "com/seibel/distanthorizons/api/enums/config/EDhApiVerticalQuality",
                "HIGH",
                "Lcom/seibel/distanthorizons/api/enums/config/EDhApiVerticalQuality;"));
            case 3 -> put.add(new FieldInsnNode(GETSTATIC,
                "com/seibel/distanthorizons/api/enums/config/EDhApiHorizontalQuality",
                "HIGH",
                "Lcom/seibel/distanthorizons/api/enums/config/EDhApiHorizontalQuality;"));
            case 4 -> put.add(new FieldInsnNode(GETSTATIC,
                "com/seibel/distanthorizons/api/enums/rendering/EDhApiTransparency",
                "COMPLETE",
                "Lcom/seibel/distanthorizons/api/enums/rendering/EDhApiTransparency;"));
            case 5 -> { // enableSsao = false
                put.add(new InsnNode(ICONST_0));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            }
            case 6 -> put.add(new FieldInsnNode(GETSTATIC,
                "com/seibel/distanthorizons/api/enums/config/EDhApiMcRenderingFadeMode",
                "SINGLE_PASS",
                "Lcom/seibel/distanthorizons/api/enums/config/EDhApiMcRenderingFadeMode;"));
            case 7 -> { // enableAntiAliasing = false
                put.add(new InsnNode(ICONST_0));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            }
            case 8 -> { // ditherDhFade = true
                put.add(new InsnNode(ICONST_1));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            }
            case 9 -> { // enableCaveCulling = true
                put.add(new InsnNode(ICONST_1));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            }
            case 10 -> { // lodBiomeBlending = 1
                put.add(new InsnNode(ICONST_1));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            }
            case 11 -> { // enableBlockModels = true
                put.add(new InsnNode(ICONST_1));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            }
            case 12 -> { // enableNonCollidingBlockModels = false
                put.add(new InsnNode(ICONST_0));
                put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
            }
            case 13 -> put.add(new FieldInsnNode(GETSTATIC,
                "com/seibel/distanthorizons/api/enums/config/EDhApiGrassSideRendering",
                "GRASS_TOP_BLOCK",
                "Lcom/seibel/distanthorizons/api/enums/config/EDhApiGrassSideRendering;"));
            default -> throw new IllegalArgumentException("Unexpected index " + index);
        }

        put.add(new MethodInsnNode(INVOKEVIRTUAL, internalName, "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        put.add(new InsnNode(POP));
        init.instructions.insertBefore(ret, put);

        replacements.put(entry, writeAndVerifyClass(cn));
        return 1;
    }

    private static int processThreadMap(ZipFile zf, String internalName, boolean isThreadCount,
            Map<String, byte[]> replacements) throws Exception {
        String entry = internalName + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        MethodNode init = findMethod(cn, "<init>", "(L" + TH_HANDLER + ";)V");
        if (containsOalgoKey(init, THREAD_ENUM)) {
            return 0;
        }

        AbstractInsnNode ret = findReturn(init);
        InsnList put = new InsnList();
        put.add(new VarInsnNode(ALOAD, 0));
        put.add(new FieldInsnNode(GETSTATIC, THREAD_ENUM, "OALGO", "L" + THREAD_ENUM + ";"));
        if (isThreadCount) {
            put.add(new LdcInsnNode(Double.valueOf(0.35d)));
            put.add(new MethodInsnNode(INVOKESTATIC, TH_HANDLER, "access$000", "(D)I", false));
            put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        } else {
            put.add(new LdcInsnNode(Double.valueOf(0.6d)));
            put.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
        }
        put.add(new MethodInsnNode(INVOKEVIRTUAL, internalName, "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        put.add(new InsnNode(POP));
        init.instructions.insertBefore(ret, put);

        replacements.put(entry, writeAndVerifyClass(cn));
        return 1;
    }

    private static int processConfigClient(ZipFile zf, Map<String, byte[]> replacements) throws Exception {
        String entry = CONFIG_CLIENT + ".class";
        ClassNode cn = readClass(readEntry(zf, entry));
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        boolean qPatched = false;
        boolean tPatched = false;
        boolean changed = false;

        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC) {
                if (QUALITY_ENUM.equals(fi.owner)) {
                    if ("MEDIUM".equals(fi.name)) {
                        fi.name = "OALGO";
                        changed = true;
                        qPatched = true;
                    } else if ("OALGO".equals(fi.name)) {
                        qPatched = true;
                    }
                } else if (THREAD_ENUM.equals(fi.owner)) {
                    if ("BALANCED".equals(fi.name)) {
                        fi.name = "OALGO";
                        changed = true;
                        tPatched = true;
                    } else if ("OALGO".equals(fi.name)) {
                        tPatched = true;
                    }
                }
            }
        }
        if (!qPatched || !tPatched) {
            throw new IllegalStateException("Could not find qualityPreset/threadPreset defaults in Config$Client");
        }
        if (!changed) {
            return 0;
        }
        replacements.put(entry, writeAndVerifyClass(cn));
        return 1;
    }

    private static int processLangJson(ZipFile zf, String langEntry, Map<String, byte[]> replacements)
            throws IOException {
        if (zf.getEntry(langEntry) == null) {
            return 0;
        }
        String text = new String(readEntry(zf, langEntry), StandardCharsets.UTF_8);
        boolean hasQ = text.contains("\"" + QUALITY_KEY + "\"");
        boolean hasT = text.contains("\"" + THREAD_KEY + "\"");
        if (hasQ && hasT) {
            return 0;
        }
        int lastBrace = text.lastIndexOf('}');
        if (lastBrace < 0) {
            throw new IOException("Malformed lang JSON: " + langEntry);
        }
        String before = text.substring(0, lastBrace).replaceAll("\\s+$", "");
        String after = text.substring(lastBrace);
        StringBuilder sb = new StringBuilder(before);
        if (!before.endsWith("{") && !before.endsWith(",")) {
            sb.append(',');
        }
        if (!hasQ) {
            sb.append("\n  \"").append(QUALITY_KEY).append("\": \"OALGO\"");
            if (!hasT) {
                sb.append(',');
            }
        }
        if (!hasT) {
            sb.append("\n  \"").append(THREAD_KEY).append("\": \"OALGO\"");
        }
        sb.append('\n').append(after);
        replacements.put(langEntry, sb.toString().getBytes(StandardCharsets.UTF_8));
        return 1;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    private static AbstractInsnNode findReturn(MethodNode mn) {
        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == RETURN) {
                ret = insn;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("Missing RETURN in " + mn.name);
        }
        return ret;
    }

    private static void rewriteJarDeterministically(Path jarPath, Map<String, byte[]> replacements)
            throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            List<ZipEntry> entries = new ArrayList<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (SIG_PATTERN.matcher(ze.getName()).matches()) {
                    continue;
                }
                entries.add(ze);
            }
            entries.sort((a, b) -> a.getName().compareTo(b.getName()));

            try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (ZipEntry orig : entries) {
                    String name = orig.getName();
                    byte[] data = replacements.containsKey(name) ? replacements.get(name) : readEntry(zf, name);
                    ZipEntry outEntry = new ZipEntry(name);
                    outEntry.setTime(FIXED_DOS_TIME);
                    boolean keepStored = orig.isDirectory()
                        || orig.getMethod() == ZipEntry.STORED
                        || name.startsWith("META-INF/jarjar/");
                    if (keepStored) {
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(data.length);
                        outEntry.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(outEntry);
                    if (!orig.isDirectory() && data.length > 0) {
                        zos.write(data);
                    }
                    zos.closeEntry();
                }
            }
        } catch (IOException ex) {
            Files.deleteIfExists(tmp);
            throw ex;
        }
        try {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / DH_JAR
            if cand.is_file():
                jars.append(cand)
        elif p.is_file() and p.name == DH_JAR:
            jars.append(p)
        elif p.is_file():
            jars.append(p)
    if not jars:
        raise FileNotFoundError(f"Could not find {DH_JAR} in {paths}")
    return jars


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Add OALGO quality & CPU load presets to Distant Horizons 3.4.1")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if patch is needed (exit 0=clean, 1=pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs")
    parser.add_argument("targets", nargs="+", help="Path(s) to mods directory or DistantHorizons JAR")
    args = parser.parse_args(argv)

    try:
        jars = resolve_targets(args.targets)
        javac, java = find_java_tools()
        asm_jars = find_asm_jars(args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory(prefix="dh_oalgo_preset_") as td:
        src = Path(td) / "DhOalgoPresetPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        comp = subprocess.run(
            [str(javac), "-cp", cp, "-d", td, str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print(comp.stdout, file=sys.stderr)
            print(comp.stderr, file=sys.stderr)
            return 2

        run_cp = cp + os.pathsep + td
        mode_flag = "--apply" if args.apply else "--check"
        any_pending = False
        for jar in jars:
            proc = subprocess.run(
                [str(java), "-cp", run_cp, "DhOalgoPresetPatcher", mode_flag, str(jar)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.rstrip())
            if proc.stderr:
                print(proc.stderr.rstrip(), file=sys.stderr)
            if proc.returncode == 1 and args.check:
                any_pending = True
            elif proc.returncode != 0:
                return 2
            if args.apply:
                verify_zip_integrity(jar)

        return 1 if any_pending else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
