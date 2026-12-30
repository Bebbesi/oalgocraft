#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x optimization & bug-fix patcher for 6 storage/automation
JAR suites (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 LTS).

Covers:
1. Storage-Addons-Suite-26.4.jar:
   - SA-1 [P0]: 6 remaining Transaction.openRoot() nested-tx crash sites ->
     Transaction.open(Transaction.getCurrentOpenedTransaction()):
       * QuarryBlockEntity.tick
       * FindCore.insertItemIntoHandler / insertFluidIntoHandler
       * LavaGeneratorBlockBlockEntity.serverTick
       * ProBreakBlockAndDropProcedure.execute / ProBreakBlockAndSmeltProcedure.execute
   - SA-2 [P1]: Injects com/quantum/quantum_quarry/OalgoStorageAddonsOpt:
       * Cached static Direction[] DIRECTIONS (replaces 3x Direction.values() in
         LavaGeneratorBlockBlockEntity.serverTick & FindCore.{execute,validateStructure}).
       * Bounded ORE_PATH_CACHE (Locale.ROOT) + RecipeManager-identity-invalidated
         SMELT_RESULT_CACHE (cap 1024, bypassed on non-empty DataComponentPatch)
         replacing per-block allocations/lookups in ProBreakBlockAndSmeltProcedure.execute.
   - SA-3 [P2]: QuarryBlockEntity.tick steady-state syncCooldown 10 -> 20 ticks
     (halves steady-state sendBlockUpdated rate; immediate biome-change sync preserved).
   - SA-4 [P2]: Removes 2 exact SHA-256 duplicate, 0-reference PNGs (117.5 KB):
       * assets/lava_generator/textures/lava_generator_logo_2.png (dup of logo.png)
       * assets/simplequarries/textures/123.png (dup of logo.png)
     (Preserves assets/pipez/lang/es_mx.json because MC falls back to en_us, not es_es.)

2. RefinedStorage-Suite-26.4.jar:
   - RS-1 [P1]: Guards 14 unguarded SLF4J.debug() calls (eliminating Long.valueOf,
     Integer.valueOf, and Object[] allocations when DEBUG is disabled) across:
       * AbstractTaskPattern.extractAll
       * ExternalTaskPattern.step
       * InternalTaskPattern.{step, returnOutput (x3), useIteration}
       * TaskImpl.{updateState, extractInitialResourcesAndTryStartRunningTask,
         stepPattern, returnInternalStorageAndTryCompleteTask}
       * AbstractStorageContainerNetworkNode.{setProvider, onStorageChanged, onStorageChange}
   - RS-2 [P2]: AbstractStorageContainerNetworkNode.updateActiveStorageCount stream -> loop.
   - RS-3 [P2]: SchedulingModeContainer 2x new Random() -> ThreadLocalRandom.current().

3. Super Factory Manager (SFM)-MC26.4-4.34.0.jar:
   - SFM-1 [P1]: Upgrades ca/teamdman/sfm/OalgoSfmFast (bounded PATTERNS cap 1024,
     zero-regex splitColon/splitSlash/labelNeedsQuotes/replaceTrailingColon,
     thread-safe validateRegex cap 1024, cachedPredicate cap 1024).
   - SFM-2 [P1]: Rewrites unpatched ca/teamdman/sfml/ast/* (missed by Wave D2):
       * TagMatcher.{testIdentifier, testString}
       * ResourceIdentifier.{fromString, oalgo$s50ValidRegex}
       * Label.needsQuotes
       * ASTBuilder.{visitResource, visitString}
   - SFM-3 [P1]: Caps RegexCache.patternCache via OalgoSfmFast.cachedPredicate.
   - SFM-4 [P2]: OpenContainerTracker inner map -> ConcurrentHashMap + single-lookup
     onCloseContainer; guards ManagerBlockEntity.serverTick SFM.LOGGER.debug().

4. compactmachines-neoforge-7.0.89.jar:
   - CM-1 [P1]: RoomUpgradeEventHandlers.doRoomUpgradeLoop toUnmodifiableSet -> toList;
     handleBasicEvent stream+toUnmodifiableSet -> zero-empty-alloc helper.
   - CM-2 [P1]: META-INF/jarjar/feather-0.1.8.jar MemoryGraph.nodes() parallelStream -> stream
     (inner jar re-packed strictly as ZIP_STORED).
   - CM-3 [P3]: RoomCodeGenerator.generateRoomId regex replaceAll -> substring concat.

5. StorageNetwork-Suite-26.4.jar:
   - SN-1 [P1]: Guards 2 unguarded LOGGER.debug() calls in
     CapabilityImportExportDefault.runImport (avoids Integer boxing + getPos()).
   - SN-2 [P1]: CacheModName synchronizedMap(HashMap) -> ConcurrentHashMap + single lookup.

6. Sophisticated-Suite-26.4.jar:
   - SOPH-1 [P1]: ControllerBlockEntityBase.verifyStoragesConnected raw Direction.values() ->
     OalgoSophisticatedOpt.DIRECTIONS.
   - SOPH-2 [P2]: Upgrades OalgoSophisticatedOpt with precompiled splitSpace(String) and
     rewrites StorageScreenBase.updateSearchFilter; PropertyBasedSubtypeInterpreter.sanitize
     replaceAll(":", "_") -> replace(':', '_'); InventoryHelper 2x new Random() ->
     ThreadLocalRandom.current().

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (NEVER
COMPUTE_FRAMES), explicit F_NEW frames, CheckClassAdapter + BasicVerifier, preserves
ZIP_STORED on all META-INF/jarjar/*.jar entries, strips JAR signature entries, and
rewrites atomically with deterministic timestamps.

Usage:
  py -3.14 port/tools/patch_opt_storage_sfm_26_4.py --check --mods <dir>
  py -3.14 port/tools/patch_opt_storage_sfm_26_4.py --apply --mods <dir>
Exit code: 0 clean/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_DT = (2026, 1, 1, 0, 0, 0)

JAR_SA = "Storage-Addons-Suite-26.4.jar"
JAR_RS = "RefinedStorage-Suite-26.4.jar"
JAR_SFM = "Super Factory Manager (SFM)-MC26.4-4.34.0.jar"
JAR_CM = "compactmachines-neoforge-7.0.89.jar"
JAR_SN = "StorageNetwork-Suite-26.4.jar"
JAR_SOPH = "Sophisticated-Suite-26.4.jar"

ALL_JARS = (JAR_SA, JAR_RS, JAR_SFM, JAR_CM, JAR_SN, JAR_SOPH)

MARKER_SA = "com/quantum/quantum_quarry/OalgoStorageAddonsOpt.class"
MARKER_RS_CLS = "com/refinedmods/refinedstorage/api/autocrafting/task/TaskImpl.class"
MARKER_RS_METHOD = "oalgo$optRs264"
MARKER_SFM_CLS = "ca/teamdman/sfm/OalgoSfmFast.class"
MARKER_SFM_METHOD = "oalgo$optSfm264"
MARKER_CM_CLS = "dev/compactmods/machines/room/upgrade/RoomUpgradeEventHandlers.class"
MARKER_CM_METHOD = "oalgo$optCm264"
MARKER_SN_CLS = "com/lothrazar/storagenetwork/api/util/CacheModName.class"
MARKER_SN_METHOD = "oalgo$optSn264"
MARKER_SOPH_CLS = "net/p3pp3rf1y/sophisticatedcore/controller/ControllerBlockEntityBase.class"
MARKER_SOPH_METHOD = "oalgo$optSoph264"

SA_DROP_ENTRIES = (
    "assets/lava_generator/textures/lava_generator_logo_2.png",
    "assets/simplequarries/textures/123.png",
)

# ---------------------------------------------------------------------------
# Compiled Java helpers (compiled with javac --release 25 against minimal stubs)
# ---------------------------------------------------------------------------

SA_STUBS: dict[str, str] = {
    "net/minecraft/core/Direction.java": """
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST }
""",
    "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public class Identifier {
    public String getPath() { return ""; }
}
""",
    "net/minecraft/core/DefaultedRegistry.java": """
package net.minecraft.core;
import net.minecraft.resources.Identifier;
public interface DefaultedRegistry<T> {
    Identifier getKey(T value);
}
""",
    "net/minecraft/world/level/block/Block.java": """
package net.minecraft.world.level.block;
public class Block {}
""",
    "net/minecraft/core/registries/BuiltInRegistries.java": """
package net.minecraft.core.registries;
import net.minecraft.core.DefaultedRegistry;
import net.minecraft.world.level.block.Block;
public class BuiltInRegistries {
    public static DefaultedRegistry<Block> BLOCK;
}
""",
    "net/minecraft/core/component/DataComponentPatch.java": """
package net.minecraft.core.component;
public class DataComponentPatch {
    public boolean isEmpty() { return true; }
}
""",
    "net/minecraft/world/item/Item.java": """
package net.minecraft.world.item;
public class Item {}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
import net.minecraft.core.component.DataComponentPatch;
public class ItemStack {
    public static final ItemStack EMPTY = new ItemStack();
    public Item getItem() { return null; }
    public boolean isEmpty() { return true; }
    public ItemStack copy() { return this; }
    public DataComponentPatch getComponentsPatch() { return null; }
}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
public class Level {}
""",
    "net/minecraft/world/item/crafting/RecipeInput.java": """
package net.minecraft.world.item.crafting;
public interface RecipeInput {}
""",
    "net/minecraft/world/item/crafting/SingleRecipeInput.java": """
package net.minecraft.world.item.crafting;
import net.minecraft.world.item.ItemStack;
public record SingleRecipeInput(ItemStack item) implements RecipeInput {}
""",
    "net/minecraft/world/item/crafting/Recipe.java": """
package net.minecraft.world.item.crafting;
public interface Recipe<I extends RecipeInput> {}
""",
    "net/minecraft/world/item/crafting/SmeltingRecipe.java": """
package net.minecraft.world.item.crafting;
import net.minecraft.world.item.ItemStack;
public class SmeltingRecipe implements Recipe<SingleRecipeInput> {
    public ItemStack assemble(SingleRecipeInput input) { return ItemStack.EMPTY; }
}
""",
    "net/minecraft/world/item/crafting/RecipeType.java": """
package net.minecraft.world.item.crafting;
public interface RecipeType<T extends Recipe<?>> {
    RecipeType<SmeltingRecipe> SMELTING = null;
}
""",
    "net/minecraft/world/item/crafting/RecipeHolder.java": """
package net.minecraft.world.item.crafting;
public record RecipeHolder<T extends Recipe<?>>(Object id, T value) {}
""",
    "net/minecraft/world/item/crafting/RecipeManager.java": """
package net.minecraft.world.item.crafting;
import java.util.Optional;
import net.minecraft.world.level.Level;
public class RecipeManager {
    public <I extends RecipeInput, T extends Recipe<I>> Optional<RecipeHolder<T>> getRecipeFor(RecipeType<T> t, I input, Level level) {
        return Optional.empty();
    }
}
""",
    "net/minecraft/server/MinecraftServer.java": """
package net.minecraft.server;
import net.minecraft.world.item.crafting.RecipeManager;
public class MinecraftServer {
    public RecipeManager getRecipeManager() { return null; }
}
""",
    "net/minecraft/server/level/ServerLevel.java": """
package net.minecraft.server.level;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.level.Level;
public class ServerLevel extends Level {
    public MinecraftServer getServer() { return null; }
}
""",
}

SA_HELPER_JAVA = r"""
package com.quantum.quantum_quarry;

import java.util.Locale;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeManager;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.item.crafting.SingleRecipeInput;
import net.minecraft.world.item.crafting.SmeltingRecipe;
import net.minecraft.world.level.block.Block;

public final class OalgoStorageAddonsOpt {
    public static final Direction[] DIRECTIONS = Direction.values();
    private static final int MAX_ORE_CACHE = 4096;
    private static final int MAX_SMELT_CACHE = 1024;
    private static final ConcurrentHashMap<Block, Boolean> ORE_PATH_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Item, ItemStack> SMELT_CACHE = new ConcurrentHashMap<>();
    private static volatile RecipeManager lastRecipeManager;

    private OalgoStorageAddonsOpt() {}

    public static void oalgo$optSa264() {}

    public static boolean isOrePath(Block block) {
        if (block == null) {
            return false;
        }
        Boolean cached = ORE_PATH_CACHE.get(block);
        if (cached != null) {
            return cached.booleanValue();
        }
        Identifier key = BuiltInRegistries.BLOCK.getKey(block);
        boolean res = key != null && key.getPath().toLowerCase(Locale.ROOT).contains("_ore");
        if (ORE_PATH_CACHE.size() >= MAX_ORE_CACHE) {
            ORE_PATH_CACHE.clear();
        }
        ORE_PATH_CACHE.putIfAbsent(block, Boolean.valueOf(res));
        return res;
    }

    public static ItemStack getSmeltOutput(ServerLevel level, ItemStack singleStack) {
        if (level == null || singleStack == null || singleStack.isEmpty()) {
            return ItemStack.EMPTY;
        }
        RecipeManager rm = level.getServer().getRecipeManager();
        if (rm != lastRecipeManager) {
            synchronized (SMELT_CACHE) {
                if (rm != lastRecipeManager) {
                    SMELT_CACHE.clear();
                    lastRecipeManager = rm;
                }
            }
        }
        boolean cacheable = singleStack.getComponentsPatch().isEmpty();
        Item item = singleStack.getItem();
        if (cacheable) {
            ItemStack cached = SMELT_CACHE.get(item);
            if (cached != null) {
                return cached.isEmpty() ? ItemStack.EMPTY : cached.copy();
            }
        }
        SingleRecipeInput input = new SingleRecipeInput(singleStack);
        Optional<RecipeHolder<SmeltingRecipe>> holder = rm.getRecipeFor(RecipeType.SMELTING, input, level);
        ItemStack result = ItemStack.EMPTY;
        if (holder.isPresent()) {
            ItemStack assembled = holder.get().value().assemble(input);
            if (!assembled.isEmpty()) {
                result = assembled.copy();
            }
        }
        if (cacheable) {
            if (SMELT_CACHE.size() >= MAX_SMELT_CACHE) {
                SMELT_CACHE.clear();
            }
            SMELT_CACHE.putIfAbsent(item, result.isEmpty() ? ItemStack.EMPTY : result.copy());
        }
        return result;
    }
}
"""

SFM_STUBS: dict[str, str] = {
    "net/minecraft/core/Direction.java": """
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST }
""",
}

SFM_HELPER_JAVA = r"""
package ca.teamdman.sfm;

import java.util.ArrayList;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import java.util.function.Predicate;
import java.util.regex.Pattern;
import net.minecraft.core.Direction;

public final class OalgoSfmFast {
    public static final Direction[] DIRECTIONS = Direction.values();
    private static final int MAX_PATTERNS = 1024;
    private static final ConcurrentHashMap<String, Pattern> PATTERNS = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, Pattern> VALID_REGEXES = new ConcurrentHashMap<>();

    private OalgoSfmFast() {}

    public static void oalgo$optSfm264() {}

    private static Pattern pattern(String regex) {
        Pattern p = PATTERNS.get(regex);
        if (p != null) {
            return p;
        }
        Pattern compiled = Pattern.compile(regex);
        if (PATTERNS.size() >= MAX_PATTERNS) {
            PATTERNS.clear();
        }
        PATTERNS.putIfAbsent(regex, compiled);
        return compiled;
    }

    public static Pattern validateRegex(String regex) {
        Pattern p = VALID_REGEXES.get(regex);
        if (p != null) {
            return p;
        }
        Pattern compiled = Pattern.compile(regex);
        if (VALID_REGEXES.size() >= MAX_PATTERNS) {
            VALID_REGEXES.clear();
        }
        VALID_REGEXES.putIfAbsent(regex, compiled);
        return compiled;
    }

    public static Predicate<String> cachedPredicate(
            Map<String, Predicate<String>> cache,
            String key,
            Function<String, Predicate<String>> factory
    ) {
        Predicate<String> existing = cache.get(key);
        if (existing != null) {
            return existing;
        }
        Predicate<String> created = factory.apply(key);
        if (cache.size() >= MAX_PATTERNS) {
            cache.clear();
        }
        Predicate<String> race = cache.putIfAbsent(key, created);
        return race != null ? race : created;
    }

    public static String replaceAll(String src, String regex, String replacement) {
        return pattern(regex).matcher(src).replaceAll(replacement);
    }

    public static String replaceFirst(String src, String regex, String replacement) {
        return pattern(regex).matcher(src).replaceFirst(replacement);
    }

    public static String[] split(String src, String regex) {
        return pattern(regex).split(src);
    }

    public static String[] split(String src, String regex, int limit) {
        return pattern(regex).split(src, limit);
    }

    public static boolean matches(String src, String regex) {
        return pattern(regex).matcher(src).matches();
    }

    public static String[] splitColon(String s) {
        return splitChar(s, ':');
    }

    public static String[] splitSlash(String s) {
        return splitChar(s, '/');
    }

    private static String[] splitChar(String s, char sep) {
        int len = s.length();
        int first = s.indexOf(sep);
        if (first < 0) {
            return new String[]{s};
        }
        ArrayList<String> parts = new ArrayList<>(4);
        int start = 0;
        int idx = first;
        while (idx >= 0) {
            parts.add(s.substring(start, idx));
            start = idx + 1;
            idx = s.indexOf(sep, start);
        }
        parts.add(s.substring(start, len));
        int end = parts.size();
        while (end > 0 && parts.get(end - 1).isEmpty()) {
            end--;
        }
        if (end == 0) {
            return new String[0];
        }
        return parts.subList(0, end).toArray(new String[end]);
    }

    public static boolean labelNeedsQuotes(String s) {
        int len = s.length();
        if (len == 0) {
            return true;
        }
        char c0 = s.charAt(0);
        if (!((c0 >= 'a' && c0 <= 'z') || (c0 >= 'A' && c0 <= 'Z') || c0 == '_')) {
            return true;
        }
        for (int i = 1; i < len; i++) {
            char c = s.charAt(i);
            if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_')) {
                return true;
            }
        }
        return false;
    }

    public static String replaceTrailingColon(String s) {
        int len = s.length();
        if (len > 0 && s.charAt(len - 1) == ':') {
            return s.substring(0, len - 1) + ":*";
        }
        return s;
    }
}
"""

SOPH_STUBS: dict[str, str] = {
    "net/minecraft/core/Direction.java": """
package net.minecraft.core;
public enum Direction { DOWN, UP, NORTH, SOUTH, WEST, EAST }
""",
    "net/minecraft/world/inventory/Slot.java": """
package net.minecraft.world.inventory;
public class Slot {
    public int index;
}
""",
}

SOPH_HELPER_JAVA = r"""
package net.p3pp3rf1y.sophisticatedcore;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import net.minecraft.core.Direction;
import net.minecraft.world.inventory.Slot;

public final class OalgoSophisticatedOpt {
    public static final Direction[] DIRECTIONS = Direction.values();
    private static final Pattern SPACE = Pattern.compile(" ");

    private OalgoSophisticatedOpt() {}

    public static List<Integer> slotIndices(List<Slot> slots) {
        int n = slots.size();
        ArrayList<Integer> out = new ArrayList<>(n);
        for (int i = 0; i < n; i++) {
            out.add(slots.get(i).index);
        }
        return out;
    }

    public static String[] splitSpace(String s) {
        return SPACE.split(s, 0);
    }
}
"""

CM_STUBS: dict[str, str] = {
    "net/neoforged/neoforge/registries/DeferredHolder.java": """
package net.neoforged.neoforge.registries;
import java.util.function.Supplier;
public class DeferredHolder<R, T extends R> implements Supplier<T> {
    @Override public T get() { return null; }
}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
import java.util.function.Supplier;
public class ItemStack {
    public <T> T get(Supplier<? extends Object> type) { return null; }
}
""",
    "dev/compactmods/machines/api/component/CMDataComponents.java": """
package dev.compactmods.machines.api.component;
import net.neoforged.neoforge.registries.DeferredHolder;
public class CMDataComponents {
    public static DeferredHolder<Object, Object> UPGRADE_INSTANCE_ID;
}
""",
}

CM_HELPER_JAVA = r"""
package dev.compactmods.machines.room.upgrade;

import dev.compactmods.machines.api.component.CMDataComponents;
import java.util.Collections;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Stream;
import net.minecraft.world.item.ItemStack;

public final class OalgoCmOpt {
    private OalgoCmOpt() {}

    public static Set<UUID> collectUpgradeIds(Stream<ItemStack> items) {
        Iterator<ItemStack> it = items.iterator();
        HashSet<UUID> set = null;
        while (it.hasNext()) {
            ItemStack st = it.next();
            if (st == null) {
                continue;
            }
            Object raw = st.get(CMDataComponents.UPGRADE_INSTANCE_ID);
            if (raw instanceof UUID id) {
                if (set == null) {
                    set = new HashSet<>(4);
                }
                set.add(id);
            }
        }
        return set == null ? Collections.emptySet() : set;
    }

    public static String formatRoomId(String id) {
        if (id != null && id.length() == 12) {
            return id.substring(0, 4) + "-" + id.substring(4, 8) + "-" + id.substring(8, 12);
        }
        return id == null ? "" : id;
    }
}
"""

# ---------------------------------------------------------------------------
# OW2 ASM 9.x Java patcher (EXPAND_FRAMES + COMPUTE_MAXS + CheckClassAdapter + BasicVerifier)
# ---------------------------------------------------------------------------

ASM_PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class OptStorageSfmPatcher {
    private static final String TX_OWNER = "net/neoforged/neoforge/transfer/transaction/Transaction";
    private static final String TX_CTX = "Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;";
    private static final String TX_DESC = "Lnet/neoforged/neoforge/transfer/transaction/Transaction;";

    private static final String SA_OPT = "com/quantum/quantum_quarry/OalgoStorageAddonsOpt";
    private static final String SFM_OPT = "ca/teamdman/sfm/OalgoSfmFast";
    private static final String SOPH_OPT = "net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt";
    private static final String CM_OPT = "dev/compactmods/machines/room/upgrade/OalgoCmOpt";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            throw new IllegalArgumentException("Usage: OptStorageSfmPatcher <task> <in.class> <out.class>");
        }
        String task = args[0];
        byte[] in = Files.readAllBytes(Path.of(args[1]));
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);

        switch (task) {
            case "sa_tx_only" -> patchTxOpenRoot(cn, true);
            case "sa_tx_dir" -> {
                patchTxOpenRoot(cn, true);
                replaceDirectionValues(cn, SA_OPT, 1);
            }
            case "sa_findcore" -> {
                patchTxOpenRoot(cn, true);
                replaceDirectionValues(cn, SA_OPT, 2);
            }
            case "sa_quarry" -> {
                patchTxOpenRoot(cn, true);
                patchQuarrySyncCooldown(cn);
            }
            case "sa_smelt" -> {
                patchTxOpenRoot(cn, true);
                patchProBreakSmelt(cn);
            }
            case "rs_guard_debug" -> guardDebugCalls(cn, "org/slf4j/Logger", "Lorg/slf4j/Logger;", false);
            case "rs_task_impl" -> {
                guardDebugCalls(cn, "org/slf4j/Logger", "Lorg/slf4j/Logger;", false);
                addMarker(cn, "oalgo$optRs264");
            }
            case "rs_asc" -> {
                guardDebugCalls(cn, "org/slf4j/Logger", "Lorg/slf4j/Logger;", false);
                patchRsUpdateActiveStorageCount(cn);
            }
            case "rs_sched_rng" -> replaceNewRandomWithTlr(cn, 2);
            case "sfm_tag" -> patchSfmTagMatcher(cn);
            case "sfm_rid" -> patchSfmResourceIdentifier(cn);
            case "sfm_label" -> patchSfmLabel(cn);
            case "sfm_ast" -> patchSfmAstBuilder(cn);
            case "sfm_regexcache" -> patchSfmRegexCache(cn);
            case "sfm_open_tracker" -> patchSfmOpenContainerTracker(cn);
            case "sfm_mbe" -> guardDebugCalls(cn, "org/apache/logging/log4j/Logger", "Lorg/apache/logging/log4j/Logger;", true);
            case "cm_upgrades" -> {
                patchCmRoomUpgradeHandlers(cn);
                addMarker(cn, "oalgo$optCm264");
            }
            case "cm_feather_graph" -> patchCmMemoryGraph(cn);
            case "cm_room_code" -> patchCmRoomCodeGenerator(cn);
            case "sn_cie" -> guardDebugCalls(cn, "org/apache/logging/log4j/Logger", "Lorg/apache/logging/log4j/Logger;", false);
            case "sn_cache_mod" -> {
                patchSnCacheModName(cn);
                addMarker(cn, "oalgo$optSn264");
            }
            case "soph_controller" -> {
                replaceDirectionValues(cn, SOPH_OPT, 1);
                addMarker(cn, "oalgo$optSoph264");
            }
            case "soph_search" -> patchSophSearchScreen(cn);
            case "soph_subtype" -> patchSophSubtypeSanitize(cn);
            case "soph_rng" -> replaceNewRandomWithTlr(cn, 2);
            default -> throw new IllegalArgumentException("Unknown task: " + task);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(Path.of(args[2]), out);
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException("BasicVerifier failed in " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean hasMarker(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String name) {
        if (hasMarker(cn, name)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, name, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static void patchTxOpenRoot(ClassNode cn, boolean requireAtLeastOne) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && TX_OWNER.equals(mi.owner)
                        && "openRoot".equals(mi.name)
                        && ("()" + TX_DESC).equals(mi.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX_OWNER, "getCurrentOpenedTransaction", "()" + TX_CTX, false));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TX_OWNER, "open", "(" + TX_CTX + ")" + TX_DESC, false));
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(mi);
                    replaced++;
                }
                insn = next;
            }
        }
        if (requireAtLeastOne && replaced == 0) {
            throw new IllegalStateException("Expected Transaction.openRoot() in " + cn.name);
        }
    }

    private static void replaceDirectionValues(ClassNode cn, String helperOwner, int minExpected) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "net/minecraft/core/Direction".equals(mi.owner)
                        && "values".equals(mi.name)
                        && "()[Lnet/minecraft/core/Direction;".equals(mi.desc)) {
                    mn.instructions.set(mi, new FieldInsnNode(
                            Opcodes.GETSTATIC, helperOwner, "DIRECTIONS", "[Lnet/minecraft/core/Direction;"));
                    replaced++;
                }
                insn = next;
            }
        }
        if (replaced < minExpected) {
            throw new IllegalStateException("Expected >= " + minExpected + " Direction.values() in " + cn.name + ", got " + replaced);
        }
    }

    private static void replaceNewRandomWithTlr(ClassNode cn, int minExpected) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.NEW
                        && "java/util/Random".equals(ti.desc)) {
                    AbstractInsnNode n1 = ti.getNext();
                    AbstractInsnNode n2 = n1 != null ? n1.getNext() : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode init
                            && init.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/util/Random".equals(init.owner)
                            && "<init>".equals(init.name)
                            && "()V".equals(init.desc)) {
                        next = n2.getNext();
                        mn.instructions.set(ti, new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                "java/util/concurrent/ThreadLocalRandom",
                                "current",
                                "()Ljava/util/concurrent/ThreadLocalRandom;",
                                false));
                        mn.instructions.remove(n1);
                        mn.instructions.remove(init);
                        replaced++;
                    }
                }
                insn = next;
            }
        }
        if (replaced < minExpected) {
            throw new IllegalStateException("Expected >= " + minExpected + " new Random() in " + cn.name + ", got " + replaced);
        }
    }

    // --- Storage-Addons ---

    private static void patchQuarrySyncCooldown(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "tick", null);
        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof IntInsnNode ii
                    && ii.getOpcode() == Opcodes.BIPUSH
                    && ii.operand == 10) {
                AbstractInsnNode next = nextReal(ii.getNext());
                if (next instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.PUTFIELD
                        && cn.name.equals(fi.owner)
                        && "syncCooldown".equals(fi.name)
                        && "I".equals(fi.desc)) {
                    ii.operand = 20;
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException("syncCooldown = 10 not found in QuarryBlockEntity.tick");
        }
    }

    private static void patchProBreakSmelt(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "execute", null);

        // 1. Replace uncached BuiltInRegistries.BLOCK.getKey(block).getPath().toLowerCase().contains("_ore")
        //    with OalgoStorageAddonsOpt.isOrePath(block) -> istore 19
        boolean patchedOre = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/core/registries/BuiltInRegistries".equals(fi.owner)
                    && "BLOCK".equals(fi.name)) {
                AbstractInsnNode blockLoad = fi.getNext();
                if (!(blockLoad instanceof VarInsnNode vl) || vl.getOpcode() != Opcodes.ALOAD) continue;
                int blockLocal = vl.var;
                AbstractInsnNode endStore = null;
                int oreLocal = -1;
                for (AbstractInsnNode cur = blockLoad; cur != null; cur = cur.getNext()) {
                    if (cur instanceof VarInsnNode st && st.getOpcode() == Opcodes.ISTORE) {
                        endStore = st;
                        oreLocal = st.var;
                        break;
                    }
                    if (cur instanceof MethodInsnNode mi && "contains".equals(mi.name)) {
                        // continue until istore
                    }
                }
                if (endStore == null || oreLocal < 0) continue;
                // Remove everything strictly between fi and endStore (inclusive of fi, exclusive of endStore)
                // Keep any LabelNode at fi itself (not part of fi since we insert before fi)
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, blockLocal));
                rep.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SA_OPT, "isOrePath",
                        "(Lnet/minecraft/world/level/block/Block;)Z", false));
                mn.instructions.insertBefore(fi, rep);
                AbstractInsnNode cur = fi;
                while (cur != endStore) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                patchedOre = true;
                break;
            }
        }
        if (!patchedOre) {
            throw new IllegalStateException("Ore path check not found in ProBreakBlockAndSmeltProcedure.execute");
        }

        // 2. Replace `new SingleRecipeInput(singleStack) ... getRecipeFor(SMELTING) ... assemble().copy() -> astore 36`
        //    with `OalgoStorageAddonsOpt.getSmeltOutput(serverLevel, singleStack) -> astore 36`
        //    followed immediately by the existing `if (!stack36.isEmpty()) setCount(...) else copyWithCount(...)`
        boolean patchedSmelt = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && "net/minecraft/world/item/crafting/SingleRecipeInput".equals(ti.desc)) {
                AbstractInsnNode dup = ti.getNext();
                AbstractInsnNode loadSingle = dup != null ? dup.getNext() : null;
                if (!(loadSingle instanceof VarInsnNode singleVar) || singleVar.getOpcode() != Opcodes.ALOAD) continue;
                int singleLocal = singleVar.var;
                int levelLocal = -1;
                int outLocal = -1;
                AbstractInsnNode targetStore = null;
                AbstractInsnNode afterCopyWithCount = null;
                for (AbstractInsnNode cur = loadSingle; cur != null; cur = cur.getNext()) {
                    if (levelLocal < 0 && cur instanceof MethodInsnNode mi
                            && "net/minecraft/server/level/ServerLevel".equals(mi.owner)
                            && "getServer".equals(mi.name)
                            && cur.getPrevious() instanceof VarInsnNode lv
                            && lv.getOpcode() == Opcodes.ALOAD) {
                        levelLocal = lv.var;
                    }
                    if (cur instanceof MethodInsnNode mi
                            && "net/minecraft/world/item/crafting/SmeltingRecipe".equals(mi.owner)
                            && "assemble".equals(mi.name)) {
                        AbstractInsnNode copy = nextReal(mi.getNext());
                        AbstractInsnNode st = copy != null ? nextReal(copy.getNext()) : null;
                        if (copy instanceof MethodInsnNode cmi && "copy".equals(cmi.name)
                                && st instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                            targetStore = st;
                            outLocal = sv.var;
                        }
                    }
                    if (targetStore != null && cur instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        // Look for fallback `aload singleOrig; iload total; copyWithCount; astore outLocal` right at ji.label
                        AbstractInsnNode p = ji.label.getNext();
                        while (p != null) {
                            if (p instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE && sv.var == outLocal) {
                                afterCopyWithCount = p;
                                break;
                            }
                            p = p.getNext();
                        }
                        break;
                    }
                }
                if (levelLocal < 0 || targetStore == null || outLocal < 0) continue;

                // Find the `if (res.isEmpty())` check right after targetStore (around bci 510)
                // Keep the `res.isEmpty()` check by jumping over `copyWithCount` fallback:
                // Actually simpler: keep instructions from targetStore+1 (aload outLocal; isEmpty; ifne ...)
                // and jump target of `if (!isEmpty)` just stays as-is; remove the `if (!isPresent)` branch by replacing
                // [ti .. targetStore] with `aload levelLocal; aload singleLocal; invokestatic getSmeltOutput; astore outLocal`.
                // Wait: verify `ji.label` (the `if (!isPresent)`) still has a valid FrameNode and leaves stack empty;
                // because `locals` at `targetStore` no longer needs `34=SingleRecipeInput, 35=Optional`,
                // we update any FrameNode between targetStore and afterCopyWithCount that mentions them?
                // Even cleaner: replace those two local slots' types with TOP in FrameNodes right after targetStore!
                InsnList rep = new InsnList();
                rep.add(new VarInsnNode(Opcodes.ALOAD, levelLocal));
                rep.add(new VarInsnNode(Opcodes.ALOAD, singleLocal));
                rep.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SA_OPT, "getSmeltOutput",
                        "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/world/item/ItemStack;",
                        false));
                rep.add(new VarInsnNode(Opcodes.ASTORE, outLocal));
                mn.instructions.insertBefore(ti, rep);

                AbstractInsnNode cur = ti;
                while (cur != targetStore) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                mn.instructions.remove(targetStore);
                // Replace any FrameNode entries referencing SingleRecipeInput or Optional in this method
                // with TOP? Only if a label is actually unreachable; better: emit clean local slot alignment by
                // keeping `aconst_null; astore 34; aconst_null; astore 35`? No, check the FrameNode at `bci 528` & `540`:
                // `528` and `540` are ONLY reached after `510` (if `outLocal` isEmpty)! And `bci 549` (after both branches)
                // merges them. We must clear `SingleRecipeInput` and `Optional` from those 2 FrameNodes so BasicVerifier
                // passes (setting them to `Opcodes.TOP` when locals 34/35 are never read again).
                int singleInputLocal = singleLocal + 1;
                int optLocal = singleLocal + 2;
                for (AbstractInsnNode f = mn.instructions.getFirst(); f != null; f = f.getNext()) {
                    if (f instanceof FrameNode fn && fn.local != null) {
                        for (int k = 0; k < fn.local.size(); k++) {
                            Object t = fn.local.get(k);
                            if ("net/minecraft/world/item/crafting/SingleRecipeInput".equals(t)
                                    || "java/util/Optional".equals(t)) {
                                fn.local.set(k, Opcodes.TOP);
                            }
                        }
                    }
                    if (afterCopyWithCount != null && f == afterCopyWithCount) break;
                }
                patchedSmelt = true;
                break;
            }
        }
        if (!patchedSmelt) {
            throw new IllegalStateException("Smelting lookup not found in ProBreakBlockAndSmeltProcedure.execute");
        }
    }

    // --- RefinedStorage ---

    private static void patchRsUpdateActiveStorageCount(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "updateActiveStorageCount", "()V");
        String predMethodName = null;
        String predMethodDesc = null;
        boolean found = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/util/Arrays".equals(mi.owner)
                    && "stream".equals(mi.name)) {
                AbstractInsnNode indyNode = nextReal(mi.getNext());
                AbstractInsnNode filterNode = indyNode != null ? nextReal(indyNode.getNext()) : null;
                AbstractInsnNode countNode = filterNode != null ? nextReal(filterNode.getNext()) : null;
                AbstractInsnNode l2iNode = countNode != null ? nextReal(countNode.getNext()) : null;
                if (indyNode instanceof InvokeDynamicInsnNode indy
                        && filterNode instanceof MethodInsnNode fmi && "filter".equals(fmi.name)
                        && countNode instanceof MethodInsnNode cmi && "count".equals(cmi.name)
                        && l2iNode != null && l2iNode.getOpcode() == Opcodes.L2I
                        && indy.bsmArgs.length >= 2 && indy.bsmArgs[1] instanceof Handle h) {
                    predMethodName = h.getName();
                    predMethodDesc = h.getDesc();
                    // Add static helper countActiveStorages([LStateTrackedStorage;)I
                    String elemOwner = h.getOwner();
                    String arrDesc = "[Lcom/refinedmods/refinedstorage/api/storage/StateTrackedStorage;";
                    String helperName = "oalgo$countActiveStorages";
                    MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                            helperName, "(" + arrDesc + ")I", null, null);
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEnd = new LabelNode();
                    hm.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    hm.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1)); // count
                    hm.instructions.add(new InsnNode(Opcodes.ICONST_0));
                    hm.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // i
                    hm.instructions.add(lLoop);
                    hm.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{arrDesc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    hm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hm.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
                    hm.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    hm.instructions.add(new InsnNode(Opcodes.AALOAD));
                    hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    hm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    int op = (h.getTag() == Opcodes.H_INVOKESTATIC) ? Opcodes.INVOKESTATIC
                            : (h.getTag() == Opcodes.H_INVOKEINTERFACE ? Opcodes.INVOKEINTERFACE : Opcodes.INVOKEVIRTUAL);
                    hm.instructions.add(new MethodInsnNode(op, elemOwner, predMethodName, predMethodDesc, op == Opcodes.INVOKEINTERFACE));
                    hm.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
                    hm.instructions.add(new IincInsnNode(1, 1));
                    hm.instructions.add(lNext);
                    hm.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{arrDesc, Opcodes.INTEGER, Opcodes.INTEGER, "com/refinedmods/refinedstorage/api/storage/StateTrackedStorage"}, 0, new Object[]{}));
                    hm.instructions.add(new IincInsnNode(2, 1));
                    hm.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                    hm.instructions.add(lEnd);
                    hm.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{arrDesc, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
                    hm.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    hm.instructions.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(hm);

                    mn.instructions.insertBefore(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, helperName, "(" + arrDesc + ")I", false));
                    mn.instructions.remove(mi);
                    mn.instructions.remove(indyNode);
                    mn.instructions.remove(filterNode);
                    mn.instructions.remove(countNode);
                    mn.instructions.remove(l2iNode);
                    found = true;
                    break;
                }
            }
        }
        if (!found) {
            throw new IllegalStateException("Arrays.stream(storages).filter().count() not found in " + cn.name + ".updateActiveStorageCount");
        }
    }

    // --- SFM ---

    private static void patchSfmTagMatcher(ClassNode cn) {
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if (!"testIdentifier".equals(mn.name) && !"testString".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && "java/lang/String".equals(mi.owner)
                        && "split".equals(mi.name)
                        && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)
                        && prevReal(mi.getPrevious()) instanceof LdcInsnNode ldc
                        && ldc.cst instanceof String pat) {
                    String hm = ":".equals(pat) ? "splitColon" : ("/".equals(pat) ? "splitSlash" : null);
                    if (hm != null) {
                        mn.instructions.remove(ldc);
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, SFM_OPT, hm, "(Ljava/lang/String;)[Ljava/lang/String;", false));
                        replaced++;
                    }
                }
                insn = next;
            }
        }
        if (replaced < 4) {
            throw new IllegalStateException("Expected >= 4 split sites in TagMatcher, got " + replaced);
        }
    }

    private static void patchSfmResourceIdentifier(ClassNode cn) {
        boolean patchedSplit = false;
        boolean patchedValidate = false;
        for (MethodNode mn : cn.methods) {
            if ("fromString".equals(mn.name)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                    AbstractInsnNode next = insn.getNext();
                    if (insn instanceof MethodInsnNode mi
                            && "java/lang/String".equals(mi.owner)
                            && "split".equals(mi.name)
                            && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)
                            && prevReal(mi.getPrevious()) instanceof LdcInsnNode ldc
                            && ":".equals(ldc.cst)) {
                        mn.instructions.remove(ldc);
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, SFM_OPT, "splitColon", "(Ljava/lang/String;)[Ljava/lang/String;", false));
                        patchedSplit = true;
                    }
                    insn = next;
                }
            } else if ("oalgo$s50ValidateRegex".equals(mn.name)
                    && "(Ljava/lang/String;)Ljava/util/regex/Pattern;".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SFM_OPT, "validateRegex", mn.desc, false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                patchedValidate = true;
            }
        }
        if (!patchedSplit || !patchedValidate) {
            throw new IllegalStateException("ResourceIdentifier patch failed: split=" + patchedSplit + " validate=" + patchedValidate);
        }
    }

    private static void patchSfmLabel(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "needsQuotes", "(Ljava/lang/String;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, SFM_OPT, "labelNeedsQuotes", "(Ljava/lang/String;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void patchSfmAstBuilder(ClassNode cn) {
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            if (!"visitResource".equals(mn.name) && !"visitString".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)) {
                    if ("replaceAll".equals(mi.name)
                            && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)
                            && prevReal(mi.getPrevious()) instanceof LdcInsnNode ldc2
                            && prevReal(ldc2.getPrevious()) instanceof LdcInsnNode ldc1
                            && ldc1.cst instanceof String pat && ldc2.cst instanceof String rep) {
                        if ("::".equals(pat) && ":*:".equals(rep)) {
                            mi.name = "replace";
                            mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                            patched++;
                        } else if (":$".equals(pat) && ":*".equals(rep)) {
                            mn.instructions.remove(ldc1);
                            mn.instructions.remove(ldc2);
                            mn.instructions.set(mi, new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, SFM_OPT, "replaceTrailingColon", "(Ljava/lang/String;)Ljava/lang/String;", false));
                            patched++;
                        } else if ("\\\\\"".equals(pat) && "\"".equals(rep)) {
                            ldc1.cst = "\\\"";
                            mi.name = "replace";
                            mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                            patched++;
                        }
                    } else if ("split".equals(mi.name)
                            && "(Ljava/lang/String;I)[Ljava/lang/String;".equals(mi.desc)) {
                        mn.instructions.set(mi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, SFM_OPT, "split", "(Ljava/lang/String;Ljava/lang/String;I)[Ljava/lang/String;", false));
                        patched++;
                    }
                }
                insn = next;
            }
        }
        if (patched < 4) {
            throw new IllegalStateException("Expected >= 4 ASTBuilder rewrites, got " + patched);
        }
    }

    private static void patchSfmRegexCache(ClassNode cn) {
        int patched = 0;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode mi
                        && "java/util/Map".equals(mi.owner)
                        && "computeIfAbsent".equals(mi.name)
                        && "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;".equals(mi.desc)) {
                    mn.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC,
                            SFM_OPT,
                            "cachedPredicate",
                            "(Ljava/util/Map;Ljava/lang/String;Ljava/util/function/Function;)Ljava/util/function/Predicate;",
                            false));
                    patched++;
                }
                insn = next;
            }
        }
        if (patched == 0) {
            throw new IllegalStateException("computeIfAbsent not found in RegexCache");
        }
    }

    private static void patchSfmOpenContainerTracker(ClassNode cn) {
        // 1. lambda$onOpenContainer$0: return new ConcurrentHashMap<>()
        MethodNode lam = reqMethod(cn, "lambda$onOpenContainer$0", null);
        boolean lamPatched = false;
        for (AbstractInsnNode insn = lam.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
            } else if (insn instanceof MethodInsnNode mi && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                lamPatched = true;
            }
        }
        if (!lamPatched) throw new IllegalStateException("HashMap not found in OpenContainerTracker.lambda$onOpenContainer$0");

        // 2. onCloseContainer: collapse 4 lookups (containsKey, get, get, remove) into single get + null check
        MethodNode close = reqMethod(cn, "onCloseContainer", "(Lnet/neoforged/neoforge/event/entity/player/PlayerContainerEvent$Close;)V");
        FieldInsnNode openField = null;
        for (AbstractInsnNode insn = close.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "OPEN_CONTAINERS".equals(fi.name)) {
                openField = fi;
                break;
            }
        }
        if (openField == null) throw new IllegalStateException("OPEN_CONTAINERS not found in onCloseContainer");
        // Emit clean helper `oalgo$close(BlockPos pos, ServerPlayer player)` and call it from openField
        MethodNode ch = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$close", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerPlayer;)V", null, null);
        LabelNode lEnd = new LabelNode();
        ch.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OPEN_CONTAINERS", "Ljava/util/Map;"));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ch.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        ch.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ch.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ch.instructions.add(new InsnNode(Opcodes.POP));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        ch.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        ch.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "OPEN_CONTAINERS", "Ljava/util/Map;"));
        ch.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ch.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        ch.instructions.add(new InsnNode(Opcodes.POP));
        ch.instructions.add(lEnd);
        ch.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/server/level/ServerPlayer", "java/util/Map"}, 0, new Object[]{}));
        ch.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ch);

        // Replace from openField up to final Return (excluding final Return & its LabelNode/FrameNode)
        AbstractInsnNode endLabel = null;
        for (AbstractInsnNode c = close.instructions.getLast(); c != null; c = c.getPrevious()) {
            if (c.getOpcode() == Opcodes.RETURN) {
                AbstractInsnNode p = c.getPrevious();
                while (p instanceof LineNumberNode || p instanceof FrameNode) p = p.getPrevious();
                endLabel = p;
                break;
            }
        }
        if (!(endLabel instanceof LabelNode)) throw new IllegalStateException("End label not found in onCloseContainer");
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 2));
        call.add(new FieldInsnNode(Opcodes.GETFIELD, "ca/teamdman/sfm/common/containermenu/ManagerContainerMenu",
                "MANAGER_POSITION", "Lnet/minecraft/core/BlockPos;"));
        call.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$close",
                "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/server/level/ServerPlayer;)V", false));
        close.instructions.insertBefore(openField, call);
        AbstractInsnNode cur = openField;
        while (cur != endLabel) {
            AbstractInsnNode nxt = cur.getNext();
            close.instructions.remove(cur);
            cur = nxt;
        }
    }

    // --- compactmachines ---

    private static void patchCmRoomUpgradeHandlers(ClassNode cn) {
        // 1. doRoomUpgradeLoop: allRooms().collect(toUnmodifiableSet()) -> allRooms().toList() (cast to List)
        MethodNode loop = reqMethod(cn, "doRoomUpgradeLoop", null);
        boolean patchedLoop = false;
        for (AbstractInsnNode insn = loop.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/util/stream/Collectors".equals(mi.owner)
                    && "toUnmodifiableSet".equals(mi.name)) {
                AbstractInsnNode collect = nextReal(mi.getNext());
                AbstractInsnNode cast = collect != null ? nextReal(collect.getNext()) : null;
                if (collect instanceof MethodInsnNode cmi && "collect".equals(cmi.name)
                        && cast instanceof TypeInsnNode cti && cti.getOpcode() == Opcodes.CHECKCAST) {
                    loop.instructions.remove(mi);
                    loop.instructions.set(collect, new MethodInsnNode(
                            Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;", true));
                    cti.desc = "java/util/List";
                    // Rewrite `Set.iterator()` right after store to `List.iterator()`
                    for (AbstractInsnNode p = cti.getNext(); p != null; p = p.getNext()) {
                        if (p instanceof MethodInsnNode itm
                                && "java/util/Set".equals(itm.owner)
                                && "iterator".equals(itm.name)) {
                            itm.owner = "java/util/List";
                            break;
                        }
                    }
                    // Update any FrameNode that held java/util/Set at slot 3 -> java/util/List
                    for (AbstractInsnNode p = cti.getNext(); p != null; p = p.getNext()) {
                        if (p instanceof FrameNode fn && fn.local != null && fn.local.size() > 3
                                && "java/util/Set".equals(fn.local.get(3))) {
                            fn.local.set(3, "java/util/List");
                        }
                    }
                    patchedLoop = true;
                    break;
                }
            }
        }
        if (!patchedLoop) throw new IllegalStateException("toUnmodifiableSet not found in doRoomUpgradeLoop");

        // 2. handleBasicEvent: items().map().filter().collect(toUnmodifiableSet()) -> OalgoCmOpt.collectUpgradeIds(items())
        MethodNode basic = reqMethod(cn, "handleBasicEvent", null);
        boolean patchedBasic = false;
        for (AbstractInsnNode insn = basic.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "items".equals(mi.name)
                    && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                AbstractInsnNode endCast = null;
                for (AbstractInsnNode p = mi.getNext(); p != null; p = p.getNext()) {
                    if (p instanceof TypeInsnNode cti && cti.getOpcode() == Opcodes.CHECKCAST && "java/util/Set".equals(cti.desc)) {
                        endCast = cti;
                        break;
                    }
                }
                if (endCast == null) continue;
                basic.instructions.insert(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, CM_OPT, "collectUpgradeIds",
                        "(Ljava/util/stream/Stream;)Ljava/util/Set;", false));
                AbstractInsnNode cur = mi.getNext().getNext();
                while (cur != endCast) {
                    AbstractInsnNode nxt = cur.getNext();
                    basic.instructions.remove(cur);
                    cur = nxt;
                }
                basic.instructions.remove(endCast);
                patchedBasic = true;
                break;
            }
        }
        if (!patchedBasic) throw new IllegalStateException("items stream pipeline not found in handleBasicEvent");
    }

    private static void patchCmMemoryGraph(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "nodes", "()Ljava/util/stream/Stream;");
        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "parallelStream".equals(mi.name)
                    && "()Ljava/util/stream/Stream;".equals(mi.desc)) {
                mi.name = "stream";
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("parallelStream not found in MemoryGraph.nodes()");
    }

    private static void patchCmRoomCodeGenerator(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "generateRoomId", "()Ljava/lang/String;");
        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/String".equals(mi.owner)
                    && "replaceAll".equals(mi.name)
                    && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)
                    && prevReal(mi.getPrevious()) instanceof LdcInsnNode ldc2
                    && prevReal(ldc2.getPrevious()) instanceof LdcInsnNode ldc1) {
                mn.instructions.remove(ldc1);
                mn.instructions.remove(ldc2);
                mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, CM_OPT, "formatRoomId", "(Ljava/lang/String;)Ljava/lang/String;", false));
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("replaceAll not found in RoomCodeGenerator.generateRoomId");
    }

    // --- StorageNetwork ---

    private static void patchSnCacheModName(ClassNode cn) {
        MethodNode cl = reqMethod(cn, "<clinit>", "()V");
        boolean clPatched = false;
        for (AbstractInsnNode insn = cl.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/HashMap".equals(ti.desc)) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
            } else if (insn instanceof MethodInsnNode mi && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name)) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
            } else if (insn instanceof MethodInsnNode mi && "java/util/Collections".equals(mi.owner) && "synchronizedMap".equals(mi.name)) {
                cl.instructions.remove(mi);
                clPatched = true;
                break;
            }
        }
        if (!clPatched) throw new IllegalStateException("synchronizedMap(HashMap) not found in CacheModName.<clinit>");

        // Single lock-free get + null check in getModNameForItem
        MethodNode gm = reqMethod(cn, "getModNameForItem", "(Lnet/minecraft/world/item/Item;)Ljava/lang/String;");
        gm.instructions.clear();
        gm.tryCatchBlocks.clear();
        gm.localVariables = null;
        LabelNode lMiss = new LabelNode();
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ITEM_TO_MOD_NAME", "Ljava/util/Map;"));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        gm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        gm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gm.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gm.instructions.add(new InsnNode(Opcodes.ARETURN));
        gm.instructions.add(lMiss);
        gm.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/Item", "java/lang/String"}, 0, new Object[]{}));
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        gm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getNamespace", "()Ljava/lang/String;", false));
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/Locale", "ENGLISH", "Ljava/util/Locale;"));
        gm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "toLowerCase", "(Ljava/util/Locale;)Ljava/lang/String;", false));
        gm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        gm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ITEM_TO_MOD_NAME", "Ljava/util/Map;"));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        gm.instructions.add(new InsnNode(Opcodes.POP));
        gm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        gm.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    // --- Sophisticated ---

    private static void patchSophSearchScreen(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "updateSearchFilter", "(Ljava/lang/String;)V");
        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/String".equals(mi.owner)
                    && "split".equals(mi.name)
                    && "(Ljava/lang/String;)[Ljava/lang/String;".equals(mi.desc)
                    && prevReal(mi.getPrevious()) instanceof LdcInsnNode ldc
                    && " ".equals(ldc.cst)) {
                mn.instructions.remove(ldc);
                mn.instructions.set(mi, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, SOPH_OPT, "splitSpace", "(Ljava/lang/String;)[Ljava/lang/String;", false));
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("split(\" \") not found in StorageScreenBase.updateSearchFilter");
    }

    private static void patchSophSubtypeSanitize(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "sanitize", "(Ljava/lang/String;)Ljava/lang/String;");
        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/String".equals(mi.owner)
                    && "replaceAll".equals(mi.name)
                    && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(mi.desc)) {
                mi.name = "replace";
                mi.desc = "(Ljava/lang/CharSequence;Ljava/lang/CharSequence;)Ljava/lang/String;";
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("replaceAll not found in PropertyBasedSubtypeInterpreter.sanitize");
    }

    // --- Shared exact-frame debug guard ---

    private static void guardDebugCalls(ClassNode cn, String loggerOwner, String loggerDesc, boolean sfmExternalLogger) {
        int totalPatched = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            List<int[]> dummy = null;
            List<AbstractInsnNode[]> sites = new ArrayList<>();
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && loggerDesc.equals(fi.desc)
                        && (sfmExternalLogger ? "ca/teamdman/sfm/SFM".equals(fi.owner) : cn.name.equals(fi.owner))) {
                    // Collect real jump/handler targets so we never jump across a control-flow merge
                    // Find matching Logger.debug(...) before any branch/frame/store
                    AbstractInsnNode cur = fi.getNext();
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode mi
                                && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                                && loggerOwner.equals(mi.owner)
                                && "debug".equals(mi.name)) {
                            sites.add(new AbstractInsnNode[]{fi, mi});
                            break;
                        }
                        if (cur instanceof JumpInsnNode || cur instanceof FrameNode
                                || cur instanceof TableSwitchInsnNode || cur instanceof LookupSwitchInsnNode) {
                            break;
                        }
                        if (cur.getOpcode() >= Opcodes.ISTORE && cur.getOpcode() <= Opcodes.ASTORE) {
                            break;
                        }
                        cur = cur.getNext();
                    }
                }
            }
            if (sites.isEmpty()) continue;

            // Compute exact F_NEW locals at each site's start (we assume stack is empty right before GETSTATIC LOGGER)
            Map<AbstractInsnNode, Object[]> exactLocalsMap = computeExactLocalsAtTargets(cn, mn, sites);

            // Insert guards in reverse order
            for (int s = sites.size() - 1; s >= 0; s--) {
                FieldInsnNode start = (FieldInsnNode) sites.get(s)[0];
                MethodInsnNode end = (MethodInsnNode) sites.get(s)[1];

                // Already guarded?
                AbstractInsnNode prev = prevReal(start.getPrevious());
                if (prev instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    AbstractInsnNode pp = prevReal(j.getPrevious());
                    if (pp instanceof MethodInsnNode pm && "isDebugEnabled".equals(pm.name)) {
                        continue;
                    }
                }

                // Reuse existing LabelNode + FrameNode right after end if present
                LabelNode existingLabel = null;
                AbstractInsnNode probe = end.getNext();
                while (probe instanceof LineNumberNode) probe = probe.getNext();
                if (probe instanceof LabelNode ln) {
                    AbstractInsnNode afterLn = ln.getNext();
                    while (afterLn instanceof LineNumberNode) afterLn = afterLn.getNext();
                    if (afterLn instanceof FrameNode) {
                        existingLabel = ln;
                    }
                }

                LabelNode skip = existingLabel != null ? existingLabel : new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new FieldInsnNode(Opcodes.GETSTATIC, start.owner, start.name, start.desc));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, loggerOwner, "isDebugEnabled", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, skip));
                mn.instructions.insertBefore(start, guard);

                if (existingLabel == null) {
                    Object[] locals = exactLocalsMap.get(start);
                    if (locals == null) {
                        throw new IllegalStateException("Could not compute exact F_NEW locals in " + cn.name + "." + mn.name + mn.desc);
                    }
                    InsnList after = new InsnList();
                    after.add(skip);
                    after.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                    mn.instructions.insert(end, after);
                }
                totalPatched++;
            }
        }
        if (totalPatched == 0) {
            throw new IllegalStateException("No unguarded debug calls found in " + cn.name);
        }
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    /**
     * Exact single-pass F_NEW local type tracker from method entry / last expanded FrameNode.
     * Supports standard JVM producer/store sequences; verified afterwards by CheckClassAdapter + BasicVerifier + JDK 25 -Xverify:all.
     */
    private static Map<AbstractInsnNode, Object[]> computeExactLocalsAtTargets(ClassNode cn, MethodNode mn, List<AbstractInsnNode[]> sites) {
        Set<AbstractInsnNode> targets = new HashSet<>();
        for (AbstractInsnNode[] pair : sites) targets.add(pair[0]);
        Map<AbstractInsnNode, Object[]> result = new HashMap<>();

        List<Object> locals = new ArrayList<>();
        if ((mn.access & Opcodes.ACC_STATIC) == 0) {
            locals.add(cn.name);
        }
        for (Type arg : Type.getArgumentTypes(mn.desc)) {
            addSlot(locals, typeToFrameItem(arg));
        }
        List<Object> stack = new ArrayList<>();

        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (targets.contains(insn)) {
                if (!stack.isEmpty()) {
                    throw new IllegalStateException("Non-empty stack at Logger.debug in " + cn.name + "." + mn.name + mn.desc + ": " + stack);
                }
                result.put(insn, compactFrameLocals(locals));
            }
            if (insn instanceof FrameNode fn && fn.type == Opcodes.F_NEW) {
                locals.clear();
                if (fn.local != null) {
                    for (Object o : fn.local) addSlot(locals, o);
                }
                stack.clear();
                if (fn.stack != null) {
                    for (Object o : fn.stack) addSlot(stack, o);
                }
                continue;
            }
            simulateInsn(insn, locals, stack);
        }
        return result;
    }

    private static boolean isWide(Object o) {
        return o == Opcodes.LONG || o == Opcodes.DOUBLE;
    }

    private static void addSlot(List<Object> slots, Object item) {
        slots.add(item);
        if (isWide(item)) slots.add(Opcodes.TOP);
    }

    private static Object[] compactFrameLocals(List<Object> locals) {
        int end = locals.size();
        while (end > 0 && locals.get(end - 1) == Opcodes.TOP) end--;
        List<Object> out = new ArrayList<>();
        for (int i = 0; i < end; i++) {
            Object o = locals.get(i);
            out.add(o);
            if (isWide(o) && i + 1 < end && locals.get(i + 1) == Opcodes.TOP) {
                i++;
            }
        }
        return out.toArray();
    }

    private static Object typeToFrameItem(Type t) {
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.OBJECT -> t.getInternalName();
            case Type.ARRAY -> t.getDescriptor();
            default -> Opcodes.TOP;
        };
    }

    private static Object getLocal(List<Object> locals, int idx) {
        return idx < locals.size() ? locals.get(idx) : Opcodes.TOP;
    }

    private static void setLocal(List<Object> locals, int idx, Object val) {
        int need = isWide(val) ? idx + 2 : idx + 1;
        while (locals.size() < need) locals.add(Opcodes.TOP);
        // Clear overlapping wide slot before
        if (idx > 0 && isWide(locals.get(idx - 1))) locals.set(idx - 1, Opcodes.TOP);
        locals.set(idx, val);
        if (isWide(val)) locals.set(idx + 1, Opcodes.TOP);
    }

    private static Object pop1(List<Object> s) {
        return s.isEmpty() ? Opcodes.TOP : s.remove(s.size() - 1);
    }

    private static void popN(List<Object> s, int n) {
        for (int i = 0; i < n && !s.isEmpty(); i++) s.remove(s.size() - 1);
    }

    private static void push(List<Object> s, Object o) {
        addSlot(s, o);
    }

    private static void simulateInsn(AbstractInsnNode insn, List<Object> l, List<Object> s) {
        int op = insn.getOpcode();
        if (op < 0) return;
        switch (op) {
            case Opcodes.NOP, Opcodes.IINC, Opcodes.GOTO, Opcodes.RETURN -> {}
            case Opcodes.ACONST_NULL -> push(s, Opcodes.NULL);
            case Opcodes.ICONST_M1, Opcodes.ICONST_0, Opcodes.ICONST_1, Opcodes.ICONST_2,
                 Opcodes.ICONST_3, Opcodes.ICONST_4, Opcodes.ICONST_5, Opcodes.BIPUSH, Opcodes.SIPUSH -> push(s, Opcodes.INTEGER);
            case Opcodes.LCONST_0, Opcodes.LCONST_1 -> push(s, Opcodes.LONG);
            case Opcodes.FCONST_0, Opcodes.FCONST_1, Opcodes.FCONST_2 -> push(s, Opcodes.FLOAT);
            case Opcodes.DCONST_0, Opcodes.DCONST_1 -> push(s, Opcodes.DOUBLE);
            case Opcodes.LDC -> {
                Object c = ((LdcInsnNode) insn).cst;
                if (c instanceof Integer) push(s, Opcodes.INTEGER);
                else if (c instanceof Float) push(s, Opcodes.FLOAT);
                else if (c instanceof Long) push(s, Opcodes.LONG);
                else if (c instanceof Double) push(s, Opcodes.DOUBLE);
                else if (c instanceof String) push(s, "java/lang/String");
                else if (c instanceof Type) push(s, "java/lang/Class");
                else push(s, "java/lang/Object");
            }
            case Opcodes.ILOAD, Opcodes.LLOAD, Opcodes.FLOAD, Opcodes.DLOAD, Opcodes.ALOAD ->
                push(s, getLocal(l, ((VarInsnNode) insn).var));
            case Opcodes.ISTORE, Opcodes.LSTORE, Opcodes.FSTORE, Opcodes.DSTORE, Opcodes.ASTORE -> {
                Object v = pop1(s);
                if (isWide(popPeekTop(v, s))) { /* handled below */ }
                if (op == Opcodes.LSTORE || op == Opcodes.DSTORE) {
                    if (v == Opcodes.TOP) v = pop1(s);
                }
                setLocal(l, ((VarInsnNode) insn).var, v);
            }
            case Opcodes.POP -> pop1(s);
            case Opcodes.POP2 -> popN(s, 2);
            case Opcodes.DUP -> {
                Object t = pop1(s);
                s.add(t);
                s.add(t);
            }
            case Opcodes.DUP_X1 -> {
                Object v1 = pop1(s), v2 = pop1(s);
                s.add(v1); s.add(v2); s.add(v1);
            }
            case Opcodes.DUP_X2 -> {
                Object v1 = pop1(s), v2 = pop1(s), v3 = pop1(s);
                s.add(v1); s.add(v3); s.add(v2); s.add(v1);
            }
            case Opcodes.DUP2 -> {
                Object v1 = pop1(s), v2 = pop1(s);
                s.add(v2); s.add(v1); s.add(v2); s.add(v1);
            }
            case Opcodes.DUP2_X1 -> {
                Object v1 = pop1(s), v2 = pop1(s), v3 = pop1(s);
                s.add(v2); s.add(v1); s.add(v3); s.add(v2); s.add(v1);
            }
            case Opcodes.SWAP -> {
                Object v1 = pop1(s), v2 = pop1(s);
                s.add(v1); s.add(v2);
            }
            case Opcodes.IALOAD, Opcodes.BALOAD, Opcodes.CALOAD, Opcodes.SALOAD -> { popN(s, 2); push(s, Opcodes.INTEGER); }
            case Opcodes.LALOAD -> { popN(s, 2); push(s, Opcodes.LONG); }
            case Opcodes.FALOAD -> { popN(s, 2); push(s, Opcodes.FLOAT); }
            case Opcodes.DALOAD -> { popN(s, 2); push(s, Opcodes.DOUBLE); }
            case Opcodes.AALOAD -> {
                pop1(s);
                Object arr = pop1(s);
                if (arr instanceof String ad && ad.startsWith("[")) {
                    push(s, typeToFrameItem(Type.getType(ad.substring(1))));
                } else {
                    push(s, "java/lang/Object");
                }
            }
            case Opcodes.IASTORE, Opcodes.BASTORE, Opcodes.CASTORE, Opcodes.SASTORE, Opcodes.FASTORE, Opcodes.AASTORE -> popN(s, 3);
            case Opcodes.LASTORE, Opcodes.DASTORE -> popN(s, 4);
            case Opcodes.IADD, Opcodes.ISUB, Opcodes.IMUL, Opcodes.IDIV, Opcodes.IREM,
                 Opcodes.ISHL, Opcodes.ISHR, Opcodes.IUSHR, Opcodes.IAND, Opcodes.IOR, Opcodes.IXOR -> { popN(s, 2); push(s, Opcodes.INTEGER); }
            case Opcodes.LADD, Opcodes.LSUB, Opcodes.LMUL, Opcodes.LDIV, Opcodes.LREM,
                 Opcodes.LAND, Opcodes.LOR, Opcodes.LXOR -> { popN(s, 4); push(s, Opcodes.LONG); }
            case Opcodes.LSHL, Opcodes.LSHR, Opcodes.LUSHR -> { popN(s, 3); push(s, Opcodes.LONG); }
            case Opcodes.FADD, Opcodes.FSUB, Opcodes.FMUL, Opcodes.FDIV, Opcodes.FREM -> { popN(s, 2); push(s, Opcodes.FLOAT); }
            case Opcodes.DADD, Opcodes.DSUB, Opcodes.DMUL, Opcodes.DDIV, Opcodes.DREM -> { popN(s, 4); push(s, Opcodes.DOUBLE); }
            case Opcodes.INEG, Opcodes.F2I, Opcodes.I2B, Opcodes.I2C, Opcodes.I2S -> { pop1(s); push(s, Opcodes.INTEGER); }
            case Opcodes.LNEG -> { popN(s, 2); push(s, Opcodes.LONG); }
            case Opcodes.FNEG, Opcodes.I2F -> { pop1(s); push(s, Opcodes.FLOAT); }
            case Opcodes.DNEG -> { popN(s, 2); push(s, Opcodes.DOUBLE); }
            case Opcodes.I2L, Opcodes.F2L -> { pop1(s); push(s, Opcodes.LONG); }
            case Opcodes.I2D, Opcodes.F2D -> { pop1(s); push(s, Opcodes.DOUBLE); }
            case Opcodes.L2I, Opcodes.D2I -> { popN(s, 2); push(s, Opcodes.INTEGER); }
            case Opcodes.L2F, Opcodes.D2F -> { popN(s, 2); push(s, Opcodes.FLOAT); }
            case Opcodes.L2D -> { popN(s, 2); push(s, Opcodes.DOUBLE); }
            case Opcodes.D2L -> { popN(s, 2); push(s, Opcodes.LONG); }
            case Opcodes.LCMP, Opcodes.DCMPL, Opcodes.DCMPG -> { popN(s, 4); push(s, Opcodes.INTEGER); }
            case Opcodes.FCMPL, Opcodes.FCMPG -> { popN(s, 2); push(s, Opcodes.INTEGER); }
            case Opcodes.IFEQ, Opcodes.IFNE, Opcodes.IFLT, Opcodes.IFGE, Opcodes.IFGT, Opcodes.IFLE,
                 Opcodes.IFNULL, Opcodes.IFNONNULL, Opcodes.TABLESWITCH, Opcodes.LOOKUPSWITCH,
                 Opcodes.IRETURN, Opcodes.FRETURN, Opcodes.ARETURN, Opcodes.ATHROW,
                 Opcodes.MONITORENTER, Opcodes.MONITOREXIT -> pop1(s);
            case Opcodes.LRETURN, Opcodes.DRETURN -> popN(s, 2);
            case Opcodes.IF_ICMPEQ, Opcodes.IF_ICMPNE, Opcodes.IF_ICMPLT, Opcodes.IF_ICMPGE,
                 Opcodes.IF_ICMPGT, Opcodes.IF_ICMPLE, Opcodes.IF_ACMPEQ, Opcodes.IF_ACMPNE -> popN(s, 2);
            case Opcodes.GETSTATIC -> push(s, typeToFrameItem(Type.getType(((FieldInsnNode) insn).desc)));
            case Opcodes.PUTSTATIC -> popN(s, Type.getType(((FieldInsnNode) insn).desc).getSize());
            case Opcodes.GETFIELD -> { pop1(s); push(s, typeToFrameItem(Type.getType(((FieldInsnNode) insn).desc))); }
            case Opcodes.PUTFIELD -> popN(s, 1 + Type.getType(((FieldInsnNode) insn).desc).getSize());
            case Opcodes.INVOKEVIRTUAL, Opcodes.INVOKESPECIAL, Opcodes.INVOKESTATIC, Opcodes.INVOKEINTERFACE -> {
                MethodInsnNode mi = (MethodInsnNode) insn;
                int popSlots = (op == Opcodes.INVOKESTATIC ? 0 : 1);
                for (Type a : Type.getArgumentTypes(mi.desc)) popSlots += a.getSize();
                popN(s, popSlots);
                Type ret = Type.getReturnType(mi.desc);
                if (ret.getSort() != Type.VOID) push(s, typeToFrameItem(ret));
            }
            case Opcodes.INVOKEDYNAMIC -> {
                InvokeDynamicInsnNode indy = (InvokeDynamicInsnNode) insn;
                int popSlots = 0;
                for (Type a : Type.getArgumentTypes(indy.desc)) popSlots += a.getSize();
                popN(s, popSlots);
                Type ret = Type.getReturnType(indy.desc);
                if (ret.getSort() != Type.VOID) push(s, typeToFrameItem(ret));
            }
            case Opcodes.NEW -> push(s, ((TypeInsnNode) insn).desc);
            case Opcodes.NEWARRAY -> {
                pop1(s);
                int at = ((IntInsnNode) insn).operand;
                String d = switch (at) {
                    case Opcodes.T_BOOLEAN -> "[Z";
                    case Opcodes.T_CHAR -> "[C";
                    case Opcodes.T_FLOAT -> "[F";
                    case Opcodes.T_DOUBLE -> "[D";
                    case Opcodes.T_BYTE -> "[B";
                    case Opcodes.T_SHORT -> "[S";
                    case Opcodes.T_INT -> "[I";
                    case Opcodes.T_LONG -> "[J";
                    default -> "[Ljava/lang/Object;";
                };
                push(s, d);
            }
            case Opcodes.ANEWARRAY -> {
                pop1(s);
                String d = ((TypeInsnNode) insn).desc;
                push(s, d.startsWith("[") ? "[" + d : "[L" + d + ";");
            }
            case Opcodes.ARRAYLENGTH, Opcodes.INSTANCEOF -> { pop1(s); push(s, Opcodes.INTEGER); }
            case Opcodes.CHECKCAST -> {
                pop1(s);
                String d = ((TypeInsnNode) insn).desc;
                push(s, d);
            }
            case Opcodes.MULTIANEWARRAY -> {
                MultiANewArrayInsnNode ma = (MultiANewArrayInsnNode) insn;
                popN(s, ma.dims);
                push(s, ma.desc);
            }
            default -> {}
        }
    }

    private static Object popPeekTop(Object v, List<Object> s) {
        return v;
    }
}
"""


def _compile_helper(
    javac: str, td: Path, name: str, stubs: dict[str, str], src_rel: str, src_code: str
) -> bytes:
    stubs_dir = td / f"{name}_stubs"
    stubs_out = td / f"{name}_stubs_out"
    helper_out = td / f"{name}_out"
    for d in (stubs_dir, stubs_out, helper_out):
        d.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, code in stubs.items():
        p = stubs_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.strip() + "\n", encoding="utf-8")
        stub_files.append(str(p))
    subprocess.run(
        [javac, "--release", "25", "-g:none", "-d", str(stubs_out), *stub_files],
        check=True,
    )
    hsrc = td / f"{name}_src" / src_rel
    hsrc.parent.mkdir(parents=True, exist_ok=True)
    hsrc.write_text(src_code.strip() + "\n", encoding="utf-8")
    subprocess.run(
        [javac, "--release", "25", "-g:none", "-cp", str(stubs_out), "-d", str(helper_out), str(hsrc)],
        check=True,
    )
    out_cls = src_rel.replace(".java", ".class")
    return (helper_out / out_cls).read_bytes()


def _has_marker_method(jar_path: Path, entry: str, marker: str) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if entry not in zf.namelist():
            return False
        data = zf.read(entry)
    return marker.encode("utf-8") in data


def _is_jar_patched(jar_path: Path) -> bool:
    name = jar_path.name
    if name == JAR_SA:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
        return MARKER_SA in names and all(d not in names for d in SA_DROP_ENTRIES)
    if name == JAR_RS:
        return _has_marker_method(jar_path, MARKER_RS_CLS, MARKER_RS_METHOD)
    if name == JAR_SFM:
        return _has_marker_method(jar_path, MARKER_SFM_CLS, MARKER_SFM_METHOD)
    if name == JAR_CM:
        return _has_marker_method(jar_path, MARKER_CM_CLS, MARKER_CM_METHOD)
    if name == JAR_SN:
        return _has_marker_method(jar_path, MARKER_SN_CLS, MARKER_SN_METHOD)
    if name == JAR_SOPH:
        return _has_marker_method(jar_path, MARKER_SOPH_CLS, MARKER_SOPH_METHOD)
    raise ValueError(f"Unexpected JAR: {name}")


def _run_asm(java_bin: str, cp_run: str, td: Path, tag: str, task: str, raw: bytes) -> bytes:
    in_f = td / f"{tag}_in.class"
    out_f = td / f"{tag}_out.class"
    in_f.write_bytes(raw)
    res = subprocess.run(
        [java_bin, "-cp", cp_run, "OptStorageSfmPatcher", task, str(in_f), str(out_f)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM task {task} ({tag}) failed:\n{res.stdout}")
    return out_f.read_bytes()


def _rewrite_jar(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
    drops: set[str] | None = None,
) -> None:
    drops = drops or set()
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            written: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn) or fn in drops:
                    continue
                if fn in written:
                    raise ValueError(f"Duplicate entry in {jar_path.name}: {fn}")
                if fn in replacements:
                    data = replacements[fn]
                    dt = FIXED_DT
                elif fn in additions:
                    data = additions[fn]
                    dt = FIXED_DT
                else:
                    data = zin.read(fn)
                    dt = info.date_time
                ni = zipfile.ZipInfo(fn, date_time=dt)
                ni.external_attr = info.external_attr
                ni.internal_attr = info.internal_attr
                ni.create_system = info.create_system
                ni.comment = info.comment
                ni.extra = b"" if (fn in replacements or fn in additions) else info.extra
                if info.is_dir() or (fn.startswith("META-INF/jarjar/") and fn.endswith(".jar")) or info.compress_type == zipfile.ZIP_STORED:
                    ni.compress_type = zipfile.ZIP_STORED
                else:
                    ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, data, compress_type=ni.compress_type)
                written.add(fn)
            for fn, data in sorted(additions.items()):
                if fn in written:
                    continue
                ni = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                ni.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(ni, data, compress_type=zipfile.ZIP_DEFLATED)
                written.add(fn)
        verify_zip_integrity(tmp)
        with zipfile.ZipFile(tmp, "r") as zchk:
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise RuntimeError(f"Inner jar not ZIP_STORED: {info.filename}")
        os.replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def _rewrite_inner_jar(inner_bytes: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(inner_bytes), "r") as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        for info in zin.infolist():
            fn = info.filename
            if is_signature_entry(fn):
                continue
            data = replacements.get(fn)
            dt = FIXED_DT if data is not None else info.date_time
            if data is None:
                data = zin.read(fn)
            ni = zipfile.ZipInfo(fn, date_time=dt)
            ni.external_attr = info.external_attr
            ni.create_system = info.create_system
            ni.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
            zout.writestr(ni, data, compress_type=ni.compress_type)
    out = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt inner jar: {bad}")
    return out


def _apply_jar(jar_path: Path, javac: str, java_bin: str, cp_run: str, td: Path) -> None:
    name = jar_path.name
    with zipfile.ZipFile(jar_path, "r") as zf:
        repl: dict[str, bytes] = {}
        adds: dict[str, bytes] = {}
        drops: set[str] = set()

        if name == JAR_SA:
            adds[MARKER_SA] = _compile_helper(
                javac, td, "sa", SA_STUBS,
                "com/quantum/quantum_quarry/OalgoStorageAddonsOpt.java", SA_HELPER_JAVA,
            )
            tasks = [
                ("sa_quarry", "com/quantum/quantum_quarry/block/entity/QuarryBlockEntity.class", "sa_quarry"),
                ("sa_findcore", "com/quantum/quantum_quarry/procedures/FindCore.class", "sa_findcore"),
                ("sa_lava", "net/mamaemdl/mlg/block/entity/LavaGeneratorBlockBlockEntity.class", "sa_tx_dir"),
                ("sa_drop", "net/mcreator/simplequarries/procedures/ProBreakBlockAndDropProcedure.class", "sa_tx_only"),
                ("sa_smelt", "net/mcreator/simplequarries/procedures/ProBreakBlockAndSmeltProcedure.class", "sa_smelt"),
            ]
            for tag, entry, task in tasks:
                repl[entry] = _run_asm(java_bin, cp_run, td, tag, task, zf.read(entry))
            drops = set(SA_DROP_ENTRIES)

        elif name == JAR_RS:
            tasks = [
                ("rs_atp", "com/refinedmods/refinedstorage/api/autocrafting/task/AbstractTaskPattern.class", "rs_guard_debug"),
                ("rs_etp", "com/refinedmods/refinedstorage/api/autocrafting/task/ExternalTaskPattern.class", "rs_guard_debug"),
                ("rs_itp", "com/refinedmods/refinedstorage/api/autocrafting/task/InternalTaskPattern.class", "rs_guard_debug"),
                ("rs_ti", "com/refinedmods/refinedstorage/api/autocrafting/task/TaskImpl.class", "rs_task_impl"),
                ("rs_asc", "com/refinedmods/refinedstorage/api/network/impl/node/AbstractStorageContainerNetworkNode.class", "rs_asc"),
                ("rs_sm", "com/refinedmods/refinedstorage/common/support/SchedulingModeContainer.class", "rs_sched_rng"),
            ]
            for tag, entry, task in tasks:
                repl[entry] = _run_asm(java_bin, cp_run, td, tag, task, zf.read(entry))

        elif name == JAR_SFM:
            repl[MARKER_SFM_CLS] = _compile_helper(
                javac, td, "sfm", SFM_STUBS,
                "ca/teamdman/sfm/OalgoSfmFast.java", SFM_HELPER_JAVA,
            )
            tasks = [
                ("sfm_tag", "ca/teamdman/sfml/ast/TagMatcher.class", "sfm_tag"),
                ("sfm_rid", "ca/teamdman/sfml/ast/ResourceIdentifier.class", "sfm_rid"),
                ("sfm_lbl", "ca/teamdman/sfml/ast/Label.class", "sfm_label"),
                ("sfm_ast", "ca/teamdman/sfml/ast/ASTBuilder.class", "sfm_ast"),
                ("sfm_rc", "ca/teamdman/sfm/common/program/RegexCache.class", "sfm_regexcache"),
                ("sfm_oct", "ca/teamdman/sfm/common/handler/OpenContainerTracker.class", "sfm_open_tracker"),
                ("sfm_mbe", "ca/teamdman/sfm/common/blockentity/ManagerBlockEntity.class", "sfm_mbe"),
            ]
            for tag, entry, task in tasks:
                repl[entry] = _run_asm(java_bin, cp_run, td, tag, task, zf.read(entry))

        elif name == JAR_CM:
            adds["dev/compactmods/machines/room/upgrade/OalgoCmOpt.class"] = _compile_helper(
                javac, td, "cm", CM_STUBS,
                "dev/compactmods/machines/room/upgrade/OalgoCmOpt.java", CM_HELPER_JAVA,
            )
            repl[MARKER_CM_CLS] = _run_asm(java_bin, cp_run, td, "cm_up", "cm_upgrades", zf.read(MARKER_CM_CLS))
            repl["dev/compactmods/machines/room/RoomCodeGenerator.class"] = _run_asm(
                java_bin, cp_run, td, "cm_rc", "cm_room_code", zf.read("dev/compactmods/machines/room/RoomCodeGenerator.class")
            )
            feather_entry = "META-INF/jarjar/feather-0.1.8.jar"
            with zipfile.ZipFile(io.BytesIO(zf.read(feather_entry)), "r") as fz:
                mg_entry = "dev/compactmods/feather/MemoryGraph.class"
                mg_new = _run_asm(java_bin, cp_run, td, "cm_mg", "cm_feather_graph", fz.read(mg_entry))
            repl[feather_entry] = _rewrite_inner_jar(zf.read(feather_entry), {mg_entry: mg_new})

        elif name == JAR_SN:
            tasks = [
                ("sn_cie", "com/lothrazar/storagenetwork/api/capabilities/CapabilityImportExportDefault.class", "sn_cie"),
                ("sn_cmn", "com/lothrazar/storagenetwork/api/util/CacheModName.class", "sn_cache_mod"),
            ]
            for tag, entry, task in tasks:
                repl[entry] = _run_asm(java_bin, cp_run, td, tag, task, zf.read(entry))

        elif name == JAR_SOPH:
            repl["net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt.class"] = _compile_helper(
                javac, td, "soph", SOPH_STUBS,
                "net/p3pp3rf1y/sophisticatedcore/OalgoSophisticatedOpt.java", SOPH_HELPER_JAVA,
            )
            tasks = [
                ("soph_ctrl", "net/p3pp3rf1y/sophisticatedcore/controller/ControllerBlockEntityBase.class", "soph_controller"),
                ("soph_srch", "net/p3pp3rf1y/sophisticatedcore/client/gui/StorageScreenBase.class", "soph_search"),
                ("soph_sub", "net/p3pp3rf1y/sophisticatedcore/compat/recipeviewers/common/subtypes/PropertyBasedSubtypeInterpreter.class", "soph_subtype"),
                ("soph_rng", "net/p3pp3rf1y/sophisticatedcore/util/InventoryHelper.class", "soph_rng"),
            ]
            for tag, entry, task in tasks:
                repl[entry] = _run_asm(java_bin, cp_run, td, tag, task, zf.read(entry))

    _rewrite_jar(jar_path, repl, adds, drops)


def _discover_targets(mods_dir: Path | None, jar_paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    if mods_dir is not None:
        if not mods_dir.is_dir():
            raise FileNotFoundError(f"Mods dir not found: {mods_dir}")
        for name in ALL_JARS:
            p = mods_dir / name
            if p.is_file():
                found.append(p)
    for jp in jar_paths:
        if jp.is_dir():
            for name in ALL_JARS:
                p = jp / name
                if p.is_file() and p not in found:
                    found.append(p)
        elif jp.is_file() and jp.name in ALL_JARS and jp not in found:
            found.append(jp)
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Storage/SFM/CM optimization patcher")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--mods", type=Path, default=None, help="Directory containing the 6 target JARs")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional OW2 ASM 9.x directory")
    ap.add_argument("paths", nargs="*", type=Path, help="Optional JAR files or directories")
    args = ap.parse_args()

    try:
        targets = _discover_targets(args.mods, args.paths)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not targets:
        print("ERROR: No target JARs found.", file=sys.stderr)
        return 2

    pending: list[Path] = []
    for jp in targets:
        if _is_jar_patched(jp):
            print(f"PATCHED: {jp.name}")
        else:
            print(f"PENDING: {jp.name}")
            pending.append(jp)

    if args.check:
        return 1 if pending else 0

    if not pending:
        return 0

    javac, java_bin = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    with tempfile.TemporaryDirectory(prefix="opt_storage_sfm_") as td_str:
        td = Path(td_str)
        patcher_src = td / "OptStorageSfmPatcher.java"
        patcher_src.write_text(ASM_PATCHER_JAVA.strip() + "\n", encoding="utf-8")
        subprocess.run(
            [javac, "--release", "25", "-cp", asm_cp, "-d", str(td), str(patcher_src)],
            check=True,
        )
        cp_run = os.pathsep.join([str(td), asm_cp])
        for jp in pending:
            _apply_jar(jp, javac, java_bin, cp_run, td)
            print(f"APPLIED: {jp.name} sha256={sha256_file(jp)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
