#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Wave-7 patcher for worldgen hotspots & log/error blitz.

Targets (MC 26.4 / NeoForge 26.4, 0% class overlap with Wave 4/5/6 and sibling Wave 7 patchers):
  1. AlexsCaves-Suite-26.4.jar (Citadel — disjoint from CaveMapRenderer/CitadelTextureManager/Hologram):
     - `com/github/alexthe666/citadel/server/generation/SurfaceRulesManager`:
       Replaces `Collections.synchronizedMap(new WeakHashMap<>())` global lock (13x JavaMonitorEnter
       stalls, 44.4ms avg / 54.7ms max) with lock-free `OalgoSurfaceRuleCache` (volatile 1-slot
       WeakReference identity fast-path + identity-keyed `ConcurrentHashMap` fallback + `ConcurrentHashMap`
       for `MERGED_RULES`).
  2. Quark-Suite-26.4.jar (Biolith — preserves Wave B4 OalgoBiolithScratch & #1458 BiomeCoordinator):
     - `com/terraformersmc/biolith/impl/mixin/MixinClimateRTree` (`@Mixin(Climate$RTree)`):
       Injects `OalgoBiolithFlatTree` (contiguous BFS `long[]` bounds, pre-assigned dense biome IDs,
       early-exit squared-distance pruning, single `ThreadLocal<SearchState>`, bit-exact with MC 26.4
       half-open `Climate$Parameter.distance` and ultimate/penultimate tie-breaking). Eliminates
       pointer-chasing `Node -> Parameter[7] -> Parameter` and megamorphic `Node::distance` lambda
       dispatch (4.25% + 1.76% JFR CPU) while falling back cleanly for custom `DistanceMetric`s.
  3. Abnormals-Suite-26.4.jar (BlueprintSurfaceRules — preserves Wave B4 & #3850):
     - `com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$MergedRuleEvaluator` &
       `TransientMergedRuleSource` + `OalgoBlueprintRuleUtil`:
       Flattens nested `MergedRuleEvaluator`s at compile time and iterates a direct `RuleEvaluator[]`
       array in `tryApply(x, y, z)` (eliminating `List.size()`/`List.get()`/`CHECKCAST` per block).
  4. Modded `RandomSpreadStructurePlacement.getPotentialStructureChunk` RNG allocation blitz
     (eliminates per-candidate-chunk `WorldgenRandom` + `LegacyRandomSource` + `AtomicLong` +
     `MarsagliaPolarGaussian` allocations via JAR-local `ThreadLocal<WorldgenRandom>` helper —
     100% bit-exact with any `RandomSpreadType`):
     - `Worldgen-Suite-26.4.jar`: `integrated_api/.../AdvancedRandomSpread`,
       `repurposedstructures/.../AdvancedRandomSpread`
     - `Yungs-Suite-26.4.jar`: `yungsapi/.../EnhancedRandomSpread`,
       `betterdeserttemples/.../BetterDesertTemplePlacement`,
       `betterjungletemples/.../BetterJungleTemplePlacement`,
       `betterstrongholds/.../BetterStrongholdsPlacement`
     - `Moogs-Suite-26.4.jar`: `moogs_structures/.../AdvancedRandomSpread`
     - `Cataclysm-Suite-26.4.jar`: `cataclysm/.../CataclysmRandomSpread`
     - `Magic-Suite-26.4.jar`: `Goety/.../ModRandomSpread`
     - `Dimensions-Suite-26.4.jar`: `the_bumblezone/.../AdvancedRandomSpread`
  5. Missing MC 26.4 armor trim textures (`PalettedTextureManager` `FileNotFoundException`):
     - `Worldgen-Suite-26.4.jar`: mirrors `assets/minecraft/textures/trims/models/armor/{scale,
       bloodlink_mercenary,purified,pyrobomber,rusher}{,_leggings}.png` to MC 26.4
       `assets/minecraft/textures/trims/entity/humanoid{,_leggings}/<name>.png` (fixes
       `minecraft:textures/trims/entity/humanoid/scale.png` + 4 sibling trims).
     - `Eldritch-Suite-26.4.jar`: mirrors `assets/eternal_starlight/textures/trims/models/armor/
       {blooming,forge,keeper,twining}{,_leggings}.png` to `entity/humanoid{,_leggings}/<name>.png`.
  6. InventoryProfilesNext-Suite-26.4.jar (541x `Informal item stack` WARN spam):
     - `org/anti_ad/mc/ipnext/item/ItemStackExtensionsKt`: downgrades all 3 `Log.warn` calls
       (`isEmpty`, `isFull`, `getRoom`) for `Informal item stack` to `Log.debug(String)`.
  7. iris-neoforge-1.12.5+mc26.4.1.jar (shutdown watchdog `NoClassDefFoundError: ShaderPack` on
     closed module — disjoint from Wave 6 `DHMixinConfigPlugin`):
     - `net/irisshaders/iris/mixin/MixinSystemReport`: wraps `fillSystemDetails` and
       `lambda$fillSystemDetails$0` in `Throwable` guards and checks `Optional.isPresent()`
       before referencing `ShaderPack`, preserving all Mixin annotation visibility.
  8. TechPower-Suite-26.4.jar (NuclearCraft `NCPFBuilder` — disjoint from `TextureUtils`,
     `GlobalVariableManager`, `HackTickTracker`, `patch_opt_nc_26_4.py`; `CodexLiveRecipeWidget`
     and `XenoJeiPlugin` are already fixed by `patch_xenoflux_custom_ingredient_26_4.py`):
     - `com/nred/nuclearcraft/ncpf/NCPFBuilder.translateIngredient(Ingredient)`: guards
       `Ingredient.getValues()` via `oalgo$safeValues` using `HolderSet.direct(ing.items().toList())`
       when `ing.isCustom()`.

ASM & JAR invariants:
  - `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Java 25 (`--release 25`, classfile major <= 69).
  - Verifies every modified/injected class with `CheckClassAdapter(..., true)`, `BasicVerifier`,
    `major <= 69`, and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/{jarjar,jars}/*.jar`, strips signature
    files, verifies ZIP integrity, and replaces atomically.

Usage:
  py -3 port/tools/patch_worldgen_and_log_blitz_26_4.py --check --mods <mods_dir> [--asm-dir <dir>]
  py -3 port/tools/patch_worldgen_and_log_blitz_26_4.py --apply --mods <mods_dir> [--asm-dir <dir>]
  py -3 port/tools/patch_worldgen_and_log_blitz_26_4.py --check <jar_or_dir>...
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
MAX_CLASS_MAJOR = 69

JAR_ALEXSCAVES = "AlexsCaves-Suite-26.4.jar"
JAR_QUARK = "Quark-Suite-26.4.jar"
JAR_ABNORMALS = "Abnormals-Suite-26.4.jar"
JAR_WORLDGEN = "Worldgen-Suite-26.4.jar"
JAR_ELDRITCH = "Eldritch-Suite-26.4.jar"
JAR_YUNGS = "Yungs-Suite-26.4.jar"
JAR_MOOGS = "Moogs-Suite-26.4.jar"
JAR_CATACLYSM = "Cataclysm-Suite-26.4.jar"
JAR_MAGIC = "Magic-Suite-26.4.jar"
JAR_DIMENSIONS = "Dimensions-Suite-26.4.jar"
JAR_IPN = "InventoryProfilesNext-Suite-26.4.jar"
JAR_IRIS = "iris-neoforge-1.12.5+mc26.4.1.jar"
JAR_TECHPOWER = "TechPower-Suite-26.4.jar"

ALL_TARGET_JARS = (
    JAR_ALEXSCAVES,
    JAR_QUARK,
    JAR_ABNORMALS,
    JAR_WORLDGEN,
    JAR_ELDRITCH,
    JAR_YUNGS,
    JAR_MOOGS,
    JAR_CATACLYSM,
    JAR_MAGIC,
    JAR_DIMENSIONS,
    JAR_IPN,
    JAR_IRIS,
    JAR_TECHPOWER,
)

# Trim PNG mirrors: (source_entry, dest_entry)
WORLDGEN_TRIM_NAMES = (
    "scale",
    "bloodlink_mercenary",
    "purified",
    "pyrobomber",
    "rusher",
)
ELDRITCH_TRIM_NAMES = (
    "blooming",
    "forge",
    "keeper",
    "twining",
)


def _trim_pairs(namespace: str, names: tuple[str, ...]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for name in names:
        pairs.append((
            f"assets/{namespace}/textures/trims/models/armor/{name}.png",
            f"assets/{namespace}/textures/trims/entity/humanoid/{name}.png",
        ))
        pairs.append((
            f"assets/{namespace}/textures/trims/models/armor/{name}_leggings.png",
            f"assets/{namespace}/textures/trims/entity/humanoid_leggings/{name}.png",
        ))
    return pairs


TRIM_MIRRORS: dict[str, list[tuple[str, str]]] = {
    JAR_WORLDGEN: _trim_pairs("minecraft", WORLDGEN_TRIM_NAMES),
    JAR_ELDRITCH: _trim_pairs("eternal_starlight", ELDRITCH_TRIM_NAMES),
}

# Modded RandomSpreadStructurePlacement specs:
# jar_name -> (helper_internal_name, [target_internal_names...])
RANDOM_SPREAD_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    JAR_WORLDGEN: (
        "com/telepathicgrunt/repurposedstructures/world/structures/placements/OalgoRandomSpreadRng",
        (
            "com/craisinlord/integrated_api/world/structures/placements/AdvancedRandomSpread",
            "com/telepathicgrunt/repurposedstructures/world/structures/placements/AdvancedRandomSpread",
        ),
    ),
    JAR_YUNGS: (
        "com/yungnickyoung/minecraft/yungsapi/world/structure/placement/OalgoRandomSpreadRng",
        (
            "com/yungnickyoung/minecraft/yungsapi/world/structure/placement/EnhancedRandomSpread",
            "com/yungnickyoung/minecraft/betterdeserttemples/world/placement/BetterDesertTemplePlacement",
            "com/yungnickyoung/minecraft/betterjungletemples/world/placement/BetterJungleTemplePlacement",
            "com/yungnickyoung/minecraft/betterstrongholds/world/placement/BetterStrongholdsPlacement",
        ),
    ),
    JAR_MOOGS: (
        "com/finndog/moogs_structures/world/structures/placements/OalgoRandomSpreadRng",
        (
            "com/finndog/moogs_structures/world/structures/placements/AdvancedRandomSpread",
        ),
    ),
    JAR_CATACLYSM: (
        "com/github/L_Ender/cataclysm/world/structures/placements/OalgoRandomSpreadRng",
        (
            "com/github/L_Ender/cataclysm/world/structures/placements/CataclysmRandomSpread",
        ),
    ),
    JAR_MAGIC: (
        "com/Polarice3/Goety/common/world/placements/OalgoRandomSpreadRng",
        (
            "com/Polarice3/Goety/common/world/placements/ModRandomSpread",
        ),
    ),
    JAR_DIMENSIONS: (
        "com/telepathicgrunt/the_bumblezone/worldgen/structures/placements/OalgoRandomSpreadRng",
        (
            "com/telepathicgrunt/the_bumblezone/worldgen/structures/placements/AdvancedRandomSpread",
        ),
    ),
}

# =============================================================================
# Stubs for compiling helper classes cleanly against MC 26.4 / mod signatures
# =============================================================================

HELPER_STUBS: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": (
        "package net.minecraft.resources;\n"
        "public final class Identifier {\n"
        "    private final String s;\n"
        "    public Identifier(String s) { this.s = s; }\n"
        "    @Override public int hashCode() { return s.hashCode(); }\n"
        "    @Override public boolean equals(Object o) { return o instanceof Identifier i && s.equals(i.s); }\n"
        "}\n"
    ),
    "net/minecraft/resources/ResourceKey.java": (
        "package net.minecraft.resources;\n"
        "public class ResourceKey<T> {\n"
        "    public Identifier identifier() { return null; }\n"
        "}\n"
    ),
    "net/minecraft/core/Holder.java": (
        "package net.minecraft.core;\n"
        "import java.util.Optional;\n"
        "import net.minecraft.resources.ResourceKey;\n"
        "public interface Holder<T> {\n"
        "    Optional<ResourceKey<T>> unwrapKey();\n"
        "}\n"
    ),
    "net/minecraft/world/level/block/state/BlockState.java": (
        "package net.minecraft.world.level.block.state;\n"
        "public class BlockState {}\n"
    ),
    "net/minecraft/world/level/levelgen/material/MaterialRuleContext.java": (
        "package net.minecraft.world.level.levelgen.material;\n"
        "public class MaterialRuleContext {}\n"
    ),
    "net/minecraft/world/level/levelgen/material/rule/RuleEvaluator.java": (
        "package net.minecraft.world.level.levelgen.material.rule;\n"
        "import net.minecraft.world.level.block.state.BlockState;\n"
        "public interface RuleEvaluator {\n"
        "    BlockState tryApply(int x, int y, int z);\n"
        "}\n"
    ),
    "net/minecraft/world/level/levelgen/material/rule/MaterialRule.java": (
        "package net.minecraft.world.level.levelgen.material.rule;\n"
        "import net.minecraft.world.level.levelgen.material.MaterialRuleContext;\n"
        "public interface MaterialRule {\n"
        "    RuleEvaluator compile(MaterialRuleContext ctx);\n"
        "}\n"
    ),
    "com/github/alexthe666/citadel/server/generation/SurfaceRulesManager.java": (
        "package com.github.alexthe666.citadel.server.generation;\n"
        "import java.util.List;\n"
        "import net.minecraft.world.level.levelgen.material.rule.MaterialRule;\n"
        "public class SurfaceRulesManager {\n"
        "    public static MaterialRule mergeRules(MaterialRule a, List<MaterialRule> b) { return a; }\n"
        "}\n"
    ),
    "net/minecraft/world/level/biome/Climate.java": (
        "package net.minecraft.world.level.biome;\n"
        "public class Climate {\n"
        "    public static final class TargetPoint {\n"
        "        public long temperature() { return 0; }\n"
        "        public long humidity() { return 0; }\n"
        "        public long continentalness() { return 0; }\n"
        "        public long erosion() { return 0; }\n"
        "        public long depth() { return 0; }\n"
        "        public long weirdness() { return 0; }\n"
        "    }\n"
        "    public static final class Parameter {\n"
        "        public long min() { return 0; }\n"
        "        public long max() { return 0; }\n"
        "    }\n"
        "    public interface DistanceMetric<T> {\n"
        "        long distance(RTree.Node<T> node, long[] point);\n"
        "    }\n"
        "    public static final class RTree<T> {\n"
        "        public abstract static class Node<T> {}\n"
        "        public static final class Leaf<T> extends Node<T> {}\n"
        "    }\n"
        "}\n"
    ),
    "com/terraformersmc/biolith/api/biome/BiolithFittestNodes.java": (
        "package com.terraformersmc.biolith.api.biome;\n"
        "import net.minecraft.world.level.biome.Climate;\n"
        "public final class BiolithFittestNodes<T> {\n"
        "    public BiolithFittestNodes(Climate.RTree.Leaf<T> u, long ud) {}\n"
        "    public BiolithFittestNodes(Climate.RTree.Leaf<T> u, long ud, Climate.RTree.Leaf<T> p, long pd) {}\n"
        "}\n"
    ),
    "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules.java": (
        "package com.teamabnormals.blueprint.core.registry;\n"
        "import java.util.List;\n"
        "import net.minecraft.world.level.block.state.BlockState;\n"
        "import net.minecraft.world.level.levelgen.material.rule.RuleEvaluator;\n"
        "public final class BlueprintSurfaceRules {\n"
        "    static final class MergedRuleEvaluator implements RuleEvaluator {\n"
        "        public List<RuleEvaluator> rules() { return null; }\n"
        "        @Override public BlockState tryApply(int x, int y, int z) { return null; }\n"
        "    }\n"
        "}\n"
    ),
    "net/minecraft/util/RandomSource.java": (
        "package net.minecraft.util;\n"
        "public interface RandomSource {}\n"
    ),
    "net/minecraft/world/level/levelgen/LegacyRandomSource.java": (
        "package net.minecraft.world.level.levelgen;\n"
        "import net.minecraft.util.RandomSource;\n"
        "public class LegacyRandomSource implements RandomSource {\n"
        "    public LegacyRandomSource(long seed) {}\n"
        "}\n"
    ),
    "net/minecraft/world/level/levelgen/WorldgenRandom.java": (
        "package net.minecraft.world.level.levelgen;\n"
        "import net.minecraft.util.RandomSource;\n"
        "public class WorldgenRandom implements RandomSource {\n"
        "    public WorldgenRandom(RandomSource source) {}\n"
        "}\n"
    ),
}

# =============================================================================
# Helper Java Sources
# =============================================================================

CITADEL_CACHE_JAVA = r"""
package com.github.alexthe666.citadel.server.generation;

import java.lang.ref.WeakReference;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.world.level.levelgen.material.rule.MaterialRule;

/**
 * Lock-free weak-identity cache for Citadel's SurfaceRulesManager.mergeOverworldRules.
 * Eliminates SynchronizedMap(WeakHashMap) monitor contention and deep MaterialRule record
 * hashCode()/equals() tree walks during concurrent chunk generation.
 */
public final class OalgoSurfaceRuleCache {
    private static final class Entry {
        final WeakReference<MaterialRule> inputRef;
        final int regSize;
        final MaterialRule merged;

        Entry(MaterialRule input, int regSize, MaterialRule merged) {
            this.inputRef = new WeakReference<>(input);
            this.regSize = regSize;
            this.merged = merged;
        }
    }

    private static final class WeakIdentityKey {
        final WeakReference<MaterialRule> ref;
        final int identityHash;
        final int regSize;

        WeakIdentityKey(MaterialRule key, int regSize) {
            this.ref = new WeakReference<>(key);
            this.identityHash = System.identityHashCode(key) * 31 + regSize;
            this.regSize = regSize;
        }

        @Override
        public int hashCode() {
            return this.identityHash;
        }

        @Override
        public boolean equals(Object obj) {
            if (this == obj) {
                return true;
            }
            if (!(obj instanceof WeakIdentityKey other)) {
                return false;
            }
            if (this.regSize != other.regSize || this.identityHash != other.identityHash) {
                return false;
            }
            MaterialRule a = this.ref.get();
            MaterialRule b = other.ref.get();
            return a != null && a == b;
        }
    }

    private static volatile Entry lastEntry;
    private static final ConcurrentHashMap<WeakIdentityKey, MaterialRule> CACHE = new ConcurrentHashMap<>(8);

    private OalgoSurfaceRuleCache() {}

    public static MaterialRule mergeOverworldRules(MaterialRule rule, List<MaterialRule> registry) {
        if (rule == null) {
            return SurfaceRulesManager.mergeRules(null, registry);
        }
        int regSize = registry.size();
        Entry e = lastEntry;
        if (e != null && e.regSize == regSize && e.inputRef.get() == rule) {
            return e.merged;
        }
        WeakIdentityKey lookup = new WeakIdentityKey(rule, regSize);
        MaterialRule cached = CACHE.get(lookup);
        if (cached != null) {
            lastEntry = new Entry(rule, regSize, cached);
            return cached;
        }
        if (CACHE.size() > 32) {
            CACHE.keySet().removeIf(k -> k.ref.get() == null);
        }
        MaterialRule computed = SurfaceRulesManager.mergeRules(rule, registry);
        if (computed != null) {
            MaterialRule existing = CACHE.putIfAbsent(lookup, computed);
            MaterialRule winner = existing != null ? existing : computed;
            lastEntry = new Entry(rule, regSize, winner);
            return winner;
        }
        return null;
    }
}
"""

BIOLITH_FLAT_TREE_JAVA = r"""
package com.terraformersmc.biolith.impl.biome;

import com.terraformersmc.biolith.api.biome.BiolithFittestNodes;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Optional;
import net.minecraft.core.Holder;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.biome.Climate;

/**
 * Contiguous flat-array 7D R-tree evaluator for Biolith's MixinClimateRTree.biolith$searchTreeGet.
 * Preserves bit-exact MC 26.4 half-open Climate$Parameter.distance, exact DFS child traversal
 * order, per-thread ultimate/penultimate warm-starting, and distinct-biome tie-breaking while
 * eliminating Node -> Parameter[7] -> Parameter pointer chasing, megamorphic DistanceMetric
 * lambda dispatch, repeated Holder.unwrapKey() lookups, and 4/5 ThreadLocal probes per call.
 */
public final class OalgoBiolithFlatTree {
    private static final int DIMENSIONS = 7;
    private static final int BOUNDS_PER_NODE = DIMENSIONS * 2;
    private static final long NO_CHANCE = Long.MAX_VALUE;
    private static final String BIOLITH_COMPAT_PREFIX = "com.terraformersmc.biolith.impl.compat.";

    private static volatile Class<?> cachedMetricClass1;
    private static volatile Class<?> cachedMetricClass2;

    public final Object sourceRoot;
    private final long[] bounds;
    private final int[] firstChild;
    private final int[] endChild;
    private final Object[] leaves;
    private final int[] leafBiomeIds;
    private final ThreadLocal<SearchState> state = ThreadLocal.withInitial(SearchState::new);

    private static final class SearchState {
        final long[] target = new long[DIMENSIONS];
        int lastUlt = -1;
        int lastPen = -1;
        int ultIdx;
        int penIdx;
        long ultDist;
        long penDist;
    }

    private OalgoBiolithFlatTree(
            Object sourceRoot,
            long[] bounds,
            int[] firstChild,
            int[] endChild,
            Object[] leaves,
            int[] leafBiomeIds) {
        this.sourceRoot = sourceRoot;
        this.bounds = bounds;
        this.firstChild = firstChild;
        this.endChild = endChild;
        this.leaves = leaves;
        this.leafBiomeIds = leafBiomeIds;
    }

    public static boolean isDefaultMetric(Object metric) {
        if (metric == null) {
            return false;
        }
        Class<?> cls = metric.getClass();
        if (cls == cachedMetricClass1 || cls == cachedMetricClass2) {
            return true;
        }
        String name = cls.getName();
        if (name.startsWith(BIOLITH_COMPAT_PREFIX)) {
            if (cachedMetricClass1 == null) {
                cachedMetricClass1 = cls;
            } else if (cachedMetricClass2 == null && cachedMetricClass1 != cls) {
                cachedMetricClass2 = cls;
            }
            return true;
        }
        return false;
    }

    public static OalgoBiolithFlatTree build(Object root) {
        if (root == null) {
            return null;
        }
        try {
            ArrayList<Object> order = new ArrayList<>(64);
            ArrayList<int[]> ranges = new ArrayList<>(64);
            order.add(root);

            Field paramSpaceField = null;
            Field childrenField = null;
            Field valueField = null;

            for (int i = 0; i < order.size(); i++) {
                Object node = order.get(i);
                if (paramSpaceField == null) {
                    paramSpaceField = findField(node.getClass(), "parameterSpace");
                }
                Field cf = childrenField;
                if (cf == null) {
                    cf = findFieldOrNull(node.getClass(), "children");
                    if (cf != null) {
                        childrenField = cf;
                    }
                }
                Object[] children = null;
                if (cf != null && cf.getDeclaringClass().isInstance(node)) {
                    children = (Object[]) cf.get(node);
                }
                if (children == null) {
                    ranges.add(new int[] { -1, -1 });
                } else {
                    if (children.length == 0) {
                        return null;
                    }
                    ranges.add(new int[] { order.size(), order.size() + children.length });
                    for (Object ch : children) {
                        order.add(ch);
                    }
                }
            }

            int count = order.size();
            long[] bounds = new long[count * BOUNDS_PER_NODE];
            int[] first = new int[count];
            int[] end = new int[count];
            Object[] leaves = new Object[count];
            int[] leafBiomeIds = new int[count];
            HashMap<Identifier, Integer> idMap = new HashMap<>(64);
            int nextBiomeId = 1;

            for (int i = 0; i < count; i++) {
                Object node = order.get(i);
                Climate.Parameter[] space = (Climate.Parameter[]) paramSpaceField.get(node);
                if (space == null || space.length < DIMENSIONS) {
                    return null;
                }
                int base = i * BOUNDS_PER_NODE;
                for (int d = 0; d < DIMENSIONS; d++) {
                    bounds[base + d * 2] = space[d].min();
                    bounds[base + d * 2 + 1] = space[d].max();
                }
                int[] r = ranges.get(i);
                first[i] = r[0];
                end[i] = r[1];
                if (r[0] < 0) {
                    if (valueField == null) {
                        valueField = findFieldOrNull(node.getClass(), "value");
                    }
                    if (valueField == null || !valueField.getDeclaringClass().isInstance(node)) {
                        return null;
                    }
                    Object val = valueField.get(node);
                    if (!(val instanceof Holder<?> holder)) {
                        return null;
                    }
                    Optional<? extends ResourceKey<?>> optKey = holder.unwrapKey();
                    if (optKey == null || optKey.isEmpty()) {
                        return null;
                    }
                    Identifier id = optKey.get().identifier();
                    if (id == null) {
                        return null;
                    }
                    Integer bid = idMap.get(id);
                    if (bid == null) {
                        bid = Integer.valueOf(nextBiomeId++);
                        idMap.put(id, bid);
                    }
                    leaves[i] = node;
                    leafBiomeIds[i] = bid.intValue();
                }
            }
            return new OalgoBiolithFlatTree(root, bounds, first, end, leaves, leafBiomeIds);
        } catch (Throwable ignored) {
            return null;
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    public BiolithFittestNodes search(Climate.TargetPoint point) {
        SearchState s = this.state.get();
        long[] target = s.target;
        target[0] = point.temperature();
        target[1] = point.humidity();
        target[2] = point.continentalness();
        target[3] = point.erosion();
        target[4] = point.depth();
        target[5] = point.weirdness();
        target[6] = 0L;

        if (this.firstChild[0] < 0) {
            long d = distance(0, target, NO_CHANCE);
            return new BiolithFittestNodes((Climate.RTree.Leaf) this.leaves[0], d);
        }

        int ult = s.lastUlt;
        int pen = s.lastPen;
        long ultDist = ult >= 0 ? distance(ult, target, NO_CHANCE) : NO_CHANCE;
        long penDist = pen >= 0 ? distance(pen, target, NO_CHANCE) : NO_CHANCE;
        if (ultDist > penDist) {
            int tmpIdx = ult;
            ult = pen;
            pen = tmpIdx;
            long tmpDist = ultDist;
            ultDist = penDist;
            penDist = tmpDist;
        }

        s.ultIdx = ult;
        s.penIdx = pen;
        s.ultDist = ultDist;
        s.penDist = penDist;

        searchChildren(0, target, s);

        ult = s.ultIdx;
        pen = s.penIdx;
        s.lastUlt = ult;
        s.lastPen = pen;

        return new BiolithFittestNodes(
                ult >= 0 ? (Climate.RTree.Leaf) this.leaves[ult] : null,
                s.ultDist,
                pen >= 0 ? (Climate.RTree.Leaf) this.leaves[pen] : null,
                s.penDist);
    }

    private void searchChildren(int node, long[] target, SearchState s) {
        int end = this.endChild[node];
        int[] fc = this.firstChild;
        int[] bids = this.leafBiomeIds;
        for (int child = fc[node]; child < end; child++) {
            long limit = s.penDist;
            long d = distance(child, target, limit);
            if (d < limit) {
                if (fc[child] >= 0) {
                    searchChildren(child, target, s);
                } else {
                    int curUlt = s.ultIdx;
                    if (d < s.ultDist) {
                        if (curUlt >= 0 && curUlt != child && bids[child] != bids[curUlt]) {
                            s.penDist = s.ultDist;
                            s.penIdx = curUlt;
                        }
                        s.ultDist = d;
                        s.ultIdx = child;
                    } else if (curUlt >= 0 && curUlt != child && bids[child] != bids[curUlt]) {
                        s.penDist = d;
                        s.penIdx = child;
                    }
                }
            }
        }
    }

    private long distance(int node, long[] target, long limit) {
        long[] b = this.bounds;
        int i = node * BOUNDS_PER_NODE;
        long sum = 0L;
        for (int dim = 0; dim < DIMENSIONS; dim++, i += 2) {
            long t = target[dim];
            // Exact MC 26.4 Climate$Parameter.distance(long): half-open upper bound (t - max + 1L).
            long above = t - b[i + 1] + 1L;
            long below = b[i] - t;
            long d = above > 0L ? above : (below > 0L ? below : 0L);
            sum += d * d;
            if (sum >= limit) {
                return NO_CHANCE;
            }
        }
        return sum;
    }

    private static Field findField(Class<?> cls, String name) throws NoSuchFieldException {
        Field f = findFieldOrNull(cls, name);
        if (f == null) {
            throw new NoSuchFieldException(cls.getName() + "." + name);
        }
        return f;
    }

    private static Field findFieldOrNull(Class<?> cls, String name) {
        for (Class<?> c = cls; c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (NoSuchFieldException ignored) {
                // continue walking superclass chain
            }
        }
        return null;
    }
}
"""

BLUEPRINT_UTIL_JAVA = r"""
package com.teamabnormals.blueprint.core.registry;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.material.rule.RuleEvaluator;

/**
 * Flattens nested BlueprintSurfaceRules$MergedRuleEvaluator trees into contiguous RuleEvaluator[]
 * arrays so per-block surface evaluation runs as a tight array loop without List interface dispatch
 * or recursive MergedRuleEvaluator wrappers.
 */
public final class OalgoBlueprintRuleUtil {
    private static final RuleEvaluator[] EMPTY_ARRAY = new RuleEvaluator[0];

    public static final RuleEvaluator EMPTY_EVALUATOR = new EmptyEvaluator();

    private static final class EmptyEvaluator implements RuleEvaluator {
        @Override
        public BlockState tryApply(int x, int y, int z) {
            return null;
        }
    }

    private OalgoBlueprintRuleUtil() {}

    public static RuleEvaluator[] toArray(List<RuleEvaluator> list) {
        if (list == null || list.isEmpty()) {
            return EMPTY_ARRAY;
        }
        int n = list.size();
        boolean needsFlatten = false;
        for (int i = 0; i < n; i++) {
            RuleEvaluator e = list.get(i);
            if (e == null || e instanceof BlueprintSurfaceRules.MergedRuleEvaluator || e == EMPTY_EVALUATOR) {
                needsFlatten = true;
                break;
            }
        }
        if (!needsFlatten) {
            RuleEvaluator[] direct = new RuleEvaluator[n];
            for (int i = 0; i < n; i++) {
                direct[i] = list.get(i);
            }
            return direct;
        }
        ArrayList<RuleEvaluator> out = new ArrayList<>(n);
        appendFlattened(list, out);
        return out.isEmpty() ? EMPTY_ARRAY : out.toArray(new RuleEvaluator[0]);
    }

    public static RuleEvaluator[] flattenArray(RuleEvaluator[] arr) {
        if (arr == null || arr.length == 0) {
            return EMPTY_ARRAY;
        }
        boolean needsFlatten = false;
        for (int i = 0; i < arr.length; i++) {
            RuleEvaluator e = arr[i];
            if (e == null || e instanceof BlueprintSurfaceRules.MergedRuleEvaluator || e == EMPTY_EVALUATOR) {
                needsFlatten = true;
                break;
            }
        }
        if (!needsFlatten) {
            return arr;
        }
        ArrayList<RuleEvaluator> out = new ArrayList<>(arr.length);
        for (int i = 0; i < arr.length; i++) {
            appendOne(arr[i], out);
        }
        return out.isEmpty() ? EMPTY_ARRAY : out.toArray(new RuleEvaluator[0]);
    }

    private static void appendFlattened(List<RuleEvaluator> list, ArrayList<RuleEvaluator> out) {
        for (int i = 0, n = list.size(); i < n; i++) {
            appendOne(list.get(i), out);
        }
    }

    private static void appendOne(RuleEvaluator e, ArrayList<RuleEvaluator> out) {
        if (e == null || e == EMPTY_EVALUATOR) {
            return;
        }
        if (e instanceof BlueprintSurfaceRules.MergedRuleEvaluator merged) {
            List<RuleEvaluator> inner = merged.rules();
            if (inner != null && !inner.isEmpty()) {
                appendFlattened(inner, out);
            }
            return;
        }
        out.add(e);
    }
}
"""


def make_random_spread_helper_java(internal_name: str) -> str:
    pkg = internal_name.rsplit("/", 1)[0].replace("/", ".")
    simple = internal_name.rsplit("/", 1)[1]
    return (
        f"package {pkg};\n\n"
        "import net.minecraft.world.level.levelgen.LegacyRandomSource;\n"
        "import net.minecraft.world.level.levelgen.WorldgenRandom;\n\n"
        "public final class " + simple + " {\n"
        "    private static final ThreadLocal<WorldgenRandom> TL =\n"
        "            ThreadLocal.withInitial(() -> new WorldgenRandom(new LegacyRandomSource(0L)));\n\n"
        "    private " + simple + "() {}\n\n"
        "    public static WorldgenRandom acquire() {\n"
        "        return TL.get();\n"
        "    }\n"
        "}\n"
    )


# =============================================================================
# OW2 ASM 9.x Java Patcher (ClassReader.accept(cn, 0) + COMPUTE_MAXS ONLY!)
# =============================================================================

JAVA_PATCHER_SOURCE = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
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

public final class PatchWorldgenAndLogBlitz implements Opcodes {

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println(
                "Usage: PatchWorldgenAndLogBlitz <check|apply> <kind> <inClass> <outClass> [extra]");
            System.exit(2);
        }
        String mode = args[0];
        String kind = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        String extra = args.length >= 5 ? args[4] : "";
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        byte[] raw = Files.readAllBytes(inPath);
        boolean patched;
        byte[] out = null;

        switch (kind) {
            case "citadel_sr" -> {
                patched = isCitadelPatched(raw);
                if (apply && !patched) out = patchCitadel(raw);
            }
            case "biolith_flat" -> {
                patched = isBiolithPatched(raw);
                if (apply && !patched) out = patchBiolith(raw);
            }
            case "bp_eval" -> {
                patched = isBpEvalPatched(raw);
                if (apply && !patched) out = patchBpEval(raw);
            }
            case "bp_src" -> {
                patched = isBpSrcPatched(raw);
                if (apply && !patched) out = patchBpSrc(raw);
            }
            case "random_spread" -> {
                patched = isRandomSpreadPatched(raw, extra);
                if (apply && !patched) out = patchRandomSpread(raw, extra);
            }
            case "ipn_informal" -> {
                patched = isIpnPatched(raw);
                if (apply && !patched) out = patchIpn(raw);
            }
            case "iris_sysreport" -> {
                patched = isIrisSysReportPatched(raw);
                if (apply && !patched) out = patchIrisSysReport(raw);
            }
            case "ncpf_custom_ing" -> {
                patched = isNcpfPatched(raw);
                if (apply && !patched) out = patchNcpf(raw);
            }
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        }

        if (!apply) {
            System.out.println("STATUS=" + (patched ? "OK" : "PENDING"));
            System.exit(patched ? 0 : 1);
            return;
        }
        if (patched) {
            verifyClass(raw, kind);
            System.out.println("STATUS=OK");
            return;
        }
        verifyClass(out, kind);
        boolean postCheck = switch (kind) {
            case "citadel_sr" -> isCitadelPatched(out);
            case "biolith_flat" -> isBiolithPatched(out);
            case "bp_eval" -> isBpEvalPatched(out);
            case "bp_src" -> isBpSrcPatched(out);
            case "random_spread" -> isRandomSpreadPatched(out, extra);
            case "ipn_informal" -> isIpnPatched(out);
            case "iris_sysreport" -> isIrisSysReportPatched(out);
            case "ncpf_custom_ing" -> isNcpfPatched(out);
            default -> false;
        };
        if (!postCheck) {
            throw new IllegalStateException("Post-patch check failed for kind=" + kind);
        }
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }

    // -------------------------------------------------------------------------
    // Shared ASM helpers
    // -------------------------------------------------------------------------

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode(ASM9);
        // HARD INVARIANT: accept(cn, 0) — NEVER EXPAND_FRAMES
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static byte[] writeClass(byte[] origRaw, ClassNode cn) {
        ClassReader cr = new ClassReader(origRaw);
        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void verifyClass(byte[] bytecode, String label) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        int major = cn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException(label + ": class major version " + major + " > 69");
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException(label + ": duplicate field " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException(label + ": duplicate method " + m.name + m.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            analyzer.analyze(cn.name, m);
        }
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && (desc == null || desc.equals(f.desc))) return true;
        }
        return false;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static boolean callsMethod(MethodNode m, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // 1. Citadel SurfaceRulesManager (AlexsCaves-Suite-26.4.jar)
    // =========================================================================

    private static final String CITADEL_SR = "com/github/alexthe666/citadel/server/generation/SurfaceRulesManager";
    private static final String CITADEL_CACHE = "com/github/alexthe666/citadel/server/generation/OalgoSurfaceRuleCache";
    private static final String MAT_RULE = "net/minecraft/world/level/levelgen/material/rule/MaterialRule";
    private static final String CITADEL_MARKER = "oalgo$wgSurfaceCache26";

    private static boolean isCitadelPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!hasField(cn, CITADEL_MARKER, "Z")) return false;
        MethodNode merge = requireMethod(cn, "mergeOverworldRules", "(L" + MAT_RULE + ";)L" + MAT_RULE + ";");
        return callsMethod(merge, INVOKESTATIC, CITADEL_CACHE, "mergeOverworldRules",
                "(L" + MAT_RULE + ";Ljava/util/List;)L" + MAT_RULE + ";");
    }

    private static byte[] patchCitadel(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");

        // Replace `new WeakHashMap(); Collections.synchronizedMap(...)` -> `new ConcurrentHashMap()`
        boolean replacedMap = false;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/WeakHashMap".equals(ti.desc)) {
                AbstractInsnNode n1 = nextReal(ti);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 != null && n1.getOpcode() == DUP
                        && n2 instanceof MethodInsnNode initCall
                        && initCall.getOpcode() == INVOKESPECIAL
                        && "java/util/WeakHashMap".equals(initCall.owner)
                        && "<init>".equals(initCall.name)
                        && "()V".equals(initCall.desc)
                        && n3 instanceof MethodInsnNode syncCall
                        && syncCall.getOpcode() == INVOKESTATIC
                        && "java/util/Collections".equals(syncCall.owner)
                        && "synchronizedMap".equals(syncCall.name)) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                    initCall.owner = "java/util/concurrent/ConcurrentHashMap";
                    clinit.instructions.remove(syncCall);
                    replacedMap = true;
                    break;
                }
            }
        }
        if (!replacedMap) {
            throw new IllegalStateException("Expected Collections.synchronizedMap(new WeakHashMap<>()) in SurfaceRulesManager.<clinit>");
        }

        // Rewrite mergeOverworldRules(MaterialRule) -> OalgoSurfaceRuleCache.mergeOverworldRules(rule, OVERWORLD_REGISTRY)
        MethodNode merge = requireMethod(cn, "mergeOverworldRules", "(L" + MAT_RULE + ";)L" + MAT_RULE + ";");
        merge.instructions.clear();
        merge.tryCatchBlocks.clear();
        merge.localVariables = null;
        merge.instructions.add(new VarInsnNode(ALOAD, 0));
        merge.instructions.add(new FieldInsnNode(GETSTATIC, CITADEL_SR, "OVERWORLD_REGISTRY", "Ljava/util/List;"));
        merge.instructions.add(new MethodInsnNode(
                INVOKESTATIC, CITADEL_CACHE, "mergeOverworldRules",
                "(L" + MAT_RULE + ";Ljava/util/List;)L" + MAT_RULE + ";", false));
        merge.instructions.add(new InsnNode(ARETURN));

        if (!hasField(cn, CITADEL_MARKER, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    CITADEL_MARKER, "Z", null, Integer.valueOf(1)));
        }
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 2. Biolith MixinClimateRTree (Quark-Suite-26.4.jar)
    // =========================================================================

    private static final String MIXIN_RTREE = "com/terraformersmc/biolith/impl/mixin/MixinClimateRTree";
    private static final String BIOLITH_FLAT = "com/terraformersmc/biolith/impl/biome/OalgoBiolithFlatTree";
    private static final String TARGET_POINT = "net/minecraft/world/level/biome/Climate$TargetPoint";
    private static final String DIST_METRIC = "net/minecraft/world/level/biome/Climate$DistanceMetric";
    private static final String RTREE_NODE = "net/minecraft/world/level/biome/Climate$RTree$Node";
    private static final String FITTEST = "com/terraformersmc/biolith/api/biome/BiolithFittestNodes";
    private static final String SEARCH_DESC = "(L" + TARGET_POINT + ";L" + DIST_METRIC + ";)L" + FITTEST + ";";
    private static final String FLAT_FIELD = "oalgo$flatTree";
    private static final String FALLBACK_METHOD = "oalgo$searchTreeGetFallback";

    private static boolean isBiolithPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!hasField(cn, FLAT_FIELD, "L" + BIOLITH_FLAT + ";")) return false;
        if (!hasMethod(cn, FALLBACK_METHOD, SEARCH_DESC)) return false;
        MethodNode mn = requireMethod(cn, "biolith$searchTreeGet", SEARCH_DESC);
        return callsMethod(mn, INVOKEVIRTUAL, BIOLITH_FLAT, "search", "(L" + TARGET_POINT + ";)L" + FITTEST + ";");
    }

    private static byte[] patchBiolith(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!MIXIN_RTREE.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode orig = requireMethod(cn, "biolith$searchTreeGet", SEARCH_DESC);
        int origAccess = orig.access;
        String origSignature = orig.signature;

        // Add @Unique private transient volatile OalgoBiolithFlatTree oalgo$flatTree;
        // HARD MIXIN RULE: @Unique MUST be in visibleAnnotations (RuntimeVisibleAnnotations)!
        FieldNode flatField = new FieldNode(
                ACC_PRIVATE | ACC_TRANSIENT | ACC_VOLATILE,
                FLAT_FIELD,
                "L" + BIOLITH_FLAT + ";",
                null,
                null);
        flatField.visibleAnnotations = new ArrayList<>();
        flatField.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
        cn.fields.add(flatField);

        // Move existing zero-alloc OalgoBiolithScratch body into @Unique private oalgo$searchTreeGetFallback
        orig.access = ACC_PRIVATE;
        orig.name = FALLBACK_METHOD;
        orig.signature = null;
        if (orig.visibleAnnotations == null) {
            orig.visibleAnnotations = new ArrayList<>();
        }
        boolean hasUnique = false;
        for (AnnotationNode an : orig.visibleAnnotations) {
            if ("Lorg/spongepowered/asm/mixin/Unique;".equals(an.desc)) {
                hasUnique = true;
                break;
            }
        }
        if (!hasUnique) {
            orig.visibleAnnotations.add(new AnnotationNode("Lorg/spongepowered/asm/mixin/Unique;"));
        }

        // Create new biolith$searchTreeGet(TargetPoint, DistanceMetric)
        MethodNode fast = new MethodNode(origAccess, "biolith$searchTreeGet", SEARCH_DESC, origSignature, null);
        InsnList il = fast.instructions;
        LabelNode lBuild = new LabelNode();
        LabelNode lCheckSearch = new LabelNode();
        LabelNode lFallback = new LabelNode();

        // Locals: 0=this, 1=point, 2=metric, 3=flat, 4=r
        // if (!OalgoBiolithFlatTree.isDefaultMetric(metric)) goto lFallback;
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, BIOLITH_FLAT, "isDefaultMetric", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lFallback));

        // OalgoBiolithFlatTree flat = this.oalgo$flatTree;
        // Climate.RTree.Node r = this.root;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, FLAT_FIELD, "L" + BIOLITH_FLAT + ";"));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MIXIN_RTREE, "root", "L" + RTREE_NODE + ";"));
        il.add(new VarInsnNode(ASTORE, 4));

        // if (flat == null || flat.sourceRoot != r) goto lBuild;
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lBuild));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(GETFIELD, BIOLITH_FLAT, "sourceRoot", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IF_ACMPEQ, lCheckSearch));

        // lBuild:
        il.add(lBuild);
        il.add(new FrameNode(F_APPEND, 2, new Object[] { BIOLITH_FLAT, RTREE_NODE }, 0, null));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, BIOLITH_FLAT, "build",
                "(Ljava/lang/Object;)L" + BIOLITH_FLAT + ";", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lFallback));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new FieldInsnNode(PUTFIELD, MIXIN_RTREE, FLAT_FIELD, "L" + BIOLITH_FLAT + ";"));

        // lCheckSearch: return flat.search(point);
        il.add(lCheckSearch);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, BIOLITH_FLAT, "search",
                "(L" + TARGET_POINT + ";)L" + FITTEST + ";", false));
        il.add(new InsnNode(ARETURN));

        // lFallback: return this.oalgo$searchTreeGetFallback(point, metric);
        il.add(lFallback);
        il.add(new FrameNode(F_FULL, 3, new Object[] { MIXIN_RTREE, TARGET_POINT, DIST_METRIC }, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MIXIN_RTREE, FALLBACK_METHOD, SEARCH_DESC, false));
        il.add(new InsnNode(ARETURN));

        cn.methods.add(fast);
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 3. BlueprintSurfaceRules (Abnormals-Suite-26.4.jar)
    // =========================================================================

    private static final String BP_EVAL = "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$MergedRuleEvaluator";
    private static final String BP_SRC = "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$TransientMergedRuleSource";
    private static final String BP_UTIL = "com/teamabnormals/blueprint/core/registry/OalgoBlueprintRuleUtil";
    private static final String RULE_EVAL = "net/minecraft/world/level/levelgen/material/rule/RuleEvaluator";
    private static final String MAT_CTX = "net/minecraft/world/level/levelgen/material/MaterialRuleContext";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BP_ARR_FIELD = "oalgo$rulesArr";

    private static boolean isBpEvalPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!hasField(cn, BP_ARR_FIELD, "[L" + RULE_EVAL + ";")) return false;
        MethodNode tryApply = requireMethod(cn, "tryApply", "(III)L" + BLOCK_STATE + ";");
        for (AbstractInsnNode n = tryApply.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETFIELD
                    && BP_EVAL.equals(fi.owner)
                    && BP_ARR_FIELD.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchBpEval(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!hasField(cn, BP_ARR_FIELD, "[L" + RULE_EVAL + ";")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_FINAL | ACC_SYNTHETIC,
                    BP_ARR_FIELD,
                    "[L" + RULE_EVAL + ";",
                    null,
                    null));
        }

        // In <init>(List<RuleEvaluator>), set this.oalgo$rulesArr = OalgoBlueprintRuleUtil.toArray(rules);
        MethodNode ctor = requireMethod(cn, "<init>", "(Ljava/util/List;)V");
        int returns = 0;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                InsnList ins = new InsnList();
                ins.add(new VarInsnNode(ALOAD, 0));
                ins.add(new VarInsnNode(ALOAD, 1));
                ins.add(new MethodInsnNode(INVOKESTATIC, BP_UTIL, "toArray",
                        "(Ljava/util/List;)[L" + RULE_EVAL + ";", false));
                ins.add(new FieldInsnNode(PUTFIELD, BP_EVAL, BP_ARR_FIELD, "[L" + RULE_EVAL + ";"));
                ctor.instructions.insertBefore(n, ins);
                returns++;
            }
        }
        if (returns != 1) {
            throw new IllegalStateException("Expected 1 RETURN in MergedRuleEvaluator.<init>, found " + returns);
        }

        // Rewrite tryApply(int x, int y, int z) to iterate this.oalgo$rulesArr directly
        MethodNode tryApply = requireMethod(cn, "tryApply", "(III)L" + BLOCK_STATE + ";");
        tryApply.instructions.clear();
        tryApply.tryCatchBlocks.clear();
        tryApply.localVariables = null;

        InsnList il = tryApply.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] fLoop = new Object[] { BP_EVAL, INTEGER, INTEGER, INTEGER, "[L" + RULE_EVAL + ";", INTEGER, INTEGER };

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_EVAL, BP_ARR_FIELD, "[L" + RULE_EVAL + ";"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(lLoop);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lDone));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, RULE_EVAL, "tryApply", "(III)L" + BLOCK_STATE + ";", true));
        il.add(new VarInsnNode(ASTORE, 7));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new JumpInsnNode(IFNULL, lNext));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new InsnNode(ARETURN));

        il.add(lNext);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[0]));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ARETURN));

        return writeClass(raw, cn);
    }

    private static boolean isBpSrcPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode compile = requireMethod(cn, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";");
        return callsMethod(compile, INVOKESTATIC, BP_UTIL, "flattenArray",
                "([L" + RULE_EVAL + ";)[L" + RULE_EVAL + ";");
    }

    private static byte[] patchBpSrc(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode compile = requireMethod(cn, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";");
        compile.instructions.clear();
        compile.tryCatchBlocks.clear();
        compile.localVariables = null;

        InsnList il = compile.instructions;
        LabelNode lNotEmpty = new LabelNode();
        LabelNode lMulti = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lNotFlatEmpty = new LabelNode();
        LabelNode lWrap = new LabelNode();

        // Locals: 0=this, 1=ctx, 2=seq, 3=n, 4=arr, 5=i
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, BP_SRC, "sequence", "Ljava/util/List;"));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(ISTORE, 3));

        // if (n == 0) return OalgoBlueprintRuleUtil.EMPTY_EVALUATOR;
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IFNE, lNotEmpty));
        il.add(new FieldInsnNode(GETSTATIC, BP_UTIL, "EMPTY_EVALUATOR", "L" + RULE_EVAL + ";"));
        il.add(new InsnNode(ARETURN));

        // if (n == 1) return seq.get(0).compile(ctx);
        il.add(lNotEmpty);
        il.add(new FrameNode(F_APPEND, 2, new Object[] { "java/util/List", INTEGER }, 0, null));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lMulti));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MAT_RULE));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAT_RULE, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";", true));
        il.add(new InsnNode(ARETURN));

        // RuleEvaluator[] arr = new RuleEvaluator[n]; for (int i = 0; i < n; i++) arr[i] = seq.get(i).compile(ctx);
        il.add(lMulti);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new TypeInsnNode(ANEWARRAY, RULE_EVAL));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lLoop);
        il.add(new FrameNode(F_APPEND, 2, new Object[] { "[L" + RULE_EVAL + ";", INTEGER }, 0, null));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterLoop));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, MAT_RULE));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, MAT_RULE, "compile", "(L" + MAT_CTX + ";)L" + RULE_EVAL + ";", true));
        il.add(new InsnNode(AASTORE));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        // arr = OalgoBlueprintRuleUtil.flattenArray(arr);
        il.add(lAfterLoop);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, BP_UTIL, "flattenArray",
                "([L" + RULE_EVAL + ";)[L" + RULE_EVAL + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));

        // if (arr.length == 0) return EMPTY_EVALUATOR;
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new JumpInsnNode(IFNE, lNotFlatEmpty));
        il.add(new FieldInsnNode(GETSTATIC, BP_UTIL, "EMPTY_EVALUATOR", "L" + RULE_EVAL + ";"));
        il.add(new InsnNode(ARETURN));

        // if (arr.length == 1) return arr[0];
        il.add(lNotFlatEmpty);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lWrap));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new InsnNode(ARETURN));

        // return new MergedRuleEvaluator(Arrays.asList(arr));
        il.add(lWrap);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new TypeInsnNode(NEW, BP_EVAL));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Arrays", "asList", "([Ljava/lang/Object;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(INVOKESPECIAL, BP_EVAL, "<init>", "(Ljava/util/List;)V", false));
        il.add(new InsnNode(ARETURN));

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 4. Modded RandomSpreadStructurePlacement.getPotentialStructureChunk
    // =========================================================================

    private static final String WG_RANDOM = "net/minecraft/world/level/levelgen/WorldgenRandom";
    private static final String LEGACY_RANDOM = "net/minecraft/world/level/levelgen/LegacyRandomSource";
    private static final String RANDOM_SOURCE = "net/minecraft/util/RandomSource";
    private static final String POTENTIAL_DESC = "(JII)Lnet/minecraft/world/level/ChunkPos;";

    private static AbstractInsnNode[] findNewWorldgenRandomSeq(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof TypeInsnNode n0 && n0.getOpcode() == NEW && WG_RANDOM.equals(n0.desc))) {
                continue;
            }
            AbstractInsnNode n1 = nextReal(n0);
            if (n1 == null || n1.getOpcode() != DUP) continue;
            AbstractInsnNode n2 = nextReal(n1);
            if (!(n2 instanceof TypeInsnNode t2 && t2.getOpcode() == NEW && LEGACY_RANDOM.equals(t2.desc))) continue;
            AbstractInsnNode n3 = nextReal(n2);
            if (n3 == null || n3.getOpcode() != DUP) continue;
            AbstractInsnNode n4 = nextReal(n3);
            if (n4 == null || n4.getOpcode() != LCONST_0) continue;
            AbstractInsnNode n5 = nextReal(n4);
            if (!(n5 instanceof MethodInsnNode m5 && m5.getOpcode() == INVOKESPECIAL
                    && LEGACY_RANDOM.equals(m5.owner) && "<init>".equals(m5.name) && "(J)V".equals(m5.desc))) continue;
            AbstractInsnNode n6 = nextReal(n5);
            if (!(n6 instanceof MethodInsnNode m6 && m6.getOpcode() == INVOKESPECIAL
                    && WG_RANDOM.equals(m6.owner) && "<init>".equals(m6.name)
                    && ("(L" + RANDOM_SOURCE + ";)V").equals(m6.desc))) continue;
            return new AbstractInsnNode[] { n0, n1, n2, n3, n4, n5, n6 };
        }
        return null;
    }

    private static boolean isRandomSpreadPatched(byte[] raw, String helperInternal) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(cn, "getPotentialStructureChunk", POTENTIAL_DESC);
        return callsMethod(mn, INVOKESTATIC, helperInternal, "acquire", "()L" + WG_RANDOM + ";")
                && findNewWorldgenRandomSeq(mn) == null;
    }

    private static byte[] patchRandomSpread(byte[] raw, String helperInternal) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(cn, "getPotentialStructureChunk", POTENTIAL_DESC);
        AbstractInsnNode[] seq = findNewWorldgenRandomSeq(mn);
        if (seq == null) {
            throw new IllegalStateException("Could not find new WorldgenRandom(new LegacyRandomSource(0L)) in " + cn.name);
        }
        mn.instructions.insertBefore(seq[0], new MethodInsnNode(
                INVOKESTATIC, helperInternal, "acquire", "()L" + WG_RANDOM + ";", false));
        for (AbstractInsnNode old : seq) {
            mn.instructions.remove(old);
        }
        if (findNewWorldgenRandomSeq(mn) != null) {
            throw new IllegalStateException("Unexpected duplicate WorldgenRandom allocation in " + cn.name);
        }
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 5. InventoryProfilesNext ItemStackExtensionsKt (541x informal stack WARNs)
    // =========================================================================

    private static final String IPN_LOG = "org/anti_ad/mc/ipnext/Log";
    private static final String IPN_MARKER = "oalgo$ipnInformalDebug26";
    private static final String[] IPN_METHODS = { "isEmpty", "isFull", "getRoom" };

    private static int countIpnLogCalls(ClassNode cn, String logMethodName) {
        int count = 0;
        for (String mName : IPN_METHODS) {
            MethodNode mn = requireMethod(cn, mName, "(Lorg/anti_ad/mc/ipnext/item/ItemStack;)" + ("getRoom".equals(mName) ? "I" : "Z"));
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && IPN_LOG.equals(mi.owner)
                        && logMethodName.equals(mi.name)
                        && "(Ljava/lang/String;)V".equals(mi.desc)) {
                    count++;
                }
            }
        }
        return count;
    }

    private static boolean isIpnPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        return hasField(cn, IPN_MARKER, "Z")
                && countIpnLogCalls(cn, "warn") == 0
                && countIpnLogCalls(cn, "debug") == 3;
    }

    private static byte[] patchIpn(byte[] raw) {
        ClassNode cn = readClass(raw);
        int replaced = 0;
        for (String mName : IPN_METHODS) {
            MethodNode mn = requireMethod(cn, mName, "(Lorg/anti_ad/mc/ipnext/item/ItemStack;)" + ("getRoom".equals(mName) ? "I" : "Z"));
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && IPN_LOG.equals(mi.owner)
                        && "warn".equals(mi.name)
                        && "(Ljava/lang/String;)V".equals(mi.desc)) {
                    mi.name = "debug";
                    replaced++;
                }
            }
        }
        if (replaced != 3) {
            throw new IllegalStateException("Expected 3 Log.warn calls in ItemStackExtensionsKt, replaced " + replaced);
        }
        if (!hasField(cn, IPN_MARKER, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    IPN_MARKER, "Z", null, Integer.valueOf(1)));
        }
        return writeClass(raw, cn);
    }

    // =========================================================================
    // 6. Iris MixinSystemReport (shutdown watchdog NoClassDefFoundError guard)
    // =========================================================================

    private static final String IRIS_MIXIN_SR = "net/irisshaders/iris/mixin/MixinSystemReport";
    private static final String IRIS_CLS = "net/irisshaders/iris/Iris";
    private static final String SHADER_PACK = "net/irisshaders/iris/shaderpack/ShaderPack";
    private static final String FILL_DESC = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    private static boolean hasThrowableCatch(MethodNode mn) {
        if (mn.tryCatchBlocks == null) return false;
        for (TryCatchBlockNode tcb : mn.tryCatchBlocks) {
            if ("java/lang/Throwable".equals(tcb.type)) return true;
        }
        return false;
    }

    private static boolean isIrisSysReportPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode fill = requireMethod(cn, "fillSystemDetails", FILL_DESC);
        MethodNode lam0 = requireMethod(cn, "lambda$fillSystemDetails$0", "()Ljava/lang/Object;");
        return hasThrowableCatch(fill)
                && hasThrowableCatch(lam0)
                && callsMethod(lam0, INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z");
    }

    private static byte[] patchIrisSysReport(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!IRIS_MIXIN_SR.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        // 1. Guard fillSystemDetails(CallbackInfo) with try { ... } catch (Throwable ignored) {}
        //    Preserve all existing annotations (@Inject in RuntimeVisibleAnnotations!) untouched.
        MethodNode fill = requireMethod(cn, "fillSystemDetails", FILL_DESC);
        if (!hasThrowableCatch(fill)) {
            LabelNode lStart = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            fill.instructions.insert(lStart);
            InsnList tail = new InsnList();
            tail.add(lEnd);
            tail.add(lCatch);
            tail.add(new FrameNode(F_FULL, 2,
                    new Object[] { IRIS_MIXIN_SR, "org/spongepowered/asm/mixin/injection/callback/CallbackInfo" },
                    1, new Object[] { "java/lang/Throwable" }));
            tail.add(new InsnNode(POP));
            tail.add(new InsnNode(RETURN));
            fill.instructions.add(tail);
            fill.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, "java/lang/Throwable"));
        }

        // 2. Rewrite lambda$fillSystemDetails$0() cleanly:
        //    try {
        //        String name = Iris.getCurrentPackName();
        //        if (name == null) return "none";
        //        StringBuilder sb = new StringBuilder(name);
        //        if (Iris.isFallback()) sb.append(" (fallback)");
        //        Optional opt = Iris.getCurrentPack();
        //        if (opt != null && opt.isPresent()) {
        //            try {
        //                Object pack = opt.get();
        //                if (pack != null) {
        //                    lambda$fillSystemDetails$1(sb, (ShaderPack) pack);
        //                }
        //            } catch (Throwable ignored) {
        //                sb.append("\n\t\t(profile unavailable during shutdown)");
        //            }
        //        }
        //        return sb.toString();
        //    } catch (Throwable t) {
        //        return "Unavailable (module closed)";
        //    }
        MethodNode lam0 = requireMethod(cn, "lambda$fillSystemDetails$0", "()Ljava/lang/Object;");
        lam0.instructions.clear();
        lam0.tryCatchBlocks.clear();
        lam0.localVariables = null;

        InsnList il = lam0.instructions;
        LabelNode lOuterStart = new LabelNode();
        LabelNode lOuterEnd = new LabelNode();
        LabelNode lOuterCatch = new LabelNode();
        LabelNode lNotNullName = new LabelNode();
        LabelNode lAfterFallback = new LabelNode();
        LabelNode lInnerStart = new LabelNode();
        LabelNode lInnerEnd = new LabelNode();
        LabelNode lInnerCatch = new LabelNode();
        LabelNode lAfterPack = new LabelNode();

        // Locals: 0=name(String), 1=sb(StringBuilder), 2=opt(Optional), 3=pack(Object)
        il.add(lOuterStart);
        il.add(new MethodInsnNode(INVOKESTATIC, IRIS_CLS, "getCurrentPackName", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(ASTORE, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNONNULL, lNotNullName));
        il.add(new LdcInsnNode("none"));
        il.add(new InsnNode(ARETURN));

        il.add(lNotNullName);
        il.add(new FrameNode(F_FULL, 1, new Object[] { "java/lang/String" }, 0, new Object[0]));
        il.add(new TypeInsnNode(NEW, "java/lang/StringBuilder"));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        il.add(new VarInsnNode(ASTORE, 1));

        il.add(new MethodInsnNode(INVOKESTATIC, IRIS_CLS, "isFallback", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lAfterFallback));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new LdcInsnNode(" (fallback)"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new InsnNode(POP));

        il.add(lAfterFallback);
        il.add(new FrameNode(F_FULL, 2, new Object[] { "java/lang/String", "java/lang/StringBuilder" }, 0, new Object[0]));
        il.add(new MethodInsnNode(INVOKESTATIC, IRIS_CLS, "getCurrentPack", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(ASTORE, 2));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lAfterPack));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lAfterPack));

        il.add(lInnerStart);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new JumpInsnNode(IFNULL, lInnerEnd));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(CHECKCAST, SHADER_PACK));
        il.add(new MethodInsnNode(INVOKESTATIC, IRIS_MIXIN_SR, "lambda$fillSystemDetails$1",
                "(Ljava/lang/StringBuilder;L" + SHADER_PACK + ";)V", false));
        il.add(lInnerEnd);
        il.add(new FrameNode(F_FULL, 3,
                new Object[] { "java/lang/String", "java/lang/StringBuilder", "java/util/Optional" },
                0, new Object[0]));
        il.add(new JumpInsnNode(GOTO, lAfterPack));

        il.add(lInnerCatch);
        il.add(new FrameNode(F_FULL, 3,
                new Object[] { "java/lang/String", "java/lang/StringBuilder", "java/util/Optional" },
                1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new LdcInsnNode("\n\t\t(profile unavailable during shutdown)"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "append",
                "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        il.add(new InsnNode(POP));

        il.add(lAfterPack);
        il.add(new FrameNode(F_FULL, 3,
                new Object[] { "java/lang/String", "java/lang/StringBuilder", "java/util/Optional" },
                0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        il.add(lOuterEnd);
        il.add(new InsnNode(ARETURN));

        il.add(lOuterCatch);
        il.add(new FrameNode(F_FULL, 0, new Object[0], 1, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));
        il.add(new LdcInsnNode("Unavailable (module closed)"));
        il.add(new InsnNode(ARETURN));

        // Inner try-catch MUST precede outer try-catch in exception table!
        lam0.tryCatchBlocks.add(new TryCatchBlockNode(lInnerStart, lInnerEnd, lInnerCatch, "java/lang/Throwable"));
        lam0.tryCatchBlocks.add(new TryCatchBlockNode(lOuterStart, lOuterEnd, lOuterCatch, "java/lang/Throwable"));

        return writeClass(raw, cn);
    }

    // =========================================================================
    // 7. NuclearCraft NCPFBuilder.translateIngredient(Ingredient) custom guard
    // =========================================================================

    private static final String NCPF_BUILDER = "com/nred/nuclearcraft/ncpf/NCPFBuilder";
    private static final String ING_CLS = "net/minecraft/world/item/crafting/Ingredient";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String NCPF_HELPER = "oalgo$safeValues";
    private static final String NCPF_HELPER_DESC = "(L" + ING_CLS + ";)L" + HOLDER_SET + ";";
    private static final String NCPF_TRANSLATE_DESC =
            "(L" + ING_CLS + ";)Lcom/nred/nuclearcraft/ncpf/element/NCPFElement;";

    private static boolean isNcpfPatched(byte[] raw) {
        ClassNode cn = readClass(raw);
        if (!hasMethod(cn, NCPF_HELPER, NCPF_HELPER_DESC)) return false;
        MethodNode mn = requireMethod(cn, "translateIngredient", NCPF_TRANSLATE_DESC);
        return callsMethod(mn, INVOKESTATIC, NCPF_BUILDER, NCPF_HELPER, NCPF_HELPER_DESC)
                && !callsMethod(mn, INVOKEVIRTUAL, ING_CLS, "getValues", "()L" + HOLDER_SET + ";");
    }

    private static byte[] patchNcpf(byte[] raw) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(cn, "translateIngredient", NCPF_TRANSLATE_DESC);
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && ING_CLS.equals(mi.owner)
                    && "getValues".equals(mi.name)
                    && ("()L" + HOLDER_SET + ";").equals(mi.desc)) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = NCPF_BUILDER;
                mi.name = NCPF_HELPER;
                mi.desc = NCPF_HELPER_DESC;
                mi.itf = false;
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 Ingredient.getValues() in NCPFBuilder.translateIngredient, replaced " + replaced);
        }

        // private static HolderSet oalgo$safeValues(Ingredient ing) {
        //     if (ing.isCustom()) return HolderSet.direct(ing.items().toList());
        //     return ing.getValues();
        // }
        MethodNode helper = new MethodNode(
                ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                NCPF_HELPER,
                NCPF_HELPER_DESC,
                null,
                null);
        InsnList il = helper.instructions;
        LabelNode lVanilla = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING_CLS, "isCustom", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lVanilla));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING_CLS, "items", "()Ljava/util/stream/Stream;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;", true));
        il.add(new MethodInsnNode(INVOKESTATIC, HOLDER_SET, "direct",
                "(Ljava/util/List;)L" + HOLDER_SET + "$Direct;", true));
        il.add(new InsnNode(ARETURN));
        il.add(lVanilla);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ING_CLS, "getValues", "()L" + HOLDER_SET + ";", false));
        il.add(new InsnNode(ARETURN));
        cn.methods.add(helper);

        return writeClass(raw, cn);
    }
}
"""


def parse_class_binary_check(data: bytes, label: str) -> None:
    """Verify class magic, major <= 69, and zero duplicate (name, desc) members."""
    if len(data) < 24 or data[:4] != b"\xca\xfe\xba\xbe":
        raise RuntimeError(f"{label}: invalid class magic")
    _minor, major, cp_count = struct.unpack_from(">HHH", data, 4)
    if major > MAX_CLASS_MAJOR:
        raise RuntimeError(f"{label}: classfile major {major} > {MAX_CLASS_MAJOR}")
    pos = 10
    utf8_pool: dict[int, str] = {}
    idx = 1
    while idx < cp_count:
        tag = data[pos]
        pos += 1
        if tag == 1:
            ln = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            utf8_pool[idx] = data[pos : pos + ln].decode("utf-8", errors="replace")
            pos += ln
        elif tag in (3, 4):
            pos += 4
        elif tag in (5, 6):
            pos += 8
            idx += 1
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
        elif tag in (9, 10, 11, 12, 17, 18):
            pos += 4
        elif tag == 15:
            pos += 3
        else:
            raise RuntimeError(f"{label}: unknown constant pool tag {tag}")
        idx += 1
    pos += 6
    iface_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2 + iface_count * 2
    for section in ("field", "method"):
        count = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        seen: set[tuple[str, str]] = set()
        for _ in range(count):
            _acc, name_idx, desc_idx, attr_count = struct.unpack_from(">HHHH", data, pos)
            pos += 8
            key = (utf8_pool.get(name_idx, f"#{name_idx}"), utf8_pool.get(desc_idx, f"#{desc_idx}"))
            if key in seen:
                raise RuntimeError(f"{label}: duplicate {section} {key[0]}{key[1]}")
            seen.add(key)
            for _ in range(attr_count):
                _aname, alen = struct.unpack_from(">HI", data, pos)
                pos += 6 + alen


def compile_tools(tmp: Path, javac: str, asm_cp: str) -> tuple[Path, dict[str, bytes]]:
    """Compile the ASM patcher and all injected helper classes with JDK 25 (--release 25)."""
    stub_dir = tmp / "stubs"
    helper_src_dir = tmp / "helper_src"
    helper_cls_dir = tmp / "helper_cls"
    patcher_cls_dir = tmp / "patcher_cls"
    for d in (stub_dir, helper_src_dir, helper_cls_dir, patcher_cls_dir):
        d.mkdir(parents=True, exist_ok=True)

    stub_files: list[str] = []
    for rel, body in HELPER_STUBS.items():
        p = stub_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8", newline="\n")
        stub_files.append(str(p))

    helper_sources: list[tuple[str, str]] = [
        ("com/github/alexthe666/citadel/server/generation/OalgoSurfaceRuleCache.java", CITADEL_CACHE_JAVA),
        ("com/terraformersmc/biolith/impl/biome/OalgoBiolithFlatTree.java", BIOLITH_FLAT_TREE_JAVA),
        ("com/teamabnormals/blueprint/core/registry/OalgoBlueprintRuleUtil.java", BLUEPRINT_UTIL_JAVA),
    ]
    for helper_internal, _ in RANDOM_SPREAD_SPECS.values():
        helper_sources.append((helper_internal + ".java", make_random_spread_helper_java(helper_internal)))

    src_paths: list[str] = []
    for rel, body in helper_sources:
        p = helper_src_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8", newline="\n")
        src_paths.append(str(p))

    c_helpers = subprocess.run(
        [javac, "--release", "25", "-encoding", "UTF-8", "-d", str(helper_cls_dir), *stub_files, *src_paths],
        capture_output=True,
        text=True,
        check=False,
    )
    if c_helpers.returncode != 0:
        raise RuntimeError(f"Helper javac failed:\n{c_helpers.stdout}\n{c_helpers.stderr}")

    helper_classes: dict[str, bytes] = {}
    stub_prefixes = tuple(k[:-5] for k in HELPER_STUBS.keys())
    for cls_file in sorted(helper_cls_dir.rglob("*.class")):
        rel = cls_file.relative_to(helper_cls_dir).as_posix()
        stem = rel[:-6]
        if any(stem == sp or stem.startswith(sp + "$") for sp in stub_prefixes):
            continue
        data = cls_file.read_bytes()
        parse_class_binary_check(data, rel)
        helper_classes[rel] = data

    patcher_src = tmp / "PatchWorldgenAndLogBlitz.java"
    patcher_src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
    c_patcher = subprocess.run(
        [javac, "--release", "25", "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(patcher_cls_dir), str(patcher_src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if c_patcher.returncode != 0:
        raise RuntimeError(f"Patcher javac failed:\n{c_patcher.stdout}\n{c_patcher.stderr}")

    return patcher_cls_dir, helper_classes


def rewrite_jar_with_additions(jar_path: Path, updates: dict[str, bytes]) -> None:
    """Atomically rewrite jar_path, replacing existing entries and deterministically appending new ones."""
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                if zi.filename in written:
                    raise RuntimeError(f"Duplicate entry in source JAR {jar_path.name}: {zi.filename}")
                written.add(zi.filename)
                data = updates.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)

            for name in sorted(updates.keys()):
                if name in written:
                    continue
                written.add(name)
                new_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                new_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, new_zi, updates[name])

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_asm_step(
    java: str,
    run_cp: str,
    td: Path,
    mode: str,
    kind: str,
    raw_bytes: bytes,
    tag: str,
    extra: str = "",
) -> tuple[str, bytes | None]:
    in_file = td / f"{tag}_in.class"
    out_file = td / f"{tag}_out.class"
    if out_file.exists():
        out_file.unlink()
    in_file.write_bytes(raw_bytes)
    cmd = [java, "-cp", run_cp, "PatchWorldgenAndLogBlitz", mode, kind, str(in_file), str(out_file)]
    if extra:
        cmd.append(extra)
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    status = ""
    for line in res.stdout.splitlines():
        if line.startswith("STATUS="):
            status = line.split("=", 1)[1].strip()
    if mode == "check":
        if res.returncode == 0 and status == "OK":
            return "OK", None
        if res.returncode == 1 and status == "PENDING":
            return "PENDING", None
        raise RuntimeError(f"ASM check failed ({kind}/{tag}): rc={res.returncode}\n{res.stdout}\n{res.stderr}")
    if res.returncode != 0:
        raise RuntimeError(f"ASM apply failed ({kind}/{tag}): rc={res.returncode}\n{res.stdout}\n{res.stderr}")
    if status == "PATCHED":
        out_bytes = out_file.read_bytes()
        parse_class_binary_check(out_bytes, f"{kind}/{tag}")
        return "PATCHED", out_bytes
    if status == "OK":
        return "OK", None
    raise RuntimeError(f"Unexpected ASM status '{status}' for {kind}/{tag}")


def helper_entries_for_jar(jar_name: str, all_helpers: dict[str, bytes]) -> dict[str, bytes]:
    prefixes: list[str] = []
    if jar_name == JAR_ALEXSCAVES:
        prefixes.append("com/github/alexthe666/citadel/server/generation/OalgoSurfaceRuleCache")
    elif jar_name == JAR_QUARK:
        prefixes.append("com/terraformersmc/biolith/impl/biome/OalgoBiolithFlatTree")
    elif jar_name == JAR_ABNORMALS:
        prefixes.append("com/teamabnormals/blueprint/core/registry/OalgoBlueprintRuleUtil")
    if jar_name in RANDOM_SPREAD_SPECS:
        prefixes.append(RANDOM_SPREAD_SPECS[jar_name][0])
    out: dict[str, bytes] = {}
    for k, v in all_helpers.items():
        stem = k[:-6]
        if any(stem == p or stem.startswith(p + "$") for p in prefixes):
            out[k] = v
    return out


def class_jobs_for_jar(jar_name: str) -> list[tuple[str, str, str]]:
    """Return list of (kind, class_entry, extra) for jar_name."""
    jobs: list[tuple[str, str, str]] = []
    if jar_name == JAR_ALEXSCAVES:
        jobs.append(("citadel_sr", "com/github/alexthe666/citadel/server/generation/SurfaceRulesManager.class", ""))
    elif jar_name == JAR_QUARK:
        jobs.append(("biolith_flat", "com/terraformersmc/biolith/impl/mixin/MixinClimateRTree.class", ""))
    elif jar_name == JAR_ABNORMALS:
        jobs.append(("bp_eval", "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$MergedRuleEvaluator.class", ""))
        jobs.append(("bp_src", "com/teamabnormals/blueprint/core/registry/BlueprintSurfaceRules$TransientMergedRuleSource.class", ""))
    elif jar_name == JAR_IPN:
        jobs.append(("ipn_informal", "org/anti_ad/mc/ipnext/item/ItemStackExtensionsKt.class", ""))
    elif jar_name == JAR_IRIS:
        jobs.append(("iris_sysreport", "net/irisshaders/iris/mixin/MixinSystemReport.class", ""))
    elif jar_name == JAR_TECHPOWER:
        jobs.append(("ncpf_custom_ing", "com/nred/nuclearcraft/ncpf/NCPFBuilder.class", ""))
    if jar_name in RANDOM_SPREAD_SPECS:
        helper_internal, targets = RANDOM_SPREAD_SPECS[jar_name]
        for t in targets:
            jobs.append(("random_spread", t + ".class", helper_internal))
    return jobs


def process_jar(
    jar_path: Path,
    mode: str,
    java: str,
    run_cp: str,
    td: Path,
    all_helpers: dict[str, bytes],
) -> tuple[bool, int]:
    """Process one JAR. Returns (all_ok, num_updates_written)."""
    jar_name = jar_path.name
    updates: dict[str, bytes] = {}
    pending_items: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())

        # 1. Injected helpers
        for entry, expected_bytes in sorted(helper_entries_for_jar(jar_name, all_helpers).items()):
            if entry not in names or zf.read(entry) != expected_bytes:
                pending_items.append(f"helper:{entry}")
                if mode == "apply":
                    updates[entry] = expected_bytes

        # 2. Trim PNG mirrors
        for src_entry, dst_entry in TRIM_MIRRORS.get(jar_name, ()):
            if src_entry not in names:
                raise FileNotFoundError(f"PRECONDITION_MISMATCH: missing {src_entry} in {jar_name}")
            src_bytes = zf.read(src_entry)
            if dst_entry not in names or zf.read(dst_entry) != src_bytes:
                pending_items.append(f"trim:{dst_entry}")
                if mode == "apply":
                    updates[dst_entry] = src_bytes

        # 3. Bytecode class patches
        for idx, (kind, entry, extra) in enumerate(class_jobs_for_jar(jar_name)):
            if entry not in names:
                raise FileNotFoundError(f"PRECONDITION_MISMATCH: missing {entry} in {jar_name}")
            raw = zf.read(entry)
            tag = f"{jar_name.replace('.', '_')}_{idx}"
            status, out_bytes = run_asm_step(java, run_cp, td, mode, kind, raw, tag, extra)
            if status == "PENDING":
                pending_items.append(f"{kind}:{entry}")
            elif status == "PATCHED":
                pending_items.append(f"{kind}:{entry}")
                assert out_bytes is not None
                updates[entry] = out_bytes

    if mode == "check":
        if not pending_items:
            print(f"[OK] {jar_name}")
            return True, 0
        print(f"[PENDING] {jar_name} ({len(pending_items)} items: {', '.join(pending_items[:4])}{'...' if len(pending_items) > 4 else ''})")
        return False, 0

    if updates:
        rewrite_jar_with_additions(jar_path, updates)
        # Re-verify post-apply check
        ok, _ = process_jar(jar_path, "check", java, run_cp, td, all_helpers)
        if not ok:
            raise RuntimeError(f"Post-apply check failed for {jar_name}")
        print(f"[APPLIED] {jar_name} (entries={len(updates)}, sha256={sha256_file(jar_path)})")
        return True, len(updates)

    print(f"[UP-TO-DATE] {jar_name} (sha256={sha256_file(jar_path)})")
    return True, 0


def collect_target_jars(paths: list[str], mods_dir: str | None, single_jar: str | None) -> list[Path]:
    raw_inputs: list[Path] = []
    if mods_dir:
        raw_inputs.append(Path(mods_dir))
    if single_jar:
        raw_inputs.append(Path(single_jar))
    for p in paths:
        raw_inputs.append(Path(p))
    if not raw_inputs:
        raise ValueError("Provide --mods <dir>, --jar <jar>, or positional jar/dir path(s)")

    target_set = set(ALL_TARGET_JARS)
    found: dict[str, Path] = {}
    for inp in raw_inputs:
        if inp.is_dir():
            for name in ALL_TARGET_JARS:
                cand = inp / name
                if cand.is_file() and name not in found:
                    found[name] = cand
        elif inp.is_file():
            if inp.name not in target_set:
                raise ValueError(f"Unsupported JAR for this patcher: {inp.name}")
            found[inp.name] = inp
        else:
            raise FileNotFoundError(f"Path not found: {inp}")
    return [found[name] for name in ALL_TARGET_JARS if name in found]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Exit 0 if all target JARs are patched, 1 if pending")
    mode_grp.add_argument("--apply", action="store_true", help="Apply patches idempotently and deterministically")
    parser.add_argument("--mods", default=None, help="Directory containing target mod JARs")
    parser.add_argument("--jar", default=None, help="Single target JAR path")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    parser.add_argument("paths", nargs="*", help="Target JAR file(s) or mods directory")
    args = parser.parse_args(argv)

    try:
        targets = collect_target_jars(args.paths, args.mods, args.jar)
        if not targets:
            print("ERROR: No matching target JARs found.", file=sys.stderr)
            return 2

        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
        mode = "check" if args.check else "apply"

        all_ok = True
        with tempfile.TemporaryDirectory(prefix="oalgo_w07_wg_") as td_str:
            td = Path(td_str)
            patcher_cls_dir, helper_classes = compile_tools(td, javac, asm_cp)
            run_cp = f"{patcher_cls_dir}{os.pathsep}{asm_cp}"
            for jar_path in targets:
                ok, _ = process_jar(jar_path, mode, java, run_cp, td, helper_classes)
                if not ok:
                    all_ok = False

        if args.check:
            return 0 if all_ok else 1
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
