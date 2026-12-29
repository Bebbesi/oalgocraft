#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix & Java 25 optimization patcher for Slice JAR-24.

Targets 8 Core Shared Libs JARs (18 classes + 6 asset/lang fixes; excludes server-only
gpucraft-2.0.6.jar and upstream kotlinforforge-6.6.0-all.jar):

  1. SuperMartijn642-Suite-26.4.jar (3 bug fixes):
     - com/supermartijn642/rechiseled/chiseling/ChiselingRecipeDatapackPlugin
       * Guard `mutateRecipes` to return cleanly when `chiselingRecipes == null` instead of
         throwing `IllegalStateException: Chiseling recipes have not been loaded!` (live server
         startup/reload race crash). Mark `chiselingRecipes` volatile for cross-thread publication.
     - com/supermartijn642/fusion/model/ModelTypeRegistryImpl
       * Mark `finalized` volatile to fix non-volatile DCL / unsynchronized HashMap publication.
     - com/supermartijn642/fusion/texture/TextureTypeRegistryImpl
       * Mark `finalized` volatile to fix non-volatile DCL / unsynchronized HashMap publication.

  2. GlitchCore-Suite-26.4.jar (1 Spark-measured server tick optimization):
     - sereneseasons/season/RandomUpdateHandler
       * Throttle `onWorldTick` chunk-melt iteration (`forEachBlockTickingChunk`) to every 4th
         game tick (`(level.getGameTime() & 3L) == 0L`) while scaling `meltRand` by `4.0f`
         clamped to `<= 1.0f`, cutting ~75% of SereneSeasons chunk-iteration tick overhead while
         preserving expected melt rate and 20 Hz weather adjustments.

  3. SharedLibs-Suite-26.4.jar (1 bug fix + 3 per-frame render animation optimizations):
     - com/endertech/minecraft/forge/data/EnergyStorage
       * Replace `Transaction.openRoot()` in `consumeEnergy()` with
         `Transaction.open(Transaction.getCurrentOpenedTransaction())` (fixes NeoForge 26.4
         nested-transaction `IllegalStateException`).
     - com/blackgear/platform/client/animator/AnimatedModel
       * Replace Stream/lambda pipeline in `getAnyDescendantWithName(String)` with a zero-stream
         indexed loop over `root().getAllParts()`.
     - com/blackgear/platform/client/animator/MathAnimator
       * Hoist `model.root().getAllParts()` once outside the bone loop and eliminate per-bone
         Stream/Optional/lambda allocations in `animate(Model, float, MathAnimator)`.
     - com/blackgear/platform/client/animator/v2/KeyframeAnimations
       * Hoist `model.root().getAllParts()` once outside the bone loop and replace Stream/Optional
         and capturing `forEach` Consumer allocations with direct indexed loops in `animate(...)`.

  4. Balm-Suite-26.4.jar (3 NeoForge 26.4 nested-transaction bug fixes + 1 VoxelShape cache):
     - net/blay09/mods/balm/neoforge/platform/compatibility/transactionalstorage/internal/
       NeoForgeBalmModSupportTransactionalStorage
       * Replace `Transaction.openRoot()` in `openTransaction()` with
         `Transaction.open(Transaction.getCurrentOpenedTransaction())`.
     - net/blay09/mods/cookingforblockheads/neoforge/
       ResourceHandlerKitchenItemProvider$ItemHandlerIngredientToken
       * Replace `Transaction.open(null)` in `consume()` and `restore(ItemStack)` with
         `Transaction.open(Transaction.getCurrentOpenedTransaction())`.
     - net/blay09/mods/farmingforblockheads/block/MarketBlock
       * Lazily cache the 4 constant `DoubleBlockHalf.UPPER` `VoxelShape` boxes in a static
         volatile array instead of allocating 4 `Block.box()` + `VoxelShape[4]` on every
         `getShape(...)` call.

  5. Iceberg-Suite-26.4.jar (1 concurrency bug fix + 2 hot-path tooltip/config optimizations):
     - com/anthonyhilyard/iceberg/neoforge/config/ConfigValueWrapper
       * Replace unsynchronized `Maps.newHashMap()` static field caches with `ConcurrentHashMap`,
         synchronize one-time per-class field discovery publishing `cachedValueFields` last (fixes
         check-then-act partial-init NPE and HashMap corruption races), cache `EnumValue.clazz`,
         and cut 2 redundant map lookups on every `.get()` call.
     - com/anthonyhilyard/iceberg/util/Selectors
       * Replace `$tag` full-registry linear stream (`BuiltInRegistries.ITEM.getTags()` + repeated
         `Identifier.parse`) in `itemMatches` with O(1) `stack.typeHolder().is(tagKey)` backed by a
         bounded `ConcurrentHashMap` cache using `Identifier.tryParse` (also prevents
         `IdentifierException` on malformed tag selectors).

  6. Fzzy-Effects-Suite-26.4.jar (1 P0 VerifyError fix + 2 client frame / entity tick opts):
     - einstein/subtle_effects/mixin/client/particle/QuadParticleGroupMixin
       * Replace the 3 corrupt delta-encoded StackMapTable frames (F_APPEND / F_SAME1 / F_CHOP
         left inconsistent after an earlier F_FULL insertion at the fast-path merge) in
         `enhancedFrustumCull` with explicit 6-local `F_FULL` frames (fixes live
         `java.lang.VerifyError: Inconsistent stackmap frames at branch target`).
     - einstein/subtle_effects/particle/group/ModelParticleGroup
       * Replace per-frame `particles.stream().map(...).toList()` in `extractRenderState` with a
         fast empty check and pre-sized loop.
     - einstein/subtle_effects/ticking/tickers/entity/EntityTickerManager
       * Replace `map.values().stream().toList()` in `getTickersForEntity` with direct collection
         copy, and iterate `map.values()` directly in `getTicker(Entity, Class)` with zero
         intermediate list/stream allocation.

  7. GeckoLib-Suite-26.4.jar (1 P1 IllegalAccessError fix):
     - net/tslat/smartbrainlib/api/core/behaviour/base/RepeatingBehaviour
       * Widen `protected final ExtendedBehaviour child` to `public final` so cross-package
         `net/tslat/smartbrainlib/util/BehaviourUtil.getChildrenOfBehaviour` no longer throws
         `IllegalAccessError`.

  8. KotlinAddons-Suite-26.4.jar (missing item models + lang keys + nested atmosphere JiJ fix):
     - Add missing MC 26.4 item definitions & models (`assets/primity/items/loose_{flint,stick}.json`,
       `assets/primity/models/item/loose_{flint,stick}.json`) and `en_us.json` entries for
       `primity:loose_flint`, `primity:loose_stick`, and `sliceanddice:floor_sprinkler`.
     - Nested `META-INF/jarjar/atmosphere-26.4-neoforge-1.0.18+26.4.jar` (preserved ZIP_STORED):
       `com/possible_triangle/atmosphere/impl/LocalWeather`
       * Replace `Collections.synchronizedMap(new HashMap<>())` with `ConcurrentHashMap` (fixes
         unsynchronized iteration `ConcurrentModificationException` in `serverTick()`,
         `atPosition()`, and `list()`).
       * Replace Stream/lambda pipelines in `serverTick()` and `atPosition()` with fast
         `isEmpty()` guards and zero-stream loops.

Invariants:
  - ClassReader(..., 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES or
    EXPAND_FRAMES), explicit F_FULL FrameNodes on all emitted branches.
  - CheckClassAdapter + BasicVerifier + binary duplicate (name, desc) check on every modified class.
  - Preserves ZIP_STORED for META-INF/jarjar/*.jar and directories; strips JAR signatures; atomic
    replace; deterministic and idempotent `--check` / `--apply`.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

SUPERMARTIJN_JAR = "SuperMartijn642-Suite-26.4.jar"
GLITCHCORE_JAR = "GlitchCore-Suite-26.4.jar"
SHAREDLIBS_JAR = "SharedLibs-Suite-26.4.jar"
BALM_JAR = "Balm-Suite-26.4.jar"
ICEBERG_JAR = "Iceberg-Suite-26.4.jar"
FZZY_JAR = "Fzzy-Effects-Suite-26.4.jar"
GECKOLIB_JAR = "GeckoLib-Suite-26.4.jar"
KOTLINADDONS_JAR = "KotlinAddons-Suite-26.4.jar"

TARGET_JARS = (
    SUPERMARTIJN_JAR,
    GLITCHCORE_JAR,
    SHAREDLIBS_JAR,
    BALM_JAR,
    ICEBERG_JAR,
    FZZY_JAR,
    GECKOLIB_JAR,
    KOTLINADDONS_JAR,
)

KOTLIN_ADD_ASSETS: dict[str, bytes] = {
    "assets/primity/items/loose_flint.json": (
        '{\n  "model": {\n    "type": "minecraft:model",\n    "model": "primity:block/loose_flint"\n  }\n}\n'
    ).encode("utf-8"),
    "assets/primity/items/loose_stick.json": (
        '{\n  "model": {\n    "type": "minecraft:model",\n    "model": "primity:block/loose_stick"\n  }\n}\n'
    ).encode("utf-8"),
    "assets/primity/models/item/loose_flint.json": (
        '{\n  "parent": "primity:block/loose_flint"\n}\n'
    ).encode("utf-8"),
    "assets/primity/models/item/loose_stick.json": (
        '{\n  "parent": "primity:block/loose_stick"\n}\n'
    ).encode("utf-8"),
}

KOTLIN_LANG_ADDITIONS: dict[str, dict[str, str]] = {
    "assets/primity/lang/en_us.json": {
        "block.primity.loose_flint": "Loose Flint",
        "item.primity.loose_flint": "Loose Flint",
        "block.primity.loose_stick": "Loose Stick",
        "item.primity.loose_stick": "Loose Stick",
    },
    "assets/sliceanddice/lang/en_us.json": {
        "block.sliceanddice.floor_sprinkler": "Floor Sprinkler",
    },
}

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar24 {
    static final String SUPERMARTIJN_JAR = "SuperMartijn642-Suite-26.4.jar";
    static final String GLITCHCORE_JAR = "GlitchCore-Suite-26.4.jar";
    static final String SHAREDLIBS_JAR = "SharedLibs-Suite-26.4.jar";
    static final String BALM_JAR = "Balm-Suite-26.4.jar";
    static final String ICEBERG_JAR = "Iceberg-Suite-26.4.jar";
    static final String FZZY_JAR = "Fzzy-Effects-Suite-26.4.jar";
    static final String GECKOLIB_JAR = "GeckoLib-Suite-26.4.jar";
    static final String KOTLINADDONS_JAR = "KotlinAddons-Suite-26.4.jar";
    static final String ATMO_JIJ = "META-INF/jarjar/atmosphere-26.4-neoforge-1.0.18+26.4.jar";

    static final String TX_CLS = "net/neoforged/neoforge/transfer/transaction/Transaction";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchS50Jar24 <check|apply> <jar1> [jar2 ...]");
                System.exit(2);
            }
            boolean apply = "apply".equals(args[0]);
            if (!apply && !"check".equals(args[0])) {
                throw new IllegalArgumentException("Invalid mode: " + args[0]);
            }
            boolean pending = false;
            for (int i = 1; i < args.length; i++) {
                Path jarPath = Path.of(args[i]);
                String jarName = jarPath.getFileName().toString();
                if (!Files.isRegularFile(jarPath)) {
                    throw new IllegalArgumentException("Missing JAR: " + jarPath);
                }
                boolean changed = processJar(jarPath, jarName, apply);
                if (changed) pending = true;
                System.out.printf("TARGET=%s mode=%s changed=%s%n", jarName, args[0], changed);
            }
            if (!apply && pending) {
                System.exit(1);
            }
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    @FunctionalInterface
    interface ClassTransform {
        byte[] apply(byte[] classBytes, boolean doApply) throws Exception;
    }

    private static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (entryData.containsKey(nm)) {
                    throw new IllegalStateException("Duplicate ZIP entry in input: " + nm);
                }
                entries.add(ze);
                entryData.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        switch (jarName) {
            case SUPERMARTIJN_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "com/supermartijn642/rechiseled/chiseling/ChiselingRecipeDatapackPlugin.class",
                    PatchS50Jar24::patchRechiseledDatapackPlugin);
                patchEntry(entryData, replacements, apply,
                    "com/supermartijn642/fusion/model/ModelTypeRegistryImpl.class",
                    (raw, doApply) -> patchVolatileFinalized(raw, doApply, "oalgo$S50_J24_FUSION_MODEL"));
                patchEntry(entryData, replacements, apply,
                    "com/supermartijn642/fusion/texture/TextureTypeRegistryImpl.class",
                    (raw, doApply) -> patchVolatileFinalized(raw, doApply, "oalgo$S50_J24_FUSION_TEX"));
            }
            case GLITCHCORE_JAR -> patchEntry(entryData, replacements, apply,
                "sereneseasons/season/RandomUpdateHandler.class",
                PatchS50Jar24::patchSereneSeasonsThrottle);
            case SHAREDLIBS_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "com/endertech/minecraft/forge/data/EnergyStorage.class",
                    (raw, doApply) -> patchOpenRootMethod(raw, doApply, "consumeEnergy", "()I", "oalgo$S50_J24_ENERGY_TX"));
                patchEntry(entryData, replacements, apply,
                    "com/blackgear/platform/client/animator/AnimatedModel.class",
                    PatchS50Jar24::patchAnimatedModel);
                patchEntry(entryData, replacements, apply,
                    "com/blackgear/platform/client/animator/MathAnimator.class",
                    PatchS50Jar24::patchMathAnimator);
                patchEntry(entryData, replacements, apply,
                    "com/blackgear/platform/client/animator/v2/KeyframeAnimations.class",
                    PatchS50Jar24::patchKeyframeAnimations);
            }
            case BALM_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "net/blay09/mods/balm/neoforge/platform/compatibility/transactionalstorage/internal/NeoForgeBalmModSupportTransactionalStorage.class",
                    (raw, doApply) -> patchOpenRootMethod(raw, doApply, "openTransaction",
                        "()Lnet/blay09/mods/balm/platform/transfer/TransactionContext;", "oalgo$S50_J24_BALM_TX"));
                patchEntry(entryData, replacements, apply,
                    "net/blay09/mods/cookingforblockheads/neoforge/ResourceHandlerKitchenItemProvider$ItemHandlerIngredientToken.class",
                    PatchS50Jar24::patchCfbNullTransaction);
                patchEntry(entryData, replacements, apply,
                    "net/blay09/mods/farmingforblockheads/block/MarketBlock.class",
                    PatchS50Jar24::patchMarketBlockGetShape);
            }
            case ICEBERG_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "com/anthonyhilyard/iceberg/neoforge/config/ConfigValueWrapper.class",
                    PatchS50Jar24::patchConfigValueWrapper);
                patchEntry(entryData, replacements, apply,
                    "com/anthonyhilyard/iceberg/util/Selectors.class",
                    PatchS50Jar24::patchIcebergSelectors);
            }
            case FZZY_JAR -> {
                patchEntry(entryData, replacements, apply,
                    "einstein/subtle_effects/mixin/client/particle/QuadParticleGroupMixin.class",
                    PatchS50Jar24::patchQuadParticleGroupMixinFrames);
                patchEntry(entryData, replacements, apply,
                    "einstein/subtle_effects/particle/group/ModelParticleGroup.class",
                    PatchS50Jar24::patchModelParticleGroup);
                patchEntry(entryData, replacements, apply,
                    "einstein/subtle_effects/ticking/tickers/entity/EntityTickerManager.class",
                    PatchS50Jar24::patchEntityTickerManager);
            }
            case GECKOLIB_JAR -> patchEntry(entryData, replacements, apply,
                "net/tslat/smartbrainlib/api/core/behaviour/base/RepeatingBehaviour.class",
                PatchS50Jar24::patchRepeatingBehaviourChild);
            case KOTLINADDONS_JAR -> {
                byte[] nestedRaw = entryData.get(ATMO_JIJ);
                if (nestedRaw == null) {
                    throw new IllegalStateException("PRECONDITION_MISSING_JIJ: " + ATMO_JIJ);
                }
                byte[] nestedOut = patchNestedJar(nestedRaw, apply,
                    "com/possible_triangle/atmosphere/impl/LocalWeather.class",
                    PatchS50Jar24::patchAtmosphereLocalWeather);
                if (nestedOut != null) {
                    replacements.put(ATMO_JIJ, nestedOut);
                    System.out.printf("  JIJ=%s state=%s%n", ATMO_JIJ, apply ? "PATCHED" : "PENDING");
                } else {
                    System.out.printf("  JIJ=%s state=ALREADY_PATCHED%n", ATMO_JIJ);
                }
            }
            default -> { return false; }
        }

        if (replacements.isEmpty()) return false;
        if (!apply) return true;

        byte[] rebuilt = rebuildZip(orig.length + 65536, entries, entryData, replacements, true);
        Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".s50tmp");
        Files.write(tmp, rebuilt);
        verifyZipReadable(tmp);
        atomicMove(tmp, jarPath);
        return true;
    }

    private static byte[] patchNestedJar(byte[] nestedBytes, boolean apply,
                                         String targetEntry, ClassTransform xf) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(nestedBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (entryData.containsKey(nm)) {
                    throw new IllegalStateException("Duplicate entry in nested JAR: " + nm);
                }
                entries.add(ze);
                entryData.put(nm, zis.readAllBytes());
            }
        }
        byte[] raw = entryData.get(targetEntry);
        if (raw == null) {
            throw new IllegalStateException("PRECONDITION_MISSING_NESTED_CLASS: " + targetEntry);
        }
        byte[] out = xf.apply(raw, apply);
        if (out == null) return null;
        if (!apply) return new byte[0];
        Map<String, byte[]> repl = Map.of(targetEntry, out);
        return rebuildZip(nestedBytes.length + 8192, entries, entryData, repl, false);
    }

    private static byte[] rebuildZip(int cap, List<ZipEntry> entries, Map<String, byte[]> entryData,
                                     Map<String, byte[]> replacements, boolean storeJij) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(cap);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSignatureEntry(nm)) continue;
                byte[] data = replacements.getOrDefault(nm, entryData.get(nm));
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) out.setLastModifiedTime(ze.getLastModifiedTime());
                String low = nm.toLowerCase(Locale.ROOT);
                boolean forceStore = ze.isDirectory()
                    || ze.getMethod() == ZipEntry.STORED
                    || (storeJij && low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar"));
                int method = forceStore ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!ze.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    private static void verifyZipReadable(Path path) throws IOException {
        try (ZipFile zf = new ZipFile(path.toFile())) {
            Set<String> seen = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) {
                    throw new IOException("Duplicate entry in rebuilt ZIP: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    is.readAllBytes();
                }
            }
        }
    }

    private static void atomicMove(Path tmp, Path dst) throws Exception {
        IOException last = null;
        for (int attempt = 0; attempt < 8; attempt++) {
            try {
                Files.move(tmp, dst, StandardCopyOption.REPLACE_EXISTING);
                return;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        Files.deleteIfExists(tmp);
        throw last;
    }

    private static void patchEntry(Map<String, byte[]> entryData, Map<String, byte[]> replacements,
                                   boolean apply, String entry, ClassTransform xf) throws Exception {
        byte[] raw = entryData.get(entry);
        if (raw == null) {
            throw new IllegalStateException("PRECONDITION_MISSING_ENTRY: " + entry);
        }
        byte[] out = xf.apply(raw, apply);
        if (out != null) {
            replacements.put(entry, out);
            System.out.printf("  CLASS=%s state=%s%n", entry, apply ? "PATCHED" : "PENDING");
        } else {
            System.out.printf("  CLASS=%s state=ALREADY_PATCHED%n", entry);
        }
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    // HARD INVARIANT: read with 0 (never EXPAND_FRAMES) and write with COMPUTE_MAXS ONLY!
    private static byte[] writeAndVerify(ClassReader origCr, ClassNode cn) {
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major version > 69: " + cn.name + " v=" + cn.version);
        }
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // 1. CheckClassAdapter + BasicVerifier
        ClassNode chk = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(new CheckClassAdapter(chk, false), 0);

        // 2. Duplicate (name, desc) member check
        Set<String> fKeys = new HashSet<>();
        for (FieldNode fn : chk.fields) {
            String k = fn.name + ":" + fn.desc;
            if (!fKeys.add(k)) {
                throw new IllegalStateException("Duplicate field in " + chk.name + ": " + k);
            }
        }
        Set<String> mKeys = new HashSet<>();
        for (MethodNode mn : chk.methods) {
            String k = mn.name + mn.desc;
            if (!mKeys.add(k)) {
                throw new IllegalStateException("Duplicate method in " + chk.name + ": " + k);
            }
        }

        // 3. BasicVerifier on every method
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException ex) {
                throw new RuntimeException(
                    "BasicVerifier failed on " + chk.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("PRECONDITION_MISSING_METHOD: " + cn.name + "." + name + desc);
    }

    private static FieldNode reqField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return fn;
        }
        throw new IllegalStateException("PRECONDITION_MISSING_FIELD: " + cn.name + "." + name);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String marker) {
        if (!hasField(cn, marker)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                marker, "Z", null, Integer.valueOf(1)));
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode x = n == null ? null : n.getNext(); x != null; x = x.getNext()) {
            if (!(x instanceof LabelNode) && !(x instanceof LineNumberNode) && !(x instanceof FrameNode)) {
                return x;
            }
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode x = n == null ? null : n.getPrevious(); x != null; x = x.getPrevious()) {
            if (!(x instanceof LabelNode) && !(x instanceof LineNumberNode) && !(x instanceof FrameNode)) {
                return x;
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // 1a. SuperMartijn642: ChiselingRecipeDatapackPlugin.mutateRecipes (A1-T12)
    //     Return cleanly when chiselingRecipes == null; mark field volatile.
    // -------------------------------------------------------------------------
    private static byte[] patchRechiseledDatapackPlugin(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String marker = "oalgo$S50_J24_RECHISELED";
        if (hasField(cn, marker)) return null;

        FieldNode fn = reqField(cn, "chiselingRecipes");
        MethodNode mn = reqMethod(cn, "mutateRecipes",
            "(Lcom/supermartijn642/rechiseled/api/chiseling/plugin/ChiselingRecipeMutationContext;)V");

        // Locate: NEW IllegalStateException; DUP; LDC "Chiseling recipes have not been loaded!";
        //         INVOKESPECIAL <init>; ATHROW
        AbstractInsnNode newInsn = null, dupInsn = null, ldcInsn = null, initInsn = null, throwInsn = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && "java/lang/IllegalStateException".equals(ti.desc)) {
                AbstractInsnNode a1 = nextReal(ti);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                AbstractInsnNode a4 = nextReal(a3);
                if (a1 != null && a1.getOpcode() == Opcodes.DUP
                        && a2 instanceof LdcInsnNode ldc && "Chiseling recipes have not been loaded!".equals(ldc.cst)
                        && a3 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/lang/IllegalStateException".equals(mi.owner) && "<init>".equals(mi.name)
                        && a4 != null && a4.getOpcode() == Opcodes.ATHROW) {
                    newInsn = ti;
                    dupInsn = a1;
                    ldcInsn = a2;
                    initInsn = a3;
                    throwInsn = a4;
                    break;
                }
            }
        }
        if (newInsn == null) {
            throw new IllegalStateException("PRECONDITION: missing IllegalStateException guard in mutateRecipes");
        }
        if (!apply) return new byte[0];

        fn.access |= Opcodes.ACC_VOLATILE;
        mn.instructions.insertBefore(newInsn, new InsnNode(Opcodes.RETURN));
        mn.instructions.remove(newInsn);
        mn.instructions.remove(dupInsn);
        mn.instructions.remove(ldcInsn);
        mn.instructions.remove(initInsn);
        mn.instructions.remove(throwInsn);
        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 1b/1c. SuperMartijn642 Fusion: ModelTypeRegistryImpl / TextureTypeRegistryImpl
    //        Mark static `finalized` volatile for safe DCL & HashMap publication.
    // -------------------------------------------------------------------------
    private static byte[] patchVolatileFinalized(byte[] raw, boolean apply, String marker) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (hasField(cn, marker)) return null;
        FieldNode fn = reqField(cn, "finalized");
        if (!"Z".equals(fn.desc) || (fn.access & Opcodes.ACC_STATIC) == 0) {
            throw new IllegalStateException("PRECONDITION: unexpected finalized field in " + cn.name);
        }
        if (!apply) return new byte[0];

        fn.access |= Opcodes.ACC_VOLATILE;
        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 2. GlitchCore (SereneSeasons): RandomUpdateHandler.onWorldTick (A4-J24a)
    //    Throttle chunk-melt iteration to every 4th tick ((gameTime & 3L) == 0L)
    //    and scale meltRand = Math.min(1.0f, meltRand * 4.0f). Zero new frames!
    // -------------------------------------------------------------------------
    private static byte[] patchSereneSeasonsThrottle(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String marker = "oalgo$S50_J24_SS_MELT4";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "onWorldTick", "(Lglitchcore/event/TickEvent$Level;)V");

        // Locate: ICONST_1; IFEQ lRet; ALOAD 1; INVOKEVIRTUAL ServerLevel.getChunkSource
        AbstractInsnNode iconst1 = null;
        JumpInsnNode ifeq = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode a1 = nextReal(n);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                if (a1 instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ
                        && a2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                        && a3 instanceof MethodInsnNode mi && "getChunkSource".equals(mi.name)) {
                    iconst1 = n;
                    ifeq = jmp;
                    break;
                }
            }
        }
        if (iconst1 == null || ifeq == null) {
            throw new IllegalStateException("PRECONDITION: missing ICONST_1/IFEQ anchor in RandomUpdateHandler.onWorldTick");
        }
        if (!apply) return new byte[0];

        LabelNode lRet = ifeq.label;
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getGameTime", "()J", false));
        repl.add(new LdcInsnNode(Long.valueOf(3L)));
        repl.add(new InsnNode(Opcodes.LAND));
        repl.add(new InsnNode(Opcodes.LCONST_0));
        repl.add(new InsnNode(Opcodes.LCMP));
        repl.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        repl.add(new VarInsnNode(Opcodes.FLOAD, 5));
        repl.add(new LdcInsnNode(Float.valueOf(4.0f)));
        repl.add(new InsnNode(Opcodes.FMUL));
        repl.add(new InsnNode(Opcodes.FCONST_1));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
        repl.add(new VarInsnNode(Opcodes.FSTORE, 5));

        mn.instructions.insertBefore(iconst1, repl);
        mn.instructions.remove(iconst1);
        mn.instructions.remove(ifeq);
        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 4c. Balm (FarmingForBlockheads): MarketBlock.getShape (A4-J24b)
    //     Lazily cache the 4 constant UPPER VoxelShapes instead of allocating
    //     new VoxelShape[4] + 4x Block.box() on every getShape() call.
    // -------------------------------------------------------------------------
    private static byte[] patchMarketBlockGetShape(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "net/blay09/mods/farmingforblockheads/block/MarketBlock";
        String shapeCls = "net/minecraft/world/phys/shapes/VoxelShape";
        String shapeArr = "[L" + shapeCls + ";";
        String marker = "oalgo$S50_J24_MARKET_SHAPE";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "getShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)L" + shapeCls + ";");

        // Locate: ICONST_4; ANEWARRAY VoxelShape ... ASTORE 5
        AbstractInsnNode start = null;
        VarInsnNode astore5 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ICONST_4) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY && shapeCls.equals(ti.desc)) {
                    start = n;
                    for (AbstractInsnNode c = ti.getNext(); c != null; c = c.getNext()) {
                        if (c instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5) {
                            astore5 = vi;
                            break;
                        }
                    }
                    break;
                }
            }
        }
        if (start == null || astore5 == null) {
            throw new IllegalStateException("PRECONDITION: missing VoxelShape[4] allocation in MarketBlock.getShape");
        }
        if (!apply) return new byte[0];

        // Replace ICONST_4 .. (before ASTORE 5) with INVOKESTATIC oalgo$getUpperShapes()
        AbstractInsnNode cur = start;
        while (cur != astore5) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }
        mn.instructions.insertBefore(astore5, new MethodInsnNode(
            Opcodes.INVOKESTATIC, owner, "oalgo$getUpperShapes", "()" + shapeArr, false));

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$UPPER_SHAPES", shapeArr, null, null));

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getUpperShapes", "()" + shapeArr, null, null);
        {
            LabelNode lMiss = new LabelNode();
            InsnList il = helper.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$UPPER_SHAPES", shapeArr));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{shapeArr}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, shapeCls));
            // [0]: Block.box(0, 0, 0, 16, 13, 11)
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new LdcInsnNode(Double.valueOf(16.0d)));
            il.add(new LdcInsnNode(Double.valueOf(13.0d)));
            il.add(new LdcInsnNode(Double.valueOf(11.0d)));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)L" + shapeCls + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            // [1]: Block.box(5, 0, 0, 16, 13, 16)
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new LdcInsnNode(Double.valueOf(5.0d)));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new LdcInsnNode(Double.valueOf(16.0d)));
            il.add(new LdcInsnNode(Double.valueOf(13.0d)));
            il.add(new LdcInsnNode(Double.valueOf(16.0d)));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)L" + shapeCls + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            // [2]: Block.box(0, 0, 5, 16, 13, 16)
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new LdcInsnNode(Double.valueOf(5.0d)));
            il.add(new LdcInsnNode(Double.valueOf(16.0d)));
            il.add(new LdcInsnNode(Double.valueOf(13.0d)));
            il.add(new LdcInsnNode(Double.valueOf(16.0d)));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)L" + shapeCls + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            // [3]: Block.box(0, 0, 0, 11, 13, 16)
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new LdcInsnNode(Double.valueOf(11.0d)));
            il.add(new LdcInsnNode(Double.valueOf(13.0d)));
            il.add(new LdcInsnNode(Double.valueOf(16.0d)));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "box", "(DDDDDD)L" + shapeCls + ";", false));
            il.add(new InsnNode(Opcodes.AASTORE));

            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$UPPER_SHAPES", shapeArr));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(helper);

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 2a & 3a. Replace Transaction.openRoot() -> Transaction.open(getCurrentOpenedTransaction())
    // -------------------------------------------------------------------------
    private static byte[] patchOpenRootMethod(byte[] raw, boolean apply,
                                              String methodName, String methodDesc, String marker) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (hasField(cn, marker)) return null;
        MethodNode mn = reqMethod(cn, methodName, methodDesc);

        List<MethodInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && TX_CLS.equals(mi.owner) && "openRoot".equals(mi.name)
                    && ("()L" + TX_CLS + ";").equals(mi.desc)) {
                hits.add(mi);
            }
        }
        if (hits.isEmpty()) {
            throw new IllegalStateException("PRECONDITION: missing Transaction.openRoot() in " + cn.name + "." + methodName);
        }
        if (!apply) return new byte[0];

        for (MethodInsnNode mi : hits) {
            mn.instructions.insertBefore(mi, new MethodInsnNode(
                Opcodes.INVOKESTATIC, TX_CLS, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
            mi.name = "open";
            mi.desc = "(L" + TX_CTX + ";)L" + TX_CLS + ";";
        }
        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 3b. Balm (CookingForBlockheads): ItemHandlerIngredientToken.consume() / restore()
    //     Replace ACONST_NULL + Transaction.open(TransactionContext) with
    //     Transaction.getCurrentOpenedTransaction() + Transaction.open(TransactionContext).
    // -------------------------------------------------------------------------
    private static byte[] patchCfbNullTransaction(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String marker = "oalgo$S50_J24_CFB_TX";
        if (hasField(cn, marker)) return null;

        MethodNode consumeM = reqMethod(cn, "consume", "()Lnet/minecraft/world/item/ItemStack;");
        MethodNode restoreM = reqMethod(cn, "restore",
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;");

        List<AbstractInsnNode> nullInsns = new ArrayList<>();
        for (MethodNode mn : List.of(consumeM, restoreM)) {
            int found = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && TX_CLS.equals(mi.owner) && "open".equals(mi.name)
                        && ("(L" + TX_CTX + ";)L" + TX_CLS + ";").equals(mi.desc)) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev != null && prev.getOpcode() == Opcodes.ACONST_NULL) {
                        nullInsns.add(prev);
                        found++;
                    }
                }
            }
            if (found != 1) {
                throw new IllegalStateException("PRECONDITION: expected 1 Transaction.open(null) in " + mn.name + ", got " + found);
            }
        }
        if (!apply) return new byte[0];

        for (AbstractInsnNode nullInsn : nullInsns) {
            AbstractInsnNode repl = new MethodInsnNode(
                Opcodes.INVOKESTATIC, TX_CLS, "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false);
            // Find owning method instruction list
            if (consumeM.instructions.contains(nullInsn)) {
                consumeM.instructions.set(nullInsn, repl);
            } else {
                restoreM.instructions.set(nullInsn, repl);
            }
        }
        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // Shared helper generator: private static ModelPart oalgo$findDescendant(List, String)
    // -------------------------------------------------------------------------
    private static MethodNode makeFindDescendantHelper() {
        String mp = "net/minecraft/client/model/geom/ModelPart";
        MethodNode h = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$findDescendant", "(Ljava/util/List;Ljava/lang/String;)L" + mp + ";", null, null);
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        InsnList il = h.instructions;

        // int i = 0, n = parts.size();
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, mp));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "hasChild", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "getChild", "(Ljava/lang/String;)L" + mp + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"java/util/List", "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        return h;
    }

    // -------------------------------------------------------------------------
    // 2b. SharedLibs: AnimatedModel.getAnyDescendantWithName(String) -> zero-stream loop
    //     (Interface class: do NOT add private fields; detect idempotency via stream call.)
    // -------------------------------------------------------------------------
    private static byte[] patchAnimatedModel(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "com/blackgear/platform/client/animator/AnimatedModel";
        String mp = "net/minecraft/client/model/geom/ModelPart";
        MethodNode mn = reqMethod(cn, "getAnyDescendantWithName", "(Ljava/lang/String;)Ljava/util/Optional;");

        boolean hasStream = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "stream".equals(mi.name) && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) return null;
        if (!apply) return new byte[0];

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        InsnList il = mn.instructions;

        // List<ModelPart> parts = this.root().getAllParts();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, owner, "root", "()L" + mp + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "getAllParts", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{owner, "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, mp));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "hasChild", "(Ljava/lang/String;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "getChild", "(Ljava/lang/String;)L" + mp + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable",
            "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{owner, "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{owner, "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 2c. SharedLibs: MathAnimator.animate(Model, float, MathAnimator)
    //     Hoist getAllParts() once + zero-stream/zero-Optional bone lookup + indexed loops.
    // -------------------------------------------------------------------------
    private static byte[] patchMathAnimator(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "com/blackgear/platform/client/animator/MathAnimator";
        String modelCls = "net/minecraft/client/model/Model";
        String mp = "net/minecraft/client/model/geom/ModelPart";
        String chanCls = "com/blackgear/platform/client/animator/AnimatedChannel";
        String ptCls = "com/blackgear/platform/client/animator/AnimatedPoint";
        String tgtCls = "net/minecraft/client/animation/AnimationChannel$Target";
        String marker = "oalgo$S50_J24_MATH_ANIM";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "animate", "(L" + modelCls + ";FL" + owner + ";)V");
        if (!apply) return new byte[0];

        if (!hasMethod(cn, "oalgo$findDescendant")) {
            cn.methods.add(makeFindDescendantHelper());
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // Locals:
        // 0: Model, 1: float ageInTicks, 2: MathAnimator
        // 3: Map bones, 4: float sec, 5: Vector3f vec, 6: List allParts, 7: Iterator entryIt
        // 8: Map.Entry entry, 9: ModelPart part, 10: List channels, 11: int ci, 12: int cnLen
        // 13: AnimatedPoint[] targets, 14: int ti, 15: int tnLen, 16: AnimatedPoint pt
        LabelNode lBoneLoop = new LabelNode();
        LabelNode lChanLoop = new LabelNode();
        LabelNode lPtLoop = new LabelNode();
        LabelNode lChanNext = new LabelNode();
        LabelNode lRet = new LabelNode();
        InsnList il = mn.instructions;

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "animationsByBone", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new LdcInsnNode(Float.valueOf(20.0f)));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new VarInsnNode(Opcodes.FSTORE, 4));

        il.add(new TypeInsnNode(Opcodes.NEW, "org/joml/Vector3f"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "org/joml/Vector3f", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, modelCls, "root", "()L" + mp + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "getAllParts", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        Object[] boneLocals = new Object[]{
            modelCls, Opcodes.FLOAT, owner, "java/util/Map", Opcodes.FLOAT, "org/joml/Vector3f", "java/util/List", "java/util/Iterator"
        };
        il.add(lBoneLoop);
        il.add(new FrameNode(Opcodes.F_FULL, boneLocals.length, boneLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$findDescendant",
            "(Ljava/util/List;Ljava/lang/String;)L" + mp + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBoneLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));

        Object[] chanLocals = new Object[]{
            modelCls, Opcodes.FLOAT, owner, "java/util/Map", Opcodes.FLOAT, "org/joml/Vector3f",
            "java/util/List", "java/util/Iterator", "java/util/Map$Entry", mp, "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lChanLoop);
        il.add(new FrameNode(Opcodes.F_FULL, chanLocals.length, chanLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBoneLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, chanCls));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, chanCls, "targets", "()[L" + ptCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));

        Object[] ptLocals = new Object[]{
            modelCls, Opcodes.FLOAT, owner, "java/util/Map", Opcodes.FLOAT, "org/joml/Vector3f",
            "java/util/List", "java/util/Iterator", "java/util/Map$Entry", mp, "java/util/List",
            Opcodes.INTEGER, Opcodes.INTEGER, "[L" + ptCls + ";", Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lPtLoop);
        il.add(new FrameNode(Opcodes.F_FULL, ptLocals.length, ptLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lChanNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ptCls, "getX", "(F)F", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ptCls, "getY", "(F)F", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new VarInsnNode(Opcodes.FLOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ptCls, "getZ", "(F)F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/joml/Vector3f", "set", "(FFF)Lorg/joml/Vector3f;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ptCls, "target", "()L" + tgtCls + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, tgtCls, "apply", "(L" + mp + ";Lorg/joml/Vector3f;)V", true));

        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPtLoop));

        il.add(lChanNext);
        il.add(new FrameNode(Opcodes.F_FULL, chanLocals.length, chanLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lChanLoop));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{modelCls, Opcodes.FLOAT, owner, "java/util/Map"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 2d. SharedLibs: KeyframeAnimations.animate(...)
    //     Hoist getAllParts() once + zero-stream/zero-Optional/zero-Consumer loops.
    // -------------------------------------------------------------------------
    private static byte[] patchKeyframeAnimations(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "com/blackgear/platform/client/animator/v2/KeyframeAnimations";
        String modelCls = "net/minecraft/client/model/Model";
        String defCls = "com/blackgear/platform/client/animator/v2/AnimationDefinition";
        String queryCls = "com/blackgear/platform/client/animator/v2/AnimationChannel$Query";
        String chanCls = "com/blackgear/platform/client/animator/v2/AnimationChannel";
        String mp = "net/minecraft/client/model/geom/ModelPart";
        String marker = "oalgo$S50_J24_KF_ANIM";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "animate",
            "(L" + modelCls + ";L" + defCls + ";FJFLorg/joml/Vector3f;)V");
        reqMethod(cn, "lambda$animate$4",
            "(FLorg/joml/Vector3f;L" + queryCls + ";FL" + mp + ";L" + chanCls + ";)V");

        // Capture the existing InvokeDynamic for AnimationChannel$Query (`animTime`)
        InvokeDynamicInsnNode queryIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && "animTime".equals(indy.name)) {
                queryIndy = (InvokeDynamicInsnNode) indy.clone(null);
                break;
            }
        }
        if (queryIndy == null) {
            throw new IllegalStateException("PRECONDITION: missing animTime InvokeDynamic in KeyframeAnimations.animate");
        }
        if (!apply) return new byte[0];

        if (!hasMethod(cn, "oalgo$findDescendant")) {
            cn.methods.add(makeFindDescendantHelper());
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        // Param slots:
        // 0: Model, 1: AnimationDefinition, 2: float animTime, 3-4: long millis, 5: float scale, 6: Vector3f scratch
        // Locals:
        // 7: Map bones, 8: float elapsed, 9: Query query, 10: List allParts, 11: Iterator it
        // 12: Map.Entry entry, 13: ModelPart part, 14: List channels, 15: int i, 16: int n
        LabelNode lBoneLoop = new LabelNode();
        LabelNode lChanLoop = new LabelNode();
        LabelNode lRet = new LabelNode();
        InsnList il = mn.instructions;

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, defCls, "boneAnimations", "()Ljava/util/Map;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "getElapsedSeconds", "(L" + defCls + ";J)F", false));
        il.add(new VarInsnNode(Opcodes.FSTORE, 8));

        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(queryIndy);
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, modelCls, "root", "()L" + mp + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mp, "getAllParts", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        Object[] boneLocals = new Object[]{
            modelCls, defCls, Opcodes.FLOAT, Opcodes.LONG, Opcodes.FLOAT, "org/joml/Vector3f",
            "java/util/Map", Opcodes.FLOAT, queryCls, "java/util/List", "java/util/Iterator"
        };
        il.add(lBoneLoop);
        il.add(new FrameNode(Opcodes.F_FULL, boneLocals.length, boneLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$findDescendant",
            "(Ljava/util/List;Ljava/lang/String;)L" + mp + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBoneLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 14));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16));

        Object[] chanLocals = new Object[]{
            modelCls, defCls, Opcodes.FLOAT, Opcodes.LONG, Opcodes.FLOAT, "org/joml/Vector3f",
            "java/util/Map", Opcodes.FLOAT, queryCls, "java/util/List", "java/util/Iterator",
            "java/util/Map$Entry", mp, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(lChanLoop);
        il.add(new FrameNode(Opcodes.F_FULL, chanLocals.length, chanLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBoneLoop));

        il.add(new VarInsnNode(Opcodes.FLOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.FLOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, chanCls));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "lambda$animate$4",
            "(FLorg/joml/Vector3f;L" + queryCls + ";FL" + mp + ";L" + chanCls + ";)V", false));

        il.add(new IincInsnNode(15, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lChanLoop));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{modelCls, defCls, Opcodes.FLOAT, Opcodes.LONG, Opcodes.FLOAT, "org/joml/Vector3f", "java/util/Map"},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 4a. Iceberg: ConfigValueWrapper
    //     - ConcurrentHashMap for all 4 static field maps
    //     - Synchronized atomic per-class field init (publishes cachedValueFields LAST)
    //     - Cached EnumValue.clazz Field
    //     - Single ConcurrentHashMap.get on hot path
    // -------------------------------------------------------------------------
    private static byte[] patchConfigValueWrapper(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "com/anthonyhilyard/iceberg/neoforge/config/ConfigValueWrapper";
        String specCls = "com/anthonyhilyard/iceberg/neoforge/config/NeoForgeIcebergConfigSpec";
        String cvCls = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
        String enumValCls = "net/neoforged/neoforge/common/ModConfigSpec$EnumValue";
        String intValCls = "net/neoforged/neoforge/common/ModConfigSpec$IntValue";
        String longValCls = "net/neoforged/neoforge/common/ModConfigSpec$LongValue";
        String dblValCls = "net/neoforged/neoforge/common/ModConfigSpec$DoubleValue";
        String loadedCfg = "net/neoforged/fml/config/IConfigSpec$ILoadedConfig";
        String commentCfg = "com/electronwill/nightconfig/core/CommentedConfig";
        String unsafeUtil = "com/anthonyhilyard/iceberg/util/UnsafeUtil";
        String marker = "oalgo$S50_J24_CVW";
        if (hasField(cn, marker)) return null;

        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        MethodNode getM = reqMethod(cn, "get", "()Ljava/lang/Object;");
        reqMethod(cn, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;");
        reqMethod(cn, "getRawEnum",
            "(Lcom/electronwill/nightconfig/core/Config;Ljava/util/List;Ljava/lang/Class;Ljava/util/function/Supplier;)Ljava/lang/Enum;");

        int mapCalls = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/google/common/collect/Maps".equals(mi.owner) && "newHashMap".equals(mi.name)) {
                mapCalls++;
            }
        }
        if (mapCalls != 4) {
            throw new IllegalStateException("PRECONDITION: expected 4 Maps.newHashMap() in ConfigValueWrapper.<clinit>, got " + mapCalls);
        }
        if (!apply) return new byte[0];

        // 1) Replace Maps.newHashMap() with new ConcurrentHashMap()
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "com/google/common/collect/Maps".equals(mi.owner) && "newHashMap".equals(mi.name)) {
                InsnList chm = new InsnList();
                chm.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
                chm.add(new InsnNode(Opcodes.DUP));
                chm.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
                clinit.instructions.insertBefore(mi, chm);
                clinit.instructions.remove(mi);
            }
            n = next;
        }

        // 2) Add cached volatile EnumValue.clazz field + helper methods
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
            "oalgo$enumClazzField", "Ljava/lang/reflect/Field;", null, null));

        // private static synchronized Field oalgo$ensureFields(Class<?> cls)
        MethodNode ensureM = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
            "oalgo$ensureFields", "(Ljava/lang/Class;)Ljava/lang/reflect/Field;", null, null);
        {
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lPutDef = new LabelNode();
            LabelNode lPutSpec = new LabelNode();
            LabelNode lPutCached = new LabelNode();
            LabelNode lRetCached = new LabelNode();
            ensureM.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));
            InsnList il = ensureM.instructions;

            // Field existing = cachedValueFields.get(cls); if (existing != null) return existing;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "cachedValueFields", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Field"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lTryStart));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lTryStart);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
            // path
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("path"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPutDef));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "pathFields", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));

            // defaultSupplier
            il.add(lPutDef);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("defaultSupplier"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPutSpec));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "defaultSupplierFields", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));

            // spec
            il.add(lPutSpec);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("spec"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lPutCached));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "specFields", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));

            // cachedValue PUBLISHED LAST (ensures readers seeing non-null cachedValue see all 4 maps populated!)
            il.add(lPutCached);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new LdcInsnNode("cachedValue"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "findField", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetCached));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "cachedValueFields", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRetCached);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lTryEnd);

            il.add(lCatch);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Class", "java/lang/reflect/Field"}, 1, new Object[]{"java/lang/Exception"}));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/anthonyhilyard/iceberg/Iceberg", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/exception/ExceptionUtils", "getStackTrace", "(Ljava/lang/Throwable;)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;)V", true));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(ensureM);

        // private static Field oalgo$getEnumClazzField() throws NoSuchFieldException
        MethodNode enumFieldM = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$getEnumClazzField", "()Ljava/lang/reflect/Field;", null, new String[]{"java/lang/NoSuchFieldException"});
        {
            LabelNode lMiss = new LabelNode();
            InsnList il = enumFieldM.instructions;
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$enumClazzField", "Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lMiss);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/reflect/Field"}, 0, new Object[]{}));
            il.add(new LdcInsnNode(Type.getObjectType(enumValCls)));
            il.add(new LdcInsnNode("clazz"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$enumClazzField", "Ljava/lang/reflect/Field;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
        }
        cn.methods.add(enumFieldM);

        // 3) Rebuild get() cleanly with explicit F_FULL FrameNodes
        getM.instructions.clear();
        getM.tryCatchBlocks.clear();
        if (getM.localVariables != null) getM.localVariables.clear();

        LabelNode lHaveField = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lFail = new LabelNode();
        LabelNode lSpecOk = new LabelNode();
        LabelNode lSpecDone = new LabelNode();
        LabelNode lLoadedOk = new LabelNode();
        LabelNode lLoadedDone = new LabelNode();
        LabelNode lNotEnum = new LabelNode();
        LabelNode lCheckLong = new LabelNode();
        LabelNode lCheckDbl = new LabelNode();
        LabelNode lNumDone = new LabelNode();
        LabelNode lReturnVal = new LabelNode();

        getM.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));
        InsnList il = getM.instructions;

        // Locals: 0: this, 1: Class cls, 2: Field cachedField, 3: Object val,
        //         4: NeoForgeIcebergConfigSpec spec, 5: List path, 6: Supplier defSup, 7: Object raw, 8: Number num
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "cachedValueFields", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Field"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveField));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$ensureFields", "(Ljava/lang/Class;)Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lHaveField);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFail));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lReturnVal));

        // spec
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "specFields", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Field"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, unsafeUtil, "getField", "(Ljava/lang/reflect/Field;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, specCls));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Preconditions.checkState(spec != null, ...)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lSpecOk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSpecDone));
        il.add(lSpecOk);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object", specCls}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lSpecDone);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object", specCls}, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new LdcInsnNode("Cannot get config value before spec is built."));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/base/Preconditions", "checkState", "(ZLjava/lang/Object;)V", false));

        // Preconditions.checkState(spec.loadedConfig() != null, ...)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specCls, "loadedConfig", "()L" + loadedCfg + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lLoadedOk));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoadedDone));
        il.add(lLoadedOk);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object", specCls}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lLoadedDone);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object", specCls}, 1, new Object[]{Opcodes.INTEGER}));
        il.add(new LdcInsnNode("Cannot get config value before config is loaded."));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/base/Preconditions", "checkState", "(ZLjava/lang/Object;)V", false));

        // path & defaultSupplier
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "pathFields", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Field"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, unsafeUtil, "getField", "(Ljava/lang/reflect/Field;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "defaultSupplierFields", "Ljava/util/Map;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/reflect/Field"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, unsafeUtil, "getField", "(Ljava/lang/reflect/Field;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Supplier"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specCls, "loadedConfig", "()L" + loadedCfg + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, loadedCfg, "config", "()L" + commentCfg + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, commentCfg, "getOrElse",
            "(Ljava/util/List;Ljava/util/function/Supplier;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // EnumValue special handling using cached oalgo$getEnumClazzField()
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getObjectType(enumValCls)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNotEnum));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, specCls, "loadedConfig", "()L" + loadedCfg + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, loadedCfg, "config", "()L" + commentCfg + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$getEnumClazzField", "()Ljava/lang/reflect/Field;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, unsafeUtil, "getField", "(Ljava/lang/reflect/Field;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Class"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getRawEnum",
            "(Lcom/electronwill/nightconfig/core/Config;Ljava/util/List;Ljava/lang/Class;Ljava/util/function/Supplier;)Ljava/lang/Enum;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        Object[] rawLocals = new Object[]{
            owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object",
            specCls, "java/util/List", "java/util/function/Supplier", "java/lang/Object"
        };
        il.add(lNotEnum);
        il.add(new FrameNode(Opcodes.F_FULL, rawLocals.length, rawLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Number"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNumDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getObjectType(intValCls)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckLong));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "intValue", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNumDone));

        Object[] numLocals = new Object[]{
            owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object",
            specCls, "java/util/List", "java/util/function/Supplier", "java/lang/Object", "java/lang/Number"
        };
        il.add(lCheckLong);
        il.add(new FrameNode(Opcodes.F_FULL, numLocals.length, numLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getObjectType(longValCls)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCheckDbl));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "longValue", "()J", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, lNumDone));

        il.add(lCheckDbl);
        il.add(new FrameNode(Opcodes.F_FULL, numLocals.length, numLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode(Type.getObjectType(dblValCls)));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNumDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "doubleValue", "()D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "valueOf", "(D)Ljava/lang/Double;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lNumDone);
        il.add(new FrameNode(Opcodes.F_FULL, rawLocals.length, rawLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "configValue", "L" + cvCls + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, unsafeUtil, "setField",
            "(Ljava/lang/reflect/Field;Ljava/lang/Object;Ljava/lang/Object;)V", false));

        il.add(lReturnVal);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field", "java/lang/Object"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field"}, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/anthonyhilyard/iceberg/Iceberg", "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/exception/ExceptionUtils", "getStackTrace", "(Ljava/lang/Throwable;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;)V", true));

        il.add(lFail);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{owner, "java/lang/Class", "java/lang/reflect/Field"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/google/common/base/Preconditions", "checkState", "(Z)V", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 4b. Iceberg: Selectors.itemMatches ($tag branch)
    //     Replace O(numTags) BuiltInRegistries.ITEM.getTags().filter(Identifier.parse)
    //     with O(1) bounded ConcurrentHashMap<String, Object> TagKey cache +
    //     stack.typeHolder().is(tagKey) using Identifier.tryParse.
    // -------------------------------------------------------------------------
    private static byte[] patchIcebergSelectors(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "com/anthonyhilyard/iceberg/util/Selectors";
        String stackCls = "net/minecraft/world/item/ItemStack";
        String provCls = "net/minecraft/core/HolderLookup$Provider";
        String marker = "oalgo$S50_J24_SELECTORS";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "itemMatches",
            "(L" + stackCls + ";Ljava/lang/String;L" + provCls + ";)Z");
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");

        // Locate: LDC "$"; INVOKEVIRTUAL startsWith; IFEQ lNextSelector;
        //         GETSTATIC BuiltInRegistries.ITEM ... GOTO lFalse; lNextSelector: ...
        JumpInsnNode ifeqAfterDollar = null;
        JumpInsnNode gotoAtEndOfDollar = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "$".equals(ldc.cst)) {
                AbstractInsnNode a1 = nextReal(ldc);
                AbstractInsnNode a2 = nextReal(a1);
                if (a1 instanceof MethodInsnNode mi && "startsWith".equals(mi.name)
                        && a2 instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFEQ) {
                    // Verify BuiltInRegistries.ITEM.getTags() is inside the $ block
                    boolean sawGetTags = false;
                    JumpInsnNode lastGoto = null;
                    for (AbstractInsnNode cur = jmp.getNext(); cur != null && cur != jmp.label; cur = cur.getNext()) {
                        if (cur instanceof MethodInsnNode cmi && "getTags".equals(cmi.name)) {
                            sawGetTags = true;
                        }
                        if (cur instanceof JumpInsnNode cj && cj.getOpcode() == Opcodes.GOTO) {
                            lastGoto = cj;
                        }
                    }
                    if (sawGetTags && lastGoto != null) {
                        ifeqAfterDollar = jmp;
                        gotoAtEndOfDollar = lastGoto;
                        break;
                    }
                }
            }
        }
        if (ifeqAfterDollar == null || gotoAtEndOfDollar == null) {
            throw new IllegalStateException("PRECONDITION: missing $tag getTags() block in Selectors.itemMatches");
        }
        if (!apply) return new byte[0];

        LabelNode lFalse = gotoAtEndOfDollar.label;
        LabelNode lNextSelector = ifeqAfterDollar.label;

        // Remove all instructions strictly between ifeqAfterDollar and lNextSelector
        AbstractInsnNode cur = ifeqAfterDollar.getNext();
        while (cur != null && cur != lNextSelector) {
            AbstractInsnNode nx = cur.getNext();
            mn.instructions.remove(cur);
            cur = nx;
        }

        // Insert: if (oalgo$matchesTag(stack, selector)) return true; goto lFalse;
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$matchesTag",
            "(L" + stackCls + ";Ljava/lang/String;)Z", false));
        repl.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        repl.add(new InsnNode(Opcodes.ICONST_1));
        repl.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.insert(ifeqAfterDollar, repl);

        // CRITICAL FRAME FIX: original lNextSelector had F_CHOP popping Optional local from the
        // removed $tag block! Replace that FrameNode right after lNextSelector with explicit F_FULL
        // matching the 4 active locals [ItemStack, String, HolderLookup$Provider, String].
        boolean fixedNextFrame = false;
        for (AbstractInsnNode f = lNextSelector.getNext(); f != null; f = f.getNext()) {
            if (f instanceof FrameNode) {
                mn.instructions.set(f, new FrameNode(Opcodes.F_FULL, 4,
                    new Object[]{stackCls, "java/lang/String", provCls, "java/lang/String"},
                    0, new Object[]{}));
                fixedNextFrame = true;
                break;
            }
            if (!(f instanceof LabelNode) && !(f instanceof LineNumberNode)) break;
        }
        if (!fixedNextFrame) {
            throw new IllegalStateException("PRECONDITION: missing FrameNode after $tag block in Selectors.itemMatches");
        }

        // Add bounded tag key cache + invalid sentinel initialized in <clinit>
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$TAG_KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
            "oalgo$INVALID_TAG", "Ljava/lang/Object;", null, null));

        AbstractInsnNode clinitRet = null;
        for (AbstractInsnNode n = clinit.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                clinitRet = n;
                break;
            }
        }
        if (clinitRet == null) throw new IllegalStateException("PRECONDITION: missing RETURN in Selectors.<clinit>");
        InsnList initFields = new InsnList();
        initFields.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        initFields.add(new InsnNode(Opcodes.DUP));
        initFields.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        initFields.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$TAG_KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        initFields.add(new TypeInsnNode(Opcodes.NEW, "java/lang/Object"));
        initFields.add(new InsnNode(Opcodes.DUP));
        initFields.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        initFields.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$INVALID_TAG", "Ljava/lang/Object;"));
        clinit.instructions.insertBefore(clinitRet, initFields);

        // private static boolean oalgo$matchesTag(ItemStack stack, String selector)
        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$matchesTag", "(L" + stackCls + ";Ljava/lang/String;)Z", null, null);
        {
            LabelNode lHaveEntry = new LabelNode();
            LabelNode lNoClear = new LabelNode();
            LabelNode lValidId = new LabelNode();
            LabelNode lStoreEntry = new LabelNode();
            LabelNode lValidTag = new LabelNode();
            InsnList il = helper.instructions;

            // Object entry = oalgo$TAG_KEY_CACHE.get(selector);
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$TAG_KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveEntry));

            // if (oalgo$TAG_KEY_CACHE.size() >= 1024) oalgo$TAG_KEY_CACHE.clear();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$TAG_KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNoClear));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$TAG_KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));

            il.add(lNoClear);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{stackCls, "java/lang/String", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "tryParse",
                "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lValidId));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$INVALID_TAG", "Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new JumpInsnNode(Opcodes.GOTO, lStoreEntry));

            il.add(lValidId);
            il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{stackCls, "java/lang/String", "java/lang/Object", "net/minecraft/resources/Identifier"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ITEM",
                "Lnet/minecraft/resources/ResourceKey;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/tags/TagKey", "create",
                "(Lnet/minecraft/resources/ResourceKey;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/tags/TagKey;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            il.add(lStoreEntry);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{stackCls, "java/lang/String", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$TAG_KEY_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lHaveEntry);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{stackCls, "java/lang/String", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$INVALID_TAG", "Ljava/lang/Object;"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lValidTag));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lValidTag);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{stackCls, "java/lang/String", "java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, stackCls, "typeHolder", "()Lnet/minecraft/core/Holder;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/tags/TagKey"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "is",
                "(Lnet/minecraft/tags/TagKey;)Z", true));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        cn.methods.add(helper);

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 5a. Fzzy-Effects (SubtleEffects): ModelParticleGroup.extractRenderState
    //     Fast empty check + pre-sized ArrayList loop (zero Stream/lambda per frame).
    // -------------------------------------------------------------------------
    private static byte[] patchModelParticleGroup(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "einstein/subtle_effects/particle/group/ModelParticleGroup";
        String stateCls = "einstein/subtle_effects/particle/group/ModelParticleGroup$State";
        String mpCls = "einstein/subtle_effects/particle/ModelParticle";
        String rStateCls = "einstein/subtle_effects/particle/group/ModelParticleGroup$ModelParticleRenderState";
        String marker = "oalgo$S50_J24_MPG";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "extractRenderState",
            "(Lnet/minecraft/client/renderer/culling/Frustum;Lnet/minecraft/client/Camera;F)Lnet/minecraft/client/renderer/state/level/ParticleGroupRenderState;");
        if (!apply) return new byte[0];

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();

        LabelNode lNotEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList il = mn.instructions;

        // Queue q = this.particles;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "particles", "Ljava/util/Queue;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        il.add(new TypeInsnNode(Opcodes.NEW, stateCls));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, stateCls, "<init>", "(Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNotEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{owner, "net/minecraft/client/renderer/culling/Frustum", "net/minecraft/client/Camera", Opcodes.FLOAT, "java/util/Queue"},
            0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Queue", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        Object[] loopLocals = new Object[]{
            owner, "net/minecraft/client/renderer/culling/Frustum", "net/minecraft/client/Camera", Opcodes.FLOAT,
            "java/util/Queue", "java/util/ArrayList", "java/util/Iterator"
        };
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, mpCls));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mpCls, "extractState",
            "(Lnet/minecraft/client/Camera;F)L" + rStateCls + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, stateCls));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, stateCls, "<init>", "(Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 5b. Fzzy-Effects (SubtleEffects): EntityTickerManager
    //     - getTickersForEntity: replace map.values().stream().toList() with direct copy
    //     - getTicker(Entity, Class): iterate map.values() directly (zero list/stream alloc!)
    // -------------------------------------------------------------------------
    private static byte[] patchEntityTickerManager(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "einstein/subtle_effects/ticking/tickers/entity/EntityTickerManager";
        String tickerCls = "einstein/subtle_effects/ticking/tickers/entity/EntityTicker";
        String entityCls = "net/minecraft/world/entity/Entity";
        String i2o = "it/unimi/dsi/fastutil/ints/Int2ObjectMap";
        String objCol = "it/unimi/dsi/fastutil/objects/ObjectCollection";
        String marker = "oalgo$S50_J24_ETM";
        if (hasField(cn, marker)) return null;

        MethodNode getAll = reqMethod(cn, "getTickersForEntity", "(L" + entityCls + ";)Ljava/util/List;");
        MethodNode getOne = reqMethod(cn, "getTicker", "(L" + entityCls + ";Ljava/lang/Class;)L" + tickerCls + ";");
        reqField(cn, "TRACKED_ENTITIES");
        if (!apply) return new byte[0];

        // 1) Rebuild getTickersForEntity
        getAll.instructions.clear();
        getAll.tryCatchBlocks.clear();
        if (getAll.localVariables != null) getAll.localVariables.clear();
        {
            LabelNode lRetNull = new LabelNode();
            LabelNode lNotEmpty = new LabelNode();
            InsnList il = getAll.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "TRACKED_ENTITIES", "L" + i2o + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityCls, "getId", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, i2o, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, i2o));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, i2o, "values", "()L" + objCol + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, objCol, "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNotEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{entityCls, i2o, objCol}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "unmodifiableList", "(Ljava/util/List;)Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lRetNull);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{entityCls}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // 2) Rebuild getTicker(Entity, Class) -> zero list/stream allocation!
        getOne.instructions.clear();
        getOne.tryCatchBlocks.clear();
        if (getOne.localVariables != null) getOne.localVariables.clear();
        {
            LabelNode lLoop = new LabelNode();
            LabelNode lRetNull = new LabelNode();
            InsnList il = getOne.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "TRACKED_ENTITIES", "L" + i2o + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityCls, "getId", "()I", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, i2o, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, i2o));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, i2o, "values", "()L" + objCol + ";", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, objCol, "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            Object[] loopLocals = new Object[]{entityCls, "java/lang/Class", i2o, "java/util/Iterator"};
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRetNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, tickerCls));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lRetNull);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{entityCls, "java/lang/Class"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 6a. Fzzy-Effects (SubtleEffects): QuadParticleGroupMixin (A3-30)
    //     Fix corrupt delta-encoded StackMapTable frames (F_APPEND / F_SAME1 /
    //     F_CHOP) after the F_FULL fast-path merge frame in enhancedFrustumCull.
    // -------------------------------------------------------------------------
    private static byte[] patchQuadParticleGroupMixinFrames(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "einstein/subtle_effects/mixin/client/particle/QuadParticleGroupMixin";
        String marker = "oalgo$S50_J24_QUAD_FRAMES";
        if (hasField(cn, marker)) return null;

        MethodNode mn = reqMethod(cn, "enhancedFrustumCull",
            "(ZLnet/minecraft/client/renderer/culling/Frustum;Lnet/minecraft/client/Camera;FLnet/minecraft/client/particle/SingleQuadParticle;)Z");

        LabelNode lRetOrig = null;
        LabelNode lFalse = null;
        LabelNode lRetBool = null;
        boolean sawFastPathFullFrame = false;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (lRetOrig == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 1) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNE) {
                    lRetOrig = jmp.label;
                }
            }
            if (lFalse == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2) {
                AbstractInsnNode nx = nextReal(vi);
                if (nx instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.IFNULL) {
                    lFalse = jmp.label;
                }
            }
            if (lRetBool == null && n.getOpcode() == Opcodes.ICONST_1) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode jmp && jmp.getOpcode() == Opcodes.GOTO) {
                    lRetBool = jmp.label;
                }
            }
            if (n instanceof FrameNode fn && fn.type == Opcodes.F_FULL
                    && fn.local != null && fn.local.size() == 8
                    && fn.stack != null && fn.stack.size() == 1
                    && "net/minecraft/client/renderer/culling/Frustum".equals(fn.stack.get(0))) {
                sawFastPathFullFrame = true;
            }
        }
        if (lRetOrig == null || lFalse == null || lRetBool == null || !sawFastPathFullFrame) {
            throw new IllegalStateException("PRECONDITION: missing expected branch targets / F_FULL frame in QuadParticleGroupMixin.enhancedFrustumCull");
        }

        FrameNode fFalse = findFrameAfterLabel(lFalse);
        FrameNode fRetBool = findFrameAfterLabel(lRetBool);
        FrameNode fRetOrig = findFrameAfterLabel(lRetOrig);
        if (fFalse == null || fRetBool == null || fRetOrig == null) {
            throw new IllegalStateException("PRECONDITION: missing StackMapTable FrameNode(s) in QuadParticleGroupMixin.enhancedFrustumCull");
        }
        if (fFalse.type == Opcodes.F_FULL && fRetBool.type == Opcodes.F_FULL && fRetOrig.type == Opcodes.F_FULL) {
            return null;
        }
        if (!apply) return new byte[0];

        Object[] baseLocals = new Object[]{
            owner,
            Opcodes.INTEGER,
            "net/minecraft/client/renderer/culling/Frustum",
            "net/minecraft/client/Camera",
            Opcodes.FLOAT,
            "net/minecraft/client/particle/SingleQuadParticle"
        };
        mn.instructions.set(fFalse, new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        mn.instructions.set(fRetBool, new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{Opcodes.INTEGER}));
        mn.instructions.set(fRetOrig, new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    private static FrameNode findFrameAfterLabel(LabelNode label) {
        for (AbstractInsnNode n = label.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) return fn;
            if (n instanceof LineNumberNode || n instanceof LabelNode) continue;
            return null;
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // 7. GeckoLib (SmartBrainLib): RepeatingBehaviour.child (A3-31)
    //    Widen protected -> public for cross-package BehaviourUtil.getChildrenOfBehaviour.
    // -------------------------------------------------------------------------
    private static byte[] patchRepeatingBehaviourChild(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String marker = "oalgo$S50_J24_SBL_CHILD_PUB";
        if (hasField(cn, marker)) return null;

        FieldNode fn = reqField(cn, "child");
        if ((fn.access & Opcodes.ACC_PUBLIC) != 0) return null;
        if (!apply) return new byte[0];

        fn.access = (fn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }

    // -------------------------------------------------------------------------
    // 8. KotlinAddons (nested atmosphere JiJ): LocalWeather
    //    - Replace Collections.synchronizedMap(new HashMap()) with ConcurrentHashMap
    //      (fixes ConcurrentModificationException on unsynchronized iteration!)
    //    - Replace Stream/lambda pipelines in serverTick() and atPosition() with
    //      fast isEmpty() guards and zero-stream loops.
    // -------------------------------------------------------------------------
    private static byte[] patchAtmosphereLocalWeather(byte[] raw, boolean apply) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        String owner = "com/possible_triangle/atmosphere/impl/LocalWeather";
        String srvLvl = "net/minecraft/server/level/ServerLevel";
        String lvlCls = "net/minecraft/world/level/Level";
        String posCls = "net/minecraft/core/Position";
        String lwpCls = "com/possible_triangle/atmosphere/api/v1/LocalWeatherProvider";
        String areaCls = "com/possible_triangle/atmosphere/api/v1/area/Area";
        String wpCls = "com/possible_triangle/atmosphere/api/v1/WeatherProvider";
        String hbCls = "com/possible_triangle/atmosphere/api/v1/ProviderHeartbeat";
        String marker = "oalgo$S50_J24_LOCALWEATHER";
        if (hasField(cn, marker)) return null;

        MethodNode ctor = reqMethod(cn, "<init>", "(L" + srvLvl + ";)V");
        MethodNode tickM = reqMethod(cn, "serverTick", "()V");
        MethodNode atPosM = reqMethod(cn, "atPosition", "(L" + lvlCls + ";L" + posCls + ";)Ljava/util/Optional;");

        boolean hasSyncMap = false;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Collections".equals(mi.owner)
                    && "synchronizedMap".equals(mi.name)) {
                hasSyncMap = true;
                break;
            }
        }
        if (!hasSyncMap) {
            throw new IllegalStateException("PRECONDITION: missing Collections.synchronizedMap in LocalWeather.<init>");
        }
        if (!apply) return new byte[0];

        // 1) Rebuild <init>(ServerLevel) using ConcurrentHashMap
        ctor.instructions.clear();
        ctor.tryCatchBlocks.clear();
        if (ctor.localVariables != null) ctor.localVariables.clear();
        {
            InsnList il = ctor.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "providers", "Ljava/util/Map;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "level", "L" + srvLvl + ";"));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 2) Rebuild serverTick() with fast isEmpty() + safe ConcurrentHashMap iterator removal
        tickM.instructions.clear();
        tickM.tryCatchBlocks.clear();
        if (tickM.localVariables != null) tickM.localVariables.clear();
        {
            LabelNode lLoop = new LabelNode();
            LabelNode lRet = new LabelNode();
            InsnList il = tickM.instructions;

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "providers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "providers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{owner, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, lwpCls));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lwpCls, "heartbeat", "()Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, hbCls));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "L" + srvLvl + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, hbCls, "validate", "(L" + srvLvl + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.RETURN));
        }

        // 3) Rebuild atPosition(Level, Position) with fast isEmpty() + zero-stream loop
        atPosM.instructions.clear();
        atPosM.tryCatchBlocks.clear();
        if (atPosM.localVariables != null) atPosM.localVariables.clear();
        {
            LabelNode lLoop = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            InsnList il = atPosM.instructions;

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "providers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "providers", "Ljava/util/Map;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            Object[] loopLocals = new Object[]{owner, lvlCls, posCls, "java/util/Iterator"};
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, lwpCls));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lwpCls, "area", "()L" + areaCls + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, areaCls, "contains", "(L" + posCls + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, lwpCls, "provider", "()L" + wpCls + ";", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, wpCls, "atPosition",
                "(L" + lvlCls + ";L" + posCls + ";)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{owner, lvlCls, posCls}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        addMarker(cn, marker);
        return writeAndVerify(cr, cn);
    }
}
"""


def _resolve_targets(inputs: list[Path]) -> list[Path]:
    allowed_set = set(TARGET_JARS)
    found: dict[str, Path] = {}
    for inp in inputs:
        if inp.is_dir():
            for name in TARGET_JARS:
                p = inp / name
                if p.is_file():
                    found[name] = p
        elif inp.is_file() and inp.name in allowed_set:
            found[inp.name] = inp
        elif not inp.exists():
            raise FileNotFoundError(f"Input path does not exist: {inp}")
    return [found[name] for name in TARGET_JARS if name in found]


def _patch_kotlin_assets(jar_path: Path, apply: bool) -> bool:
    """Idempotently add missing primity item models and en_us.json keys (A5-J18)."""
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        additions: dict[str, bytes] = {}
        replacements: dict[str, bytes] = {}

        for entry_name, content in KOTLIN_ADD_ASSETS.items():
            if entry_name not in names:
                additions[entry_name] = content

        for lang_path, extra_keys in KOTLIN_LANG_ADDITIONS.items():
            if lang_path not in names:
                raise RuntimeError(f"PRECONDITION_MISSING_LANG: {lang_path}")
            raw_txt = zin.read(lang_path).decode("utf-8")
            data = json.loads(raw_txt)
            changed_lang = False
            for k, v in extra_keys.items():
                if k not in data:
                    data[k] = v
                    changed_lang = True
            if changed_lang:
                replacements[lang_path] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    if not additions and not replacements:
        print(f"  ASSETS={jar_path.name} state=ALREADY_PATCHED")
        return False
    if not apply:
        print(f"  ASSETS={jar_path.name} state=PENDING (+{len(additions)} files, ~{len(replacements)} lang)")
        return True

    tmp_jar = jar_path.with_name(jar_path.name + ".s50asset_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                fn_low = info.filename.lower()
                compress = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")))
                    else zipfile.ZIP_DEFLATED
                )
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                zout.writestr(out_info, data)
            for new_name, new_bytes in sorted(additions.items()):
                out_info = zipfile.ZipInfo(new_name, date_time=(2026, 1, 1, 0, 0, 0))
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, new_bytes)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    print(f"  ASSETS={jar_path.name} state=PATCHED (+{len(additions)} files, ~{len(replacements)} lang)")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft Slice JAR-24 Core Shared Libs MC 26.4 patcher")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply idempotently and verify")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 jars")
    parser.add_argument("inputs", nargs="+", type=Path, help="Mods directory or target JAR file(s)")
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    targets = _resolve_targets(args.inputs)
    if not targets:
        print("No matching Slice JAR-24 JARs found in inputs.")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar24_") as tmpdir:
        src = Path(tmpdir) / "PatchS50Jar24.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        cp_sep = ";" if sys.platform == "win32" else ":"
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2
        cmd = [java, "-cp", f"{tmpdir}{cp_sep}{asm_cp}", "PatchS50Jar24", mode, *[str(j) for j in targets]]
        run = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        sys.stdout.write(run.stdout)
        if run.returncode == 2:
            return 2
        pending = run.returncode == 1
        for j in targets:
            if j.name == KOTLINADDONS_JAR:
                if _patch_kotlin_assets(j, apply=(mode == "apply")):
                    pending = True
        if mode == "apply":
            for j in targets:
                verify_zip_integrity(j)
            return 0
        return 1 if pending else 0


if __name__ == "__main__":
    raise SystemExit(main())
