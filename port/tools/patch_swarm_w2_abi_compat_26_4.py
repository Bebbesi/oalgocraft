#!/usr/bin/env python3
"""Swarm Wave 2 (MC 26.4 / NeoForge 26.4.0.32-beta) ABI, cross-mod & latent patcher.

Deterministic, idempotent --apply / --check script covering ONLY the 13 Wave 2 jars:
  1. supplementaries-26.1.2-4.0.3-neoforge.jar
     - TomatoLoggedBlock.playerDestroy: update signature & super invokespecial from
       (Level, Player, ...)V to MC 26.4 / FarmersDelight (ServerLevel, ServerPlayer, ...)V.
     - VariableSizePreviewRenderer.renderInnerTooltip: replace removed shulkerboxtooltip
       GuiGraphicsExtensions.renderTooltipImmediate(...) with direct MC 26.4
       GuiGraphicsExtractor.tooltip(...) helper matching shulkerboxtooltip 5.4.4.
  2. SubtleEffects-neoforge-26.4-1.15.3.jar (JiJ mixinconstraints-1.1.0.jar)
     - NeoForgeAbstractionsImpl.isDevEnvironment: replace static FMLLoader.isProduction()
       with FMLLoader.getCurrent().isProduction() (preserves original DEFLATED JiJ entry).
  3. kubejs-neoforge-26.4-8.0.6.jar
     - LivingEntityKJS.{kjs$setMaxHealth,kjs$setDefaultMovementSpeed}: remove redundant
       kjs$self() call and dispatch INVOKEINTERFACE LivingEntityKJS.kjs$setAttributeBaseValue
       instead of INVOKEVIRTUAL LivingEntity.kjs$setAttributeBaseValue.
  4. JustEnoughResources-NeoForge-26.4-1.10.1.local.jar
     - LootTableHelper.getAllMobLootTables: use Optional.orElse(null) + null-skipping
       oalgo$safeAdd instead of unguarded Optional.get() (prevents NoSuchElementException).
  5. aether-26.4-1.5.10-neoforge.jar
     - AetherColorResolvers$1.colorInWorld: guard both BlockAndTintGetter.getBlockState calls
       against UnsupportedOperationException (DH TintWithoutLevelOverrider), returning
       Blocks.AIR.defaultBlockState() so biome tinting falls through cleanly to baseSource.
  6. twilightforest-26.4.0-4.12-universal.jar
     - CountLootCommand.countLoot, CountTemplateCommand.countTemplates,
       DisplayPiecesCommand.debugDisplayPieces, StructureDistanceCommand.structureDistance:
       return 0 when StructureManager.getStructureAt returns null (MC 26.4 @Nullable).
     - FieryBlock.skipRendering: cache ModList.get().isLoaded("ctm") lazily in a volatile int.
  7. Immersive-Vehicles-26.4-24.0.0.jar
     - InterfaceClient.{initModelPreload,tickModelPreload}: route the 2 cosmetic
       "MTS model preload..." progress lines to InterfaceLoader.LOGGER.info instead of logError.
  8. journeymap-neoforge-26.4-6.0.12.jar (JiJ common-networking-neoforge-26.4-1.1.1.jar)
     - NeoForgeNetworkHandler.lambda$buildHandler$0: guard IPayloadContext.player() against
       UnsupportedOperationException on CLIENTBOUND (config phase), returning null (STORED JiJ).
       (MobIconCache is already guarded by ReflectionHelper.isInstanceOf for GeckoLib 4.)
  9. Darkhax-Suite-26.4.jar
     - bookshelf NeoForgeNetworkHandler.lambda$registerPayloadHandlers$0: guard
       IPayloadContext.player() against UnsupportedOperationException (return early if
       != CLIENTBOUND; else pass player=null, isServer=false). Preserves STORED .class entries.
 10. GlitchCore-neoforge-26.4-26.3.0.0.6.jar
     - GCPayloadFactory$PayloadHandler$1.getPlayer: catch UnsupportedOperationException on
       IPayloadContext.player() and return null so existing fallback returns Optional.empty().
 11. tacz-neoforge-26.4-1.2.0-hotfix2.jar
     - TaczRenderTypes.stencilTest: return null when the active main render target depth
       texture lacks a stencil aspect (GpuFormat.hasStencilAspect()), safely disabling stencil
       across all 5 pipelines while stencil is unavailable and auto-enabling once restored.
 12. ExtremeReactors2-26.4-2.4.28.jar
     - Remove the 2 stale META-INF/services/ files referencing missing optional compat classes
       (IExtremeReactorsJeiService -> ExtremeReactorsJeiService, IMekanismService -> MekanismService)
       so ZeroCore2 DependencyServiceLoader uses its fallback without logging a WARN.
 13. comforts-neoforge-16.0.0+26.4.jar (JiJ spectrelib-neoforge-0.22.0+26.2.jar)
     - Port all 21 MC 26.2 config GUI ABI sites (+ ModConfigSelectionList.extractItem & bridge)
       to MC 26.4: 1-arg extractRenderState/extractWidgetRenderState, 2-arg extractContent,
       AbstractCycleButton$OnValueChange (incl. lambda descriptors & InnerClasses), and
       AbstractCycleButton$Builder.withValues([Object]) + checkcast. Preserves STORED JiJ.

Usage:
  python port/tools/patch_swarm_w2_abi_compat_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_w2_abi_compat_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

SUPP_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar"
SE_JAR = "SubtleEffects-neoforge-26.4-1.15.3.jar"
KJS_JAR = "kubejs-neoforge-26.4-8.0.6.jar"
JER_JAR = "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar"
AETHER_JAR = "aether-26.4-1.5.10-neoforge.jar"
TF_JAR = "twilightforest-26.4.0-4.12-universal.jar"
IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
JM_JAR = "journeymap-neoforge-26.4-6.0.12.jar"
DARKHAX_JAR = "Darkhax-Suite-26.4.jar"
GLITCH_JAR = "GlitchCore-neoforge-26.4-26.3.0.0.6.jar"
TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar"
ER2_JAR = "ExtremeReactors2-26.4-2.4.28.jar"
COMFORTS_JAR = "comforts-neoforge-16.0.0+26.4.jar"

TARGET_JARS = (
    SUPP_JAR,
    SE_JAR,
    KJS_JAR,
    JER_JAR,
    AETHER_JAR,
    TF_JAR,
    IV_JAR,
    JM_JAR,
    DARKHAX_JAR,
    GLITCH_JAR,
    TACZ_JAR,
    ER2_JAR,
    COMFORTS_JAR,
)
TARGET_SET = set(TARGET_JARS)

REQUIRED_STORED_JIJ = {
    JM_JAR: ("META-INF/jarjar/common-networking-neoforge-26.4-1.1.1.jar",),
    COMFORTS_JAR: ("META-INF/jarjar/spectrelib-neoforge-0.22.0+26.2.jar",),
}
REQUIRED_DEFLATED_JIJ = {
    SE_JAR: ("META-INF/jarjar/mixinconstraints-1.1.0.jar",),
}
SUITE_STORED_CLASSES = {DARKHAX_JAR}  # Accepts ZIP_DEFLATED (L6) or ZIP_STORED per JAR_MERGE_BENCHMARK.md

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
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InnerClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LocalVariableNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmW2AbiCompatPatcher {
    private static final String SUPP_JAR = "supplementaries-26.1.2-4.0.3-neoforge.jar";
    private static final String SE_JAR = "SubtleEffects-neoforge-26.4-1.15.3.jar";
    private static final String KJS_JAR = "kubejs-neoforge-26.4-8.0.6.jar";
    private static final String JER_JAR = "JustEnoughResources-NeoForge-26.4-1.10.1.local.jar";
    private static final String AETHER_JAR = "aether-26.4-1.5.10-neoforge.jar";
    private static final String TF_JAR = "twilightforest-26.4.0-4.12-universal.jar";
    private static final String IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar";
    private static final String JM_JAR = "journeymap-neoforge-26.4-6.0.12.jar";
    private static final String DARKHAX_JAR = "Darkhax-Suite-26.4.jar";
    private static final String GLITCH_JAR = "GlitchCore-neoforge-26.4-26.3.0.0.6.jar";
    private static final String TACZ_JAR = "tacz-neoforge-26.4-1.2.0-hotfix2.jar";
    private static final String ER2_JAR = "ExtremeReactors2-26.4-2.4.28.jar";
    private static final String COMFORTS_JAR = "comforts-neoforge-16.0.0+26.4.jar";

    private static final String UOE = "java/lang/UnsupportedOperationException";
    private static final String PAYLOAD_CTX = "net/neoforged/neoforge/network/handling/IPayloadContext";
    private static final String PLAYER = "net/minecraft/world/entity/player/Player";
    private static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String PACKET_FLOW = "net/minecraft/network/protocol/PacketFlow";
    private static final String GGE = "net/minecraft/client/gui/GuiGraphicsExtractor";

    private static final String ER2_SVC_JEI =
        "META-INF/services/it.zerono.mods.extremereactors.gamecontent.compat.jei.IExtremeReactorsJeiService";
    private static final String ER2_SVC_MEK =
        "META-INF/services/it.zerono.mods.extremereactors.gamecontent.mekanism.IMekanismService";
    private static final String ER2_MISSING_JEI =
        "it.zerono.mods.extremereactors.gamecontent.compat.jei.ExtremeReactorsJeiService";
    private static final String ER2_MISSING_MEK =
        "it.zerono.mods.extremereactors.gamecontent.mekanism.MekanismService";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmW2AbiCompatPatcher <apply|check> <jar>...");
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
            switch (jarName) {
                case SUPP_JAR -> problems += processSupplementaries(jarPath, apply);
                case SE_JAR -> problems += processSubtleEffects(jarPath, apply);
                case KJS_JAR -> problems += processSingleClass(jarPath,
                    "dev/latvian/mods/kubejs/core/LivingEntityKJS.class",
                    SwarmW2AbiCompatPatcher::patchLivingEntityKjs, apply);
                case JER_JAR -> problems += processSingleClass(jarPath,
                    "jeresources/util/LootTableHelper.class",
                    SwarmW2AbiCompatPatcher::patchJerLootTableHelper, apply);
                case AETHER_JAR -> problems += processSingleClass(jarPath,
                    "com/aetherteam/aether/client/AetherColorResolvers$1.class",
                    SwarmW2AbiCompatPatcher::patchAetherColorResolver, apply);
                case TF_JAR -> problems += processTwilightForest(jarPath, apply);
                case IV_JAR -> problems += processSingleClass(jarPath,
                    "mcinterface261/InterfaceClient.class",
                    SwarmW2AbiCompatPatcher::patchIvInterfaceClient, apply);
                case JM_JAR -> problems += processJourneymap(jarPath, apply);
                case DARKHAX_JAR -> problems += processSingleClass(jarPath,
                    "net/darkhax/bookshelf/neoforge/impl/network/NeoForgeNetworkHandler.class",
                    SwarmW2AbiCompatPatcher::patchBookshelfNetworkHandler, apply);
                case GLITCH_JAR -> problems += processSingleClass(jarPath,
                    "glitchcore/neoforge/network/GCPayloadFactory$PayloadHandler$1.class",
                    SwarmW2AbiCompatPatcher::patchGlitchCorePayloadHandler, apply);
                case TACZ_JAR -> problems += processSingleClass(jarPath,
                    "com/tacz/guns/client/renderer/TaczRenderTypes.class",
                    SwarmW2AbiCompatPatcher::patchTaczRenderTypes, apply);
                case ER2_JAR -> problems += processExtremeReactors(jarPath, apply);
                case COMFORTS_JAR -> problems += processComforts(jarPath, apply);
                default -> { }
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    // ---- Generic jar processing ----

    private static int processSingleClass(
            Path jarPath, String entry, Function<byte[], byte[]> patcher, boolean apply) throws IOException {
        Map<String, Function<byte[], byte[]>> map = new LinkedHashMap<>();
        map.put(entry, patcher);
        return processOuterClasses(jarPath, map, apply);
    }

    private static int processOuterClasses(
            Path jarPath, Map<String, Function<byte[], byte[]>> classPatchers, boolean apply) throws IOException {
        String jarName = jarPath.getFileName().toString();
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSignatures = scanHasSignatures(zf);
            for (Map.Entry<String, Function<byte[], byte[]>> e : classPatchers.entrySet()) {
                String entry = e.getKey();
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) {
                    System.err.println("MISSING_CLASS: " + jarName + " :: " + entry);
                    problems++;
                    continue;
                }
                byte[] orig = readEntry(zf, ze);
                try {
                    byte[] updated = e.getValue().apply(orig);
                    if (updated != null) {
                        if (apply) {
                            verifyClassStructure(updated, jarName + " :: " + entry);
                            replacements.put(entry, updated);
                        } else {
                            System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entry);
                            problems++;
                        }
                    } else if (!apply) {
                        verifyClassStructure(orig, jarName + " :: " + entry);
                    }
                } catch (RuntimeException ex) {
                    System.err.println("PATCH_ERROR: " + jarName + " :: " + entry + " -> " + ex.getMessage());
                    problems++;
                }
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }
        rewriteOuterJar(jarPath, replacements, Set.of(), hasSignatures);
        System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        return problems;
    }

    private static int processNestedJar(
            Path jarPath,
            String nestedEntry,
            Map<String, Function<byte[], byte[]>> classPatchers,
            boolean apply) throws IOException {
        String jarName = jarPath.getFileName().toString();
        Map<String, byte[]> outerReplacements = new LinkedHashMap<>();
        List<String> modifiedInner = new ArrayList<>();
        boolean outerHasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            outerHasSignatures = scanHasSignatures(zf);
            ZipEntry nze = zf.getEntry(nestedEntry);
            if (nze == null) {
                System.err.println("MISSING_JIJ: " + jarName + " :: " + nestedEntry);
                return 1;
            }
            byte[] nestedBytes = readEntry(zf, nze);

            // Inspect entries inside nested jar
            Map<String, byte[]> innerReplacements = new LinkedHashMap<>();
            Set<String> seenTargets = new LinkedHashSet<>();
            boolean innerHasSignatures = false;

            try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(nestedBytes), StandardCharsets.UTF_8)) {
                ZipEntry ie;
                while ((ie = zis.getNextEntry()) != null) {
                    String iname = ie.getName();
                    if (isSignatureEntry(iname)) {
                        innerHasSignatures = true;
                        continue;
                    }
                    Function<byte[], byte[]> fn = classPatchers.get(iname);
                    if (fn != null) {
                        seenTargets.add(iname);
                        byte[] orig = readAll(zis);
                        try {
                            byte[] updated = fn.apply(orig);
                            if (updated != null) {
                                if (apply) {
                                    verifyClassStructure(updated, jarName + "!" + nestedEntry + " :: " + iname);
                                    innerReplacements.put(iname, updated);
                                    modifiedInner.add(iname);
                                } else {
                                    System.err.println("UNPATCHED_JIJ_CLASS: " + jarName + "!" + nestedEntry + " :: " + iname);
                                    problems++;
                                }
                            } else if (!apply) {
                                verifyClassStructure(orig, jarName + "!" + nestedEntry + " :: " + iname);
                            }
                        } catch (RuntimeException ex) {
                            System.err.println("PATCH_ERROR: " + jarName + "!" + nestedEntry + " :: " + iname + " -> " + ex.getMessage());
                            problems++;
                        }
                    }
                }
            }
            for (String expected : classPatchers.keySet()) {
                if (!seenTargets.contains(expected)) {
                    System.err.println("MISSING_JIJ_CLASS: " + jarName + "!" + nestedEntry + " :: " + expected);
                    problems++;
                }
            }

            if (apply && (!innerReplacements.isEmpty() || innerHasSignatures)) {
                ByteArrayOutputStream baos = new ByteArrayOutputStream(nestedBytes.length + 4096);
                try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(nestedBytes), StandardCharsets.UTF_8);
                     ZipOutputStream zos = new ZipOutputStream(baos, StandardCharsets.UTF_8)) {
                    ZipEntry ie;
                    while ((ie = zis.getNextEntry()) != null) {
                        String iname = ie.getName();
                        if (isSignatureEntry(iname)) {
                            continue;
                        }
                        byte[] data = innerReplacements.get(iname);
                        if (data == null) {
                            data = readAll(zis);
                        }
                        if (innerHasSignatures && "META-INF/MANIFEST.MF".equals(iname)) {
                            data = stripManifestDigests(data);
                        }
                        writeEntry(zos, ie, data, ie.getMethod() == ZipEntry.STORED);
                    }
                }
                outerReplacements.put(nestedEntry, baos.toByteArray());
            }
        }

        if (!apply || (outerReplacements.isEmpty() && !outerHasSignatures)) {
            return problems;
        }
        rewriteOuterJar(jarPath, outerReplacements, Set.of(), outerHasSignatures);
        System.out.println("ASM-patched " + jarName + "!" + nestedEntry + " (" + modifiedInner.size() + " class(es))");
        return problems;
    }

    // ---- Per-jar dispatchers ----

    private static int processSupplementaries(Path jarPath, boolean apply) throws IOException {
        Map<String, Function<byte[], byte[]>> map = new LinkedHashMap<>();
        map.put("net/mehvahdjukaar/supplementaries/integration/TomatoLoggedBlock.class",
            SwarmW2AbiCompatPatcher::patchTomatoLoggedBlock);
        map.put("net/mehvahdjukaar/supplementaries/integration/shulkerboxtooltip/VariableSizePreviewRenderer.class",
            SwarmW2AbiCompatPatcher::patchVariableSizePreviewRenderer);
        return processOuterClasses(jarPath, map, apply);
    }

    private static int processSubtleEffects(Path jarPath, boolean apply) throws IOException {
        Map<String, Function<byte[], byte[]>> map = new LinkedHashMap<>();
        map.put("com/moulberry/mixinconstraints/NeoForgeAbstractionsImpl.class",
            SwarmW2AbiCompatPatcher::patchMixinConstraints);
        return processNestedJar(jarPath, "META-INF/jarjar/mixinconstraints-1.1.0.jar", map, apply);
    }

    private static int processTwilightForest(Path jarPath, boolean apply) throws IOException {
        Map<String, Function<byte[], byte[]>> map = new LinkedHashMap<>();
        map.put("twilightforest/command/CountLootCommand.class",
            b -> patchTfStructureNullCheck(b,
                "twilightforest/command/CountLootCommand",
                "countLoot",
                "(Lcom/mojang/brigadier/context/CommandContext;Z)I",
                7,
                new Object[] {
                    "twilightforest/command/CountLootCommand",
                    "com/mojang/brigadier/context/CommandContext",
                    Opcodes.INTEGER,
                    "net/minecraft/core/Holder$Reference",
                    "net/minecraft/commands/CommandSourceStack",
                    "net/minecraft/server/level/ServerLevel",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/levelgen/structure/StructureStart"
                }));
        map.put("twilightforest/command/CountTemplateCommand.class",
            b -> patchTfStructureNullCheck(b,
                "twilightforest/command/CountTemplateCommand",
                "countTemplates",
                "(Lcom/mojang/brigadier/context/CommandContext;)I",
                6,
                new Object[] {
                    "twilightforest/command/CountTemplateCommand",
                    "com/mojang/brigadier/context/CommandContext",
                    "net/minecraft/core/Holder$Reference",
                    "net/minecraft/commands/CommandSourceStack",
                    "net/minecraft/server/level/ServerLevel",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/levelgen/structure/StructureStart"
                }));
        map.put("twilightforest/command/DisplayPiecesCommand.class",
            b -> patchTfStructureNullCheck(b,
                "twilightforest/command/DisplayPiecesCommand",
                "debugDisplayPieces",
                "(Lcom/mojang/brigadier/context/CommandContext;)I",
                6,
                new Object[] {
                    "twilightforest/command/DisplayPiecesCommand",
                    "com/mojang/brigadier/context/CommandContext",
                    "net/minecraft/core/Holder$Reference",
                    "net/minecraft/commands/CommandSourceStack",
                    "net/minecraft/server/level/ServerLevel",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/levelgen/structure/StructureStart"
                }));
        map.put("twilightforest/command/StructureDistanceCommand.class",
            b -> patchTfStructureNullCheck(b,
                "twilightforest/command/StructureDistanceCommand",
                "structureDistance",
                "(Lcom/mojang/brigadier/context/CommandContext;)I",
                7,
                new Object[] {
                    "twilightforest/command/StructureDistanceCommand",
                    "com/mojang/brigadier/context/CommandContext",
                    "net/minecraft/core/Holder$Reference",
                    "net/minecraft/commands/CommandSourceStack",
                    "net/minecraft/server/level/ServerLevel",
                    "net/minecraft/core/BlockPos",
                    Opcodes.INTEGER,
                    "net/minecraft/world/level/levelgen/structure/StructureStart"
                }));
        map.put("twilightforest/block/FieryBlock.class",
            SwarmW2AbiCompatPatcher::patchFieryBlock);
        return processOuterClasses(jarPath, map, apply);
    }

    private static int processJourneymap(Path jarPath, boolean apply) throws IOException {
        Map<String, Function<byte[], byte[]>> map = new LinkedHashMap<>();
        map.put("commonnetwork/networking/NeoForgeNetworkHandler.class",
            SwarmW2AbiCompatPatcher::patchCommonNetworkingHandler);
        return processNestedJar(jarPath, "META-INF/jarjar/common-networking-neoforge-26.4-1.1.1.jar", map, apply);
    }

    private static int processExtremeReactors(Path jarPath, boolean apply) throws IOException {
        String jarName = jarPath.getFileName().toString();
        Set<String> toRemove = new LinkedHashSet<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            hasSignatures = scanHasSignatures(zf);
            String[][] targets = new String[][] {
                {ER2_SVC_JEI, ER2_MISSING_JEI},
                {ER2_SVC_MEK, ER2_MISSING_MEK},
            };
            for (String[] t : targets) {
                ZipEntry ze = zf.getEntry(t[0]);
                if (ze == null) {
                    continue;
                }
                String classEntry = t[1].replace('.', '/') + ".class";
                if (zf.getEntry(classEntry) != null) {
                    continue;
                }
                String body = new String(readEntry(zf, ze), StandardCharsets.UTF_8);
                List<String> lines = new ArrayList<>();
                for (String ln : body.replace("\r\n", "\n").split("\n")) {
                    String s = ln.trim();
                    if (!s.isEmpty() && !s.startsWith("#")) {
                        lines.add(s);
                    }
                }
                if (lines.size() == 1 && t[1].equals(lines.get(0))) {
                    if (apply) {
                        toRemove.add(t[0]);
                    } else {
                        System.err.println("STALE_SPI: " + jarName + " :: " + t[0] + " -> " + t[1]);
                        problems++;
                    }
                } else {
                    System.err.println("UNEXPECTED_SPI_CONTENT: " + jarName + " :: " + t[0] + " -> " + lines);
                    problems++;
                }
            }
        }

        if (!apply || (toRemove.isEmpty() && !hasSignatures)) {
            return problems;
        }
        rewriteOuterJar(jarPath, Map.of(), toRemove, hasSignatures);
        System.out.println("Removed stale SPI from " + jarName + " (" + String.join(", ", toRemove) + ")");
        return problems;
    }

    private static int processComforts(Path jarPath, boolean apply) throws IOException {
        String base = "com/illusivesoulworks/spectrelib/config/client/screen/";
        Map<String, Function<byte[], byte[]>> map = new LinkedHashMap<>();
        map.put(base + "EditConfigScreen.class", SwarmW2AbiCompatPatcher::patchSpectreScreen);
        map.put(base + "ListConfigScreen.class", SwarmW2AbiCompatPatcher::patchSpectreScreen);
        map.put(base + "ModConfigSelectScreen.class", SwarmW2AbiCompatPatcher::patchSpectreScreen);
        map.put(base + "EditConfigScreen$ConfigList.class", SwarmW2AbiCompatPatcher::patchSpectreConfigList);
        map.put(base + "ModConfigSelectScreen$ModConfigSelectionList.class",
            SwarmW2AbiCompatPatcher::patchSpectreModConfigSelectionList);

        String[] entries = new String[] {
            "EditConfigScreen$BooleanConfigEntry",
            "EditConfigScreen$DoubleConfigEntry",
            "EditConfigScreen$EnumConfigEntry",
            "EditConfigScreen$IntegerConfigEntry",
            "EditConfigScreen$ListConfigEntry",
            "EditConfigScreen$LongConfigEntry",
            "EditConfigScreen$SectionEntry",
            "EditConfigScreen$StringConfigEntry",
            "ListConfigScreen$Entry",
            "ModConfigSelectScreen$ModConfigSelectionList$Entry",
        };
        for (String shortName : entries) {
            final String full = base + shortName;
            final boolean isBool = "EditConfigScreen$BooleanConfigEntry".equals(shortName);
            final boolean isEnum = "EditConfigScreen$EnumConfigEntry".equals(shortName);
            map.put(full + ".class", b -> patchSpectreEntry(b, full, isBool, isEnum));
        }
        return processNestedJar(jarPath, "META-INF/jarjar/spectrelib-neoforge-0.22.0+26.2.jar", map, apply);
    }

    // ---- 1a. supplementaries TomatoLoggedBlock ----

    private static byte[] patchTomatoLoggedBlock(byte[] bytes) {
        String oldDesc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/player/Player;"
            + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/minecraft/world/item/ItemStack;)V";
        String newDesc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/server/level/ServerPlayer;"
            + "Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/world/level/block/entity/BlockEntity;Lnet/minecraft/world/item/ItemStack;)V";
        String tomato = "vectorwing/farmersdelight/common/block/TomatoBlock";

        ClassNode cn = readClass(bytes, 0);
        MethodNode oldMn = findMethod(cn, "playerDestroy", oldDesc);
        MethodNode newMn = findMethod(cn, "playerDestroy", newDesc);
        if (oldMn == null) {
            if (newMn != null) {
                for (AbstractInsnNode n : realInsns(newMn.instructions)) {
                    if (isMethod(n, Opcodes.INVOKESPECIAL, tomato, "playerDestroy", newDesc)) {
                        return null;
                    }
                }
            }
            throw new IllegalStateException("Unexpected TomatoLoggedBlock.playerDestroy layout");
        }
        int swapped = 0;
        for (AbstractInsnNode n : realInsns(oldMn.instructions)) {
            if (isMethod(n, Opcodes.INVOKESPECIAL, tomato, "playerDestroy", oldDesc)) {
                ((MethodInsnNode) n).desc = newDesc;
                swapped++;
            }
        }
        if (swapped != 1) {
            throw new IllegalStateException("Expected 1 TomatoBlock.playerDestroy invokespecial, found " + swapped);
        }
        oldMn.desc = newDesc;
        oldMn.signature = null;
        if (oldMn.localVariables != null) {
            for (LocalVariableNode lv : oldMn.localVariables) {
                if (lv.index == 1 && "Lnet/minecraft/world/level/Level;".equals(lv.desc)) {
                    lv.desc = "Lnet/minecraft/server/level/ServerLevel;";
                } else if (lv.index == 2 && "Lnet/minecraft/world/entity/player/Player;".equals(lv.desc)) {
                    lv.desc = "Lnet/minecraft/server/level/ServerPlayer;";
                }
            }
        }
        return writeClass(cn);
    }

    // ---- 1b. supplementaries VariableSizePreviewRenderer ----

    private static byte[] patchVariableSizePreviewRenderer(byte[] bytes) {
        String owner = "net/mehvahdjukaar/supplementaries/integration/shulkerboxtooltip/VariableSizePreviewRenderer";
        String mDesc = "(IIL" + GGE + ";Lnet/minecraft/client/gui/Font;II)V";
        String helperName = "oalgo$renderInnerTooltipImmediate";
        String helperDesc = "(L" + GGE + ";Lnet/minecraft/client/gui/Font;Lnet/minecraft/world/item/ItemStack;II)V";
        String oldOwner = "com/misterpemodder/shulkerboxtooltip/impl/hook/GuiGraphicsExtensions";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "renderInnerTooltip", mDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing VariableSizePreviewRenderer.renderInnerTooltip");
        }
        boolean changed = false;
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean alreadyPatched = false;
        int callIdx = -1;
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                alreadyPatched = true;
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && oldOwner.equals(mi.owner)
                    && "renderTooltipImmediate".equals(mi.name)) {
                callIdx = i;
            }
        }
        if (!alreadyPatched) {
            if (callIdx < 2) {
                throw new IllegalStateException("Missing GuiGraphicsExtensions.renderTooltipImmediate call");
            }
            // Expect pattern right before callIdx:
            // aload 3, aload 3, aload 4, aload 7, iload 5, iload 6, invokedynamic, invokestatic
            AbstractInsnNode indy = ops.get(callIdx - 1);
            if (!(indy instanceof InvokeDynamicInsnNode)) {
                throw new IllegalStateException("Expected invokedynamic before renderTooltipImmediate");
            }
            int firstAload3 = callIdx - 7;
            if (firstAload3 < 0
                    || !(ops.get(firstAload3) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 3)
                    || !(ops.get(firstAload3 + 1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 3)) {
                throw new IllegalStateException("Unexpected stack setup before renderTooltipImmediate");
            }
            // Remove duplicate leading aload 3, remove invokedynamic, swap invokestatic to helper
            mn.instructions.remove(ops.get(firstAload3));
            mn.instructions.remove(indy);
            MethodInsnNode call = (MethodInsnNode) ops.get(callIdx);
            call.owner = owner;
            call.name = helperName;
            call.desc = helperDesc;
            call.itf = false;
            changed = true;
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            cn.methods.add(buildRenderInnerTooltipHelper(helperName, helperDesc));
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    private static MethodNode buildRenderInnerTooltipHelper(String name, String desc) {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        // locals: 0=GGE, 1=Font, 2=ItemStack, 3=mouseX(I), 4=mouseY(I),
        //         5=List(lines), 6=ArrayList(comps), 7=int i, 8=Optional(img)
        String font = "net/minecraft/client/gui/Font";
        String stack = "net/minecraft/world/item/ItemStack";
        String mc = "net/minecraft/client/Minecraft";
        String screen = "net/minecraft/client/gui/screens/Screen";
        String comp = "net/minecraft/network/chat/Component";
        String ctc = "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipComponent";
        String tc = "net/minecraft/world/inventory/tooltip/TooltipComponent";
        String fcs = "net/minecraft/util/FormattedCharSequence";
        String dtp = "net/minecraft/client/gui/screens/inventory/tooltip/DefaultTooltipPositioner";
        String ctp = "net/minecraft/client/gui/screens/inventory/tooltip/ClientTooltipPositioner";
        String dc = "net/minecraft/core/component/DataComponents";
        String dct = "net/minecraft/core/component/DataComponentType";
        String id = "net/minecraft/resources/Identifier";

        InsnList il = mn.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, screen, "getTooltipFromItem",
            "(L" + mc + ";L" + stack + ";)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        LabelNode loopHead = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {
            GGE, font, stack, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", "java/util/ArrayList", Opcodes.INTEGER
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, comp));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, comp, "getVisualOrderText", "()L" + fcs + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ctc, "create", "(L" + fcs + ";)L" + ctc + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new org.objectweb.asm.tree.IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[] {
            GGE, font, stack, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", "java/util/ArrayList"
        }, 0, new Object[0]));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stack, "getTooltipImage", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        LabelNode afterImg = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, afterImg));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        LabelNode notEmpty = new LabelNode();
        LabelNode haveIdx = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, haveIdx));
        il.add(notEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {
            GGE, font, stack, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", "java/util/ArrayList", "java/util/Optional"
        }, 1, new Object[] {"java/util/ArrayList"}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(haveIdx);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {
            GGE, font, stack, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", "java/util/ArrayList", "java/util/Optional"
        }, 2, new Object[] {"java/util/ArrayList", Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, tc));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ctc, "create", "(L" + tc + ";)L" + ctc + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(ILjava/lang/Object;)V", true));

        il.add(afterImg);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[] {
            GGE, font, stack, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", "java/util/ArrayList", "java/util/Optional"
        }, 0, new Object[0]));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, dtp, "INSTANCE", "L" + ctp + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, dc, "TOOLTIP_STYLE", "L" + dct + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stack, "get", "(L" + dct + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, id));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "tooltip",
            "(L" + font + ";Ljava/util/List;IIL" + ctp + ";L" + id + ";IL" + stack + ";)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // ---- 2. SubtleEffects JiJ mixinconstraints ----

    private static byte[] patchMixinConstraints(byte[] bytes) {
        String fml = "net/neoforged/fml/loading/FMLLoader";
        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "isDevEnvironment", "()Z");
        if (mn == null) {
            throw new IllegalStateException("Missing NeoForgeAbstractionsImpl.isDevEnvironment");
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, fml, "isProduction", "()Z")
                    && i > 0
                    && isMethod(ops.get(i - 1), Opcodes.INVOKESTATIC, fml, "getCurrent", "()L" + fml + ";")) {
                return null;
            }
        }
        int patched = 0;
        for (AbstractInsnNode n : ops) {
            if (isMethod(n, Opcodes.INVOKESTATIC, fml, "isProduction", "()Z")) {
                mn.instructions.insertBefore(n,
                    new MethodInsnNode(Opcodes.INVOKESTATIC, fml, "getCurrent", "()L" + fml + ";", false));
                ((MethodInsnNode) n).setOpcode(Opcodes.INVOKEVIRTUAL);
                patched++;
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 static FMLLoader.isProduction(), found " + patched);
        }
        return writeClass(cn);
    }

    // ---- 3. kubejs LivingEntityKJS ----

    private static byte[] patchLivingEntityKjs(byte[] bytes) {
        String kjs = "dev/latvian/mods/kubejs/core/LivingEntityKJS";
        String living = "net/minecraft/world/entity/LivingEntity";
        String attrDesc = "(Lnet/minecraft/core/Holder;D)V";
        String selfDesc = "()L" + living + ";";

        ClassNode cn = readClass(bytes, 0);
        boolean changed = false;
        String[][] targets = new String[][] {
            {"kjs$setMaxHealth", "(F)V"},
            {"kjs$setDefaultMovementSpeed", "(D)V"},
        };
        for (String[] t : targets) {
            MethodNode mn = findMethod(cn, t[0], t[1]);
            if (mn == null) {
                throw new IllegalStateException("Missing LivingEntityKJS." + t[0] + t[1]);
            }
            List<AbstractInsnNode> ops = realInsns(mn.instructions);
            boolean hasNew = false;
            AbstractInsnNode oldCall = null;
            AbstractInsnNode selfCall = null;
            for (int i = 0; i < ops.size(); i++) {
                AbstractInsnNode n = ops.get(i);
                if (isMethod(n, Opcodes.INVOKEINTERFACE, kjs, "kjs$setAttributeBaseValue", attrDesc)) {
                    hasNew = true;
                } else if (isMethod(n, Opcodes.INVOKEVIRTUAL, living, "kjs$setAttributeBaseValue", attrDesc)) {
                    oldCall = n;
                } else if (isMethod(n, Opcodes.INVOKEINTERFACE, kjs, "kjs$self", selfDesc)
                        && i > 0
                        && ops.get(i - 1) instanceof VarInsnNode vi
                        && vi.getOpcode() == Opcodes.ALOAD
                        && vi.var == 0) {
                    selfCall = n;
                }
            }
            if (hasNew && oldCall == null && selfCall == null) {
                continue;
            }
            if (oldCall == null && !hasNew) {
                throw new IllegalStateException("Missing kjs$setAttributeBaseValue call in " + t[0]);
            }
            if (selfCall != null) {
                mn.instructions.remove(selfCall);
                changed = true;
            }
            if (oldCall != null) {
                MethodInsnNode mi = (MethodInsnNode) oldCall;
                mi.setOpcode(Opcodes.INVOKEINTERFACE);
                mi.owner = kjs;
                mi.itf = true;
                changed = true;
            }
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 4. JustEnoughResources LootTableHelper ----

    private static byte[] patchJerLootTableHelper(byte[] bytes) {
        String owner = "jeresources/util/LootTableHelper";
        String builder = "jeresources/util/MobTableBuilder";
        String rkey = "net/minecraft/resources/ResourceKey";
        String etype = "net/minecraft/world/entity/EntityType";
        String addDesc = "(L" + rkey + ";L" + etype + ";)V";
        String helperName = "oalgo$safeAdd";
        String helperDesc = "(L" + builder + ";L" + rkey + ";L" + etype + ";)V";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "getAllMobLootTables", "()Ljava/util/Map;");
        if (mn == null) {
            throw new IllegalStateException("Missing LootTableHelper.getAllMobLootTables");
        }
        boolean changed = false;
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean patched = false;
        AbstractInsnNode optGet = null;
        AbstractInsnNode builderAdd = null;
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                patched = true;
            } else if (isMethod(n, Opcodes.INVOKEVIRTUAL, etype, "getDefaultLootTable", "()Ljava/util/Optional;")
                    && i + 1 < ops.size()
                    && isMethod(ops.get(i + 1), Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;")) {
                optGet = ops.get(i + 1);
            } else if (isMethod(n, Opcodes.INVOKEVIRTUAL, builder, "add", addDesc)) {
                builderAdd = n;
            }
        }
        if (!patched) {
            if (optGet == null || builderAdd == null) {
                throw new IllegalStateException("Unexpected getAllMobLootTables bytecode");
            }
            mn.instructions.insertBefore(optGet, new InsnNode(Opcodes.ACONST_NULL));
            MethodInsnNode gm = (MethodInsnNode) optGet;
            gm.name = "orElse";
            gm.desc = "(Ljava/lang/Object;)Ljava/lang/Object;";

            MethodInsnNode am = (MethodInsnNode) builderAdd;
            am.setOpcode(Opcodes.INVOKESTATIC);
            am.owner = owner;
            am.name = helperName;
            am.desc = helperDesc;
            am.itf = false;
            changed = true;
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode end = new LabelNode();
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, end));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, builder, "add", addDesc, false));
            h.instructions.add(end);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {builder, rkey, etype}, 0, new Object[0]));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 5. aether AetherColorResolvers$1 ----

    private static byte[] patchAetherColorResolver(byte[] bytes) {
        String owner = "com/aetherteam/aether/client/AetherColorResolvers$1";
        String getter = "net/minecraft/client/renderer/block/BlockAndTintGetter";
        String pos = "net/minecraft/core/BlockPos";
        String state = "net/minecraft/world/level/block/state/BlockState";
        String blocks = "net/minecraft/world/level/block/Blocks";
        String block = "net/minecraft/world/level/block/Block";
        String mDesc = "(L" + state + ";L" + getter + ";L" + pos + ";)I";
        String getDesc = "(L" + pos + ";)L" + state + ";";
        String helperName = "oalgo$safeGetBlockState";
        String helperDesc = "(L" + getter + ";L" + pos + ";)L" + state + ";";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "colorInWorld", mDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing AetherColorResolvers$1.colorInWorld");
        }
        boolean changed = false;
        int swapped = 0;
        int already = 0;
        for (AbstractInsnNode n : realInsns(mn.instructions)) {
            if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                already++;
            } else if (isMethod(n, Opcodes.INVOKEINTERFACE, getter, "getBlockState", getDesc)) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = owner;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                swapped++;
            }
        }
        if (swapped == 0) {
            if (already != 2) {
                throw new IllegalStateException("Expected 2 getBlockState calls, found swapped=0 already=" + already);
            }
        } else {
            if (swapped != 2) {
                throw new IllegalStateException("Expected 2 getBlockState calls, swapped " + swapped);
            }
            changed = true;
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            LabelNode tStart = new LabelNode();
            LabelNode tEnd = new LabelNode();
            LabelNode tHandler = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tHandler, UOE));
            h.instructions.add(tStart);
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, getter, "getBlockState", getDesc, true));
            h.instructions.add(tEnd);
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            h.instructions.add(tHandler);
            h.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {getter, pos}, 1, new Object[] {UOE}));
            h.instructions.add(new InsnNode(Opcodes.POP));
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, blocks, "AIR", "L" + block + ";"));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, block, "defaultBlockState", "()L" + state + ";", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 6a. twilightforest 4 debug commands ----

    private static byte[] patchTfStructureNullCheck(
            byte[] bytes, String owner, String methodName, String methodDesc, int expectedVar, Object[] locals) {
        String sm = "net/minecraft/world/level/StructureManager";
        String getDesc = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/Structure;)"
            + "Lnet/minecraft/world/level/levelgen/structure/StructureStart;";

        ClassNode cn = readClass(bytes, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing " + owner + "." + methodName + methodDesc);
        }
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        int storeIdx = -1;
        for (int i = 0; i < ops.size() - 1; i++) {
            if (isMethod(ops.get(i), Opcodes.INVOKEVIRTUAL, sm, "getStructureAt", getDesc)
                    && ops.get(i + 1) instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ASTORE
                    && vi.var == expectedVar) {
                storeIdx = i + 1;
                break;
            }
        }
        if (storeIdx < 0) {
            throw new IllegalStateException("Missing getStructureAt + astore " + expectedVar + " in " + owner);
        }
        // Check idempotency: aload expectedVar; ifnonnull ...; iconst_0; ireturn
        if (storeIdx + 4 < ops.size()
                && ops.get(storeIdx + 1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == expectedVar
                && ops.get(storeIdx + 2) instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNONNULL
                && ops.get(storeIdx + 3).getOpcode() == Opcodes.ICONST_0
                && ops.get(storeIdx + 4).getOpcode() == Opcodes.IRETURN) {
            return null;
        }
        LabelNode nonNull = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, expectedVar));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(nonNull);
        ins.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]));
        mn.instructions.insert(ops.get(storeIdx), ins);
        return writeClass(cn);
    }

    // ---- 6b. twilightforest FieryBlock ----

    private static byte[] patchFieryBlock(byte[] bytes) {
        String owner = "twilightforest/block/FieryBlock";
        String mDesc = "(Lnet/minecraft/world/level/block/state/BlockState;"
            + "Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/Direction;)Z";
        String modList = "net/neoforged/fml/ModList";
        String fieldName = "oalgo$ctmLoadedState";
        String helperName = "oalgo$isCtmLoaded";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "skipRendering", mDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing FieryBlock.skipRendering");
        }
        boolean changed = false;
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean patched = false;
        int matchIdx = -1;
        for (int i = 0; i < ops.size(); i++) {
            if (isMethod(ops.get(i), Opcodes.INVOKESTATIC, owner, helperName, "()Z")) {
                patched = true;
            } else if (i + 2 < ops.size()
                    && isMethod(ops.get(i), Opcodes.INVOKESTATIC, modList, "get", "()L" + modList + ";")
                    && ops.get(i + 1) instanceof LdcInsnNode ldc && "ctm".equals(ldc.cst)
                    && isMethod(ops.get(i + 2), Opcodes.INVOKEVIRTUAL, modList, "isLoaded", "(Ljava/lang/String;)Z")) {
                matchIdx = i;
            }
        }
        if (!patched) {
            if (matchIdx < 0) {
                throw new IllegalStateException("Missing ModList.get().isLoaded(\"ctm\") in FieryBlock.skipRendering");
            }
            mn.instructions.remove(ops.get(matchIdx));
            mn.instructions.remove(ops.get(matchIdx + 1));
            MethodInsnNode call = (MethodInsnNode) ops.get(matchIdx + 2);
            call.setOpcode(Opcodes.INVOKESTATIC);
            call.owner = owner;
            call.name = helperName;
            call.desc = "()Z";
            call.itf = false;
            changed = true;
        }
        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (fieldName.equals(fn.name) && "I".equals(fn.desc)) {
                hasField = true;
                break;
            }
        }
        if (!hasField) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                fieldName, "I", null, null));
            changed = true;
        }
        if (findMethod(cn, helperName, "()Z") == null) {
            // 0 = unset, 1 = false, 2 = true
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, "()Z", null, null);
            InsnList il = h.instructions;
            LabelNode needInit = new LabelNode();
            LabelNode retFalse = new LabelNode();
            LabelNode storeVal = new LabelNode();
            LabelNode initFalse = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, fieldName, "I"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFEQ, needInit));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retFalse));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(needInit);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, modList, "get", "()L" + modList + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            LabelNode haveMl = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveMl));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(haveMl);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {Opcodes.INTEGER, modList}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new LdcInsnNode("ctm"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, modList, "isLoaded", "(Ljava/lang/String;)Z", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFEQ, initFalse));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new JumpInsnNode(Opcodes.GOTO, storeVal));
            il.add(initFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {Opcodes.INTEGER, modList, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(storeVal);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {Opcodes.INTEGER, modList, Opcodes.INTEGER}, 1, new Object[] {Opcodes.INTEGER}));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, fieldName, "I"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 7. Immersive-Vehicles InterfaceClient ----

    private static byte[] patchIvInterfaceClient(byte[] bytes) {
        String owner = "mcinterface261/InterfaceClient";
        String iCore = "minecrafttransportsimulator/mcinterface/IInterfaceCore";
        String loader = "mcinterface261/InterfaceLoader";
        String logger = "org/apache/logging/log4j/Logger";
        String helperName = "oalgo$logPreloadInfo";
        String helperDesc = "(L" + iCore + ";Ljava/lang/String;)V";

        ClassNode cn = readClass(bytes, 0);
        boolean changed = false;
        for (String mName : new String[] {"initModelPreload", "tickModelPreload"}) {
            MethodNode mn = findMethod(cn, mName, "()V");
            if (mn == null) {
                throw new IllegalStateException("Missing InterfaceClient." + mName);
            }
            List<AbstractInsnNode> ops = realInsns(mn.instructions);
            int already = 0;
            int swapped = 0;
            for (int i = 0; i < ops.size(); i++) {
                AbstractInsnNode n = ops.get(i);
                if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                    already++;
                } else if (isMethod(n, Opcodes.INVOKEINTERFACE, iCore, "logError", "(Ljava/lang/String;)V")
                        && i > 0
                        && ops.get(i - 1) instanceof InvokeDynamicInsnNode indy
                        && indyContains(indy, "MTS model preload")) {
                    MethodInsnNode mi = (MethodInsnNode) n;
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = owner;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                    swapped++;
                }
            }
            if (swapped == 0) {
                if (already != 1) {
                    throw new IllegalStateException("Expected 1 preload logError in " + mName + ", found already=" + already);
                }
            } else if (swapped == 1) {
                changed = true;
            } else {
                throw new IllegalStateException("Expected 1 preload logError in " + mName + ", swapped " + swapped);
            }
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, helperDesc, null, null);
            h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, loader, "LOGGER", "L" + logger + ";"));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, logger, "info", "(Ljava/lang/String;)V", true));
            h.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    private static boolean indyContains(InvokeDynamicInsnNode indy, String needle) {
        if (indy.bsmArgs == null) {
            return false;
        }
        for (Object arg : indy.bsmArgs) {
            if (arg instanceof String s && s.contains(needle)) {
                return true;
            }
        }
        return false;
    }

    // ---- 8. journeymap JiJ common-networking ----

    private static byte[] patchCommonNetworkingHandler(byte[] bytes) {
        String owner = "commonnetwork/networking/NeoForgeNetworkHandler";
        String mDesc = "(Ljava/util/function/Consumer;Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;"
            + "L" + PAYLOAD_CTX + ";)V";
        String playerDesc = "()L" + PLAYER + ";";
        String helperName = "oalgo$safePlayer";
        String helperDesc = "(L" + PAYLOAD_CTX + ";)L" + PLAYER + ";";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "lambda$buildHandler$0", mDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing common-networking lambda$buildHandler$0");
        }
        boolean changed = false;
        int swapped = 0;
        int already = 0;
        for (AbstractInsnNode n : realInsns(mn.instructions)) {
            if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                already++;
            } else if (isMethod(n, Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", playerDesc)) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = owner;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                swapped++;
            }
        }
        if (swapped == 0) {
            if (already != 1) {
                throw new IllegalStateException("Expected 1 player() call in common-networking, already=" + already);
            }
        } else if (swapped == 1) {
            changed = true;
        } else {
            throw new IllegalStateException("Expected 1 player() call in common-networking, swapped=" + swapped);
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            cn.methods.add(buildSafePlayerHelper(helperName, helperDesc, true));
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 9. Darkhax-Suite bookshelf NeoForgeNetworkHandler ----

    private static byte[] patchBookshelfNetworkHandler(byte[] bytes) {
        String owner = "net/darkhax/bookshelf/neoforge/impl/network/NeoForgeNetworkHandler";
        String iPacket = "net/darkhax/bookshelf/common/api/network/IPacket";
        String payload = "net/minecraft/network/protocol/common/custom/CustomPacketPayload";
        String mDesc = "(L" + iPacket + ";L" + payload + ";L" + PAYLOAD_CTX + ";)V";
        String helperName = "oalgo$handlePayload";
        String level = "net/minecraft/world/level/Level";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "lambda$registerPayloadHandlers$0", mDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing bookshelf lambda$registerPayloadHandlers$0");
        }
        boolean changed = false;
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean delegated = ops.size() == 5
            && ops.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
            && ops.get(1) instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
            && ops.get(2) instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 2
            && isMethod(ops.get(3), Opcodes.INVOKESTATIC, owner, helperName, mDesc)
            && ops.get(4).getOpcode() == Opcodes.RETURN;
        if (!delegated) {
            int playerCalls = 0;
            for (AbstractInsnNode n : ops) {
                if (isMethod(n, Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()L" + PLAYER + ";")) {
                    playerCalls++;
                }
            }
            if (playerCalls != 2) {
                throw new IllegalStateException("Expected 2 player() calls in bookshelf lambda, found " + playerCalls);
            }
            mn.instructions.clear();
            mn.tryCatchBlocks.clear();
            mn.localVariables = null;
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, mDesc, false));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        }
        if (findMethod(cn, helperName, mDesc) == null) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, mDesc, null, null);
            InsnList il = h.instructions;
            LabelNode tStart = new LabelNode();
            LabelNode tEnd = new LabelNode();
            LabelNode tCatch = new LabelNode();
            LabelNode afterTry = new LabelNode();
            LabelNode notSp = new LabelNode();
            LabelNode haveSp = new LabelNode();
            LabelNode isClient = new LabelNode();
            LabelNode haveSide = new LabelNode();
            h.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tCatch, UOE));

            il.add(tStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(tEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, afterTry));

            il.add(tCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {iPacket, payload, PAYLOAD_CTX}, 1, new Object[] {UOE}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "flow", "()L" + PACKET_FLOW + ";", true));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PACKET_FLOW, "CLIENTBOUND", "L" + PACKET_FLOW + ";"));
            LabelNode isCb = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, isCb));
            il.add(new InsnNode(Opcodes.RETURN));
            il.add(isCb);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {iPacket, payload, PAYLOAD_CTX}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(afterTry);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {iPacket, payload, PAYLOAD_CTX, PLAYER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SERVER_PLAYER));
            il.add(new JumpInsnNode(Opcodes.IFEQ, notSp));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
            il.add(new JumpInsnNode(Opcodes.GOTO, haveSp));
            il.add(notSp);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {iPacket, payload, PAYLOAD_CTX, PLAYER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(haveSp);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[] {iPacket, payload, PAYLOAD_CTX, PLAYER}, 1, new Object[] {SERVER_PLAYER}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, isClient));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLAYER, "level", "()L" + level + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, level, "isClientSide", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, isClient));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new JumpInsnNode(Opcodes.GOTO, haveSide));
            il.add(isClient);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] {iPacket, payload, PAYLOAD_CTX, PLAYER, SERVER_PLAYER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(haveSide);
            il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[] {iPacket, payload, PAYLOAD_CTX, PLAYER, SERVER_PLAYER}, 1, new Object[] {Opcodes.INTEGER}));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, iPacket, "handle",
                "(L" + SERVER_PLAYER + ";ZL" + payload + ";)V", true));
            il.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 10. GlitchCore GCPayloadFactory$PayloadHandler$1 ----

    private static byte[] patchGlitchCorePayloadHandler(byte[] bytes) {
        String owner = "glitchcore/neoforge/network/GCPayloadFactory$PayloadHandler$1";
        String playerDesc = "()L" + PLAYER + ";";
        String helperName = "oalgo$safePlayer";
        String helperDesc = "(L" + PAYLOAD_CTX + ";)L" + PLAYER + ";";

        ClassNode cn = readClass(bytes, 0);
        MethodNode mn = findMethod(cn, "getPlayer", "()Ljava/util/Optional;");
        if (mn == null) {
            throw new IllegalStateException("Missing GlitchCore PayloadHandler$1.getPlayer");
        }
        boolean changed = false;
        int swapped = 0;
        int already = 0;
        for (AbstractInsnNode n : realInsns(mn.instructions)) {
            if (isMethod(n, Opcodes.INVOKESTATIC, owner, helperName, helperDesc)) {
                already++;
            } else if (isMethod(n, Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", playerDesc)) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = owner;
                mi.name = helperName;
                mi.desc = helperDesc;
                mi.itf = false;
                swapped++;
            }
        }
        if (swapped == 0) {
            if (already != 1) {
                throw new IllegalStateException("Expected 1 player() call in GlitchCore, already=" + already);
            }
        } else if (swapped == 1) {
            changed = true;
        } else {
            throw new IllegalStateException("Expected 1 player() call in GlitchCore, swapped=" + swapped);
        }
        if (findMethod(cn, helperName, helperDesc) == null) {
            cn.methods.add(buildSafePlayerHelper(helperName, helperDesc, false));
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    private static MethodNode buildSafePlayerHelper(String name, String desc, boolean rethrowNonClientbound) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, desc, null, null);
        InsnList il = h.instructions;
        LabelNode tStart = new LabelNode();
        LabelNode tEnd = new LabelNode();
        LabelNode tCatch = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(tStart, tEnd, tCatch, UOE));
        il.add(tStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "player", "()L" + PLAYER + ";", true));
        il.add(tEnd);
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(tCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {PAYLOAD_CTX}, 1, new Object[] {UOE}));
        if (rethrowNonClientbound) {
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PAYLOAD_CTX, "flow", "()L" + PACKET_FLOW + ";", true));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, PACKET_FLOW, "CLIENTBOUND", "L" + PACKET_FLOW + ";"));
            LabelNode retNull = new LabelNode();
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ATHROW));
            il.add(retNull);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {PAYLOAD_CTX, UOE}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        } else {
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        return h;
    }

    // ---- 11. tacz TaczRenderTypes ----

    private static byte[] patchTaczRenderTypes(byte[] bytes) {
        String owner = "com/tacz/guns/client/renderer/TaczRenderTypes";
        String op = "com/mojang/renderpearl/api/pipeline/StencilTest$Op";
        String cmp = "com/mojang/renderpearl/api/pipeline/CompareOp";
        String st = "com/mojang/renderpearl/api/pipeline/StencilTest";
        String mDesc = "(L" + op + ";L" + op + ";L" + op + ";L" + cmp + ";III)L" + st + ";";
        String helperName = "oalgo$isStencilEnabled";

        ClassNode cn = readClass(bytes, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "stencilTest", mDesc);
        if (mn == null) {
            throw new IllegalStateException("Missing TaczRenderTypes.stencilTest");
        }
        boolean changed = false;
        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean guarded = ops.size() >= 4
            && isMethod(ops.get(0), Opcodes.INVOKESTATIC, owner, helperName, "()Z")
            && ops.get(1) instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE
            && ops.get(2).getOpcode() == Opcodes.ACONST_NULL
            && ops.get(3).getOpcode() == Opcodes.ARETURN;
        if (!guarded) {
            LabelNode cont = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, helperName, "()Z", false));
            pre.add(new JumpInsnNode(Opcodes.IFNE, cont));
            pre.add(new InsnNode(Opcodes.ACONST_NULL));
            pre.add(new InsnNode(Opcodes.ARETURN));
            pre.add(cont);
            pre.add(new FrameNode(Opcodes.F_NEW, 7, new Object[] {
                op, op, op, cmp, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[0]));
            mn.instructions.insert(pre);
            changed = true;
        }
        if (findMethod(cn, helperName, "()Z") == null) {
            String mc = "net/minecraft/client/Minecraft";
            String gr = "net/minecraft/client/renderer/GameRenderer";
            String rt = "com/mojang/blaze3d/pipeline/RenderTarget";
            String tex = "com/mojang/renderpearl/api/textures/GpuTexture";
            String fmt = "com/mojang/renderpearl/api/GpuFormat";

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, helperName, "()Z", null, null);
            InsnList il = h.instructions;
            LabelNode retFalse = new LabelNode();
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mc, "getInstance", "()L" + mc + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, mc, "gameRenderer", "L" + gr + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, gr, "mainRenderTarget", "()L" + rt + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rt, "getDepthTexture", "()L" + tex + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, tex, "getFormat", "()L" + fmt + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, fmt, "hasStencilAspect", "()Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(retFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
            changed = true;
        }
        return changed ? writeClass(cn) : null;
    }

    // ---- 13. comforts JiJ spectrelib ----

    private static final String OLD_ERS = "(L" + GGE + ";IIF)V";
    private static final String NEW_ERS = "(L" + GGE + ";)V";
    private static final String OLD_EC = "(L" + GGE + ";IIZF)V";
    private static final String NEW_EC = "(L" + GGE + ";Z)V";

    private static byte[] patchSpectreScreen(byte[] bytes) {
        ClassNode cn = readClass(bytes, 0);
        MethodNode oldMn = findMethod(cn, "extractRenderState", OLD_ERS);
        MethodNode newMn = findMethod(cn, "extractRenderState", NEW_ERS);
        if (oldMn == null) {
            if (newMn != null) {
                return null;
            }
            throw new IllegalStateException("Missing extractRenderState in " + cn.name);
        }
        List<AbstractInsnNode> ops = realInsns(oldMn.instructions);
        int updated = 0;
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (n instanceof MethodInsnNode mi && "extractRenderState".equals(mi.name) && OLD_ERS.equals(mi.desc)) {
                stripTrailing3Loads(oldMn.instructions, ops, i, 2, 3, 4);
                mi.desc = NEW_ERS;
                updated++;
            }
        }
        if (updated == 0) {
            throw new IllegalStateException("No 4-arg extractRenderState calls in " + cn.name);
        }
        oldMn.desc = NEW_ERS;
        clearParamMetadata(oldMn);
        return writeClass(cn);
    }

    private static byte[] patchSpectreConfigList(byte[] bytes) {
        ClassNode cn = readClass(bytes, ClassReader.EXPAND_FRAMES);
        MethodNode oldMn = findMethod(cn, "extractWidgetRenderState", OLD_ERS);
        MethodNode newMn = findMethod(cn, "extractWidgetRenderState", NEW_ERS);
        if (oldMn == null) {
            if (newMn != null) {
                return null;
            }
            throw new IllegalStateException("Missing ConfigList.extractWidgetRenderState");
        }
        String entryCls = "com/illusivesoulworks/spectrelib/config/client/screen/EditConfigScreen$ConfigEntry";
        List<AbstractInsnNode> ops = realInsns(oldMn.instructions);
        int updatedSuper = 0;
        int updatedTooltip = 0;
        for (int i = 0; i < ops.size(); i++) {
            AbstractInsnNode n = ops.get(i);
            if (n instanceof MethodInsnNode mi && "extractWidgetRenderState".equals(mi.name) && OLD_ERS.equals(mi.desc)) {
                stripTrailing3Loads(oldMn.instructions, ops, i, 2, 3, 4);
                mi.desc = NEW_ERS;
                updatedSuper++;
            } else if (n instanceof MethodInsnNode mi
                    && GGE.equals(mi.owner)
                    && "setTooltipForNextFrame".equals(mi.name)
                    && "(Ljava/util/List;II)V".equals(mi.desc)) {
                if (i < 2
                        || !(ops.get(i - 2) instanceof VarInsnNode vx && vx.getOpcode() == Opcodes.ILOAD && vx.var == 2)
                        || !(ops.get(i - 1) instanceof VarInsnNode vy && vy.getOpcode() == Opcodes.ILOAD && vy.var == 3)) {
                    throw new IllegalStateException("Unexpected iload 2/3 before setTooltipForNextFrame");
                }
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "mouseX", "()I", false));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "mouseY", "()I", false));
                oldMn.instructions.insertBefore(vx, repl);
                oldMn.instructions.remove(vx);
                oldMn.instructions.remove(vy);
                updatedTooltip++;
            }
        }
        if (updatedSuper != 1 || updatedTooltip != 1) {
            throw new IllegalStateException("Unexpected ConfigList.extractWidgetRenderState calls");
        }
        // Remap slot 5 -> slot 2 (entry local) and rewrite FrameNodes
        for (AbstractInsnNode n = oldMn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.var == 5) {
                vi.var = 2;
            } else if (n instanceof FrameNode fn) {
                fn.type = Opcodes.F_NEW;
                fn.local = List.of(cn.name, GGE, entryCls);
                fn.stack = List.of();
            }
        }
        oldMn.desc = NEW_ERS;
        clearParamMetadata(oldMn);
        return writeClass(cn);
    }

    private static byte[] patchSpectreEntry(byte[] bytes, String fullOwner, boolean isBool, boolean isEnum) {
        ClassNode cn = readClass(bytes, ClassReader.EXPAND_FRAMES);
        boolean changed = false;

        MethodNode oldEc = findMethod(cn, "extractContent", OLD_EC);
        MethodNode newEc = findMethod(cn, "extractContent", NEW_EC);
        if (oldEc != null) {
            List<AbstractInsnNode> ops = realInsns(oldEc.instructions);
            int updated = 0;
            for (int i = 0; i < ops.size(); i++) {
                AbstractInsnNode n = ops.get(i);
                if (n instanceof MethodInsnNode mi && "extractRenderState".equals(mi.name) && OLD_ERS.equals(mi.desc)) {
                    stripTrailing3Loads(oldEc.instructions, ops, i, 2, 3, 5);
                    mi.desc = NEW_ERS;
                    updated++;
                }
            }
            if (updated == 0) {
                throw new IllegalStateException("No 4-arg extractRenderState calls in " + fullOwner + ".extractContent");
            }
            for (AbstractInsnNode n = oldEc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof VarInsnNode vi && vi.var == 4) {
                    vi.var = 2; // hovered boolean (unused in these classes, remap defensively)
                } else if (n instanceof VarInsnNode vi && (vi.var == 2 || vi.var == 3 || vi.var >= 5)) {
                    throw new IllegalStateException("Unexpected local slot " + vi.var + " remaining in " + fullOwner);
                } else if (n instanceof FrameNode fn) {
                    fn.type = Opcodes.F_NEW;
                    fn.local = List.of(fullOwner, GGE, Opcodes.INTEGER);
                    fn.stack = List.of();
                }
            }
            oldEc.desc = NEW_EC;
            clearParamMetadata(oldEc);
            changed = true;
        } else if (newEc == null) {
            throw new IllegalStateException("Missing extractContent in " + fullOwner);
        }

        if (isBool || isEnum) {
            changed |= patchSpectreCycleButton(cn, isEnum);
        }
        return changed ? writeClass(cn) : null;
    }

    private static boolean patchSpectreCycleButton(ClassNode cn, boolean isEnum) {
        String cb = "net/minecraft/client/gui/components/CycleButton";
        String acb = "net/minecraft/client/gui/components/AbstractCycleButton";
        String cbBuilder = cb + "$Builder";
        String acbBuilder = acb + "$Builder";
        String oldOvc = cb + "$OnValueChange";
        String newOvc = acb + "$OnValueChange";
        String editScreen = "com/illusivesoulworks/spectrelib/config/client/screen/EditConfigScreen";
        String valType = isEnum ? "Ljava/lang/Enum;" : "Ljava/lang/Boolean;";
        String lamName = isEnum ? "lambda$new$2" : "lambda$new$1";
        String oldLamDesc = "(L" + editScreen + ";Ljava/lang/String;L" + cb + ";" + valType + ")V";
        String newLamDesc = "(L" + editScreen + ";Ljava/lang/String;L" + acb + ";" + valType + ")V";
        String oldCreateDesc = "(IIIILnet/minecraft/network/chat/Component;L" + oldOvc + ";)L" + cb + ";";
        String newCreateDesc = "(IIIILnet/minecraft/network/chat/Component;L" + newOvc + ";)L" + cb + ";";
        String oldIndyDesc = "(L" + editScreen + ";Ljava/lang/String;)L" + oldOvc + ";";
        String newIndyDesc = "(L" + editScreen + ";Ljava/lang/String;)L" + newOvc + ";";

        boolean changed = false;
        MethodNode init = null;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name)) {
                init = mn;
                break;
            }
        }
        if (init == null) {
            throw new IllegalStateException("Missing <init> in " + cn.name);
        }

        for (AbstractInsnNode n : realInsns(init.instructions)) {
            if (isEnum && isMethod(n, Opcodes.INVOKEVIRTUAL, cbBuilder, "withValues", "([Ljava/lang/Object;)L" + cbBuilder + ";")) {
                MethodInsnNode mi = (MethodInsnNode) n;
                mi.owner = acbBuilder;
                mi.desc = "([Ljava/lang/Object;)L" + acbBuilder + ";";
                init.instructions.insert(mi, new TypeInsnNode(Opcodes.CHECKCAST, cbBuilder));
                changed = true;
            } else if (n instanceof InvokeDynamicInsnNode indy
                    && "onValueChange".equals(indy.name)
                    && oldIndyDesc.equals(indy.desc)) {
                indy.desc = newIndyDesc;
                indy.bsmArgs[0] = Type.getMethodType("(L" + acb + ";Ljava/lang/Object;)V");
                Handle oldH = (Handle) indy.bsmArgs[1];
                indy.bsmArgs[1] = new Handle(oldH.getTag(), oldH.getOwner(), oldH.getName(), newLamDesc, oldH.isInterface());
                indy.bsmArgs[2] = Type.getMethodType("(L" + acb + ";" + valType + ")V");
                changed = true;
            } else if (isMethod(n, Opcodes.INVOKEVIRTUAL, cbBuilder, "create", oldCreateDesc)) {
                ((MethodInsnNode) n).desc = newCreateDesc;
                changed = true;
            }
        }

        MethodNode oldLam = findMethod(cn, lamName, oldLamDesc);
        if (oldLam != null) {
            oldLam.desc = newLamDesc;
            if (oldLam.localVariables != null) {
                for (LocalVariableNode lv : oldLam.localVariables) {
                    if (lv.index == 2 && ("L" + cb + ";").equals(lv.desc)) {
                        lv.desc = "L" + acb + ";";
                    }
                }
            }
            changed = true;
        } else if (findMethod(cn, lamName, newLamDesc) == null) {
            throw new IllegalStateException("Missing " + lamName + " in " + cn.name);
        }

        if (cn.innerClasses != null) {
            boolean hasAcbBuilder = false;
            for (InnerClassNode ic : cn.innerClasses) {
                if (oldOvc.equals(ic.name)) {
                    ic.name = newOvc;
                    ic.outerName = acb;
                    changed = true;
                } else if (acbBuilder.equals(ic.name)) {
                    hasAcbBuilder = true;
                }
            }
            if (isEnum && !hasAcbBuilder) {
                cn.innerClasses.add(new InnerClassNode(acbBuilder, acb, "Builder",
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT));
                changed = true;
            }
        }
        return changed;
    }

    private static byte[] patchSpectreModConfigSelectionList(byte[] bytes) {
        String owner = "com/illusivesoulworks/spectrelib/config/client/screen/ModConfigSelectScreen$ModConfigSelectionList";
        String entry = owner + "$Entry";
        String baseEntry = "net/minecraft/client/gui/components/AbstractSelectionList$Entry";
        String oldTyped = "(L" + GGE + ";IIFL" + entry + ";)V";
        String newTyped = "(L" + GGE + ";L" + entry + ";)V";
        String oldBridge = "(L" + GGE + ";IIFL" + baseEntry + ";)V";
        String newBridge = "(L" + GGE + ";L" + baseEntry + ";)V";

        ClassNode cn = readClass(bytes, 0);
        boolean changed = false;

        MethodNode typed = findMethod(cn, "extractItem", oldTyped);
        if (typed != null) {
            typed.desc = newTyped;
            clearParamMetadata(typed);
            typed.instructions.clear();
            typed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            typed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            typed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            typed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getHovered", "()L" + baseEntry + ";", false));
            typed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            typed.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            typed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entry, "extractContent", NEW_EC, false));
            typed.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        } else if (findMethod(cn, "extractItem", newTyped) == null) {
            throw new IllegalStateException("Missing ModConfigSelectionList.extractItem typed");
        }

        MethodNode bridge = findMethod(cn, "extractItem", oldBridge);
        if (bridge != null) {
            bridge.desc = newBridge;
            clearParamMetadata(bridge);
            bridge.instructions.clear();
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            bridge.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, entry));
            bridge.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "extractItem", newTyped, false));
            bridge.instructions.add(new InsnNode(Opcodes.RETURN));
            changed = true;
        } else if (findMethod(cn, "extractItem", newBridge) == null) {
            throw new IllegalStateException("Missing ModConfigSelectionList.extractItem bridge");
        }
        return changed ? writeClass(cn) : null;
    }

    private static void clearParamMetadata(MethodNode mn) {
        mn.signature = null;
        mn.localVariables = null;
        mn.parameters = null;
        mn.visibleParameterAnnotations = null;
        mn.invisibleParameterAnnotations = null;
        mn.visibleAnnotableParameterCount = 0;
        mn.invisibleAnnotableParameterCount = 0;
        mn.visibleTypeAnnotations = null;
        mn.invisibleTypeAnnotations = null;
    }

    private static void stripTrailing3Loads(
            InsnList list, List<AbstractInsnNode> ops, int callIdx, int iVar1, int iVar2, int fVar) {
        if (callIdx < 3) {
            throw new IllegalStateException("Not enough instructions before extract* call");
        }
        AbstractInsnNode a = ops.get(callIdx - 3);
        AbstractInsnNode b = ops.get(callIdx - 2);
        AbstractInsnNode c = ops.get(callIdx - 1);
        if (!(a instanceof VarInsnNode va && va.getOpcode() == Opcodes.ILOAD && va.var == iVar1)
                || !(b instanceof VarInsnNode vb && vb.getOpcode() == Opcodes.ILOAD && vb.var == iVar2)
                || !(c instanceof VarInsnNode vc && vc.getOpcode() == Opcodes.FLOAD && vc.var == fVar)) {
            throw new IllegalStateException("Expected iload " + iVar1 + ", iload " + iVar2 + ", fload " + fVar);
        }
        list.remove(a);
        list.remove(b);
        list.remove(c);
    }

    // ---- ASM / Zip helpers ----

    private static ClassNode readClass(byte[] bytes, int flags) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, flags);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
            && m.getOpcode() == opcode
            && owner.equals(m.owner)
            && name.equals(m.name)
            && desc.equals(m.desc);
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

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static boolean scanHasSignatures(ZipFile zf) {
        Enumeration<? extends ZipEntry> entries = zf.entries();
        while (entries.hasMoreElements()) {
            if (isSignatureEntry(entries.nextElement().getName())) {
                return true;
            }
        }
        return false;
    }

    private static void rewriteOuterJar(
            Path jarPath, Map<String, byte[]> replacements, Set<String> removals, boolean hasSignatures) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmw2abi.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name) || removals.contains(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, in, data, in.getMethod() == ZipEntry.STORED);
                }
            }
            moveReplace(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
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
        try (InputStream is = zf.getInputStream(ze)) {
            return readAll(is);
        }
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int r;
        while ((r = is.read(buf)) != -1) {
            baos.write(buf, 0, r);
        }
        return baos.toByteArray();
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


def default_client_root() -> Path:
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return local_app_data / "OalgoCraft" / "_client"


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(default_client_root() / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_jdk_executable(name: str, extra_fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    for cand in extra_fallbacks:
        if cand.is_file():
            return str(cand)
    if os.name == "nt":
        prog = Path(os.environ.get("ProgramFiles") or "C:/Program Files")
        for vendor in ("Eclipse Adoptium", "Java", "Microsoft", "Zulu"):
            vdir = prog / vendor
            if vdir.is_dir():
                for cand in sorted(vdir.glob(f"jdk-*/bin/{exe}"), reverse=True):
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

    client_root = default_client_root()
    exe_suffix = ".exe" if os.name == "nt" else ""
    javac_bin = find_jdk_executable(
        "javac",
        [client_root / "runtime" / "java-25" / "bin" / f"javac{exe_suffix}"],
    )
    java_bin = find_jdk_executable(
        "java",
        [client_root / "runtime" / "java-25" / "bin" / f"java{exe_suffix}"],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_w2_abi_") as tmp:
        src = Path(tmp) / "SwarmW2AbiCompatPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmW2AbiCompatPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def is_signature_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    upper = name.upper()
    return upper.endswith(".SF") or upper.endswith(".RSA") or upper.endswith(".DSA") or upper.endswith(".EC")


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
            req_stored = set(REQUIRED_STORED_JIJ.get(fname, ()))
            req_deflated = set(REQUIRED_DEFLATED_JIJ.get(fname, ()))
            check_suite_classes = fname in SUITE_STORED_CLASSES
            for info in zf.infolist():
                entry = info.filename
                if is_signature_entry(entry):
                    print(f"SIGNATURE_PRESENT: {fname} :: {entry}", file=sys.stderr)
                    issues += 1
                if (
                    check_suite_classes
                    and entry.endswith(".class")
                    and info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                ):
                    print(f"CLASS_BAD_COMPRESS: {fname} :: {entry}", file=sys.stderr)
                    issues += 1
                if entry in req_stored and info.compress_type != zipfile.ZIP_STORED:
                    print(f"JIJ_NOT_STORED: {fname} :: {entry}", file=sys.stderr)
                    issues += 1
                if entry in req_deflated and info.compress_type != zipfile.ZIP_DEFLATED:
                    print(f"JIJ_NOT_DEFLATED: {fname} :: {entry}", file=sys.stderr)
                    issues += 1
                if entry.endswith(".jar"):
                    try:
                        with zipfile.ZipFile(io.BytesIO(zf.read(entry)), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {entry} :: {nbad}", file=sys.stderr)
                                issues += 1
                            if entry in req_stored or entry in req_deflated:
                                for ninfo in nzf.infolist():
                                    if is_signature_entry(ninfo.filename):
                                        print(f"NESTED_SIGNATURE_PRESENT: {fname}!{entry} :: {ninfo.filename}", file=sys.stderr)
                                        issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {entry} -> {exc}", file=sys.stderr)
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
    parser = argparse.ArgumentParser(
        description="Swarm Wave 2 (MC 26.4) ABI, cross-mod compat & latent fix patcher."
    )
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
        print(f"Wave 2 ABI/compat --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
