#!/usr/bin/env python3
"""Swarm-50 Slice JAR-7 (Space / Endgame / Computers, MC 26.4 / Java 25):
Deterministic, idempotent --check / --apply OW2 ASM 9.x bytecode bug-fixer,
lang fixer & Java 25 optimizer.

Covers the 5 exclusive JAR-7 mods:
  1. AdAstra-Suite-26.4.jar
  2. Draconic-Suite-26.4.jar
  3. Re-Avaritia-neoforge-26.4-1.4.4-release.jar
  4. CC-Suite-26.4.jar
  5. McJty-Suite-26.4.jar

Passes applied safely in a single atomic rewrite per JAR:
  AdAstra-Suite-26.4.jar:
    - P0 VerifyError Fix: repair broken StackMapTable full_frame in
      FlagUrlTexture.lambda$load$4()V at the multi-catch IOException /
      InterruptedException handler (stack=[java/lang/Object] ->
      stack=[java/lang/Exception]) using COMPUTE_MAXS only so Temurin 25
      -Xverify:all passes cleanly.
    - Clean 26 stale MC 1.21.1 InnerClasses attribute entries across 19 classes
      (fixes GlStateManager outer-class leftovers in ModSkyRenderer and
      LevelRendererMixin so GL scan passes 0/0/0/0/0, plus removed FastColor,
      WeightedEntry, RenderGuiEvent, EventBusSubscriber$Bus, VillagerTrades,
      GameRules$Key, and DimensionTransition$PostDimensionTransition).
    - Bump 6 declared mixin configs from JAVA_17/JAVA_21 to JAVA_25.
    - Optimize FloodFill3D.run: hoist MutableBlockPos outside BFS while loop,
      merge contains+add into single visited.add(), cache neighbor asLong(),
      and use unboxed LongIterator.nextLong() instead of boxed Iterator.next().
    - Optimize OverlayScreen.render: replace 2x per-frame String.format("%.1f%%")
      + Double boxing + Object[1] allocations with zero-regex StringBuilder helper.
    - Optimize OxygenDistributorBlockEntity.{tickOxygen,getUpdateTag} and
      GravityNormalizerBlockEntity.getUpdateTag: replace Stream pipelines with
      direct iterator loops.

  Draconic-Suite-26.4.jar:
    - P0 Fix: codechicken.lib.inventory.InventoryUtils.consumeItem missing null
      check on ItemStack.getCraftingRemainder() before .create() (unconditional
      NPE on all items without crafting remainder in MC 26.4).
    - P0 Fix: com.brandon3055.brandonscore.inventory.IItemHandler interface
      default methods insertItem/extractItem calling Transaction.openRoot()
      instead of Transaction.open(Transaction.getCurrentOpenedTransaction())
      (nested NeoForge 26.4 transfer IllegalStateException).
    - P1 Fix + Perf: Magnet.updateMagnet fixes MC 26.4 porting bug
      item.getOwner().equals(entity.getUUID()) (Entity vs UUID always false,
      breaking player item drop delay) -> owner.getUUID().equals(entity.getUUID()),
      and optimizes 11x11x11 Dislocation Inhibitor scan with hoisted Block ref
      and single MutableBlockPos loop.
    - P1 Concurrency Fixes: synchronize ModularArmorEventHandler.playersWithFlight
      and DEEventHandler.deSpawnedMobs WeakHashMaps; migrate InputSync.SPRINT_STATE
      from unsynchronized WeakHashMap<UUID, Boolean> (race + random GC eviction)
      to ConcurrentHashMap<UUID, Boolean>.
    - P1 Worldgen Perf (JFR 2.06% of worldgen CPU): EndIslandDensityFunctionMixin
      + ChaosIslandFeature.oalgo$applyHeightOverride primitive fast-path avoiding
      2x ChunkPos + Consumer<Float> lambda + Float unboxing on 99.9% of End samples.
    - Packaging & Shader Fixes: strip stale META-INF/COVERS16.{SF,RSA} signatures
      and manifest entry digests from nested META-INF/jarjar/Quack-0.4.10.115.jar
      (preserving ZIP_STORED); fix broken #moj_import <draconicevolution:chaos.glsl>
      -> <brandonscore:chaos.glsl> in assets/draconicevolution/shaders/core/test.fsh;
      bump 3 declared mixin configs from JAVA_17/JAVA_21 to JAVA_25.
    - Hot-Path Perf: EntityAttributeHandler.updateEntity eliminates per-tick
      BiConsumer lambda alloc and skips remove+re-add/setDirty/sync-packet when
      AttributeModifier is unchanged; IFusionRecipe.tickFusionState replaces 3
      per-tick Stream pipelines with direct loops; ModularArmorEventHandler
      livingTick/onEntityDeath caches EquipmentSlot.values() lazily.

  Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
    - P1 Fix + Perf: GapingVoidEntity.tick guards dist <= 1e-6 before dividing
      dx/dist (prevents NaN entity velocity corruption) and replaces triple-loop
      Vec3/BlockPos churn + duplicate getBlockState() with a clean helper using
      squared-distance pre-check, single MutableBlockPos, and single getBlockState().
    - Bump avaritia.mixins.json compatibilityLevel from JAVA_21 to JAVA_25.
    - Hot-Path Perf: ClientRecipeMaps.getJeiClientSyncedRecipes caches MethodHandle
      lazily instead of repeating Class.forName + getMethod + invoke + 2 arrays;
      ServerChestHandler.syncChanges replaces 3 Stream/Collectors pipelines with
      direct loops; ArcRender.renderArc reuses ThreadLocal<Random> (setSeed) for
      bit-identical deterministic visuals with zero per-frame Random allocation.

  CC-Suite-26.4.jar:
    - Hot-Path Perf: PocketServerComputer.tickServer replaces Stream.filter.toList
      with direct loop; StandaloneModel.detectRenderType fuses 2 Stream passes
      into a single indexed loop.

  McJty-Suite-26.4.jar:
    - P1 Concurrency Fixes: wrap XNetBlobData.PENDING_CABLES and
      BuilderHighlightRenderer.HIGHLIGHTS WeakHashMaps in Collections.synchronizedMap.
    - Lang Fix: add missing "item.rftoolsbuilder.superharvestingtool" entry to
      assets/rftoolsbuilder/lang/en_us.json.
    - Hot-Path Perf: ClockClientScreenModule.render replaces per-frame
      String.format(Locale.ENGLISH, "%02d:%02d", ...) + 2x Long boxing with
      zero-regex char[5] formatter; WorldBlob.hasConnectorOnBorder replaces
      Stream.anyMatch + capturing Predicate with direct loop.

  All 5 JARs:
    - Universal escape-analyzed read-only Enum.values() lazy caching ($s50$ev$N,
      F_SAME1 FrameNode, volatile publication) covering direct-indexed, .length,
      and CFG-scoped local-loop patterns (incl. ModularArmorEventHandler.livingTick,
      DigitRenderer.submit, XNet CastTools & xnetgases, SpeakerPeripheral, etc.).

Safety invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY on method-modified classes
    (never COMPUTE_FRAMES or EXPAND_FRAMES); ClassWriter(0) only on pure
    InnerClasses-cleaned classes to purge unreferenced legacy constant-pool UTF-8s.
  - Explicit F_SAME1 / F_FULL FrameNodes on all injected branches and helpers.
  - In-process CheckClassAdapter + Analyzer<BasicVerifier> + duplicate (name, desc)
    member guard + max_major <= 69 on every modified class.
  - Strips .SF/.RSA/.DSA/.EC signatures and preserves ZIP_STORED (incl. jarjar).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_jars, find_java_tools

TARGET_JARS = (
    "AdAstra-Suite-26.4.jar",
    "CC-Suite-26.4.jar",
    "Draconic-Suite-26.4.jar",
    "McJty-Suite-26.4.jar",
    "Re-Avaritia-neoforge-26.4-1.4.4-release.jar",
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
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

public final class PatchS50Jar7264 implements Opcodes {
    private static final int MAX_MAJOR = 69;

    private static final Set<String> MIXIN_COMPAT_FILES = Set.of(
        "adastra-common.mixins.json",
        "adastra.mixins.json",
        "athena-neoforge.mixins.json",
        "athena.mixins.json",
        "resourcefulconfig.mixins.json",
        "resourcefullib.mixins.json",
        "mixins.brandonscore.json",
        "mixins.codechickenlib.json",
        "mixins.draconicevolution.json",
        "avaritia.mixins.json"
    );

    private static final Pattern MIXIN_COMPAT_PATTERN = Pattern.compile(
        "(\"compatibilityLevel\"\\s*:\\s*\")JAVA_(?:8|16|17|18|19|20|21)(\")"
    );

    static final class Stats {
        int scanned;
        int patched;
        int verifyFix;
        int innerCleaned;
        int floodFill;
        int overlayFmt;
        int adastraStream;
        int consumeItemFix;
        int iitemHandlerTx;
        int magnetFix;
        int concurrencyFix;
        int chaosFastPath;
        int attrOpt;
        int fusionStream;
        int jijSig;
        int shaderFix;
        int mixinCompat;
        int gapingVoidFix;
        int clientRecipeMh;
        int chestStream;
        int arcRng;
        int ccOpt;
        int clockFmt;
        int xnetStream;
        int langFix;
        int enumCached;
        int rejected;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchS50Jar7264 <check|apply> <jar1> [jar2 ...]");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            Stats st = new Stats();
            boolean changed = processJar(jarPath, apply, st);
            if (changed) anyPending = true;
            System.out.printf(
                "JAR=%s mode=%s changed=%s scanned=%d patched=%d vfix=%d inner=%d ff=%d ovl=%d adStr=%d cons=%d tx=%d mag=%d conc=%d chaos=%d attr=%d fus=%d jij=%d shd=%d mxc=%d void=%d mh=%d chStr=%d arc=%d cc=%d clk=%d xnStr=%d lang=%d enum=%d rej=%d%n",
                jarPath.getFileName(), args[0], changed,
                st.scanned, st.patched, st.verifyFix, st.innerCleaned, st.floodFill, st.overlayFmt, st.adastraStream,
                st.consumeItemFix, st.iitemHandlerTx, st.magnetFix, st.concurrencyFix, st.chaosFastPath,
                st.attrOpt, st.fusionStream, st.jijSig, st.shaderFix, st.mixinCompat,
                st.gapingVoidFix, st.clientRecipeMh, st.chestStream,
                st.arcRng, st.ccOpt, st.clockFmt, st.xnetStream, st.langFix, st.enumCached, st.rejected
            );
        }
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    private static boolean isSignature(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        return up.startsWith("META-INF/")
            && (up.endsWith(".SF") || up.endsWith(".RSA") || up.endsWith(".DSA") || up.endsWith(".EC"));
    }

    private static boolean processJar(Path jarPath, boolean apply, Stats st) throws Exception {
        String jarName = jarPath.getFileName().toString();
        byte[] origBytes = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(origBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        boolean anyChanged = false;
        Map<String, byte[]> replacements = new HashMap<>();

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);
            if (name.endsWith(".class") && !name.equals("module-info.class") && !name.startsWith("META-INF/versions/")) {
                st.scanned++;
                byte[] out = transformClass(jarName, data, st);
                if (out != null) {
                    anyChanged = true;
                    st.patched++;
                    if (apply) replacements.put(name, out);
                }
            } else if ("McJty-Suite-26.4.jar".equals(jarName) && "assets/rftoolsbuilder/lang/en_us.json".equals(name)) {
                byte[] out = patchRftoolsBuilderLang(data, st);
                if (out != null) {
                    anyChanged = true;
                    if (apply) replacements.put(name, out);
                }
            } else if ("Draconic-Suite-26.4.jar".equals(jarName) && "assets/draconicevolution/shaders/core/test.fsh".equals(name)) {
                byte[] out = patchDraconicTestShader(data, st);
                if (out != null) {
                    anyChanged = true;
                    if (apply) replacements.put(name, out);
                }
            } else if ("Draconic-Suite-26.4.jar".equals(jarName) && "META-INF/jarjar/Quack-0.4.10.115.jar".equals(name)) {
                byte[] out = stripNestedJarSignatures(data, st);
                if (out != null) {
                    anyChanged = true;
                    if (apply) replacements.put(name, out);
                }
            } else if (MIXIN_COMPAT_FILES.contains(name)) {
                byte[] out = patchMixinCompatLevel(data, st);
                if (out != null) {
                    anyChanged = true;
                    if (apply) replacements.put(name, out);
                }
            }
        }

        if (!anyChanged) return false;
        if (!apply) return true;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(origBytes.length + 16384);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            Set<String> written = new HashSet<>();
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignature(name)) continue;
                if (!written.add(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry outZe = new ZipEntry(name);
                if (orig.getTime() != -1) outZe.setTime(orig.getTime());
                String low = name.toLowerCase(Locale.ROOT);
                boolean forceStored = orig.isDirectory()
                    || orig.getMethod() == ZipEntry.STORED
                    || (low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"));
                if (forceStored) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(data.length);
                    outZe.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(outZe);
                if (!orig.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50j7.tmp");
        Files.write(tmp, baos.toByteArray());
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry z = en.nextElement();
                try (InputStream is = zf.getInputStream(z)) {
                    is.readAllBytes();
                }
            }
        }
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    // ==================== McJty Lang Fix (A5-J8) ====================
    private static byte[] patchRftoolsBuilderLang(byte[] data, Stats st) {
        String text = new String(data, StandardCharsets.UTF_8);
        if (text.contains("\"item.rftoolsbuilder.superharvestingtool\"")) {
            return null;
        }
        int lastBrace = text.lastIndexOf('}');
        if (lastBrace < 0) return null;
        String before = text.substring(0, lastBrace).replaceAll("\\s+$", "");
        String sep = before.endsWith("{") ? "\n" : ",\n";
        String updated = before + sep + "  \"item.rftoolsbuilder.superharvestingtool\": \"Super Harvesting Tool\"\n}\n";
        st.langFix++;
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    // ==================== Draconic Shader Import Fix (A3-10) ====================
    private static byte[] patchDraconicTestShader(byte[] data, Stats st) {
        String text = new String(data, StandardCharsets.UTF_8);
        String bad = "#moj_import <draconicevolution:chaos.glsl>";
        String good = "#moj_import <brandonscore:chaos.glsl>";
        if (!text.contains(bad)) return null;
        st.shaderFix++;
        return text.replace(bad, good).getBytes(StandardCharsets.UTF_8);
    }

    // ==================== Mixin compatibilityLevel -> JAVA_25 (A3-10) ====================
    private static byte[] patchMixinCompatLevel(byte[] data, Stats st) {
        String text = new String(data, StandardCharsets.UTF_8);
        Matcher m = MIXIN_COMPAT_PATTERN.matcher(text);
        if (!m.find()) return null;
        String updated = m.replaceAll("$1JAVA_25$2");
        if (updated.equals(text)) return null;
        st.mixinCompat++;
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    // ==================== Nested JarJar Signature Stripping (A3-10 Quack) ====================
    private static byte[] stripNestedJarSignatures(byte[] jarBytes, Stats st) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        boolean hasSig = false;
        boolean hasManifestDigest = false;

        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                byte[] bytes = zis.readAllBytes();
                if (isSignature(name)) {
                    hasSig = true;
                    continue;
                }
                if ("META-INF/MANIFEST.MF".equalsIgnoreCase(name)) {
                    String mf = new String(bytes, StandardCharsets.UTF_8);
                    if (mf.contains("-Digest:")) {
                        hasManifestDigest = true;
                        bytes = stripManifestDigests(mf).getBytes(StandardCharsets.UTF_8);
                    }
                }
                entries.add(ze);
                entryData.put(name, bytes);
            }
        }
        if (!hasSig && !hasManifestDigest) return null;

        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                byte[] data = entryData.get(name);
                ZipEntry outZe = new ZipEntry(name);
                if (orig.getTime() != -1) outZe.setTime(orig.getTime());
                if (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED) {
                    outZe.setMethod(ZipEntry.STORED);
                    outZe.setSize(data.length);
                    outZe.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    outZe.setCrc(crc.getValue());
                } else {
                    outZe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(outZe);
                if (!orig.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }
        byte[] repacked = baos.toByteArray();
        // Verify repacked nested JAR integrity
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(repacked))) {
            while (zis.getNextEntry() != null) {
                zis.readAllBytes();
            }
        }
        st.jijSig++;
        return repacked;
    }

    private static String stripManifestDigests(String mf) {
        String normalized = mf.replace("\r\n", "\n");
        String[] blocks = normalized.split("\n\n");
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < blocks.length; i++) {
            String block = blocks[i].trim();
            if (block.isEmpty()) continue;
            if (i > 0 && block.contains("-Digest:")) continue;
            sb.append(block.replace("\n", "\r\n")).append("\r\n\r\n");
        }
        return sb.toString();
    }

    // ==================== Class Transformer Dispatcher ====================
    private static byte[] transformClass(String jarName, byte[] origBytes, Stats st) {
        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);

        if ((cn.version & 0xFFFF) > MAX_MAJOR) return null;

        boolean isMixin = hasAnnotation(cn, "Lorg/spongepowered/asm/mixin/Mixin;");
        boolean isInterface = (cn.access & ACC_INTERFACE) != 0;
        boolean isAnnotation = (cn.access & ACC_ANNOTATION) != 0;

        boolean codeChanged = false;
        boolean innerChanged = false;

        // 1. AdAstra stale InnerClasses cleanup (includes ModSkyRenderer & LevelRendererMixin!)
        if ("AdAstra-Suite-26.4.jar".equals(jarName)) {
            if (cleanAdAstraInnerClasses(cn, st)) {
                innerChanged = true;
            }
        }

        // 2. Targeted interface transforms (IItemHandler & IFusionRecipe in Draconic-Suite)
        if ("Draconic-Suite-26.4.jar".equals(jarName) && isInterface) {
            if ("com/brandon3055/brandonscore/inventory/IItemHandler".equals(cn.name)) {
                if (patchIItemHandlerTx(cn, st)) codeChanged = true;
            } else if ("com/brandon3055/draconicevolution/api/crafting/IFusionRecipe".equals(cn.name)) {
                if (patchIFusionRecipeStreams(cn, st)) codeChanged = true;
            }
        }

        // 3. Targeted Mixin transform: EndIslandDensityFunctionMixin (JFR 2.06% worldgen CPU)
        if ("Draconic-Suite-26.4.jar".equals(jarName)
                && "com/brandon3055/draconicevolution/mixin/EndIslandDensityFunctionMixin".equals(cn.name)) {
            if (patchEndIslandMixin(cn, st)) codeChanged = true;
        }

        // 4. Normal class transforms (skip @Mixin, interfaces, annotations, test classes)
        if (!isMixin && !isInterface && !isAnnotation && !cn.name.contains("/test/")) {
            if ("AdAstra-Suite-26.4.jar".equals(jarName)) {
                if ("earth/terrarium/adastra/client/renderers/textures/FlagUrlTexture".equals(cn.name)) {
                    if (patchFlagUrlTextureFrame(cn, st)) codeChanged = true;
                } else if ("earth/terrarium/adastra/common/utils/floodfill/FloodFill3D".equals(cn.name)) {
                    if (patchFloodFill3D(cn, st)) codeChanged = true;
                } else if ("earth/terrarium/adastra/client/screens/player/OverlayScreen".equals(cn.name)) {
                    if (patchOverlayScreen(cn, st)) codeChanged = true;
                } else if ("earth/terrarium/adastra/common/blockentities/machines/OxygenDistributorBlockEntity".equals(cn.name)) {
                    if (patchOxygenDistributor(cn, st)) codeChanged = true;
                } else if ("earth/terrarium/adastra/common/blockentities/machines/GravityNormalizerBlockEntity".equals(cn.name)) {
                    if (patchBlockPosLongArrayUpdateTag(cn, st)) codeChanged = true;
                }
            } else if ("Draconic-Suite-26.4.jar".equals(jarName)) {
                if ("codechicken/lib/inventory/InventoryUtils".equals(cn.name)) {
                    if (patchCclConsumeItem(cn, st)) codeChanged = true;
                } else if ("com/brandon3055/draconicevolution/items/tools/Magnet".equals(cn.name)) {
                    if (patchDraconicMagnet(cn, st)) codeChanged = true;
                } else if ("com/brandon3055/draconicevolution/handlers/ModularArmorEventHandler".equals(cn.name)) {
                    if (patchWeakHashMapSync(cn, "playersWithFlight", st)) codeChanged = true;
                } else if ("com/brandon3055/draconicevolution/network/InputSync".equals(cn.name)) {
                    if (patchInputSync(cn, st)) codeChanged = true;
                } else if ("com/brandon3055/draconicevolution/handlers/DEEventHandler".equals(cn.name)) {
                    if (patchDeEventHandlerMap(cn, st)) codeChanged = true;
                } else if ("com/brandon3055/draconicevolution/world/ChaosIslandFeature".equals(cn.name)) {
                    if (patchChaosIslandHelper(cn, st)) codeChanged = true;
                } else if ("com/brandon3055/draconicevolution/handlers/EntityAttributeHandler".equals(cn.name)) {
                    if (patchEntityAttributeHandler(cn, st)) codeChanged = true;
                }
            } else if ("Re-Avaritia-neoforge-26.4-1.4.4-release.jar".equals(jarName)) {
                if ("committee/nova/mods/avaritia/common/entity/GapingVoidEntity".equals(cn.name)) {
                    if (patchGapingVoidEntity(cn, st)) codeChanged = true;
                } else if ("committee/nova/mods/avaritia/compat/ClientRecipeMaps".equals(cn.name)) {
                    if (patchClientRecipeMaps(cn, st)) codeChanged = true;
                } else if ("committee/nova/mods/avaritia/core/chest/ServerChestHandler".equals(cn.name)) {
                    if (patchServerChestHandler(cn, st)) codeChanged = true;
                } else if ("committee/nova/mods/avaritia/client/render/util/ArcRender".equals(cn.name)) {
                    if (patchArcRender(cn, st)) codeChanged = true;
                }
            } else if ("CC-Suite-26.4.jar".equals(jarName)) {
                if ("dan200/computercraft/shared/pocket/core/PocketServerComputer".equals(cn.name)) {
                    if (patchPocketServerComputer(cn, st)) codeChanged = true;
                } else if ("dan200/computercraft/api/client/StandaloneModel".equals(cn.name)) {
                    if (patchStandaloneModel(cn, st)) codeChanged = true;
                }
            } else if ("McJty-Suite-26.4.jar".equals(jarName)) {
                if ("mcjty/xnet/multiblock/XNetBlobData".equals(cn.name)) {
                    if (patchWeakHashMapSync(cn, "PENDING_CABLES", st)) codeChanged = true;
                } else if ("mcjty/rftoolsbuilder/modules/builder/client/BuilderHighlightRenderer".equals(cn.name)) {
                    if (patchWeakHashMapSync(cn, "HIGHLIGHTS", st)) codeChanged = true;
                } else if ("mcjty/rftoolsutility/modules/screen/modulesclient/ClockClientScreenModule".equals(cn.name)) {
                    if (patchClockClientScreenModule(cn, st)) codeChanged = true;
                } else if ("mcjty/xnet/multiblock/WorldBlob".equals(cn.name)) {
                    if (patchWorldBlobBorder(cn, st)) codeChanged = true;
                }
            }

            // 5. Universal safe read-only Enum.values() lazy caching across all 5 JARs
            if (patchSafeEnumValues(cn, st)) {
                codeChanged = true;
            }
        }

        if (!codeChanged && !innerChanged) return null;

        // Enforce duplicate (name, desc) guard BEFORE emitting!
        if (!checkNoDuplicateMembers(cn)) {
            st.rejected++;
            System.err.println("REJECTED_DUP_MEMBER: " + cn.name);
            return null;
        }

        byte[] outBytes;
        if (innerChanged && !codeChanged) {
            // Pure InnerClasses cleanup: ClassWriter(0) rebuilds clean constant pool
            // (purging dead GlStateManager Utf8s) while preserving exact bytecode & frames.
            ClassWriter cw = new ClassWriter(0);
            cn.accept(cw);
            outBytes = cw.toByteArray();
        } else {
            // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            outBytes = cw.toByteArray();
        }

        if (!verifyClassBytes(cn.name, outBytes)) {
            st.rejected++;
            System.err.println("REJECTED_VERIFY: " + cn.name);
            return null;
        }
        return outBytes;
    }

    private static boolean hasAnnotation(ClassNode cn, String desc) {
        if (cn.invisibleAnnotations != null) {
            for (AnnotationNode a : cn.invisibleAnnotations) if (desc.equals(a.desc)) return true;
        }
        if (cn.visibleAnnotations != null) {
            for (AnnotationNode a : cn.visibleAnnotations) if (desc.equals(a.desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) if (f.name.equals(name) && f.desc.equals(desc)) return true;
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return true;
        return false;
    }

    private static boolean checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + "\0" + f.desc)) return false;
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + "\0" + m.desc)) return false;
        }
        return true;
    }

    private static boolean verifyClassBytes(String name, byte[] bytes) {
        try {
            ClassReader cr = new ClassReader(bytes);
            if ((cr.readShort(6) & 0xFFFF) > MAX_MAJOR) return false;
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
            ClassNode checkCn = new ClassNode(ASM9);
            cr.accept(checkCn, 0);
            if (!checkNoDuplicateMembers(checkCn)) return false;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            for (MethodNode m : checkCn.methods) {
                if (m.instructions != null && m.instructions.size() > 0) {
                    analyzer.analyze(checkCn.name, m);
                }
            }
            return true;
        } catch (Throwable t) {
            System.err.println("VERIFY_ERR in " + name + ": " + t.getClass().getSimpleName() + ": " + t.getMessage());
            return false;
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    // ==================== Pass 1A-0: AdAstra FlagUrlTexture VerifyError Fix ====================
    private static boolean patchFlagUrlTextureFrame(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "lambda$load$4", "()V");
        if (m == null || m.tryCatchBlocks == null || m.tryCatchBlocks.isEmpty()) return false;
        Set<LabelNode> handlerLabels = new HashSet<>();
        for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
            if ("java/io/IOException".equals(tcb.type) || "java/lang/InterruptedException".equals(tcb.type)) {
                handlerLabels.add(tcb.handler);
            }
        }
        if (handlerLabels.isEmpty()) return false;
        boolean changed = false;
        for (LabelNode hl : handlerLabels) {
            for (AbstractInsnNode cur = hl.getNext(); cur != null; cur = cur.getNext()) {
                if (cur instanceof FrameNode fn) {
                    if (fn.stack != null && fn.stack.size() == 1 && "java/lang/Object".equals(fn.stack.get(0))) {
                        fn.stack.set(0, "java/lang/Exception");
                        changed = true;
                        st.verifyFix++;
                    }
                    break;
                }
                if (cur.getOpcode() >= 0) break;
            }
        }
        return changed;
    }

    // ==================== Pass 1A: AdAstra Stale InnerClasses ====================
    private static boolean cleanAdAstraInnerClasses(ClassNode cn, Stats st) {
        if (cn.innerClasses == null || cn.innerClasses.isEmpty()) return false;
        boolean changed = false;
        Iterator<InnerClassNode> it = cn.innerClasses.iterator();
        while (it.hasNext()) {
            InnerClassNode ic = it.next();
            if ("com/mojang/blaze3d/platform/GlStateManager".equals(ic.outerName)) {
                if (ic.name != null && ic.name.startsWith("earth/terrarium/adastra/compat264/ClientCompat$")) {
                    ic.outerName = "earth/terrarium/adastra/compat264/ClientCompat";
                } else {
                    it.remove();
                }
                changed = true;
                st.innerCleaned++;
            } else if ("net/neoforged/neoforge/client/event/RenderGuiEvent".equals(ic.outerName)
                    && ic.name != null && ic.name.startsWith("earth/terrarium/adastra/compat264/ClientCompat$")) {
                ic.outerName = "earth/terrarium/adastra/compat264/ClientCompat";
                changed = true;
                st.innerCleaned++;
            } else if ("net/minecraft/world/entity/npc/VillagerTrades".equals(ic.outerName)
                    && ic.name != null && ic.name.startsWith("earth/terrarium/adastra/compat264/MiscCompat$")) {
                ic.outerName = "earth/terrarium/adastra/compat264/MiscCompat";
                changed = true;
                st.innerCleaned++;
            } else if ("net/minecraft/util/FastColor".equals(ic.outerName)
                    || "net/minecraft/util/random/WeightedEntry".equals(ic.outerName)
                    || "net/neoforged/fml/common/EventBusSubscriber$Bus".equals(ic.name)
                    || "net/minecraft/world/level/GameRules$Key".equals(ic.name)
                    || "net/minecraft/world/level/portal/DimensionTransition$PostDimensionTransition".equals(ic.name)) {
                it.remove();
                changed = true;
                st.innerCleaned++;
            }
        }
        return changed;
    }

    // ==================== Pass 1B: AdAstra FloodFill3D.run ====================
    private static boolean patchFloodFill3D(ClassNode cn, Stats st) {
        if (hasField(cn, "oalgo$s50FloodFill", "Z")) return false;
        String runDesc = "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ILearth/terrarium/adastra/common/utils/floodfill/FloodFill3D$SolidBlockPredicate;Z)Ljava/util/Set;";
        MethodNode m = findMethod(cn, "run", runDesc);
        if (m == null) return false;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();

        String lvl = "net/minecraft/world/level/Level";
        String bp = "net/minecraft/core/BlockPos";
        String mbp = "net/minecraft/core/BlockPos$MutableBlockPos";
        String pred = "earth/terrarium/adastra/common/utils/floodfill/FloodFill3D$SolidBlockPredicate";
        String lset = "it/unimi/dsi/fastutil/longs/LongSet";
        String lq = "it/unimi/dsi/fastutil/longs/LongArrayFIFOQueue";
        String lit = "it/unimi/dsi/fastutil/longs/LongIterator";
        String dir = "net/minecraft/core/Direction";
        String dirArr = "[Lnet/minecraft/core/Direction;";

        InsnList il = m.instructions;
        LabelNode lUnordered = new LabelNode();
        LabelNode lAfterVisited = new LabelNode();
        LabelNode lWhileHead = new LabelNode();
        LabelNode lDirHead = new LabelNode();
        LabelNode lDirNext = new LabelNode();
        LabelNode lWhileEnd = new LabelNode();
        LabelNode lHashSet = new LabelNode();
        LabelNode lAfterResult = new LabelNode();
        LabelNode lIterHead = new LabelNode();
        LabelNode lIterEnd = new LabelNode();

        // Profiler.get().push("adastra-floodfill");
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/profiling/Profiler", "get", "()Lnet/minecraft/util/profiling/ProfilerFiller;", false));
        il.add(new LdcInsnNode("adastra-floodfill"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/profiling/ProfilerFiller", "push", "(Ljava/lang/String;)V", true));

        // LongSet visited = ordered ? new LongLinkedOpenHashSet(limit) : new LongOpenHashSet(limit);
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFEQ, lUnordered));
        il.add(new TypeInsnNode(NEW, "it/unimi/dsi/fastutil/longs/LongLinkedOpenHashSet"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, "it/unimi/dsi/fastutil/longs/LongLinkedOpenHashSet", "<init>", "(I)V", false));
        il.add(new JumpInsnNode(GOTO, lAfterVisited));

        il.add(lUnordered);
        il.add(new FrameNode(F_FULL, 5, new Object[]{lvl, bp, INTEGER, pred, INTEGER}, 0, new Object[]{}));
        il.add(new TypeInsnNode(NEW, "it/unimi/dsi/fastutil/longs/LongOpenHashSet"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, "it/unimi/dsi/fastutil/longs/LongOpenHashSet", "<init>", "(I)V", false));

        il.add(lAfterVisited);
        il.add(new FrameNode(F_FULL, 5, new Object[]{lvl, bp, INTEGER, pred, INTEGER}, 1, new Object[]{lset}));
        il.add(new VarInsnNode(ASTORE, 5));

        // LongArrayFIFOQueue queue = new LongArrayFIFOQueue(limit);
        il.add(new TypeInsnNode(NEW, lq));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, lq, "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "asLong", "()J", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lq, "enqueue", "(J)V", false));

        // Hoist ONE MutableBlockPos outside the BFS loop (slot 7)
        il.add(new TypeInsnNode(NEW, mbp));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, mbp, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 7));

        // while (!queue.isEmpty() && visited.size() < limit)
        il.add(lWhileHead);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lq, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lWhileEnd));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lset, "size", "()I", true));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lWhileEnd));

        // long posLong = queue.dequeueLong(); if (!visited.add(posLong)) continue;
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lq, "dequeueLong", "()J", false));
        il.add(new VarInsnNode(LSTORE, 8));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(LLOAD, 8));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lset, "add", "(J)Z", true));
        il.add(new JumpInsnNode(IFEQ, lWhileHead));

        // for (Direction d : DIRECTIONS)
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "DIRECTIONS", dirArr));
        il.add(new VarInsnNode(ASTORE, 10));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 12));

        il.add(lDirHead);
        il.add(new FrameNode(F_FULL, 12, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp, LONG, dirArr, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IF_ICMPGE, lWhileHead));

        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 13));

        // mutable.set(posLong).move(d);
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(LLOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mbp, "set", "(J)L" + mbp + ";", false));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mbp, "move", "(L" + dir + ";)L" + mbp + ";", false));
        il.add(new InsnNode(POP));

        // long nextLong = mutable.asLong(); (computed ONCE!)
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mbp, "asLong", "()J", false));
        il.add(new VarInsnNode(LSTORE, 14));

        // if (!visited.contains(nextLong) && level.isLoaded(mutable))
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(LLOAD, 14));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lset, "contains", "(J)Z", true));
        il.add(new JumpInsnNode(IFNE, lDirNext));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "isLoaded", "(L" + bp + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lDirNext));

        // BlockState st = level.getBlockState(mutable); if (pred.test(...)) queue.enqueue(nextLong);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockState", "(L" + bp + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(ASTORE, 16));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEINTERFACE, pred, "test", "(L" + lvl + ";L" + bp + ";Lnet/minecraft/world/level/block/state/BlockState;L" + lset + ";L" + lq + ";L" + dir + ";)Z", true));
        il.add(new JumpInsnNode(IFEQ, lDirNext));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(LLOAD, 14));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lq, "enqueue", "(J)V", false));

        il.add(lDirNext);
        il.add(new FrameNode(F_FULL, 12, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp, LONG, dirArr, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(GOTO, lDirHead));

        // Build Set<BlockPos> using unboxed LongIterator.nextLong()!
        il.add(lWhileEnd);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new JumpInsnNode(IFEQ, lHashSet));
        il.add(new TypeInsnNode(NEW, "java/util/LinkedHashSet"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lset, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "(I)V", false));
        il.add(new JumpInsnNode(GOTO, lAfterResult));

        il.add(lHashSet);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp}, 0, new Object[]{}));
        il.add(new TypeInsnNode(NEW, "java/util/HashSet"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lset, "size", "()I", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashSet", "<init>", "(I)V", false));

        il.add(lAfterResult);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp}, 1, new Object[]{"java/util/Set"}));
        il.add(new VarInsnNode(ASTORE, 8));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lset, "iterator", "()L" + lit + ";", true));
        il.add(new VarInsnNode(ASTORE, 9));

        il.add(lIterHead);
        il.add(new FrameNode(F_FULL, 10, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp, "java/util/Set", lit}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lit, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lIterEnd));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, lit, "nextLong", "()J", true));
        il.add(new MethodInsnNode(INVOKESTATIC, bp, "of", "(J)L" + bp + ";", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lIterHead));

        il.add(lIterEnd);
        il.add(new FrameNode(F_FULL, 10, new Object[]{lvl, bp, INTEGER, pred, INTEGER, lset, lq, mbp, "java/util/Set", lit}, 0, new Object[]{}));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/profiling/Profiler", "get", "()Lnet/minecraft/util/profiling/ProfilerFiller;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/profiling/ProfilerFiller", "pop", "()V", true));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ARETURN));

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$s50FloodFill", "Z", null, 1));
        st.floodFill++;
        return true;
    }

    // ==================== Pass 1C: AdAstra OverlayScreen.render ====================
    private static boolean patchOverlayScreen(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "render", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/client/DeltaTracker;)V");
        if (m == null) return false;
        boolean changed = false;
        AbstractInsnNode[] insns = m.instructions.toArray();
        for (int i = 0; i < insns.length; i++) {
            if (!(insns[i] instanceof LdcInsnNode ldc && "%.1f%%".equals(ldc.cst))) continue;
            // Match: LDC "%.1f%%"; ICONST_1; ANEWARRAY Object; DUP; ICONST_0; ...; Double.valueOf(D); AASTORE; String.format
            AbstractInsnNode n1 = nextReal(ldc);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            if (n1 == null || n1.getOpcode() != ICONST_1) continue;
            if (!(n2 instanceof TypeInsnNode ti && ti.getOpcode() == ANEWARRAY && "java/lang/Object".equals(ti.desc))) continue;
            if (n3 == null || n3.getOpcode() != DUP) continue;
            if (n4 == null || n4.getOpcode() != ICONST_0) continue;
            // Find Double.valueOf(D) -> AASTORE -> String.format within next 10 insns
            AbstractInsnNode cur = nextReal(n4);
            MethodInsnNode boxCall = null, fmtCall = null;
            AbstractInsnNode aastoreNode = null;
            for (int k = 0; k < 10 && cur != null; k++, cur = nextReal(cur)) {
                if (cur instanceof MethodInsnNode mi && "java/lang/Double".equals(mi.owner) && "valueOf".equals(mi.name) && "(D)Ljava/lang/Double;".equals(mi.desc)) {
                    AbstractInsnNode s1 = nextReal(mi);
                    AbstractInsnNode s2 = nextReal(s1);
                    if (s1 != null && s1.getOpcode() == AASTORE
                            && s2 instanceof MethodInsnNode mi2 && "java/lang/String".equals(mi2.owner) && "format".equals(mi2.name)
                            && "(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;".equals(mi2.desc)) {
                        boxCall = mi;
                        aastoreNode = s1;
                        fmtCall = mi2;
                        break;
                    }
                }
            }
            if (boxCall == null) continue;
            m.instructions.remove(ldc);
            m.instructions.remove(n1);
            m.instructions.remove(n2);
            m.instructions.remove(n3);
            m.instructions.remove(n4);
            m.instructions.remove(boxCall);
            m.instructions.remove(aastoreNode);
            m.instructions.set(fmtCall, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$formatPercent1", "(D)Ljava/lang/String;", false));
            changed = true;
            st.overlayFmt++;
        }
        if (changed && !hasMethod(cn, "oalgo$formatPercent1", "(D)Ljava/lang/String;")) {
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$formatPercent1", "(D)Ljava/lang/String;", null, null);
            InsnList il = h.instructions;
            LabelNode lFinite = new LabelNode();
            LabelNode lNonNeg = new LabelNode();
            // if (!Double.isFinite(pct)) return String.format("%.1f%%", new Object[]{Double.valueOf(pct)});
            il.add(new VarInsnNode(DLOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
            il.add(new JumpInsnNode(IFNE, lFinite));
            il.add(new LdcInsnNode("%.1f%%"));
            il.add(new InsnNode(ICONST_1));
            il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(DLOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
            il.add(new InsnNode(AASTORE));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "format", "(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;", false));
            il.add(new InsnNode(ARETURN));

            il.add(lFinite);
            il.add(new FrameNode(F_FULL, 1, new Object[]{DOUBLE}, 0, new Object[]{}));
            // long tenths = Math.round(pct * 10.0);
            il.add(new VarInsnNode(DLOAD, 0));
            il.add(new LdcInsnNode(10.0d));
            il.add(new InsnNode(DMUL));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "round", "(D)J", false));
            il.add(new VarInsnNode(LSTORE, 2));

            // StringBuilder sb = new StringBuilder(8);
            il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
            il.add(new InsnNode(DUP));
            il.add(new IntInsnNode(BIPUSH, 8));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
            il.add(new VarInsnNode(ASTORE, 4));

            // if (tenths < 0L) { sb.append('-'); tenths = -tenths; }
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGE, lNonNeg));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new IntInsnNode(BIPUSH, '-'));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new InsnNode(LNEG));
            il.add(new VarInsnNode(LSTORE, 2));

            il.add(lNonNeg);
            il.add(new FrameNode(F_FULL, 3, new Object[]{DOUBLE, LONG, "java/lang/StringBuilder"}, 0, new Object[]{}));
            // return sb.append(tenths / 10L).append('.').append((char)('0' + (int)(tenths % 10L))).append('%').toString();
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new LdcInsnNode(10L));
            il.add(new InsnNode(LDIV));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(J)Ljava/lang/StringBuilder;", false));
            il.add(new IntInsnNode(BIPUSH, '.'));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new IntInsnNode(BIPUSH, '0'));
            il.add(new VarInsnNode(LLOAD, 2));
            il.add(new LdcInsnNode(10L));
            il.add(new InsnNode(LREM));
            il.add(new InsnNode(L2I));
            il.add(new InsnNode(IADD));
            il.add(new InsnNode(I2C));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new IntInsnNode(BIPUSH, '%'));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return changed;
    }

    // ==================== Pass 1D: OxygenDistributor & GravityNormalizer Streams ====================
    private static boolean patchOxygenDistributor(ClassNode cn, Stats st) {
        boolean changed = patchBlockPosLongArrayUpdateTag(cn, st);
        MethodNode m = findMethod(cn, "tickOxygen", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        if (m == null) return changed;
        // Match BCI 200-240: ALOAD 5; stream; LCONST_1; skip; findFirst; ALOAD 5; stream; findFirst; ACONST_NULL; orElse; CHECKCAST BlockPos; orElse; CHECKCAST BlockPos
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);
            AbstractInsnNode n6 = nextReal(n5);
            AbstractInsnNode n7 = nextReal(n6);
            AbstractInsnNode n8 = nextReal(n7);
            AbstractInsnNode n9 = nextReal(n8);
            AbstractInsnNode n10 = nextReal(n9);
            AbstractInsnNode n11 = nextReal(n10);
            if (n1 != null && n1.getOpcode() == LCONST_1
                    && n2 instanceof MethodInsnNode m2 && "skip".equals(m2.name)
                    && n3 instanceof MethodInsnNode m3 && "findFirst".equals(m3.name)
                    && n4 instanceof VarInsnNode v4 && v4.getOpcode() == ALOAD
                    && n5 instanceof MethodInsnNode m5 && "stream".equals(m5.name)
                    && n6 instanceof MethodInsnNode m6 && "findFirst".equals(m6.name)
                    && n7 != null && n7.getOpcode() == ACONST_NULL
                    && n8 instanceof MethodInsnNode m8 && "orElse".equals(m8.name)
                    && n9 instanceof TypeInsnNode t9 && t9.getOpcode() == CHECKCAST && "net/minecraft/core/BlockPos".equals(t9.desc)
                    && n10 instanceof MethodInsnNode m10 && "orElse".equals(m10.name)
                    && n11 instanceof TypeInsnNode t11 && t11.getOpcode() == CHECKCAST && "net/minecraft/core/BlockPos".equals(t11.desc)) {
                for (AbstractInsnNode rem : new AbstractInsnNode[]{n1, n2, n3, n4, n5, n6, n7, n8, n9, n10, n11}) {
                    m.instructions.remove(rem);
                }
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$secondOrFirst", "(Ljava/util/Set;)Lnet/minecraft/core/BlockPos;", false));
                if (!hasMethod(cn, "oalgo$secondOrFirst", "(Ljava/util/Set;)Lnet/minecraft/core/BlockPos;")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$secondOrFirst", "(Ljava/util/Set;)Lnet/minecraft/core/BlockPos;", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHas1 = new LabelNode();
                    LabelNode lHas2 = new LabelNode();
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
                    il.add(new VarInsnNode(ASTORE, 1));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    il.add(new JumpInsnNode(IFNE, lHas1));
                    il.add(new InsnNode(ACONST_NULL));
                    il.add(new InsnNode(ARETURN));
                    il.add(lHas1);
                    il.add(new FrameNode(F_FULL, 2, new Object[]{"java/util/Set", "java/util/Iterator"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/BlockPos"));
                    il.add(new VarInsnNode(ASTORE, 2));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    il.add(new JumpInsnNode(IFNE, lHas2));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new InsnNode(ARETURN));
                    il.add(lHas2);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/Set", "java/util/Iterator", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/BlockPos"));
                    il.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                }
                changed = true;
                st.adastraStream++;
                break;
            }
        }
        return changed;
    }

    private static boolean patchBlockPosLongArrayUpdateTag(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "getUpdateTag", "(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/nbt/CompoundTag;");
        if (m == null) return false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            if (n1 instanceof InvokeDynamicInsnNode idy && "applyAsLong".equals(idy.name)
                    && n2 instanceof MethodInsnNode m2 && "mapToLong".equals(m2.name)
                    && n3 instanceof MethodInsnNode m3 && "toArray".equals(m3.name) && "()[J".equals(m3.desc)) {
                m.instructions.remove(n1);
                m.instructions.remove(n2);
                m.instructions.remove(n3);
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$toLongArray", "(Ljava/util/Set;)[J", false));
                if (!hasMethod(cn, "oalgo$toLongArray", "(Ljava/util/Set;)[J")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$toLongArray", "(Ljava/util/Set;)[J", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
                    il.add(new IntInsnNode(NEWARRAY, T_LONG));
                    il.add(new VarInsnNode(ASTORE, 1));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 2));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
                    il.add(new VarInsnNode(ASTORE, 3));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "[J", INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 3));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    il.add(new JumpInsnNode(IFEQ, lEnd));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new InsnNode(ARRAYLENGTH));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new IincInsnNode(2, 1));
                    il.add(new VarInsnNode(ALOAD, 3));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/BlockPos"));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "asLong", "()J", false));
                    il.add(new InsnNode(LASTORE));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "[J", INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                }
                st.adastraStream++;
                return true;
            }
        }
        return false;
    }

    // ==================== Pass 2A: Draconic P0 InventoryUtils.consumeItem NPE Fix ====================
    private static boolean patchCclConsumeItem(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "consumeItem", "(Lnet/minecraft/world/Container;I)V");
        if (m == null) return false;
        // Check if already null-guarded (IFNULL or IFNONNULL after getCraftingRemainder)
        boolean foundUnchecked = false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "getCraftingRemainder".equals(mi.name)
                    && "()Lnet/minecraft/world/item/ItemStackTemplate;".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof MethodInsnNode mi2 && "create".equals(mi2.name)
                        && "net/minecraft/world/item/ItemStackTemplate".equals(mi2.owner)) {
                    foundUnchecked = true;
                    break;
                }
            }
        }
        if (!foundUnchecked) return false;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();

        InsnList il = m.instructions;
        LabelNode lRemove = new LabelNode();
        String cont = "net/minecraft/world/Container";
        String stack = "net/minecraft/world/item/ItemStack";
        String tmpl = "net/minecraft/world/item/ItemStackTemplate";

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, cont, "getItem", "(I)L" + stack + ";", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, stack, "getCraftingRemainder", "()L" + tmpl + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lRemove));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, tmpl, "create", "()L" + stack + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, stack, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lRemove));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, cont, "setItem", "(IL" + stack + ";)V", true));
        il.add(new InsnNode(RETURN));

        il.add(lRemove);
        il.add(new FrameNode(F_FULL, 4, new Object[]{cont, INTEGER, stack, tmpl}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, cont, "removeItem", "(II)L" + stack + ";", true));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));

        st.consumeItemFix++;
        return true;
    }

    // ==================== Pass 2B: Draconic P0 IItemHandler Interface Transaction.openRoot ====================
    private static boolean patchIItemHandlerTx(ClassNode cn, Stats st) {
        String tx = "net/neoforged/neoforge/transfer/transaction/Transaction";
        String txCtx = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
        boolean changed = false;
        for (MethodNode m : cn.methods) {
            if (!"insertItem".equals(m.name) && !"extractItem".equals(m.name)) continue;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && tx.equals(mi.owner) && "openRoot".equals(mi.name) && ("()L" + tx + ";").equals(mi.desc)) {
                    m.instructions.insertBefore(mi, new MethodInsnNode(INVOKESTATIC, tx, "getCurrentOpenedTransaction", "()L" + txCtx + ";", false));
                    m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, tx, "open", "(L" + txCtx + ";)L" + tx + ";", false));
                    changed = true;
                    st.iitemHandlerTx++;
                }
            }
        }
        return changed;
    }

    // ==================== Pass 2C: Draconic P1 Magnet.updateMagnet Bug Fix + Inhibitor Loop ====================
    private static boolean patchDraconicMagnet(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "updateMagnet", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/entity/Entity;)V");
        if (m == null) return false;
        boolean changed = false;

        // 1. Bug fix: item.getOwner().equals(entity.getUUID()) -> item.getOwner().getUUID().equals(entity.getUUID())
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "net/minecraft/world/entity/item/ItemEntity".equals(mi.owner)
                    && "getOwner".equals(mi.name) && "()Lnet/minecraft/world/entity/Entity;".equals(mi.desc))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD
                    && n2 instanceof MethodInsnNode m2 && "getUUID".equals(m2.name) && "()Ljava/util/UUID;".equals(m2.desc)
                    && n3 instanceof MethodInsnNode m3 && "net/minecraft/world/entity/Entity".equals(m3.owner)
                    && "equals".equals(m3.name) && "(Ljava/lang/Object;)Z".equals(m3.desc)) {
                m.instructions.insert(mi, new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getUUID", "()Ljava/util/UUID;", false));
                m3.owner = "java/util/UUID";
                changed = true;
                st.magnetFix++;
                break;
            }
        }

        // 2. Perf: replace 11x11x11 BlockPos.betweenClosed + 1331x DeferredHolder.get() loop with helper
        if (!hasMethod(cn, "oalgo$hasDislocationInhibitor", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z")) {
            AbstractInsnNode startNode = null;
            AbstractInsnNode endNode = null; // exclusive: stops right before `iload 12; ifeq ...`
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/core/BlockPos".equals(mi.owner) && "betweenClosed".equals(mi.name)) {
                    // Walk backward to `iconst_0; istore 12`
                    AbstractInsnNode b = prevReal(mi);
                    for (int k = 0; k < 16 && b != null; k++, b = prevReal(b)) {
                        if (b instanceof VarInsnNode vs && vs.getOpcode() == ISTORE && vs.var == 12) {
                            AbstractInsnNode p = prevReal(vs);
                            if (p != null && p.getOpcode() == ICONST_0) {
                                startNode = p;
                                break;
                            }
                        }
                    }
                    // Walk forward to `iload 12` followed by `ifeq`
                    AbstractInsnNode f = nextReal(mi);
                    for (int k = 0; k < 45 && f != null; k++, f = nextReal(f)) {
                        if (f instanceof VarInsnNode vl && vl.getOpcode() == ILOAD && vl.var == 12) {
                            AbstractInsnNode nf = nextReal(vl);
                            if (nf instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                                endNode = vl;
                                break;
                            }
                        }
                    }
                    break;
                }
            }
            if (startNode != null && endNode != null) {
                // Collect internal labels and check no external jump targets them
                Set<LabelNode> internalLabels = new HashSet<>();
                List<AbstractInsnNode> toRemove = new ArrayList<>();
                for (AbstractInsnNode cur = startNode; cur != null && cur != endNode; cur = cur.getNext()) {
                    toRemove.add(cur);
                    if (cur instanceof LabelNode ln) internalLabels.add(ln);
                }
                // Check if endNode's immediate preceding label is the break target (that's fine, we keep nothing jumping to internalLabels)
                Set<AbstractInsnNode> removeSet = new HashSet<>(toRemove);
                boolean safe = true;
                for (AbstractInsnNode cur : m.instructions.toArray()) {
                    if (removeSet.contains(cur)) continue;
                    if (cur instanceof JumpInsnNode ji && internalLabels.contains(ji.label)) {
                        safe = false; break;
                    }
                }
                if (safe) {
                    // Check if a FrameNode right at endNode needs preserving? endNode is jumped to by internal break/loop-end ONLY;
                    // removing all frames inside toRemove (which are only for the internal loop) leaves the surrounding method frames intact!
                    // Keep any LabelNode immediately before endNode? No, if external code doesn't jump to it, removing it cleanly removes the loop frame too!
                    // Wait: what if `iload 12` had a FrameNode right before it (belonging to internal loop exit)? It IS in toRemove (since cur != endNode stops at iload 12), so it gets removed cleanly!
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 4));
                    rep.add(new VarInsnNode(ALOAD, 11));
                    rep.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$hasDislocationInhibitor", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
                    rep.add(new VarInsnNode(ISTORE, 12));
                    m.instructions.insertBefore(startNode, rep);
                    for (AbstractInsnNode rem : toRemove) {
                        if (!(rem instanceof LineNumberNode)) m.instructions.remove(rem);
                    }
                    cn.methods.add(buildDislocationInhibitorHelper());
                    changed = true;
                    st.magnetFix++;
                }
            }
        }
        return changed;
    }

    private static MethodNode buildDislocationInhibitorHelper() {
        String lvl = "net/minecraft/world/level/Level";
        String bp = "net/minecraft/core/BlockPos";
        String mbp = "net/minecraft/core/BlockPos$MutableBlockPos";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$hasDislocationInhibitor", "(L" + lvl + ";L" + bp + ";)Z", null, null);
        InsnList il = h.instructions;
        // Block inhib = (Block) DEContent.DISLOCATION_INHIBITOR.get();
        il.add(new FieldInsnNode(GETSTATIC, "com/brandon3055/draconicevolution/init/DEContent", "DISLOCATION_INHIBITOR", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 2));

        // int cx = pos.getX(), cy = pos.getY(), cz = pos.getZ();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getX", "()I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getY", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bp, "getZ", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5));

        // MutableBlockPos m = new MutableBlockPos();
        il.add(new TypeInsnNode(NEW, mbp));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, mbp, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 6));

        LabelNode lXHead = new LabelNode();
        LabelNode lXEnd = new LabelNode();
        LabelNode lYHead = new LabelNode();
        LabelNode lYEnd = new LabelNode();
        LabelNode lZHead = new LabelNode();
        LabelNode lZEnd = new LabelNode();

        il.add(new IntInsnNode(BIPUSH, -5));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(lXHead);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(ICONST_5));
        il.add(new JumpInsnNode(IF_ICMPGT, lXEnd));

        il.add(new IntInsnNode(BIPUSH, -5));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(lYHead);
        il.add(new FrameNode(F_FULL, 9, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(ICONST_5));
        il.add(new JumpInsnNode(IF_ICMPGT, lYEnd));

        il.add(new IntInsnNode(BIPUSH, -5));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(lZHead);
        il.add(new FrameNode(F_FULL, 10, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(ICONST_5));
        il.add(new JumpInsnNode(IF_ICMPGT, lZEnd));

        // m.set(cx + dx, cy + dy, cz + dz);
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mbp, "set", "(III)L" + mbp + ";", false));
        il.add(new InsnNode(POP));

        // if (level.getBlockState(m).getBlock() == inhib) return true;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockState", "(L" + bp + ";)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        il.add(new VarInsnNode(ALOAD, 2));
        LabelNode lZCont = new LabelNode();
        il.add(new JumpInsnNode(IF_ACMPNE, lZCont));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lZCont);
        il.add(new FrameNode(F_FULL, 10, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lZHead));

        il.add(lZEnd);
        il.add(new FrameNode(F_FULL, 9, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(GOTO, lYHead));

        il.add(lYEnd);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lXHead));

        il.add(lXEnd);
        il.add(new FrameNode(F_FULL, 8, new Object[]{lvl, bp, "java/lang/Object", INTEGER, INTEGER, INTEGER, mbp, INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return h;
    }

    // ==================== Pass 2D / 5A: WeakHashMap -> Collections.synchronizedMap ====================
    private static boolean patchWeakHashMapSync(ClassNode cn, String fieldName, Stats st) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) return false;
        for (AbstractInsnNode n : clinit.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC && cn.name.equals(fi.owner)
                    && fieldName.equals(fi.name) && "Ljava/util/Map;".equals(fi.desc)) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof MethodInsnNode mi && "java/util/WeakHashMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                    clinit.instructions.insertBefore(fi, new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                    st.concurrencyFix++;
                    return true;
                }
            }
        }
        return false;
    }

    // ==================== Pass 2E: Draconic InputSync WeakHashMap<UUID,Boolean> -> ConcurrentHashMap ====================
    private static boolean patchInputSync(ClassNode cn, Stats st) {
        FieldNode f = null;
        for (FieldNode fn : cn.fields) {
            if ("SPRINT_STATE".equals(fn.name) && "Ljava/util/WeakHashMap;".equals(fn.desc)) {
                f = fn; break;
            }
        }
        if (f == null) return false;
        String chm = "java/util/concurrent/ConcurrentHashMap";
        f.desc = "L" + chm + ";";
        if (f.signature != null) f.signature = f.signature.replace("java/util/WeakHashMap", chm);

        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof TypeInsnNode ti && "java/util/WeakHashMap".equals(ti.desc)) {
                    ti.desc = chm;
                } else if (n instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "SPRINT_STATE".equals(fi.name)) {
                    fi.desc = "L" + chm + ";";
                } else if (n instanceof MethodInsnNode mi && "java/util/WeakHashMap".equals(mi.owner)) {
                    mi.owner = chm;
                }
            }
        }
        st.concurrencyFix++;
        return true;
    }

    // ==================== Pass 2F: Draconic DEEventHandler.deSpawnedMobs Synchronized ====================
    private static boolean patchDeEventHandlerMap(ClassNode cn, Stats st) {
        FieldNode f = null;
        for (FieldNode fn : cn.fields) {
            if ("deSpawnedMobs".equals(fn.name) && "Ljava/util/WeakHashMap;".equals(fn.desc)) {
                f = fn; break;
            }
        }
        if (f == null) return false;
        f.desc = "Ljava/util/Map;";
        if (f.signature != null) f.signature = f.signature.replace("java/util/WeakHashMap", "java/util/Map");

        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "deSpawnedMobs".equals(fi.name)) {
                    fi.desc = "Ljava/util/Map;";
                    if (fi.getOpcode() == PUTSTATIC) {
                        m.instructions.insertBefore(fi, new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "synchronizedMap", "(Ljava/util/Map;)Ljava/util/Map;", false));
                    }
                } else if (n instanceof MethodInsnNode mi && "java/util/WeakHashMap".equals(mi.owner) && !"<init>".equals(mi.name)) {
                    mi.setOpcode(INVOKEINTERFACE);
                    mi.owner = "java/util/Map";
                    mi.itf = true;
                }
            }
        }
        st.concurrencyFix++;
        return true;
    }

    // ==================== Pass 2G: Draconic ChaosIslandFeature + EndIslandDensityFunctionMixin (JFR 2.06% worldgen) ====================
    private static boolean patchChaosIslandHelper(ClassNode cn, Stats st) {
        String desc = "(IILorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
        if (hasMethod(cn, "oalgo$applyHeightOverride", desc)) return false;

        MethodNode h = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, "oalgo$applyHeightOverride", desc, null, null);
        InsnList il = h.instructions;
        String cir = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
        LabelNode lRet = new LabelNode();
        LabelNode lCheckZeroZ = new LabelNode();
        LabelNode lNotOrigin = new LabelNode();
        LabelNode lCheckBlend = new LabelNode();

        // if (!DEConfig.chaosIslandEnabled) return;
        il.add(new FieldInsnNode(GETSTATIC, "com/brandon3055/draconicevolution/DEConfig", "chaosIslandEnabled", "Z"));
        il.add(new JumpInsnNode(IFEQ, lRet));

        // int cx = pX / 2; int cz = pZ / 2;
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(IDIV));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(IDIV));
        il.add(new VarInsnNode(ISTORE, 4));

        // int sep = DEConfig.chaosIslandSeparation;
        il.add(new FieldInsnNode(GETSTATIC, "com/brandon3055/draconicevolution/DEConfig", "chaosIslandSeparation", "I"));
        il.add(new VarInsnNode(ISTORE, 5));

        // int sx = MathUtils.getNearestMultiple(cx * 16, sep) / 16;
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/brandon3055/brandonscore/utils/MathUtils", "getNearestMultiple", "(II)I", false));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new InsnNode(IDIV));
        il.add(new VarInsnNode(ISTORE, 6));

        // int dx = cx - sx; if (dx >= 56 || dx <= -56) return;  (FAST EARLY EXIT BEFORE EVEN COMPUTING sz!)
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new IntInsnNode(BIPUSH, 56));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new IntInsnNode(BIPUSH, -56));
        il.add(new JumpInsnNode(IF_ICMPLE, lRet));

        // int sz = MathUtils.getNearestMultiple(cz * 16, sep) / 16;
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/brandon3055/brandonscore/utils/MathUtils", "getNearestMultiple", "(II)I", false));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new InsnNode(IDIV));
        il.add(new VarInsnNode(ISTORE, 8));

        // if (sx == 0 && sz == 0) return;
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new JumpInsnNode(IFNE, lNotOrigin));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IFEQ, lRet));

        il.add(lNotOrigin);
        il.add(new FrameNode(F_FULL, 9, new Object[]{INTEGER, INTEGER, cir, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        // int dz = cz - sz; if (dz >= 56 || dz <= -56) return;
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new IntInsnNode(BIPUSH, 56));
        il.add(new JumpInsnNode(IF_ICMPGE, lRet));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new IntInsnNode(BIPUSH, -56));
        il.add(new JumpInsnNode(IF_ICMPLE, lRet));

        // double distSq = (double)(((dx << 4) * (dx << 4)) + ((dz << 4) * (dz << 4)));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(ISHL));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(IMUL));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(I2D));
        il.add(new VarInsnNode(DSTORE, 10));

        // if (distSq < 589824.0) { cir.setReturnValue(Float.valueOf(-100.0f)); return; }
        il.add(new VarInsnNode(DLOAD, 10));
        il.add(new LdcInsnNode(589824.0d));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGE, lCheckBlend));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new LdcInsnNode(-100.0f));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cir, "setReturnValue", "(Ljava/lang/Object;)V", false));
        il.add(new InsnNode(RETURN));

        // if (distSq < 802816.0) { cir.setReturnValue(Float.valueOf((float) MathHelper.map(MathHelper.sqrt(distSq) - 768.0f, 0.0, 128.0, -100.0, cir.getReturnValue().floatValue()))); }
        il.add(lCheckBlend);
        il.add(new FrameNode(F_FULL, 11, new Object[]{INTEGER, INTEGER, cir, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, DOUBLE}, 0, new Object[]{}));
        il.add(new VarInsnNode(DLOAD, 10));
        il.add(new LdcInsnNode(802816.0d));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGE, lRet));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(DLOAD, 10));
        il.add(new MethodInsnNode(INVOKESTATIC, "codechicken/lib/math/MathHelper", "sqrt", "(D)F", false));
        il.add(new LdcInsnNode(768.0f));
        il.add(new InsnNode(FSUB));
        il.add(new InsnNode(F2D));
        il.add(new InsnNode(DCONST_0));
        il.add(new LdcInsnNode(128.0d));
        il.add(new LdcInsnNode(-100.0d));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cir, "getReturnValue", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new InsnNode(F2D));
        il.add(new MethodInsnNode(INVOKESTATIC, "codechicken/lib/math/MathHelper", "map", "(DDDDD)D", false));
        il.add(new InsnNode(D2F));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cir, "setReturnValue", "(Ljava/lang/Object;)V", false));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 3, new Object[]{INTEGER, INTEGER, cir}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));

        cn.methods.add(h);
        st.chaosFastPath++;
        return true;
    }

    private static boolean patchEndIslandMixin(ClassNode cn, Stats st) {
        String mDesc = "(Lnet/minecraft/world/level/levelgen/synth/SimplexNoise;IILorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
        MethodNode m = findMethod(cn, "getHeightValue", mDesc);
        if (m == null) return false;
        // Idempotent check
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "oalgo$applyHeightOverride".equals(mi.name)) return false;
        }
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();

        InsnList il = m.instructions;
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/brandon3055/draconicevolution/world/ChaosIslandFeature",
            "oalgo$applyHeightOverride", "(IILorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V", false));
        il.add(new InsnNode(RETURN));
        st.chaosFastPath++;
        return true;
    }

    // ==================== Pass 2H: Draconic EntityAttributeHandler.updateEntity ====================
    private static boolean patchEntityAttributeHandler(ClassNode cn, Stats st) {
        if (hasField(cn, "oalgo$s50AttrOpt", "Z")) return false;
        String uDesc = "(Lnet/minecraft/world/entity/LivingEntity;Ljava/lang/Object;)V";
        MethodNode m = findMethod(cn, "updateEntity", uDesc);
        if (m == null) return false;

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();

        String self = cn.name;
        String le = "net/minecraft/world/entity/LivingEntity";
        String idCls = "net/minecraft/resources/Identifier";
        String adCls = "com/brandon3055/draconicevolution/handlers/EntityAttributeHandler$AttribData";
        String amCls = "net/minecraft/world/entity/ai/attributes/AttributeModifier";
        String aiCls = "net/minecraft/world/entity/ai/attributes/AttributeInstance";

        InsnList il = m.instructions;
        LabelNode lHead = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lHasMod = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, self, "modifiers", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(lHead);
        il.add(new FrameNode(F_FULL, 4, new Object[]{self, le, "java/lang/Object", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(ASTORE, 4));

        // Identifier id = (Identifier) e.getKey();
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, idCls));
        il.add(new VarInsnNode(ASTORE, 5));

        // AttribData ad = (AttribData) e.getValue();
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, adCls));
        il.add(new VarInsnNode(ASTORE, 6));

        // AttributeModifier mod = (AttributeModifier) ad.modifierFunc().apply(entity, data);
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, adCls, "modifierFunc", "()Ljava/util/function/BiFunction;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/BiFunction", "apply", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, amCls));
        il.add(new VarInsnNode(ASTORE, 7));

        // AttributeInstance inst = entity.getAttribute((Holder) ad.attribute().get());
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, adCls, "attribute", "()Ljava/util/function/Supplier;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, le, "getAttribute", "(Lnet/minecraft/core/Holder;)L" + aiCls + ";", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new JumpInsnNode(IFNULL, lHead));

        // AttributeModifier existing = inst.getModifier(id);
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, aiCls, "getModifier", "(L" + idCls + ";)L" + amCls + ";", false));
        il.add(new VarInsnNode(ASTORE, 9));

        // if (mod == null) { if (existing != null) inst.removeModifier(id); continue; }
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNONNULL, lHasMod));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new JumpInsnNode(IFNULL, lHead));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, aiCls, "removeModifier", "(L" + idCls + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lHead));

        // mod != null: if (mod.equals(existing)) continue; if (existing != null) inst.removeModifier(id); inst.addTransientModifier(mod);
        il.add(lHasMod);
        il.add(new FrameNode(F_FULL, 10, new Object[]{self, le, "java/lang/Object", "java/util/Iterator", "java/util/Map$Entry", idCls, adCls, amCls, aiCls, amCls}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, amCls, "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lHead));
        LabelNode lAddMod = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new JumpInsnNode(IFNULL, lAddMod));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, aiCls, "removeModifier", "(L" + idCls + ";)Z", false));
        il.add(new InsnNode(POP));
        il.add(lAddMod);
        il.add(new FrameNode(F_FULL, 10, new Object[]{self, le, "java/lang/Object", "java/util/Iterator", "java/util/Map$Entry", idCls, adCls, amCls, aiCls, amCls}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, aiCls, "addTransientModifier", "(L" + amCls + ";)V", false));
        il.add(new JumpInsnNode(GOTO, lHead));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 4, new Object[]{self, le, "java/lang/Object", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$s50AttrOpt", "Z", null, 1));
        st.attrOpt++;
        return true;
    }

    // ==================== Pass 2I: Draconic IFusionRecipe.tickFusionState (3 Streams -> 0 Streams) ====================
    private static boolean patchIFusionRecipeStreams(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "tickFusionState", "(Lcom/brandon3055/draconicevolution/api/crafting/IFusionStateMachine;Lcom/brandon3055/draconicevolution/api/crafting/IFusionInventory;Lnet/minecraft/world/level/Level;)V");
        if (m == null) return false;
        boolean changed = false;
        String inj = "com/brandon3055/draconicevolution/api/crafting/IFusionInjector";

        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);

            // Stream 1: stream(); indy test; filter; lload 4; indy accept; forEach
            if (n1 instanceof InvokeDynamicInsnNode id1 && "test".equals(id1.name)
                    && n2 instanceof MethodInsnNode m2 && "filter".equals(m2.name)
                    && n3 instanceof VarInsnNode v3 && v3.getOpcode() == LLOAD
                    && n4 instanceof InvokeDynamicInsnNode id4 && "accept".equals(id4.name)
                    && n5 instanceof MethodInsnNode m5 && "forEach".equals(m5.name)) {
                int longVar = v3.var;
                for (AbstractInsnNode r : new AbstractInsnNode[]{n1, n2, n3, n4, n5}) m.instructions.remove(r);
                m.instructions.insertBefore(mi, new VarInsnNode(LLOAD, longVar));
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$initInjectorReqs", "(Ljava/util/List;J)V", true));
                if (!hasMethod(cn, "oalgo$initInjectorReqs", "(Ljava/util/List;J)V")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$initInjectorReqs", "(Ljava/util/List;J)V", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 3));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(ISTORE, 4));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", LONG, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new VarInsnNode(ILOAD, 4));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, inj));
                    il.add(new VarInsnNode(ASTORE, 5));
                    il.add(new VarInsnNode(ALOAD, 5));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, inj, "getInjectorStack", "()Lnet/minecraft/world/item/ItemStack;", true));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                    il.add(new JumpInsnNode(IFNE, lNext));
                    il.add(new VarInsnNode(ALOAD, 5));
                    il.add(new VarInsnNode(LLOAD, 1));
                    il.add(new VarInsnNode(LLOAD, 1));
                    il.add(new FieldInsnNode(GETSTATIC, "com/brandon3055/draconicevolution/DEConfig", "fusionChargeTime", "Ljava/util/List;"));
                    il.add(new VarInsnNode(ALOAD, 5));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, inj, "getInjectorTier", "()Lcom/brandon3055/brandonscore/api/TechLevel;", true));
                    il.add(new FieldInsnNode(GETFIELD, "com/brandon3055/brandonscore/api/TechLevel", "index", "I"));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
                    il.add(new InsnNode(I2L));
                    il.add(new InsnNode(LDIV));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, inj, "setEnergyRequirement", "(JJ)V", true));
                    il.add(lNext);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", LONG, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(3, 1));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", LONG, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new InsnNode(RETURN));
                    cn.methods.add(h);
                }
                changed = true;
                st.fusionStream++;
            }
            // Stream 2: stream(); indy applyAsLong; mapToLong; sum
            else if (n1 instanceof InvokeDynamicInsnNode id1 && "applyAsLong".equals(id1.name)
                    && n2 instanceof MethodInsnNode m2 && "mapToLong".equals(m2.name)
                    && n3 instanceof MethodInsnNode m3 && "sum".equals(m3.name) && "()J".equals(m3.desc)) {
                for (AbstractInsnNode r : new AbstractInsnNode[]{n1, n2, n3}) m.instructions.remove(r);
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$sumInjectorEnergy", "(Ljava/util/List;)J", true));
                if (!hasMethod(cn, "oalgo$sumInjectorEnergy", "(Ljava/util/List;)J")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$sumInjectorEnergy", "(Ljava/util/List;)J", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new InsnNode(LCONST_0));
                    il.add(new VarInsnNode(LSTORE, 1));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 3));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(ISTORE, 4));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", LONG, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new VarInsnNode(ILOAD, 4));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(LLOAD, 1));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, inj));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, inj, "getInjectorEnergy", "()J", true));
                    il.add(new InsnNode(LADD));
                    il.add(new VarInsnNode(LSTORE, 1));
                    il.add(new IincInsnNode(3, 1));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", LONG, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(LLOAD, 1));
                    il.add(new InsnNode(LRETURN));
                    cn.methods.add(h);
                }
                changed = true;
                st.fusionStream++;
            }
            // Stream 3: stream(); indy test; anyMatch
            else if (n1 instanceof InvokeDynamicInsnNode id1 && "test".equals(id1.name)
                    && n2 instanceof MethodInsnNode m2 && "anyMatch".equals(m2.name)) {
                m.instructions.remove(n1);
                m.instructions.remove(n2);
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$anyInjectorInvalid", "(Ljava/util/List;)Z", true));
                if (!hasMethod(cn, "oalgo$anyInjectorInvalid", "(Ljava/util/List;)Z")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$anyInjectorInvalid", "(Ljava/util/List;)Z", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 1));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(ISTORE, 2));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ILOAD, 1));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 1));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, inj));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, inj, "validate", "()Z", true));
                    il.add(new JumpInsnNode(IFNE, lNext));
                    il.add(new InsnNode(ICONST_1));
                    il.add(new InsnNode(IRETURN));
                    il.add(lNext);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(1, 1));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                }
                changed = true;
                st.fusionStream++;
            }
        }
        return changed;
    }

    // ==================== Pass 3A: Re-Avaritia GapingVoidEntity.tick (NaN Guard + Block-Eating Loop) ====================
    private static boolean patchGapingVoidEntity(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "tick", "()V");
        if (m == null) return false;
        boolean changed = false;

        // 1. Guard NaN velocity in entity-suck loop (BCI 481..645):
        // Pattern: right after `aload 17; aload 0; if_acmpeq L_cont;` comes `dload 1; aload 17; getX; dsub; dstore 18; ... setDeltaMovement(DDD)V`
        if (!hasMethod(cn, "oalgo$pullEntity", "(Lnet/minecraft/world/entity/Entity;DDDDD)V")) {
            AbstractInsnNode pullStart = null;
            AbstractInsnNode pullEnd = null;
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/world/entity/Entity".equals(mi.owner)
                        && "setDeltaMovement".equals(mi.name) && "(DDD)V".equals(mi.desc)) {
                    // Walk back to `dload 1; aload 17; invokevirtual Entity.getX()D`
                    AbstractInsnNode b = prevReal(mi);
                    for (int k = 0; k < 120 && b != null; k++, b = prevReal(b)) {
                        if (b instanceof VarInsnNode vd && vd.getOpcode() == DLOAD && vd.var == 1) {
                            AbstractInsnNode n1 = nextReal(vd);
                            AbstractInsnNode n2 = nextReal(n1);
                            if (n1 instanceof VarInsnNode va && va.getOpcode() == ALOAD && va.var == 17
                                    && n2 instanceof MethodInsnNode mg && "getX".equals(mg.name)) {
                                pullStart = vd;
                                pullEnd = mi;
                                break;
                            }
                        }
                    }
                    break;
                }
            }
            if (pullStart != null && pullEnd != null) {
                List<AbstractInsnNode> toRem = new ArrayList<>();
                Set<LabelNode> innerLabels = new HashSet<>();
                for (AbstractInsnNode cur = pullStart; cur != null; cur = cur.getNext()) {
                    toRem.add(cur);
                    if (cur instanceof LabelNode ln) innerLabels.add(ln);
                    if (cur == pullEnd) break;
                }
                Set<AbstractInsnNode> remSet = new HashSet<>(toRem);
                boolean safe = true;
                for (AbstractInsnNode cur : m.instructions.toArray()) {
                    if (remSet.contains(cur)) continue;
                    if (cur instanceof JumpInsnNode ji && innerLabels.contains(ji.label)) { safe = false; break; }
                }
                if (safe) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 17));
                    rep.add(new VarInsnNode(DLOAD, 1));
                    rep.add(new VarInsnNode(DLOAD, 3));
                    rep.add(new VarInsnNode(DLOAD, 5));
                    rep.add(new FieldInsnNode(GETSTATIC, cn.name, "suckRange", "D"));
                    rep.add(new VarInsnNode(DLOAD, 14));
                    rep.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$pullEntity", "(Lnet/minecraft/world/entity/Entity;DDDDD)V", false));
                    m.instructions.insertBefore(pullStart, rep);
                    for (AbstractInsnNode r : toRem) {
                        if (!(r instanceof LineNumberNode)) m.instructions.remove(r);
                    }
                    cn.methods.add(buildPullEntityHelper());
                    changed = true;
                    st.gapingVoidFix++;
                }
            }
        }

        // 2. Optimize triple-nested block-eating loop (BCI 895..1166):
        // Pattern: `iload 8; bipush 10; irem; ifne L_ret;` followed by `aload 0; invokevirtual position()Vec3; astore 19; iload 16; ...` up to final RETURN
        if (!hasMethod(cn, "oalgo$eatBlocks", "(Lcommittee/nova/mods/avaritia/common/entity/GapingVoidEntity;I)V")) {
            AbstractInsnNode eatStart = null;
            AbstractInsnNode eatEnd = null; // exclusive: stops at final RETURN
            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "position".equals(mi.name) && "()Lnet/minecraft/world/phys/Vec3;".equals(mi.desc)) {
                    AbstractInsnNode p = prevReal(mi);
                    AbstractInsnNode pp = prevReal(p);
                    if (p instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                            && pp instanceof JumpInsnNode ji && ji.getOpcode() == IFNE) {
                        eatStart = p;
                        eatEnd = ji.label;
                        break;
                    }
                }
            }
            if (eatStart != null && eatEnd != null) {
                List<AbstractInsnNode> toRem = new ArrayList<>();
                Set<LabelNode> innerLabels = new HashSet<>();
                for (AbstractInsnNode cur = eatStart; cur != null && cur != eatEnd; cur = cur.getNext()) {
                    toRem.add(cur);
                    if (cur instanceof LabelNode ln) innerLabels.add(ln);
                }
                Set<AbstractInsnNode> remSet = new HashSet<>(toRem);
                boolean safe = true;
                for (AbstractInsnNode cur : m.instructions.toArray()) {
                    if (remSet.contains(cur)) continue;
                    if (cur instanceof JumpInsnNode ji && innerLabels.contains(ji.label)) { safe = false; break; }
                }
                if (safe) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(ALOAD, 0));
                    rep.add(new VarInsnNode(ILOAD, 16));
                    rep.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$eatBlocks", "(L" + cn.name + ";I)V", false));
                    m.instructions.insertBefore(eatStart, rep);
                    for (AbstractInsnNode r : toRem) {
                        if (!(r instanceof LineNumberNode)) m.instructions.remove(r);
                    }
                    cn.methods.add(buildEatBlocksHelper(cn.name));
                    changed = true;
                    st.gapingVoidFix++;
                }
            }
        }
        return changed;
    }

    private static MethodNode buildPullEntityHelper() {
        String ent = "net/minecraft/world/entity/Entity";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$pullEntity", "(L" + ent + ";DDDDD)V", null, null);
        // locals: 0=ent, 1-2=vx, 3-4=vy, 5-6=vz, 7-8=suckRange, 9-10=scale
        // 11-12=dx, 13-14=dy, 15-16=dz, 17-18=dist, 19-20=factor, 21=Vec3 curVel
        InsnList il = h.instructions;
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(DLOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getX", "()D", false));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(DSTORE, 11));

        il.add(new VarInsnNode(DLOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getY", "()D", false));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(DSTORE, 13));

        il.add(new VarInsnNode(DLOAD, 5));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getZ", "()D", false));
        il.add(new InsnNode(DSUB));
        il.add(new VarInsnNode(DSTORE, 15));

        il.add(new VarInsnNode(DLOAD, 11));
        il.add(new VarInsnNode(DLOAD, 11));
        il.add(new InsnNode(DMUL));
        il.add(new VarInsnNode(DLOAD, 13));
        il.add(new VarInsnNode(DLOAD, 13));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(DLOAD, 15));
        il.add(new VarInsnNode(DLOAD, 15));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false));
        il.add(new VarInsnNode(DSTORE, 17));

        // Guard NaN / zero distance AND out-of-range: if (dist <= 1e-6 || dist > suckRange || suckRange <= 0.0) return;
        il.add(new VarInsnNode(DLOAD, 17));
        il.add(new LdcInsnNode(1.0e-6d));
        il.add(new InsnNode(DCMPL));
        il.add(new JumpInsnNode(IFLE, lRet));
        il.add(new VarInsnNode(DLOAD, 17));
        il.add(new VarInsnNode(DLOAD, 7));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGT, lRet));

        // double t = 1.0 - (dist / suckRange); double factor = (t * t) * (0.075 * scale) / dist;
        il.add(new InsnNode(DCONST_1));
        il.add(new VarInsnNode(DLOAD, 17));
        il.add(new VarInsnNode(DLOAD, 7));
        il.add(new InsnNode(DDIV));
        il.add(new InsnNode(DSUB));
        il.add(new InsnNode(DUP2));
        il.add(new InsnNode(DMUL));
        il.add(new LdcInsnNode(0.075d));
        il.add(new VarInsnNode(DLOAD, 9));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DMUL));
        il.add(new VarInsnNode(DLOAD, 17));
        il.add(new InsnNode(DDIV));
        il.add(new VarInsnNode(DSTORE, 19));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "getDeltaMovement", "()Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new VarInsnNode(ASTORE, 21));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        il.add(new VarInsnNode(DLOAD, 11));
        il.add(new VarInsnNode(DLOAD, 19));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        il.add(new VarInsnNode(DLOAD, 13));
        il.add(new VarInsnNode(DLOAD, 19));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new VarInsnNode(ALOAD, 21));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        il.add(new VarInsnNode(DLOAD, 15));
        il.add(new VarInsnNode(DLOAD, 19));
        il.add(new InsnNode(DMUL));
        il.add(new InsnNode(DADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ent, "setDeltaMovement", "(DDD)V", false));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, 6, new Object[]{ent, DOUBLE, DOUBLE, DOUBLE, DOUBLE, DOUBLE}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        return h;
    }

    private static MethodNode buildEatBlocksHelper(String selfCls) {
        String lvl = "net/minecraft/world/level/Level";
        String bp = "net/minecraft/core/BlockPos";
        String mbp = "net/minecraft/core/BlockPos$MutableBlockPos";
        String bs = "net/minecraft/world/level/block/state/BlockState";
        String blk = "net/minecraft/world/level/block/Block";
        String bbe = "net/neoforged/neoforge/event/level/block/BreakBlockEvent";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$eatBlocks", "(L" + selfCls + ";I)V", null, null);
        // locals: 0=self, 1=radius, 2=level, 3=bx, 4=by, 5=bz, 6=MutableBlockPos, 7=dy, 8=wy, 9=dz, 10=dx, 11=state, 12=immPos, 13=event
        InsnList il = h.instructions;
        LabelNode lYHead = new LabelNode();
        LabelNode lYEnd = new LabelNode();
        LabelNode lYNext = new LabelNode();
        LabelNode lZHead = new LabelNode();
        LabelNode lXHead = new LabelNode();
        LabelNode lXEnd = new LabelNode();
        LabelNode lXNext = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, selfCls, "level", "()L" + lvl + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, selfCls, "getX", "()D", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, selfCls, "getY", "()D", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, selfCls, "getZ", "()D", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new TypeInsnNode(NEW, mbp));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, mbp, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(lYHead);
        il.add(new FrameNode(F_FULL, 8, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGT, lYEnd));

        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IFLT, lYNext));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new IntInsnNode(SIPUSH, 255));
        il.add(new JumpInsnNode(IF_ICMPGT, lYNext));

        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 9));
        il.add(lZHead);
        il.add(new FrameNode(F_FULL, 10, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGT, lYNext));

        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(lXHead);
        il.add(new FrameNode(F_FULL, 11, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGT, lXEnd));

        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IMUL));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(IMUL));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IMUL));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGT, lXNext));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mbp, "set", "(III)L" + mbp + ";", false));
        il.add(new InsnNode(POP));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "getBlockState", "(L" + bp + ";)L" + bs + ";", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bs, "isAir", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lXNext));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, mbp, "immutable", "()L" + bp + ";", false));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new TypeInsnNode(NEW, bbe));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, selfCls, "fakePlayer", "Lnet/neoforged/neoforge/common/util/FakePlayer;"));
        il.add(new MethodInsnNode(INVOKESPECIAL, bbe, "<init>", "(L" + lvl + ";L" + bp + ";L" + bs + ";Lnet/minecraft/world/entity/player/Player;)V", false));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new FieldInsnNode(GETSTATIC, "net/neoforged/neoforge/common/NeoForge", "EVENT_BUS", "Lnet/neoforged/bus/api/IEventBus;"));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/neoforged/bus/api/IEventBus", "post", "(Lnet/neoforged/bus/api/Event;)Lnet/neoforged/bus/api/Event;", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bbe, "isCanceled", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lXNext));

        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bs, "getBlock", "()L" + blk + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, blk, "getExplosionResistance", "()F", false));
        il.add(new InsnNode(F2D));
        il.add(new LdcInsnNode(10.0d));
        il.add(new InsnNode(DCMPG));
        il.add(new JumpInsnNode(IFGT, lXNext));

        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, bs, "getBlock", "()L" + blk + ";", false));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, blk, "dropFromExplosion", "(Lnet/minecraft/world/level/Explosion;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/Blocks", "AIR", "L" + blk + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, blk, "defaultBlockState", "()L" + bs + ";", false));
        il.add(new InsnNode(ICONST_2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, lvl, "setBlock", "(L" + bp + ";L" + bs + ";I)Z", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, selfCls, "absorbMatter", "(I)V", false));

        il.add(lXNext);
        il.add(new FrameNode(F_FULL, 11, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(GOTO, lXHead));

        il.add(lXEnd);
        il.add(new FrameNode(F_FULL, 10, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER, INTEGER, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lZHead));

        il.add(lYNext);
        il.add(new FrameNode(F_FULL, 8, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lYHead));

        il.add(lYEnd);
        il.add(new FrameNode(F_FULL, 8, new Object[]{selfCls, INTEGER, lvl, INTEGER, INTEGER, INTEGER, mbp, INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(RETURN));
        return h;
    }

    // ==================== Pass 3B: Re-Avaritia ClientRecipeMaps MethodHandle Cache ====================
    private static boolean patchClientRecipeMaps(ClassNode cn, Stats st) {
        if (hasField(cn, "oalgo$jeiInit", "Z")) return false;
        String rm = "net/minecraft/world/item/crafting/RecipeMap";
        MethodNode m = findMethod(cn, "getJeiClientSyncedRecipes", "()L" + rm + ";");
        if (m == null) return false;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$jeiInit", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$jeiMh", "Ljava/lang/invoke/MethodHandle;", null, null));

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();

        InsnList il = m.instructions;
        LabelNode lTryInitStart = new LabelNode();
        LabelNode lTryInitEnd = new LabelNode();
        LabelNode lCatchInit = new LabelNode();
        LabelNode lAfterInit = new LabelNode();
        LabelNode lTryCallStart = new LabelNode();
        LabelNode lTryCallEnd = new LabelNode();
        LabelNode lCatchCall = new LabelNode();
        LabelNode lRetEmpty = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryInitStart, lTryInitEnd, lCatchInit, "java/lang/Throwable"));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryCallStart, lTryCallEnd, lCatchCall, "java/lang/Throwable"));

        // if (!oalgo$jeiInit) { try { Method m = Class.forName("mezz.jei.common.Internal").getMethod("getClientSyncedRecipes"); oalgo$jeiMh = MethodHandles.publicLookup().unreflect(m); } catch (Throwable ignored) {} oalgo$jeiInit = true; }
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$jeiInit", "Z"));
        il.add(new JumpInsnNode(IFNE, lAfterInit));
        il.add(lTryInitStart);
        il.add(new LdcInsnNode("mezz.jei.common.Internal"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new LdcInsnNode("getClientSyncedRecipes"));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/invoke/MethodHandles", "publicLookup", "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect", "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$jeiMh", "Ljava/lang/invoke/MethodHandle;"));
        il.add(lTryInitEnd);
        LabelNode lSetInit = new LabelNode();
        il.add(new JumpInsnNode(GOTO, lSetInit));

        il.add(lCatchInit);
        il.add(new FrameNode(F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(POP));

        il.add(lSetInit);
        il.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$jeiInit", "Z"));

        il.add(lAfterInit);
        il.add(new FrameNode(F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$jeiMh", "Ljava/lang/invoke/MethodHandle;"));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRetEmpty));

        il.add(lTryCallStart);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invoke", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(INSTANCEOF, rm));
        il.add(new JumpInsnNode(IFEQ, lRetEmpty));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new TypeInsnNode(CHECKCAST, rm));
        il.add(new InsnNode(ARETURN));
        il.add(lTryCallEnd);

        il.add(lCatchCall);
        il.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/invoke/MethodHandle"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(POP));

        il.add(lRetEmpty);
        il.add(new FrameNode(F_FULL, 1, new Object[]{"java/lang/invoke/MethodHandle"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(GETSTATIC, rm, "EMPTY", "L" + rm + ";"));
        il.add(new InsnNode(ARETURN));

        st.clientRecipeMh++;
        return true;
    }

    // ==================== Pass 3C: Re-Avaritia ServerChestHandler.syncChanges (3 Streams -> 0 Streams) ====================
    private static boolean patchServerChestHandler(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "syncChanges", "(Ljava/util/Map;)V");
        if (m == null) return false;
        boolean changed = false;

        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "stream".equals(mi.name) && "()Ljava/util/stream/Stream;".equals(mi.desc))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);

            // Stream 1: List.stream(); indy apply; indy apply; Collectors.toMap; collect; CHECKCAST Map
            if ("java/util/List".equals(mi.owner)
                    && n1 instanceof InvokeDynamicInsnNode && n2 instanceof InvokeDynamicInsnNode
                    && n3 instanceof MethodInsnNode m3 && "toMap".equals(m3.name)
                    && n4 instanceof MethodInsnNode m4 && "collect".equals(m4.name)
                    && n5 instanceof TypeInsnNode t5 && t5.getOpcode() == CHECKCAST && "java/util/Map".equals(t5.desc)) {
                for (AbstractInsnNode r : new AbstractInsnNode[]{n1, n2, n3, n4, n5}) m.instructions.remove(r);
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$entriesToMap", "(Ljava/util/List;)Ljava/util/Map;", false));
                if (!hasMethod(cn, "oalgo$entriesToMap", "(Ljava/util/List;)Ljava/util/Map;")) {
                    cn.methods.add(buildEntriesToMapHelper());
                }
                changed = true;
                st.chestStream++;
            }
            // Stream 2: entrySet().stream(); ALOAD 1; indy test; filter; indy apply; map; toList
            else if ("java/util/Set".equals(mi.owner)
                    && n1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD
                    && n2 instanceof InvokeDynamicInsnNode id2 && "test".equals(id2.name)
                    && n3 instanceof MethodInsnNode m3 && "filter".equals(m3.name)
                    && n4 instanceof InvokeDynamicInsnNode id4 && "apply".equals(id4.name)
                    && n5 instanceof MethodInsnNode m5 && "map".equals(m5.name)) {
                AbstractInsnNode n6 = nextReal(n5);
                if (n6 instanceof MethodInsnNode m6 && "toList".equals(m6.name)) {
                    int prevMapVar = v1.var;
                    for (AbstractInsnNode r : new AbstractInsnNode[]{n1, n2, n3, n4, n5, n6}) m.instructions.remove(r);
                    m.instructions.insertBefore(mi, new VarInsnNode(ALOAD, prevMapVar));
                    m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$diffUpdated", "(Ljava/util/Set;Ljava/util/Map;)Ljava/util/List;", false));
                    if (!hasMethod(cn, "oalgo$diffUpdated", "(Ljava/util/Set;Ljava/util/Map;)Ljava/util/List;")) {
                        cn.methods.add(buildDiffUpdatedHelper());
                    }
                    changed = true;
                    st.chestStream++;
                }
            }
            // Stream 3: keySet().stream(); ALOAD 2; indy test; filter; toList
            else if ("java/util/Set".equals(mi.owner)
                    && n1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD
                    && n2 instanceof InvokeDynamicInsnNode id2 && "test".equals(id2.name)
                    && n3 instanceof MethodInsnNode m3 && "filter".equals(m3.name)
                    && n4 instanceof MethodInsnNode m4 && "toList".equals(m4.name)) {
                int curMapVar = v1.var;
                for (AbstractInsnNode r : new AbstractInsnNode[]{n1, n2, n3, n4}) m.instructions.remove(r);
                m.instructions.insertBefore(mi, new VarInsnNode(ALOAD, curMapVar));
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$diffRemoved", "(Ljava/util/Set;Ljava/util/Map;)Ljava/util/List;", false));
                if (!hasMethod(cn, "oalgo$diffRemoved", "(Ljava/util/Set;Ljava/util/Map;)Ljava/util/List;")) {
                    cn.methods.add(buildDiffRemovedHelper());
                }
                changed = true;
                st.chestStream++;
            }
        }
        return changed;
    }

    private static MethodNode buildEntriesToMapHelper() {
        String si = "committee/nova/mods/avaritia/core/chest/ChestHandler$StoredItem";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$entriesToMap", "(Ljava/util/List;)Ljava/util/Map;", null, null);
        InsnList il = h.instructions;
        LabelNode lHead = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new TypeInsnNode(NEW, "java/util/HashMap"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_4));
        il.add(new InsnNode(IMUL));
        il.add(new InsnNode(ICONST_3));
        il.add(new InsnNode(IDIV));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 3));
        il.add(lHead);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", INTEGER, "java/util/HashMap", INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, si));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, si, "resource", "()Lnet/neoforged/neoforge/transfer/item/ItemResource;", false));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, si, "amount", "()J", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(GOTO, lHead));
        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", INTEGER, "java/util/HashMap", INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        return h;
    }

    private static MethodNode buildDiffUpdatedHelper() {
        String si = "committee/nova/mods/avaritia/core/chest/ChestHandler$StoredItem";
        String ir = "net/neoforged/neoforge/transfer/item/ItemResource";
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$diffUpdated", "(Ljava/util/Set;Ljava/util/Map;)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lHead = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lHead);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "java/util/Map", "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lHead));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new TypeInsnNode(NEW, si));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new TypeInsnNode(CHECKCAST, ir));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, si, "<init>", "(L" + ir + ";J)V", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lHead));
        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "java/util/Map", "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        return h;
    }

    private static MethodNode buildDiffRemovedHelper() {
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$diffRemoved", "(Ljava/util/Set;Ljava/util/Map;)Ljava/util/List;", null, null);
        InsnList il = h.instructions;
        LabelNode lHead = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(lHead);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "java/util/Map", "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEnd));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFNE, lHead));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lHead));
        il.add(lEnd);
        il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/Set", "java/util/Map", "java/util/ArrayList", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        return h;
    }

    // ==================== Pass 3D: Re-Avaritia ArcRender ThreadLocal<Random> ====================
    private static boolean patchArcRender(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "renderArc", "(Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;JFFFFFFFI)V");
        if (m == null) return false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/Random".equals(ti.desc))) continue;
            AbstractInsnNode n1 = nextReal(ti);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            if (n1 != null && n1.getOpcode() == DUP
                    && n2 instanceof VarInsnNode vl && vl.getOpcode() == LLOAD
                    && n3 instanceof MethodInsnNode mi && "java/util/Random".equals(mi.owner) && "<init>".equals(mi.name) && "(J)V".equals(mi.desc)) {
                m.instructions.remove(ti);
                m.instructions.remove(n1);
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$seededRandom", "(J)Ljava/util/Random;", false));
                if (!hasField(cn, "oalgo$arcRng", "Ljava/lang/ThreadLocal;")) {
                    cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, "oalgo$arcRng", "Ljava/lang/ThreadLocal;", null, null));
                }
                if (!hasMethod(cn, "oalgo$seededRandom", "(J)Ljava/util/Random;")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$seededRandom", "(J)Ljava/util/Random;", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHaveTl = new LabelNode();
                    LabelNode lHaveRng = new LabelNode();
                    // ThreadLocal tl = oalgo$arcRng; if (tl == null) { tl = new ThreadLocal(); oalgo$arcRng = tl; }
                    il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$arcRng", "Ljava/lang/ThreadLocal;"));
                    il.add(new VarInsnNode(ASTORE, 2));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new JumpInsnNode(IFNONNULL, lHaveTl));
                    il.add(new TypeInsnNode(NEW, "java/lang/ThreadLocal"));
                    il.add(new InsnNode(DUP));
                    il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                    il.add(new InsnNode(DUP));
                    il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$arcRng", "Ljava/lang/ThreadLocal;"));
                    il.add(new VarInsnNode(ASTORE, 2));

                    il.add(lHaveTl);
                    il.add(new FrameNode(F_FULL, 2, new Object[]{LONG, "java/lang/ThreadLocal"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
                    il.add(new TypeInsnNode(CHECKCAST, "java/util/Random"));
                    il.add(new VarInsnNode(ASTORE, 3));
                    il.add(new VarInsnNode(ALOAD, 3));
                    il.add(new JumpInsnNode(IFNONNULL, lHaveRng));
                    il.add(new TypeInsnNode(NEW, "java/util/Random"));
                    il.add(new InsnNode(DUP));
                    il.add(new VarInsnNode(LLOAD, 0));
                    il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/Random", "<init>", "(J)V", false));
                    il.add(new InsnNode(DUP));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new InsnNode(SWAP));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
                    il.add(new InsnNode(ARETURN));

                    il.add(lHaveRng);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{LONG, "java/lang/ThreadLocal", "java/util/Random"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 3));
                    il.add(new VarInsnNode(LLOAD, 0));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Random", "setSeed", "(J)V", false));
                    il.add(new VarInsnNode(ALOAD, 3));
                    il.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                }
                st.arcRng++;
                return true;
            }
        }
        return false;
    }

    // ==================== Pass 4A: CC PocketServerComputer.tickServer ====================
    private static boolean patchPocketServerComputer(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "tickServer", "()V");
        if (m == null) return false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 0
                    && n2 instanceof InvokeDynamicInsnNode id2 && "test".equals(id2.name)
                    && n3 instanceof MethodInsnNode m3 && "filter".equals(m3.name)
                    && n4 instanceof MethodInsnNode m4 && "toList".equals(m4.name)) {
                m.instructions.remove(n2);
                m.instructions.remove(n3);
                m.instructions.remove(n4);
                m.instructions.remove(mi);
                m.instructions.insert(v1, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$newTrackingPlayers", "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;", false));
                m.instructions.insert(v1, new FieldInsnNode(GETFIELD, cn.name, "tracking", "Ljava/util/Set;"));
                if (!hasMethod(cn, "oalgo$newTrackingPlayers", "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$newTrackingPlayers", "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    il.add(new InsnNode(DUP));
                    il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                    il.add(new VarInsnNode(ASTORE, 2));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 3));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(ISTORE, 4));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", "java/util/Set", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new VarInsnNode(ILOAD, 4));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new VarInsnNode(ASTORE, 5));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new VarInsnNode(ALOAD, 5));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
                    il.add(new JumpInsnNode(IFNE, lNext));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new VarInsnNode(ALOAD, 5));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    il.add(new InsnNode(POP));
                    il.add(lNext);
                    il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", "java/util/Set", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(3, 1));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", "java/util/Set", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                }
                st.ccOpt++;
                return true;
            }
        }
        return false;
    }

    // ==================== Pass 4B: CC StandaloneModel.detectRenderType ====================
    private static boolean patchStandaloneModel(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "detectRenderType", "(Ljava/util/List;)Lnet/minecraft/client/renderer/rendertype/RenderType;");
        if (m == null) return false;
        boolean changed = false;
        String bq = "net/minecraft/client/resources/model/geometry/BakedQuad";
        String miCls = "net/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo";
        String idCls = "net/minecraft/resources/Identifier";

        // Replace Stream 1 (atlas mismatch check) & Stream 2 (anyMatch hasBlending)
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "java/util/List".equals(mi.owner) && "stream".equals(mi.name))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);
            AbstractInsnNode n6 = nextReal(n5);
            AbstractInsnNode n7 = nextReal(n6);
            AbstractInsnNode n8 = nextReal(n7);
            AbstractInsnNode n9 = nextReal(n8);

            // Stream 1: stream; indy apply; map; ALOAD 1; indy test; filter; findFirst; ACONST_NULL; orElse; CHECKCAST Identifier
            if (n1 instanceof InvokeDynamicInsnNode && n2 instanceof MethodInsnNode m2 && "map".equals(m2.name)
                    && n3 instanceof VarInsnNode v3 && v3.getOpcode() == ALOAD
                    && n4 instanceof InvokeDynamicInsnNode && n5 instanceof MethodInsnNode m5 && "filter".equals(m5.name)
                    && n6 instanceof MethodInsnNode m6 && "findFirst".equals(m6.name)
                    && n7 != null && n7.getOpcode() == ACONST_NULL
                    && n8 instanceof MethodInsnNode m8 && "orElse".equals(m8.name)
                    && n9 instanceof TypeInsnNode t9 && t9.getOpcode() == CHECKCAST && idCls.equals(t9.desc)) {
                int atlasVar = v3.var;
                for (AbstractInsnNode r : new AbstractInsnNode[]{n1, n2, n3, n4, n5, n6, n7, n8, n9}) m.instructions.remove(r);
                m.instructions.insertBefore(mi, new VarInsnNode(ALOAD, atlasVar));
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$findDifferentAtlas", "(Ljava/util/List;L" + idCls + ";)L" + idCls + ";", false));
                if (!hasMethod(cn, "oalgo$findDifferentAtlas", "(Ljava/util/List;L" + idCls + ";)L" + idCls + ";")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$findDifferentAtlas", "(Ljava/util/List;L" + idCls + ";)L" + idCls + ";", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 2));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(ISTORE, 3));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", idCls, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new VarInsnNode(ILOAD, 3));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, bq));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, bq, "materialInfo", "()L" + miCls + ";", false));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, miCls, "sprite", "()Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", false));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/renderer/texture/TextureAtlasSprite", "atlasLocation", "()L" + idCls + ";", false));
                    il.add(new VarInsnNode(ASTORE, 4));
                    il.add(new VarInsnNode(ALOAD, 4));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, idCls, "equals", "(Ljava/lang/Object;)Z", false));
                    il.add(new JumpInsnNode(IFNE, lNext));
                    il.add(new VarInsnNode(ALOAD, 4));
                    il.add(new InsnNode(ARETURN));
                    il.add(lNext);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", idCls, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(2, 1));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", idCls, INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new InsnNode(ACONST_NULL));
                    il.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                }
                changed = true;
                st.ccOpt++;
            }
            // Stream 2: stream; indy test; anyMatch
            else if (n1 instanceof InvokeDynamicInsnNode && n2 instanceof MethodInsnNode m2 && "anyMatch".equals(m2.name)) {
                m.instructions.remove(n1);
                m.instructions.remove(n2);
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$anyHasBlending", "(Ljava/util/List;)Z", false));
                if (!hasMethod(cn, "oalgo$anyHasBlending", "(Ljava/util/List;)Z")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$anyHasBlending", "(Ljava/util/List;)Z", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(ISTORE, 1));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    il.add(new VarInsnNode(ISTORE, 2));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ILOAD, 1));
                    il.add(new VarInsnNode(ILOAD, 2));
                    il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new VarInsnNode(ILOAD, 1));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, bq));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, bq, "materialInfo", "()L" + miCls + ";", false));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, miCls, "itemRenderType", "()Lnet/minecraft/client/renderer/rendertype/RenderType;", false));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/renderer/rendertype/RenderType", "hasBlending", "()Z", false));
                    il.add(new JumpInsnNode(IFEQ, lNext));
                    il.add(new InsnNode(ICONST_1));
                    il.add(new InsnNode(IRETURN));
                    il.add(lNext);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new IincInsnNode(1, 1));
                    il.add(new JumpInsnNode(GOTO, lHead));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/List", INTEGER, INTEGER}, 0, new Object[]{}));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                }
                changed = true;
                st.ccOpt++;
            }
        }
        return changed;
    }

    // ==================== Pass 5B: McJty ClockClientScreenModule.render ====================
    private static boolean patchClockClientScreenModule(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "render", null);
        if (m == null) return false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                    && "java/util/Locale".equals(fi.owner) && "ENGLISH".equals(fi.name))) continue;
            AbstractInsnNode n1 = nextReal(fi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);
            AbstractInsnNode n6 = nextReal(n5);
            AbstractInsnNode n7 = nextReal(n6);
            AbstractInsnNode n8 = nextReal(n7);
            AbstractInsnNode n9 = nextReal(n8);
            AbstractInsnNode n10 = nextReal(n9);
            AbstractInsnNode n11 = nextReal(n10);
            AbstractInsnNode n12 = nextReal(n11);
            AbstractInsnNode n13 = nextReal(n12);
            AbstractInsnNode n14 = nextReal(n13);
            if (n1 instanceof LdcInsnNode ldc && "%02d:%02d".equals(ldc.cst)
                    && n2 != null && n2.getOpcode() == ICONST_2
                    && n3 instanceof TypeInsnNode t3 && t3.getOpcode() == ANEWARRAY
                    && n4 != null && n4.getOpcode() == DUP
                    && n5 != null && n5.getOpcode() == ICONST_0
                    && n6 instanceof VarInsnNode vh && vh.getOpcode() == LLOAD
                    && n7 instanceof MethodInsnNode m7 && "java/lang/Long".equals(m7.owner) && "valueOf".equals(m7.name)
                    && n8 != null && n8.getOpcode() == AASTORE
                    && n9 != null && n9.getOpcode() == DUP
                    && n10 != null && n10.getOpcode() == ICONST_1
                    && n11 instanceof VarInsnNode vm && vm.getOpcode() == LLOAD
                    && n12 instanceof MethodInsnNode m12 && "java/lang/Long".equals(m12.owner) && "valueOf".equals(m12.name)
                    && n13 != null && n13.getOpcode() == AASTORE
                    && n14 instanceof MethodInsnNode m14 && "java/lang/String".equals(m14.owner) && "format".equals(m14.name)) {
                int hVar = vh.var;
                int mVar = vm.var;
                for (AbstractInsnNode r : new AbstractInsnNode[]{fi, n1, n2, n3, n4, n5, n6, n7, n8, n9, n10, n11, n12, n13}) {
                    m.instructions.remove(r);
                }
                m.instructions.insertBefore(m14, new VarInsnNode(LLOAD, hVar));
                m.instructions.insertBefore(m14, new VarInsnNode(LLOAD, mVar));
                m.instructions.set(m14, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$formatClock", "(JJ)Ljava/lang/String;", false));
                if (!hasMethod(cn, "oalgo$formatClock", "(JJ)Ljava/lang/String;")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$formatClock", "(JJ)Ljava/lang/String;", null, null);
                    InsnList il = h.instructions;
                    LabelNode lFallback = new LabelNode();
                    // Fast path for 0 <= h < 100 && 0 <= m < 100
                    il.add(new VarInsnNode(LLOAD, 0));
                    il.add(new InsnNode(LCONST_0));
                    il.add(new InsnNode(LCMP));
                    il.add(new JumpInsnNode(IFLT, lFallback));
                    il.add(new VarInsnNode(LLOAD, 0));
                    il.add(new LdcInsnNode(100L));
                    il.add(new InsnNode(LCMP));
                    il.add(new JumpInsnNode(IFGE, lFallback));
                    il.add(new VarInsnNode(LLOAD, 2));
                    il.add(new InsnNode(LCONST_0));
                    il.add(new InsnNode(LCMP));
                    il.add(new JumpInsnNode(IFLT, lFallback));
                    il.add(new VarInsnNode(LLOAD, 2));
                    il.add(new LdcInsnNode(100L));
                    il.add(new InsnNode(LCMP));
                    il.add(new JumpInsnNode(IFGE, lFallback));

                    il.add(new VarInsnNode(LLOAD, 0));
                    il.add(new InsnNode(L2I));
                    il.add(new VarInsnNode(ISTORE, 4));
                    il.add(new VarInsnNode(LLOAD, 2));
                    il.add(new InsnNode(L2I));
                    il.add(new VarInsnNode(ISTORE, 5));
                    il.add(new InsnNode(ICONST_5));
                    il.add(new IntInsnNode(NEWARRAY, T_CHAR));
                    il.add(new VarInsnNode(ASTORE, 6));
                    // c[0] = '0' + h/10; c[1] = '0' + h%10; c[2] = ':'; c[3] = '0' + m/10; c[4] = '0' + m%10;
                    il.add(new VarInsnNode(ALOAD, 6));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new IntInsnNode(BIPUSH, '0'));
                    il.add(new VarInsnNode(ILOAD, 4));
                    il.add(new IntInsnNode(BIPUSH, 10));
                    il.add(new InsnNode(IDIV));
                    il.add(new InsnNode(IADD));
                    il.add(new InsnNode(I2C));
                    il.add(new InsnNode(CASTORE));

                    il.add(new VarInsnNode(ALOAD, 6));
                    il.add(new InsnNode(ICONST_1));
                    il.add(new IntInsnNode(BIPUSH, '0'));
                    il.add(new VarInsnNode(ILOAD, 4));
                    il.add(new IntInsnNode(BIPUSH, 10));
                    il.add(new InsnNode(IREM));
                    il.add(new InsnNode(IADD));
                    il.add(new InsnNode(I2C));
                    il.add(new InsnNode(CASTORE));

                    il.add(new VarInsnNode(ALOAD, 6));
                    il.add(new InsnNode(ICONST_2));
                    il.add(new IntInsnNode(BIPUSH, ':'));
                    il.add(new InsnNode(CASTORE));

                    il.add(new VarInsnNode(ALOAD, 6));
                    il.add(new InsnNode(ICONST_3));
                    il.add(new IntInsnNode(BIPUSH, '0'));
                    il.add(new VarInsnNode(ILOAD, 5));
                    il.add(new IntInsnNode(BIPUSH, 10));
                    il.add(new InsnNode(IDIV));
                    il.add(new InsnNode(IADD));
                    il.add(new InsnNode(I2C));
                    il.add(new InsnNode(CASTORE));

                    il.add(new VarInsnNode(ALOAD, 6));
                    il.add(new InsnNode(ICONST_4));
                    il.add(new IntInsnNode(BIPUSH, '0'));
                    il.add(new VarInsnNode(ILOAD, 5));
                    il.add(new IntInsnNode(BIPUSH, 10));
                    il.add(new InsnNode(IREM));
                    il.add(new InsnNode(IADD));
                    il.add(new InsnNode(I2C));
                    il.add(new InsnNode(CASTORE));

                    il.add(new TypeInsnNode(NEW, "java/lang/String"));
                    il.add(new InsnNode(DUP));
                    il.add(new VarInsnNode(ALOAD, 6));
                    il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/String", "<init>", "([C)V", false));
                    il.add(new InsnNode(ARETURN));

                    il.add(lFallback);
                    il.add(new FrameNode(F_FULL, 2, new Object[]{LONG, LONG}, 0, new Object[]{}));
                    il.add(new FieldInsnNode(GETSTATIC, "java/util/Locale", "ENGLISH", "Ljava/util/Locale;"));
                    il.add(new LdcInsnNode("%02d:%02d"));
                    il.add(new InsnNode(ICONST_2));
                    il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
                    il.add(new InsnNode(DUP));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new VarInsnNode(LLOAD, 0));
                    il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
                    il.add(new InsnNode(AASTORE));
                    il.add(new InsnNode(DUP));
                    il.add(new InsnNode(ICONST_1));
                    il.add(new VarInsnNode(LLOAD, 2));
                    il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
                    il.add(new InsnNode(AASTORE));
                    il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/String", "format", "(Ljava/util/Locale;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;", false));
                    il.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                }
                st.clockFmt++;
                return true;
            }
        }
        return false;
    }

    // ==================== Pass 5C: McJty WorldBlob.hasConnectorOnBorder ====================
    private static boolean patchWorldBlobBorder(ClassNode cn, Stats st) {
        MethodNode m = findMethod(cn, "hasConnectorOnBorder", "(IILnet/minecraft/core/Direction;)Z");
        if (m == null) return false;
        for (AbstractInsnNode n : m.instructions.toArray()) {
            if (!(n instanceof MethodInsnNode mi && "java/util/Set".equals(mi.owner) && "stream".equals(mi.name))) continue;
            AbstractInsnNode n1 = nextReal(mi);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            if (n1 instanceof VarInsnNode vd && vd.getOpcode() == ALOAD
                    && n2 instanceof InvokeDynamicInsnNode id2 && "test".equals(id2.name)
                    && n3 instanceof MethodInsnNode m3 && "anyMatch".equals(m3.name)) {
                int dirVar = vd.var;
                m.instructions.remove(n1);
                m.instructions.remove(n2);
                m.instructions.remove(n3);
                m.instructions.insertBefore(mi, new VarInsnNode(ALOAD, dirVar));
                m.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$anyBorder", "(Ljava/util/Set;Lnet/minecraft/core/Direction;)Z", false));
                if (!hasMethod(cn, "oalgo$anyBorder", "(Ljava/util/Set;Lnet/minecraft/core/Direction;)Z")) {
                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$anyBorder", "(Ljava/util/Set;Lnet/minecraft/core/Direction;)Z", null, null);
                    InsnList il = h.instructions;
                    LabelNode lHead = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    il.add(new VarInsnNode(ALOAD, 0));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
                    il.add(new VarInsnNode(ASTORE, 2));
                    il.add(lHead);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/Set", "net/minecraft/core/Direction", "java/util/Iterator"}, 0, new Object[]{}));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    il.add(new JumpInsnNode(IFEQ, lEnd));
                    il.add(new VarInsnNode(ALOAD, 2));
                    il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    il.add(new TypeInsnNode(CHECKCAST, "mcjty/xnet/multiblock/IntPos"));
                    il.add(new VarInsnNode(ALOAD, 1));
                    il.add(new MethodInsnNode(INVOKEVIRTUAL, "mcjty/xnet/multiblock/IntPos", "isBorder", "(Lnet/minecraft/core/Direction;)Z", false));
                    il.add(new JumpInsnNode(IFEQ, lHead));
                    il.add(new InsnNode(ICONST_1));
                    il.add(new InsnNode(IRETURN));
                    il.add(lEnd);
                    il.add(new FrameNode(F_FULL, 3, new Object[]{"java/util/Set", "net/minecraft/core/Direction", "java/util/Iterator"}, 0, new Object[]{}));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                }
                st.xnetStream++;
                return true;
            }
        }
        return false;
    }

    // ==================== Pass 6: Universal Safe Read-Only Enum.values() Lazy Caching ====================
    private static boolean patchSafeEnumValues(ClassNode cn, Stats st) {
        // Reuse existing $s50$ev$ helpers if any, mapping enumOwner -> helperName
        Map<String, String> enumHelpers = new LinkedHashMap<>();
        int nextIdx = 0;
        for (FieldNode f : cn.fields) {
            if (f.name.startsWith("$s50$ev$")) {
                try {
                    int k = Integer.parseInt(f.name.substring(8));
                    if (k >= nextIdx) nextIdx = k + 1;
                } catch (NumberFormatException ignored) {}
                if (f.desc.startsWith("[L") && f.desc.endsWith(";")) {
                    enumHelpers.put(f.desc.substring(2, f.desc.length() - 1), f.name);
                }
            }
        }

        boolean changed = false;
        List<String> helpersToCreate = new ArrayList<>();
        Map<String, String> newHelperNames = new HashMap<>();

        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            if ("<clinit>".equals(m.name) || m.name.startsWith("$j25$") || m.name.startsWith("$s50$")) continue;

            for (AbstractInsnNode n : m.instructions.toArray()) {
                if (!(n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                        && "values".equals(mi.name) && mi.desc.startsWith("()[L") && mi.desc.endsWith(";"))) continue;
                String enumOwner = mi.owner;
                if (!mi.desc.equals("()[L" + enumOwner + ";")) continue;

                if (!isReadOnlyValuesUse(m, mi)) continue;

                String hName = enumHelpers.get(enumOwner);
                if (hName == null) {
                    hName = "$s50$ev$" + (nextIdx++);
                    while (hasField(cn, hName, "[L" + enumOwner + ";") || hasMethod(cn, hName, "()[L" + enumOwner + ";")) {
                        hName = "$s50$ev$" + (nextIdx++);
                    }
                    enumHelpers.put(enumOwner, hName);
                    helpersToCreate.add(enumOwner);
                    newHelperNames.put(enumOwner, hName);
                }
                mi.owner = cn.name;
                mi.name = hName;
                mi.itf = false;
                changed = true;
                st.enumCached++;
            }
        }

        for (String enumOwner : helpersToCreate) {
            String hName = newHelperNames.get(enumOwner);
            String arrDesc = "[L" + enumOwner + ";";
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, hName, arrDesc, null, null));
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, hName, "()" + arrDesc, null, null);
            InsnList il = h.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(GETSTATIC, cn.name, hName, arrDesc));
            il.add(new InsnNode(DUP));
            il.add(new JumpInsnNode(IFNONNULL, lRet));
            il.add(new InsnNode(POP));
            il.add(new MethodInsnNode(INVOKESTATIC, enumOwner, "values", "()" + arrDesc, false));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(PUTSTATIC, cn.name, hName, arrDesc));
            il.add(lRet);
            il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{arrDesc}));
            il.add(new InsnNode(ARETURN));
            cn.methods.add(h);
        }
        return changed;
    }

    /**
     * Sound escape check for an Enum.values() call:
     *   Case 1: Immediately followed by ARRAYLENGTH.
     *   Case 2: Straight-line index expression directly followed by AALOAD (no branches/calls/stores escaping array).
     *   Case 3: Stored into local variable `v` via ASTORE v, and every reachable use of `v` (stopping at any
     *           redefinition of `v`, with no exception-handler aliasing) is ONLY `ALOAD v -> ARRAYLENGTH` or
     *           `ALOAD v -> <int-index-load/const> -> AALOAD` (classic for-each loop pattern, even if `v` was
     *           reused in an earlier unrelated branch!).
     */
    private static boolean isReadOnlyValuesUse(MethodNode m, MethodInsnNode call) {
        AbstractInsnNode nxt = nextReal(call);
        if (nxt == null) return false;

        // Case 1: values().length
        if (nxt.getOpcode() == ARRAYLENGTH) return true;

        // Case 2: direct values()[idxExpr] (straight-line up to 12 insns to AALOAD without dropping stack below 1)
        if (isDirectReadOnlyIndex(nxt)) return true;

        // Case 3: ASTORE v (for-each loop / local array read)
        if (nxt instanceof VarInsnNode vs && vs.getOpcode() == ASTORE) {
            int var = vs.var;
            // Walk straight forward + across forward/backward jumps within the local's live region,
            // stopping at any overwrite of `var` or method exit!
            Map<LabelNode, AbstractInsnNode> labelMap = new HashMap<>();
            for (AbstractInsnNode cur = m.instructions.getFirst(); cur != null; cur = cur.getNext()) {
                if (cur instanceof LabelNode ln) labelMap.put(ln, ln);
            }
            // Also check try-catch blocks: if any try-catch covers reachable insns, be conservative and bail if handler reads var
            Set<AbstractInsnNode> visited = new HashSet<>();
            Deque<AbstractInsnNode> work = new ArrayDeque<>();
            if (vs.getNext() != null) work.add(vs.getNext());
            int useCount = 0;
            while (!work.isEmpty()) {
                AbstractInsnNode cur = work.poll();
                if (cur == null || !visited.add(cur)) continue;
                int op = cur.getOpcode();
                if (op < 0) {
                    if (cur.getNext() != null) work.add(cur.getNext());
                    continue;
                }
                if (cur instanceof VarInsnNode vi && vi.var == var) {
                    if (op == ASTORE || op == ISTORE || op == LSTORE || op == FSTORE || op == DSTORE) {
                        // Redefinition of slot `var`: stop tracing along this path!
                        continue;
                    }
                    if (op == ALOAD) {
                        useCount++;
                        AbstractInsnNode u = nextReal(cur);
                        if (u == null) return false;
                        if (u.getOpcode() != ARRAYLENGTH && !isDirectReadOnlyIndex(u)) {
                            return false;
                        }
                    } else {
                        return false;
                    }
                }
                // Check exception handlers covering cur
                if (m.tryCatchBlocks != null && !m.tryCatchBlocks.isEmpty()) {
                    for (TryCatchBlockNode tcb : m.tryCatchBlocks) {
                        if (isInRange(m.instructions, tcb.start, tcb.end, cur)) {
                            work.add(tcb.handler);
                        }
                    }
                }
                if (cur instanceof JumpInsnNode ji) {
                    work.add(ji.label);
                    if (op != GOTO) {
                        if (cur.getNext() != null) work.add(cur.getNext());
                    }
                } else if (cur instanceof TableSwitchInsnNode ts) {
                    work.add(ts.dflt);
                    work.addAll(ts.labels);
                } else if (cur instanceof LookupSwitchInsnNode ls) {
                    work.add(ls.dflt);
                    work.addAll(ls.labels);
                } else if (op == RETURN || op == IRETURN || op == LRETURN || op == FRETURN || op == DRETURN || op == ARETURN || op == ATHROW) {
                    // path ends
                } else {
                    if (cur.getNext() != null) work.add(cur.getNext());
                }
            }
            return useCount > 0;
        }
        return false;
    }

    private static boolean isInRange(InsnList list, LabelNode start, LabelNode end, AbstractInsnNode target) {
        int s = list.indexOf(start);
        int e = list.indexOf(end);
        int t = list.indexOf(target);
        return s >= 0 && e >= 0 && t >= s && t < e;
    }

    /** True iff starting right after an array ref was pushed onto stack, a straight-line index expression leads to AALOAD without exposing the array ref. */
    private static boolean isDirectReadOnlyIndex(AbstractInsnNode start) {
        int extraDepth = 0; // stack height above the array ref
        AbstractInsnNode cur = start;
        for (int k = 0; k < 14 && cur != null; k++, cur = nextReal(cur)) {
            int op = cur.getOpcode();
            if (op == AALOAD && extraDepth == 1) return true;
            if (op == AASTORE || op == ARETURN || op == PUTFIELD || op == PUTSTATIC || op == DUP || op == DUP_X1 || op == DUP_X2 || op == SWAP) return false;
            if (cur instanceof JumpInsnNode || cur instanceof TableSwitchInsnNode || cur instanceof LookupSwitchInsnNode) return false;
            int delta = stackDeltaSimple(cur, extraDepth);
            if (delta == Integer.MIN_VALUE) return false;
            extraDepth += delta;
            if (extraDepth <= 0) return false; // consumed the array ref itself!
        }
        return false;
    }

    private static int stackDeltaSimple(AbstractInsnNode n, int extraDepth) {
        int op = n.getOpcode();
        if (op >= ICONST_M1 && op <= ICONST_5) return 1;
        if (op == BIPUSH || op == SIPUSH) return 1;
        if (op == ILOAD || op == ALOAD) return 1;
        if (op == LDC) {
            Object cst = ((LdcInsnNode) n).cst;
            return (cst instanceof Long || cst instanceof Double) ? 2 : 1;
        }
        if (op == IADD || op == ISUB || op == IMUL || op == IDIV || op == IREM || op == IAND || op == IOR || op == IXOR || op == ISHL || op == ISHR || op == IUSHR) {
            return extraDepth >= 2 ? -1 : Integer.MIN_VALUE;
        }
        if (op == INEG || op == I2B || op == I2C || op == I2S) return extraDepth >= 1 ? 0 : Integer.MIN_VALUE;
        if (op == CHECKCAST) return extraDepth >= 1 ? 0 : Integer.MIN_VALUE;
        if (op == GETSTATIC) {
            String d = ((FieldInsnNode) n).desc;
            return ("J".equals(d) || "D".equals(d)) ? 2 : 1;
        }
        if (op == GETFIELD) {
            if (extraDepth < 1) return Integer.MIN_VALUE;
            String d = ((FieldInsnNode) n).desc;
            return ("J".equals(d) || "D".equals(d)) ? 1 : 0;
        }
        if (op == ARRAYLENGTH) return extraDepth >= 1 ? 0 : Integer.MIN_VALUE;
        if (n instanceof MethodInsnNode mi) {
            int argSlots = (Type.getArgumentsAndReturnSizes(mi.desc) >> 2) - (op == INVOKESTATIC ? 1 : 0);
            int retSlots = Type.getArgumentsAndReturnSizes(mi.desc) & 0x3;
            if (extraDepth < argSlots) return Integer.MIN_VALUE; // would pass array ref as arg!
            return retSlots - argSlots;
        }
        return Integer.MIN_VALUE;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }
}
"""


def collect_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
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
                        found.append(cand)
        elif p.is_file():
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                found.append(p)
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return found


def run_java_patcher(mode: str, targets: list[Path]) -> int:
    asm_jars = find_asm_jars()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar7_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar7264.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        subprocess.run(
            [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(tdir), str(src)],
            check=True,
        )
        cmd = [
            java,
            "-Xmx2G",
            "-cp",
            f"{tdir}{os.pathsep}{asm_cp}",
            "PatchS50Jar7264",
            mode,
            *[str(t) for t in targets],
        ]
        proc = subprocess.run(cmd)
        return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm-50 Slice JAR-7 MC 26.4 / Java 25 bytecode patcher (--check / --apply)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all patches are present")
    mode.add_argument("--apply", action="store_true", help="Apply all patches in place (idempotent)")
    parser.add_argument("targets", nargs="+", help="Mods directory or one or more Slice JAR-7 .jar files")
    args = parser.parse_args()

    try:
        targets = collect_targets(args.targets)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if not targets:
        print("ERROR: no matching JAR-7 files found in targets", file=sys.stderr)
        return 2

    return run_java_patcher("apply" if args.apply else "check", targets)


if __name__ == "__main__":
    raise SystemExit(main())
