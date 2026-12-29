#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Slice JAR-20 (Render, Shaders & Leaves).

Targets (exclusive JAR-20 slice):
  1. moreculling-neoforge-26.4-1.10.0-beta.1.jar
     - CullingUtils.shouldDrawFace: guard null `sideShape` / `thisShape` returned by
       `moreculling$getFaceCullingShape` before `Shapes.joinIsNotEmpty` (fixes live NPE).
     - LeavesBlock_typesMixin.skipRendering & MangroveRootsBlock_typesMixin.moreculling$skipRendering:
       convert `@Inject(HEAD, cancellable=true)` to zero-alloc MixinExtras
       `@ModifyReturnValue(at=@At("RETURN"))` (eliminates `CallbackInfoReturnable` + `Boolean`
       boxing on every leaf/mangrove face during chunk meshing).
  2. iris-neoforge-1.12.5+mc26.4.1.jar
     - ShaderKey.findBestMatch: lower the 3 matched-fallback `IrisLogging.warn` calls
       (`Found perfect/okay/*decent* program match`) to `IrisLogging.debug` (keeps unmatched null
       at `.warn`), eliminating 13+ boot WARNs per launch.
     - MixinWorldUniforms.iris$checkPipeline: lower `Skipping {} draw: no Iris shader mapping`
       to `.debug` for intentional/benign `SHADOW` `minecraft:pipeline/entity_shadow` and
       `veil:dynamic/*` unmapped pipelines (keeps `.warn` for other unknown pipelines).
     - IrisDhProgram.prepare: fix missing `"iris"` namespace on `"core/screenquad"` vertex shader
       via `Identifier.fromNamespaceAndPath("iris", "core/screenquad")` + `withVertexShader(Identifier)`
       (matches `CompositeRenderer`, avoids `minecraft:shaders/core/screenquad.vsh` FileNotFoundException).
     - Mixin configs (`*.mixins.json` / `mixins.*.json` across moreculling, iris, Sodium JiJ,
       ClientQoL + dynamic-fps JiJ): normalize `compatibilityLevel` to `"JAVA_25"` matching class major 69.
     - MixinDimensionSpecialEffects.iris$getSunriseColor: add missing early `return;` after first
       `ci.cancel()` (fixes fallthrough duplicate cancel + redundant camera fog lookup).
     - MixinBlockStateBehavior.getShadeBrightness: convert `@Inject(RETURN, cancellable=true)` to
       zero-alloc `@ModifyReturnValue(at=@At("RETURN"))` (eliminates 3 heap allocations per block
       meshed across all chunk builder threads).
     - MixinRenderPipeline.{iris$change, iris$change2}: convert `@Inject(RETURN, cancellable=true)`
       to zero-alloc `@ModifyReturnValue` and check cheap `ImmediateState.isRenderingLevel` before
       `Thread.currentThread().getName().contains("Render")`.
     - MixinRenderType.iris$change & MixinShaderManager_Overrides.iris$overridePipeline: convert
       `@Inject(RETURN, cancellable=true)` to zero-alloc `@ModifyReturnValue`.
     - ItemStackMixin.fism$cancelGlintRendering: convert `@Inject(HEAD, cancellable=true)` to
       zero-alloc `@ModifyReturnValue(at=@At("RETURN"))` with short-circuit on non-foil items.
     - MixinClientLanguage.{iris$addLanguageEntries, iris$addLanguageEntriesToTranslationChecks}:
       convert `@Inject(HEAD, cancellable=true)` to zero-alloc `@ModifyReturnValue(at=@At("RETURN"))`
       and skip `Iris.getCurrentPack()` + duplicate `storage.containsKey` when already present.
     - MixinOptions_CloudsOverride.iris$overrideCloudsType: convert `@Inject(HEAD, cancellable=true)`
       + capturing lambda `Optional.ifPresent` to zero-alloc `@ModifyReturnValue` with direct
       `getPipelineNullable()` check.
  3. Sodium-Suite-26.4.jar (nested JiJ `META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar`)
     - MixinOcclusionCuller.sodiumExtra$isWithinCylinderDistance &
       MixinTraversableTree.sodiumExtra$isWithinDistance: convert `@Inject(HEAD, cancellable=true)`
       on pure chunk-culling math to zero-alloc `@ModifyReturnValue(at=@At("RETURN"))`.
     - MixinBiomeColors.{grassColor, waterColor, foliageColor}: convert `@Inject(RETURN, cancellable=true)`
       to zero-alloc `@ModifyReturnValue(at=@At("RETURN"))`.
     - MixinLivingEntityRenderer.shouldShowName & MixinItemFrameEntityRenderer.hasLabel: convert
       `@Inject(HEAD, cancellable=true)` to zero-alloc `@ModifyReturnValue(at=@At("RETURN"))`.
     - LevelColorCache.getColor: eliminate double `Reference2ReferenceOpenHashMap` lookup
       (`containsKey` + `get`) via single `get` + null check in `oalgo$getOrInitSlices`.
  4. ClientQoL-Suite-26.4.jar (preserves PR #1178 Better-Leaves `LeafHelper.class` untouched)
     - ParticleEngineTypeMixin.particle_core_excludeAndChanceParticles: add missing early `return;`
       after both `cir.setReturnValue(null)` guards (fixes fallthrough bug).
     - TextureCache.{putBlockColor, putCombinedColor}: bound `BLOCK_COLOR_CACHE` and
       `COMBINED_COLOR_CACHE` at 4096 entries via `oalgo$boundMap` (fixes unbounded heap leak).
     - LeafLoader.getOrDefault: eliminate double map lookup (`containsKey` + `get`).
  5. SkyAesthetics-Suite-26.4.jar (100% dedicated-server safe)
     - SkyHelper: add `oalgo$isDisabled` avoiding `Identifier.toString()` when `disabledSkies` /
       `disabledDimensions` arrays are empty, and `oalgo$selectSky` with `SKY_PROPERTIES.isEmpty()`
       fast-path.
     - Compat264.tryRenderCustomSky, WeatherEffectRendererMixin.cancelWeatherPrepare,
       ClientLevelMixin.cancelRainParticles: eliminate per-frame/per-tick capturing lambda
       `Consumer` allocations via `SkyHelper.oalgo$selectSky` + null-check `level` in
       `cancelRainParticles`.

Safety invariants:
  - OW2 ASM 9.x `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`).
  - Explicit `Opcodes.F_FULL` `FrameNode`s on all inserted branch targets.
  - `CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` check + `max_major <= 69`.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips stale signatures.
  - Idempotent `--check` (read-only) and `--apply` (atomic replace).

Usage:
  python port/tools/patch_s50_jar_20_26_4.py --check <jar_or_mods_dir>...
  python port/tools/patch_s50_jar_20_26_4.py --apply <jar_or_mods_dir>...

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

MORECULLING_JAR = "moreculling-neoforge-26.4-1.10.0-beta.1.jar"
IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar"
SODIUM_JAR = "Sodium-Suite-26.4.jar"
CLIENTQOL_JAR = "ClientQoL-Suite-26.4.jar"
SKYAESTHETICS_JAR = "SkyAesthetics-Suite-26.4.jar"

ALL_JARS = (
    MORECULLING_JAR,
    IRIS_JAR,
    SODIUM_JAR,
    CLIENTQOL_JAR,
    SKYAESTHETICS_JAR,
)

JAVA_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;
import java.util.zip.*;

public final class PatchS50Jar20 {
    static final String MORECULLING_JAR = "moreculling-neoforge-26.4-1.10.0-beta.1.jar";
    static final String IRIS_JAR = "iris-neoforge-1.12.5+mc26.4.1.jar";
    static final String SODIUM_JAR = "Sodium-Suite-26.4.jar";
    static final String SODIUM_INNER = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar";
    static final String CLIENTQOL_JAR = "ClientQoL-Suite-26.4.jar";
    static final String DYNAMIC_FPS_INNER = "META-INF/jarjar/net.lostluma.dynamic-fps-3.11.12+minecraft-26.4.0-common.jar";
    static final String SKYAESTHETICS_JAR = "SkyAesthetics-Suite-26.4.jar";
    static final Pattern COMPAT_PAT = Pattern.compile("\"compatibilityLevel\"\\s*:\\s*\"JAVA_(\\d+)\"");
    static final Pattern MINVER_PAT = Pattern.compile("([ \\t]*)(\"minVersion\"\\s*:\\s*\"[^\"]+\"\\s*,)");

    static final String MRV_DESC = "Lcom/llamalad7/mixinextras/injector/ModifyReturnValue;";
    static final String AT_DESC = "Lorg/spongepowered/asm/mixin/injection/At;";
    static final String CIR_OWNER = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    static final String CI_OWNER = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";

    @FunctionalInterface
    interface ClassPatcher {
        boolean patch(ClassNode cn);
    }

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchS50Jar20 <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean pending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                String jarName = jarPath.getFileName().toString();
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) pending = true;
                System.out.printf("JAR=%s mode=%s changed=%s%n", jarName, args[0], changed);
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static boolean isSig(String nm) {
        String low = nm.toLowerCase(Locale.ROOT);
        return low.startsWith("meta-inf/") &&
            (low.endsWith(".sf") || low.endsWith(".rsa") || low.endsWith(".dsa") || low.endsWith(".ec"));
    }

    static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> dataMap = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (dataMap.containsKey(nm)) continue;
                entries.add(ze);
                dataMap.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        switch (jarName) {
            case MORECULLING_JAR -> {
                patchClassEntry(dataMap, replacements,
                    "ca/fxco/moreculling/utils/CullingUtils.class",
                    PatchS50Jar20::patchMoreCullingNullShapes);
                patchClassEntry(dataMap, replacements,
                    "ca/fxco/moreculling/mixin/blocks/LeavesBlock_typesMixin.class",
                    PatchS50Jar20::patchMoreCullingLeavesMixin);
                patchClassEntry(dataMap, replacements,
                    "ca/fxco/moreculling/mixin/blocks/MangroveRootsBlock_typesMixin.class",
                    PatchS50Jar20::patchMoreCullingMangroveMixin);
                upgradeMixinCompatLevels(dataMap, replacements);
            }
            case IRIS_JAR -> {
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/pipeline/programs/ShaderKey.class",
                    PatchS50Jar20::patchIrisShaderKeyWarns);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/MixinWorldUniforms.class",
                    PatchS50Jar20::patchIrisWorldUniformsWarn);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/compat/dh/IrisDhProgram.class",
                    PatchS50Jar20::patchIrisDhScreenquad);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/sky/MixinDimensionSpecialEffects.class",
                    PatchS50Jar20::patchIrisSunriseReturn);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/MixinBlockStateBehavior.class",
                    PatchS50Jar20::patchIrisShadeBrightness);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/MixinRenderPipeline.class",
                    PatchS50Jar20::patchIrisRenderPipeline);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/vertices/immediate/MixinRenderType.class",
                    PatchS50Jar20::patchIrisRenderType);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/MixinShaderManager_Overrides.class",
                    PatchS50Jar20::patchIrisShaderManagerOverrides);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/ItemStackMixin.class",
                    PatchS50Jar20::patchIrisItemStackFoil);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/MixinClientLanguage.class",
                    PatchS50Jar20::patchIrisClientLanguage);
                patchClassEntry(dataMap, replacements,
                    "net/irisshaders/iris/mixin/sky/MixinOptions_CloudsOverride.class",
                    PatchS50Jar20::patchIrisCloudsOverride);
                upgradeMixinCompatLevels(dataMap, replacements);
            }
            case SODIUM_JAR -> {
                byte[] innerBytes = dataMap.get(SODIUM_INNER);
                if (innerBytes == null) {
                    throw new IllegalStateException("Missing nested jar: " + SODIUM_INNER);
                }
                byte[] newInner = processSodiumInnerJar(innerBytes, apply);
                if (newInner != null) {
                    replacements.put(SODIUM_INNER, newInner);
                }
            }
            case CLIENTQOL_JAR -> {
                patchClassEntry(dataMap, replacements,
                    "me/fzzyhmstrs/particle_core/mixins/ParticleEngineTypeMixin.class",
                    PatchS50Jar20::patchParticleCoreEarlyReturn);
                patchClassEntry(dataMap, replacements,
                    "de/cheaterpaul/fallingleaves/leaves/mod/util/TextureCache.class",
                    PatchS50Jar20::patchFallingLeavesTextureCache);
                patchClassEntry(dataMap, replacements,
                    "de/cheaterpaul/fallingleaves/data/LeafLoader.class",
                    PatchS50Jar20::patchFallingLeavesLoader);
                upgradeMixinCompatLevels(dataMap, replacements);
                byte[] dfpsInner = dataMap.get(DYNAMIC_FPS_INNER);
                if (dfpsInner != null) {
                    byte[] newDfps = processNestedMixinCompatJar(dfpsInner, apply);
                    if (newDfps != null) {
                        replacements.put(DYNAMIC_FPS_INNER, newDfps);
                    }
                }
            }
            case SKYAESTHETICS_JAR -> {
                patchClassEntry(dataMap, replacements,
                    "fr/tathan/sky_aesthetics/client/utils/SkyHelper.class",
                    PatchS50Jar20::patchSkyHelper);
                patchClassEntry(dataMap, replacements,
                    "fr/tathan/sky_aesthetics/Compat264.class",
                    PatchS50Jar20::patchSkyCompat264);
                patchClassEntry(dataMap, replacements,
                    "fr/tathan/sky_aesthetics/mixin/client/WeatherEffectRendererMixin.class",
                    PatchS50Jar20::patchSkyWeatherMixin);
                patchClassEntry(dataMap, replacements,
                    "fr/tathan/sky_aesthetics/mixin/client/ClientLevelMixin.class",
                    PatchS50Jar20::patchSkyClientLevelMixin);
            }
            default -> {
                return false;
            }
        }

        if (replacements.isEmpty()) return false;
        if (!apply) return true;

        writeJarAtomic(jarPath, entries, dataMap, replacements);
        return true;
    }

    static byte[] processSodiumInnerJar(byte[] innerOrig, boolean apply) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> dataMap = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(innerOrig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (dataMap.containsKey(nm)) continue;
                entries.add(ze);
                dataMap.put(nm, zis.readAllBytes());
            }
        }
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        patchClassEntry(dataMap, replacements,
            "me/flashyreese/mods/sodiumextra/mixin/fog/MixinOcclusionCuller.class",
            PatchS50Jar20::patchSodiumOcclusionCuller);
        patchClassEntry(dataMap, replacements,
            "me/flashyreese/mods/sodiumextra/mixin/fog/MixinTraversableTree.class",
            PatchS50Jar20::patchSodiumTraversableTree);
        patchClassEntry(dataMap, replacements,
            "me/flashyreese/mods/sodiumextra/mixin/biome_colors/MixinBiomeColors.class",
            PatchS50Jar20::patchSodiumBiomeColors);
        patchClassEntry(dataMap, replacements,
            "me/flashyreese/mods/sodiumextra/mixin/render/entity/MixinLivingEntityRenderer.class",
            PatchS50Jar20::patchSodiumLivingEntityName);
        patchClassEntry(dataMap, replacements,
            "me/flashyreese/mods/sodiumextra/mixin/render/entity/MixinItemFrameEntityRenderer.class",
            PatchS50Jar20::patchSodiumItemFrameName);
        patchClassEntry(dataMap, replacements,
            "net/caffeinemc/mods/sodium/client/world/biome/LevelColorCache.class",
            PatchS50Jar20::patchSodiumLevelColorCache);
        upgradeMixinCompatLevels(dataMap, replacements);

        if (replacements.isEmpty()) return null;
        if (!apply) return new byte[0];
        return serializeZip(entries, dataMap, replacements);
    }

    static byte[] processNestedMixinCompatJar(byte[] innerOrig, boolean apply) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> dataMap = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(innerOrig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (dataMap.containsKey(nm)) continue;
                entries.add(ze);
                dataMap.put(nm, zis.readAllBytes());
            }
        }
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        upgradeMixinCompatLevels(dataMap, replacements);
        if (replacements.isEmpty()) return null;
        if (!apply) return new byte[0];
        return serializeZip(entries, dataMap, replacements);
    }

    static void upgradeMixinCompatLevels(Map<String, byte[]> dataMap, Map<String, byte[]> replacements) {
        for (Map.Entry<String, byte[]> e : dataMap.entrySet()) {
            String nm = e.getKey();
            if (nm.contains("/")) continue;
            if (!(nm.endsWith(".mixins.json") || (nm.startsWith("mixins.") && nm.endsWith(".json")))) continue;
            String text = new String(e.getValue(), StandardCharsets.UTF_8);
            if (!text.contains("\"package\"")) continue;

            String updated = text;
            Matcher m = COMPAT_PAT.matcher(text);
            if (m.find()) {
                if ("25".equals(m.group(1))) continue;
                updated = m.replaceFirst("\"compatibilityLevel\": \"JAVA_25\"");
            } else {
                Matcher mv = MINVER_PAT.matcher(text);
                if (!mv.find()) continue;
                String nl = text.contains("\r\n") ? "\r\n" : "\n";
                String rep = Matcher.quoteReplacement(mv.group(1) + mv.group(2) + nl
                    + mv.group(1) + "\"compatibilityLevel\": \"JAVA_25\",");
                updated = mv.replaceFirst(rep);
            }
            if (!updated.equals(text)) {
                replacements.put(nm, updated.getBytes(StandardCharsets.UTF_8));
            }
        }
    }

    static void patchClassEntry(Map<String, byte[]> dataMap, Map<String, byte[]> replacements,
                                String entryName, ClassPatcher patcher) throws Exception {
        byte[] raw = dataMap.get(entryName);
        if (raw == null) {
            throw new IllegalStateException("Missing class entry: " + entryName);
        }
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        boolean changed = patcher.patch(cn);
        if (!changed) return;

        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClassBytes(entryName, outBytes);
        replacements.put(entryName, outBytes);
    }

    static void verifyClassBytes(String entryName, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException(entryName + ": classfile major " + major + " > 69");
        }
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        // Binary duplicate (name, desc) check (catches #6308!)
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fields.add(k)) {
                throw new IllegalStateException(entryName + ": duplicate field " + k);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!methods.add(k)) {
                throw new IllegalStateException(entryName + ": duplicate method " + k);
            }
        }

        // CheckClassAdapter structural check (validates bytecode, descriptors, labels, frames, maxs
        // without requiring Minecraft/NeoForge classes on the ASM classpath)
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        // BasicVerifier dataflow pass on every method
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions != null && m.instructions.size() > 0) {
                analyzer.analyze(cn.name, m);
            }
        }
    }

    static byte[] serializeZip(List<ZipEntry> entries, Map<String, byte[]> dataMap,
                               Map<String, byte[]> replacements) throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(1 << 20);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSig(nm)) continue;
                byte[] data = replacements.getOrDefault(nm, dataMap.get(nm));
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) {
                    out.setLastModifiedTime(ze.getLastModifiedTime());
                } else if (ze.getTime() != -1L) {
                    out.setTime(ze.getTime());
                }
                String low = nm.toLowerCase(Locale.ROOT);
                boolean mustStore = ze.isDirectory()
                    || ze.getMethod() == ZipEntry.STORED
                    || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"));
                int method = mustStore ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!ze.isDirectory()) {
                    zos.write(data);
                }
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    static void writeJarAtomic(Path jarPath, List<ZipEntry> entries, Map<String, byte[]> dataMap,
                               Map<String, byte[]> replacements) throws Exception {
        byte[] bytes = serializeZip(entries, dataMap, replacements);
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50_tmp");
        try {
            Files.write(tmp, bytes);
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static AnnotationNode makeModifyReturnValue(String targetMethod) {
        AnnotationNode at = new AnnotationNode(AT_DESC);
        at.values = new ArrayList<>(List.of("value", "RETURN"));
        AnnotationNode mrv = new AnnotationNode(MRV_DESC);
        mrv.values = new ArrayList<>(List.of(
            "method", new ArrayList<>(List.of(targetMethod)),
            "at", new ArrayList<>(List.of(at))
        ));
        return mrv;
    }

    static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack);
    }

    static FrameNode fullFrame(Object... locals) {
        return new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[0]);
    }

    static void resetForRewrite(MethodNode m, int newAccess, String newDesc, String mrvTarget) {
        m.access = newAccess;
        m.desc = newDesc;
        m.signature = null;
        m.localVariables = null;
        m.parameters = null;
        m.tryCatchBlocks.clear();
        m.instructions.clear();
        m.visibleAnnotations = new ArrayList<>(List.of(makeModifyReturnValue(mrvTarget)));
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof FrameNode || cur instanceof LabelNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    // =========================================================================
    // 1. MORECULLING PATCHES
    // =========================================================================

    static boolean patchMoreCullingNullShapes(ClassNode cn) {
        MethodNode m = findMethod(cn, "shouldDrawFace",
            "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z");
        if (m == null) throw new IllegalStateException("Missing CullingUtils.shouldDrawFace");

        VarInsnNode storeThisShape = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 8) {
                storeThisShape = vi;
                break;
            }
        }
        if (storeThisShape == null) throw new IllegalStateException("Missing astore 8 in CullingUtils.shouldDrawFace");

        // Idempotency check: next real insns are ALOAD 7, IFNULL, ALOAD 8, IFNULL
        AbstractInsnNode r1 = nextReal(storeThisShape);
        AbstractInsnNode r2 = nextReal(r1);
        if (r1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 7
                && r2 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNULL) {
            return false;
        }

        // Find existing IF_ACMPEQ target (L85: iconst_1; ireturn) right after Shapes.empty()
        LabelNode retTrueLabel = null;
        for (AbstractInsnNode n = storeThisShape.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/phys/shapes/Shapes")
                    && mi.name.equals("empty")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) {
                    retTrueLabel = j.label;
                    break;
                }
            }
        }
        if (retTrueLabel == null) throw new IllegalStateException("Missing Shapes.empty() IF_ACMPEQ label");

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 7));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, retTrueLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, retTrueLabel));
        m.instructions.insert(storeThisShape, guard);
        return true;
    }

    static boolean patchMoreCullingLeavesMixin(ClassNode cn) {
        String newDesc = "(ZLnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z";
        if (hasMethod(cn, "skipRendering", newDesc)) return false;
        MethodNode m = findMethod(cn, "skipRendering",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing LeavesBlock_typesMixin.skipRendering");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, newDesc, "skipRendering");
        String self = cn.name;
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String dir = "net/minecraft/core/Direction";
        String cfg = "ca/fxco/moreculling/config/MoreCullingConfig";
        String modeCls = "ca/fxco/moreculling/config/option/LeavesCullingMode";
        Object[] loc5 = {self, Opcodes.INTEGER, bs, bs, dir};
        Object[] loc6 = {self, Opcodes.INTEGER, bs, bs, dir, modeCls};

        LabelNode lCheck = new LabelNode();
        LabelNode lDoCull = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        LabelNode lRetTrue = new LabelNode();

        InsnList il = m.instructions;
        // if (original) return true;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheck));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCheck);
        il.add(fullFrame(loc5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/fxco/moreculling/MoreCulling", "CONFIG", "L" + cfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cfg, "leavesCullingMode", "L" + modeCls + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, modeCls, "FAST", "L" + modeCls + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDoCull));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "ca/fxco/moreculling/utils/CullingUtils", "areLeavesOpaque", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDoCull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, modeCls, "VERTICAL", "L" + modeCls + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, dir, "getAxis", "()Lnet/minecraft/core/Direction$Axis;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction$Axis", "Y", "Lnet/minecraft/core/Direction$Axis;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetFalse));

        il.add(lDoCull);
        il.add(fullFrame(loc6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "ca/fxco/moreculling/api/block/LeavesCulling"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/Block", "skipRendering",
            "(L" + bs + ";L" + bs + ";L" + dir + ";)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetTrue);
        il.add(fullFrame(loc6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(fullFrame(loc6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchMoreCullingMangroveMixin(ClassNode cn) {
        String newDesc = "(ZLnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z";
        if (hasMethod(cn, "moreculling$skipRendering", newDesc)) return false;
        MethodNode m = findMethod(cn, "moreculling$skipRendering",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MangroveRootsBlock_typesMixin.moreculling$skipRendering");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, newDesc, "skipRendering");
        String self = cn.name;
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String dir = "net/minecraft/core/Direction";
        String cfg = "ca/fxco/moreculling/config/MoreCullingConfig";
        String modeCls = "ca/fxco/moreculling/config/option/LeavesCullingMode";
        Object[] loc5 = {self, Opcodes.INTEGER, bs, bs, dir};

        LabelNode lCheck = new LabelNode();
        LabelNode lDoCull = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        LabelNode lRetTrue = new LabelNode();

        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheck));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCheck);
        il.add(fullFrame(loc5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/fxco/moreculling/MoreCulling", "CONFIG", "L" + cfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cfg, "includeMangroveRoots", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/fxco/moreculling/MoreCulling", "CONFIG", "L" + cfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cfg, "leavesCullingMode", "L" + modeCls + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, modeCls, "FAST", "L" + modeCls + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDoCull));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "ca/fxco/moreculling/utils/CullingUtils", "areLeavesOpaque", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));

        il.add(lDoCull);
        il.add(fullFrame(loc5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, bs, "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "ca/fxco/moreculling/api/block/LeavesCulling"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/Block", "skipRendering",
            "(L" + bs + ";L" + bs + ";L" + dir + ";)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetTrue);
        il.add(fullFrame(loc5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(fullFrame(loc5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // =========================================================================
    // 2. IRIS PATCHES
    // =========================================================================

    static boolean patchIrisShaderKeyWarns(ClassNode cn) {
        MethodNode m = findMethod(cn, "findBestMatch",
            "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;Lnet/irisshaders/iris/shaderpack/loading/ProgramId;)Lnet/irisshaders/iris/pipeline/programs/ShaderKey;");
        if (m == null) throw new IllegalStateException("Missing ShaderKey.findBestMatch");
        List<MethodInsnNode> warns = new ArrayList<>();
        int debugCount = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/irisshaders/iris/IrisLogging")
                    && mi.desc.equals("(Ljava/lang/String;)V")) {
                if (mi.name.equals("warn")) warns.add(mi);
                else if (mi.name.equals("debug")) debugCount++;
            }
        }
        if (warns.size() == 1 && debugCount >= 4) return false;
        if (warns.size() != 4) {
            throw new IllegalStateException("Unexpected IrisLogging.warn count in ShaderKey.findBestMatch: " + warns.size());
        }
        // Lower first 3 matched-fallback warnings to debug; keep 4th (unmatched null) as warn
        for (int i = 0; i < 3; i++) {
            warns.get(i).name = "debug";
        }
        return true;
    }

    static boolean patchIrisWorldUniformsWarn(ClassNode cn) {
        String helperName = "oalgo$logUnmappedPipeline";
        String helperDesc = "(Lnet/irisshaders/iris/IrisLogging;Ljava/lang/String;[Ljava/lang/Object;)V";
        if (hasMethod(cn, helperName, helperDesc)) return false;

        MethodNode m = findMethod(cn, "iris$checkPipeline",
            "(Lcom/mojang/renderpearl/api/pipeline/CompiledRenderPipeline;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)V");
        if (m == null) throw new IllegalStateException("Missing MixinWorldUniforms.iris$checkPipeline");

        MethodInsnNode targetWarn = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/irisshaders/iris/IrisLogging")
                    && mi.name.equals("warn") && mi.desc.equals("(Ljava/lang/String;[Ljava/lang/Object;)V")) {
                targetWarn = mi;
                break;
            }
        }
        if (targetWarn == null) throw new IllegalStateException("Missing IrisLogging.warn in iris$checkPipeline");

        m.instructions.set(targetWarn, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));

        // Add helper: suppress WARN (log debug if ENABLE_SPAM) for SHADOW entity_shadow and veil:dynamic/*
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName, helperDesc, null, null);
        String logCls = "net/irisshaders/iris/IrisLogging";
        String phaseCls = "net/irisshaders/iris/targets/WorldRenderTargets$Phase";
        Object[] loc3 = {logCls, "java/lang/String", "[Ljava/lang/Object;"};
        Object[] loc5 = {logCls, "java/lang/String", "[Ljava/lang/Object;", "java/lang/Object", "java/lang/String"};

        LabelNode lCheckVeil = new LabelNode();
        LabelNode lSuppress = new LabelNode();
        LabelNode lWarn = new LabelNode();
        LabelNode lEnd = new LabelNode();

        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lWarn));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lWarn));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/String"));
        LabelNode lPopWarn = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPopWarn));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // if (phase == Phase.SHADOW && "minecraft:pipeline/entity_shadow".equals(name)) -> suppress
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, phaseCls, "SHADOW", "L" + phaseCls + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckVeil));
        il.add(new LdcInsnNode("minecraft:pipeline/entity_shadow"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lSuppress));

        // if (name.startsWith("veil:dynamic/")) -> suppress
        il.add(lCheckVeil);
        il.add(fullFrame(loc5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new LdcInsnNode("veil:dynamic/"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lWarn));

        il.add(lSuppress);
        il.add(fullFrame(loc5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, logCls, "ENABLE_SPAM", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new LdcInsnNode("Skipping "));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/Object;)Ljava/lang/StringBuilder;", false));
        il.add(new LdcInsnNode(" draw: no Iris shader mapping for pipeline "));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, logCls, "debug", "(Ljava/lang/String;)V", false));

        il.add(lEnd);
        il.add(fullFrame(loc5));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lPopWarn);
        il.add(fullFrame(new Object[]{logCls, "java/lang/String", "[Ljava/lang/Object;", "java/lang/Object"}, new Object[]{"java/lang/Object"}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lWarn);
        il.add(fullFrame(loc3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, logCls, "warn", "(Ljava/lang/String;[Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(helper);
        return true;
    }

    static boolean patchIrisDhScreenquad(ClassNode cn) {
        MethodNode m = findMethod(cn, "prepare", "()V");
        if (m == null) throw new IllegalStateException("Missing IrisDhProgram.prepare");
        String builder = "com/mojang/blaze3d/pipeline/RenderPipeline$Builder";
        String idCls = "net/minecraft/resources/Identifier";
        String strDesc = "(Ljava/lang/String;)L" + builder + ";";
        String idDesc = "(L" + idCls + ";)L" + builder + ";";
        String factoryDesc = "(Ljava/lang/String;Ljava/lang/String;)L" + idCls + ";";

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "core/screenquad".equals(ldc.cst)) {
                AbstractInsnNode nxt = nextReal(ldc);
                if (nxt instanceof MethodInsnNode mi && mi.owner.equals(idCls)
                        && mi.name.equals("fromNamespaceAndPath") && mi.desc.equals(factoryDesc)) {
                    AbstractInsnNode nxt2 = nextReal(mi);
                    if (nxt2 instanceof MethodInsnNode mi2 && mi2.owner.equals(builder)
                            && mi2.name.equals("withVertexShader") && mi2.desc.equals(idDesc)) {
                        return false;
                    }
                }
                if (nxt instanceof MethodInsnNode mi && mi.owner.equals(builder)
                        && mi.name.equals("withVertexShader") && mi.desc.equals(strDesc)) {
                    m.instructions.insertBefore(ldc, new LdcInsnNode("iris"));
                    m.instructions.insert(ldc, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, idCls, "fromNamespaceAndPath", factoryDesc, false));
                    m.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL, builder, "withVertexShader", idDesc, false));
                    return true;
                }
            }
        }
        throw new IllegalStateException("Missing withVertexShader(\"core/screenquad\") in IrisDhProgram.prepare");
    }

    static boolean patchIrisSunriseReturn(ClassNode cn) {
        MethodNode m = findMethod(cn, "iris$getSunriseColor",
            "(Lcom/mojang/renderpearl/api/commands/RenderPass;Lcom/mojang/blaze3d/vertex/PoseStack;FLorg/joml/Vector4fc;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (m == null) throw new IllegalStateException("Missing MixinDimensionSpecialEffects.iris$getSunriseColor");

        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(CI_OWNER) && mi.name.equals("cancel")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt != null && nxt.getOpcode() == Opcodes.RETURN) {
                    return false;
                }
                m.instructions.insert(mi, new InsnNode(Opcodes.RETURN));
                return true;
            }
        }
        throw new IllegalStateException("Missing CallbackInfo.cancel in iris$getSunriseColor");
    }

    static boolean patchIrisShadeBrightness(ClassNode cn) {
        if (hasMethod(cn, "getShadeBrightness", "(F)F")) return false;
        MethodNode m = findMethod(cn, "getShadeBrightness",
            "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinBlockStateBehavior.getShadeBrightness");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, "(F)F", "getShadeBrightness");
        InsnList il = m.instructions;
        String wrs = "net/irisshaders/iris/shaderpack/materialmap/WorldRenderingSettings";
        // return 1.0F - WorldRenderingSettings.INSTANCE.getAmbientOcclusionLevel() * (1.0F - original);
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, wrs, "INSTANCE", "L" + wrs + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, wrs, "getAmbientOcclusionLevel", "()F", false));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FSUB));
        il.add(new InsnNode(Opcodes.FRETURN));
        return true;
    }

    static boolean patchIrisRenderPipeline(ClassNode cn) {
        String vfDesc = "(Lcom/mojang/blaze3d/vertex/VertexFormat;)Lcom/mojang/blaze3d/vertex/VertexFormat;";
        String listDesc = "(Ljava/util/List;)Ljava/util/List;";
        boolean ok1 = hasMethod(cn, "iris$change", vfDesc);
        boolean ok2 = hasMethod(cn, "iris$change2", listDesc);
        if (ok1 && ok2) return false;

        if (!ok1) {
            MethodNode m1 = findMethod(cn, "iris$change",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (m1 == null) throw new IllegalStateException("Missing MixinRenderPipeline.iris$change");
            rewriteIrisRenderPipelineMethod(cn.name, m1, vfDesc, "getVertexFormatBinding",
                "com/mojang/blaze3d/vertex/VertexFormat", "extend",
                "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;Lcom/mojang/blaze3d/vertex/VertexFormat;)Lcom/mojang/blaze3d/vertex/VertexFormat;");
        }
        if (!ok2) {
            MethodNode m2 = findMethod(cn, "iris$change2",
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (m2 == null) throw new IllegalStateException("Missing MixinRenderPipeline.iris$change2");
            rewriteIrisRenderPipelineMethod(cn.name, m2, listDesc, "getVertexFormatBindings",
                "java/util/List", "getExtendedFormats",
                "(Lcom/mojang/blaze3d/pipeline/RenderPipeline;Ljava/util/List;)Ljava/util/List;");
        }
        return true;
    }

    static void rewriteIrisRenderPipelineMethod(String self, MethodNode m, String newDesc, String target,
                                                String paramType, String helperMethod, String helperDesc) {
        resetForRewrite(m, Opcodes.ACC_PRIVATE, newDesc, target);
        LabelNode lRet = new LabelNode();
        InsnList il = m.instructions;
        // Reordered: isPackInUseQuick -> isRenderingLevel (cheap static boolean!) -> thread name -> skipExtension
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/Iris", "isPackInUseQuick", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "isRenderingLevel", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "getName", "()Ljava/lang/String;", false));
        il.add(new LdcInsnNode("Render"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "skipExtension", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/blaze3d/pipeline/RenderPipeline"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/vertices/IrisVertexFormats", helperMethod, helperDesc, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRet);
        il.add(fullFrame(self, paramType));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
    }

    static boolean patchIrisRenderType(ClassNode cn) {
        String newDesc = "(Lcom/mojang/blaze3d/vertex/VertexFormat;)Lcom/mojang/blaze3d/vertex/VertexFormat;";
        if (hasMethod(cn, "iris$change", newDesc)) return false;
        MethodNode m = findMethod(cn, "iris$change",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinRenderType.iris$change");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, newDesc, "format");
        String self = cn.name;
        String vf = "com/mojang/blaze3d/vertex/VertexFormat";
        String dvf = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
        String ivf = "net/irisshaders/iris/vertices/IrisVertexFormats";
        Object[] loc = {self, vf};

        LabelNode lCheck2 = new LabelNode();
        LabelNode lCheck3 = new LabelNode();
        LabelNode lCheck4 = new LabelNode();
        LabelNode lRet = new LabelNode();

        InsnList il = m.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/Iris", "isPackInUseQuick", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "renderWithExtendedVertexFormat", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "isRenderingLevel", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // BLOCK -> TERRAIN
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, dvf, "BLOCK", "L" + vf + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, vf, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheck2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ivf, "TERRAIN", "L" + vf + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        // POSITION_TEX_LIGHTMAP_COLOR -> GLYPH
        il.add(lCheck2);
        il.add(fullFrame(loc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, dvf, "POSITION_TEX_LIGHTMAP_COLOR", "L" + vf + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, vf, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheck3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ivf, "GLYPH", "L" + vf + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        // ENTITY -> ENTITY
        il.add(lCheck3);
        il.add(fullFrame(loc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, dvf, "ENTITY", "L" + vf + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, vf, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheck4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ivf, "ENTITY", "L" + vf + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        // ENTITY_GLINT_SPECIAL -> ENTITY_GLINT_SPECIAL
        il.add(lCheck4);
        il.add(fullFrame(loc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, dvf, "ENTITY_GLINT_SPECIAL", "L" + vf + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, vf, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ivf, "ENTITY_GLINT_SPECIAL", "L" + vf + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRet);
        il.add(fullFrame(loc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchIrisShaderManagerOverrides(ClassNode cn) {
        String cp = "com/mojang/renderpearl/api/pipeline/CompiledRenderPipeline";
        String rp = "com/mojang/blaze3d/pipeline/RenderPipeline";
        String sp = "com/mojang/renderpearl/api/pipeline/RenderPassLayout$Subpass";
        String newDesc = "(L" + cp + ";L" + rp + ";L" + sp + ";)L" + cp + ";";
        if (hasMethod(cn, "iris$overridePipeline", newDesc)) return false;

        MethodNode m = findMethod(cn, "iris$overridePipeline",
            "(L" + rp + ";L" + sp + ";L" + CIR_OWNER + ";)V");
        if (m == null) throw new IllegalStateException("Missing MixinShaderManager_Overrides.iris$overridePipeline");

        resetForRewrite(m, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, newDesc, "getCompiledPipelineNullable");
        String frp = "com/mojang/renderpearl/frontend/FrontendRenderPipeline";
        String irp = "net/irisshaders/iris/pipeline/IrisRenderingPipeline";
        String wrp = "net/irisshaders/iris/pipeline/WorldRenderingPipeline";
        String sk = "net/irisshaders/iris/pipeline/programs/ShaderKey";
        String sm = "net/irisshaders/iris/pipeline/programs/ShaderMap";
        String es = "net/irisshaders/iris/pipeline/programs/ExtendedShader";
        Object[] loc3 = {cp, rp, sp};

        LabelNode lRet = new LabelNode();
        InsnList il = m.instructions;
        // local 0=original, 1=pipeline, 2=subpass
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, frp));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, frp));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/Iris", "getPipelineManager",
            "()Lnet/irisshaders/iris/pipeline/PipelineManager;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/pipeline/PipelineManager",
            "getPipelineNullable", "()L" + wrp + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, irp));
        LabelNode lPopRet = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPopRet));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, irp));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, irp, "shouldOverrideShaders", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "bypass", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/irisshaders/iris/vertices/ImmediateState", "temporarilyIgnorePass", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/pipeline/IrisPipelines", "getPipeline",
            "(L" + irp + ";L" + rp + ";)L" + sk + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, irp, "getShaderMap", "()L" + sm + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, sm, "getShader", "(L" + sk + ";)L" + es + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, es, "override", "(L" + rp + ";L" + frp + ";)L" + frp + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lPopRet);
        il.add(fullFrame(new Object[]{cp, rp, sp, frp}, new Object[]{wrp}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(fullFrame(loc3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    static boolean patchIrisItemStackFoil(ClassNode cn) {
        if (hasMethod(cn, "fism$cancelGlintRendering", "(Z)Z")) return false;
        MethodNode m = findMethod(cn, "fism$cancelGlintRendering",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing ItemStackMixin.fism$cancelGlintRendering");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, "(Z)Z", "hasFoil");
        LabelNode lRetFalse = new LabelNode();
        InsnList il = m.instructions;
        String api = "net/irisshaders/iris/apiimpl/IrisApiV0Impl";
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, api, "INSTANCE", "L" + api + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, api, "isRenderingShadowPass", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(fullFrame(cn.name, Opcodes.INTEGER));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchIrisClientLanguage(ClassNode cn) {
        String getDesc = "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;";
        String hasDesc = "(ZLjava/lang/String;)Z";
        boolean ok1 = hasMethod(cn, "iris$addLanguageEntries", getDesc);
        boolean ok2 = hasMethod(cn, "iris$addLanguageEntriesToTranslationChecks", hasDesc);
        if (ok1 && ok2) return false;

        if (!ok1) {
            MethodNode m1 = findMethod(cn, "iris$addLanguageEntries",
                "(Ljava/lang/String;Ljava/lang/String;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (m1 == null) throw new IllegalStateException("Missing MixinClientLanguage.iris$addLanguageEntries");
            resetForRewrite(m1, Opcodes.ACC_PRIVATE, getDesc, "getOrDefault");
            LabelNode lRetOrig = new LabelNode();
            InsnList il = m1.instructions;
            // local 0=this, 1=original, 2=key, 3=defaultValue
            // if (original != defaultValue) return original;
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetOrig));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "iris$lookupOverriddenEntry",
                "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.DUP));
            LabelNode lPopRetOrig = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPopRetOrig));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lPopRetOrig);
            il.add(fullFrame(new Object[]{cn.name, "java/lang/String", "java/lang/String", "java/lang/String"},
                new Object[]{"java/lang/String"}));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRetOrig);
            il.add(fullFrame(cn.name, "java/lang/String", "java/lang/String", "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        if (!ok2) {
            MethodNode m2 = findMethod(cn, "iris$addLanguageEntriesToTranslationChecks",
                "(Ljava/lang/String;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (m2 == null) throw new IllegalStateException("Missing MixinClientLanguage.iris$addLanguageEntriesToTranslationChecks");
            resetForRewrite(m2, Opcodes.ACC_PRIVATE, hasDesc, "has");
            LabelNode lRetTrue = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            InsnList il = m2.instructions;
            // local 0=this, 1=original, 2=key
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRetTrue));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "iris$lookupOverriddenEntry",
                "(Ljava/lang/String;)Ljava/lang/String;", false));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));

            il.add(lRetTrue);
            il.add(fullFrame(cn.name, Opcodes.INTEGER, "java/lang/String"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lRetFalse);
            il.add(fullFrame(cn.name, Opcodes.INTEGER, "java/lang/String"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        return true;
    }

    static boolean patchIrisCloudsOverride(ClassNode cn) {
        String cs = "net/minecraft/client/CloudStatus";
        String newDesc = "(L" + cs + ";)L" + cs + ";";
        if (hasMethod(cn, "iris$overrideCloudsType", newDesc)) return false;

        MethodNode m = findMethod(cn, "iris$overrideCloudsType",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinOptions_CloudsOverride.iris$overrideCloudsType");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, newDesc, "getCloudStatus");
        String wrp = "net/irisshaders/iris/pipeline/WorldRenderingPipeline";
        String cset = "net/irisshaders/iris/shaderpack/properties/CloudSetting";
        Object[] loc2 = {cn.name, cs};
        Object[] loc4 = {cn.name, cs, wrp, cset};

        LabelNode lCheckFast = new LabelNode();
        LabelNode lCheckFancy = new LabelNode();
        LabelNode lRetOrig = new LabelNode();

        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "renderDistance", "Lnet/minecraft/client/OptionInstance;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/OptionInstance", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lRetOrig));

        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/irisshaders/iris/Iris", "getPipelineManager",
            "()Lnet/irisshaders/iris/pipeline/PipelineManager;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/irisshaders/iris/pipeline/PipelineManager",
            "getPipelineNullable", "()L" + wrp + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetOrig));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, wrp, "getCloudSetting", "()L" + cset + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cset, "OFF", "L" + cset + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckFast));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cs, "OFF", "L" + cs + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckFast);
        il.add(fullFrame(loc4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cset, "FAST", "L" + cset + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckFancy));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cs, "FAST", "L" + cs + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCheckFancy);
        il.add(fullFrame(loc4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cset, "FANCY", "L" + cset + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lRetOrig));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cs, "FANCY", "L" + cs + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetOrig);
        il.add(fullFrame(loc2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // =========================================================================
    // 3. SODIUM-SUITE (NESTED JIJ) PATCHES
    // =========================================================================

    static boolean patchSodiumOcclusionCuller(ClassNode cn) {
        if (hasMethod(cn, "sodiumExtra$isWithinCylinderDistance", "(ZFFF)Z")) return false;
        MethodNode m = findMethod(cn, "sodiumExtra$isWithinCylinderDistance",
            "(FFFLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinOcclusionCuller.sodiumExtra$isWithinCylinderDistance");

        resetForRewrite(m, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "(ZFFF)Z", "isWithinCylinderDistance");
        String fdh = "me/flashyreese/mods/sodiumextra/client/fog/FogDistanceHelper";
        LabelNode lRetOrig = new LabelNode();
        InsnList il = m.instructions;
        // local 0=original(Z), 1=dx(F), 2=dz(F), 3=maxDistance(F)
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fdh, "isExpandedCylindricalCullDistance", "(F)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fdh, "testExpandedCylindricalCullDistance", "(FFF)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetOrig);
        il.add(fullFrame(Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchSodiumTraversableTree(ClassNode cn) {
        if (hasMethod(cn, "sodiumExtra$isWithinDistance", "(ZFFFF)Z")) return false;
        MethodNode m = findMethod(cn, "sodiumExtra$isWithinDistance",
            "(FFFFLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinTraversableTree.sodiumExtra$isWithinDistance");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, "(ZFFFF)Z", "isWithinDistance");
        String fdh = "me/flashyreese/mods/sodiumextra/client/fog/FogDistanceHelper";
        LabelNode lRetOrig = new LabelNode();
        InsnList il = m.instructions;
        // local 0=this, 1=original(Z), 2=x(F), 3=y(F), 4=z(F), 5=maxDistance(F)
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fdh, "isExpandedCylindricalCullDistance", "(F)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetOrig));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, fdh, "testExpandedCylindricalCullDistance", "(FFF)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetOrig);
        il.add(fullFrame(cn.name, Opcodes.INTEGER, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchSodiumBiomeColors(ClassNode cn) {
        String[][] specs = {
            {"grassColor", "getAverageGrassColor", "9551193"},
            {"waterColor", "getAverageWaterColor", "4159204"},
            {"foliageColor", "getAverageFoliageColor", "5877296"},
        };
        boolean anyChanged = false;
        String seMod = "me/flashyreese/mods/sodiumextra/client/SodiumExtraClientMod";
        String seOpts = "me/flashyreese/mods/sodiumextra/client/config/SodiumExtraGameOptions";
        String seDetail = seOpts + "$DetailSettings";

        for (String[] sp : specs) {
            if (hasMethod(cn, sp[0], "(I)I")) continue;
            MethodNode m = findMethod(cn, sp[0],
                "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
            if (m == null) throw new IllegalStateException("Missing MixinBiomeColors." + sp[0]);

            resetForRewrite(m, Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "(I)I", sp[1]);
            LabelNode lDefault = new LabelNode();
            InsnList il = m.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, seMod, "options", "()L" + seOpts + ";", false));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, seOpts, "detailSettings", "L" + seDetail + ";"));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, seDetail, "biomeColors", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDefault));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lDefault);
            il.add(fullFrame(Opcodes.INTEGER));
            il.add(new LdcInsnNode(Integer.parseInt(sp[2])));
            il.add(new InsnNode(Opcodes.IRETURN));
            anyChanged = true;
        }
        return anyChanged;
    }

    static boolean patchSodiumLivingEntityName(ClassNode cn) {
        String newDesc = "(ZLnet/minecraft/world/entity/LivingEntity;D)Z";
        if (hasMethod(cn, "shouldShowName", newDesc)) return false;
        MethodNode m = findMethod(cn, "shouldShowName",
            "(Lnet/minecraft/world/entity/LivingEntity;DLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinLivingEntityRenderer.shouldShowName");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, newDesc,
            "shouldShowName(Lnet/minecraft/world/entity/LivingEntity;D)Z");
        String seMod = "me/flashyreese/mods/sodiumextra/client/SodiumExtraClientMod";
        String seOpts = "me/flashyreese/mods/sodiumextra/client/config/SodiumExtraGameOptions";
        String seRender = seOpts + "$RenderSettings";
        Object[] loc = {cn.name, Opcodes.INTEGER, "net/minecraft/world/entity/LivingEntity", Opcodes.DOUBLE};

        LabelNode lRetFalse = new LabelNode();
        LabelNode lRetTrue = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/player/AbstractClientPlayer"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetTrue));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, seMod, "options", "()L" + seOpts + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, seOpts, "renderSettings", "L" + seRender + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, seRender, "playerNameTag", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));

        il.add(lRetTrue);
        il.add(fullFrame(loc));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(fullFrame(loc));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchSodiumItemFrameName(ClassNode cn) {
        if (hasMethod(cn, "hasLabel", "(Z)Z")) return false;
        MethodNode m = findMethod(cn, "hasLabel",
            "(Lnet/minecraft/world/entity/decoration/ItemFrame;DLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing MixinItemFrameEntityRenderer.hasLabel");

        resetForRewrite(m, Opcodes.ACC_PRIVATE, "(Z)Z",
            "shouldShowName(Lnet/minecraft/world/entity/decoration/ItemFrame;D)Z");
        String seMod = "me/flashyreese/mods/sodiumextra/client/SodiumExtraClientMod";
        String seOpts = "me/flashyreese/mods/sodiumextra/client/config/SodiumExtraGameOptions";
        String seRender = seOpts + "$RenderSettings";
        LabelNode lRetFalse = new LabelNode();

        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, seMod, "options", "()L" + seOpts + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, seOpts, "renderSettings", "L" + seRender + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, seRender, "itemFrameNameTag", "Z"));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(fullFrame(cn.name, Opcodes.INTEGER));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchSodiumLevelColorCache(ClassNode cn) {
        String sliceArr = "[Lnet/caffeinemc/mods/sodium/client/world/biome/LevelColorCache$Slice;";
        String helperName = "oalgo$getOrInitSlices";
        String helperDesc = "(Lnet/minecraft/world/level/ColorResolver;)" + sliceArr;
        if (hasMethod(cn, helperName, helperDesc)) return false;

        MethodNode m = findMethod(cn, "getColor", "(Lnet/minecraft/world/level/ColorResolver;III)I");
        if (m == null) throw new IllegalStateException("Missing LevelColorCache.getColor");

        // Find: aload_0; getfield slices; aload_1; invokevirtual containsKey; ifne L75; ... checkcast [Slice;
        AbstractInsnNode startAload0 = null;
        AbstractInsnNode endCheckcast = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("containsKey")
                    && mi.owner.equals("it/unimi/dsi/fastutil/objects/Reference2ReferenceOpenHashMap")) {
                // Walk backwards to aload 0 (3 insns back: aload 1, getfield slices, aload 0)
                AbstractInsnNode p1 = mi.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null;
                if (p3 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    startAload0 = p3;
                }
            }
            if (startAload0 != null && n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && sliceArr.equals(ti.desc)) {
                endCheckcast = ti;
                break;
            }
        }
        if (startAload0 == null || endCheckcast == null) {
            throw new IllegalStateException("Anchor mismatch in LevelColorCache.getColor");
        }

        // Replace [startAload0 .. endCheckcast] with: aload_0; aload_1; invokevirtual oalgo$getOrInitSlices
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, helperName, helperDesc, false));
        m.instructions.insertBefore(startAload0, rep);

        AbstractInsnNode cur = startAload0;
        while (cur != null) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            if (cur == endCheckcast) break;
            cur = nxt;
        }

        // Normalize remaining FrameNode in getColor (at L111) to explicit F_FULL
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                m.instructions.set(fn, fullFrame(
                    cn.name,
                    "net/minecraft/world/level/ColorResolver",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                    "net/caffeinemc/mods/sodium/client/world/biome/LevelColorCache$Slice"
                ));
            }
        }

        // Add private synthetic helper oalgo$getOrInitSlices
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
            helperName, helperDesc, null, null);
        String mapCls = "it/unimi/dsi/fastutil/objects/Reference2ReferenceOpenHashMap";
        LabelNode lRet = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slices", "L" + mapCls + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mapCls, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, sliceArr));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "initializeSlices",
            "(Lnet/minecraft/world/level/ColorResolver;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slices", "L" + mapCls + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mapCls, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, sliceArr));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lRet);
        il.add(fullFrame(cn.name, "net/minecraft/world/level/ColorResolver", sliceArr));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);
        return true;
    }

    // =========================================================================
    // 4. CLIENTQOL-SUITE PATCHES (PRESERVES PR #1178 LeafHelper.class UNTOUCHED)
    // =========================================================================

    static boolean patchParticleCoreEarlyReturn(ClassNode cn) {
        MethodNode m = findMethod(cn, "particle_core_excludeAndChanceParticles",
            "(Lnet/minecraft/core/particles/ParticleOptions;DDDDDDLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (m == null) throw new IllegalStateException("Missing ParticleEngineTypeMixin.particle_core_excludeAndChanceParticles");

        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(CIR_OWNER) && mi.name.equals("setReturnValue")) {
                calls.add(mi);
            }
        }
        if (calls.size() != 3) {
            throw new IllegalStateException("Unexpected setReturnValue count in ParticleEngineTypeMixin: " + calls.size());
        }
        boolean changed = false;
        for (int i = 0; i < 2; i++) {
            MethodInsnNode mi = calls.get(i);
            AbstractInsnNode nxt = nextReal(mi);
            if (nxt != null && nxt.getOpcode() != Opcodes.RETURN) {
                m.instructions.insert(mi, new InsnNode(Opcodes.RETURN));
                changed = true;
            }
        }
        return changed;
    }

    static boolean patchFallingLeavesTextureCache(ClassNode cn) {
        String helperName = "oalgo$boundMap";
        String helperDesc = "(Ljava/util/Map;)V";
        if (hasMethod(cn, helperName, helperDesc)) return false;

        MethodNode putBlock = findMethod(cn, "putBlockColor",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;I)V");
        MethodNode putComb = findMethod(cn, "putCombinedColor",
            "(Lnet/minecraft/resources/Identifier;I[D)V");
        if (putBlock == null || putComb == null) {
            throw new IllegalStateException("Missing TextureCache.put*Color methods");
        }

        InsnList g1 = new InsnList();
        g1.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BLOCK_COLOR_CACHE", "Ljava/util/Map;"));
        g1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        putBlock.instructions.insert(g1);

        InsnList g2 = new InsnList();
        g2.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "COMBINED_COLOR_CACHE", "Ljava/util/Map;"));
        g2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helperName, helperDesc, false));
        putComb.instructions.insert(g2);

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            helperName, helperDesc, null, null);
        LabelNode lDone = new LabelNode();
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(lDone);
        il.add(fullFrame("java/util/Map"));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);
        return true;
    }

    static boolean patchFallingLeavesLoader(ClassNode cn) {
        String retCls = "de/cheaterpaul/fallingleaves/leaves/mod/types/LeafSetting$LoadedLeafSetting";
        MethodNode m = findMethod(cn, "getOrDefault", "(Lnet/minecraft/world/level/block/Block;)L" + retCls + ";");
        if (m == null) throw new IllegalStateException("Missing LeafLoader.getOrDefault");

        boolean hasContainsKey = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Map") && mi.name.equals("containsKey")) {
                hasContainsKey = true;
                break;
            }
        }
        if (!hasContainsKey) return false;

        m.localVariables = null;
        m.tryCatchBlocks.clear();
        m.instructions.clear();
        String prov = "de/cheaterpaul/fallingleaves/data/provider/LeafProvider";
        LabelNode lDef = new LabelNode();
        InsnList il = m.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
            "BLOCK", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry",
            "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LEAF_PROVIDER", "L" + prov + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, prov, "getLoadedSettings", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, retCls));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDef));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lDef);
        il.add(fullFrame("net/minecraft/world/level/block/Block", "net/minecraft/resources/Identifier", retCls));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getDefault", "()L" + retCls + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // =========================================================================
    // 5. SKYAESTHETICS-SUITE PATCHES (100% SERVER-SAFE)
    // =========================================================================

    static boolean patchSkyHelper(ClassNode cn) {
        String skyProps = "fr/tathan/sky_aesthetics/client/settings/SkyProperties";
        String selName = "oalgo$selectSky";
        String selDesc = "(Lnet/minecraft/world/level/Level;Z)L" + skyProps + ";";
        String disName = "oalgo$isDisabled";
        String disDesc = "([Ljava/lang/String;Lnet/minecraft/resources/Identifier;)Z";
        if (hasMethod(cn, selName, selDesc) && hasMethod(cn, disName, disDesc)) return false;

        // 1. Replace `id.toString(); containsString(arr, str)` in selectSky with `oalgo$isDisabled(arr, id)`
        MethodNode sel = findMethod(cn, "selectSky", selDesc);
        if (sel == null) throw new IllegalStateException("Missing SkyHelper.selectSky");
        int replacedDis = 0;
        for (AbstractInsnNode n = sel.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/resources/Identifier")
                    && mi.name.equals("toString") && mi.desc.equals("()Ljava/lang/String;")) {
                AbstractInsnNode after = nextReal(mi);
                if (after instanceof MethodInsnNode mi2 && mi2.owner.equals(cn.name)
                        && mi2.name.equals("containsString") && mi2.desc.equals("([Ljava/lang/String;Ljava/lang/String;)Z")) {
                    MethodInsnNode rep = new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, disName, disDesc, false);
                    sel.instructions.remove(mi);
                    sel.instructions.set(mi2, rep);
                    replacedDis++;
                    n = rep.getNext();
                    continue;
                }
            }
            n = nxt;
        }
        if (replacedDis != 2) {
            throw new IllegalStateException("Expected 2 disabled checks in SkyHelper.selectSky, found " + replacedDis);
        }

        // 2. Add oalgo$isDisabled(String[], Identifier)Z
        if (!hasMethod(cn, disName, disDesc)) {
            MethodNode dis = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                disName, disDesc, null, null);
            LabelNode lRetFalse = new LabelNode();
            InsnList il = dis.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "containsString", "([Ljava/lang/String;Ljava/lang/String;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lRetFalse);
            il.add(fullFrame("[Ljava/lang/String;", "net/minecraft/resources/Identifier"));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(dis);
        }

        // 3. Add public static oalgo$selectSky(Level, boolean)SkyProperties with fast isEmpty check
        if (!hasMethod(cn, selName, selDesc)) {
            MethodNode fast = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                selName, selDesc, null, null);
            String reg = "fr/tathan/sky_aesthetics/client/data/SkiesRegistry";
            LabelNode lCheckMap = new LabelNode();
            LabelNode lCallSelect = new LabelNode();
            InsnList il = fast.instructions;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, reg, "getPreviewSky", "()L" + skyProps + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckMap));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, skyProps, "world", "()Lnet/minecraft/resources/ResourceKey;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMap));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCheckMap);
            il.add(fullFrame("net/minecraft/world/level/Level", Opcodes.INTEGER, skyProps));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, reg, "SKY_PROPERTIES", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCallSelect));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCallSelect);
            il.add(fullFrame("net/minecraft/world/level/Level", Opcodes.INTEGER, skyProps));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "selectSky", selDesc, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(fast);
        }
        return true;
    }

    static boolean patchSkyCompat264(ClassNode cn) {
        MethodNode m = findMethod(cn, "tryRenderCustomSky",
            "(Lnet/minecraft/client/renderer/state/level/SkyRenderState;Lnet/minecraft/client/renderer/SkyRenderer;Lcom/mojang/renderpearl/api/commands/RenderPass;)Z");
        if (m == null) throw new IllegalStateException("Missing Compat264.tryRenderCustomSky");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$selectSky")) return false;
        }

        m.localVariables = null;
        m.tryCatchBlocks.clear();
        m.instructions.clear();
        String srs = "net/minecraft/client/renderer/state/level/SkyRenderState";
        String sr = "net/minecraft/client/renderer/SkyRenderer";
        String rp = "com/mojang/renderpearl/api/commands/RenderPass";
        String skyProps = "fr/tathan/sky_aesthetics/client/settings/SkyProperties";
        String skybox = "net/minecraft/world/level/dimension/DimensionType$Skybox";

        LabelNode lRetFalse = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, srs, "skybox", "L" + skybox + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, skybox, "NONE", "L" + skybox + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRetFalse));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/client/utils/SkyHelper",
            "oalgo$selectSky", "(Lnet/minecraft/world/level/Level;Z)L" + skyProps + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "renderSkyInPass",
            "(L" + skyProps + ";L" + srs + ";L" + sr + ";L" + rp + ";)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(fullFrame(srs, sr, rp));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    static boolean patchSkyWeatherMixin(ClassNode cn) {
        MethodNode m = findMethod(cn, "cancelWeatherPrepare",
            "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/state/level/WeatherRenderState;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (m == null) throw new IllegalStateException("Missing WeatherEffectRendererMixin.cancelWeatherPrepare");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$selectSky")) return false;
        }

        m.localVariables = null;
        m.tryCatchBlocks.clear();
        m.instructions.clear();
        String vec3 = "net/minecraft/world/phys/Vec3";
        String wrs = "net/minecraft/client/renderer/state/level/WeatherRenderState";
        String skyProps = "fr/tathan/sky_aesthetics/client/settings/SkyProperties";

        LabelNode lRet = new LabelNode();
        InsnList il = m.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/client/utils/SkyHelper",
            "oalgo$selectSky", "(Lnet/minecraft/world/level/Level;Z)L" + skyProps + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Inline lambda$cancelWeatherPrepare$0 (avoids synthetic lambda invocation in merged Mixin)
        String skyCfg = "fr/tathan/sky_aesthetics/config/SkyConfig";
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, skyProps, "weather", "()Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/tathan/SkyAesthetics", "CONFIG", "L" + skyCfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, skyCfg, "modDisablingWeather", "[Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/client/utils/SkyHelper",
            "isAModCancelRendering", "([Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/tathan/SkyAesthetics", "CONFIG", "L" + skyCfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, skyCfg, "disableCustomWeather", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, wrs, "rainColumns", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, wrs, "snowColumns", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CI_OWNER, "cancel", "()V", false));

        il.add(lRet);
        il.add(fullFrame(cn.name, vec3, wrs, CI_OWNER));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    static boolean patchSkyClientLevelMixin(ClassNode cn) {
        MethodNode m = findMethod(cn, "cancelRainParticles",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (m == null) throw new IllegalStateException("Missing ClientLevelMixin.cancelRainParticles");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$selectSky")) return false;
        }

        m.localVariables = null;
        m.tryCatchBlocks.clear();
        m.instructions.clear();
        String skyProps = "fr/tathan/sky_aesthetics/client/settings/SkyProperties";
        String skyCfg = "fr/tathan/sky_aesthetics/config/SkyConfig";

        LabelNode lRet = new LabelNode();
        InsnList il = m.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level",
            "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/client/utils/SkyHelper",
            "oalgo$selectSky", "(Lnet/minecraft/world/level/Level;Z)L" + skyProps + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // Inline lambda$cancelRainParticles$0
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, skyProps, "weather", "()Ljava/lang/Boolean;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/tathan/SkyAesthetics", "CONFIG", "L" + skyCfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, skyCfg, "modDisablingWeather", "[Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "fr/tathan/sky_aesthetics/client/utils/SkyHelper",
            "isAModCancelRendering", "([Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "fr/tathan/SkyAesthetics", "CONFIG", "L" + skyCfg + ";"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, skyCfg, "disableCustomWeather", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CI_OWNER, "cancel", "()V", false));

        il.add(lRet);
        il.add(fullFrame(cn.name, CI_OWNER));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }
}
"""


def resolve_targets(paths: list[str]) -> list[Path]:
    resolved: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in ALL_JARS:
                cand = p / name
                if cand.is_file():
                    rc = cand.resolve()
                    if rc not in seen:
                        seen.add(rc)
                        resolved.append(rc)
        elif p.is_file():
            rc = p.resolve()
            if rc not in seen:
                seen.add(rc)
                resolved.append(rc)
        else:
            raise FileNotFoundError(f"Target not found: {raw}")
    if not resolved:
        raise FileNotFoundError("No matching JAR-20 targets found")
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description="S50 JAR-20 (Render, Shaders & Leaves) ASM bytecode patcher.")
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff already patched")
    mode_group.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("targets", nargs="+", help="One or more JAR files or a mods directory")
    args = parser.parse_args()

    try:
        targets = resolve_targets(args.targets)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    asm_cp = find_asm_classpath()
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="s50_jar20_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar20.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        comp = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            print(comp.stdout + comp.stderr, file=sys.stderr)
            return 2

        cmd = [str(java), "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS50Jar20", mode] + [str(t) for t in targets]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout:
            print(res.stdout, end="")
        if res.stderr:
            print(res.stderr, end="", file=sys.stderr)
        if res.returncode != 0:
            return res.returncode

    if args.apply:
        for t in targets:
            verify_zip_integrity(t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
