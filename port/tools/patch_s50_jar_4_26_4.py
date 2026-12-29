#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bugfix & Java 25 optimizer for
OalgoCraft 26.4 Slice 4 (Storage, Logistics, Unification & KubeJS — 6 JARs).

Invariants enforced:
  - Strict `--check <jar-or-dir>...` (read-only, exit 0 iff already patched, 1 if pending)
    and `--apply <jar-or-dir>...` (idempotent atomic rewrite).
  - ASM `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`).
  - Explicit `F_FULL` `FrameNode`s on every branch/loop/exception target in new or
    rewritten methods.
  - `CheckClassAdapter` + binary duplicate `(name, desc)` member guard on every modified class.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`.

Fixes & optimizations by JAR:

1. `KubeJS-Suite-26.4.jar`:
   - `RegistryComponent.<init>(RegistryType, ResourceKey)`: replaces the broken MC 26.4
     stub (`"RegistryFixedCodec unavailable in MC 26.4"`) with MC 26.4's relocated
     `net.minecraft.core.registries.codec.RegistryFixedCodec.create(registry)`, eliminating
     71 recipe parse WARNs/boot (`malum:soul_binding` & `malum:spirit_repair`) and restoring
     `kubejs:registry_element` codec support.
   - `ModResourceBindings.readBindings(String, IModFile)`: replaces OS-path
     `IModFile.getFilePath().resolve("kubejs.bindings.txt")` with NeoForge 26.4
     `IModFile.getContents().readFile("kubejs.bindings.txt")`, restoring `kubejs.bindings.txt`
     loading (e.g. `AlmostUnified` binding from `AlmostReliable-Suite-26.4.jar`).
   - `CachedClassInfo.{getDeclaredMethods, getDeclaredFields}`: routes reflection error
     logging through `oalgo$logReflectionError` to suppress dedicated-server `LinkageError`
     (`NoClassDefFoundError` on client-only method/field signatures) `System.err` spam while
     retaining the `getMethods()`/`getFields()` fallback and non-linkage error logging.
   - `ResourceHandlerInventoryWrapper.{kjs$insertItem, kjs$extractItem}`: converts nested
     `Transaction.openRoot()` to `Transaction.open(Transaction.getCurrentOpenedTransaction())`.
   - Thread safety: wraps static unsynced maps (`EntitySelectorWrapper.ENTITY_SELECTOR_CACHE`,
     `RegistryType.TYPE_MAP`, `RecipeSchemaStorage.BAKED_COMPONENT_TYPE_LOOKUP`,
     `LootType.MAPPINGS`) with `Collections.synchronizedMap`.
   - Mixin compat: updates `betteradvancedtooltips.mixins.json` `JAVA_21` -> `JAVA_25`.

2. `Storage-Addons-Suite-26.4.jar`:
   - CRITICAL `IllegalAccessError` crash fix: widens `OpenCrateBlockEntity$State` class,
     its `InnerClasses` entries (in both `OpenCrateBlockEntity` & `OpenCrateBlockEntity$State`),
     and its `spawn`/`entity`/`remove` fields to `public` so cross-package
     `OalgoSaV25Helper.queuedRemovals` no longer throws `IllegalAccessError`.
   - Security / OOM DoS & IOBE fix: hardens `me/desht/modularrouters/util/CodecUtil$1.decode`
     with `0 <= size <= 65536`, `0 <= count <= 65536`, `ArrayList(Math.min(count, 256))`,
     and `0 <= slot < size` bounds validation.
   - Uncached `getShape()` -> O(1) `VoxelShape[6]` cache on Tom's Storage
     `AbstractInventoryHopperBlock.getShape` and `LevelEmitterBlock.getShape`.
   - Reflection caching: caches `Avatar.DATA_PLAYER_MODE_CUSTOMISATION` `EntityDataAccessor`
     in `de/maxhenkel/pipez/corelib/player/PlayerUtils.getModel`.
   - Render `betweenClosedStream` elimination: rewrites `ClientUtil.drawPaintedHighlights` to
     a direct `MutableBlockPos` triple loop and skips `submitCustomGeometry` when empty.
   - Server transfer/filter zero-stream optimizations:
     * Pipez `UpgradeTileEntity.getSortedConnections`: eliminates `Stream.sorted().collect()`
       on every pipe tick with `size <= 1` fast-path and cached static comparators.
     * ModularRouters `TagMatcher.matchItem` & `RegexMatcher.matchItem`: direct loops.
     * StorageDrawers `BlockEntityController$ItemRepository.{insertItem, extractItem}`:
       calls `OalgoSaV25Helper.rebalanceList(List)` directly instead of `list.stream()`.
   - Thread safety: wraps `BlockDrawers.lastLeftClick`, `PlayerConfig.serverPlayerConfigSettings`,
     and `ModNameCache.ID_2_NAME` with `Collections.synchronizedMap`.

3. `Sophisticated-Suite-26.4.jar`:
   - Thread-unsafe static `DecimalFormat` fix + GUI render optimization: rewrites
     `CountAbbreviator.abbreviate(int, int)` to pure thread-safe integer formatting
     (100% output parity, zero `Formatter`/`DecimalFormat`/`Math.log10`/`Math.pow` allocs).
   - Client render zero-stream optimizations:
     * `StorageScreenBase.isStorageSlotRenderReplaced(int)`: indexed loop (called per slot/frame).
     * `StorageRenderer.extractRenderState`: replaces `stream().flatMap(s -> Stream.of(rs)).toList()`
       with zero-stream `oalgo$extractUpgradeItems` (`Collections.emptyList()` fast-path).
     * `BackpackBlockEntityRenderer.extractRenderState`: replaces `entrySet().stream().filter().collect(toMap)`
       with zero-stream `oalgo$extractTankStates` (`Collections.emptyMap()` fast-path).
     * `TankRenderer.extractRenderState`: replaces per-layer `stream().map().collect(toSet)` +
       `stream().filter().toList()` with zero-stream helpers `oalgo$collectSprites`/`oalgo$filterTierQuads`.
   - Chunk-meshing `Direction.values()` caching in `BarrelBlockStateModelBase.addDynamicQuads`
     and `SimpleMaterialModel$SimpleMaterialBlockStateModel.{addMaterialQuads, addOverlayQuads}`.
   - Thread safety: wraps 13 unsynced static maps/sets (`ClientLinkedStorageContents.*`,
     `ChestBlockStateModel.WOOD_BREAK_TEXTURES`, `SleepingBagService.*`,
     `LinkedStorageJukeboxPlaybackAnchors.ANCHORS`, `StorageLinkedStorageJukeboxPlaybackAnchors.ANCHORS`,
     `RecentCraftedResultStorage.clientRecentResults`, `MobCatcherCaptureEffectRenderer.ENTITY_RENDER_FAILURES`).
   - Mixin compat: updates `sophisticatedbackpacks.mixins.json`, `sophisticatedcore.mixins.json`,
     and `sophisticatedcore.create.mixins.json` `JAVA_17` -> `JAVA_25`.

4. `StorageNetwork-Suite-26.4.jar`:
   - Server transfer zero-alloc filter matching: rewrites `FilterItemStackHandler`
     `isStackFiltered`, `exactStackAlreadyInList`, and `getFirstMatcher` to iterate slots
     directly without allocating `getStacks()`/`getStackMatchers()`/`ItemStackMatcherDefault`
     lists or streams (~21 heap allocations eliminated per item filter check).
   - Server network zero-stream sorting: rewrites `NetworkModuleDefault.getSortedConnectableStorage`
     to `ArrayList` + cached static `Comparator` sort (with `size <= 1` fast-path).
   - Thread safety: wraps `UpgradeType.REGISTRY` with `Collections.synchronizedMap`.

5. `JustHammers-Suite-26.4.jar`:
   - Server AOE mining zero-stream drop handling: replaces both per-block `List.stream()`
     pipelines inside `HammerItem.findAndBreakNearBlocks` with `oalgo$toItemEntities` and
     `oalgo$popItemEntities` (eliminates up to 98 Streams + 147 lambdas per 7x7 swing).
   - Thread safety: wraps `NaniteLibraryClientNeoForge.reloadListeners` with
     `Collections.synchronizedMap`.
   - Mixin compat: updates `justhammers.mixins.json`, `nanitelibrary.mixins.json`,
     and `nanitelibrary.neo.mixins.json` to `JAVA_25` (preserving `ZIP_STORED` JiJ).

6. `AlmostReliable-Suite-26.4.jar`:
   - Boot WARN fix: demotes unconditional `LOGGER.warn("Reload detected. Reconstructing runtime.")`
     in `AlmostUnifiedRuntimeImpl.create` to `LOGGER.info(...)`.
   - Lang fix: adds missing `"item.summoningrituals.pattern_generator": "Pattern Generator"` to
     `assets/summoningrituals/lang/en_us.json`.
   - Lazy world-strip iterator: replaces eager `BlockPos.betweenClosedStream(...).map(...).collect(toList()).iterator()`
     in `WorldStripper.stripWorld` with lazy `WorldStripper$OalgoLazyIterator` over
     `BlockPos.betweenClosed(...)` (with no-op `remove()` matching `Worker.doWork()`).
   - Server altar zero-stream matching: rewrites `AltarBlockEntity.lambda$getMatchingRecipes$1`
     from `conditions.stream().allMatch(...)` to an indexed loop.
   - Thread safety: wraps `RecipeLink.PARSED_TYPE_CACHE`, `BlockPatternRenderer.BLOCK_ENTITY_CACHE`,
     `EntityIngredientRenderer.MEASURING_RESULT_CACHE`, `AltarRenderer.CUSTOM_RENDERERS`, and
     `ConditionRegistry.CONDITION_REGISTRY` with `Collections.synchronizedMap`; synchronizes
     `DebugHandler.DATE_FORMAT.format(...)` via `oalgo$formatDate`.
   - Mixin compat: updates `almostunified.mixins.json` `JAVA_21` -> `JAVA_25`.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from j25_opt_core import find_asm_classpath, find_java_tools

SLICE_JARS = (
    "AlmostReliable-Suite-26.4.jar",
    "JustHammers-Suite-26.4.jar",
    "KubeJS-Suite-26.4.jar",
    "Sophisticated-Suite-26.4.jar",
    "Storage-Addons-Suite-26.4.jar",
    "StorageNetwork-Suite-26.4.jar",
)

SIG_SUFFIXES = (".sf", ".rsa", ".dsa", ".ec")

MIXIN_JSON_UPDATES: dict[str, tuple[str, ...]] = {
    "KubeJS-Suite-26.4.jar": ("betteradvancedtooltips.mixins.json",),
    "Sophisticated-Suite-26.4.jar": (
        "sophisticatedbackpacks.mixins.json",
        "sophisticatedcore.mixins.json",
        "sophisticatedcore.create.mixins.json",
    ),
    "JustHammers-Suite-26.4.jar": (
        "justhammers.mixins.json",
        "nanitelibrary.mixins.json",
        "nanitelibrary.neo.mixins.json",
    ),
    "AlmostReliable-Suite-26.4.jar": ("almostunified.mixins.json",),
}

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class Slice4Patcher {
    static final String MARKER = "oalgo$s50Jar4V1";

    static final Map<String, Map<String, Set<String>>> SYNC_MAP_FIELDS = new HashMap<>();
    static final Map<String, Map<String, Set<String>>> SYNC_SET_FIELDS = new HashMap<>();

    static void addSyncMap(String jar, String cls, String... fields) {
        SYNC_MAP_FIELDS.computeIfAbsent(jar, k -> new HashMap<>())
            .computeIfAbsent(cls, k -> new HashSet<>())
            .addAll(Arrays.asList(fields));
    }

    static void addSyncSet(String jar, String cls, String... fields) {
        SYNC_SET_FIELDS.computeIfAbsent(jar, k -> new HashMap<>())
            .computeIfAbsent(cls, k -> new HashSet<>())
            .addAll(Arrays.asList(fields));
    }

    static {
        // KubeJS-Suite
        addSyncMap("KubeJS-Suite-26.4.jar", "dev/latvian/mods/kubejs/plugin/builtin/wrapper/EntitySelectorWrapper", "ENTITY_SELECTOR_CACHE");
        addSyncMap("KubeJS-Suite-26.4.jar", "dev/latvian/mods/kubejs/registry/RegistryType", "TYPE_MAP");
        addSyncMap("KubeJS-Suite-26.4.jar", "dev/latvian/mods/kubejs/recipe/schema/RecipeSchemaStorage", "BAKED_COMPONENT_TYPE_LOOKUP");
        addSyncMap("KubeJS-Suite-26.4.jar", "com/almostreliable/lootjs/core/LootType", "MAPPINGS");

        // Storage-Addons-Suite
        addSyncMap("Storage-Addons-Suite-26.4.jar", "com/jaquadro/minecraft/storagedrawers/block/BlockDrawers", "lastLeftClick");
        addSyncMap("Storage-Addons-Suite-26.4.jar", "com/jaquadro/minecraft/storagedrawers/config/PlayerConfig", "serverPlayerConfigSettings");
        addSyncMap("Storage-Addons-Suite-26.4.jar", "me/desht/modularrouters/util/ModNameCache", "ID_2_NAME");

        // Sophisticated-Suite
        addSyncMap("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedcore/linkedstorage/ClientLinkedStorageContents",
            "SNAPSHOTS", "HOST_DESCRIPTORS", "CONTENTS", "LAST_REQUEST_TIMES");
        addSyncSet("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedcore/linkedstorage/ClientLinkedStorageContents",
            "UPDATED_GROUPS", "UPDATED_SETTINGS");
        addSyncMap("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedstorage/client/render/ChestBlockStateModel", "WOOD_BREAK_TEXTURES");
        addSyncMap("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/sleeping/SleepingBagService", "PENDING_DEPLOYMENTS");
        addSyncSet("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedbackpacks/upgrades/sleeping/SleepingBagService", "REMOVING", "CHECKING_BREAKS");
        addSyncMap("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedbackpacks/backpack/wrapper/LinkedStorageJukeboxPlaybackAnchors", "ANCHORS");
        addSyncMap("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedstorage/block/StorageLinkedStorageJukeboxPlaybackAnchors", "ANCHORS");
        addSyncMap("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedcore/upgrades/blockconverter/RecentCraftedResultStorage", "clientRecentResults");
        addSyncSet("Sophisticated-Suite-26.4.jar", "net/p3pp3rf1y/sophisticatedbackpacks/client/render/MobCatcherCaptureEffectRenderer", "ENTITY_RENDER_FAILURES");

        // StorageNetwork-Suite
        addSyncMap("StorageNetwork-Suite-26.4.jar", "com/lothrazar/storagenetwork/api/UpgradeType", "REGISTRY");

        // JustHammers-Suite
        addSyncMap("JustHammers-Suite-26.4.jar", "dev/nanite/library/neo/client/NaniteLibraryClientNeoForge", "reloadListeners");

        // AlmostReliable-Suite
        addSyncMap("AlmostReliable-Suite-26.4.jar", "com/almostreliable/unified/unification/recipe/RecipeLink", "PARSED_TYPE_CACHE");
        addSyncMap("AlmostReliable-Suite-26.4.jar", "com/almostreliable/summoningrituals/client/render/BlockPatternRenderer", "BLOCK_ENTITY_CACHE");
        addSyncMap("AlmostReliable-Suite-26.4.jar", "com/almostreliable/summoningrituals/compat/viewer/common/EntityIngredientRenderer", "MEASURING_RESULT_CACHE");
        addSyncMap("AlmostReliable-Suite-26.4.jar", "com/almostreliable/summoningrituals/client/render/AltarRenderer", "CUSTOM_RENDERERS");
        addSyncMap("AlmostReliable-Suite-26.4.jar", "com/almostreliable/summoningrituals/recipe/condition/ConditionRegistry", "CONDITION_REGISTRY");
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static void addMarkerField(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, 1
            ));
        }
    }

    static boolean hasMarker(ClassNode cn) {
        return hasField(cn, MARKER, "Z");
    }

    static void verifyNoDuplicateMembers(byte[] bytes, String clsName) {
        ClassNode v = new ClassNode();
        new ClassReader(bytes).accept(v, ClassReader.SKIP_CODE);
        Set<String> fs = new HashSet<>();
        for (FieldNode f : v.fields) {
            String k = f.name + ":" + f.desc;
            if (!fs.add(k)) throw new IllegalStateException("Duplicate field " + k + " in " + clsName);
        }
        Set<String> ms = new HashSet<>();
        for (MethodNode m : v.methods) {
            String k = m.name + m.desc;
            if (!ms.add(k)) throw new IllegalStateException("Duplicate method " + k + " in " + clsName);
        }
    }

    static byte[] writeAndCheck(ClassNode cn) {
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        CheckClassAdapter cca = new CheckClassAdapter(cw, true);
        cn.accept(cca);
        byte[] out = cw.toByteArray();
        verifyNoDuplicateMembers(out, cn.name);
        return out;
    }

    static boolean wrapStaticCollections(ClassNode cn, String jarName) {
        Set<String> mapFields = SYNC_MAP_FIELDS.getOrDefault(jarName, Collections.emptyMap()).get(cn.name);
        Set<String> setFields = SYNC_SET_FIELDS.getOrDefault(jarName, Collections.emptyMap()).get(cn.name);
        if (mapFields == null && setFields == null) return false;
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null || clinit.instructions == null) return false;
        boolean changed = false;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTSTATIC && fin.owner.equals(cn.name)) {
                boolean isMap = mapFields != null && mapFields.contains(fin.name) && fin.desc.equals("Ljava/util/Map;");
                boolean isSet = setFields != null && setFields.contains(fin.name) && fin.desc.equals("Ljava/util/Set;");
                if (!isMap && !isSet) continue;
                AbstractInsnNode prev = fin.getPrevious();
                while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode)) prev = prev.getPrevious();
                String syncMethod = isMap ? "synchronizedMap" : "synchronizedSet";
                String syncDesc = isMap ? "(Ljava/util/Map;)Ljava/util/Map;" : "(Ljava/util/Set;)Ljava/util/Set;";
                if (prev instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collections") && mi.name.equals(syncMethod)) {
                    continue;
                }
                clinit.instructions.insertBefore(fin, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/Collections", syncMethod, syncDesc, false
                ));
                changed = true;
            }
        }
        return changed;
    }

    // =========================================================================
    // 1. KubeJS-Suite-26.4.jar
    // =========================================================================

    static boolean patchKubeJsRegistryComponent(ClassNode cn) {
        MethodNode init = findMethod(cn, "<init>", "(Ldev/latvian/mods/kubejs/registry/RegistryType;Lnet/minecraft/resources/ResourceKey;)V");
        if (init == null) return false;
        // Replace: GETSTATIC Identifier.CODEC, INDY lambda$new$0, INDY lambda$new$2, INVOKEINTERFACE Codec.comapFlatMap
        // with: ALOAD 2, INVOKESTATIC net/minecraft/core/registries/codec/RegistryFixedCodec.create
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                && f.owner.equals("net/minecraft/resources/Identifier") && f.name.equals("CODEC")) {
                start = n;
            } else if (start != null && n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEINTERFACE
                && m.owner.equals("com/mojang/serialization/Codec") && m.name.equals("comapFlatMap")) {
                end = n;
                break;
            }
        }
        if (start == null || end == null) return false;
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        repl.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "net/minecraft/core/registries/codec/RegistryFixedCodec",
            "create",
            "(Lnet/minecraft/resources/ResourceKey;)Lcom/mojang/serialization/Codec;",
            false
        ));
        init.instructions.insertBefore(start, repl);
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            init.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }
        addMarkerField(cn);
        return true;
    }

    static boolean patchKubeJsModResourceBindings(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "readBindings", "(Ljava/lang/String;Lnet/neoforged/neoforgespi/locating/IModFile;)V");
        if (mn == null) return false;
        // Rewrite readBindings cleanly using IModFile.getContents().readFile("kubejs.bindings.txt")
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lEnd = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lNoHash = new LabelNode();

        // byte[] raw = modFile.getContents().readFile("kubejs.bindings.txt");
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/locating/IModFile", "getContents", "()Lnet/neoforged/fml/jarcontents/JarContents;", true));
        ins.add(new LdcInsnNode("kubejs.bindings.txt"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/fml/jarcontents/JarContents", "readFile", "(Ljava/lang/String;)[B", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));

        // String text = new String(raw, StandardCharsets.UTF_8);
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/lang/String"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/charset/StandardCharsets", "UTF_8", "Ljava/nio/charset/Charset;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/String", "<init>", "([BLjava/nio/charset/Charset;)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "lines", "()Ljava/util/stream/Stream;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // ArrayList<BindingProvider> list = new ArrayList<>();
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "java/lang/String", "net/neoforged/neoforgespi/locating/IModFile",
            "[B", "java/util/Iterator", "java/util/ArrayList"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lLoopEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // int hash = line.indexOf('#'); if (hash >= 0) line = line.substring(0, hash);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, '#'));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lNoHash));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        ins.add(lNoHash);
        ins.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cn.name, "java/lang/String", "net/neoforged/neoforgespi/locating/IModFile",
            "[B", "java/util/Iterator", "java/util/ArrayList", "java/lang/String", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "trim", "()Ljava/lang/String;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lNext));

        // BindingProvider p = this.createProvider(modId, line);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "createProvider",
            "(Ljava/lang/String;Ljava/lang/String;)Ldev/latvian/mods/kubejs/util/ModResourceBindings$BindingProvider;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 8));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 8));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "java/lang/String", "net/neoforged/neoforgespi/locating/IModFile",
            "[B", "java/util/Iterator", "java/util/ArrayList"
        }, 0, new Object[]{}));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lLoopEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "java/lang/String", "net/neoforged/neoforgespi/locating/IModFile",
            "[B", "java/util/Iterator", "java/util/ArrayList"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "bindings", "Ljava/util/Map;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            cn.name, "java/lang/String", "net/neoforged/neoforgespi/locating/IModFile", "[B"
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.RETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchRhinoCachedClassInfoFull(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean changed = false;
        for (String target : new String[]{"getDeclaredMethods", "getDeclaredFields"}) {
            MethodNode mn = findMethod(cn, target, "()Ljava/util/List;");
            if (mn == null || mn.instructions == null) continue;
            List<MethodInsnNode> prints = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/io/PrintStream") && mi.name.equals("println")
                    && mi.desc.equals("(Ljava/lang/String;)V")) {
                    prints.add(mi);
                }
            }
            if (prints.size() == 2) {
                for (int i = 0; i < 2; i++) {
                    MethodInsnNode mi = prints.get(i);
                    int exSlot = (i == 0) ? 2 : 3;
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, exSlot));
                    repl.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, cn.name, "oalgo$logReflectionError",
                        "(Ljava/io/PrintStream;Ljava/lang/String;Ljava/lang/Throwable;)V", false
                    ));
                    mn.instructions.insertBefore(mi, repl);
                    mn.instructions.remove(mi);
                    changed = true;
                }
            }
        }
        if (changed) {
            if (!hasMethod(cn, "oalgo$logReflectionError", "(Ljava/io/PrintStream;Ljava/lang/String;Ljava/lang/Throwable;)V")) {
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$logReflectionError",
                    "(Ljava/io/PrintStream;Ljava/lang/String;Ljava/lang/Throwable;)V",
                    null, null
                );
                LabelNode lPrint = new LabelNode();
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                h.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/LinkageError"));
                h.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lPrint));
                h.instructions.add(new InsnNode(Opcodes.RETURN));
                h.instructions.add(lPrint);
                h.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                    "java/io/PrintStream", "java/lang/String", "java/lang/Throwable"
                }, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/PrintStream", "println", "(Ljava/lang/String;)V", false));
                h.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(h);
            }
            addMarkerField(cn);
        }
        return changed;
    }

    static boolean patchOpenRootToNested(ClassNode cn) {
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null) continue;
            List<MethodInsnNode> hits = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals("net/neoforged/neoforge/transfer/transaction/Transaction")) {
                    if (mi.name.equals("openRoot")
                        && mi.desc.equals("()Lnet/neoforged/neoforge/transfer/transaction/Transaction;")) {
                        hits.add(mi);
                    } else if (mi.name.equals("getCurrentOpenedTransaction")
                        && mi.desc.equals("()Lnet/neoforged/neoforge/transfer/transaction/Transaction;")) {
                        mi.desc = "()Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;";
                        changed = true;
                    }
                }
            }
            for (MethodInsnNode mi : hits) {
                InsnList repl = new InsnList();
                repl.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    "net/neoforged/neoforge/transfer/transaction/Transaction",
                    "getCurrentOpenedTransaction",
                    "()Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;",
                    false
                ));
                repl.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    "net/neoforged/neoforge/transfer/transaction/Transaction",
                    "open",
                    "(Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)Lnet/neoforged/neoforge/transfer/transaction/Transaction;",
                    false
                ));
                mn.instructions.insertBefore(mi, repl);
                mn.instructions.remove(mi);
                changed = true;
            }
        }
        return changed;
    }

    // =========================================================================
    // 2. Storage-Addons-Suite-26.4.jar
    // =========================================================================

    static boolean patchOpenCrateStateVisibility(ClassNode cn) {
        boolean changed = false;
        if (cn.name.equals("com/tom/storagemod/block/entity/OpenCrateBlockEntity$State")) {
            if ((cn.access & Opcodes.ACC_PUBLIC) == 0) {
                cn.access = (cn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                changed = true;
            }
            for (FieldNode f : cn.fields) {
                if ((f.access & Opcodes.ACC_PUBLIC) == 0) {
                    f.access = (f.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                    changed = true;
                }
            }
        }
        if (cn.innerClasses != null) {
            for (InnerClassNode ic : cn.innerClasses) {
                if ("com/tom/storagemod/block/entity/OpenCrateBlockEntity$State".equals(ic.name)) {
                    if ((ic.access & Opcodes.ACC_PUBLIC) == 0) {
                        ic.access = (ic.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                        changed = true;
                    }
                }
            }
        }
        return changed;
    }

    static boolean patchModularRoutersCodecUtil1(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "decode", "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;");
        if (mn == null) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lSizeOk = new LabelNode();
        LabelNode lCountOk = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lSlotOk = new LabelNode();
        LabelNode lBad = new LabelNode();

        // int size = buf.readVarInt();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarInt", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // if (size < 0 || size > 65536) throw new IllegalArgumentException(...)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new LdcInsnNode(65536));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBad));

        ins.add(lSizeOk);
        // int count = buf.readVarInt();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarInt", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));
        // if (count < 0 || count > 65536) throw new IllegalArgumentException(...)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new LdcInsnNode(65536));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lBad));

        ins.add(lCountOk);
        // List<SlottedItem> list = new ArrayList<>(Math.min(count, 256));
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // for (int i = 0; i < count; i++)
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "net/minecraft/network/RegistryFriendlyByteBuf",
            Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoopEnd));

        // int slot = buf.readVarInt();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/RegistryFriendlyByteBuf", "readVarInt", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBad));

        ins.add(lSlotOk);
        // ItemStack stack = ItemStack.STREAM_CODEC.decode(buf);
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "STREAM_CODEC", "Lnet/minecraft/network/codec/StreamCodec;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/codec/StreamCodec", "decode", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // list.add(new SlottedItem(slot, stack));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new TypeInsnNode(Opcodes.NEW, "me/desht/modularrouters/util/CodecUtil$SlottedItem"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "me/desht/modularrouters/util/CodecUtil$SlottedItem", "<init>", "(ILnet/minecraft/world/item/ItemStack;)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(new IincInsnNode(5, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lLoopEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "net/minecraft/network/RegistryFriendlyByteBuf",
            Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "me/desht/modularrouters/util/CodecUtil", "createHandler",
            "(ILjava/util/List;)Lnet/neoforged/neoforge/transfer/item/ItemStacksResourceHandler;", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lBad);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            cn.name, "net/minecraft/network/RegistryFriendlyByteBuf"
        }, 0, new Object[]{}));
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/lang/IllegalArgumentException"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new LdcInsnNode("Invalid ItemStacksResourceHandler decode bounds"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/IllegalArgumentException", "<init>", "(Ljava/lang/String;)V", false));
        ins.add(new InsnNode(Opcodes.ATHROW));

        addMarkerField(cn);
        return true;
    }

    static boolean patchTomsFacingShapeCache(ClassNode cn) {
        if (hasMarker(cn)) return false;
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode orig = findMethod(cn, "getShape", desc);
        if (orig == null) return false;

        // Rename original getShape -> private oalgo$computeShape
        orig.name = "oalgo$computeShape";
        orig.access = (orig.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        // Add private static volatile VoxelShape[] oalgo$SHAPES
        if (!hasField(cn, "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null
            ));
        }

        // Create new public getShape with O(1) VoxelShape[6] cache
        MethodNode wrapper = new MethodNode(Opcodes.ACC_PUBLIC, "getShape", desc, null, null);
        InsnList ins = wrapper.instructions;
        LabelNode lHasArr = new LabelNode();
        LabelNode lMiss = new LabelNode();

        // int idx = ((Direction) state.getValue(FACING)).ordinal();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FACING", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue",
            "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/Direction"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "ordinal", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));

        // VoxelShape[] arr = oalgo$SHAPES; if (arr == null) { arr = new VoxelShape[6]; oalgo$SHAPES = arr; }
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasArr));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        ins.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/phys/shapes/VoxelShape"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));

        ins.add(lHasArr);
        ins.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            cn.name, "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/BlockGetter",
            "net/minecraft/core/BlockPos", "net/minecraft/world/phys/shapes/CollisionContext",
            Opcodes.INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lMiss);
        ins.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            cn.name, "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/BlockGetter",
            "net/minecraft/core/BlockPos", "net/minecraft/world/phys/shapes/CollisionContext",
            Opcodes.INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$computeShape", desc, false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new InsnNode(Opcodes.AASTORE));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(wrapper);
        addMarkerField(cn);
        return true;
    }

    static boolean patchPipezPlayerUtils(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getModel", "(Lnet/minecraft/world/entity/player/Player;)B");
        if (mn == null) return false;

        if (!hasField(cn, "oalgo$modelAccessor", "Lnet/minecraft/network/syncher/EntityDataAccessor;")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$modelAccessor", "Lnet/minecraft/network/syncher/EntityDataAccessor;", null, null
            ));
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lHasAccessor = new LabelNode();
        LabelNode lReturnZero = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));

        ins.add(lTryStart);
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$modelAccessor", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasAccessor));

        // Field f = Avatar.class.getDeclaredField("DATA_PLAYER_MODE_CUSTOMISATION"); f.setAccessible(true);
        ins.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/Avatar")));
        ins.add(new LdcInsnNode("DATA_PLAYER_MODE_CUSTOMISATION"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/syncher/EntityDataAccessor"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$modelAccessor", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));

        ins.add(lHasAccessor);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "net/minecraft/world/entity/player/Player", "net/minecraft/network/syncher/EntityDataAccessor"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lReturnZero));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getEntityData", "()Lnet/minecraft/network/syncher/SynchedEntityData;", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData", "get", "(Lnet/minecraft/network/syncher/EntityDataAccessor;)Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Byte"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Byte", "byteValue", "()B", false));
        ins.add(lTryEnd);
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 1, new Object[]{"java/lang/Exception"}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "de/maxhenkel/pipez/corelib/Logger", "INSTANCE", "Lorg/slf4j/Logger;"));
        ins.add(new LdcInsnNode("Error getting player model"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));

        ins.add(lReturnZero);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchTomsClientUtilHighlights(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "drawPaintedHighlights", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;)V");
        if (mn == null) return false;

        // Find the existing InvokeDynamic #6 (CustomGeometryRenderer) so we reuse its exact BootstrapMethod handle!
        InvokeDynamicInsnNode geomIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.desc.contains("CustomGeometryRenderer")) {
                geomIndy = (InvokeDynamicInsnNode) indy.clone(Collections.emptyMap());
                break;
            }
        }
        if (geomIndy == null) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lEnd = new LabelNode();
        LabelNode lX = new LabelNode();
        LabelNode lY = new LabelNode();
        LabelNode lZ = new LabelNode();
        LabelNode lZNext = new LabelNode();
        LabelNode lYNext = new LabelNode();
        LabelNode lXEnd = new LabelNode();
        LabelNode lAlphaDone = new LabelNode();

        // Minecraft mc = Minecraft.getInstance();
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));

        // Vec3 cam = mc.gameRenderer.mainCamera().position();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "gameRenderer", "Lnet/minecraft/client/renderer/GameRenderer;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/GameRenderer", "mainCamera", "()Lnet/minecraft/client/Camera;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Camera", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // ArrayList<PaintHighlight> list = new ArrayList<>();
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // BlockPos center = player.blockPosition();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // minX..maxX = [cx-7 .. cx+8], same for y and z (exact match for new AABB(pos).inflate(7.0))
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8)); // cx
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 9)); // cy
        ins.add(new VarInsnNode(Opcodes.ALOAD, 7));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 10)); // cz

        // BlockPos.MutableBlockPos mpos = new BlockPos.MutableBlockPos();
        ins.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // for (int x = cx - 7; x <= cx + 8; x++)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 12));

        ins.add(lX);
        ins.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lXEnd));

        // for (int y = cy - 7; y <= cy + 8; y++)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 13));

        ins.add(lY);
        ins.add(new FrameNode(Opcodes.F_FULL, 14, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lYNext));

        // for (int z = cz - 7; z <= cz + 8; z++)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 10));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 14));

        ins.add(lZ);
        ins.add(new FrameNode(Opcodes.F_FULL, 15, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 10));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lZNext));

        // double d2 = cam.distanceToSqr(x, y, z); if (d2 <= 49.0)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new InsnNode(Opcodes.I2D));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new InsnNode(Opcodes.I2D));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new InsnNode(Opcodes.I2D));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "distanceToSqr", "(DDD)D", false));
        ins.add(new VarInsnNode(Opcodes.DSTORE, 15)); // slots 15, 16
        ins.add(new VarInsnNode(Opcodes.DLOAD, 15));
        ins.add(new LdcInsnNode(49.0d));
        ins.add(new InsnNode(Opcodes.DCMPL));
        ins.add(new JumpInsnNode(Opcodes.IFGT, lAlphaDone));

        // mpos.set(x, y, z); BlockState st = level.getBlockState(mpos);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 17));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 17));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 18));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 18));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/tom/storagemod/block/IConfiguratorHighlight"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lAlphaDone));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 18));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/tom/storagemod/block/IConfiguratorHighlight"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 19));

        // VoxelShape shape = h.getHighlightShape(st, level, mpos.immutable());
        ins.add(new VarInsnNode(Opcodes.ALOAD, 19));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 17));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/tom/storagemod/block/IConfiguratorHighlight", "getHighlightShape",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/phys/shapes/VoxelShape;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 20));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 19));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/tom/storagemod/block/IConfiguratorHighlight", "getHighlightColor", "()I", true));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 21));

        ins.add(new InsnNode(Opcodes.FCONST_1));
        ins.add(new VarInsnNode(Opcodes.FSTORE, 22));
        LabelNode lAdd = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.DLOAD, 15));
        ins.add(new LdcInsnNode(25.0d));
        ins.add(new InsnNode(Opcodes.DCMPL));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lAdd));
        ins.add(new InsnNode(Opcodes.FCONST_1));
        ins.add(new VarInsnNode(Opcodes.DLOAD, 15));
        ins.add(new LdcInsnNode(25.0d));
        ins.add(new InsnNode(Opcodes.DSUB));
        ins.add(new LdcInsnNode(24.0d));
        ins.add(new InsnNode(Opcodes.DDIV));
        ins.add(new InsnNode(Opcodes.D2F));
        ins.add(new InsnNode(Opcodes.FSUB));
        ins.add(new VarInsnNode(Opcodes.FSTORE, 22));

        ins.add(lAdd);
        ins.add(new FrameNode(Opcodes.F_FULL, 22, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.DOUBLE,
            "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block",
            "com/tom/storagemod/block/IConfiguratorHighlight", "net/minecraft/world/phys/shapes/VoxelShape",
            Opcodes.INTEGER, Opcodes.FLOAT
        }, 0, new Object[]{}));
        // list.add(new PaintHighlight(shape, new Vec3(x - cam.x, y - cam.y, z - cam.z), color, alpha));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new TypeInsnNode(Opcodes.NEW, "com/tom/storagemod/client/ClientUtil$PaintHighlight"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 20));
        ins.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new InsnNode(Opcodes.I2D));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "x", "D"));
        ins.add(new InsnNode(Opcodes.DSUB));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new InsnNode(Opcodes.I2D));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D"));
        ins.add(new InsnNode(Opcodes.DSUB));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new InsnNode(Opcodes.I2D));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", "z", "D"));
        ins.add(new InsnNode(Opcodes.DSUB));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 21));
        ins.add(new VarInsnNode(Opcodes.FLOAD, 22));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/tom/storagemod/client/ClientUtil$PaintHighlight", "<init>",
            "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/Vec3;IF)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lAlphaDone);
        ins.add(new FrameNode(Opcodes.F_FULL, 15, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new IincInsnNode(14, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lZ));

        ins.add(lZNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 14, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new IincInsnNode(13, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lY));

        ins.add(lYNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList", "net/minecraft/core/BlockPos",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "net/minecraft/core/BlockPos$MutableBlockPos", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new IincInsnNode(12, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lX));

        ins.add(lXEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector",
            "net/minecraft/client/Minecraft", "net/minecraft/client/player/LocalPlayer",
            "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/phys/Vec3",
            "java/util/ArrayList"
        }, 0, new Object[]{}));
        // if (!list.isEmpty()) collector.submitCustomGeometry(poseStack, CustomRenderTypes.linesNoDepth(), geomIndy(list));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/tom/storagemod/client/CustomRenderTypes", "linesNoDepth",
            "()Lnet/minecraft/client/renderer/rendertype/RenderType;", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(geomIndy);
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/renderer/SubmitNodeCollector", "submitCustomGeometry",
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/rendertype/RenderType;Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;)V", true));

        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
            "com/mojang/blaze3d/vertex/PoseStack", "net/minecraft/client/renderer/SubmitNodeCollector"
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.RETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchPipezUpgradeTileEntity(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getSortedConnections", "(Lnet/minecraft/core/Direction;Lde/maxhenkel/pipez/blocks/tileentity/types/PipeType;)Ljava/util/List;");
        if (mn == null) return false;

        // Add two private static volatile Comparator fields (lazy-initialized to avoid touching <clinit>)
        if (!hasField(cn, "oalgo$CMP_ASC", "Ljava/util/Comparator;")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$CMP_ASC", "Ljava/util/Comparator;", null, null));
        }
        if (!hasField(cn, "oalgo$CMP_DESC", "Ljava/util/Comparator;")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC, "oalgo$CMP_DESC", "Ljava/util/Comparator;", null, null));
        }

        // Reuse the existing InvokeDynamic handles from getSortedConnections!
        InvokeDynamicInsnNode cmpDescIndy = null;
        InvokeDynamicInsnNode toIntAscIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy) {
                if (indy.desc.endsWith("Ljava/util/Comparator;")) cmpDescIndy = (InvokeDynamicInsnNode) indy.clone(Collections.emptyMap());
                else if (indy.desc.endsWith("Ljava/util/function/ToIntFunction;")) toIntAscIndy = (InvokeDynamicInsnNode) indy.clone(Collections.emptyMap());
            }
        }
        if (cmpDescIndy == null || toIntAscIndy == null) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lDesc = new LabelNode();
        LabelNode lRand = new LabelNode();
        LabelNode lAsc = new LabelNode();
        LabelNode lHasDesc = new LabelNode();
        LabelNode lHasAsc = new LabelNode();

        // List<Connection> conns = this.getConnections();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getConnections", "()Ljava/util/List;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Fast path: if (conns.size() <= 1) return conns; (zero allocations!)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        LabelNode lMore = new LabelNode();
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lMore));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lMore);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            cn.name, "net/minecraft/core/Direction", "de/maxhenkel/pipez/blocks/tileentity/types/PipeType", "java/util/List"
        }, 0, new Object[]{}));
        // ArrayList<Connection> copy = new ArrayList<>(conns);
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Distribution dist = this.getDistribution(side, pipeType);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getDistribution",
            "(Lnet/minecraft/core/Direction;Lde/maxhenkel/pipez/blocks/tileentity/types/PipeType;)Lde/maxhenkel/pipez/blocks/tileentity/UpgradeTileEntity$Distribution;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "de/maxhenkel/pipez/blocks/tileentity/UpgradeTileEntity$Distribution", "ordinal", "()I", false));
        ins.add(new TableSwitchInsnNode(0, 3, lAsc, lAsc, lDesc, lAsc, lRand));

        // FURTHEST (ordinal 1)
        ins.add(lDesc);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/core/Direction", "de/maxhenkel/pipez/blocks/tileentity/types/PipeType", "java/util/List", "java/util/ArrayList"
        }, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CMP_DESC", "Ljava/util/Comparator;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasDesc));
        ins.add(cmpDescIndy);
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$CMP_DESC", "Ljava/util/Comparator;"));
        ins.add(lHasDesc);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "net/minecraft/core/Direction", "de/maxhenkel/pipez/blocks/tileentity/types/PipeType", "java/util/List", "java/util/ArrayList", "java/util/Comparator"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // RANDOM (ordinal 3)
        ins.add(lRand);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/core/Direction", "de/maxhenkel/pipez/blocks/tileentity/types/PipeType", "java/util/List", "java/util/ArrayList"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "shuffle", "(Ljava/util/List;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // NEAREST / ROUND_ROBIN (ordinals 0, 2, default)
        ins.add(lAsc);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/core/Direction", "de/maxhenkel/pipez/blocks/tileentity/types/PipeType", "java/util/List", "java/util/ArrayList"
        }, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$CMP_ASC", "Ljava/util/Comparator;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasAsc));
        ins.add(toIntAscIndy);
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingInt", "(Ljava/util/function/ToIntFunction;)Ljava/util/Comparator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$CMP_ASC", "Ljava/util/Comparator;"));
        ins.add(lHasAsc);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            cn.name, "net/minecraft/core/Direction", "de/maxhenkel/pipez/blocks/tileentity/types/PipeType", "java/util/List", "java/util/ArrayList", "java/util/Comparator"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new InsnNode(Opcodes.ARETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchModularRoutersTagMatcher(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "matchItem", "(Lnet/minecraft/world/item/ItemStack;Lme/desht/modularrouters/api/matching/IModuleFlags;Lnet/minecraft/core/HolderLookup$Provider;)Z");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tagList", "Ljava/util/Collection;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "me/desht/modularrouters/api/matching/IModuleFlags",
            "net/minecraft/core/HolderLookup$Provider", "java/util/Iterator"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/tags/TagKey"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "is", "(Lnet/minecraft/tags/TagKey;)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "me/desht/modularrouters/api/matching/IModuleFlags",
            "net/minecraft/core/HolderLookup$Provider", "java/util/Iterator"
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        addMarkerField(cn);
        return true;
    }

    static boolean patchModularRoutersRegexMatcher(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "matchItem", "(Lnet/minecraft/world/item/ItemStack;Lme/desht/modularrouters/api/matching/IModuleFlags;Lnet/minecraft/core/HolderLookup$Provider;)Z");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lNotEmpty);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "me/desht/modularrouters/api/matching/IModuleFlags",
            "net/minecraft/core/HolderLookup$Provider"
        }, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "patterns", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "me/desht/modularrouters/api/matching/IModuleFlags",
            "net/minecraft/core/HolderLookup$Provider", "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/regex/Pattern"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "find", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "me/desht/modularrouters/api/matching/IModuleFlags",
            "net/minecraft/core/HolderLookup$Provider", "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new IincInsnNode(6, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
            cn.name, "net/minecraft/world/item/ItemStack", "me/desht/modularrouters/api/matching/IModuleFlags",
            "net/minecraft/core/HolderLookup$Provider", "java/lang/String", "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchDrawerControllerRebalance(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("insertItem") && !mn.name.equals("extractItem")) continue;
            if (mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals("java/util/List") && mi.name.equals("stream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                    AbstractInsnNode nxt = mi.getNext();
                    while (nxt != null && (nxt instanceof LineNumberNode || nxt instanceof LabelNode)) nxt = nxt.getNext();
                    if (nxt instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKESTATIC
                        && m2.owner.equals("com/jaquadro/minecraft/storagedrawers/storage/StorageUtil")
                        && m2.name.equals("rebalanceDrawers") && m2.desc.equals("(Ljava/util/stream/Stream;)V")) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, "com/jaquadro/minecraft/storagedrawers/OalgoSaV25Helper",
                            "rebalanceList", "(Ljava/util/List;)V", false
                        ));
                        mn.instructions.remove(mi);
                        mn.instructions.remove(m2);
                        changed = true;
                        break;
                    }
                }
            }
        }
        if (changed) addMarkerField(cn);
        return changed;
    }

    // =========================================================================
    // 3. Sophisticated-Suite-26.4.jar
    // =========================================================================

    static boolean patchCountAbbreviator(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "abbreviate", "(II)Ljava/lang/String;");
        if (mn == null) return false;

        // Add pure-integer appendGrouped helper (100% thread-safe, zero String.format / DecimalFormat)
        if (!hasMethod(cn, "oalgo$appendGrouped", "(Ljava/lang/StringBuilder;I)Ljava/lang/String;")) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$appendGrouped", "(Ljava/lang/StringBuilder;I)Ljava/lang/String;", null, null
            );
            InsnList hi = h.instructions;
            LabelNode lNonNeg = new LabelNode();
            LabelNode lNotMin = new LabelNode();
            LabelNode lGe1000 = new LabelNode();
            LabelNode lFirstOk = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            // if (v < 0)
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new JumpInsnNode(Opcodes.IFGE, lNonNeg));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new IntInsnNode(Opcodes.BIPUSH, '-'));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new LdcInsnNode(Integer.MIN_VALUE));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNotMin));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new LdcInsnNode("2,147,483,648"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));
            hi.add(lNotMin);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new InsnNode(Opcodes.INEG));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 1));

            hi.add(lNonNeg);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lGe1000));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));

            hi.add(lGe1000);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "toString", "(I)Ljava/lang/String;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new InsnNode(Opcodes.ICONST_3));
            hi.add(new InsnNode(Opcodes.IREM));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 4));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lFirstOk));
            hi.add(new InsnNode(Opcodes.ICONST_3));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 4));

            hi.add(lFirstOk);
            hi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/CharSequence;II)Ljava/lang/StringBuilder;", false));
            hi.add(new InsnNode(Opcodes.POP));

            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new IntInsnNode(Opcodes.BIPUSH, ','));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new InsnNode(Opcodes.ICONST_3));
            hi.add(new InsnNode(Opcodes.IADD));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/CharSequence;II)Ljava/lang/StringBuilder;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new IincInsnNode(4, 3));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/lang/StringBuilder", Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lPos = new LabelNode();
        LabelNode lZero = new LabelNode();
        LabelNode lDigitsSet = new LabelNode();
        LabelNode lNeedAbbr = new LabelNode();
        LabelNode lDiv2 = new LabelNode();
        LabelNode lDiv3 = new LabelNode();
        LabelNode lDivDone = new LabelNode();
        LabelNode lGrouped = new LabelNode();
        LabelNode lPrec2 = new LabelNode();
        LabelNode lPrec1 = new LabelNode();
        LabelNode lSuffix = new LabelNode();
        LabelNode lSkipWhole2 = new LabelNode();
        LabelNode lNoPad2 = new LabelNode();
        LabelNode lSkipWhole1 = new LabelNode();

        // Compute digits (exact match to (int)Math.log10(count) + 1 including count <= 0)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lZero));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lDigitsSet));

        ins.add(lZero);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new LdcInsnNode(Integer.MIN_VALUE + 1));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lDigitsSet));

        ins.add(lPos);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // Ladder for count > 0
        int[] thresholds = {10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000, 1000000000};
        for (int idx = 0; idx < thresholds.length; idx++) {
            LabelNode lNextT = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
            ins.add(new LdcInsnNode(thresholds[idx]));
            ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNextT));
            ins.add(new IntInsnNode(Opcodes.BIPUSH, idx + 1));
            ins.add(new VarInsnNode(Opcodes.ISTORE, 2));
            ins.add(new JumpInsnNode(Opcodes.GOTO, lDigitsSet));
            ins.add(lNextT);
            ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        }
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));

        ins.add(lDigitsSet);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // if (digits <= maxCharacters) return oalgo$appendGrouped(new StringBuilder(14), count);
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNeedAbbr));
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 14));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$appendGrouped", "(Ljava/lang/StringBuilder;I)Ljava/lang/String;", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lNeedAbbr);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // int exp = (digits - maxCharacters) / 3 + 1;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new InsnNode(Opcodes.IDIV));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3)); // exp

        // String suffix = COUNT_SUFFIXES[exp - 1];
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "COUNT_SUFFIXES", "[Ljava/lang/String;"));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new InsnNode(Opcodes.AALOAD));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4)); // suffix

        // int divisor = (exp == 1) ? 1000 : (exp == 2 ? 1000000 : 1000000000);
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDiv2));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lDivDone));

        ins.add(lDiv2);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.ICONST_2));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lDiv3));
        ins.add(new LdcInsnNode(1000000));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lDivDone));

        ins.add(lDiv3);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String"}, 0, new Object[]{}));
        ins.add(new LdcInsnNode(1000000000));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));

        ins.add(lDivDone);
        ins.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String", Opcodes.INTEGER}, 0, new Object[]{}));
        // int wholeDigits = digits - exp * 3;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6)); // wholeDigits

        // int precision = maxCharacters - 1 - wholeDigits;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.ISUB));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7)); // precision

        // int wholePart = count / divisor; int rem = count % divisor;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.IDIV));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8)); // wholePart

        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.IREM));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 9)); // rem

        // StringBuilder sb = new StringBuilder(14);
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 14));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(I)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // if (wholeDigits > 3 || precision == 0)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lGrouped));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lGrouped));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new InsnNode(Opcodes.ICONST_2));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lPrec2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lPrec1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lSuffix));

        // Grouped wholePart
        ins.add(lGrouped);
        ins.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$appendGrouped", "(Ljava/lang/StringBuilder;I)Ljava/lang/String;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lSuffix));

        // precision == 2: (#.00 DOWN)
        ins.add(lPrec2);
        ins.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new LdcInsnNode(100L));
        ins.add(new InsnNode(Opcodes.LMUL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LDIV));
        ins.add(new InsnNode(Opcodes.L2I));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 11)); // frac2
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lSkipWhole2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(lSkipWhole2);
        ins.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, '.'));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNoPad2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, '0'));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(lNoPad2);
        ins.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lSuffix));

        // precision == 1: (##.0 DOWN)
        ins.add(lPrec1);
        ins.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new LdcInsnNode(10L));
        ins.add(new InsnNode(Opcodes.LMUL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LDIV));
        ins.add(new InsnNode(Opcodes.L2I));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 11)); // frac1
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lSkipWhole1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(lSkipWhole1);
        ins.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder", Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, '.'));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(C)Ljava/lang/StringBuilder;", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 11));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lSuffix);
        ins.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/String",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/StringBuilder"
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchStorageScreenSlotReplaced(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "isStorageSlotRenderReplaced", "(I)Z");
        if (mn == null) return false;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAllInventoryControls", "()Ljava/util/List;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/p3pp3rf1y/sophisticatedcore/client/gui/UpgradeInventoryControlBase"));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/p3pp3rf1y/sophisticatedcore/client/gui/UpgradeInventoryControlBase", "replacesSlotRender", "(I)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new IincInsnNode(3, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            cn.name, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchStorageRendererExtract(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "extractRenderState",
            "(Lnet/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity;Lnet/p3pp3rf1y/sophisticatedstorage/client/render/StorageRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        if (mn == null) return false;

        // Replace: List.stream(), ALOAD 0, ALOAD 1, INDY, Stream.flatMap, Stream.toList
        // with: ALOAD 0, ALOAD 1, INVOKESTATIC oalgo$extractUpgradeItems
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("stream")) {
                start = n;
            } else if (start != null && n instanceof MethodInsnNode m && m.owner.equals("java/util/stream/Stream") && m.name.equals("toList")) {
                end = n;
                break;
            }
        }
        if (start == null || end == null) return false;

        String hDesc = "(Ljava/util/List;Lnet/p3pp3rf1y/sophisticatedstorage/client/render/StorageRenderer;Lnet/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity;)Ljava/util/List;";
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$extractUpgradeItems", hDesc, false));
        mn.instructions.insertBefore(start, repl);
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }

        if (!hasMethod(cn, "oalgo$extractUpgradeItems", hDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$extractUpgradeItems", hDesc, null, null);
            InsnList hi = h.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));

            hi.add(lNonEmpty);
            hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
                "java/util/List", cn.name, "net/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity", Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemModelResolver", "Lnet/minecraft/client/renderer/item/ItemModelResolver;"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity", "getLevel", "()Lnet/minecraft/world/level/Level;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 7));

            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                "java/util/List", cn.name, "net/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity", Opcodes.INTEGER,
                "java/util/ArrayList", "net/minecraft/client/renderer/item/ItemModelResolver", "net/minecraft/world/level/Level", Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 7));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/renderer/item/ItemStackRenderState"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/renderer/item/ItemStackRenderState", "<init>", "()V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 8));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 7));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemDisplayContext", "FIXED", "Lnet/minecraft/world/item/ItemDisplayContext;"));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new InsnNode(Opcodes.ACONST_NULL));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/item/ItemModelResolver", "updateForTopItem",
                "(Lnet/minecraft/client/renderer/item/ItemStackRenderState;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemDisplayContext;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/ItemOwner;I)V", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new IincInsnNode(7, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{
                "java/util/List", cn.name, "net/p3pp3rf1y/sophisticatedstorage/block/StorageBlockEntity", Opcodes.INTEGER,
                "java/util/ArrayList", "net/minecraft/client/renderer/item/ItemModelResolver", "net/minecraft/world/level/Level", Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        addMarkerField(cn);
        return true;
    }

    static boolean patchBackpackRendererExtract(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "extractRenderState",
            "(Lnet/p3pp3rf1y/sophisticatedbackpacks/backpack/BackpackBlockEntity;Lnet/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer$BackpackRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        if (mn == null) return false;

        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/util/Map") && m.name.equals("entrySet")) {
                start = n;
            } else if (start != null && n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.CHECKCAST && t.desc.equals("java/util/Map")) {
                end = n;
                break;
            }
        }
        if (start == null || end == null) return false;

        String hDesc = "(Ljava/util/Map;)Ljava/util/Map;";
        mn.instructions.insertBefore(start, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$extractTankStates", hDesc, false));
        AbstractInsnNode cur = start;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }

        if (!hasMethod(cn, "oalgo$extractTankStates", hDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$extractTankStates", hDesc, null, null);
            InsnList hi = h.instructions;
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();

            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
            hi.add(new InsnNode(Opcodes.ARETURN));

            hi.add(lNonEmpty);
            hi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/Map"}, 0, new Object[]{}));
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));

            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/HashMap", "java/util/Iterator"}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/p3pp3rf1y/sophisticatedcore/renderdata/RenderData$TankRenderData"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/p3pp3rf1y/sophisticatedcore/renderdata/RenderData$TankRenderData", "getFluid", "()Ljava/util/Optional;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

            hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforge/fluids/FluidStack"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 6));

            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.NEW, "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer$BackpackRenderState$TankState"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getStillSprite",
                "(Lnet/neoforged/neoforge/fluids/FluidStack;)Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getTintColor",
                "(Lnet/neoforged/neoforge/fluids/FluidStack;)I", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/p3pp3rf1y/sophisticatedcore/renderdata/RenderData$TankRenderData", "fillRatio", "()F", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer$BackpackRenderState$TankState",
                "<init>", "(Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;IF)V", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Map", "java/util/HashMap", "java/util/Iterator"}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        addMarkerField(cn);
        return true;
    }

    static boolean patchTankRendererExtract(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "extractRenderState",
            "(Lnet/p3pp3rf1y/sophisticatedstorage/block/TankBlockEntity;Lnet/p3pp3rf1y/sophisticatedstorage/client/render/TankRenderer$TankRenderState;FLnet/minecraft/world/phys/Vec3;Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V");
        if (mn == null) return false;

        // Pattern 1: List.stream() .. CHECKCAST java/util/Set -> INVOKESTATIC oalgo$collectSprites(List)Set
        // Pattern 2: List.stream() .. Stream.toList() -> ALOAD 9, INVOKESTATIC oalgo$filterTierQuads(List, Set)List
        AbstractInsnNode p1Start = null, p1End = null, p2Start = null, p2End = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (p1End == null) {
                if (n instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("stream")) p1Start = n;
                else if (p1Start != null && n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.CHECKCAST && t.desc.equals("java/util/Set")) p1End = n;
            } else if (p2End == null) {
                if (n instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("stream")) p2Start = n;
                else if (p2Start != null && n instanceof MethodInsnNode m && m.owner.equals("java/util/stream/Stream") && m.name.equals("toList")) p2End = n;
            }
        }
        if (p1Start == null || p1End == null || p2Start == null || p2End == null) return false;

        mn.instructions.insertBefore(p1Start, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$collectSprites", "(Ljava/util/List;)Ljava/util/Set;", false));
        for (AbstractInsnNode cur = p1Start; cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == p1End) break;
            cur = nxt;
        }
        InsnList p2Repl = new InsnList();
        p2Repl.add(new VarInsnNode(Opcodes.ALOAD, 9));
        p2Repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterTierQuads", "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;", false));
        mn.instructions.insertBefore(p2Start, p2Repl);
        for (AbstractInsnNode cur = p2Start; cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == p2End) break;
            cur = nxt;
        }

        if (!hasMethod(cn, "oalgo$collectSprites", "(Ljava/util/List;)Ljava/util/Set;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$collectSprites", "(Ljava/util/List;)Ljava/util/Set;", null, null);
            InsnList hi = h.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/HashSet", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/geometry/BakedQuad"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/geometry/BakedQuad", "materialInfo", "()Lnet/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo", "sprite", "()Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new IincInsnNode(3, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/List", Opcodes.INTEGER, "java/util/HashSet", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        if (!hasMethod(cn, "oalgo$filterTierQuads", "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$filterTierQuads", "(Ljava/util/List;Ljava/util/Set;)Ljava/util/List;", null, null);
            InsnList hi = h.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 4));
            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/Set", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/geometry/BakedQuad"));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/geometry/BakedQuad", "materialInfo", "()Lnet/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/resources/model/geometry/BakedQuad$MaterialInfo", "sprite", "()Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(lNext);
            hi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/Set", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new IincInsnNode(4, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{"java/util/List", "java/util/Set", Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        addMarkerField(cn);
        return true;
    }

    static boolean patchDirectionValuesCache(ClassNode cn, String... methodNames) {
        if (hasMarker(cn)) return false;
        Set<String> targets = new HashSet<>(Arrays.asList(methodNames));
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!targets.contains(mn.name) || mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
                    && m.owner.equals("net/minecraft/core/Direction") && m.name.equals("values")
                    && m.desc.equals("()[Lnet/minecraft/core/Direction;")) {
                    m.owner = cn.name;
                    m.name = "oalgo$directions";
                    changed = true;
                }
            }
        }
        if (changed) {
            if (!hasField(cn, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;")) {
                cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$DIRS", "[Lnet/minecraft/core/Direction;", null, null
                ));
            }
            if (!hasMethod(cn, "oalgo$directions", "()[Lnet/minecraft/core/Direction;")) {
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$directions", "()[Lnet/minecraft/core/Direction;", null, null);
                LabelNode lRet = new LabelNode();
                h.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;"));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[Lnet/minecraft/core/Direction;", false));
                h.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$DIRS", "[Lnet/minecraft/core/Direction;"));
                h.instructions.add(lRet);
                h.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"[Lnet/minecraft/core/Direction;"}, 0, new Object[]{}));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
            }
            addMarkerField(cn);
        }
        return changed;
    }

    // =========================================================================
    // 4. StorageNetwork-Suite-26.4.jar
    // =========================================================================

    static boolean patchFilterItemStackHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mFiltered = findMethod(cn, "isStackFiltered", "(Lnet/minecraft/world/item/ItemStack;)Z");
        MethodNode mExact = findMethod(cn, "exactStackAlreadyInList", "(Lnet/minecraft/world/item/ItemStack;)Z");
        MethodNode mFirst = findMethod(cn, "getFirstMatcher", "(Lnet/minecraft/world/item/ItemStack;)Lcom/lothrazar/storagenetwork/api/capabilities/ItemStackMatcher;");
        if (mFiltered == null || mExact == null || mFirst == null) return false;

        // Add zero-alloc slot matcher helper: private ItemStack oalgo$findMatchingSlot(ItemStack target)
        if (!hasMethod(cn, "oalgo$findMatchingSlot", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC, "oalgo$findMatchingSlot",
                "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", null, null);
            InsnList hi = h.instructions;
            LabelNode lNotEmpty = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lCheckItem = new LabelNode();
            LabelNode lDone = new LabelNode();

            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lNotEmpty));
            hi.add(new InsnNode(Opcodes.ACONST_NULL));
            hi.add(new InsnNode(Opcodes.ARETURN));

            hi.add(lNotEmpty);
            hi.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2)); // targetItem
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nbt", "Z"));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3)); // checkNbt
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getSlots", "()I", false));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 4)); // n
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i

            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getStackInSlot", "(I)Lnet/minecraft/world/item/ItemStack;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNext));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lCheckItem));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/item/ItemStack", "isSameItemSameComponents",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;)Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            hi.add(lCheckItem);
            hi.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/world/item/ItemStack"
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
            hi.add(new InsnNode(Opcodes.ARETURN));

            hi.add(lNext);
            hi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new IincInsnNode(5, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
                cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/Item",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ACONST_NULL));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // Rewrite exactStackAlreadyInList: return oalgo$findMatchingSlot(stack) != null;
        mExact.instructions.clear();
        mExact.tryCatchBlocks.clear();
        mExact.localVariables = null;
        {
            InsnList ins = mExact.instructions;
            LabelNode lFalse = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$findMatchingSlot", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new InsnNode(Opcodes.IRETURN));
            ins.add(lFalse);
            ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new InsnNode(Opcodes.IRETURN));
        }

        // Rewrite getFirstMatcher: ItemStack m = oalgo$findMatchingSlot(stack); return m == null ? null : new ItemStackMatcherDefault(m, tags, nbt);
        mFirst.instructions.clear();
        mFirst.tryCatchBlocks.clear();
        mFirst.localVariables = null;
        {
            InsnList ins = mFirst.instructions;
            LabelNode lNull = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$findMatchingSlot", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            ins.add(new TypeInsnNode(Opcodes.NEW, "com/lothrazar/storagenetwork/api/capabilities/ItemStackMatcherDefault"));
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tags", "Z"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "nbt", "Z"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/lothrazar/storagenetwork/api/capabilities/ItemStackMatcherDefault", "<init>", "(Lnet/minecraft/world/item/ItemStack;ZZ)V", false));
            ins.add(new InsnNode(Opcodes.ARETURN));
            ins.add(lNull);
            ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite isStackFiltered: boolean matched = oalgo$findMatchingSlot(stack) != null; return isAllowList ? !matched : matched;
        mFiltered.instructions.clear();
        mFiltered.tryCatchBlocks.clear();
        mFiltered.localVariables = null;
        {
            InsnList ins = mFiltered.instructions;
            LabelNode lNoMatch = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.name, "oalgo$findMatchingSlot", "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;", false));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lNoMatch));
            // matched == true -> return !this.isAllowList
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "isAllowList", "Z"));
            ins.add(new JumpInsnNode(Opcodes.IFNE, lRetFalse));
            ins.add(new InsnNode(Opcodes.ICONST_1));
            ins.add(new InsnNode(Opcodes.IRETURN));
            ins.add(lRetFalse);
            ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new InsnNode(Opcodes.IRETURN));
            // matched == false -> return this.isAllowList
            ins.add(lNoMatch);
            ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{cn.name, "net/minecraft/world/item/ItemStack"}, 0, new Object[]{}));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "isAllowList", "Z"));
            ins.add(new InsnNode(Opcodes.IRETURN));
        }

        addMarkerField(cn);
        return true;
    }

    static boolean patchNetworkModuleSortedStorage(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "getSortedConnectableStorage", "()Ljava/util/List;");
        if (mn == null) return false;

        InvokeDynamicInsnNode toIntIndy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && indy.desc.endsWith("Ljava/util/function/ToIntFunction;")) {
                toIntIndy = (InvokeDynamicInsnNode) indy.clone(Collections.emptyMap());
                break;
            }
        }
        if (toIntIndy == null) return false;

        if (!hasField(cn, "oalgo$PRIORITY_CMP", "Ljava/util/Comparator;")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                "oalgo$PRIORITY_CMP", "Ljava/util/Comparator;", null, null
            ));
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lHasCmp = new LabelNode();
        LabelNode lRet = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));

        ins.add(lTryStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getConnectableStorage", "()Ljava/util/Set;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRet));

        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$PRIORITY_CMP", "Ljava/util/Comparator;"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasCmp));
        ins.add(toIntIndy);
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingInt", "(Ljava/util/function/ToIntFunction;)Ljava/util/Comparator;", true));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$PRIORITY_CMP", "Ljava/util/Comparator;"));

        ins.add(lHasCmp);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{cn.name, "java/util/Set", "java/util/ArrayList", "java/util/Comparator"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));

        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{cn.name, "java/util/Set", "java/util/ArrayList"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(lTryEnd);
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{cn.name}, 1, new Object[]{"java/lang/Exception"}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        ins.add(new LdcInsnNode("Error: network get sorted by priority error, some network components are disconnected"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error", "(Ljava/lang/String;Ljava/lang/Throwable;)V", true));
        ins.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        addMarkerField(cn);
        return true;
    }

    // =========================================================================
    // 5. JustHammers-Suite-26.4.jar
    // =========================================================================

    static boolean patchJustHammersStreams(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "findAndBreakNearBlocks",
            "(Lnet/minecraft/world/phys/BlockHitResult;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)V");
        if (mn == null) return false;

        // Pattern 1: List.stream() .. CHECKCAST java/util/List -> ALOAD 4, ALOAD 12, INVOKESTATIC oalgo$toItemEntities
        // Pattern 2: List.stream() .. Stream.forEach -> ALOAD 4, ALOAD 12, ALOAD 1, INVOKESTATIC oalgo$popItemEntities
        AbstractInsnNode p1Start = null, p1End = null, p2Start = null, p2End = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (p1End == null) {
                if (n instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("stream")) p1Start = n;
                else if (p1Start != null && n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.CHECKCAST && t.desc.equals("java/util/List")) p1End = n;
            } else if (p2End == null) {
                if (n instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("stream")) p2Start = n;
                else if (p2Start != null && n instanceof MethodInsnNode m && m.owner.equals("java/util/stream/Stream") && m.name.equals("forEach")) p2End = n;
            }
        }
        if (p1Start == null || p1End == null || p2Start == null || p2End == null) return false;

        String toDesc = "(Ljava/util/List;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Ljava/util/List;";
        String popDesc = "(Ljava/util/List;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/BlockHitResult;)V";

        InsnList r1 = new InsnList();
        r1.add(new VarInsnNode(Opcodes.ALOAD, 4));
        r1.add(new VarInsnNode(Opcodes.ALOAD, 12));
        r1.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$toItemEntities", toDesc, false));
        mn.instructions.insertBefore(p1Start, r1);
        for (AbstractInsnNode cur = p1Start; cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == p1End) break;
            cur = nxt;
        }

        InsnList r2 = new InsnList();
        r2.add(new VarInsnNode(Opcodes.ALOAD, 4));
        r2.add(new VarInsnNode(Opcodes.ALOAD, 12));
        r2.add(new VarInsnNode(Opcodes.ALOAD, 1));
        r2.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$popItemEntities", popDesc, false));
        mn.instructions.insertBefore(p2Start, r2);
        for (AbstractInsnNode cur = p2Start; cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == p2End) break;
            cur = nxt;
        }

        if (!hasMethod(cn, "oalgo$toItemEntities", toDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$toItemEntities", toDesc, null, null);
            InsnList hi = h.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
            hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
            hi.add(new InsnNode(Opcodes.I2D));
            hi.add(new VarInsnNode(Opcodes.DSTORE, 5));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
            hi.add(new InsnNode(Opcodes.I2D));
            hi.add(new VarInsnNode(Opcodes.DSTORE, 7));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
            hi.add(new InsnNode(Opcodes.I2D));
            hi.add(new VarInsnNode(Opcodes.DSTORE, 9));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 11));

            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                Opcodes.INTEGER, "java/util/ArrayList", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 11));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/entity/item/ItemEntity"));
            hi.add(new InsnNode(Opcodes.DUP));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.DLOAD, 5));
            hi.add(new VarInsnNode(Opcodes.DLOAD, 7));
            hi.add(new VarInsnNode(Opcodes.DLOAD, 9));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 11));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
            hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/entity/item/ItemEntity", "<init>",
                "(Lnet/minecraft/world/level/Level;DDDLnet/minecraft/world/item/ItemStack;)V", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            hi.add(new InsnNode(Opcodes.POP));
            hi.add(new IincInsnNode(11, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{
                "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                Opcodes.INTEGER, "java/util/ArrayList", Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        if (!hasMethod(cn, "oalgo$popItemEntities", popDesc)) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$popItemEntities", popDesc, null, null);
            InsnList hi = h.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/BlockHitResult", "getDirection", "()Lnet/minecraft/core/Direction;", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 5));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            hi.add(new VarInsnNode(Opcodes.ISTORE, 6));

            hi.add(lLoop);
            hi.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/BlockHitResult", "net/minecraft/core/Direction", Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 6));
            hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/item/ItemEntity"));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "getItem", "()Lnet/minecraft/world/item/ItemStack;", false));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/block/Block", "popResourceFromFace",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/world/item/ItemStack;)V", false));
            hi.add(new IincInsnNode(5, 1));
            hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            hi.add(lDone);
            hi.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
                "java/util/List", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/BlockHitResult", "net/minecraft/core/Direction", Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            hi.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(h);
        }

        addMarkerField(cn);
        return true;
    }

    // =========================================================================
    // 6. AlmostReliable-Suite-26.4.jar
    // =========================================================================

    static boolean patchAlmostUnifiedRuntimeWarn(ClassNode cn) {
        MethodNode mn = findMethod(cn, "create",
            "(Lcom/almostreliable/unified/utils/VanillaTagWrapper;Lcom/almostreliable/unified/utils/VanillaTagWrapper;)Lcom/almostreliable/unified/core/AlmostUnifiedRuntimeImpl;");
        if (mn == null || mn.instructions == null) return false;
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "Reload detected. Reconstructing runtime.".equals(ldc.cst)) {
                AbstractInsnNode nxt = ldc.getNext();
                if (nxt instanceof MethodInsnNode mi && mi.owner.equals("org/apache/logging/log4j/Logger")
                    && mi.name.equals("warn") && mi.desc.equals("(Ljava/lang/String;)V")) {
                    mi.name = "info";
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    static boolean patchAlmostUnifiedDebugHandler(ClassNode cn) {
        if (hasMarker(cn)) return false;
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (!"<init>".equals(mn.name) || mn.instructions == null) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals("java/text/DateFormat") && mi.name.equals("format")
                    && mi.desc.equals("(Ljava/util/Date;)Ljava/lang/String;")) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$formatDate";
                    mi.desc = "(Ljava/text/DateFormat;Ljava/util/Date;)Ljava/lang/String;";
                    changed = true;
                }
            }
        }
        if (changed) {
            if (!hasMethod(cn, "oalgo$formatDate", "(Ljava/text/DateFormat;Ljava/util/Date;)Ljava/lang/String;")) {
                MethodNode h = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                    "oalgo$formatDate", "(Ljava/text/DateFormat;Ljava/util/Date;)Ljava/lang/String;", null, null
                );
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/text/DateFormat", "format", "(Ljava/util/Date;)Ljava/lang/String;", false));
                h.instructions.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(h);
            }
            addMarkerField(cn);
        }
        return changed;
    }

    static boolean patchAltarConditionsLoop(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "lambda$getMatchingRecipes$1",
            "(Lnet/minecraft/world/level/storage/loot/LootContext;Lcom/almostreliable/summoningrituals/recipe/container/RecipeInfo;)Z");
        if (mn == null) return false;

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList ins = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lAllMatch = new LabelNode();

        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/almostreliable/summoningrituals/recipe/container/RecipeInfo", "getRecipe", "()Lcom/almostreliable/summoningrituals/recipe/AltarRecipe;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/almostreliable/summoningrituals/recipe/AltarRecipe", "conditions", "()Ljava/util/List;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));

        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/level/storage/loot/LootContext",
            "com/almostreliable/summoningrituals/recipe/container/RecipeInfo",
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAllMatch));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/storage/loot/predicates/LootItemCondition"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/loot/predicates/LootItemCondition", "test", "(Ljava/lang/Object;)Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        // Original returns !allMatch -> true if any condition fails
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lNext);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/level/storage/loot/LootContext",
            "com/almostreliable/summoningrituals/recipe/container/RecipeInfo",
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new IincInsnNode(3, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lAllMatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            "net/minecraft/world/level/storage/loot/LootContext",
            "com/almostreliable/summoningrituals/recipe/container/RecipeInfo",
            "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));

        addMarkerField(cn);
        return true;
    }

    static boolean patchWorldStripper(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "stripWorld", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/server/level/ServerLevel;I)V");
        if (mn == null) return false;

        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("net/minecraft/core/BlockPos") && m.name.equals("betweenClosedStream")) {
                start = n;
            } else if (start != null && n instanceof MethodInsnNode m && m.owner.equals("java/util/List") && m.name.equals("iterator")) {
                end = n;
                break;
            }
        }
        if (start == null || end == null) return false;

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, cn.name, "oalgo$lazyStripIterator",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)Ljava/util/Iterator;", false
        ));
        mn.instructions.insertBefore(start, repl);
        for (AbstractInsnNode cur = start; cur != null; ) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = nxt;
        }

        if (!hasMethod(cn, "oalgo$lazyStripIterator", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)Ljava/util/Iterator;")) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$lazyStripIterator",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerLevel;)Ljava/util/Iterator;",
                null, null
            );
            h.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/almostreliable/unified/unification/worldgen/WorldStripper$OalgoLazyIterator"));
            h.instructions.add(new InsnNode(Opcodes.DUP));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/BlockPos", "betweenClosed",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Ljava/lang/Iterable;", false));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/lang/Iterable", "iterator", "()Ljava/util/Iterator;", true));
            h.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/almostreliable/unified/unification/worldgen/WorldStripper$OalgoLazyIterator",
                "<init>", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/Iterator;)V", false));
            h.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }
        addMarkerField(cn);
        return true;
    }

    static byte[] buildWorldStripperLazyIterator() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER | Opcodes.ACC_SYNTHETIC;
        cn.name = "com/almostreliable/unified/unification/worldgen/WorldStripper$OalgoLazyIterator";
        cn.superName = "java/lang/Object";
        cn.interfaces.add("java/util/Iterator");

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "level", "Lnet/minecraft/server/level/ServerLevel;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "positions", "Ljava/util/Iterator;", null, null));

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(Lnet/minecraft/server/level/ServerLevel;Ljava/util/Iterator;)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "level", "Lnet/minecraft/server/level/ServerLevel;"));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "positions", "Ljava/util/Iterator;"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode hasNext = new MethodNode(Opcodes.ACC_PUBLIC, "hasNext", "()Z", null, null);
        hasNext.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hasNext.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "positions", "Ljava/util/Iterator;"));
        hasNext.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hasNext.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(hasNext);

        MethodNode next = new MethodNode(Opcodes.ACC_PUBLIC, "next", "()Ljava/lang/Object;", null, null);
        next.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/level/block/state/pattern/BlockInWorld"));
        next.instructions.add(new InsnNode(Opcodes.DUP));
        next.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        next.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/server/level/ServerLevel;"));
        next.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        next.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "positions", "Ljava/util/Iterator;"));
        next.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        next.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/core/BlockPos"));
        next.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "immutable", "()Lnet/minecraft/core/BlockPos;", false));
        next.instructions.add(new InsnNode(Opcodes.ICONST_1));
        next.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/level/block/state/pattern/BlockInWorld",
            "<init>", "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Z)V", false));
        next.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(next);

        MethodNode remove = new MethodNode(Opcodes.ACC_PUBLIC, "remove", "()V", null, null);
        remove.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(remove);

        return writeAndCheck(cn);
    }

    // =========================================================================
    // Dispatch & Driver
    // =========================================================================

    static boolean transformClass(String jarName, ClassNode cn) {
        boolean changed = wrapStaticCollections(cn, jarName);
        switch (jarName) {
            case "KubeJS-Suite-26.4.jar":
                if (cn.name.equals("dev/latvian/mods/kubejs/recipe/component/RegistryComponent"))
                    changed |= patchKubeJsRegistryComponent(cn);
                else if (cn.name.equals("dev/latvian/mods/kubejs/util/ModResourceBindings"))
                    changed |= patchKubeJsModResourceBindings(cn);
                else if (cn.name.equals("dev/latvian/mods/rhino/CachedClassInfo"))
                    changed |= patchRhinoCachedClassInfoFull(cn);
                else if (cn.name.equals("dev/latvian/mods/kubejs/item/ResourceHandlerInventoryWrapper"))
                    changed |= patchOpenRootToNested(cn);
                break;

            case "Storage-Addons-Suite-26.4.jar":
                if (cn.name.equals("com/tom/storagemod/block/entity/OpenCrateBlockEntity$State")
                    || cn.name.equals("com/tom/storagemod/block/entity/OpenCrateBlockEntity"))
                    changed |= patchOpenCrateStateVisibility(cn);
                else if (cn.name.equals("me/desht/modularrouters/util/CodecUtil$1"))
                    changed |= patchModularRoutersCodecUtil1(cn);
                else if (cn.name.equals("com/tom/storagemod/block/AbstractInventoryHopperBlock")
                    || cn.name.equals("com/tom/storagemod/block/LevelEmitterBlock"))
                    changed |= patchTomsFacingShapeCache(cn);
                else if (cn.name.equals("de/maxhenkel/pipez/corelib/player/PlayerUtils"))
                    changed |= patchPipezPlayerUtils(cn);
                else if (cn.name.equals("com/tom/storagemod/client/ClientUtil"))
                    changed |= patchTomsClientUtilHighlights(cn);
                else if (cn.name.equals("de/maxhenkel/pipez/blocks/tileentity/UpgradeTileEntity"))
                    changed |= patchPipezUpgradeTileEntity(cn);
                else if (cn.name.equals("me/desht/modularrouters/logic/filter/matchers/TagMatcher"))
                    changed |= patchModularRoutersTagMatcher(cn);
                else if (cn.name.equals("me/desht/modularrouters/logic/filter/matchers/RegexMatcher"))
                    changed |= patchModularRoutersRegexMatcher(cn);
                else if (cn.name.equals("com/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityController$ItemRepository"))
                    changed |= patchDrawerControllerRebalance(cn);
                break;

            case "Sophisticated-Suite-26.4.jar":
                if (cn.name.equals("net/p3pp3rf1y/sophisticatedcore/util/CountAbbreviator"))
                    changed |= patchCountAbbreviator(cn);
                else if (cn.name.equals("net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase"))
                    changed |= patchStorageScreenSlotReplaced(cn);
                else if (cn.name.equals("net/p3pp3rf1y/sophisticatedstorage/client/render/StorageRenderer"))
                    changed |= patchStorageRendererExtract(cn);
                else if (cn.name.equals("net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer"))
                    changed |= patchBackpackRendererExtract(cn);
                else if (cn.name.equals("net/p3pp3rf1y/sophisticatedstorage/client/render/TankRenderer"))
                    changed |= patchTankRendererExtract(cn);
                else if (cn.name.equals("net/p3pp3rf1y/sophisticatedstorage/client/render/BarrelBlockStateModelBase"))
                    changed |= patchDirectionValuesCache(cn, "addDynamicQuads");
                else if (cn.name.equals("net/p3pp3rf1y/sophisticatedstorage/client/render/SimpleMaterialModel$SimpleMaterialBlockStateModel"))
                    changed |= patchDirectionValuesCache(cn, "addMaterialQuads", "addOverlayQuads");
                break;

            case "StorageNetwork-Suite-26.4.jar":
                if (cn.name.equals("com/lothrazar/storagenetwork/api/capabilities/FilterItemStackHandler"))
                    changed |= patchFilterItemStackHandler(cn);
                else if (cn.name.equals("com/lothrazar/storagenetwork/block/main/NetworkModuleDefault"))
                    changed |= patchNetworkModuleSortedStorage(cn);
                break;

            case "JustHammers-Suite-26.4.jar":
                if (cn.name.equals("pro/mikey/justhammers/HammerItem"))
                    changed |= patchJustHammersStreams(cn);
                break;

            case "AlmostReliable-Suite-26.4.jar":
                if (cn.name.equals("com/almostreliable/unified/core/AlmostUnifiedRuntimeImpl"))
                    changed |= patchAlmostUnifiedRuntimeWarn(cn);
                else if (cn.name.equals("com/almostreliable/unified/utils/DebugHandler"))
                    changed |= patchAlmostUnifiedDebugHandler(cn);
                else if (cn.name.equals("com/almostreliable/summoningrituals/altar/AltarBlockEntity"))
                    changed |= patchAltarConditionsLoop(cn);
                else if (cn.name.equals("com/almostreliable/unified/unification/worldgen/WorldStripper"))
                    changed |= patchWorldStripper(cn);
                break;
        }
        return changed;
    }

    static Set<String> targetClassesFor(String jarName) {
        Set<String> s = new HashSet<>(SYNC_MAP_FIELDS.getOrDefault(jarName, Collections.emptyMap()).keySet());
        s.addAll(SYNC_SET_FIELDS.getOrDefault(jarName, Collections.emptyMap()).keySet());
        switch (jarName) {
            case "KubeJS-Suite-26.4.jar":
                Collections.addAll(s,
                    "dev/latvian/mods/kubejs/recipe/component/RegistryComponent",
                    "dev/latvian/mods/kubejs/util/ModResourceBindings",
                    "dev/latvian/mods/rhino/CachedClassInfo",
                    "dev/latvian/mods/kubejs/item/ResourceHandlerInventoryWrapper"
                );
                break;
            case "Storage-Addons-Suite-26.4.jar":
                Collections.addAll(s,
                    "com/tom/storagemod/block/entity/OpenCrateBlockEntity$State",
                    "com/tom/storagemod/block/entity/OpenCrateBlockEntity",
                    "me/desht/modularrouters/util/CodecUtil$1",
                    "com/tom/storagemod/block/AbstractInventoryHopperBlock",
                    "com/tom/storagemod/block/LevelEmitterBlock",
                    "de/maxhenkel/pipez/corelib/player/PlayerUtils",
                    "com/tom/storagemod/client/ClientUtil",
                    "de/maxhenkel/pipez/blocks/tileentity/UpgradeTileEntity",
                    "me/desht/modularrouters/logic/filter/matchers/TagMatcher",
                    "me/desht/modularrouters/logic/filter/matchers/RegexMatcher",
                    "com/jaquadro/minecraft/storagedrawers/block/tile/BlockEntityController$ItemRepository"
                );
                break;
            case "Sophisticated-Suite-26.4.jar":
                Collections.addAll(s,
                    "net/p3pp3rf1y/sophisticatedcore/util/CountAbbreviator",
                    "net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase",
                    "net/p3pp3rf1y/sophisticatedstorage/client/render/StorageRenderer",
                    "net/p3pp3rf1y/sophisticatedbackpacks/client/render/BackpackBlockEntityRenderer",
                    "net/p3pp3rf1y/sophisticatedstorage/client/render/TankRenderer",
                    "net/p3pp3rf1y/sophisticatedstorage/client/render/BarrelBlockStateModelBase",
                    "net/p3pp3rf1y/sophisticatedstorage/client/render/SimpleMaterialModel$SimpleMaterialBlockStateModel"
                );
                break;
            case "StorageNetwork-Suite-26.4.jar":
                Collections.addAll(s,
                    "com/lothrazar/storagenetwork/api/capabilities/FilterItemStackHandler",
                    "com/lothrazar/storagenetwork/block/main/NetworkModuleDefault"
                );
                break;
            case "JustHammers-Suite-26.4.jar":
                Collections.addAll(s, "pro/mikey/justhammers/HammerItem");
                break;
            case "AlmostReliable-Suite-26.4.jar":
                Collections.addAll(s,
                    "com/almostreliable/unified/core/AlmostUnifiedRuntimeImpl",
                    "com/almostreliable/unified/utils/DebugHandler",
                    "com/almostreliable/summoningrituals/altar/AltarBlockEntity",
                    "com/almostreliable/unified/unification/worldgen/WorldStripper"
                );
                break;
        }
        return s;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        boolean apply = "apply".equals(mode);
        boolean anyPending = false;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            Set<String> targets = targetClassesFor(jarName);

            Map<String, byte[]> replacements = new LinkedHashMap<>();
            boolean needsExtraLazyIter = false;
            boolean hasExtraLazyIter = false;
            int changedCount = 0;

            try (ZipFile zf = new ZipFile(jarPath.toFile())) {
                if ("AlmostReliable-Suite-26.4.jar".equals(jarName)) {
                    hasExtraLazyIter = zf.getEntry("com/almostreliable/unified/unification/worldgen/WorldStripper$OalgoLazyIterator.class") != null;
                }
                for (String cls : targets) {
                    ZipEntry ze = zf.getEntry(cls + ".class");
                    if (ze == null) {
                        System.err.println("WARN missing target class " + cls + " in " + jarName);
                        continue;
                    }
                    byte[] raw;
                    try (InputStream is = zf.getInputStream(ze)) { raw = is.readAllBytes(); }
                    ClassNode cn = new ClassNode();
                    new ClassReader(raw).accept(cn, 0);
                    if (transformClass(jarName, cn)) {
                        changedCount++;
                        if (apply) {
                            replacements.put(cls + ".class", writeAndCheck(cn));
                        }
                    }
                }
            }
            if ("AlmostReliable-Suite-26.4.jar".equals(jarName) && !hasExtraLazyIter) {
                needsExtraLazyIter = true;
                changedCount++;
                if (apply) {
                    replacements.put(
                        "com/almostreliable/unified/unification/worldgen/WorldStripper$OalgoLazyIterator.class",
                        buildWorldStripperLazyIterator()
                    );
                }
            }

            if (changedCount > 0) {
                anyPending = true;
            }

            if (apply && !replacements.isEmpty()) {
                Path tmp = jarPath.resolveSibling(jarPath.getFileName() + ".s50tmp");
                try {
                    try (ZipFile zin = new ZipFile(jarPath.toFile());
                         ZipOutputStream zout = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                        Enumeration<? extends ZipEntry> en = zin.entries();
                        Set<String> written = new HashSet<>();
                        while (en.hasMoreElements()) {
                            ZipEntry e = en.nextElement();
                            String name = e.getName();
                            String low = name.toLowerCase(Locale.ROOT);
                            if (low.startsWith("meta-inf/") && (low.endsWith(".sf") || low.endsWith(".rsa") || low.endsWith(".dsa") || low.endsWith(".ec"))) {
                                continue;
                            }
                            if (!written.add(name)) continue;
                            byte[] data;
                            if (replacements.containsKey(name)) {
                                data = replacements.get(name);
                            } else {
                                try (InputStream is = zin.getInputStream(e)) { data = is.readAllBytes(); }
                            }
                            boolean isJij = low.startsWith("meta-inf/jarjar/") && low.endsWith(".jar");
                            ZipEntry outE = new ZipEntry(name);
                            outE.setTime(e.getTime());
                            if (isJij || e.getMethod() == ZipEntry.STORED) {
                                outE.setMethod(ZipEntry.STORED);
                                outE.setSize(data.length);
                                outE.setCompressedSize(data.length);
                                CRC32 crc = new CRC32();
                                crc.update(data);
                                outE.setCrc(crc.getValue());
                            } else {
                                outE.setMethod(ZipEntry.DEFLATED);
                            }
                            zout.putNextEntry(outE);
                            zout.write(data);
                            zout.closeEntry();
                        }
                        for (Map.Entry<String, byte[]> extra : replacements.entrySet()) {
                            if (written.add(extra.getKey())) {
                                ZipEntry outE = new ZipEntry(extra.getKey());
                                outE.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0));
                                outE.setMethod(ZipEntry.DEFLATED);
                                zout.putNextEntry(outE);
                                zout.write(extra.getValue());
                                zout.closeEntry();
                            }
                        }
                    }
                    Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                } finally {
                    Files.deleteIfExists(tmp);
                }
            }
            System.out.println("JAVA " + mode.toUpperCase(Locale.ROOT) + " " + jarName + ": bytecode_changes=" + changedCount
                + (needsExtraLazyIter ? " (+OalgoLazyIterator)" : ""));
        }
        System.exit((!apply && anyPending) ? 1 : 0);
    }
}
"""


def check_or_apply_resources(jar_path: Path, apply: bool) -> bool:
    """Update mixin compatibilityLevel -> JAVA_25 and missing summoningrituals lang key."""
    jar_name = jar_path.name
    mixin_files = set(MIXIN_JSON_UPDATES.get(jar_name, ()))
    need_lang = jar_name == "AlmostReliable-Suite-26.4.jar"
    if not mixin_files and not need_lang:
        return False

    updates: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for mf in mixin_files:
            if mf not in names:
                continue
            raw = zin.read(mf).decode("utf-8")
            obj = json.loads(raw)
            if obj.get("compatibilityLevel") != "JAVA_25":
                obj["compatibilityLevel"] = "JAVA_25"
                updates[mf] = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
        if need_lang:
            lang_path = "assets/summoningrituals/lang/en_us.json"
            if lang_path in names:
                raw = zin.read(lang_path).decode("utf-8")
                obj = json.loads(raw)
                if "item.summoningrituals.pattern_generator" not in obj:
                    obj["item.summoningrituals.pattern_generator"] = "Pattern Generator"
                    sorted_obj = {k: obj[k] for k in sorted(obj.keys())}
                    updates[lang_path] = (json.dumps(sorted_obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    if not updates:
        return False
    if not apply:
        return True

    tmp_jar = jar_path.with_suffix(".jar.s50res_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                low = fn.lower()
                if low.startswith("meta-inf/") and low.endswith(SIG_SUFFIXES):
                    continue
                if fn in seen:
                    continue
                seen.add(fn)
                data = updates[fn] if fn in updates else zin.read(fn)
                compress = (
                    zipfile.ZIP_STORED
                    if (low.startswith("meta-inf/jarjar/") and low.endswith(".jar"))
                    else info.compress_type
                )
                out_info = zipfile.ZipInfo(fn, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                zout.writestr(out_info, data)
        shutil.move(str(tmp_jar), str(jar_path))
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()
    return True


def collect_target_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in SLICE_JARS:
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand)
        elif p.is_file() and p.name in SLICE_JARS:
            if p.resolve() not in seen:
                seen.add(p.resolve())
                found.append(p)
    return found


def run_java_patcher(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(Path(asm_dir) if asm_dir else None)
    javac, java_bin = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar4_") as td:
        tdir = Path(td)
        src = tdir / "Slice4Patcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        cmd = [java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "Slice4Patcher", mode] + [str(j) for j in jars]
        res = subprocess.run(cmd)
        return res.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Slice 4 bytecode bugfix & Java 25 optimizer.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if patches are already applied (exit 0 if up to date, 1 if pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", help="JAR files or mods directory")
    args = parser.parse_args()

    jars = collect_target_jars(args.targets)
    if not jars:
        print("ERROR: no Slice 4 target JARs found in arguments.", file=sys.stderr)
        return 2

    action = "apply" if args.apply else "check"
    rc = run_java_patcher(action, jars, args.asm_dir)
    if rc not in (0, 1):
        return 2

    res_pending = False
    for j in jars:
        changed = check_or_apply_resources(j, apply=args.apply)
        if changed:
            res_pending = True
            print(f"RES {action.upper()} {j.name}: updated")

    if args.check:
        return 1 if (rc != 0 or res_pending) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
