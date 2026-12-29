#!/usr/bin/env python3
"""Swarm-50 Slice JAR-3 (AE2 / RefinedStorage / SFM, MC 26.4 / Java 25) bytecode patcher.

Deterministic, idempotent `--check` / `--apply` OW2 ASM 9.x patcher covering:
  1. AE2-Suite-26.4.jar:
     - JPMS ModuleClassLoader fix in `com/moakiee/ae2lt/mixin/recipeviewer/RecipeViewerMixinPlugin`:
       `ClassLoader.getResource(...)` returns null for non-open packages in named JPMS modules,
       silently skipping all 4 AE2LT JEI mixins (verified 100% compatible with JEI 32.4). Adds a
       safe `MixinService.getService().getResourceAsStream(...)` fallback.
     - NeoForge 26.4 `ItemAccess.forStack(empty)` crash guards & eager-alloc removal:
       * `es/degrassi/appex/block/entity/ExperienceConverterEntity.lambda$registerCapability$1`
       * `es/degrassi/experiencelib/ExperienceLib.lambda$addCapabilities$0`
       * `com/glodblock/github/extendedae/client/hooks/TagHook.hookTooltip`
       * `net/pedroksl/advanced_ae/common/items/armors/IUpgradeableItem.consumeEnergy`
     - C2S unloaded-chunk force-load guards (`isLoaded(pos)` before `getBlockEntity(pos)`):
       * `appeng/core/network/serverbound/PartLeftClickPacket` (+ `gripe/_90/fulleng/mixin/PartLeftClickPacketMixin`)
       * `com/extendedae_plus/network/ReturnLastPatternC2SPacket`
       * `com/extendedae_plus/network/SetWirelessFrequencyC2SPacket`
       * `com/extendedae_plus/network/TagInventoryFilterC2SPacket`
     - Unbounded network decode OOM DoS bounds (`0 <= n <= 4096`, initial cap `<= 256`):
       * `io/github/lounode/ae2cs/api/linker/broadcast/networking/BroadcastBandsField.read`
       * `com/moakiee/ae2lt/network/railgun/RailgunFirePacket.decode`
     - Zero-alloc lazy `Direction.values()` caching in missed hot paths:
       * `com/moakiee/ae2lt/logic/energy/WirelessEnergyEndpoints.findInputFace`
       * `com/moakiee/ae2lt/client/render/NetworkDeviceHighlight.render`
       * `appeng/debug/EnergyGeneratorBlockEntity.serverTick`
     - Zero-exception cached hover reflection (A4-J3a):
       * `com/extendedae_plus/mixin/ae2/client/gui/InterfaceScreenMixin` +
         `com/extendedae_plus/util/PatternProviderUIHelper.oalgo$s50ReadDeclaredField`
     - Missing `fulleng` block lang keys (A5-J4):
       * `assets/fulleng/lang/en_us.json` (8 `block.fulleng.*` terminal/monitor keys)
     - Mixin `compatibilityLevel` upgrade to `JAVA_25` for outdated configs (`< JAVA_25` / missing).

  2. RefinedStorage-Suite-26.4.jar:
     - Server-side ClientOnly leak removal & double-lookup optimization (A3-4):
       * `com/refinedmods/refinedstorage/common/autocrafting/patterngrid/AlternativeContainerMenu.lambda$filter$0`:
         replaces `net.minecraft.client.resources.language.I18n.get` (called twice with `Object[0]` allocs)
         with common-side `net.minecraft.locale.Language.getInstance().getOrDefault(key)` (single lookup,
         zero `net.minecraft.client.*` references).
     - Unloaded-chunk force-load guard (`isLoaded(pos)` before `getBlockEntity(pos)`):
       * `com/refinedmods/refinedstorage/common/iface/InterfaceProxyExternalStorageProvider.tryGetInterface`
     - Bounded eviction guard (`size >= 4096 -> clear`, synchronized) on unbounded static UUID caches:
       * `com/refinedmods/refinedstorage/common/autocrafting/PatternItem` (4 static pattern caches)
     - Zero-alloc Java 25 hot-path Stream elimination:
       * `com/refinedmods/refinedstorage/api/storage/composite/CompositeStorageImpl.getStored`
       * `com/refinedmods/refinedstorage/api/storage/composite/CompositeStorageImpl.findTrackedResourceByActorType`
       * `com/refinedmods/refinedstorage/api/network/impl/autocrafting/TaskContainer.getAmount`
       * `com/refinedmods/refinedstorage/api/resource/list/MutableResourceListImpl.copyState`
     - Mixin `compatibilityLevel` upgrade (`JAVA_17` -> `JAVA_25`) in `refinedstorage.mixins.json`.

  3. Super Factory Manager (SFM)-MC26.4-4.34.0.jar:
     - Cross-thread `WeakHashMap` concurrency fix:
       * `ca/teamdman/sfml/program_builder/ProgramBuilder.cache` wrapped in
         `Collections.synchronizedMap(new WeakHashMap<>())` + synchronized loop in `isMutationAllowed`.
     - Parallel modloading / config-reload `HashMap` race fix:
       * `ca/teamdman/sfm/common/config/SFMConfigTracker.configPaths` wrapped in
         `Collections.synchronizedMap(new HashMap<>())` + synchronized `removeIf` in
         `SFMConfigTracker$GameConfigEventListeners.onServerStopped`.
     - C2S unloaded-chunk force-load guard (`isLoaded(pos)` before `getBlockEntity(pos)`):
       * `ca/teamdman/sfm/common/net/SFMPacketHandlingContext.compileAndThen`
     - Zero-alloc Java 25 hot AST matching loops (eliminates per-call `Arrays.stream` + lambda):
       * `ca/teamdman/sfml/ast/ResourceIdSet.anyMatchIdentifier`
       * `ca/teamdman/sfml/ast/ResourceIdSet.couldMatchMoreThanOne`
     - Bounded regex validation cache (A4-J3b):
       * `ca/teamdman/sfml/ast/ResourceIdentifier.assertValid` (caches validated patterns instead
         of recompiling `Pattern.compile` twice per check; preserves `PatternSyntaxException`).
     - Zero-stream in-loop label filter (A4-J3b):
       * `ca/teamdman/sfml/ast/ForgetStatement.tick` (replaces per-input `labels().stream().filter(...).toList()`
         with indexed loop helper).

Invariants:
  - OW2 ASM `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`)
  - Explicit `F_FULL` / `F_SAME` / `F_SAME1` `FrameNode`s on every added branch/loop/handler
  - Verified with `CheckClassAdapter`, `Analyzer<BasicValue>(new BasicVerifier())`, and unique
    `(name, desc)` member check before writing
  - Atomic JAR rewrite preserving entry order, timestamps, attributes, and `ZIP_STORED` for
    nested `META-INF/jarjar/*.jar`; strips `.SF/.RSA/.DSA/.EC` signatures
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "AE2-Suite-26.4.jar",
    "RefinedStorage-Suite-26.4.jar",
    "Super Factory Manager (SFM)-MC26.4-4.34.0.jar",
)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS50Jar3 implements Opcodes {
    private static final String MARKER_PREFIX = "oalgo$s50";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String DIRECTION = "net/minecraft/core/Direction";
    private static final String DIRECTION_ARR = "[L" + DIRECTION + ";";

    private static final Set<String> AE2_DIR_CACHE_CLASSES = Set.of(
        "com/moakiee/ae2lt/logic/energy/WirelessEnergyEndpoints",
        "com/moakiee/ae2lt/client/render/NetworkDeviceHighlight",
        "appeng/debug/EnergyGeneratorBlockEntity"
    );

    private static final Set<String> AE2_SAFE_GETBE_SERVER_CLASSES = Set.of(
        "com/extendedae_plus/network/SetWirelessFrequencyC2SPacket",
        "com/extendedae_plus/network/TagInventoryFilterC2SPacket"
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchS50Jar3 <check|apply> <jarPath> <outDir>");
            System.exit(2);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        String jarName = jarPath.getFileName().toString();

        Map<String, byte[]> modified = new LinkedHashMap<>();
        List<String> pending = new ArrayList<>();

        try (JarFile jf = new JarFile(jarPath.toFile())) {
            Enumeration<JarEntry> en = jf.entries();
            while (en.hasMoreElements()) {
                JarEntry je = en.nextElement();
                String entryName = je.getName();

                // Mixin JSON compatibilityLevel hygiene
                if (entryName.endsWith(".json") && !entryName.contains("/") && entryName.toLowerCase().contains("mixin")) {
                    byte[] raw = readAll(jf, je);
                    byte[] upd = patchMixinJson(jarName, entryName, raw);
                    if (upd != null) {
                        pending.add(entryName + " (compat->JAVA_25)");
                        if (apply) modified.put(entryName, upd);
                    }
                    continue;
                }

                // Fullblock Energistics missing block.fulleng.* lang keys (A5-J4)
                if ("AE2-Suite-26.4.jar".equals(jarName) && "assets/fulleng/lang/en_us.json".equals(entryName)) {
                    byte[] raw = readAll(jf, je);
                    byte[] upd = patchFullengLangJson(raw);
                    if (upd != null) {
                        pending.add(entryName + " (add 8 block.fulleng.* lang keys)");
                        if (apply) modified.put(entryName, upd);
                    }
                    continue;
                }

                if (!entryName.endsWith(".class") || entryName.startsWith("META-INF/")) {
                    continue;
                }
                String clsName = entryName.substring(0, entryName.length() - 6);
                if (!isTargetClass(jarName, clsName)) {
                    continue;
                }

                byte[] raw = readAll(jf, je);
                ClassNode cn = new ClassNode();
                ClassReader cr = new ClassReader(raw);
                cr.accept(cn, 0);

                String detail = transformClass(jarName, cn);
                if (detail != null) {
                    pending.add(clsName + " (" + detail + ")");
                    if (apply) {
                        byte[] outBytes = writeAndVerify(cr, cn);
                        modified.put(entryName, outBytes);
                    }
                }
            }
        }

        if (!apply) {
            if (pending.isEmpty()) {
                System.out.println("CHECK " + jarName + ": APPLIED");
                System.exit(0);
            } else {
                System.out.println("CHECK " + jarName + ": MISSING (" + pending.size() + " entries)");
                for (String p : pending) System.out.println("  - " + p);
                System.exit(1);
            }
        }

        if (modified.isEmpty()) {
            System.out.println("APPLY " + jarName + ": ALREADY_APPLIED");
            return;
        }

        List<String> manifestLines = new ArrayList<>();
        int idx = 0;
        for (Map.Entry<String, byte[]> e : modified.entrySet()) {
            String outFile = "entry_" + (idx++) + ".bin";
            Files.write(outDir.resolve(outFile), e.getValue());
            manifestLines.add(outFile + "\t" + e.getKey());
        }
        Files.write(outDir.resolve("manifest.tsv"), manifestLines, StandardCharsets.UTF_8);
        System.out.println("APPLY " + jarName + ": PATCHED (" + modified.size() + " entries)");
        for (String p : pending) System.out.println("  + " + p);
    }

    private static byte[] readAll(JarFile jf, JarEntry je) throws Exception {
        try (InputStream is = jf.getInputStream(je)) {
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            is.transferTo(bos);
            return bos.toByteArray();
        }
    }

    private static byte[] patchMixinJson(String jarName, String entryName, byte[] raw) {
        if (!"AE2-Suite-26.4.jar".equals(jarName) && !"RefinedStorage-Suite-26.4.jar".equals(jarName)) {
            return null;
        }
        String text = new String(raw, StandardCharsets.UTF_8);
        if (text.contains("\"JAVA_25\"")) {
            return null;
        }
        String updated = null;
        for (String old : new String[] { "\"JAVA_8\"", "\"JAVA_11\"", "\"JAVA_16\"", "\"JAVA_17\"", "\"JAVA_21\"" }) {
            if (text.contains(old)) {
                updated = text.replace(old, "\"JAVA_25\"");
                break;
            }
        }
        if (updated == null && !text.contains("\"compatibilityLevel\"")) {
            int brace = text.indexOf('{');
            if (brace >= 0) {
                String nl = text.contains("\r\n") ? "\r\n" : "\n";
                updated = text.substring(0, brace + 1) + nl + "  \"compatibilityLevel\": \"JAVA_25\"," + text.substring(brace + 1);
            }
        }
        if (updated == null || updated.equals(text)) return null;
        return updated.getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] patchFullengLangJson(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8);
        if (text.contains("\"block.fulleng.terminal\"") && text.contains("\"block.fulleng.conversion_monitor\"")) {
            return null;
        }
        int close = text.lastIndexOf('}');
        if (close < 0) return null;
        String before = text.substring(0, close).trim();
        String nl = text.contains("\r\n") ? "\r\n" : "\n";
        StringBuilder sb = new StringBuilder();
        sb.append(before);
        if (!before.endsWith("{") && !before.endsWith(",")) {
            sb.append(",");
        }
        String[][] entries = new String[][] {
            { "block.fulleng.terminal", "ME Terminal" },
            { "block.fulleng.crafting_terminal", "ME Crafting Terminal" },
            { "block.fulleng.pattern_encoding_terminal", "ME Pattern Encoding Terminal" },
            { "block.fulleng.pattern_access_terminal", "ME Pattern Access Terminal" },
            { "block.fulleng.storage_monitor", "ME Storage Monitor" },
            { "block.fulleng.conversion_monitor", "ME Conversion Monitor" },
            { "block.fulleng.requester_terminal", "ME Requester Terminal" },
            { "block.fulleng.extended_pattern_access_terminal", "ME Extended Pattern Access Terminal" },
        };
        List<String[]> toAdd = new ArrayList<>();
        for (String[] e : entries) {
            if (!text.contains("\"" + e[0] + "\"")) {
                toAdd.add(e);
            }
        }
        if (toAdd.isEmpty()) return null;
        for (int i = 0; i < toAdd.size(); i++) {
            String k = toAdd.get(i)[0];
            String v = toAdd.get(i)[1];
            sb.append(nl).append("  \"").append(k).append("\": \"").append(v).append("\"");
            if (i + 1 < toAdd.size()) sb.append(",");
        }
        sb.append(nl).append("}").append(nl);
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static boolean isTargetClass(String jarName, String cls) {
        if ("AE2-Suite-26.4.jar".equals(jarName)) {
            return cls.equals("com/moakiee/ae2lt/mixin/recipeviewer/RecipeViewerMixinPlugin")
                || cls.equals("es/degrassi/appex/block/entity/ExperienceConverterEntity")
                || cls.equals("es/degrassi/experiencelib/ExperienceLib")
                || cls.equals("com/glodblock/github/extendedae/client/hooks/TagHook")
                || cls.equals("net/pedroksl/advanced_ae/common/items/armors/IUpgradeableItem")
                || cls.equals("appeng/core/network/serverbound/PartLeftClickPacket")
                || cls.equals("gripe/_90/fulleng/mixin/PartLeftClickPacketMixin")
                || cls.equals("com/extendedae_plus/network/ReturnLastPatternC2SPacket")
                || AE2_SAFE_GETBE_SERVER_CLASSES.contains(cls)
                || cls.equals("io/github/lounode/ae2cs/api/linker/broadcast/networking/BroadcastBandsField")
                || cls.equals("com/moakiee/ae2lt/network/railgun/RailgunFirePacket")
                || cls.equals("com/extendedae_plus/util/PatternProviderUIHelper")
                || cls.equals("com/extendedae_plus/mixin/ae2/client/gui/InterfaceScreenMixin")
                || AE2_DIR_CACHE_CLASSES.contains(cls);
        }
        if ("RefinedStorage-Suite-26.4.jar".equals(jarName)) {
            return cls.equals("com/refinedmods/refinedstorage/common/autocrafting/patterngrid/AlternativeContainerMenu")
                || cls.equals("com/refinedmods/refinedstorage/common/iface/InterfaceProxyExternalStorageProvider")
                || cls.equals("com/refinedmods/refinedstorage/common/autocrafting/PatternItem")
                || cls.equals("com/refinedmods/refinedstorage/api/storage/composite/CompositeStorageImpl")
                || cls.equals("com/refinedmods/refinedstorage/api/network/impl/autocrafting/TaskContainer")
                || cls.equals("com/refinedmods/refinedstorage/api/resource/list/MutableResourceListImpl");
        }
        if ("Super Factory Manager (SFM)-MC26.4-4.34.0.jar".equals(jarName)) {
            return cls.equals("ca/teamdman/sfml/program_builder/ProgramBuilder")
                || cls.equals("ca/teamdman/sfm/common/config/SFMConfigTracker")
                || cls.equals("ca/teamdman/sfm/common/config/SFMConfigTracker$ModConfigEventListeners")
                || cls.equals("ca/teamdman/sfm/common/config/SFMConfigTracker$GameConfigEventListeners")
                || cls.equals("ca/teamdman/sfm/common/net/SFMPacketHandlingContext")
                || cls.equals("ca/teamdman/sfml/ast/ResourceIdSet")
                || cls.equals("ca/teamdman/sfml/ast/ResourceIdentifier")
                || cls.equals("ca/teamdman/sfml/ast/ForgetStatement");
        }
        return false;
    }

    private static String transformClass(String jarName, ClassNode cn) {
        String c = cn.name;
        if ("AE2-Suite-26.4.jar".equals(jarName)) {
            if (c.equals("com/moakiee/ae2lt/mixin/recipeviewer/RecipeViewerMixinPlugin")) {
                return patchRecipeViewerMixinPlugin(cn);
            }
            if (c.equals("es/degrassi/appex/block/entity/ExperienceConverterEntity")) {
                return patchExpItemAccessLambda(cn, "lambda$registerCapability$1");
            }
            if (c.equals("es/degrassi/experiencelib/ExperienceLib")) {
                return patchExpItemAccessLambda(cn, "lambda$addCapabilities$0");
            }
            if (c.equals("com/glodblock/github/extendedae/client/hooks/TagHook")) {
                return patchTagHookTooltip(cn);
            }
            if (c.equals("net/pedroksl/advanced_ae/common/items/armors/IUpgradeableItem")) {
                return patchConsumeEnergy(cn);
            }
            if (c.equals("appeng/core/network/serverbound/PartLeftClickPacket")) {
                return patchSafeGetBEServerLevel(cn, "handleOnServer", true);
            }
            if (c.equals("gripe/_90/fulleng/mixin/PartLeftClickPacketMixin")) {
                return patchPartLeftClickMixin(cn);
            }
            if (c.equals("com/extendedae_plus/network/ReturnLastPatternC2SPacket")) {
                return patchSafeGetBELevel(cn, "findMatrixInventory");
            }
            if (AE2_SAFE_GETBE_SERVER_CLASSES.contains(c)) {
                return patchSafeGetBEServerLevel(cn, "lambda$handle$0", false);
            }
            if (c.equals("io/github/lounode/ae2cs/api/linker/broadcast/networking/BroadcastBandsField")) {
                return patchBoundedDecodeAlloc(cn, "read", 4096, 256);
            }
            if (c.equals("com/moakiee/ae2lt/network/railgun/RailgunFirePacket")) {
                return patchBoundedDecodeAlloc(cn, "decode", 4096, 256);
            }
            if (c.equals("com/extendedae_plus/util/PatternProviderUIHelper")) {
                return patchPatternProviderUIHelperFieldCache(cn);
            }
            if (c.equals("com/extendedae_plus/mixin/ae2/client/gui/InterfaceScreenMixin")) {
                return patchInterfaceScreenMixin(cn);
            }
            if (AE2_DIR_CACHE_CLASSES.contains(c)) {
                return patchLazyDirectionValues(cn);
            }
        }
        if ("RefinedStorage-Suite-26.4.jar".equals(jarName)) {
            if (c.equals("com/refinedmods/refinedstorage/common/autocrafting/patterngrid/AlternativeContainerMenu")) {
                return patchRsAlternativeContainerMenu(cn);
            }
            if (c.equals("com/refinedmods/refinedstorage/common/iface/InterfaceProxyExternalStorageProvider")) {
                return patchSafeGetBELevel(cn, "tryGetInterface");
            }
            if (c.equals("com/refinedmods/refinedstorage/common/autocrafting/PatternItem")) {
                return patchRsPatternItemBoundedCaches(cn);
            }
            if (c.equals("com/refinedmods/refinedstorage/api/storage/composite/CompositeStorageImpl")) {
                return patchRsCompositeStorage(cn);
            }
            if (c.equals("com/refinedmods/refinedstorage/api/network/impl/autocrafting/TaskContainer")) {
                return patchRsTaskContainerGetAmount(cn);
            }
            if (c.equals("com/refinedmods/refinedstorage/api/resource/list/MutableResourceListImpl")) {
                return patchRsMutableResourceListCopyState(cn);
            }
        }
        if ("Super Factory Manager (SFM)-MC26.4-4.34.0.jar".equals(jarName)) {
            if (c.equals("ca/teamdman/sfml/program_builder/ProgramBuilder")) {
                return patchSfmProgramBuilderCache(cn);
            }
            if (c.equals("ca/teamdman/sfm/common/config/SFMConfigTracker")) {
                return patchSfmConfigTracker(cn);
            }
            if (c.equals("ca/teamdman/sfm/common/config/SFMConfigTracker$ModConfigEventListeners")) {
                return patchSfmConfigTrackerModListener(cn);
            }
            if (c.equals("ca/teamdman/sfm/common/config/SFMConfigTracker$GameConfigEventListeners")) {
                return patchSfmConfigTrackerGameListener(cn);
            }
            if (c.equals("ca/teamdman/sfm/common/net/SFMPacketHandlingContext")) {
                return patchSafeGetBEServerLevel(cn, "compileAndThen", false);
            }
            if (c.equals("ca/teamdman/sfml/ast/ResourceIdSet")) {
                return patchSfmResourceIdSet(cn);
            }
            if (c.equals("ca/teamdman/sfml/ast/ResourceIdentifier")) {
                return patchSfmResourceIdentifierAssertValid(cn);
            }
            if (c.equals("ca/teamdman/sfml/ast/ForgetStatement")) {
                return patchSfmForgetStatementTick(cn);
            }
        }
        return null;
    }

    // ==================== HELPER UTILITIES ====================

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasMethodPrefix(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static byte[] writeAndVerify(ClassReader cr, ClassNode cn) {
        // Check zero duplicate (name, desc) fields & methods before writing
        Set<String> fKeys = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fKeys.add(k)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + k);
            }
        }
        Set<String> mKeys = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!mKeys.add(k)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + k);
            }
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES!)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        // Enforce Java 25 max major version <= 69
        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69 in " + cn.name + ": " + major);
        }

        // Re-read & run BasicVerifier on every method
        ClassNode verifyNode = new ClassNode();
        new ClassReader(out).accept(verifyNode, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : verifyNode.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(verifyNode.name, mn);
            } catch (Throwable t) {
                throw new IllegalStateException("BasicVerifier failed on " + verifyNode.name + "." + mn.name + mn.desc + ": " + t.getMessage(), t);
            }
        }
        return out;
    }

    // ==================== AE2-SUITE TRANSFORMATIONS ====================

    // 1. RecipeViewerMixinPlugin JPMS ModuleClassLoader resource fallback
    private static String patchRecipeViewerMixinPlugin(ClassNode cn) {
        String helperName = "oalgo$s50ResourceExists";
        String helperDesc = "(Ljava/lang/ClassLoader;Ljava/lang/String;)Z";
        if (hasMethod(cn, helperName, helperDesc)) return null;

        MethodNode target = findMethod(cn, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z");
        if (target == null) return null;

        boolean replaced = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "java/lang/ClassLoader".equals(mi.owner)
                    && "getResource".equals(mi.name)
                    && "(Ljava/lang/String;)Ljava/net/URL;".equals(mi.desc)) {
                AbstractInsnNode next = mi.getNext();
                if (next instanceof JumpInsnNode ji && ji.getOpcode() == IFNONNULL) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                    ji.setOpcode(IFNE);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) return null;

        // private static synthetic boolean oalgo$s50ResourceExists(ClassLoader cl, String path)
        // {
        //   if (cl != null && cl.getResource(path) != null) return true;
        //   try {
        //     InputStream is = MixinService.getService().getResourceAsStream(path);
        //     if (is != null) { is.close(); return true; }
        //   } catch (Throwable ignored) {}
        //   return false;
        // }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        LabelNode lTry = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lFallback = new LabelNode();
        LabelNode lFalse = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, "java/lang/Throwable"));
        InsnList il = h.instructions;
        // if (cl != null && cl.getResource(path) != null) return true;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lFallback));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ClassLoader", "getResource", "(Ljava/lang/String;)Ljava/net/URL;", false));
        il.add(new JumpInsnNode(IFNULL, lFallback));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lFallback);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/ClassLoader", "java/lang/String" }, 0, new Object[] {}));
        il.add(lTry);
        il.add(new MethodInsnNode(INVOKESTATIC, "org/spongepowered/asm/service/MixinService", "getService", "()Lorg/spongepowered/asm/service/IMixinService;", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "org/spongepowered/asm/service/IMixinService", "getResourceAsStream", "(Ljava/lang/String;)Ljava/io/InputStream;", true));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lTryEnd));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/io/InputStream", "close", "()V", false));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lTryEnd);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/ClassLoader", "java/lang/String" }, 0, new Object[] {}));
        il.add(new JumpInsnNode(GOTO, lFalse));

        il.add(lCatch);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/ClassLoader", "java/lang/String" }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));

        il.add(lFalse);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/ClassLoader", "java/lang/String" }, 0, new Object[] {}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        cn.methods.add(h);
        return "JPMS MixinService fallback for JEI mixins";
    }

    // 2. ExperienceConverterEntity.lambda$registerCapability$1 & ExperienceLib.lambda$addCapabilities$0
    // Eliminates eager Optional.ofNullable(access).orElse(ItemAccess.forStack(stack)) and guards empty ItemStack.
    private static String patchExpItemAccessLambda(ClassNode cn, String lambdaName) {
        String implName = "oalgo$s50" + lambdaName.replace('$', '_') + "Impl";
        String resolveName = "oalgo$s50ResolveItemAccess";
        String resolveDesc = "(L" + ITEM_STACK + ";L" + ITEM_ACCESS + ";)L" + ITEM_ACCESS + ";";
        if (hasMethod(cn, resolveName, resolveDesc)) return null;

        String lambdaDesc = "(L" + ITEM_STACK + ";L" + ITEM_ACCESS + ";)Les/degrassi/experiencelib/api/capability/IExperienceHandler;";
        MethodNode orig = findMethod(cn, lambdaName, lambdaDesc);
        if (orig == null) return null;

        // Replace pattern: ALOAD 1; Optional.ofNullable; ALOAD 0; ItemAccess.forStack; Optional.orElse; CHECKCAST ItemAccess
        // with: ALOAD 0; ALOAD 1; INVOKESTATIC resolveItemAccess
        boolean replaced = false;
        AbstractInsnNode[] arr = orig.instructions.toArray();
        for (int i = 0; i + 5 < arr.length; i++) {
            if (arr[i] instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 1
                    && arr[i + 1] instanceof MethodInsnNode m1 && "java/util/Optional".equals(m1.owner) && "ofNullable".equals(m1.name)
                    && arr[i + 2] instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                    && arr[i + 3] instanceof MethodInsnNode m2 && ITEM_ACCESS.equals(m2.owner) && "forStack".equals(m2.name)
                    && arr[i + 4] instanceof MethodInsnNode m3 && "java/util/Optional".equals(m3.owner) && "orElse".equals(m3.name)
                    && arr[i + 5] instanceof TypeInsnNode tc && tc.getOpcode() == CHECKCAST && ITEM_ACCESS.equals(tc.desc)) {
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(ALOAD, 0));
                repl.add(new VarInsnNode(ALOAD, 1));
                repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, resolveName, resolveDesc, false));
                orig.instructions.insertBefore(arr[i], repl);
                for (int k = 0; k < 6; k++) orig.instructions.remove(arr[i + k]);
                replaced = true;
                break;
            }
        }
        if (!replaced) return null;

        // Rename orig to implName and create guarded wrapper lambdaName:
        // if (access == null && (stack == null || stack.isEmpty())) return null;
        // return impl(stack, access);
        int origAccess = orig.access;
        orig.name = implName;
        orig.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, lambdaName, lambdaDesc, null, null);
        LabelNode lCall = new LabelNode();
        LabelNode lRetNull = new LabelNode();
        InsnList wi = wrap.instructions;
        wi.add(new VarInsnNode(ALOAD, 1));
        wi.add(new JumpInsnNode(IFNONNULL, lCall));
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new JumpInsnNode(IFNULL, lRetNull));
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        wi.add(new JumpInsnNode(IFEQ, lCall));
        wi.add(lRetNull);
        wi.add(new FrameNode(F_FULL, 2, new Object[] { ITEM_STACK, ITEM_ACCESS }, 0, new Object[] {}));
        wi.add(new InsnNode(ACONST_NULL));
        wi.add(new InsnNode(ARETURN));
        wi.add(lCall);
        wi.add(new FrameNode(F_FULL, 2, new Object[] { ITEM_STACK, ITEM_ACCESS }, 0, new Object[] {}));
        wi.add(new VarInsnNode(ALOAD, 0));
        wi.add(new VarInsnNode(ALOAD, 1));
        wi.add(new MethodInsnNode(INVOKESTATIC, cn.name, implName, lambdaDesc, false));
        wi.add(new InsnNode(ARETURN));
        cn.methods.add(wrap);

        // Helper: resolveItemAccess(stack, access) -> access != null ? access : ItemAccess.forStack(stack)
        MethodNode res = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, resolveName, resolveDesc, null, null);
        LabelNode lForStack = new LabelNode();
        InsnList ri = res.instructions;
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new JumpInsnNode(IFNULL, lForStack));
        ri.add(new VarInsnNode(ALOAD, 1));
        ri.add(new InsnNode(ARETURN));
        ri.add(lForStack);
        ri.add(new FrameNode(F_FULL, 2, new Object[] { ITEM_STACK, ITEM_ACCESS }, 0, new Object[] {}));
        ri.add(new VarInsnNode(ALOAD, 0));
        ri.add(new MethodInsnNode(INVOKESTATIC, ITEM_ACCESS, "forStack", "(L" + ITEM_STACK + ";)L" + ITEM_ACCESS + ";", true));
        ri.add(new InsnNode(ARETURN));
        cn.methods.add(res);

        return "lazy ItemAccess.forStack + empty-stack guard";
    }

    // 3. TagHook.hookTooltip(ItemStack, List) empty-stack guard
    private static String patchTagHookTooltip(ClassNode cn) {
        String implName = "oalgo$s50HookTooltipImpl";
        String desc = "(L" + ITEM_STACK + ";Ljava/util/List;)V";
        if (hasMethod(cn, implName, desc)) return null;

        MethodNode orig = findMethod(cn, "hookTooltip", desc);
        if (orig == null) return null;

        int origAccess = orig.access;
        orig.name = implName;
        orig.access = ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, "hookTooltip", desc, null, null);
        LabelNode lRet = new LabelNode();
        LabelNode lCall = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCall));
        il.add(lRet);
        il.add(new FrameNode(F_FULL, 2, new Object[] { ITEM_STACK, "java/util/List" }, 0, new Object[] {}));
        il.add(new InsnNode(RETURN));
        il.add(lCall);
        il.add(new FrameNode(F_FULL, 2, new Object[] { ITEM_STACK, "java/util/List" }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, implName, desc, false));
        il.add(new InsnNode(RETURN));
        cn.methods.add(wrap);
        return "empty-stack guard before ItemAccess.forStack";
    }

    // 4. IUpgradeableItem.consumeEnergy(Player, ItemStack, int) null/empty-stack guard
    private static String patchConsumeEnergy(ClassNode cn) {
        String implName = "oalgo$s50ConsumeEnergyImpl";
        String desc = "(Lnet/minecraft/world/entity/player/Player;L" + ITEM_STACK + ";I)V";
        if (hasMethod(cn, implName, desc)) return null;

        MethodNode orig = findMethod(cn, "consumeEnergy", desc);
        if (orig == null) return null;

        int origAccess = orig.access;
        orig.name = implName;
        orig.access = ACC_PRIVATE | ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(origAccess, "consumeEnergy", desc, null, null);
        LabelNode lRet = new LabelNode();
        LabelNode lCall = new LabelNode();
        InsnList il = wrap.instructions;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lCall));
        il.add(lRet);
        il.add(new FrameNode(F_FULL, 4, new Object[] { cn.name, "net/minecraft/world/entity/player/Player", ITEM_STACK, INTEGER }, 0, new Object[] {}));
        il.add(new InsnNode(RETURN));
        il.add(lCall);
        il.add(new FrameNode(F_FULL, 4, new Object[] { cn.name, "net/minecraft/world/entity/player/Player", ITEM_STACK, INTEGER }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKESPECIAL, cn.name, implName, desc, true));
        il.add(new InsnNode(RETURN));
        cn.methods.add(wrap);
        return "empty-stack guard before ItemAccess.forStack";
    }

    // 5. Safe getBlockEntity with isLoaded(pos) check (ServerLevel variant)
    private static String patchSafeGetBEServerLevel(ClassNode cn, String methodName, boolean publicHelper) {
        String helperName = "oalgo$s50SafeGetBE";
        String helperDesc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";";
        if (hasMethod(cn, helperName, helperDesc)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals(methodName)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && SERVER_LEVEL.equals(mi.owner)
                        && "getBlockEntity".equals(mi.name)
                        && ("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";").equals(mi.desc)) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                    hits++;
                }
            }
        }
        if (hits == 0) return null;

        int acc = (publicHelper ? ACC_PUBLIC : ACC_PRIVATE) | ACC_STATIC | ACC_SYNTHETIC;
        cn.methods.add(buildSafeGetBEHelper(acc, helperName, SERVER_LEVEL));
        return "isLoaded guard on ServerLevel.getBlockEntity (" + hits + " call(s))";
    }

    private static String patchPartLeftClickMixin(ClassNode cn) {
        String helperOwner = "appeng/core/network/serverbound/PartLeftClickPacket";
        String helperName = "oalgo$s50SafeGetBE";
        String helperDesc = "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";";
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("handleConversionMonitorClick")) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && SERVER_LEVEL.equals(mi.owner)
                        && "getBlockEntity".equals(mi.name)
                        && ("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";").equals(mi.desc)) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = helperOwner;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                    hits++;
                }
            }
        }
        return hits > 0 ? "isLoaded guard via PartLeftClickPacket.oalgo$s50SafeGetBE" : null;
    }

    // 6. Safe getBlockEntity with isLoaded(pos) check (Level variant)
    private static String patchSafeGetBELevel(ClassNode cn, String methodName) {
        String helperName = "oalgo$s50SafeGetBE";
        String helperDesc = "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";";
        if (hasMethod(cn, helperName, helperDesc)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals(methodName)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && LEVEL.equals(mi.owner)
                        && "getBlockEntity".equals(mi.name)
                        && ("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";").equals(mi.desc)) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                    hits++;
                }
            }
        }
        if (hits == 0) return null;

        cn.methods.add(buildSafeGetBEHelper(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, LEVEL));
        return "isLoaded guard on Level.getBlockEntity (" + hits + " call(s))";
    }

    private static MethodNode buildSafeGetBEHelper(int access, String name, String levelOwner) {
        String desc = "(L" + levelOwner + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";";
        MethodNode m = new MethodNode(access, name, desc, null, null);
        LabelNode lNull = new LabelNode();
        InsnList il = m.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lNull));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lNull));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, levelOwner, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lNull));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, levelOwner, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        il.add(new InsnNode(ARETURN));
        il.add(lNull);
        il.add(new FrameNode(F_FULL, 2, new Object[] { levelOwner, BLOCK_POS }, 0, new Object[] {}));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));
        return m;
    }

    // 7. Bounded network decode allocation guard (OOM DoS fix)
    // Intercepts `readVarInt(); ISTORE k; NEW ArrayList; DUP; ILOAD k; INVOKESPECIAL ArrayList.<init>(I)V`
    // -> validates 0 <= n <= maxEntries (throws IllegalArgumentException) and caps initial capacity to initCap.
    private static String patchBoundedDecodeAlloc(ClassNode cn, String methodName, int maxEntries, int initCap) {
        String boundName = "oalgo$s50BoundCount";
        String capName = "oalgo$s50CapInit";
        if (hasMethod(cn, boundName, "(I)I")) return null;

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(methodName)) {
                target = mn;
                break;
            }
        }
        if (target == null) return null;

        boolean patched = false;
        for (AbstractInsnNode n0 = target.instructions.getFirst(); n0 != null; n0 = n0.getNext()) {
            if (!(n0 instanceof MethodInsnNode rvi) || !"readVarInt".equals(rvi.name) || !"()I".equals(rvi.desc)) continue;
            AbstractInsnNode n1 = nextReal(n0);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);
            if (n1 instanceof VarInsnNode st && st.getOpcode() == ISTORE
                    && n2 instanceof TypeInsnNode nw && nw.getOpcode() == NEW && "java/util/ArrayList".equals(nw.desc)
                    && n3 != null && n3.getOpcode() == DUP
                    && n4 instanceof VarInsnNode ld && ld.getOpcode() == ILOAD && ld.var == st.var
                    && n5 instanceof MethodInsnNode init && init.getOpcode() == INVOKESPECIAL
                    && "java/util/ArrayList".equals(init.owner) && "<init>".equals(init.name) && "(I)V".equals(init.desc)) {
                target.instructions.insert(rvi, new MethodInsnNode(INVOKESTATIC, cn.name, boundName, "(I)I", false));
                target.instructions.insert(ld, new MethodInsnNode(INVOKESTATIC, cn.name, capName, "(I)I", false));
                patched = true;
                break;
            }
        }
        if (!patched) return null;

        // boundCount(int n): if (n < 0 || n > maxEntries) throw new IllegalArgumentException(...); return n;
        MethodNode mb = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, boundName, "(I)I", null, null);
        LabelNode lThrow = new LabelNode();
        LabelNode lOk = new LabelNode();
        InsnList bi = mb.instructions;
        bi.add(new VarInsnNode(ILOAD, 0));
        bi.add(new JumpInsnNode(IFLT, lThrow));
        bi.add(new VarInsnNode(ILOAD, 0));
        bi.add(new IntInsnNode(SIPUSH, maxEntries));
        bi.add(new JumpInsnNode(IF_ICMPLE, lOk));
        bi.add(lThrow);
        bi.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 0, new Object[] {}));
        bi.add(new TypeInsnNode(NEW, "java/lang/IllegalArgumentException"));
        bi.add(new InsnNode(DUP));
        bi.add(new LdcInsnNode("Decoded list size out of bounds"));
        bi.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        bi.add(new InsnNode(ATHROW));
        bi.add(lOk);
        bi.add(new FrameNode(F_FULL, 1, new Object[] { INTEGER }, 0, new Object[] {}));
        bi.add(new VarInsnNode(ILOAD, 0));
        bi.add(new InsnNode(IRETURN));
        cn.methods.add(mb);

        // capInit(int n): return Math.min(n, initCap);
        MethodNode mc = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, capName, "(I)I", null, null);
        InsnList ci = mc.instructions;
        ci.add(new VarInsnNode(ILOAD, 0));
        ci.add(new IntInsnNode(SIPUSH, initCap));
        ci.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        ci.add(new InsnNode(IRETURN));
        cn.methods.add(mc);

        return "bounded decode list size <= " + maxEntries + " (init cap " + initCap + ")";
    }

    // 8. Lazy Direction.values() caching (zero <clinit> side effects, explicit F_SAME1 frame)
    private static String patchLazyDirectionValues(ClassNode cn) {
        String fieldName = "oalgo$s50Dirs";
        String helperName = "oalgo$s50GetDirs";
        String helperDesc = "()" + DIRECTION_ARR;
        if (hasField(cn, fieldName) || hasMethod(cn, helperName, helperDesc)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) || mn.name.startsWith("$j25$") || mn.name.startsWith(MARKER_PREFIX)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESTATIC
                        && DIRECTION.equals(mi.owner)
                        && "values".equals(mi.name)
                        && helperDesc.equals(mi.desc)) {
                    mi.owner = cn.name;
                    mi.name = helperName;
                    hits++;
                }
            }
        }
        if (hits == 0) return null;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, fieldName, DIRECTION_ARR, null, null));

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        LabelNode lRet = new LabelNode();
        InsnList il = h.instructions;
        il.add(new FieldInsnNode(GETSTATIC, cn.name, fieldName, DIRECTION_ARR));
        il.add(new InsnNode(DUP));
        il.add(new JumpInsnNode(IFNONNULL, lRet));
        il.add(new InsnNode(POP));
        il.add(new MethodInsnNode(INVOKESTATIC, DIRECTION, "values", helperDesc, false));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, fieldName, DIRECTION_ARR));
        il.add(lRet);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[] { DIRECTION_ARR }));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        return "lazy cached Direction.values() (" + hits + " site(s))";
    }

    // 8b. PatternProviderUIHelper cached reflection helper + InterfaceScreenMixin rewrite (A4-J3a)
    private static String patchPatternProviderUIHelperFieldCache(ClassNode cn) {
        String cacheField = "oalgo$s50FieldCache";
        String helperName = "oalgo$s50ReadDeclaredField";
        String helperDesc = "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;";
        if (hasField(cn, cacheField) || hasMethod(cn, helperName, helperDesc)) return null;

        String chm = "java/util/concurrent/ConcurrentHashMap";
        String opt = "java/util/Optional";
        String fld = "java/lang/reflect/Field";
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, cacheField, "L" + chm + ";", null, null));

        // public static synthetic Object oalgo$s50ReadDeclaredField(Object target, String name) {
        //   if (target == null) return null;
        //   ConcurrentHashMap map = oalgo$s50FieldCache;
        //   if (map == null) { map = new ConcurrentHashMap(); oalgo$s50FieldCache = map; }
        //   Class cls = target.getClass();
        //   Optional cached = (Optional) map.get(cls);
        //   if (cached == null) {
        //     Field f = null;
        //     try { f = cls.getDeclaredField(name); f.setAccessible(true); } catch (Throwable ignored) { f = null; }
        //     cached = Optional.ofNullable(f);
        //     map.putIfAbsent(cls, cached);
        //   }
        //   if (!cached.isPresent()) return null;
        //   try { return ((Field) cached.get()).get(target); } catch (Throwable ignored) { return null; }
        // }
        // Note: key by cls + ":" + name (only called with "slot" so cls alone is unambiguous, but we key by cls).
        MethodNode h = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        LabelNode lNonNull = new LabelNode();
        LabelNode lHaveMap = new LabelNode();
        LabelNode lTryLookup = new LabelNode();
        LabelNode lTryLookupEnd = new LabelNode();
        LabelNode lCatchLookup = new LabelNode();
        LabelNode lStoreCached = new LabelNode();
        LabelNode lHaveCached = new LabelNode();
        LabelNode lTryGet = new LabelNode();
        LabelNode lTryGetEnd = new LabelNode();
        LabelNode lCatchGet = new LabelNode();

        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryLookup, lTryLookupEnd, lCatchLookup, "java/lang/Throwable"));
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTryGet, lTryGetEnd, lCatchGet, "java/lang/Throwable"));

        InsnList il = h.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, lNonNull));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lNonNull);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/Object", "java/lang/String" }, 0, new Object[] {}));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, cacheField, "L" + chm + ";"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNONNULL, lHaveMap));
        il.add(new TypeInsnNode(NEW, chm));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, chm, "<init>", "()V", false));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, cacheField, "L" + chm + ";"));

        il.add(lHaveMap);
        il.add(new FrameNode(F_FULL, 3, new Object[] { "java/lang/Object", "java/lang/String", chm }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, opt));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNONNULL, lHaveCached));

        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(lTryLookup);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)L" + fld + ";", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, fld, "setAccessible", "(Z)V", false));
        il.add(lTryLookupEnd);
        il.add(new JumpInsnNode(GOTO, lStoreCached));

        il.add(lCatchLookup);
        il.add(new FrameNode(F_FULL, 6, new Object[] { "java/lang/Object", "java/lang/String", chm, "java/lang/Class", opt, fld }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(lStoreCached);
        il.add(new FrameNode(F_FULL, 6, new Object[] { "java/lang/Object", "java/lang/String", chm, "java/lang/Class", opt, fld }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, opt, "ofNullable", "(Ljava/lang/Object;)L" + opt + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chm, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));

        il.add(lHaveCached);
        il.add(new FrameNode(F_FULL, 5, new Object[] { "java/lang/Object", "java/lang/String", chm, "java/lang/Class", opt }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, opt, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lTryGet));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        il.add(lTryGet);
        il.add(new FrameNode(F_FULL, 5, new Object[] { "java/lang/Object", "java/lang/String", chm, "java/lang/Class", opt }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, opt, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, fld));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, fld, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(lTryGetEnd);
        il.add(new InsnNode(ARETURN));

        il.add(lCatchGet);
        il.add(new FrameNode(F_FULL, 5, new Object[] { "java/lang/Object", "java/lang/String", chm, "java/lang/Class", opt }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        cn.methods.add(h);
        return "cached declared-field lookup helper (A4-J3a)";
    }

    private static String patchInterfaceScreenMixin(ClassNode cn) {
        String helperOwner = "com/extendedae_plus/util/PatternProviderUIHelper";
        String helperName = "oalgo$s50ReadDeclaredField";
        String helperDesc = "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;";
        int hits = 0;

        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("eap$updateLastConfigFromHover") && !mn.name.equals("eap$sendAdjustForHoveredConfig")) {
                continue;
            }
            // Match: ALOAD slotVar; getClass(); LDC "slot"; getDeclaredField; ASTORE fVar;
            //        ALOAD fVar; ICONST_1; setAccessible(true); ALOAD fVar; ALOAD slotVar; Field.get
            for (AbstractInsnNode n0 = mn.instructions.getFirst(); n0 != null; n0 = n0.getNext()) {
                if (!(n0 instanceof VarInsnNode vSlot) || vSlot.getOpcode() != ALOAD) continue;
                AbstractInsnNode n1 = nextReal(n0);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                AbstractInsnNode n6 = nextReal(n5);
                AbstractInsnNode n7 = nextReal(n6);
                AbstractInsnNode n8 = nextReal(n7);
                AbstractInsnNode n9 = nextReal(n8);
                AbstractInsnNode n10 = nextReal(n9);
                if (n1 instanceof MethodInsnNode m1 && "java/lang/Object".equals(m1.owner) && "getClass".equals(m1.name)
                        && n2 instanceof LdcInsnNode ldc && "slot".equals(ldc.cst)
                        && n3 instanceof MethodInsnNode m2 && "java/lang/Class".equals(m2.owner) && "getDeclaredField".equals(m2.name)
                        && n4 instanceof VarInsnNode vfStore && vfStore.getOpcode() == ASTORE
                        && n5 instanceof VarInsnNode vfLoad1 && vfLoad1.getOpcode() == ALOAD && vfLoad1.var == vfStore.var
                        && n6 != null && n6.getOpcode() == ICONST_1
                        && n7 instanceof MethodInsnNode m3 && "java/lang/reflect/Field".equals(m3.owner) && "setAccessible".equals(m3.name)
                        && n8 instanceof VarInsnNode vfLoad2 && vfLoad2.getOpcode() == ALOAD && vfLoad2.var == vfStore.var
                        && n9 instanceof VarInsnNode vSlot2 && vSlot2.getOpcode() == ALOAD && vSlot2.var == vSlot.var
                        && n10 instanceof MethodInsnNode m4 && "java/lang/reflect/Field".equals(m4.owner) && "get".equals(m4.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, vSlot.var));
                    repl.add(new LdcInsnNode("slot"));
                    repl.add(new MethodInsnNode(INVOKESTATIC, helperOwner, helperName, helperDesc, false));
                    mn.instructions.insertBefore(n0, repl);
                    mn.instructions.remove(n0);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    mn.instructions.remove(n4);
                    mn.instructions.remove(n5);
                    mn.instructions.remove(n6);
                    mn.instructions.remove(n7);
                    mn.instructions.remove(n8);
                    mn.instructions.remove(n9);
                    mn.instructions.remove(n10);
                    hits++;
                    break;
                }
            }
        }
        return hits > 0 ? "cached zero-exception slot reflection (" + hits + " hover method(s), A4-J3a)" : null;
    }

    // ==================== REFINED STORAGE TRANSFORMATIONS ====================

    // 8c. AlternativeContainerMenu.lambda$filter$0: replace client-only I18n.get with common Language.getInstance().getOrDefault (A3-4)
    private static String patchRsAlternativeContainerMenu(ClassNode cn) {
        String markerField = "oalgo$s50CommonLangFilter";
        if (hasField(cn, markerField)) return null;

        String altCls = "com/refinedmods/refinedstorage/common/autocrafting/patterngrid/Alternative";
        MethodNode mn = findMethod(cn, "lambda$filter$0", "(Ljava/lang/String;L" + altCls + ";)V");
        if (mn == null) return null;

        // Verify original still references I18n
        boolean hasI18n = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "net/minecraft/client/resources/language/I18n".equals(mi.owner)) {
                hasI18n = true;
                break;
            }
        }
        if (!hasI18n) return null;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // 0=String query, 1=Alternative alt, 2=String key, 3=String translated
        LabelNode lCheckId = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, altCls, "getTranslationKey", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/locale/Language", "getInstance", "()Lnet/minecraft/locale/Language;", false));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/locale/Language", "getOrDefault", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lCheckId));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        il.add(new FieldInsnNode(GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckId));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, altCls, "setVisible", "(Z)V", false));
        il.add(new InsnNode(RETURN));

        il.add(lCheckId);
        il.add(new FrameNode(F_FULL, 4, new Object[] { "java/lang/String", altCls, "java/lang/String", "java/lang/String" }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, altCls, "getId", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        il.add(new FieldInsnNode(GETSTATIC, "java/util/Locale", "ROOT", "Ljava/util/Locale;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, altCls, "setVisible", "(Z)V", false));
        il.add(new InsnNode(RETURN));

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerField, "Z", null, 1));
        return "replace client-only I18n.get with common Language.getInstance() (A3-4)";
    }

    // 9. PatternItem bounded eviction on 4 static UUID caches
    private static String patchRsPatternItemBoundedCaches(ClassNode cn) {
        String helperName = "oalgo$s50BoundedPut";
        String helperDesc = "(Ljava/util/Map;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;";
        if (hasMethod(cn, helperName, helperDesc)) return null;

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$getCached")) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEINTERFACE
                        && "java/util/Map".equals(mi.owner)
                        && "put".equals(mi.name)
                        && "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;".equals(mi.desc)) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = helperName;
                    mi.desc = helperDesc;
                    mi.itf = false;
                    hits++;
                }
            }
        }
        if (hits == 0) return null;

        // private static synthetic Object oalgo$s50BoundedPut(Map map, Object k, Object v) {
        //   synchronized (map) {
        //     if (map.size() >= 4096) map.clear();
        //     return map.put(k, v);
        //   }
        // }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        LabelNode lTry = new LabelNode();
        LabelNode lPut = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        h.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, null));

        InsnList il = h.instructions;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(MONITORENTER));
        il.add(lTry);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new JumpInsnNode(IF_ICMPLT, lPut));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        il.add(lPut);
        il.add(new FrameNode(F_FULL, 4, new Object[] { "java/util/Map", "java/lang/Object", "java/lang/Object", "java/util/Map" }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(lTryEnd);
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(F_FULL, 4, new Object[] { "java/util/Map", "java/lang/Object", "java/lang/Object", "java/util/Map" }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new InsnNode(ATHROW));
        cn.methods.add(h);

        return "bounded static UUID pattern caches <= 4096 (" + hits + " caches)";
    }

    // 10. CompositeStorageImpl.getStored() & findTrackedResourceByActorType(...) zero-alloc loops
    private static String patchRsCompositeStorage(ClassNode cn) {
        String markerField = "oalgo$s50OptComposite";
        if (hasField(cn, markerField)) return null;

        MethodNode mStored = findMethod(cn, "getStored", "()J");
        MethodNode mTracked = findMethod(cn, "findTrackedResourceByActorType",
                "(Lcom/refinedmods/refinedstorage/api/resource/ResourceKey;Ljava/lang/Class;)Ljava/util/Optional;");
        if (mStored == null || mTracked == null) return null;

        // Replace getStored():
        // long sum = 0L;
        // List<Storage> list = this.insertSources;
        // for (int i = 0, n = list.size(); i < n; i++) sum += list.get(i).getStored();
        // return sum;
        mStored.instructions.clear();
        mStored.tryCatchBlocks.clear();
        mStored.localVariables = null;
        {
            LabelNode lLoop = new LabelNode();
            LabelNode lEnd = new LabelNode();
            InsnList il = mStored.instructions;
            il.add(new InsnNode(LCONST_0));
            il.add(new VarInsnNode(LSTORE, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "insertSources", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, new Object[] { cn.name, LONG, "java/util/List", INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "com/refinedmods/refinedstorage/api/storage/Storage"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "com/refinedmods/refinedstorage/api/storage/Storage", "getStored", "()J", true));
            il.add(new InsnNode(LADD));
            il.add(new VarInsnNode(LSTORE, 1));
            il.add(new org.objectweb.asm.tree.IincInsnNode(5, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lEnd);
            il.add(new FrameNode(F_FULL, 5, new Object[] { cn.name, LONG, "java/util/List", INTEGER, INTEGER }, 0, new Object[] {}));
            il.add(new VarInsnNode(LLOAD, 1));
            il.add(new InsnNode(LRETURN));
        }

        // Replace findTrackedResourceByActorType(ResourceKey res, Class actorType):
        // TrackedResource best = null;
        // long bestTime = Long.MIN_VALUE;
        // List<Storage> list = this.insertSources;
        // for (int i = 0, n = list.size(); i < n; i++) {
        //   Storage s = list.get(i);
        //   if (s instanceof TrackedStorage ts) {
        //     Optional<TrackedResource> opt = ts.findTrackedResourceByActorType(res, actorType);
        //     if (opt.isPresent()) {
        //       TrackedResource tr = opt.get();
        //       long t = tr.getTime();
        //       if (best == null || t > bestTime) { best = tr; bestTime = t; }
        //     }
        //   }
        // }
        // return Optional.ofNullable(best);
        mTracked.instructions.clear();
        mTracked.tryCatchBlocks.clear();
        mTracked.localVariables = null;
        {
            String resKey = "com/refinedmods/refinedstorage/api/resource/ResourceKey";
            String trackedStorage = "com/refinedmods/refinedstorage/api/storage/tracked/TrackedStorage";
            String trackedRes = "com/refinedmods/refinedstorage/api/storage/tracked/TrackedResource";
            Object[] frameLocals = new Object[] {
                cn.name, resKey, "java/lang/Class", trackedRes, LONG, "java/util/List", INTEGER, INTEGER
            };
            // Local slots: 0=this, 1=res, 2=actorType, 3=best, 4..5=bestTime(J), 6=list, 7=n, 8=i, 9=s/opt, 10=tr, 11..12=t(J)
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lUpdate = new LabelNode();
            LabelNode lEnd = new LabelNode();
            InsnList il = mTracked.instructions;
            il.add(new InsnNode(ACONST_NULL));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new LdcInsnNode(Long.MIN_VALUE));
            il.add(new VarInsnNode(LSTORE, 4));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "insertSources", "Ljava/util/List;"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 8));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, frameLocals.length, frameLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IF_ICMPGE, lEnd));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new TypeInsnNode(INSTANCEOF, trackedStorage));
            il.add(new JumpInsnNode(IFEQ, lNext));

            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new TypeInsnNode(CHECKCAST, trackedStorage));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, trackedStorage, "findTrackedResourceByActorType",
                    "(L" + resKey + ";Ljava/lang/Class;)Ljava/util/Optional;", true));
            il.add(new VarInsnNode(ASTORE, 9));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));

            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, trackedRes));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, trackedRes, "getTime", "()J", false));
            il.add(new VarInsnNode(LSTORE, 11));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lUpdate));
            il.add(new VarInsnNode(LLOAD, 11));
            il.add(new VarInsnNode(LLOAD, 4));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFLE, lNext));

            il.add(lUpdate);
            Object[] updateLocals = new Object[] {
                cn.name, resKey, "java/lang/Class", trackedRes, LONG, "java/util/List", INTEGER, INTEGER, "java/util/Optional", trackedRes, LONG
            };
            il.add(new FrameNode(F_FULL, updateLocals.length, updateLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(LLOAD, 11));
            il.add(new VarInsnNode(LSTORE, 4));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, frameLocals.length, frameLocals, 0, new Object[] {}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(8, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lEnd);
            il.add(new FrameNode(F_FULL, frameLocals.length, frameLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false));
            il.add(new InsnNode(ARETURN));
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerField, "Z", null, 1));
        return "zero-alloc loops in getStored + findTrackedResourceByActorType";
    }

    // 11. TaskContainer.getAmount(ResourceKey) zero-alloc indexed loop
    private static String patchRsTaskContainerGetAmount(ClassNode cn) {
        String markerField = "oalgo$s50OptTaskAmount";
        if (hasField(cn, markerField)) return null;

        String resKey = "com/refinedmods/refinedstorage/api/resource/ResourceKey";
        String taskItf = "com/refinedmods/refinedstorage/api/autocrafting/task/Task";
        MethodNode mn = findMethod(cn, "getAmount", "(L" + resKey + ";)J");
        if (mn == null) return null;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // Slots: 0=this, 1=resource, 2..3=sum(J), 4=list, 5=n, 6=i, 7=task
        Object[] loopLocals = new Object[] { cn.name, resKey, LONG, "java/util/List", INTEGER, INTEGER };
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new InsnNode(LCONST_0));
        il.add(new VarInsnNode(LSTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "tasks", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, taskItf));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, taskItf, "getResource", "()L" + resKey + ";", true));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, resKey, "equals", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFEQ, lNext));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, taskItf, "getAmount", "()J", true));
        il.add(new InsnNode(LADD));
        il.add(new VarInsnNode(LSTORE, 2));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new org.objectweb.asm.tree.IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lEnd);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new InsnNode(LRETURN));

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerField, "Z", null, 1));
        return "zero-alloc indexed loop in getAmount";
    }

    // 12. MutableResourceListImpl.copyState() zero-stream pre-sized ArrayList copy
    private static String patchRsMutableResourceListCopyState(ClassNode cn) {
        String markerField = "oalgo$s50OptCopyState";
        if (hasField(cn, markerField)) return null;

        MethodNode mn = findMethod(cn, "copyState", "()Ljava/util/Collection;");
        if (mn == null) return null;

        String entryCls = "com/refinedmods/refinedstorage/api/resource/list/MutableResourceListImpl$Entry";
        String resAmt = "com/refinedmods/refinedstorage/api/resource/ResourceAmount";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // int sz = this.entries.size();
        // if (sz == 0) return List.of();
        // ArrayList<ResourceAmount> out = new ArrayList<>(sz);
        // Iterator<Entry> it = this.entries.values().iterator();
        // while (it.hasNext()) out.add(it.next().toResourceAmount());
        // return Collections.unmodifiableList(out);
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] loopLocals = new Object[] { cn.name, INTEGER, "java/util/ArrayList", "java/util/Iterator" };
        InsnList il = mn.instructions;

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "entries", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 1));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new JumpInsnNode(IFNE, lNonEmpty));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        il.add(new InsnNode(ARETURN));

        il.add(lNonEmpty);
        il.add(new FrameNode(F_FULL, 2, new Object[] { cn.name, INTEGER }, 0, new Object[] {}));
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "entries", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDone));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, entryCls));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, entryCls, "toResourceAmount", "()L" + resAmt + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "unmodifiableList", "(Ljava/util/List;)Ljava/util/List;", false));
        il.add(new InsnNode(ARETURN));

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerField, "Z", null, 1));
        return "zero-stream pre-sized copyState()";
    }

    // ==================== SFM TRANSFORMATIONS ====================

    // 13. ProgramBuilder.cache -> Collections.synchronizedMap(new WeakHashMap<>()) + synchronized isMutationAllowed
    private static String patchSfmProgramBuilderCache(ClassNode cn) {
        FieldNode cacheField = null;
        for (FieldNode f : cn.fields) {
            if ("cache".equals(f.name) && "Ljava/util/WeakHashMap;".equals(f.desc)) {
                cacheField = f;
                break;
            }
        }
        if (cacheField == null) return null;

        cacheField.desc = "Ljava/util/Map;";
        if (cacheField.signature != null) {
            cacheField.signature = cacheField.signature.replace("Ljava/util/WeakHashMap<", "Ljava/util/Map<");
        }

        // Update <clinit>: wrap new WeakHashMap<>() with Collections.synchronizedMap before PUTSTATIC cache
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit != null) {
            for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi && fi.getOpcode() == PUTSTATIC
                        && cn.name.equals(fi.owner) && "cache".equals(fi.name)) {
                    fi.desc = "Ljava/util/Map;";
                    clinit.instructions.insertBefore(fi, new MethodInsnNode(
                            INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                            "(Ljava/util/Map;)Ljava/util/Map;", false));
                }
            }
        }

        // Update all GETSTATIC cache & INVOKEVIRTUAL WeakHashMap.(get|put|clear|values) -> INVOKEINTERFACE Map.*
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "cache".equals(fi.name)) {
                    fi.desc = "Ljava/util/Map;";
                } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && "java/util/WeakHashMap".equals(mi.owner)) {
                    mi.setOpcode(INVOKEINTERFACE);
                    mi.owner = "java/util/Map";
                    mi.itf = true;
                }
            }
        }

        // Replace isMutationAllowed(Program) with synchronized(cache) loop (zero-CME + zero-stream)
        MethodNode mut = findMethod(cn, "isMutationAllowed", "(Lca/teamdman/sfml/ast/Program;)Z");
        if (mut != null) {
            mut.instructions.clear();
            mut.tryCatchBlocks.clear();
            mut.localVariables = null;

            String progCls = "ca/teamdman/sfml/ast/Program";
            String cachedCls = "ca/teamdman/sfml/program_builder/ProgramBuilder$CachedProgramBuildResult";
            String resCls = "ca/teamdman/sfml/program_builder/ProgramBuildResult";
            LabelNode lTry = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            LabelNode lDoneTrue = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            mut.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, null));

            Object[] loopLocals = new Object[] { progCls, "java/util/Map", "java/util/Iterator" };
            InsnList il = mut.instructions;
            il.add(new FieldInsnNode(GETSTATIC, cn.name, "cache", "Ljava/util/Map;"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new InsnNode(MONITORENTER));
            il.add(lTry);
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lDoneTrue));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, cachedCls));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cachedCls, "result", "()L" + resCls + ";", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, resCls, "program", "()L" + progCls + ";", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IF_ACMPNE, lLoop));
            il.add(new JumpInsnNode(GOTO, lRetFalse));

            il.add(lTryEnd);
            il.add(lRetFalse);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));

            il.add(lDoneTrue);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 2, new Object[] { progCls, "java/util/Map" }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(MONITOREXIT));
            il.add(new InsnNode(ATHROW));
        }

        return "synchronizedMap(WeakHashMap) + synchronized isMutationAllowed";
    }

    // 14. SFMConfigTracker.configPaths -> Collections.synchronizedMap(new HashMap<>())
    private static String patchSfmConfigTracker(ClassNode cn) {
        FieldNode f = null;
        for (FieldNode fn : cn.fields) {
            if ("configPaths".equals(fn.name) && "Ljava/util/HashMap;".equals(fn.desc)) {
                f = fn;
                break;
            }
        }
        if (f == null) return null;

        f.desc = "Ljava/util/Map;";
        if (f.signature != null) {
            f.signature = f.signature.replace("Ljava/util/HashMap<", "Ljava/util/Map<");
        }

        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi && cn.name.equals(fi.owner) && "configPaths".equals(fi.name)) {
                    fi.desc = "Ljava/util/Map;";
                    if (fi.getOpcode() == PUTSTATIC && "<clinit>".equals(mn.name)) {
                        mn.instructions.insertBefore(fi, new MethodInsnNode(
                                INVOKESTATIC, "java/util/Collections", "synchronizedMap",
                                "(Ljava/util/Map;)Ljava/util/Map;", false));
                    }
                } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && "java/util/HashMap".equals(mi.owner) && "get".equals(mi.name)) {
                    mi.setOpcode(INVOKEINTERFACE);
                    mi.owner = "java/util/Map";
                    mi.itf = true;
                }
            }
        }
        return "synchronizedMap(HashMap) on configPaths";
    }

    private static String patchSfmConfigTrackerModListener(ClassNode cn) {
        String tracker = "ca/teamdman/sfm/common/config/SFMConfigTracker";
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi && tracker.equals(fi.owner)
                        && "configPaths".equals(fi.name) && "Ljava/util/HashMap;".equals(fi.desc)) {
                    fi.desc = "Ljava/util/Map;";
                    hits++;
                } else if (insn instanceof MethodInsnNode mi && mi.getOpcode() == INVOKEVIRTUAL
                        && "java/util/HashMap".equals(mi.owner) && "put".equals(mi.name)) {
                    mi.setOpcode(INVOKEINTERFACE);
                    mi.owner = "java/util/Map";
                    mi.itf = true;
                }
            }
        }
        return hits > 0 ? "update configPaths field/Map.put ref" : null;
    }

    private static String patchSfmConfigTrackerGameListener(ClassNode cn) {
        String tracker = "ca/teamdman/sfm/common/config/SFMConfigTracker";
        String markerField = "oalgo$s50SyncConfigPaths";
        if (hasField(cn, markerField)) return null;

        MethodNode mn = findMethod(cn, "onServerStopped", "(Lnet/neoforged/neoforge/event/server/ServerStoppedEvent;)V");
        if (mn == null) return null;

        // Replace onServerStopped with synchronized(SFMConfigTracker.configPaths) {
        //   Iterator<Map.Entry> it = map.entrySet().iterator();
        //   while (it.hasNext()) { if (it.next().getKey() == SFMConfig.SERVER_CONFIG_SPEC) it.remove(); }
        // }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        String evCls = "net/neoforged/neoforge/event/server/ServerStoppedEvent";
        LabelNode lTry = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, null));

        Object[] loopLocals = new Object[] { evCls, "java/util/Map", "java/util/Iterator" };
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(GETSTATIC, tracker, "configPaths", "Ljava/util/Map;"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new InsnNode(MONITORENTER));
        il.add(lTry);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lDone));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new FieldInsnNode(GETSTATIC, "ca/teamdman/sfm/common/config/SFMConfig", "SERVER_CONFIG_SPEC",
                "Lnet/neoforged/neoforge/common/ModConfigSpec;"));
        il.add(new JumpInsnNode(IF_ACMPNE, lLoop));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lTryEnd);
        il.add(lDone);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new InsnNode(RETURN));

        il.add(lCatch);
        il.add(new FrameNode(F_FULL, 2, new Object[] { evCls, "java/util/Map" }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(MONITOREXIT));
        il.add(new InsnNode(ATHROW));

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerField, "Z", null, 1));
        return "synchronized configPaths cleanup on server stop";
    }

    // 15. ResourceIdSet.anyMatchIdentifier + couldMatchMoreThanOne zero-alloc indexed loops
    private static String patchSfmResourceIdSet(ClassNode cn) {
        String markerField = "oalgo$s50OptResourceIdSet";
        if (hasField(cn, markerField)) return null;

        String resIdCls = "ca/teamdman/sfml/ast/ResourceIdentifier";
        String resIdArr = "[L" + resIdCls + ";";
        String idCls = "net/minecraft/resources/Identifier";

        MethodNode mMatch = findMethod(cn, "anyMatchIdentifier", "(L" + idCls + ";)Z");
        MethodNode mMore = findMethod(cn, "couldMatchMoreThanOne", "()Z");
        if (mMatch == null || mMore == null) return null;

        // anyMatchIdentifier(Identifier id):
        // ResourceIdentifier[] arr = this.resourceIds;
        // for (int i = 0, n = arr.length; i < n; i++) { if (arr[i].matchesIdentifier(id)) return true; }
        // return false;
        mMatch.instructions.clear();
        mMatch.tryCatchBlocks.clear();
        mMatch.localVariables = null;
        {
            Object[] loopLocals = new Object[] { cn.name, idCls, resIdArr, INTEGER, INTEGER };
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lFalse = new LabelNode();
            InsnList il = mMatch.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "resourceIds", resIdArr));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(AALOAD));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, resIdCls, "matchesIdentifier", "(L" + idCls + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        // couldMatchMoreThanOne():
        // ResourceIdentifier[] arr = this.resourceIds;
        // int n = arr.length;
        // if (n > 1) return true;
        // for (int i = 0; i < n; i++) { if (arr[i].usesRegex()) return true; }
        // return false;
        mMore.instructions.clear();
        mMore.tryCatchBlocks.clear();
        mMore.localVariables = null;
        {
            Object[] loopLocals = new Object[] { cn.name, resIdArr, INTEGER, INTEGER };
            LabelNode lInit = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lFalse = new LabelNode();
            InsnList il = mMore.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, cn.name, "resourceIds", resIdArr));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ARRAYLENGTH));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPLE, lInit));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lInit);
            il.add(new FrameNode(F_FULL, 3, new Object[] { cn.name, resIdArr, INTEGER }, 0, new Object[] {}));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new InsnNode(AALOAD));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, resIdCls, "usesRegex", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IRETURN));
            il.add(lNext);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new org.objectweb.asm.tree.IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));
            il.add(lFalse);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, markerField, "Z", null, 1));
        return "zero-alloc loops in anyMatchIdentifier + couldMatchMoreThanOne";
    }

    // 16. ResourceIdentifier.assertValid() cached Pattern.compile validation (A4-J3b)
    private static String patchSfmResourceIdentifierAssertValid(ClassNode cn) {
        String cacheField = "oalgo$s50ValidRegexes";
        String helperName = "oalgo$s50ValidateRegex";
        String helperDesc = "(Ljava/lang/String;)Ljava/util/regex/Pattern;";
        if (hasField(cn, cacheField) || hasMethod(cn, helperName, helperDesc)) return null;

        MethodNode m = findMethod(cn, "assertValid", "()V");
        if (m == null) return null;

        int hits = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && "java/util/regex/Pattern".equals(mi.owner)
                    && "compile".equals(mi.name)
                    && helperDesc.equals(mi.desc)) {
                mi.owner = cn.name;
                mi.name = helperName;
                hits++;
            }
        }
        if (hits == 0) return null;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC, cacheField, "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // private static synthetic Pattern oalgo$s50ValidateRegex(String regex) {
        //   ConcurrentHashMap map = oalgo$s50ValidRegexes;
        //   if (map == null) { map = new ConcurrentHashMap(); oalgo$s50ValidRegexes = map; }
        //   Pattern p = (Pattern) map.get(regex);
        //   if (p != null) return p;
        //   p = Pattern.compile(regex);
        //   if (map.size() >= 4096) map.clear();
        //   map.putIfAbsent(regex, p);
        //   return p;
        // }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        String chm = "java/util/concurrent/ConcurrentHashMap";
        String pat = "java/util/regex/Pattern";
        LabelNode lHaveMap = new LabelNode();
        LabelNode lCompile = new LabelNode();
        LabelNode lPut = new LabelNode();
        InsnList il = h.instructions;

        il.add(new FieldInsnNode(GETSTATIC, cn.name, cacheField, "L" + chm + ";"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lHaveMap));
        il.add(new TypeInsnNode(NEW, chm));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, chm, "<init>", "()V", false));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, cacheField, "L" + chm + ";"));

        il.add(lHaveMap);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/String", chm }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chm, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, pat));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lCompile));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));

        il.add(lCompile);
        il.add(new FrameNode(F_FULL, 3, new Object[] { "java/lang/String", chm, pat }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, pat, "compile", helperDesc, false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chm, "size", "()I", false));
        il.add(new IntInsnNode(SIPUSH, 4096));
        il.add(new JumpInsnNode(IF_ICMPLT, lPut));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chm, "clear", "()V", false));

        il.add(lPut);
        il.add(new FrameNode(F_FULL, 3, new Object[] { "java/lang/String", chm, pat }, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, chm, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        return "bounded cached Pattern.compile in assertValid (" + hits + " site(s))";
    }

    // 17. ForgetStatement.tick() replace in-loop labels.stream().filter(...).toList() with indexed loop (A4-J3b)
    private static String patchSfmForgetStatementTick(ClassNode cn) {
        String helperName = "oalgo$s50FilterLabels";
        String helperDesc = "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;";
        if (hasMethod(cn, helperName, helperDesc)) return null;

        MethodNode m = findMethod(cn, "tick", "(Lca/teamdman/sfm/common/program/ProgramContext;)V");
        if (m == null) return null;

        // Pattern in ForgetStatement.tick:
        //   INVOKEINTERFACE java/util/List.stream ()Ljava/util/stream/Stream;
        //   ALOAD 0
        //   INVOKEDYNAMIC test(ForgetStatement)Predicate
        //   INVOKEINTERFACE java/util/stream/Stream.filter (Predicate)Stream
        //   INVOKEINTERFACE java/util/stream/Stream.toList ()List
        boolean replaced = false;
        for (AbstractInsnNode n0 = m.instructions.getFirst(); n0 != null; n0 = n0.getNext()) {
            if (!(n0 instanceof MethodInsnNode m1) || !"java/util/List".equals(m1.owner) || !"stream".equals(m1.name)) continue;
            AbstractInsnNode n1 = nextReal(n0);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            if (n1 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                    && n2 != null && n2.getOpcode() == INVOKEDYNAMIC
                    && n3 instanceof MethodInsnNode m2 && "java/util/stream/Stream".equals(m2.owner) && "filter".equals(m2.name)
                    && n4 instanceof MethodInsnNode m3 && "java/util/stream/Stream".equals(m3.owner) && "toList".equals(m3.name)) {
                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(ALOAD, 0));
                repl.add(new FieldInsnNode(GETFIELD, cn.name, "labelToForget", "Ljava/util/Set;"));
                repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, helperName, helperDesc, false));
                m.instructions.insertBefore(n0, repl);
                m.instructions.remove(n0);
                m.instructions.remove(n1);
                m.instructions.remove(n2);
                m.instructions.remove(n3);
                m.instructions.remove(n4);
                replaced = true;
                break;
            }
        }
        if (!replaced) return null;

        // private static synthetic List oalgo$s50FilterLabels(List labels, Set toForget) {
        //   int n = labels.size();
        //   ArrayList out = new ArrayList(n);
        //   for (int i = 0; i < n; i++) {
        //     Object lbl = labels.get(i);
        //     if (!toForget.contains(lbl)) out.add(lbl);
        //   }
        //   return Collections.unmodifiableList(out);
        // }
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, helperName, helperDesc, null, null);
        Object[] loopLocals = new Object[] { "java/util/List", "java/util/Set", INTEGER, "java/util/ArrayList", INTEGER };
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList il = h.instructions;

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 2));
        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 4));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFNE, lNext));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new org.objectweb.asm.tree.IincInsnNode(4, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[] {}));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "unmodifiableList", "(Ljava/util/List;)Ljava/util/List;", false));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(h);

        return "zero-stream label filter loop in ForgetStatement.tick";
    }
}
"""


def resolve_targets(raw_args: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for arg in raw_args:
        p = Path(arg)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    jars.append(cand)
        elif p.is_file():
            if p.name in TARGET_SET and p.resolve() not in seen:
                seen.add(p.resolve())
                jars.append(p)
        else:
            raise FileNotFoundError(f"Target not found: {arg}")
    if not jars:
        raise FileNotFoundError(f"No Slice JAR-3 target JARs found in: {raw_args}")
    return jars


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s50jar3.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if fn in seen:
                        raise ValueError(f"Duplicate ZIP entry in {jar_path.name}: {fn}")
                    seen.add(fn)
                    if is_signature_entry(fn):
                        continue
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    fn_low = fn.lower()
                    if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                        info_copy = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                        info_copy.compress_type = zipfile.ZIP_STORED
                        info_copy.external_attr = info.external_attr
                        info_copy.create_system = info.create_system
                        info_copy.comment = info.comment
                        write_zip_entry(zout, info_copy, data)
                    else:
                        write_zip_entry(zout, info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm-50 Slice JAR-3 (AE2/RS/SFM) MC 26.4 / Java 25 patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff all patches are present.")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent).")
    parser.add_argument("targets", nargs="+", help="Mods directory or one/more target JAR paths.")
    args = parser.parse_args()

    jars = resolve_targets(args.targets)
    asm_jars = find_asm_jars()
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar3_") as td:
        tdir = Path(td)
        src = tdir / "PatchS50Jar3.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(src)], check=True)

        action = "apply" if args.apply else "check"
        any_missing = False
        for jar in jars:
            out_sub = tdir / ("out_" + jar.stem.replace(" ", "_"))
            out_sub.mkdir(parents=True, exist_ok=True)
            proc = subprocess.run(
                [java, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "PatchS50Jar3", action, str(jar), str(out_sub)],
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode == 1 and not args.apply:
                any_missing = True
                continue
            if proc.returncode != 0:
                return proc.returncode

            manifest = out_sub / "manifest.tsv"
            if args.apply and manifest.is_file():
                replacements: dict[str, bytes] = {}
                for line in manifest.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    bin_name, entry_name = line.split("\t", 1)
                    replacements[entry_name] = (out_sub / bin_name).read_bytes()
                if replacements:
                    rewrite_jar(jar, replacements)
                    verify_zip_integrity(jar)

        return 1 if any_missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
