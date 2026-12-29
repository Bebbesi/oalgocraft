#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x log-purification patcher (Wave 2 OPT-12).

Eliminates remaining actionable client, server, Potato Mode, and stderr WARNs
identified across multi-host live & Phase-2 logs without weakening real error
reporting or breaking MC 26.4 / Java 25 invariants.

Targets (10 JARs, all changes strictly composable atop Wave-1 and Wave-2 JARs):
  1. TR7ZW-Suite-26.4.jar
     - Adds JPMS-safe `dev/tr7zw/skinlayers/mixin/OalgoSkinLayersMixinPlugin`
       (`IMixinConfigPlugin`) and wires `"plugin"` in `skinlayers3d.mixins.json`.
       Gates `EMFModelPartMixin` behind `LoadingModList.get().getModFileById("entity_model_features") != null`,
       eliminating Potato Mode's `Error loading class: traben/.../EMFModelPart`
       `ClassNotFoundException` WARN when `ETF-EMF-Suite` is disabled.
  2. JEI-Suite-26.4.jar
     - `mezz/jei/modshade/org/apache/lucene/internal/vectorization/VectorizationProvider.lookup(boolean)`:
       demotes expected JUL `LOG.warning` fallback notices (missing `jdk.incubator.vector`
       / unsupported Java 25) to `LOG.fine`, eliminating the `stderr_stream.log` WARN
       on every client boot.
  3. AE2-Suite-26.4.jar
     - `guideme/internal/shaded/lucene/internal/vectorization/VectorizationProvider.lookup(boolean)`:
       symmetric JUL `LOG.warning` -> `LOG.fine` demotion for shaded GuideME Lucene.
  4. ArsNouveau-Suite-26.4.jar
     - `org/apache/lucene/ars_nouveau/internal/vectorization/VectorizationProvider.lookup(boolean)`:
       symmetric JUL `LOG.warning` -> `LOG.fine` demotion for shaded Ars Nouveau Lucene.
  5. AlmostReliable-Suite-26.4.jar
     - `com/almostreliable/unified/config/Config.save`:
       demotes first-boot `LOGGER.warn("Config '{}.json' not found. Creating default config.", ...)`
       to `LOGGER.info(...)` (keeps `backupConfig` corruption WARN untouched).
  6. Quark-Suite-26.4.jar
     - `com/terraformersmc/biolith/impl/data/BiomePlacementLoader.apply` and
       `com/terraformersmc/biolith/impl/data/SurfaceGenerationLoader.apply`:
       demotes expected `/reload` notices (`"Ignoring request to reload ... while server is running."`)
       from `LOGGER.warn` to `LOGGER.info`.
  7. KubeJS-Suite-26.4.jar
     - `dev/latvian/mods/kubejs/core/mixin/WorldOpenFlowsMixin.printServerLogWarning`:
       demotes the 2 informational singleplayer world-creation log-location notices from
       `ConsoleJS.warn` to `ConsoleJS.info`.
     - `dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.parseOriginalRecipe`:
       routes `ConsoleJS.SERVER.warn("Failed to parse recipe %s! Falling back to vanilla", ...)`
       through helper `oalgo$logRecipeParseFallback` that demotes ONLY intentional
       `minecraft:barrier`-disabled `EmptyRecipeComponentException` stubs to `ConsoleJS.debug`
       (preserving `KubeJS` recipe-validation semantics, keeping all 77+ advancement-referenced
       recipes bound in MC 26.4 `MappedRegistry[minecraft:recipe]`, and keeping every real
       recipe parse failure at `WARN`).
  8. ClientQoL-Suite-26.4.jar
     - `net/raphimc/immediatelyfast/ImmediatelyFast.earlyInit`:
       demotes `"Iris detected. Force disabling sign text buffering optimization."`
       from `LOGGER.warn` to `LOGGER.info`.
  9. Sodium-Suite-26.4.jar (nested JiJ `META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar`, `ZIP_STORED`)
     - `net/caffeinemc/mods/sodium/mixin/SodiumMixinPlugin.shouldApplyMixin`:
       demotes expected mod-override notice (`"Force-disabling mixin '{}' as rule '{}' (added by {}) disables it and children"`)
       from `logger.warn` to `logger.info` (keeps foreign/unmatched mixin `logger.error` intact).
 10. journeymap-neoforge-26.4-6.0.12.jar
     - `journeymap/common/network/dispatch/NetworkDispatcher.sendHandshakePacket(ServerPlayer, String)`:
       guards login handshake dispatch with `oalgo$canSendHandshake(player)` checking
       `player != null && player.connection != null && player.connection.hasChannel(HandshakePacket.TYPE)`,
       eliminating `[NetworkRegistry/WARN]: No registration for payload journeymap:version; refusing to decode.`
       when a Potato Mode client joins a multiplayer server without JourneyMap.

Safety invariants:
  - OW2 ASM 9.x `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Explicit `Opcodes.F_FULL` `FrameNode`s on all inserted branch targets.
  - `CheckClassAdapter` + `BasicVerifier` + duplicate `(name, desc)` check + `max_major <= 69`.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips `.SF/.RSA/.DSA/.EC`.
  - Idempotent `--check` (read-only) and `--apply` (atomic replace).

Usage:
  python port/tools/patch_w2_opt12_warns_26_4.py --check <jar_or_mods_dir>...
  python port/tools/patch_w2_opt12_warns_26_4.py --apply <jar_or_mods_dir>...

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

TR7ZW_JAR = "TR7ZW-Suite-26.4.jar"
JEI_JAR = "JEI-Suite-26.4.jar"
AE2_JAR = "AE2-Suite-26.4.jar"
ARS_JAR = "ArsNouveau-Suite-26.4.jar"
ALMOSTRELIABLE_JAR = "AlmostReliable-Suite-26.4.jar"
QUARK_JAR = "Quark-Suite-26.4.jar"
KUBEJS_JAR = "KubeJS-Suite-26.4.jar"
CLIENTQOL_JAR = "ClientQoL-Suite-26.4.jar"
SODIUM_JAR = "Sodium-Suite-26.4.jar"
JOURNEYMAP_JAR = "journeymap-neoforge-26.4-6.0.12.jar"

ALL_JARS = (
    TR7ZW_JAR,
    JEI_JAR,
    AE2_JAR,
    ARS_JAR,
    ALMOSTRELIABLE_JAR,
    QUARK_JAR,
    KUBEJS_JAR,
    CLIENTQOL_JAR,
    SODIUM_JAR,
    JOURNEYMAP_JAR,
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
import java.util.zip.*;

public class PatchW2Opt12Warns {
    static final String TR7ZW_JAR = "TR7ZW-Suite-26.4.jar";
    static final String JEI_JAR = "JEI-Suite-26.4.jar";
    static final String AE2_JAR = "AE2-Suite-26.4.jar";
    static final String ARS_JAR = "ArsNouveau-Suite-26.4.jar";
    static final String ALMOSTRELIABLE_JAR = "AlmostReliable-Suite-26.4.jar";
    static final String QUARK_JAR = "Quark-Suite-26.4.jar";
    static final String KUBEJS_JAR = "KubeJS-Suite-26.4.jar";
    static final String CLIENTQOL_JAR = "ClientQoL-Suite-26.4.jar";
    static final String SODIUM_JAR = "Sodium-Suite-26.4.jar";
    static final String JOURNEYMAP_JAR = "journeymap-neoforge-26.4-6.0.12.jar";

    static final String SODIUM_INNER = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar";
    static final String SKINLAYERS_JSON = "skinlayers3d.mixins.json";
    static final String SKINLAYERS_PLUGIN_DOT = "dev.tr7zw.skinlayers.mixin.OalgoSkinLayersMixinPlugin";
    static final String SKINLAYERS_PLUGIN_INT = "dev/tr7zw/skinlayers/mixin/OalgoSkinLayersMixinPlugin";
    static final String SKINLAYERS_PLUGIN_ENTRY = SKINLAYERS_PLUGIN_INT + ".class";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchW2Opt12Warns --check|--apply <jar>...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            boolean pending = processJar(jarPath, apply);
            if (pending) anyPending = true;
        }
        System.exit((!apply && anyPending) ? 1 : 0);
    }

    static boolean isSigEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    static boolean processJar(Path jarPath, boolean apply) throws Exception {
        String jarName = jarPath.getFileName().toString();
        List<ZipEntry> origEntries = new ArrayList<>();
        LinkedHashMap<String, byte[]> dataMap = new LinkedHashMap<>();
        boolean hasSigs = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name)) {
                    hasSigs = true;
                    continue;
                }
                origEntries.add(ze);
                try (InputStream is = zf.getInputStream(ze)) {
                    dataMap.put(name, is.readAllBytes());
                }
            }
        }

        LinkedHashMap<String, byte[]> replacements = new LinkedHashMap<>();
        LinkedHashMap<String, byte[]> additions = new LinkedHashMap<>();

        switch (jarName) {
            case TR7ZW_JAR -> {
                byte[] jsonBytes = dataMap.get(SKINLAYERS_JSON);
                if (jsonBytes == null) throw new IllegalStateException("Missing " + SKINLAYERS_JSON);
                byte[] newJson = patchSkinLayersMixinJson(jsonBytes);
                if (newJson != null) replacements.put(SKINLAYERS_JSON, newJson);

                byte[] expectedPlugin = buildSkinLayersMixinPluginClass();
                byte[] existingPlugin = dataMap.get(SKINLAYERS_PLUGIN_ENTRY);
                if (existingPlugin == null) {
                    additions.put(SKINLAYERS_PLUGIN_ENTRY, expectedPlugin);
                } else if (!Arrays.equals(existingPlugin, expectedPlugin)) {
                    replacements.put(SKINLAYERS_PLUGIN_ENTRY, expectedPlugin);
                }
            }
            case JEI_JAR -> patchEntry(dataMap, replacements,
                "mezz/jei/modshade/org/apache/lucene/internal/vectorization/VectorizationProvider.class",
                cn -> patchLuceneVectorizationProvider(cn, "mezz/jei/modshade/org/apache/lucene/internal/vectorization/VectorizationProvider"));
            case AE2_JAR -> patchEntry(dataMap, replacements,
                "guideme/internal/shaded/lucene/internal/vectorization/VectorizationProvider.class",
                cn -> patchLuceneVectorizationProvider(cn, "guideme/internal/shaded/lucene/internal/vectorization/VectorizationProvider"));
            case ARS_JAR -> patchEntry(dataMap, replacements,
                "org/apache/lucene/ars_nouveau/internal/vectorization/VectorizationProvider.class",
                cn -> patchLuceneVectorizationProvider(cn, "org/apache/lucene/ars_nouveau/internal/vectorization/VectorizationProvider"));
            case ALMOSTRELIABLE_JAR -> patchEntry(dataMap, replacements,
                "com/almostreliable/unified/config/Config.class",
                PatchW2Opt12Warns::patchAlmostUnifiedConfigSave);
            case QUARK_JAR -> {
                patchEntry(dataMap, replacements,
                    "com/terraformersmc/biolith/impl/data/BiomePlacementLoader.class",
                    cn -> patchBiolithReloadWarn(cn, "Ignoring request to reload biome placement data while server is running."));
                patchEntry(dataMap, replacements,
                    "com/terraformersmc/biolith/impl/data/SurfaceGenerationLoader.class",
                    cn -> patchBiolithReloadWarn(cn, "Ignoring request to reload surface generation data while server is running."));
            }
            case KUBEJS_JAR -> {
                patchEntry(dataMap, replacements,
                    "dev/latvian/mods/kubejs/core/mixin/WorldOpenFlowsMixin.class",
                    PatchW2Opt12Warns::patchKubeJsWorldOpenFlows);
                patchEntry(dataMap, replacements,
                    "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.class",
                    PatchW2Opt12Warns::patchKubeJsBarrierRecipeFallbackWarn);
            }
            case CLIENTQOL_JAR -> patchEntry(dataMap, replacements,
                "net/raphimc/immediatelyfast/ImmediatelyFast.class",
                PatchW2Opt12Warns::patchImmediatelyFastIrisWarn);
            case SODIUM_JAR -> {
                byte[] innerBytes = dataMap.get(SODIUM_INNER);
                if (innerBytes == null) throw new IllegalStateException("Missing nested jar: " + SODIUM_INNER);
                byte[] newInner = processSodiumInnerJar(innerBytes);
                if (newInner != null) replacements.put(SODIUM_INNER, newInner);
            }
            case JOURNEYMAP_JAR -> patchEntry(dataMap, replacements,
                "journeymap/common/network/dispatch/NetworkDispatcher.class",
                PatchW2Opt12Warns::patchJourneyMapHandshakeGuard);
            default -> throw new IllegalArgumentException("Unsupported JAR: " + jarName);
        }

        boolean changed = !replacements.isEmpty() || !additions.isEmpty() || hasSigs;
        if (!changed) {
            System.out.println("OK [already-patched] " + jarName);
            return false;
        }
        if (!apply) {
            System.out.println("PENDING " + jarName + " (replace=" + replacements.size()
                + ", add=" + additions.size() + ", sigs=" + hasSigs + ")");
            return true;
        }

        writeJarAtomic(jarPath, origEntries, dataMap, replacements, additions);
        System.out.println("PATCHED " + jarName + " (replace=" + replacements.size()
            + ", add=" + additions.size() + ", sigs=" + hasSigs + ")");
        return true;
    }

    @FunctionalInterface
    interface ClassTransform {
        boolean transform(ClassNode cn);
    }

    static void patchEntry(LinkedHashMap<String, byte[]> dataMap, LinkedHashMap<String, byte[]> replacements,
                           String entry, ClassTransform fn) {
        byte[] orig = dataMap.get(entry);
        if (orig == null) throw new IllegalStateException("Missing class entry: " + entry);
        ClassNode cn = readClass(orig);
        if (!fn.transform(cn)) return;
        byte[] out = writeAndVerify(orig, cn);
        replacements.put(entry, out);
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    static byte[] writeAndVerify(byte[] orig, ClassNode cn) {
        if ((cn.version & 0xFFFF) > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + (cn.version & 0xFFFF));
        }
        checkNoDuplicateMembers(cn);
        ClassWriter cw = new ClassWriter(new ClassReader(orig), ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, cn.name);
        return out;
    }

    static byte[] writeNewAndVerify(ClassNode cn) {
        if ((cn.version & 0xFFFF) > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + (cn.version & 0xFFFF));
        }
        checkNoDuplicateMembers(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, cn.name);
        return out;
    }

    static void checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fields.add(k)) throw new IllegalStateException("Duplicate field " + k + " in " + cn.name);
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!methods.add(k)) throw new IllegalStateException("Duplicate method " + k + " in " + cn.name);
        }
    }

    static void verifyBytes(byte[] bytes, String label) {
        ClassReader cr = new ClassReader(bytes);
        if ((cr.readUnsignedShort(6)) > Opcodes.V25) {
            throw new IllegalStateException("Output class major > 69 for " + label);
        }
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : checked.methods) {
            try {
                analyzer.analyze(checked.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + checked.name + "." + m.name + m.desc, e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    // -------------------------------------------------------------------------
    // 1. TR7ZW-Suite: skinlayers3d.mixins.json + OalgoSkinLayersMixinPlugin
    // -------------------------------------------------------------------------
    static byte[] patchSkinLayersMixinJson(byte[] orig) {
        String text = new String(orig, StandardCharsets.UTF_8);
        if (text.contains("\"plugin\"") && text.contains(SKINLAYERS_PLUGIN_DOT)) {
            return null;
        }
        if (text.contains("\"plugin\"")) {
            throw new IllegalStateException("Unexpected existing plugin in " + SKINLAYERS_JSON);
        }
        String anchor = "\"package\": \"dev.tr7zw.skinlayers.mixin\",";
        int idx = text.indexOf(anchor);
        if (idx < 0) {
            throw new IllegalStateException("Missing package anchor in " + SKINLAYERS_JSON);
        }
        String nl = text.contains("\r\n") ? "\r\n" : "\n";
        String insertion = anchor + nl + "  \"plugin\": \"" + SKINLAYERS_PLUGIN_DOT + "\",";
        String updated = text.substring(0, idx) + insertion + text.substring(idx + anchor.length());
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] buildSkinLayersMixinPluginClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = SKINLAYERS_PLUGIN_INT;
        cn.superName = "java/lang/Object";
        cn.interfaces = List.of("org/spongepowered/asm/mixin/extensibility/IMixinConfigPlugin");

        // public OalgoSkinLayersMixinPlugin()
        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public void onLoad(String mixinPackage) {}
        MethodNode onLoad = new MethodNode(Opcodes.ACC_PUBLIC, "onLoad", "(Ljava/lang/String;)V", null, null);
        onLoad.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(onLoad);

        // public String getRefMapperConfig() { return null; }
        MethodNode refMap = new MethodNode(Opcodes.ACC_PUBLIC, "getRefMapperConfig", "()Ljava/lang/String;", null, null);
        refMap.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        refMap.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(refMap);

        // public boolean shouldApplyMixin(String targetClassName, String mixinClassName)
        //   if ("dev.tr7zw.skinlayers.mixin.EMFModelPartMixin".equals(mixinClassName)) {
        //       return oalgo$isEmfPresent();
        //   }
        //   return true;
        MethodNode shouldApply = new MethodNode(Opcodes.ACC_PUBLIC, "shouldApplyMixin",
            "(Ljava/lang/String;Ljava/lang/String;)Z", null, null);
        LabelNode lTrue = new LabelNode();
        InsnList sa = shouldApply.instructions;
        sa.add(new LdcInsnNode("dev.tr7zw.skinlayers.mixin.EMFModelPartMixin"));
        sa.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sa.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        sa.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        sa.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKINLAYERS_PLUGIN_INT, "oalgo$isEmfPresent", "()Z", false));
        sa.add(new InsnNode(Opcodes.IRETURN));
        sa.add(lTrue);
        sa.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{SKINLAYERS_PLUGIN_INT, "java/lang/String", "java/lang/String"}, 0, new Object[]{}));
        sa.add(new InsnNode(Opcodes.ICONST_1));
        sa.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(shouldApply);

        // private static boolean oalgo$isEmfPresent()
        //   try {
        //       LoadingModList lml = LoadingModList.get();
        //       if (lml != null) return lml.getModFileById("entity_model_features") != null;
        //   } catch (Throwable ignored) {}
        //   try {
        //       return MixinService.getService().getBytecodeProvider()
        //           .getClassNode("traben.entity_model_features.models.parts.EMFModelPart", false) != null;
        //   } catch (Throwable ignored) {
        //       return false;
        //   }
        MethodNode isEmf = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isEmfPresent", "()Z", null, null);
        LabelNode lTry1Start = new LabelNode();
        LabelNode lTry1End = new LabelNode();
        LabelNode lCatch1 = new LabelNode();
        LabelNode lLmlFalse = new LabelNode();
        LabelNode lTry2Start = new LabelNode();
        LabelNode lTry2End = new LabelNode();
        LabelNode lCatch2 = new LabelNode();
        LabelNode lFallbackFalse = new LabelNode();

        isEmf.tryCatchBlocks.add(new TryCatchBlockNode(lTry1Start, lTry1End, lCatch1, "java/lang/Throwable"));
        isEmf.tryCatchBlocks.add(new TryCatchBlockNode(lTry2Start, lTry2End, lCatch2, "java/lang/Throwable"));

        InsnList em = isEmf.instructions;
        em.add(lTry1Start);
        em.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/loading/LoadingModList",
            "get", "()Lnet/neoforged/fml/loading/LoadingModList;", false));
        em.add(new VarInsnNode(Opcodes.ASTORE, 0));
        em.add(new VarInsnNode(Opcodes.ALOAD, 0));
        em.add(new JumpInsnNode(Opcodes.IFNULL, lTry1End));
        em.add(new VarInsnNode(Opcodes.ALOAD, 0));
        em.add(new LdcInsnNode("entity_model_features"));
        em.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/loading/LoadingModList",
            "getModFileById", "(Ljava/lang/String;)Lnet/neoforged/fml/loading/moddiscovery/ModFileInfo;", false));
        em.add(new JumpInsnNode(Opcodes.IFNULL, lLmlFalse));
        em.add(new InsnNode(Opcodes.ICONST_1));
        em.add(new InsnNode(Opcodes.IRETURN));
        em.add(lLmlFalse);
        em.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/neoforged/fml/loading/LoadingModList"}, 0, new Object[]{}));
        em.add(new InsnNode(Opcodes.ICONST_0));
        em.add(new InsnNode(Opcodes.IRETURN));
        em.add(lTry1End);
        em.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        em.add(new JumpInsnNode(Opcodes.GOTO, lTry2Start));
        em.add(lCatch1);
        em.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        em.add(new InsnNode(Opcodes.POP));

        em.add(lTry2Start);
        em.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        em.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/spongepowered/asm/service/MixinService",
            "getService", "()Lorg/spongepowered/asm/service/IMixinService;", false));
        em.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/spongepowered/asm/service/IMixinService",
            "getBytecodeProvider", "()Lorg/spongepowered/asm/service/IClassBytecodeProvider;", true));
        em.add(new LdcInsnNode("traben.entity_model_features.models.parts.EMFModelPart"));
        em.add(new InsnNode(Opcodes.ICONST_0));
        em.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/spongepowered/asm/service/IClassBytecodeProvider",
            "getClassNode", "(Ljava/lang/String;Z)Lorg/objectweb/asm/tree/ClassNode;", true));
        em.add(new JumpInsnNode(Opcodes.IFNULL, lFallbackFalse));
        em.add(new InsnNode(Opcodes.ICONST_1));
        em.add(new InsnNode(Opcodes.IRETURN));
        em.add(lFallbackFalse);
        em.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        em.add(new InsnNode(Opcodes.ICONST_0));
        em.add(new InsnNode(Opcodes.IRETURN));
        em.add(lTry2End);
        em.add(lCatch2);
        em.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        em.add(new InsnNode(Opcodes.POP));
        em.add(new InsnNode(Opcodes.ICONST_0));
        em.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(isEmf);

        // public void acceptTargets(Set<String>, Set<String>) {}
        MethodNode acceptTargets = new MethodNode(Opcodes.ACC_PUBLIC, "acceptTargets",
            "(Ljava/util/Set;Ljava/util/Set;)V", null, null);
        acceptTargets.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(acceptTargets);

        // public List<String> getMixins() { return null; }
        MethodNode getMixins = new MethodNode(Opcodes.ACC_PUBLIC, "getMixins", "()Ljava/util/List;", null, null);
        getMixins.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        getMixins.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getMixins);

        // public void preApply(String, ClassNode, String, IMixinInfo) {}
        MethodNode preApply = new MethodNode(Opcodes.ACC_PUBLIC, "preApply",
            "(Ljava/lang/String;Lorg/objectweb/asm/tree/ClassNode;Ljava/lang/String;Lorg/spongepowered/asm/mixin/extensibility/IMixinInfo;)V",
            null, null);
        preApply.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(preApply);

        // public void postApply(String, ClassNode, String, IMixinInfo) {}
        MethodNode postApply = new MethodNode(Opcodes.ACC_PUBLIC, "postApply",
            "(Ljava/lang/String;Lorg/objectweb/asm/tree/ClassNode;Ljava/lang/String;Lorg/spongepowered/asm/mixin/extensibility/IMixinInfo;)V",
            null, null);
        postApply.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(postApply);

        return writeNewAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2/3/4. Shaded Lucene VectorizationProvider.lookup (JEI, AE2/GuideME, ArsNouveau)
    // -------------------------------------------------------------------------
    static boolean patchLuceneVectorizationProvider(ClassNode cn, String expectedOwner) {
        String desc = "(Z)L" + expectedOwner + ";";
        MethodNode m = findMethod(cn, "lookup", desc);
        if (m == null) {
            throw new IllegalStateException("Missing lookup" + desc + " in " + cn.name);
        }
        int patched = 0;
        int alreadyFine = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "java/util/logging/Logger".equals(mi.owner)
                    && "(Ljava/lang/String;)V".equals(mi.desc)) {
                if ("warning".equals(mi.name) && isLuceneExpectedVectorNotice(mi)) {
                    mi.name = "fine";
                    patched++;
                } else if ("fine".equals(mi.name) && isLuceneExpectedVectorNotice(mi)) {
                    alreadyFine++;
                }
            }
        }
        if (patched == 0 && alreadyFine >= 2) return false;
        if (patched < 2) {
            throw new IllegalStateException("Expected >= 2 Lucene VectorizationProvider warnings in "
                + cn.name + ", patched=" + patched + " alreadyFine=" + alreadyFine);
        }
        return true;
    }

    static boolean isLuceneExpectedVectorNotice(MethodInsnNode mi) {
        AbstractInsnNode prev = mi.getPrevious();
        while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode || prev instanceof FrameNode)) {
            prev = prev.getPrevious();
        }
        if (prev instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
            return s.contains("Java vector incubator module is not readable");
        }
        if (prev instanceof InvokeDynamicInsnNode indy
                && "makeConcatWithConstants".equals(indy.name)
                && indy.bsmArgs != null && indy.bsmArgs.length > 0
                && indy.bsmArgs[0] instanceof String recipe) {
            return recipe.contains("unsupported Java") || recipe.contains("Vector API");
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 5. AlmostReliable-Suite: Config.save ("Config '{}.json' not found...")
    // -------------------------------------------------------------------------
    static boolean patchAlmostUnifiedConfigSave(ClassNode cn) {
        MethodNode m = findMethod(cn, "save",
            "(Ljava/nio/file/Path;Lcom/almostreliable/unified/config/Config;Lcom/almostreliable/unified/config/Config$Serializer;)V");
        if (m == null) {
            throw new IllegalStateException("Missing Config.save in " + cn.name);
        }
        boolean foundWarn = false;
        boolean foundInfo = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "Config '{}.json' not found. Creating default config.".equals(ldc.cst)) {
                AbstractInsnNode cur = ldc.getNext();
                for (int k = 0; k < 6 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && "org/apache/logging/log4j/Logger".equals(mi.owner)
                            && "(Ljava/lang/String;Ljava/lang/Object;)V".equals(mi.desc)) {
                        if ("warn".equals(mi.name)) {
                            mi.name = "info";
                            foundWarn = true;
                        } else if ("info".equals(mi.name)) {
                            foundInfo = true;
                        }
                        break;
                    }
                }
            }
        }
        if (!foundWarn && foundInfo) return false;
        if (!foundWarn) throw new IllegalStateException("Missing Config.save default-config warn call");
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. Quark-Suite: Biolith BiomePlacementLoader / SurfaceGenerationLoader
    // -------------------------------------------------------------------------
    static boolean patchBiolithReloadWarn(ClassNode cn, String targetMsg) {
        MethodNode m = findMethod(cn, "apply",
            "(Ljava/util/List;Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)V");
        if (m == null) {
            throw new IllegalStateException("Missing apply() in " + cn.name);
        }
        boolean foundWarn = false;
        boolean foundInfo = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && targetMsg.equals(ldc.cst)) {
                AbstractInsnNode cur = ldc.getNext();
                for (int k = 0; k < 4 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && "org/slf4j/Logger".equals(mi.owner)
                            && "(Ljava/lang/String;)V".equals(mi.desc)) {
                        if ("warn".equals(mi.name)) {
                            mi.name = "info";
                            foundWarn = true;
                        } else if ("info".equals(mi.name)) {
                            foundInfo = true;
                        }
                        break;
                    }
                }
            }
        }
        if (!foundWarn && foundInfo) return false;
        if (!foundWarn) throw new IllegalStateException("Missing Biolith reload warn in " + cn.name);
        return true;
    }

    // -------------------------------------------------------------------------
    // 7A. KubeJS-Suite: WorldOpenFlowsMixin.printServerLogWarning -> ConsoleJS.info
    // -------------------------------------------------------------------------
    static boolean patchKubeJsWorldOpenFlows(ClassNode cn) {
        MethodNode m = findMethod(cn, "printServerLogWarning",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (m == null) {
            throw new IllegalStateException("Missing printServerLogWarning in " + cn.name);
        }
        int patched = 0;
        int alreadyInfo = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "dev/latvian/mods/kubejs/script/ConsoleJS".equals(mi.owner)
                    && "(Ljava/lang/Object;)Ldev/latvian/mods/kubejs/script/ConsoleLine;".equals(mi.desc)) {
                if ("warn".equals(mi.name)) {
                    mi.name = "info";
                    patched++;
                } else if ("info".equals(mi.name)) {
                    alreadyInfo++;
                }
            }
        }
        if (patched == 0 && alreadyInfo == 2) return false;
        if (patched != 2) {
            throw new IllegalStateException("Expected 2 ConsoleJS.warn calls in WorldOpenFlowsMixin, got " + patched);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 7B. KubeJS-Suite: RecipesKubeEvent.parseOriginalRecipe
    //     Demote ONLY intentional minecraft:barrier-disabled EmptyRecipeComponentException
    //     fallback logs from ConsoleJS.warn -> ConsoleJS.debug.
    // -------------------------------------------------------------------------
    static boolean patchKubeJsBarrierRecipeFallbackWarn(ClassNode cn) {
        final String HELPER_NAME = "oalgo$logRecipeParseFallback";
        final String HELPER_DESC =
            "(Ldev/latvian/mods/kubejs/script/ConsoleJS;Ljava/lang/String;Ljava/lang/Throwable;Ljava/util/regex/Pattern;)"
            + "Ldev/latvian/mods/kubejs/script/ConsoleLine;";
        final String IS_BARRIER_NAME = "oalgo$isBarrierEmptyIngredientError";
        final String IS_BARRIER_DESC = "(Ljava/lang/Throwable;)Z";

        MethodNode m = findMethod(cn, "parseOriginalRecipe",
            "(Lcom/google/gson/JsonObject;Lnet/minecraft/resources/Identifier;)V");
        if (m == null) {
            throw new IllegalStateException("Missing parseOriginalRecipe in " + cn.name);
        }

        if (hasMethod(cn, HELPER_NAME, HELPER_DESC) && hasMethod(cn, IS_BARRIER_NAME, IS_BARRIER_DESC)) {
            return false;
        }

        MethodInsnNode targetWarn = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc
                    && "Failed to parse recipe %s! Falling back to vanilla".equals(ldc.cst)) {
                AbstractInsnNode cur = ldc.getNext();
                for (int k = 0; k < 20 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && "dev/latvian/mods/kubejs/script/ConsoleJS".equals(mi.owner)
                            && "warn".equals(mi.name)
                            && "(Ljava/lang/String;Ljava/lang/Throwable;Ljava/util/regex/Pattern;)Ldev/latvian/mods/kubejs/script/ConsoleLine;".equals(mi.desc)) {
                        targetWarn = mi;
                        break;
                    }
                }
            }
        }
        if (targetWarn == null) {
            throw new IllegalStateException("Missing ConsoleJS.warn in RecipesKubeEvent.parseOriginalRecipe");
        }

        m.instructions.set(targetWarn,
            new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false));

        // private static ConsoleLine oalgo$logRecipeParseFallback(ConsoleJS console, String msg, Throwable ex, Pattern skip)
        //   if (oalgo$isBarrierEmptyIngredientError(ex)) {
        //       return console.debug(msg);
        //   }
        //   return console.warn(msg, ex, skip);
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lWarn = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, IS_BARRIER_NAME, IS_BARRIER_DESC, false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, lWarn));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/latvian/mods/kubejs/script/ConsoleJS",
            "debug", "(Ljava/lang/Object;)Ldev/latvian/mods/kubejs/script/ConsoleLine;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(lWarn);
        hl.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{
                "dev/latvian/mods/kubejs/script/ConsoleJS",
                "java/lang/String",
                "java/lang/Throwable",
                "java/util/regex/Pattern"
            }, 0, new Object[]{}));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/latvian/mods/kubejs/script/ConsoleJS",
            "warn", "(Ljava/lang/String;Ljava/lang/Throwable;Ljava/util/regex/Pattern;)Ldev/latvian/mods/kubejs/script/ConsoleLine;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // private static boolean oalgo$isBarrierEmptyIngredientError(Throwable ex)
        //   Walk causal chain up to depth 8; if cause is EmptyRecipeComponentException whose
        //   `value` is a net.minecraft.world.item.crafting.Ingredient containing ONLY Items.BARRIER
        //   (non-custom, non-empty HolderSet, every holder item == Items.BARRIER), return true.
        //   Wrap in try/catch(Throwable) -> return false so verification/runtime can never fail.
        MethodNode check = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            IS_BARRIER_NAME, IS_BARRIER_DESC, null, null);
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNextCause = new LabelNode();
        LabelNode lHolderLoop = new LabelNode();
        LabelNode lReturnFalse = new LabelNode();

        check.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
        InsnList cl = check.instructions;
        // locals: 0=Throwable cur, 1=int depth, 2=Object val / Ingredient ing, 3=HolderSet hs, 4=Iterator it, 5=Holder h
        cl.add(lTryStart);
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new VarInsnNode(Opcodes.ISTORE, 1));

        cl.add(lLoop);
        cl.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"java/lang/Throwable", Opcodes.INTEGER}, 0, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));
        cl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cl.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        cl.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReturnFalse));

        // if (cur instanceof EmptyRecipeComponentException)
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "dev/latvian/mods/kubejs/error/EmptyRecipeComponentException"));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lNextCause));

        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/latvian/mods/kubejs/error/InvalidRecipeComponentValueException"));
        cl.add(new FieldInsnNode(Opcodes.GETFIELD, "dev/latvian/mods/kubejs/error/InvalidRecipeComponentValueException",
            "value", "Ljava/lang/Object;"));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/crafting/Ingredient"));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));

        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/Ingredient"));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (ing.isEmpty() || ing.isCustom()) return false;
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient",
            "isEmpty", "()Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFNE, lReturnFalse));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient",
            "isCustom", "()Z", false));
        cl.add(new JumpInsnNode(Opcodes.IFNE, lReturnFalse));

        // HolderSet hs = ing.getValues(); if (hs == null || hs.size() == 0) return false;
        cl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient",
            "getValues", "()Lnet/minecraft/core/HolderSet;", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 3));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "size", "()I", true));
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));

        // Iterator it = hs.iterator(); while (it.hasNext()) { ... } return true;
        cl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet",
            "iterator", "()Ljava/util/Iterator;", true));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 4));

        cl.add(lHolderLoop);
        cl.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{
                "java/lang/Throwable",
                Opcodes.INTEGER,
                "net/minecraft/world/item/crafting/Ingredient",
                "net/minecraft/core/HolderSet",
                "java/util/Iterator"
            }, 0, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        LabelNode lAllBarrier = new LabelNode();
        cl.add(new JumpInsnNode(Opcodes.IFEQ, lAllBarrier));

        cl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        cl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        cl.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item",
            "asItem", "()Lnet/minecraft/world/item/Item;", false));
        cl.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items",
            "BARRIER", "Lnet/minecraft/world/item/Item;"));
        cl.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lReturnFalse));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lHolderLoop));

        cl.add(lAllBarrier);
        cl.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{
                "java/lang/Throwable",
                Opcodes.INTEGER,
                "net/minecraft/world/item/crafting/Ingredient",
                "net/minecraft/core/HolderSet",
                "java/util/Iterator"
            }, 0, new Object[]{}));
        cl.add(new InsnNode(Opcodes.ICONST_1));
        cl.add(new InsnNode(Opcodes.IRETURN));

        cl.add(lNextCause);
        cl.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"java/lang/Throwable", Opcodes.INTEGER}, 0, new Object[]{}));
        cl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable",
            "getCause", "()Ljava/lang/Throwable;", false));
        cl.add(new VarInsnNode(Opcodes.ASTORE, 0));
        cl.add(new IincInsnNode(1, 1));
        cl.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        cl.add(lReturnFalse);
        cl.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"java/lang/Throwable", Opcodes.INTEGER}, 0, new Object[]{}));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new InsnNode(Opcodes.IRETURN));

        cl.add(lTryEnd);
        cl.add(lCatch);
        cl.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        cl.add(new InsnNode(Opcodes.POP));
        cl.add(new InsnNode(Opcodes.ICONST_0));
        cl.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(check);
        return true;
    }

    // -------------------------------------------------------------------------
    // 8. ClientQoL-Suite: ImmediatelyFast.earlyInit (Iris sign-text notice -> INFO)
    // -------------------------------------------------------------------------
    static boolean patchImmediatelyFastIrisWarn(ClassNode cn) {
        MethodNode m = findMethod(cn, "earlyInit", "()V");
        if (m == null) {
            throw new IllegalStateException("Missing earlyInit() in " + cn.name);
        }
        boolean foundWarn = false;
        boolean foundInfo = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc
                    && "Iris detected. Force disabling sign text buffering optimization.".equals(ldc.cst)) {
                AbstractInsnNode cur = ldc.getNext();
                for (int k = 0; k < 4 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && "org/slf4j/Logger".equals(mi.owner)
                            && "(Ljava/lang/String;)V".equals(mi.desc)) {
                        if ("warn".equals(mi.name)) {
                            mi.name = "info";
                            foundWarn = true;
                        } else if ("info".equals(mi.name)) {
                            foundInfo = true;
                        }
                        break;
                    }
                }
            }
        }
        if (!foundWarn && foundInfo) return false;
        if (!foundWarn) throw new IllegalStateException("Missing ImmediatelyFast Iris warn in earlyInit");
        return true;
    }

    // -------------------------------------------------------------------------
    // 9. Sodium-Suite (nested JiJ): SodiumMixinPlugin.shouldApplyMixin -> logger.info
    // -------------------------------------------------------------------------
    static byte[] processSodiumInnerJar(byte[] innerOrig) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        LinkedHashMap<String, byte[]> map = new LinkedHashMap<>();
        boolean hasSigs = false;

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(innerOrig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (isSigEntry(name)) {
                    hasSigs = true;
                    continue;
                }
                entries.add(ze);
                map.put(name, zis.readAllBytes());
            }
        }

        String target = "net/caffeinemc/mods/sodium/mixin/SodiumMixinPlugin.class";
        byte[] orig = map.get(target);
        if (orig == null) throw new IllegalStateException("Missing " + target + " in nested Sodium JiJ");
        ClassNode cn = readClass(orig);
        boolean patched = patchSodiumMixinPluginForceDisableWarn(cn);
        if (!patched && !hasSigs) return null;

        LinkedHashMap<String, byte[]> repl = new LinkedHashMap<>();
        if (patched) {
            repl.put(target, writeAndVerify(orig, cn));
        }
        ByteArrayOutputStream baos = new ByteArrayOutputStream(innerOrig.length + 1024);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            Set<String> seen = new HashSet<>();
            for (ZipEntry origZe : entries) {
                String name = origZe.getName();
                if (!seen.add(name)) continue;
                byte[] bytes = repl.getOrDefault(name, map.get(name));
                writeEntry(zos, origZe, bytes);
            }
        }
        return baos.toByteArray();
    }

    static boolean patchSodiumMixinPluginForceDisableWarn(ClassNode cn) {
        MethodNode m = findMethod(cn, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z");
        if (m == null) throw new IllegalStateException("Missing SodiumMixinPlugin.shouldApplyMixin");
        String targetMsg = "Force-disabling mixin '{}' as rule '{}' (added by {}) disables it and children";
        boolean foundWarn = false;
        boolean foundInfo = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && targetMsg.equals(ldc.cst)) {
                AbstractInsnNode cur = ldc.getNext();
                for (int k = 0; k < 20 && cur != null; k++, cur = cur.getNext()) {
                    if (cur instanceof MethodInsnNode mi
                            && "org/apache/logging/log4j/Logger".equals(mi.owner)
                            && "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc)) {
                        if ("warn".equals(mi.name)) {
                            mi.name = "info";
                            foundWarn = true;
                        } else if ("info".equals(mi.name)) {
                            foundInfo = true;
                        }
                        break;
                    }
                }
            }
        }
        if (!foundWarn && foundInfo) return false;
        if (!foundWarn) throw new IllegalStateException("Missing Force-disabling warn in SodiumMixinPlugin");
        return true;
    }

    // -------------------------------------------------------------------------
    // 10. JourneyMap: NetworkDispatcher.sendHandshakePacket hasChannel guard
    // -------------------------------------------------------------------------
    static boolean patchJourneyMapHandshakeGuard(ClassNode cn) {
        final String HELPER_NAME = "oalgo$canSendHandshake";
        final String HELPER_DESC = "(Lnet/minecraft/server/level/ServerPlayer;)Z";
        MethodNode m = findMethod(cn, "sendHandshakePacket",
            "(Lnet/minecraft/server/level/ServerPlayer;Ljava/lang/String;)V");
        if (m == null) {
            throw new IllegalStateException("Missing NetworkDispatcher.sendHandshakePacket");
        }
        if (hasMethod(cn, HELPER_NAME, HELPER_DESC)) {
            return false;
        }

        // Insert at HEAD of sendHandshakePacket(ServerPlayer player, String version):
        //   if (!oalgo$canSendHandshake(player)) return;
        LabelNode lProceed = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lProceed);
        prefix.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{
                cn.name,
                "net/minecraft/server/level/ServerPlayer",
                "java/lang/String"
            }, 0, new Object[]{}));
        m.instructions.insert(prefix);

        // private static boolean oalgo$canSendHandshake(ServerPlayer player) {
        //     if (player == null || player.connection == null) return false;
        //     return player.connection.hasChannel(HandshakePacket.TYPE);
        // }
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            HELPER_NAME, HELPER_DESC, null, null);
        LabelNode lFalse = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/server/level/ServerPlayer",
            "connection", "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, "journeymap/common/network/packets/HandshakePacket",
            "TYPE", "Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "net/neoforged/neoforge/common/extensions/ICommonPacketListener",
            "hasChannel",
            "(Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;)Z",
            true));
        hl.add(new InsnNode(Opcodes.IRETURN));
        hl.add(lFalse);
        hl.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/minecraft/server/level/ServerPlayer"}, 0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.ICONST_0));
        hl.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);
        return true;
    }

    // -------------------------------------------------------------------------
    // ZIP I/O helpers (ZIP_STORED preserved for META-INF/jarjar/*.jar & dirs)
    // -------------------------------------------------------------------------
    static void writeEntry(ZipOutputStream zos, ZipEntry orig, byte[] data) throws IOException {
        String name = orig.getName();
        ZipEntry out = new ZipEntry(name);
        if (orig.getTime() != -1L) out.setTime(orig.getTime());
        boolean forceStore = orig.isDirectory()
            || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"))
            || orig.getMethod() == ZipEntry.STORED;
        if (forceStore) {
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
        if (!orig.isDirectory() && data.length > 0) {
            zos.write(data);
        }
        zos.closeEntry();
    }

    static void writeNewEntry(ZipOutputStream zos, String name, byte[] data) throws IOException {
        ZipEntry out = new ZipEntry(name);
        out.setTime(1735689600000L); // deterministic UTC timestamp 2025-01-01T00:00:00Z
        out.setMethod(ZipEntry.DEFLATED);
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    static void writeJarAtomic(Path jarPath, List<ZipEntry> origEntries,
                               LinkedHashMap<String, byte[]> dataMap,
                               LinkedHashMap<String, byte[]> replacements,
                               LinkedHashMap<String, byte[]> additions) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".opt12tmp");
        try {
            try (ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Set<String> seen = new HashSet<>();
                for (ZipEntry orig : origEntries) {
                    String name = orig.getName();
                    if (!seen.add(name)) continue;
                    byte[] bytes = replacements.getOrDefault(name, dataMap.get(name));
                    writeEntry(zos, orig, bytes);
                }
                for (Map.Entry<String, byte[]> add : additions.entrySet()) {
                    if (seen.add(add.getKey())) {
                        writeNewEntry(zos, add.getKey(), add.getValue());
                    }
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
    }
}
"""


def resolve_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw).resolve()
        if p.is_dir():
            for name in ALL_JARS:
                cand = p / name
                if cand.is_file() and cand not in seen:
                    found.append(cand)
                    seen.add(cand)
        elif p.is_file():
            if p.name not in ALL_JARS:
                raise SystemExit(f"Unsupported jar for OPT-12 patcher: {p.name}")
            if p not in seen:
                found.append(p)
                seen.add(p)
        else:
            raise SystemExit(f"Path not found: {p}")
    if not found:
        raise SystemExit("No target JARs found in arguments.")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave-2 OPT-12 MC 26.4 / Java 25 log-purification ASM patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Read-only check (exit 0 iff already patched).")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently in place.")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    parser.add_argument("targets", nargs="+", help="One or more target JAR files or a mods/ directory.")
    args = parser.parse_args()

    jars = resolve_targets(args.targets)
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_w2_opt12_") as td:
        tdir = Path(td)
        src = tdir / "PatchW2Opt12Warns.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")

        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        mode = "--apply" if args.apply else "--check"
        cmd = [java, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchW2Opt12Warns", mode, *[str(j) for j in jars]]
        run = subprocess.run(cmd)
        if run.returncode == 0 and args.apply:
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
