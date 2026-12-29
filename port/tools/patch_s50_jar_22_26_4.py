#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bytecode bug-fix & Java 25 optimizer for
Swarm-50 Slice JAR-22 (JEI, Jade, FancyMenu, CrashAssistant, IPN, libIPN, Redirected).

Verified defects fixed & high-ROI Java 25 optimizations (28 classes + 7 Mixin JSONs
across 7 JARs):

  1. JEI-Suite-26.4.jar (7 classes):
     - com/christofmeg/justenoughbreeding/utils/CommonClientUtils.class (`getPixelColor`):
       Closes `NativeImage` deterministically in `try/finally` (fixes off-heap native
       memory leak) and guards pixel bounds against out-of-range coordinates.
     - jeresources/util/PlantHelper.class (`getSeeds`):
       Guards `Blocks.GRASS_BLOCK.getLootTable().get()` against empty `Optional`
       (`NoSuchElementException`) via `oalgo$s50j22ToDropsOrEmpty`.
     - mezz/jei/library/plugins/vanilla/stonecutting/StoneCuttingRecipeCategory.class (`setRecipe`):
       Guards `StonecutterRecipe.display().getFirst()` against empty display list
       via `oalgo$s50j22FirstOrNull`.
     - mezz/jei/gui/overlay/ingredients/IngredientGridKeyboardNavigation.class (`move`):
       Eliminates per-keypress `Stream.map.toList()` allocation and guards `nextIdx`
       bounds and empty `Optional` (instead of `orElseThrow()`).
     - mezz/jei/library/config/ColorNameConfig.class (`getClosestColorName`):
       Replaces `Stream.min(Comparator.comparing(Double::valueOf)).map.orElseThrow()`
       with zero-allocation primitive `double` loop (`oalgo$s50j22ClosestColor`).
     - mezz/jei/gui/PageNavigation.class (`updatePageNumber`):
       Replaces `String.format("%d/%d", Integer.valueOf, Integer.valueOf)` with
       zero-Formatter `oalgo$s50j22FormatPage`.
     - mezz/jei/gui/ingredients/IngredientFilter.class (`intersection`):
       Replaces `Stream.min(Comparator.comparing(Set::size))` + unsized `IdentityHashMap`
       with zero-stream loop, early mutable empty `IdentityHashMap` set on empty
       (preserving caller `results.addAll(...)` mutability for negation-only searches),
       pre-sized `IdentityHashMap`, and skips redundant `retainAll` on the smallest set.

  2. Jade-mc26.4-NeoForge-26.4.1.jar (10 classes):
     - snownee/jade/addon/vanilla/PaintingProvider.class (`appendTooltip`):
       Guards `painting.getVariant().unwrapKey().orElseThrow()` with direct
       `Holder.value()` fallback (`oalgo$s50j22ResolvePaintingVariant`).
     - snownee/jade/addon/debug/RegistryNameProvider$ForEntity.class (`appendTooltip`):
       Guards `painting.getVariant().unwrapKey().orElseThrow()` against direct/unregistered
       `Holder<PaintingVariant>` (`oalgo$s50j22AppendPaintingId`).
     - snownee/jade/JadeClient.class (`isCamouflageBrushableBlock`):
       Guards `blockState.typeHolder().unwrapKey().orElseThrow()`, returning `false`
       cleanly when unregistered.
     - snownee/jade/util/ModIdentification.class (`getModName(Entity)`):
       Guards BOTH `Painting.getVariant().unwrapKey().orElseThrow()` and
       `Villager.getVillagerData().profession().unwrapKey().orElseThrow()` with safe
       fallback to `CommonProxy.getId(entity.getType())`.
     - snownee/jade/impl/Tooltip.class (`get(Identifier)`, `getString(Identifier)`):
       Eliminates per-line `Stream` + lambdas in `get` and intermediate `ArrayList` +
       `Stream` + `Optional` in `getString` with direct zero-stream indexed loops.
     - snownee/jade/impl/ui/HealthElement.class (`<init>`):
       Replaces `String.format("%s/%s", Object[2])` with zero-Formatter `oalgo$s50j22JoinSlash`.
     - snownee/jade/addon/vanilla/CropProgressProvider.class (`addMaturityTooltip`):
       Replaces `String.format("%.0f%%", Float.valueOf)` with zero-Formatter
       `oalgo$s50j22FormatPercent`.
     - snownee/jade/addon/vanilla/FurnaceProvider$Client.class (`appendTooltip`):
       Replaces `inventory.stream().allMatch(ItemStack::isEmpty)` with zero-stream loop.
     - snownee/jade/api/ui/Color.class (`split`):
       Hoists `replaceAll("(\\s)+", " ")` into lazy static `Pattern`.
     - snownee/jade/gui/config/value/InputOptionValue.class (`lambda$static$0/1`):
       Hoists per-keystroke `String.matches(...)` regexes into lazy static `Pattern`s.

  3. InventoryProfilesNext-neoforge-26.4-2.3.9.jar (4 classes + 1 mixin JSON):
     - org/anti_ad/mc/ipnext/event/autorefill/AutoRefillHandler$ItemSlotMonitor.class
       (`shouldHandleItem`, 2 sites):
       Guards both unguarded `Holder.unwrapKey().get()` enchantment-map insertions via
       `Optional.orElse(null)` + `oalgo$s50j22PutIfKeyNonNull` (prevents per-tick
       `NoSuchElementException` on items with direct/unregistered enchantment holders).
     - org/anti_ad/mc/ipnext/integration/HintsManagerNG.class (`doInit`):
       Closes `Files.find(...)` `Stream<Path>` in `try/finally` via `oalgo$s50j22ForEachClosed`
       (fixes OS directory-handle leak).
     - org/anti_ad/mc/ipnext/event/ContinuousCraftingHandler.class (`onTickInGame`):
       Clears static `trackingScreen = null` when disabled or when no
       `AbstractContainerScreen` is open (fixes static `Screen`/`ClientLevel` memory leak).
     - org/anti_ad/embedded/a/a/a/a.class (`a(String, String)Z`):
       Caches wildcard -> compiled `Pattern` in lazy bounded `ConcurrentHashMap` (cap 512)
       via `oalgo$s50j22CompileWildcard` (eliminates per-match regex compilation).
     - `mixins.ipnext.json`: upgrades `compatibilityLevel` `JAVA_21` -> `JAVA_25`.

  4. libIPN-neoforge-26.4-6.10.0.jar (2 classes):
     - org/anti_ad/mc/common/extensions/Java_ioKt.class (`listFiles`):
       Closes `Files.walk(path)` `Stream<Path>` deterministically in `try/finally` via
       `oalgo$s50j22ListFilesClosed` (fixes OS directory-handle leak & eliminates 4
       Stream/Kotlin lambda wrappers).
     - org/anti_ad/mc/common/vanilla/VanillaUtil.class (`getResourceAsString`):
       Guards empty `ResourceManager.getResource(...)` Optional (returning `null` cleanly
       without `printStackTrace()`) and closes `InputStream` + `InputStreamReader` in
       `try/finally` via `oalgo$s50j22ReadResourceClosed`.

  5. FancyMenu-Suite-26.4.jar (3 classes + 2 mixin JSONs):
     - de/keksuccino/fancymenu/customization/screen/identifier/
       ScreenIdentifierHandler$ScreenClasspathDatabase.class (`getValidScreenClasspathFor`):
       Memoizes `Class.forName(name, false, cl)` existence in lazy bounded
       `ConcurrentHashMap<String, Boolean>` (cap 2048), eliminating repeated
       `ClassNotFoundException` stack-trace builds on screen transitions.
     - de/keksuccino/fancymenu/Compat.class (`isOptiFineLoaded`, `isAudioExtensionLoaded`,
       `isVideoExtensionLoaded`):
       Caches all 3 `Class.forName` checks in `private static volatile int` tristates.
     - de/keksuccino/fancymenu/util/rendering/DrawableColor.class (`convertColorToHexString`):
       Replaces `String.format("#%02X%02X%02X%02X", 4x Integer.valueOf)` with direct
       9-char `char[]` hex builder (preserving `null` on null/exception).
     - `justzoom.mixins.json` & `justzoom.neoforge.mixins.json`:
       upgrades `compatibilityLevel` `JAVA_17` -> `JAVA_25`.

  6. CrashAssistant-neoforge-26.4-1.11.15.jar (1 class + 2 JiJ mixin JSONs):
     - dev/kostromdan/mods/crash_assistant/common_config/mod_list/Mod.class
       (`isModMessedUpWithVersion`):
       Hoists 6x per-call `String.replaceAll(...)` into 3 lazy static `Pattern` fields
       via `oalgo$s50j22Normalize`.
     - `META-INF/jarjar/crash_assistant-neoforge.jar` (preserved `ZIP_STORED`):
       upgrades `crash_assistant.mixins.json` & `crash_assistant.neoforge.mixins.json`
       `compatibilityLevel` `JAVA_21` -> `JAVA_25`.

  7. Redirected-Suite-26.4.jar (1 class + 2 mixin JSONs):
     - toni/lib/animation/Transition.class (`eval`):
       Replaces boxing `Double.valueOf(d)` + `Double2DoubleFunction.apply(Object)` +
       `checkcast Double` + `doubleValue()` with unboxed `Double2DoubleFunction.get(double)D`.
     - `redirected.mixins.json`: removes dead MC 26.4 `@Redirect` entry
       `net.minecraft.world.level.levelgen.feature.TreeFeatureMixin` (MC 26.4 `TreeFeature`
       already hoists `Direction.values()` in `<clinit>`, leaving 0 targets in `updateLeaves`)
       and upgrades `compatibilityLevel` `JAVA_17` -> `JAVA_25`.
     - `txnilib.mixins.json`: upgrades `compatibilityLevel` `JAVA_17` -> `JAVA_25`.

Safety invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Explicit `F_FULL` `FrameNode`s on every added branch/try-catch target.
  - `CheckClassAdapter` + `BasicVerifier` + binary duplicate `(name, desc)` member guard
    + `max_major <= 69` enforcement on every modified class.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and directories; strips signatures.
  - Atomic replacement with Windows retry backoff; fully deterministic and idempotent.

Usage:
  python port/tools/patch_s50_jar_22_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python port/tools/patch_s50_jar_22_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]

Exit codes:
  0  patched / already up-to-date
  1  pending changes (--check)
  2  error / precondition or verification failure
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import find_asm_classpath, find_java_tools, verify_zip_integrity

JEI_JAR = "JEI-Suite-26.4.jar"
JADE_JAR = "Jade-mc26.4-NeoForge-26.4.1.jar"
IPN_JAR = "InventoryProfilesNext-neoforge-26.4-2.3.9.jar"
LIBIPN_JAR = "libIPN-neoforge-26.4-6.10.0.jar"
FM_JAR = "FancyMenu-Suite-26.4.jar"
CA_JAR = "CrashAssistant-neoforge-26.4-1.11.15.jar"
REDIR_JAR = "Redirected-Suite-26.4.jar"

ALL_TARGET_JARS = (
    JEI_JAR,
    JADE_JAR,
    IPN_JAR,
    LIBIPN_JAR,
    FM_JAR,
    CA_JAR,
    REDIR_JAR,
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar22 {
    static final String JEI_JAR = "JEI-Suite-26.4.jar";
    static final String JADE_JAR = "Jade-mc26.4-NeoForge-26.4.1.jar";
    static final String IPN_JAR = "InventoryProfilesNext-neoforge-26.4-2.3.9.jar";
    static final String LIBIPN_JAR = "libIPN-neoforge-26.4-6.10.0.jar";
    static final String FM_JAR = "FancyMenu-Suite-26.4.jar";
    static final String CA_JAR = "CrashAssistant-neoforge-26.4-1.11.15.jar";
    static final String REDIR_JAR = "Redirected-Suite-26.4.jar";

    static final int ACC_HELPER = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;
    static final int ACC_CACHE_FIELD = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC;

    public static void main(String[] args) {
        try {
            if (args.length < 2) {
                System.err.println("Usage: PatchS50Jar22 <check|apply> <jar1> [jar2 ...]");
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
    interface ClassTransformer {
        boolean transform(ClassNode cn);
    }

    private static boolean processJar(Path jarPath, String jarName, boolean apply) throws Exception {
        byte[] orig = Files.readAllBytes(jarPath);
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(orig))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (entryData.containsKey(nm)) continue;
                entries.add(ze);
                entryData.put(nm, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        switch (jarName) {
            case JEI_JAR -> {
                patchClass(entryData, replacements, apply,
                    "com/christofmeg/justenoughbreeding/utils/CommonClientUtils.class",
                    PatchS50Jar22::patchJebCommonClientUtils);
                patchClass(entryData, replacements, apply,
                    "jeresources/util/PlantHelper.class",
                    PatchS50Jar22::patchJerPlantHelper);
                patchClass(entryData, replacements, apply,
                    "mezz/jei/library/plugins/vanilla/stonecutting/StoneCuttingRecipeCategory.class",
                    PatchS50Jar22::patchJeiStoneCutting);
                patchClass(entryData, replacements, apply,
                    "mezz/jei/gui/overlay/ingredients/IngredientGridKeyboardNavigation.class",
                    PatchS50Jar22::patchJeiGridNavMove);
                patchClass(entryData, replacements, apply,
                    "mezz/jei/library/config/ColorNameConfig.class",
                    PatchS50Jar22::patchJeiColorNameConfig);
                patchClass(entryData, replacements, apply,
                    "mezz/jei/gui/PageNavigation.class",
                    PatchS50Jar22::patchJeiPageNavigation);
                patchClass(entryData, replacements, apply,
                    "mezz/jei/gui/ingredients/IngredientFilter.class",
                    PatchS50Jar22::patchJeiIngredientFilterIntersection);
            }
            case JADE_JAR -> {
                patchClass(entryData, replacements, apply,
                    "snownee/jade/addon/vanilla/PaintingProvider.class",
                    PatchS50Jar22::patchJadePaintingProvider);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/addon/debug/RegistryNameProvider$ForEntity.class",
                    PatchS50Jar22::patchJadeRegistryNameForEntity);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/JadeClient.class",
                    PatchS50Jar22::patchJadeClientBrushable);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/util/ModIdentification.class",
                    PatchS50Jar22::patchJadeModIdentification);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/impl/Tooltip.class",
                    PatchS50Jar22::patchJadeTooltip);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/impl/ui/HealthElement.class",
                    PatchS50Jar22::patchJadeHealthElement);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/addon/vanilla/CropProgressProvider.class",
                    PatchS50Jar22::patchJadeCropProgress);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/addon/vanilla/FurnaceProvider$Client.class",
                    PatchS50Jar22::patchJadeFurnaceClient);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/api/ui/Color.class",
                    PatchS50Jar22::patchJadeColorSplit);
                patchClass(entryData, replacements, apply,
                    "snownee/jade/gui/config/value/InputOptionValue.class",
                    PatchS50Jar22::patchJadeInputOptionValue);
            }
            case IPN_JAR -> {
                patchClass(entryData, replacements, apply,
                    "org/anti_ad/mc/ipnext/event/autorefill/AutoRefillHandler$ItemSlotMonitor.class",
                    PatchS50Jar22::patchIpnAutoRefill);
                patchClass(entryData, replacements, apply,
                    "org/anti_ad/mc/ipnext/integration/HintsManagerNG.class",
                    PatchS50Jar22::patchIpnHintsManager);
                patchClass(entryData, replacements, apply,
                    "org/anti_ad/mc/ipnext/event/ContinuousCraftingHandler.class",
                    PatchS50Jar22::patchIpnContinuousCrafting);
                patchClass(entryData, replacements, apply,
                    "org/anti_ad/embedded/a/a/a/a.class",
                    PatchS50Jar22::patchIpnWildcardCache);
                patchMixinCompatJson(entryData, replacements, apply, "mixins.ipnext.json");
            }
            case LIBIPN_JAR -> {
                patchClass(entryData, replacements, apply,
                    "org/anti_ad/mc/common/extensions/Java_ioKt.class",
                    PatchS50Jar22::patchLibIpnListFiles);
                patchClass(entryData, replacements, apply,
                    "org/anti_ad/mc/common/vanilla/VanillaUtil.class",
                    PatchS50Jar22::patchLibIpnGetResourceAsString);
            }
            case FM_JAR -> {
                patchClass(entryData, replacements, apply,
                    "de/keksuccino/fancymenu/customization/screen/identifier/ScreenIdentifierHandler$ScreenClasspathDatabase.class",
                    PatchS50Jar22::patchFmClasspathDb);
                patchClass(entryData, replacements, apply,
                    "de/keksuccino/fancymenu/Compat.class",
                    PatchS50Jar22::patchFmCompat);
                patchClass(entryData, replacements, apply,
                    "de/keksuccino/fancymenu/util/rendering/DrawableColor.class",
                    PatchS50Jar22::patchFmDrawableColor);
                patchMixinCompatJson(entryData, replacements, apply, "justzoom.mixins.json");
                patchMixinCompatJson(entryData, replacements, apply, "justzoom.neoforge.mixins.json");
            }
            case CA_JAR -> {
                patchClass(entryData, replacements, apply,
                    "dev/kostromdan/mods/crash_assistant/common_config/mod_list/Mod.class",
                    PatchS50Jar22::patchCaModVersion);
                patchNestedJijMixins(entryData, replacements, apply,
                    "META-INF/jarjar/crash_assistant-neoforge.jar",
                    new String[]{"crash_assistant.mixins.json", "crash_assistant.neoforge.mixins.json"});
            }
            case REDIR_JAR -> {
                patchClass(entryData, replacements, apply,
                    "toni/lib/animation/Transition.class",
                    PatchS50Jar22::patchRedirTransitionEval);
                patchRedirectedMixinsJson(entryData, replacements, apply);
                patchMixinCompatJson(entryData, replacements, apply, "txnilib.mixins.json");
            }
            default -> {
                return false;
            }
        }

        if (replacements.isEmpty()) return false;
        if (!apply) return true;

        byte[] rebuilt = rebuildZip(entries, entryData, replacements);
        writeAtomic(jarPath, rebuilt);
        return true;
    }

    private static byte[] rebuildZip(List<ZipEntry> entries, Map<String, byte[]> entryData, Map<String, byte[]> replacements) throws Exception {
        ByteArrayOutputStream baos = new ByteArrayOutputStream(65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry ze : entries) {
                String nm = ze.getName();
                if (isSignatureEntry(nm)) continue;
                byte[] data = replacements.getOrDefault(nm, entryData.get(nm));
                ZipEntry out = new ZipEntry(nm);
                if (ze.getLastModifiedTime() != null) out.setLastModifiedTime(ze.getLastModifiedTime());
                int method = (ze.isDirectory() || ze.getMethod() == ZipEntry.STORED || isJarInJar(nm))
                    ? ZipEntry.STORED : ZipEntry.DEFLATED;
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

    private static void writeAtomic(Path jarPath, byte[] bytes) throws Exception {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50j22tmp");
        Files.write(tmp, bytes);
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                try (InputStream is = zf.getInputStream(ze)) {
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
                Thread.sleep(300);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
    }

    private static boolean isSignatureEntry(String nm) {
        String low = nm.toLowerCase(Locale.ROOT);
        return low.startsWith("meta-inf/") && (low.endsWith(".sf") || low.endsWith(".rsa") || low.endsWith(".dsa") || low.endsWith(".ec"));
    }

    private static boolean isJarInJar(String nm) {
        String low = nm.toLowerCase(Locale.ROOT);
        return low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar");
    }

    private static void patchMixinCompatJson(Map<String, byte[]> entryData, Map<String, byte[]> replacements, boolean apply, String entryName) {
        byte[] raw = entryData.get(entryName);
        if (raw == null) throw new IllegalStateException("Missing mixin json: " + entryName);
        String text = new String(raw, StandardCharsets.UTF_8);
        String updated = text.replaceAll("(\"compatibilityLevel\"\\s*:\\s*\")JAVA_(?:8|11|16|17|18|19|20|21|22|23|24)(\")", "$1JAVA_25$2");
        if (!updated.equals(text)) {
            replacements.put(entryName, apply ? updated.getBytes(StandardCharsets.UTF_8) : new byte[0]);
        }
    }

    private static void patchRedirectedMixinsJson(Map<String, byte[]> entryData, Map<String, byte[]> replacements, boolean apply) {
        String entryName = "redirected.mixins.json";
        byte[] raw = entryData.get(entryName);
        if (raw == null) throw new IllegalStateException("Missing mixin json: " + entryName);
        String text = new String(raw, StandardCharsets.UTF_8);
        String updated = text.replaceAll("(\"compatibilityLevel\"\\s*:\\s*\")JAVA_(?:8|11|16|17|18|19|20|21|22|23|24)(\")", "$1JAVA_25$2");
        // Remove dead TreeFeatureMixin entry (MC 26.4 TreeFeature.updateLeaves has 0 Direction.values() calls)
        updated = updated.replaceAll("(?m)^\\s*\"net\\.minecraft\\.world\\.level\\.levelgen\\.feature\\.TreeFeatureMixin\",?\\r?\\n", "");
        if (!updated.equals(text)) {
            replacements.put(entryName, apply ? updated.getBytes(StandardCharsets.UTF_8) : new byte[0]);
        }
    }

    private static void patchNestedJijMixins(Map<String, byte[]> entryData, Map<String, byte[]> replacements, boolean apply, String jijEntry, String[] jsonNames) throws Exception {
        byte[] jijBytes = entryData.get(jijEntry);
        if (jijBytes == null) throw new IllegalStateException("Missing JiJ entry: " + jijEntry);
        List<ZipEntry> innerEntries = new ArrayList<>();
        Map<String, byte[]> innerData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jijBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String nm = ze.getName();
                if (innerData.containsKey(nm)) continue;
                innerEntries.add(ze);
                innerData.put(nm, zis.readAllBytes());
            }
        }
        Map<String, byte[]> innerRepl = new LinkedHashMap<>();
        for (String jn : jsonNames) {
            patchMixinCompatJson(innerData, innerRepl, apply, jn);
        }
        if (!innerRepl.isEmpty()) {
            replacements.put(jijEntry, apply ? rebuildZip(innerEntries, innerData, innerRepl) : new byte[0]);
        }
    }

    private static void patchClass(Map<String, byte[]> entryData, Map<String, byte[]> replacements, boolean apply, String classEntry, ClassTransformer fn) throws Exception {
        byte[] raw = entryData.get(classEntry);
        if (raw == null) throw new IllegalStateException("Missing class entry: " + classEntry);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // Preserve existing StackMapTable frames verbatim
        cr.accept(cn, 0);
        boolean changed = fn.transform(cn);
        if (!changed) return;
        if (!apply) {
            replacements.put(classEntry, new byte[0]);
            return;
        }
        int major = cn.version & 0xFFFF;
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69 in " + classEntry + ": " + major);
        }
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(classEntry, out);
        replacements.put(classEntry, out);
    }

    private static void verifyClassBytes(String label, byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, true), 0);
        if ((cn.version & 0xFFFF) > Opcodes.V25) {
            throw new IllegalStateException("Major > 69 after write: " + label);
        }
        // Guard against duplicate (name, desc) fields or methods
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions == null || m.instructions.size() == 0) continue;
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    // ==================== Common ASM Helpers ====================

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    private static void resetMethodBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
    }

    private static void addLazyPatternHelper(ClassNode cn, String fieldName, String helperName, String regex) {
        if (!hasField(cn, fieldName, "Ljava/util/regex/Pattern;")) {
            cn.fields.add(new FieldNode(ACC_CACHE_FIELD, fieldName, "Ljava/util/regex/Pattern;", null, null));
        }
        if (!hasMethod(cn, helperName, "()Ljava/util/regex/Pattern;")) {
            MethodNode hm = new MethodNode(ACC_HELPER, helperName, "()Ljava/util/regex/Pattern;", null, null);
            InsnList il = hm.instructions;
            LabelNode hit = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, hit));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new LdcInsnNode(regex));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fieldName, "Ljava/util/regex/Pattern;"));
            il.add(hit);
            il.add(new FrameNode(Opcodes.F_FULL, 0, new Object[0], 1, new Object[]{"java/util/regex/Pattern"}));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(hm);
        }
    }

    // ==================== 1. JEI-Suite-26.4.jar ====================

    // 1.1 CommonClientUtils.getPixelColor: close NativeImage + bounds check
    private static boolean patchJebCommonClientUtils(ClassNode cn) {
        String helper = "oalgo$s50j22ReadPixelClosed";
        String hdesc = "(Ljava/io/InputStream;II)I";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "getPixelColor", "(Lnet/minecraft/resources/Identifier;II)I");
        AbstractInsnNode readCall = null;
        AbstractInsnNode store5 = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi
                    && mi.owner.equals("com/mojang/blaze3d/platform/NativeImage")
                    && mi.name.equals("read")
                    && mi.desc.equals("(Ljava/io/InputStream;)Lcom/mojang/blaze3d/platform/NativeImage;")) {
                readCall = mi;
            } else if (readCall != null && ins instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ISTORE && vi.var == 5) {
                store5 = vi;
                break;
            }
        }
        if (readCall == null || store5 == null) {
            throw new IllegalStateException("Expected NativeImage.read..istore 5 sequence in CommonClientUtils.getPixelColor");
        }
        // Replace from readCall through just before store5: stack already has InputStream from aload 6!
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        mn.instructions.insertBefore(readCall, repl);
        AbstractInsnNode cur = readCall;
        while (cur != null && cur != store5) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }

        // Add helper:
        // private static int oalgo$s50j22ReadPixelClosed(InputStream is, int px, int py) throws IOException
        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, new String[]{"java/io/IOException"});
        InsnList il = hm.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        LabelNode oob = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/mojang/blaze3d/platform/NativeImage", "read", "(Ljava/io/InputStream;)Lcom/mojang/blaze3d/platform/NativeImage;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3)); // NativeImage img
        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // h
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // flippedY
        // Bounds check: px < 0 || px >= w || flippedY < 0 || flippedY >= h
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, oob));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, oob));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLT, oob));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, oob));
        // Read ABGR -> ARGB
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // abgr
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // result
        il.add(tryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.IRETURN));

        // OOB path (outside tryEnd so close doesn't double-catch)
        il.add(oob);
        il.add(new FrameNode(Opcodes.F_FULL, 6,
            new Object[]{"java/io/InputStream", Opcodes.INTEGER, Opcodes.INTEGER, "com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false));
        il.add(new LdcInsnNode(-7631989));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Exception path
        il.add(catchAll);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{"java/io/InputStream", Opcodes.INTEGER, Opcodes.INTEGER, "com/mojang/blaze3d/platform/NativeImage"},
            1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ATHROW));

        hm.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));
        cn.methods.add(hm);
        return true;
    }

    // 1.2 PlantHelper.getSeeds: guard Optional.get() on grass block loot table
    private static boolean patchJerPlantHelper(ClassNode cn) {
        String helper = "oalgo$s50j22ToDropsOrEmpty";
        String hdesc = "(Ljava/util/Optional;)Ljava/util/List;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "getSeeds", "()Ljava/util/List;");
        boolean found = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode m1
                    && m1.owner.equals("java/util/Optional") && m1.name.equals("get") && m1.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode n2 = m1.getNext();
                AbstractInsnNode n3 = (n2 != null) ? n2.getNext() : null;
                if (n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && ti.desc.equals("net/minecraft/resources/ResourceKey")
                        && n3 instanceof MethodInsnNode m3
                        && m3.owner.equals("jeresources/util/LootTableHelper") && m3.name.equals("toDrops")) {
                    mn.instructions.insertBefore(m1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    found = true;
                    break;
                }
            }
        }
        if (!found) throw new IllegalStateException("Expected Optional.get -> toDrops in PlantHelper.getSeeds");

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode empty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, empty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, empty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "jeresources/util/LootTableHelper", "toDrops", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(empty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Optional"}, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 1.3 StoneCuttingRecipeCategory.setRecipe: guard List.getFirst()
    private static boolean patchJeiStoneCutting(ClassNode cn) {
        String helper = "oalgo$s50j22FirstOrNull";
        String hdesc = "(Ljava/util/List;)Ljava/lang/Object;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "setRecipe",
            "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/recipe/IFocusGroup;)V");
        boolean found = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("getFirst") && mi.desc.equals("()Ljava/lang/Object;")) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                found = true;
                break;
            }
        }
        if (!found) throw new IllegalStateException("Expected List.getFirst in StoneCuttingRecipeCategory.setRecipe");

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode empty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, empty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, empty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(empty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/List"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 1.4 IngredientGridKeyboardNavigation.move: zero-stream + bounds & empty guard
    private static boolean patchJeiGridNavMove(ClassNode cn) {
        String helper = "oalgo$s50j22Move";
        String hdesc = "(Lmezz/jei/gui/overlay/ingredients/IngredientGrid;IIZ)Z";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "move", "(IIZ)Z");
        resetMethodBody(mn);
        InsnList m = mn.instructions;
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "grid", "Lmezz/jei/gui/overlay/ingredients/IngredientGrid;"));
        m.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.add(new VarInsnNode(Opcodes.ILOAD, 2));
        m.add(new VarInsnNode(Opcodes.ILOAD, 3));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        m.add(new InsnNode(Opcodes.IRETURN));

        // Helper:
        // slots = grid.getAllSlots(); n = slots.size(); flags = new ArrayList(n);
        // for (int i = 0; i < n; i++) { slot = slots.get(i); flags.add(!slot.isBlocked() && slot.getOptionalElement().isPresent()); }
        // nextIdx = IngredientGridLayout.findNextSlot(flags, grid.getColumnCount(), dx, dy, wrap);
        // if (nextIdx < 0 || nextIdx >= n) return false;
        // elem = slots.get(nextIdx).getOptionalElement().orElse(null);
        // if (elem == null) return false;
        // grid.select(elem); return true;
        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode loopHead = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        LabelNode notValid = new LabelNode();
        LabelNode addFlag = new LabelNode();
        LabelNode retFalse = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientGrid", "getAllSlots", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // slots
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // n
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6)); // flags
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // i

        Object[] loopLocals = new Object[]{
            "mezz/jei/gui/overlay/ingredients/IngredientGrid", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
        };
        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/gui/overlay/ingredients/IngredientListSlot"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientListSlot", "isBlocked", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, notValid));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientListSlot", "getOptionalElement", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, notValid));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, addFlag));

        il.add(notValid);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 1, new Object[]{"java/util/ArrayList"}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));

        il.add(addFlag);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 2, new Object[]{"java/util/ArrayList", "java/lang/Boolean"}));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{"mezz/jei/gui/overlay/ingredients/IngredientGrid", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "java/util/List", Opcodes.INTEGER, "java/util/ArrayList"},
            0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientGrid", "getColumnCount", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/gui/overlay/ingredients/IngredientGridLayout", "findNextSlot", "(Ljava/util/List;IIIZ)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // nextIdx
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFLT, retFalse));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/gui/overlay/ingredients/IngredientListSlot"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientListSlot", "getOptionalElement", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/gui/overlay/elements/IElement"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/gui/overlay/ingredients/IngredientGrid", "select", "(Lmezz/jei/gui/overlay/elements/IElement;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{"mezz/jei/gui/overlay/ingredients/IngredientGrid", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "java/util/List", Opcodes.INTEGER, "java/util/ArrayList"},
            0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hm);
        return true;
    }

    // 1.5 ColorNameConfig.getClosestColorName: zero-alloc primitive double loop
    private static boolean patchJeiColorNameConfig(ClassNode cn) {
        String helper = "oalgo$s50j22ClosestColor";
        String hdesc = "(Ljava/util/List;I)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "getClosestColorName", "(I)Ljava/lang/String;");
        resetMethodBody(mn);
        InsnList m = mn.instructions;
        LabelNode hasColors = new LabelNode();
        m.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "searchColors", "Lnet/mezzdev/config/api/value/IConfigValue;"));
        m.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/mezzdev/config/api/value/IConfigValue", "get", "()Ljava/lang/Object;", true));
        m.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        m.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new JumpInsnNode(Opcodes.IFNULL, hasColors));
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        LabelNode callHelper = new LabelNode();
        m.add(new JumpInsnNode(Opcodes.IFEQ, callHelper));
        m.add(hasColors);
        m.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, Opcodes.INTEGER, "java/util/List"}, 0, new Object[0]));
        m.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "defaultColors", "Ljava/util/List;"));
        m.add(new VarInsnNode(Opcodes.ASTORE, 2));
        m.add(callHelper);
        m.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, Opcodes.INTEGER, "java/util/List"}, 0, new Object[0]));
        m.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.add(new VarInsnNode(Opcodes.ILOAD, 1));
        m.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        m.add(new InsnNode(Opcodes.ARETURN));

        // Helper:
        // locals: 0=List, 1=int color, 2=int n, 3=ColorName best, 4-5=double bestDist, 6=int i, 7=ColorName cur, 8-9=double d
        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode loopHead = new LabelNode();
        LabelNode loopNext = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        LabelNode updateBest = new LabelNode();
        LabelNode retEmpty = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        Object[] loopLocals = new Object[]{
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "mezz/jei/library/color/ColorName", Opcodes.DOUBLE, Opcodes.INTEGER
        };
        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/library/color/ColorName"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/library/color/ColorName", "color", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/library/color/ColorUtil", "slowPerceptualColorDistanceSquared", "(II)D", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false));
        il.add(new VarInsnNode(Opcodes.DSTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, updateBest));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DLOAD, 4));
        il.add(new InsnNode(Opcodes.DCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGE, loopNext));

        Object[] bodyLocals = new Object[]{
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "mezz/jei/library/color/ColorName", Opcodes.DOUBLE, Opcodes.INTEGER,
            "mezz/jei/library/color/ColorName", Opcodes.DOUBLE
        };
        il.add(updateBest);
        il.add(new FrameNode(Opcodes.F_FULL, bodyLocals.length, bodyLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.DLOAD, 8));
        il.add(new VarInsnNode(Opcodes.DSTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(loopNext);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/library/color/ColorName", "name", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(retEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new LdcInsnNode(""));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 1.6 PageNavigation.updatePageNumber: zero-Formatter page string
    private static boolean patchJeiPageNavigation(ClassNode cn) {
        String helper = "oalgo$s50j22FormatPage";
        String hdesc = "(II)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "updatePageNumber", "()V");
        AbstractInsnNode ldcFmt = null;
        AbstractInsnNode fmtCall = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof LdcInsnNode ldc && "%d/%d".equals(ldc.cst)) {
                ldcFmt = ldc;
            } else if (ldcFmt != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("java/lang/String") && mi.name.equals("format")) {
                fmtCall = mi;
                break;
            }
        }
        if (ldcFmt == null || fmtCall == null) {
            throw new IllegalStateException("Expected String.format(%d/%d) in PageNavigation.updatePageNumber");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ILOAD, 1));
        repl.add(new InsnNode(Opcodes.ICONST_1));
        repl.add(new InsnNode(Opcodes.IADD));
        repl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        mn.instructions.insertBefore(ldcFmt, repl);
        AbstractInsnNode cur = ldcFmt;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == fmtCall) break;
            cur = next;
        }

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 1.7 IngredientFilter.intersection: zero-stream, early empty exit, pre-sized mutable IdentityHashMap
    private static boolean patchJeiIngredientFilterIntersection(ClassNode cn) {
        String marker = "oalgo$s50j22IntersectionOpt";
        MethodNode mn = findMethod(cn, "intersection", "(Ljava/util/List;)Ljava/util/Set;");
        boolean hasMarker = hasField(cn, marker, "Z");
        if (hasMarker) {
            boolean usesUnmodifiableSetOf = false;
            for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
                if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Set") && mi.name.equals("of")) {
                    usesUnmodifiableSetOf = true;
                    break;
                }
            }
            if (!usesUnmodifiableSetOf) return false;
        }

        resetMethodBody(mn);
        // locals: 0=List sets, 1=int n, 2=Set smallest, 3=int minSize, 4=int i, 5=Set cur/result
        InsnList il = mn.instructions;
        LabelNode retEmpty = new LabelNode();
        LabelNode findLoop = new LabelNode();
        LabelNode findNext = new LabelNode();
        LabelNode findEnd = new LabelNode();
        LabelNode retainLoop = new LabelNode();
        LabelNode retainNext = new LabelNode();
        LabelNode retainEnd = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLE, retEmpty));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // smallest
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3)); // minSize
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFLE, retEmpty));

        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i = 1
        Object[] findLocals = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/Set", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(findLoop);
        il.add(new FrameNode(Opcodes.F_FULL, findLocals.length, findLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, findEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFGT, new LabelNode())); // handled cleanly below:
        // Actually avoid extra jump — store sz in local 6
        il.remove(il.getLast());
        il.remove(il.getLast());
        il.add(new VarInsnNode(Opcodes.ISTORE, 6)); // sz
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFLE, retEmpty));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, findNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(findNext);
        il.add(new FrameNode(Opcodes.F_FULL, findLocals.length, findLocals, 0, new Object[0]));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, findLoop));

        il.add(findEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/Set", Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4)); // result
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i = 0
        Object[] retLocals = new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/Set", Opcodes.INTEGER, "java/util/Set", Opcodes.INTEGER};
        il.add(retainLoop);
        il.add(new FrameNode(Opcodes.F_FULL, retLocals.length, retLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retainEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, retainNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "retainAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, retainEnd));

        il.add(retainNext);
        il.add(new FrameNode(Opcodes.F_FULL, retLocals.length, retLocals, 0, new Object[0]));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, retainLoop));

        il.add(retainEnd);
        il.add(new FrameNode(Opcodes.F_FULL, retLocals.length, retLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(retEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/List"}, 0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "newSetFromMap", "(Ljava/util/Map;)Ljava/util/Set;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        if (!hasMarker) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        }
        return true;
    }

    // ==================== 2. Jade-mc26.4-NeoForge-26.4.1.jar ====================

    // 2.1 PaintingProvider.appendTooltip: guard Holder.unwrapKey().orElseThrow()
    private static boolean patchJadePaintingProvider(ClassNode cn) {
        String helper = "oalgo$s50j22ResolvePaintingVariant";
        String hdesc = "(Lnet/minecraft/world/entity/decoration/painting/Painting;)Ljava/util/Optional;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "appendTooltip",
            "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/EntityAccessor;Lsnownee/jade/api/config/IPluginConfig;)V");
        AbstractInsnNode startInsn = null;
        AbstractInsnNode endInsn = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (startInsn == null && ins instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4) {
                AbstractInsnNode nx = vi.getNext();
                if (nx instanceof MethodInsnNode mi && mi.name.equals("level")) {
                    startInsn = vi;
                }
            } else if (startInsn != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/Optional") && mi.name.equals("map")) {
                endInsn = mi;
                break;
            }
        }
        if (startInsn == null || endInsn == null) {
            throw new IllegalStateException("Expected painting.level().registryAccess()...map() in PaintingProvider.appendTooltip");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        mn.instructions.insertBefore(startInsn, repl);
        AbstractInsnNode cur = startInsn;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == endInsn) break;
            cur = next;
        }

        // Helper: safe unwrapKey -> registryAccess.get -> value, with direct Holder.value() fallback
        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode retEmpty = new LabelNode();
        LabelNode tryDirect = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/decoration/painting/Painting", "getVariant", "()Lnet/minecraft/core/Holder;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, tryDirect));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/decoration/painting/Painting", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess", "get", "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, tryDirect));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Holder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(tryDirect);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/minecraft/world/entity/decoration/painting/Painting", "net/minecraft/core/Holder"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "value", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(retEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"net/minecraft/world/entity/decoration/painting/Painting"}, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.2 RegistryNameProvider$ForEntity.appendTooltip: guard painting unwrapKey().orElseThrow()
    private static boolean patchJadeRegistryNameForEntity(ClassNode cn) {
        String helper = "oalgo$s50j22AppendPaintingId";
        String hdesc = "(Lsnownee/jade/api/ITooltip;Lnet/minecraft/world/entity/decoration/painting/Painting;)V";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "appendTooltip",
            "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/EntityAccessor;Lsnownee/jade/api/config/IPluginConfig;)V");
        AbstractInsnNode startInsn = null;
        AbstractInsnNode endInsn = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (startInsn == null && ins instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5) {
                AbstractInsnNode nx = vi.getNext();
                if (nx instanceof MethodInsnNode mi && mi.name.equals("getVariant")) {
                    startInsn = vi;
                }
            } else if (startInsn != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("snownee/jade/api/ITooltip") && mi.name.equals("add")) {
                endInsn = mi;
                break;
            }
        }
        if (startInsn == null || endInsn == null) {
            throw new IllegalStateException("Expected Painting getVariant..ITooltip.add in RegistryNameProvider$ForEntity");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        mn.instructions.insertBefore(startInsn, repl);
        AbstractInsnNode cur = startInsn;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == endInsn) break;
            cur = next;
        }

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/decoration/painting/Painting", "getVariant", "()Lnet/minecraft/core/Holder;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new LdcInsnNode("config.jade.plugin_jade.registry_name.special.painting"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/resources/language/I18n", "get", "(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "snownee/jade/api/config/IWailaConfig", "get", "()Lsnownee/jade/api/config/IWailaConfig;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "snownee/jade/api/config/IWailaConfig", "formatting", "()Lsnownee/jade/api/config/IWailaConfig$Formatting;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "snownee/jade/api/config/IWailaConfig$Formatting", "registryName", "(Ljava/lang/String;)Lnet/minecraft/network/chat/Component;", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "snownee/jade/api/JadeIds", "DEBUG_SPECIAL_REGISTRY_NAME", "Lnet/minecraft/resources/Identifier;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "snownee/jade/api/ITooltip", "add", "(Lnet/minecraft/network/chat/Component;Lnet/minecraft/resources/Identifier;)V", true));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"snownee/jade/api/ITooltip", "net/minecraft/world/entity/decoration/painting/Painting"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.3 JadeClient.isCamouflageBrushableBlock: guard unwrapKey().orElseThrow()
    private static boolean patchJadeClientBrushable(ClassNode cn) {
        String marker = "oalgo$s50j22BrushableGuard";
        if (hasField(cn, marker, "Z")) return false;

        MethodNode mn = findMethod(cn, "isCamouflageBrushableBlock", "(Lnet/minecraft/world/level/block/state/BlockState;)Z");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode retFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "typeHolder", "()Lnet/minecraft/core/Holder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
        il.add(new LdcInsnNode("suspicious_"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/level/block/state/BlockState"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }

    // 2.4 ModIdentification.getModName(Entity): guard BOTH Painting & Villager unwrapKey().orElseThrow()
    private static boolean patchJadeModIdentification(ClassNode cn) {
        String helper = "oalgo$s50j22HolderModName";
        String hdesc = "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/Entity;)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "getModName", "(Lnet/minecraft/world/entity/Entity;)Ljava/lang/String;");
        int replaced = 0;
        List<AbstractInsnNode> snapshot = new ArrayList<>();
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            snapshot.add(ins);
        }
        for (int i = 0; i + 4 < snapshot.size(); i++) {
            AbstractInsnNode a = snapshot.get(i);
            AbstractInsnNode b = snapshot.get(i + 1);
            AbstractInsnNode c = snapshot.get(i + 2);
            AbstractInsnNode d = snapshot.get(i + 3);
            AbstractInsnNode e = snapshot.get(i + 4);
            if (a instanceof MethodInsnNode ma && ma.owner.equals("net/minecraft/core/Holder") && ma.name.equals("unwrapKey")
                    && b instanceof MethodInsnNode mb && mb.owner.equals("java/util/Optional") && mb.name.equals("orElseThrow")
                    && c instanceof TypeInsnNode tc && tc.desc.equals("net/minecraft/resources/ResourceKey")
                    && d instanceof MethodInsnNode md && md.owner.equals("net/minecraft/resources/ResourceKey") && md.name.equals("identifier")
                    && e instanceof MethodInsnNode me && me.owner.equals(cn.name) && me.name.equals("getModName")
                    && me.desc.equals("(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;")) {
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                mn.instructions.insertBefore(a, repl);
                mn.instructions.remove(a);
                mn.instructions.remove(b);
                mn.instructions.remove(c);
                mn.instructions.remove(d);
                mn.instructions.remove(e);
                replaced++;
            }
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 Holder.unwrapKey().orElseThrow() sites in ModIdentification.getModName(Entity), got " + replaced);
        }

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode fallback = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder", "unwrapKey", "()Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getModName", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(fallback);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{"net/minecraft/core/Holder", "net/minecraft/world/entity/Entity"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getType", "()Lnet/minecraft/world/entity/EntityType;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "snownee/jade/util/CommonProxy", "getId", "(Lnet/minecraft/world/entity/EntityType;)Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getModName", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.5 Tooltip.get(Identifier) & Tooltip.getString(Identifier): zero-stream indexed loops
    private static boolean patchJadeTooltip(ClassNode cn) {
        String marker = "oalgo$s50j22TooltipOpt";
        if (hasField(cn, marker, "Z")) return false;

        // Replace get(Identifier) -> zero-stream indexed loops
        MethodNode mGet = findMethod(cn, "get", "(Lnet/minecraft/resources/Identifier;)Ljava/util/List;");
        resetMethodBody(mGet);
        {
            // locals: 0=this, 1=id, 2=ArrayList out, 3=List lines, 4=int nLines, 5=int i, 6=List elems, 7=int nElems, 8=int j, 9=LayoutElement el
            InsnList il = mGet.instructions;
            LabelNode outerHead = new LabelNode();
            LabelNode outerEnd = new LabelNode();
            LabelNode innerHead = new LabelNode();
            LabelNode innerNext = new LabelNode();
            LabelNode innerEnd = new LabelNode();

            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lines", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            Object[] outerLocals = new Object[]{cn.name, "net/minecraft/resources/Identifier", "java/util/ArrayList", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] innerLocals = new Object[]{cn.name, "net/minecraft/resources/Identifier", "java/util/ArrayList", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(outerHead);
            il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, outerEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "snownee/jade/impl/Tooltip$Line"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "snownee/jade/impl/Tooltip$Line", "elements", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8));

            il.add(innerHead);
            il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, innerEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/gui/layouts/LayoutElement"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getTag", "(Lnet/minecraft/client/gui/layouts/LayoutElement;)Lnet/minecraft/resources/Identifier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, innerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));

            il.add(innerNext);
            il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[0]));
            il.add(new IincInsnNode(8, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, innerHead));

            il.add(innerEnd);
            il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[0]));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, outerHead));

            il.add(outerEnd);
            il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Replace getString(Identifier) -> zero-alloc direct walk, zero ArrayList/Stream/Optional!
        MethodNode mStr = findMethod(cn, "getString", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;");
        resetMethodBody(mStr);
        {
            // locals: 0=this, 1=id, 2=List lines, 3=int nLines, 4=int i, 5=List elems, 6=int nElems, 7=int j, 8=LayoutElement el
            InsnList il = mStr.instructions;
            LabelNode outerHead = new LabelNode();
            LabelNode outerEnd = new LabelNode();
            LabelNode innerHead = new LabelNode();
            LabelNode innerNext = new LabelNode();
            LabelNode innerEnd = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "lines", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            Object[] outerLocals = new Object[]{cn.name, "net/minecraft/resources/Identifier", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] innerLocals = new Object[]{cn.name, "net/minecraft/resources/Identifier", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(outerHead);
            il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, outerEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "snownee/jade/impl/Tooltip$Line"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "snownee/jade/impl/Tooltip$Line", "elements", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(innerHead);
            il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, innerEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/gui/layouts/LayoutElement"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "snownee/jade/api/ui/TextElement"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, innerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getTag", "(Lnet/minecraft/client/gui/layouts/LayoutElement;)Lnet/minecraft/resources/Identifier;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, innerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "snownee/jade/api/ui/TextElement"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "snownee/jade/api/ui/TextElement", "getString", "()Ljava/lang/String;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(innerNext);
            il.add(new FrameNode(Opcodes.F_FULL, innerLocals.length, innerLocals, 0, new Object[0]));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, innerHead));

            il.add(innerEnd);
            il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[0]));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, outerHead));

            il.add(outerEnd);
            il.add(new FrameNode(Opcodes.F_FULL, outerLocals.length, outerLocals, 0, new Object[0]));
            il.add(new LdcInsnNode(""));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }

    // 2.6 HealthElement.<init>: replace String.format("%s/%s", a, b) with zero-Formatter join
    private static boolean patchJadeHealthElement(ClassNode cn) {
        String h2 = "oalgo$s50j22FormatHealthPair";
        String h2desc = "(FF)Ljava/lang/String;";
        if (hasMethod(cn, h2, h2desc)) return false;

        MethodNode mn = findMethod(cn, "<init>", "(Lnet/minecraft/client/gui/Hud$HeartType;FFF)V");
        AbstractInsnNode ldcFmt = null;
        AbstractInsnNode fmtCall = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof LdcInsnNode ldc && "%s/%s".equals(ldc.cst)) {
                ldcFmt = ldc;
            } else if (ldcFmt != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("java/lang/String") && mi.name.equals("format")) {
                fmtCall = mi;
                break;
            }
        }
        if (ldcFmt == null || fmtCall == null) {
            throw new IllegalStateException("Expected String.format(%s/%s) in HealthElement.<init>");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.FLOAD, 3));
        repl.add(new VarInsnNode(Opcodes.FLOAD, 2));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, h2, h2desc, false));
        mn.instructions.insertBefore(ldcFmt, repl);
        AbstractInsnNode cur = ldcFmt;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == fmtCall) break;
            cur = next;
        }

        MethodNode hm = new MethodNode(ACC_HELPER, h2, h2desc, null, null);
        InsnList il = hm.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "snownee/jade/overlay/DisplayHelper", "dfCommas", "Ljava/text/DecimalFormat;"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/text/DecimalFormat", "format", "(D)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "snownee/jade/overlay/DisplayHelper", "dfCommas", "Ljava/text/DecimalFormat;"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new InsnNode(Opcodes.F2D));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/text/DecimalFormat", "format", "(D)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '/'));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.7 CropProgressProvider.addMaturityTooltip: replace String.format("%.0f%%", progress * 100f)
    private static boolean patchJadeCropProgress(ClassNode cn) {
        String helper = "oalgo$s50j22FormatPercent";
        String hdesc = "(F)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "addMaturityTooltip", "(Lsnownee/jade/api/ITooltip;F)V");
        AbstractInsnNode ldcFmt = null;
        AbstractInsnNode fmtCall = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof LdcInsnNode ldc && "%.0f%%".equals(ldc.cst)) {
                ldcFmt = ldc;
            } else if (ldcFmt != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("java/lang/String") && mi.name.equals("format")) {
                fmtCall = mi;
                break;
            }
        }
        if (ldcFmt == null || fmtCall == null) {
            throw new IllegalStateException("Expected String.format(%.0f%%) in CropProgressProvider.addMaturityTooltip");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.FLOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        mn.instructions.insertBefore(ldcFmt, repl);
        AbstractInsnNode cur = ldcFmt;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == fmtCall) break;
            cur = next;
        }

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.FLOAD, 0));
        il.add(new LdcInsnNode(100.0f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "round", "(F)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '%'));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.8 FurnaceProvider$Client.appendTooltip: zero-stream allEmpty check
    private static boolean patchJadeFurnaceClient(ClassNode cn) {
        String helper = "oalgo$s50j22AllEmpty";
        String hdesc = "(Ljava/util/List;)Z";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "appendTooltip",
            "(Lsnownee/jade/api/ITooltip;Lsnownee/jade/api/BlockAccessor;Lsnownee/jade/api/config/IPluginConfig;)V");
        AbstractInsnNode streamCall = null;
        AbstractInsnNode allMatchCall = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("stream")) {
                streamCall = mi;
            } else if (streamCall != null && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("allMatch")) {
                allMatchCall = mi;
                break;
            }
        }
        if (streamCall == null || allMatchCall == null) {
            throw new IllegalStateException("Expected inventory.stream().allMatch(...) in FurnaceProvider$Client.appendTooltip");
        }
        mn.instructions.insertBefore(streamCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        AbstractInsnNode cur = streamCall;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == allMatchCall) break;
            cur = next;
        }

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode loopHead = new LabelNode();
        LabelNode loopEnd = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));
        Object[] loc = new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, loopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        LabelNode cont = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, cont));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(cont);
        il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        il.add(new IincInsnNode(2, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));
        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_FULL, loc.length, loc, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.9 Color.split: hoist replaceAll("(\\s)+", " ") into lazy Pattern
    private static boolean patchJadeColorSplit(ClassNode cn) {
        String helper = "oalgo$s50j22CollapseWs";
        String hdesc = "(Ljava/lang/String;)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "split", "(Ljava/lang/String;)[Ljava/lang/String;");
        boolean found = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof LdcInsnNode l1 && "(\\s)+".equals(l1.cst)) {
                AbstractInsnNode n2 = l1.getNext();
                AbstractInsnNode n3 = (n2 != null) ? n2.getNext() : null;
                if (n2 instanceof LdcInsnNode l2 && " ".equals(l2.cst)
                        && n3 instanceof MethodInsnNode m3 && m3.owner.equals("java/lang/String") && m3.name.equals("replaceAll")) {
                    mn.instructions.insertBefore(l1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                    mn.instructions.remove(l1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    found = true;
                    break;
                }
            }
        }
        if (!found) throw new IllegalStateException("Expected replaceAll((\\s)+, ' ') in Color.split");

        addLazyPatternHelper(cn, "oalgo$s50j22WsPat", "oalgo$s50j22GetWsPat", "(\\s)+");
        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j22GetWsPat", "()Ljava/util/regex/Pattern;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        il.add(new LdcInsnNode(" "));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 2.10 InputOptionValue.lambda$static$0/1: hoist String.matches into lazy Patterns
    private static boolean patchJadeInputOptionValue(ClassNode cn) {
        if (hasField(cn, "oalgo$s50j22IntPat", "Ljava/util/regex/Pattern;")) return false;

        MethodNode m0 = findMethod(cn, "lambda$static$0", "(Ljava/lang/String;)Z");
        MethodNode m1 = findMethod(cn, "lambda$static$1", "(Ljava/lang/String;)Z");

        addLazyPatternHelper(cn, "oalgo$s50j22IntPat", "oalgo$s50j22GetIntPat", "[-+]?[0-9]+");
        addLazyPatternHelper(cn, "oalgo$s50j22FloatPat", "oalgo$s50j22GetFloatPat", "[-+]?([0-9]*[.,][0-9]+|[0-9]+)");

        resetMethodBody(m0);
        m0.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j22GetIntPat", "()Ljava/util/regex/Pattern;", false));
        m0.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m0.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        m0.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "matches", "()Z", false));
        m0.instructions.add(new InsnNode(Opcodes.IRETURN));

        resetMethodBody(m1);
        m1.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j22GetFloatPat", "()Ljava/util/regex/Pattern;", false));
        m1.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        m1.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "matches", "()Z", false));
        m1.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    // ==================== 3. InventoryProfilesNext ====================

    // 3.1 AutoRefillHandler$ItemSlotMonitor.shouldHandleItem: guard both Holder.unwrapKey().get()
    private static boolean patchIpnAutoRefill(ClassNode cn) {
        String helper = "oalgo$s50j22PutIfKeyNonNull";
        String hdesc = "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "shouldHandleItem", "()Z");
        int sites = 0;
        List<AbstractInsnNode> snap = new ArrayList<>();
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            snap.add(ins);
        }
        for (int i = 0; i + 1 < snap.size(); i++) {
            if (snap.get(i) instanceof MethodInsnNode m1
                    && m1.owner.equals("net/minecraft/core/Holder") && m1.name.equals("unwrapKey")
                    && snap.get(i + 1) instanceof MethodInsnNode m2
                    && m2.owner.equals("java/util/Optional") && m2.name.equals("get") && m2.desc.equals("()Ljava/lang/Object;")) {
                // Find the following Map.put within 20 instructions
                MethodInsnNode mapPut = null;
                for (int j = i + 2; j < Math.min(snap.size(), i + 22); j++) {
                    if (snap.get(j) instanceof MethodInsnNode mp
                            && mp.owner.equals("java/util/Map") && mp.name.equals("put")
                            && mp.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
                        mapPut = mp;
                        break;
                    }
                }
                if (mapPut == null) {
                    throw new IllegalStateException("Expected Map.put after Holder.unwrapKey().get() in AutoRefillHandler");
                }
                // Replace Optional.get() -> aconst_null; Optional.orElse(null)
                mn.instructions.insertBefore(m2, new InsnNode(Opcodes.ACONST_NULL));
                mn.instructions.set(m2, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                // Replace Map.put -> oalgo$s50j22PutIfKeyNonNull
                mn.instructions.set(mapPut, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                sites++;
            }
        }
        if (sites != 2) {
            throw new IllegalStateException("Expected 2 Holder.unwrapKey().get() sites in AutoRefillHandler$ItemSlotMonitor.shouldHandleItem, got " + sites);
        }

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode skip = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, skip));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(skip);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/lang/Object", "java/lang/Object"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // 3.2 HintsManagerNG.doInit: close Files.find Stream<Path> in try/finally
    private static boolean patchIpnHintsManager(ClassNode cn) {
        String helper = "oalgo$s50j22ForEachClosed";
        String hdesc = "(Ljava/util/stream/Stream;Ljava/util/function/Consumer;)V";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "doInit", "(Z)V");
        boolean found = false;
        boolean seenFilesFind = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/nio/file/Files") && mi.name.equals("find")) {
                seenFilesFind = true;
            } else if (seenFilesFind && ins instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/stream/Stream") && mi.name.equals("forEach")
                    && mi.desc.equals("(Ljava/util/function/Consumer;)V")) {
                mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                found = true;
                break;
            }
        }
        if (!found) throw new IllegalStateException("Expected Files.find..Stream.forEach in HintsManagerNG.doInit");

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        LabelNode done = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "forEach", "(Ljava/util/function/Consumer;)V", true));
        il.add(tryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        il.add(done);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/stream/Stream", "java/util/function/Consumer"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(catchAll);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/util/stream/Stream", "java/util/function/Consumer"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ATHROW));

        hm.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));
        cn.methods.add(hm);
        return true;
    }

    // 3.3 ContinuousCraftingHandler.onTickInGame: clear static trackingScreen when closed/disabled
    private static boolean patchIpnContinuousCrafting(ClassNode cn) {
        String marker = "oalgo$s50j22ClearTrackingScreen";
        if (hasField(cn, marker, "Z")) return false;

        MethodNode mn = findMethod(cn, "onTickInGame", "()V");
        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode clearAndReturn = new LabelNode();
        LabelNode doHandle = new LabelNode();

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/anti_ad/mc/common/vanilla/Vanilla", "INSTANCE", "Lorg/anti_ad/mc/common/vanilla/Vanilla;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/anti_ad/mc/common/vanilla/Vanilla", "screen", "()Lnet/minecraft/client/gui/screens/Screen;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "getEnabled", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, clearAndReturn));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, clearAndReturn));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "trackingScreen", "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "areEqual", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, doHandle));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen"));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "trackingScreen", "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "init", "()V", false));

        il.add(doHandle);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/client/gui/screens/Screen"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "handle", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(clearAndReturn);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/client/gui/screens/Screen"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "trackingScreen", "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;"));
        il.add(new InsnNode(Opcodes.RETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }

    // 3.4 org/anti_ad/embedded/a/a/a/a.a(String, String)Z: cache wildcard -> Pattern (A4-J22)
    private static boolean patchIpnWildcardCache(ClassNode cn) {
        String helper = "oalgo$s50j22CompileWildcard";
        String hdesc = "(Ljava/lang/String;)Ljava/util/regex/Pattern;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "a", "(Ljava/lang/String;Ljava/lang/String;)Z");
        boolean found = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode m1 && m1.owner.equals(cn.name) && m1.name.equals("a") && m1.desc.equals("(Ljava/lang/String;)Ljava/lang/String;")) {
                AbstractInsnNode n2 = m1.getNext();
                if (n2 instanceof MethodInsnNode m2 && m2.owner.equals("java/util/regex/Pattern") && m2.name.equals("compile") && m2.desc.equals("(Ljava/lang/String;)Ljava/util/regex/Pattern;")) {
                    mn.instructions.insertBefore(m1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
                    mn.instructions.remove(m1);
                    mn.instructions.remove(n2);
                    found = true;
                    break;
                }
            }
        }
        if (!found) throw new IllegalStateException("Expected a(String) -> Pattern.compile in org/anti_ad/embedded/a/a/a/a");

        String cacheField = "oalgo$s50j22PatCache";
        cn.fields.add(new FieldNode(ACC_CACHE_FIELD, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode nonNullArg = new LabelNode();
        LabelNode hasCache = new LabelNode();
        LabelNode miss = new LabelNode();
        LabelNode putEntry = new LabelNode();

        // Preserve exact null-arg IllegalArgumentException from a(null)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNullArg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "a", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(nonNullArg);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasCache));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;"));

        il.add(hasCache);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/regex/Pattern"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(miss);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "a", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, putEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));

        il.add(putEntry);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap", "java/util/regex/Pattern"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // ==================== 4. libIPN-neoforge-26.4-6.10.0.jar ====================

    // 4.1 Java_ioKt.listFiles(Path, String): close Files.walk Stream in try/finally + direct iterator
    private static boolean patchLibIpnListFiles(ClassNode cn) {
        String marker = "oalgo$s50j22ListFilesClosed";
        if (hasField(cn, marker, "Z")) return false;

        MethodNode mn = findMethod(cn, "listFiles", "(Ljava/nio/file/Path;Ljava/lang/String;)Ljava/util/List;");
        resetMethodBody(mn);
        // locals: 0=Path, 1=String regex, 2=kotlin.text.Regex, 3=ArrayList, 4=Stream, 5=Iterator/Throwable, 6=Path p
        InsnList il = mn.instructions;
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchAll = new LabelNode();
        LabelNode loopHead = new LabelNode();
        LabelNode loopEnd = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode("<this>"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new LdcInsnNode("regex"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false));
        il.add(new TypeInsnNode(Opcodes.NEW, "kotlin/text/Regex"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "kotlin/text/Regex", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/nio/file/FileVisitOption"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/file/Files", "walk", "(Ljava/nio/file/Path;[Ljava/nio/file/FileVisitOption;)Ljava/util/stream/Stream;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        Object[] loopLocals = new Object[]{
            "java/nio/file/Path", "java/lang/String", "kotlin/text/Regex", "java/util/ArrayList", "java/util/stream/Stream", "java/util/Iterator"
        };
        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/nio/file/Path"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getName", "(Ljava/nio/file/Path;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "kotlin/text/Regex", "matches", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, loopHead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(loopEnd);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(tryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(catchAll);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
            new Object[]{"java/nio/file/Path", "java/lang/String", "kotlin/text/Regex", "java/util/ArrayList", "java/util/stream/Stream"},
            1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAll, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }

    // 4.2 VanillaUtil.getResourceAsString: guard Optional.isEmpty + close InputStream/Reader
    private static boolean patchLibIpnGetResourceAsString(ClassNode cn) {
        String helper = "oalgo$s50j22ReadResourceClosed";
        String hdesc = "(Ljava/lang/String;)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "getResourceAsString", "(Ljava/lang/String;)Ljava/lang/String;");
        resetMethodBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new LdcInsnNode("identifier"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/jvm/internal/Intrinsics", "checkNotNullParameter", "(Ljava/lang/Object;Ljava/lang/String;)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode outerTryStart = new LabelNode();
        LabelNode outerTryEnd = new LabelNode();
        LabelNode outerCatch = new LabelNode();
        LabelNode innerTryStart = new LabelNode();
        LabelNode innerTryEnd = new LabelNode();
        LabelNode innerCatch = new LabelNode();
        LabelNode retNull = new LabelNode();

        il.add(outerTryStart);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "org/anti_ad/mc/common/vanilla/Vanilla", "INSTANCE", "Lorg/anti_ad/mc/common/vanilla/Vanilla;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/anti_ad/mc/common/vanilla/Vanilla", "resourceManager", "()Lnet/minecraft/server/packs/resources/ResourceManager;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/resources/Identifier", "parse", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/resources/ResourceManager", "getResource", "(Lnet/minecraft/resources/Identifier;)Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retNull));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/packs/resources/Resource"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/packs/resources/Resource", "open", "()Ljava/io/InputStream;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2)); // InputStream

        il.add(innerTryStart);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/io/InputStreamReader"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/charset/StandardCharsets", "UTF_8", "Ljava/nio/charset/Charset;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/io/InputStreamReader", "<init>", "(Ljava/io/InputStream;Ljava/nio/charset/Charset;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "kotlin/io/TextStreamsKt", "readText", "(Ljava/io/Reader;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(innerTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(innerCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"java/lang/String", "java/util/Optional", "java/io/InputStream"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ATHROW));
        il.add(outerTryEnd);

        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(outerCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        hm.tryCatchBlocks.add(new TryCatchBlockNode(innerTryStart, innerTryEnd, innerCatch, null));
        hm.tryCatchBlocks.add(new TryCatchBlockNode(outerTryStart, outerTryEnd, outerCatch, "java/lang/Throwable"));
        cn.methods.add(hm);
        return true;
    }

    // ==================== 5. FancyMenu-Suite-26.4.jar ====================

    // 5.1 ScreenIdentifierHandler$ScreenClasspathDatabase.getValidScreenClasspathFor: cache Class.forName (A4-J22)
    private static boolean patchFmClasspathDb(ClassNode cn) {
        String helper = "oalgo$s50j22ClassPresent";
        String hdesc = "(Ljava/lang/String;)Z";
        if (hasMethod(cn, helper, hdesc)) return false;

        String cacheField = "oalgo$s50j22ClassCache";
        cn.fields.add(new FieldNode(ACC_CACHE_FIELD, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // Replace getValidScreenClasspathFor with clean indexed loop calling oalgo$s50j22ClassPresent
        MethodNode mn = findMethod(cn, "getValidScreenClasspathFor", "(Ljava/lang/String;)Ljava/lang/String;");
        resetMethodBody(mn);
        {
            // locals: 0=this, 1=target, 2=List groups, 3=int ng, 4=int i, 5=List grp, 6=int nc, 7=int j, 8=String cand
            InsnList il = mn.instructions;
            LabelNode outerHead = new LabelNode();
            LabelNode outerNext = new LabelNode();
            LabelNode outerEnd = new LabelNode();
            LabelNode innerHead = new LabelNode();
            LabelNode innerNext = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "classpathGroups", "Ljava/util/List;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, outerEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));

            Object[] outerLoc = new Object[]{cn.name, "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};
            Object[] innerLoc = new Object[]{cn.name, "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER};

            il.add(outerHead);
            il.add(new FrameNode(Opcodes.F_FULL, outerLoc.length, outerLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, outerEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, outerNext));

            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 7));

            il.add(innerHead);
            il.add(new FrameNode(Opcodes.F_FULL, innerLoc.length, innerLoc, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, outerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "de/keksuccino/fancymenu/customization/ScreenCustomization", "isScreenBlacklisted", "(Ljava/lang/String;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFNE, innerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, innerNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(innerNext);
            il.add(new FrameNode(Opcodes.F_FULL, innerLoc.length, innerLoc, 0, new Object[0]));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, innerHead));

            il.add(outerNext);
            il.add(new FrameNode(Opcodes.F_FULL, outerLoc.length, outerLoc, 0, new Object[0]));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, outerHead));

            il.add(outerEnd);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "java/lang/String"}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Helper oalgo$s50j22ClassPresent(String name): memoized Class.forName(name, false, cl)
        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList il = hm.instructions;
        LabelNode retFalse = new LabelNode();
        LabelNode hasCache = new LabelNode();
        LabelNode miss = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchEx = new LabelNode();
        LabelNode storeResult = new LabelNode();
        LabelNode putEntry = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, hasCache));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;"));

        il.add(hasCache);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, miss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(miss);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"}, 0, new Object[0]));
        il.add(tryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType("de/keksuccino/fancymenu/customization/screen/identifier/ScreenIdentifierHandler")));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(tryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, storeResult));

        il.add(catchEx);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(storeResult);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap", "java/lang/Boolean"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, putEntry));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "clear", "()V", false));

        il.add(putEntry);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/lang/String", "java/util/concurrent/ConcurrentHashMap", "java/lang/Boolean"}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        hm.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchEx, "java/lang/Throwable"));
        cn.methods.add(hm);
        return true;
    }

    // 5.2 Compat: cache isOptiFineLoaded, isAudioExtensionLoaded, isVideoExtensionLoaded
    private static boolean patchFmCompat(ClassNode cn) {
        if (hasField(cn, "oalgo$s50j22OptiFine", "I")) return false;
        String[][] spec = {
            {"isOptiFineLoaded", "oalgo$s50j22OptiFine", "optifine.Installer"},
            {"isAudioExtensionLoaded", "oalgo$s50j22AudioExt", "de.keksuccino.fmaudioextension.FancyMenuAudioExtension"},
            {"isVideoExtensionLoaded", "oalgo$s50j22VideoExt", "de.keksuccino.fmvideoextension.FancyMenuVideoExtension"},
        };
        for (String[] row : spec) {
            MethodNode mn = findMethod(cn, row[0], "()Z");
            // Read actual target class name from existing LDC in method so we never drift!
            String targetCls = null;
            for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
                if (ins instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                    targetCls = s;
                    break;
                }
            }
            if (targetCls == null) throw new IllegalStateException("No target class LDC in Compat." + row[0]);
            cn.fields.add(new FieldNode(ACC_CACHE_FIELD, row[1], "I", null, null));

            resetMethodBody(mn);
            InsnList il = mn.instructions;
            LabelNode compute = new LabelNode();
            LabelNode tryStart = new LabelNode();
            LabelNode tryEnd = new LabelNode();
            LabelNode catchEx = new LabelNode();
            LabelNode retTrue = new LabelNode();
            LabelNode retFalse = new LabelNode();

            il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, row[1], "I"));
            il.add(new VarInsnNode(Opcodes.ISTORE, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFEQ, compute));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFGT, retTrue));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(retTrue);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(compute);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]));
            il.add(tryStart);
            il.add(new LdcInsnNode(targetCls));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new LdcInsnNode(Type.getObjectType("de/keksuccino/fancymenu/FancyMenu")));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getClassLoader", "()Ljava/lang/ClassLoader;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;ZLjava/lang/ClassLoader;)Ljava/lang/Class;", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, row[1], "I"));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(tryEnd);

            il.add(catchEx);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{Opcodes.INTEGER}, 1, new Object[]{"java/lang/Throwable"}));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, row[1], "I"));
            il.add(retFalse);
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchEx, "java/lang/Throwable"));
        }
        return true;
    }

    // 5.3 DrawableColor.convertColorToHexString: zero-Formatter 9-char hex builder
    private static boolean patchFmDrawableColor(ClassNode cn) {
        String marker = "oalgo$s50j22HexOpt";
        if (hasField(cn, marker, "Z")) return false;

        MethodNode mn = findMethod(cn, "convertColorToHexString", "(Ljava/awt/Color;)Ljava/lang/String;");
        resetMethodBody(mn);
        // locals: 0=Color, 1=char[9], 2=String digits, 3=int val
        InsnList il = mn.instructions;
        LabelNode retNull = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        il.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_CHAR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, '#'));
        il.add(new InsnNode(Opcodes.CASTORE));
        il.add(new LdcInsnNode("0123456789ABCDEF"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        String[] getters = {"getRed", "getGreen", "getBlue", "getAlpha"};
        for (int idx = 0; idx < 4; idx++) {
            int pos = 1 + idx * 2;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/awt/Color", getters[idx], "()I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            // high nibble
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new IntInsnNode(Opcodes.BIPUSH, pos));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.IUSHR));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
            il.add(new InsnNode(Opcodes.CASTORE));
            // low nibble
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new IntInsnNode(Opcodes.BIPUSH, pos + 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
            il.add(new InsnNode(Opcodes.CASTORE));
        }

        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([C)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/awt/Color"}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }

    // ==================== 6. CrashAssistant ====================

    // 6.1 Mod.isModMessedUpWithVersion: hoist 6x String.replaceAll into 3 lazy Patterns
    private static boolean patchCaModVersion(ClassNode cn) {
        String helper = "oalgo$s50j22Normalize";
        String hdesc = "(Ljava/lang/String;)Ljava/lang/String;";
        if (hasMethod(cn, helper, hdesc)) return false;

        MethodNode mn = findMethod(cn, "isModMessedUpWithVersion", "()Z");
        addLazyPatternHelper(cn, "oalgo$s50j22PatMc", "oalgo$s50j22GetPatMc", "mc\\d+(\\.\\d+)*");
        addLazyPatternHelper(cn, "oalgo$s50j22PatLoader", "oalgo$s50j22GetPatLoader", "fabric|neo|forge");
        addLazyPatternHelper(cn, "oalgo$s50j22PatSep", "oalgo$s50j22GetPatSep", "[+._\\-]");

        resetMethodBody(mn);
        InsnList il = mn.instructions;
        LabelNode retTrue = new LabelNode();
        LabelNode retFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "version", "Ljava/lang/String;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "modId", "Ljava/lang/String;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "version", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "jarName", "Ljava/lang/String;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, helper, hdesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, retFalse));
        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        MethodNode hm = new MethodNode(ACC_HELPER, helper, hdesc, null, null);
        InsnList hl = hm.instructions;
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "()Ljava/lang/String;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j22GetPatMc", "()Ljava/util/regex/Pattern;", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        hl.add(new LdcInsnNode(""));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j22GetPatLoader", "()Ljava/util/regex/Pattern;", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        hl.add(new LdcInsnNode(""));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$s50j22GetPatSep", "()Ljava/util/regex/Pattern;", false));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        hl.add(new LdcInsnNode(""));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(hm);
        return true;
    }

    // ==================== 7. Redirected-Suite-26.4.jar ====================

    // 7.1 Transition.eval: unbox Double2DoubleFunction.apply(Double) -> primitive get(double)D
    private static boolean patchRedirTransitionEval(ClassNode cn) {
        String marker = "oalgo$s50j22UnboxedEasing";
        if (hasField(cn, marker, "Z")) return false;

        MethodNode mn = findMethod(cn, "eval", "(Ltoni/lib/animation/Binding;F)F");
        boolean found = false;
        List<AbstractInsnNode> snap = new ArrayList<>();
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            snap.add(ins);
        }
        for (int i = 0; i + 3 < snap.size(); i++) {
            if (snap.get(i) instanceof MethodInsnNode m1
                    && m1.owner.equals("java/lang/Double") && m1.name.equals("valueOf") && m1.desc.equals("(D)Ljava/lang/Double;")
                    && snap.get(i + 1) instanceof MethodInsnNode m2
                    && m2.owner.equals("it/unimi/dsi/fastutil/doubles/Double2DoubleFunction") && m2.name.equals("apply")
                    && snap.get(i + 2) instanceof TypeInsnNode t3 && t3.getOpcode() == Opcodes.CHECKCAST && t3.desc.equals("java/lang/Double")
                    && snap.get(i + 3) instanceof MethodInsnNode m4
                    && m4.owner.equals("java/lang/Double") && m4.name.equals("doubleValue") && m4.desc.equals("()D")) {
                mn.instructions.insertBefore(m1, new MethodInsnNode(
                    Opcodes.INVOKEINTERFACE,
                    "it/unimi/dsi/fastutil/doubles/Double2DoubleFunction",
                    "get",
                    "(D)D",
                    true
                ));
                mn.instructions.remove(m1);
                mn.instructions.remove(m2);
                mn.instructions.remove(t3);
                mn.instructions.remove(m4);
                found = true;
                break;
            }
        }
        if (!found) {
            throw new IllegalStateException("Expected boxing Double2DoubleFunction.apply in Transition.eval");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC, marker, "Z", null, 1));
        return true;
    }
}
"""


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw).resolve()
        if p.is_dir():
            for name in ALL_TARGET_JARS:
                cand = p / name
                if cand.is_file() and cand not in seen:
                    found.append(cand)
                    seen.add(cand)
        elif p.is_file():
            if p.name in ALL_TARGET_JARS and p not in seen:
                found.append(p)
                seen.add(p)
        else:
            print(f"ERROR: path not found: {p}", file=sys.stderr)
            sys.exit(2)
    if not found:
        print("ERROR: no matching JAR-22 target JARs found in arguments", file=sys.stderr)
        sys.exit(2)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm-50 Slice JAR-22 MC 26.4 / Java 25 bytecode patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all patches present, 1 if pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="One or more JAR files or a mods directory")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    asm_cp = find_asm_classpath(args.asm_dir)
    javac_bin, java_bin = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="s50_jar22_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar22.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        cproc = subprocess.run([javac_bin, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            print(cproc.stdout, file=sys.stderr)
            print(cproc.stderr, file=sys.stderr)
            return 2

        cmd = [
            java_bin,
            "-cp",
            f"{tdir}{';' if sys.platform == 'win32' else ':'}{asm_cp}",
            "PatchS50Jar22",
            "apply" if args.apply else "check",
            *[str(j) for j in jars],
        ]
        rproc = subprocess.run(cmd, capture_output=True, text=True)
        if rproc.stdout:
            print(rproc.stdout, end="")
        if rproc.stderr:
            print(rproc.stderr, file=sys.stderr, end="")
        if rproc.returncode != 0:
            return rproc.returncode

    if args.apply:
        for j in jars:
            verify_zip_integrity(j)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
