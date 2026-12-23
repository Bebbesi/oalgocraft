#!/usr/bin/env python3
"""Deterministic 4-target ASM RAM & startup-time optimizer for MC 26.4.

Targets (--target):
  vs2       VS2-Suite-26.4.jar (preserves PR #322 MixinServerLevel and PR #329 OalgoVsInterner):
            1. Hooks both VsiBlockState.<init> call sites in
               MassDatapackResolver.registerAllBlockStates through
               OalgoVsInterner.internBlockState, collapsing 2.13M VsiBlockState
               instances (~51 MB) down to ~8K canonical instances.
            2. Replaces MassDatapackResolver.mcBlockStateToVs (2.13M-entry HashMap,
               ~85 MB of HashMap$Node + bucket table) with OalgoCompactBlockStateMap
               (short[] indexed by Block.getId -> 1-based palette index, ~4.7 MB,
               with overflow ConcurrentHashMap fallback). Deduplicated values()
               also cuts VsiCore.registerBlockStates iterations by ~250x.

  tacz      tacz-neoforge-26.4-1.2.0-hotfix2.jar:
            Removes the hardcoded "tacz".equals(namespace) eager-load bypass in
            ClientAssetsManager.lambda$reloadAndRegister${0,1} and
            ClientAssetLoadDispatcher.preload when ResourceConfig.ENABLE_LAZY_CLIENT_ASSET_LOAD
            is enabled (default true), so TaCZ gun/attachment/ammo Bedrock models
            and animations load on demand instead of retaining ~110-120 MB of
            unused BedrockVertex/Vector3f/FaceItem/AnimationKeyframes in Old-Gen.

  geckolib  geckolib-neoforge-26.4-5.6-alpha-1.jar:
            1. Converts GeckoLibResources.bakeAllResources to populate a thread-safe
               lazy-loading Map (OalgoLazyGeckoMap) instead of eagerly baking all
               772 models and 516 animations during startup reload (~95-115 MB saved
               + faster client reload).
            2. Interns BakedImmutableMathValue via OalgoGeckoInterner.internImmutable
               and shares a canonical empty MathValue[0] in Keyframe.<init>.

  azurelib  IronsSpellbooks-Suite-26.4.jar (preserves PR #300 and PR #349):
            1. Converts AzResourceCache.loadResources to populate a thread-safe
               lazy-loading Map (OalgoLazyAzMap) instead of eagerly parsing all
               584 geo/animation JSONs across 200+ mods during reload (~95-110 MB
               saved + faster client reload).
            2. Replaces new ObjectArrayList(0) in AzKeyframe's 4-arg constructor
               with Collections.emptyList().

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + javac --release 21
helper classes only; zero mixins added.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

DETERMINISTIC_DT = (2026, 4, 1, 0, 0, 0)

TARGET_SPECS: dict[str, dict[str, tuple[str, ...]]] = {
    "vs2": {
        "required": (
            "org/valkyrienskies/mod/common/config/MassDatapackResolver.class",
            "org/valkyrienskies/core/impl/api_impl/physics/blockstates/OalgoVsInterner.class",
        ),
        "modified": (
            "org/valkyrienskies/mod/common/config/MassDatapackResolver.class",
        ),
        "added": (
            "org/valkyrienskies/mod/common/config/OalgoCompactBlockStateMap.class",
            "org/valkyrienskies/mod/common/config/OalgoCompactBlockStateMap$ValuesView.class",
            "org/valkyrienskies/mod/common/config/OalgoCompactBlockStateMap$ValuesIterator.class",
            "org/valkyrienskies/mod/common/config/OalgoCompactBlockStateMap$EntrySetView.class",
        ),
    },
    "tacz": {
        "required": (
            "com/tacz/guns/client/resource/ClientAssetsManager.class",
            "com/tacz/guns/client/resource/ClientAssetLoadDispatcher.class",
        ),
        "modified": (
            "com/tacz/guns/client/resource/ClientAssetsManager.class",
            "com/tacz/guns/client/resource/ClientAssetLoadDispatcher.class",
        ),
        "added": (
            "com/tacz/guns/client/resource/OalgoTaczLazyHelper.class",
        ),
    },
    "geckolib": {
        "required": (
            "com/geckolib/cache/GeckoLibResources.class",
            "com/geckolib/loading/math/baked/BakedMathValue.class",
            "com/geckolib/cache/animation/Keyframe.class",
        ),
        "modified": (
            "com/geckolib/cache/GeckoLibResources.class",
            "com/geckolib/loading/math/baked/BakedMathValue.class",
            "com/geckolib/cache/animation/Keyframe.class",
        ),
        "added": (
            "com/geckolib/cache/OalgoLazyGeckoMap.class",
            "com/geckolib/cache/OalgoLazyGeckoMap$SourceEntry.class",
            "com/geckolib/cache/OalgoLazyGeckoMap$EntrySetView.class",
            "com/geckolib/cache/OalgoLazyGeckoMap$EntryIterator.class",
            "com/geckolib/cache/OalgoGeckoInterner.class",
        ),
    },
    "azurelib": {
        "required": (
            "mod/azure/azurelib/cache/AzResourceCache.class",
            "mod/azure/azurelib/animation/controller/keyframe/AzKeyframe.class",
        ),
        "modified": (
            "mod/azure/azurelib/cache/AzResourceCache.class",
            "mod/azure/azurelib/animation/controller/keyframe/AzKeyframe.class",
        ),
        "added": (
            "mod/azure/azurelib/cache/OalgoLazyAzMap.class",
            "mod/azure/azurelib/cache/OalgoLazyAzMap$EntrySetView.class",
            "mod/azure/azurelib/cache/OalgoLazyAzMap$EntryIterator.class",
        ),
    },
}

# ---------------------------------------------------------------------------
# Compile-only stub definitions (never placed in any output JAR)
# ---------------------------------------------------------------------------
HELPER_STUBS: dict[str, dict[str, str]] = {
    "vs2": {
        "net/minecraft/core/IdMapper.java": """
package net.minecraft.core;
import java.util.function.Consumer;
public class IdMapper<T> {
    public void forEach(Consumer<? super T> action) {}
    public int size() { return 0; }
}
""",
        "net/minecraft/world/level/block/state/BlockState.java": """
package net.minecraft.world.level.block.state;
public class BlockState {}
""",
        "net/minecraft/world/level/block/Block.java": """
package net.minecraft.world.level.block;
import net.minecraft.core.IdMapper;
import net.minecraft.world.level.block.state.BlockState;
public class Block {
    public static final IdMapper<BlockState> BLOCK_STATE_REGISTRY = new IdMapper<>();
    public static int getId(BlockState state) { return -1; }
}
""",
        "org/valkyrienskies/core/internal/physics/blockstates/VsiBlockState.java": """
package org.valkyrienskies.core.internal.physics.blockstates;
public final class VsiBlockState {}
""",
        "org/valkyrienskies/core/impl/api_impl/physics/blockstates/OalgoVsInterner.java": """
package org.valkyrienskies.core.impl.api_impl.physics.blockstates;
import org.valkyrienskies.core.internal.physics.blockstates.VsiBlockState;
public final class OalgoVsInterner {
    public static VsiBlockState internBlockState(VsiBlockState s) { return s; }
}
""",
    },
    "tacz": {
        "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public class Identifier {
    public String getNamespace() { return ""; }
}
""",
        "net/neoforged/neoforge/common/ModConfigSpec.java": """
package net.neoforged.neoforge.common;
public class ModConfigSpec {
    public static class BooleanValue {
        public Boolean get() { return Boolean.TRUE; }
    }
}
""",
        "com/tacz/guns/config/client/ResourceConfig.java": """
package com.tacz.guns.config.client;
import net.neoforged.neoforge.common.ModConfigSpec;
public class ResourceConfig {
    public static ModConfigSpec.BooleanValue ENABLE_LAZY_CLIENT_ASSET_LOAD;
}
""",
        "com/tacz/guns/client/resource/ClientAssetLoadTask.java": """
package com.tacz.guns.client.resource;
import java.util.concurrent.CompletableFuture;
public final class ClientAssetLoadTask<T> {
    public CompletableFuture<T> warmUp() { return null; }
}
""",
    },
    "geckolib": {
        "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public class Identifier {}
""",
        "net/minecraft/server/packs/resources/Resource.java": """
package net.minecraft.server.packs.resources;
public class Resource {}
""",
        "org/apache/commons/lang3/function/TriFunction.java": """
package org.apache.commons.lang3.function;
public interface TriFunction<T, U, V, R> {
    R apply(T t, U u, V v);
}
""",
        "org/apache/logging/log4j/Logger.java": """
package org.apache.logging.log4j;
public interface Logger {
    void error(String msg, Object p0, Object p1);
}
""",
        "com/geckolib/GeckoLibConstants.java": """
package com.geckolib;
import org.apache.logging.log4j.Logger;
public final class GeckoLibConstants {
    public static Logger LOGGER;
}
""",
        "com/geckolib/loading/loader/GeckoLibLoader.java": """
package com.geckolib.loading.loader;
public interface GeckoLibLoader<T> {}
""",
        "com/geckolib/cache/GeckoLibResources.java": """
package com.geckolib.cache;
import com.geckolib.loading.loader.GeckoLibLoader;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
public final class GeckoLibResources {
    public static Identifier stripPrefixAndSuffix(Identifier id) { return id; }
    public static GeckoLibLoader<?> findLoaderForFile(Identifier id, Resource res) { return null; }
}
""",
        "com/geckolib/loading/math/MathValue.java": """
package com.geckolib.loading.math;
public interface MathValue {}
""",
        "com/geckolib/loading/math/value/Constant.java": """
package com.geckolib.loading.math.value;
import com.geckolib.loading.math.MathValue;
public final class Constant implements MathValue {
    public double value() { return 0.0; }
}
""",
        "com/geckolib/loading/math/baked/BakedMathValue.java": """
package com.geckolib.loading.math.baked;
import com.geckolib.loading.math.MathValue;
public interface BakedMathValue extends MathValue {}
""",
        "com/geckolib/loading/math/baked/BakedImmutableMathValue.java": """
package com.geckolib.loading.math.baked;
import com.geckolib.loading.math.value.Constant;
public final class BakedImmutableMathValue implements BakedMathValue {
    public Constant constant() { return null; }
}
""",
    },
    "azurelib": {
        "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public class Identifier {
    public String getNamespace() { return ""; }
}
""",
        "org/apache/logging/log4j/Logger.java": """
package org.apache.logging.log4j;
public interface Logger {
    void error(String msg, Object p0, Object p1);
}
""",
        "mod/azure/azurelib/AzureLib.java": """
package mod.azure.azurelib;
import org.apache.logging.log4j.Logger;
public final class AzureLib {
    public static Logger LOGGER;
}
""",
        "mod/azure/azurelib/cache/AzResourceCache.java": """
package mod.azure.azurelib.cache;
import java.util.Set;
public abstract class AzResourceCache {
    public static Set<String> EXCLUDED_NAMESPACES;
}
""",
    },
}

# ---------------------------------------------------------------------------
# Runtime helper classes compiled with javac --release 21 and added to JARs
# ---------------------------------------------------------------------------
HELPER_SOURCES: dict[str, dict[str, str]] = {
    "vs2": {
        "org/valkyrienskies/mod/common/config/OalgoCompactBlockStateMap.java": """
package org.valkyrienskies.mod.common.config;

import java.util.AbstractCollection;
import java.util.AbstractMap;
import java.util.AbstractSet;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import org.valkyrienskies.core.impl.api_impl.physics.blockstates.OalgoVsInterner;
import org.valkyrienskies.core.internal.physics.blockstates.VsiBlockState;

public final class OalgoCompactBlockStateMap extends AbstractMap<BlockState, VsiBlockState> {
    private static final short[] EMPTY_SHORTS = new short[0];
    private static final Object[] EMPTY_OBJS = new Object[0];
    private static final int MAX_PALETTE = 65535;

    private volatile short[] idToPalette = EMPTY_SHORTS;
    private volatile Object[] paletteArr = EMPTY_OBJS;
    private volatile int paletteSize = 0;
    private volatile int arrayCount = 0;
    private final HashMap<VsiBlockState, Integer> paletteIndex = new HashMap<>(256);
    private final ConcurrentHashMap<BlockState, VsiBlockState> overflow = new ConcurrentHashMap<>();
    private final Collection<VsiBlockState> valuesView = new ValuesView();
    private final Set<Map.Entry<BlockState, VsiBlockState>> entrySetView = new EntrySetView();

    @Override
    public VsiBlockState get(Object key) {
        if (!(key instanceof BlockState)) {
            return null;
        }
        int id = Block.getId((BlockState) key);
        if (id >= 0) {
            short[] ids = this.idToPalette;
            if (id < ids.length) {
                int idx = ids[id] & 0xFFFF;
                if (idx != 0) {
                    Object[] pal = this.paletteArr;
                    int slot = idx - 1;
                    if (slot < pal.length) {
                        return (VsiBlockState) pal[slot];
                    }
                }
            }
        }
        return this.overflow.isEmpty() ? null : this.overflow.get(key);
    }

    @Override
    public boolean containsKey(Object key) {
        return get(key) != null;
    }

    @Override
    public int size() {
        return this.arrayCount + this.overflow.size();
    }

    @Override
    public synchronized VsiBlockState put(BlockState key, VsiBlockState value) {
        if (key == null) {
            return null;
        }
        VsiBlockState canonical = value == null ? null : OalgoVsInterner.internBlockState(value);
        int id = Block.getId(key);
        if (id < 0) {
            return canonical == null ? this.overflow.remove(key) : this.overflow.put(key, canonical);
        }

        VsiBlockState prev = null;
        short[] ids = this.idToPalette;
        int oldIdx = (id < ids.length) ? (ids[id] & 0xFFFF) : 0;
        if (oldIdx != 0) {
            prev = (VsiBlockState) this.paletteArr[oldIdx - 1];
        } else if (!this.overflow.isEmpty()) {
            prev = this.overflow.remove(key);
        }

        if (canonical == null) {
            if (oldIdx != 0) {
                ids[id] = 0;
                this.arrayCount = this.arrayCount - 1;
            }
            return prev;
        }

        Integer existingIdx = this.paletteIndex.get(canonical);
        int targetIdx;
        if (existingIdx != null) {
            targetIdx = existingIdx.intValue();
        } else if (this.paletteSize < MAX_PALETTE) {
            int nextSlot = this.paletteSize;
            Object[] pal = this.paletteArr;
            if (nextSlot >= pal.length) {
                int nextCap = pal.length == 0 ? 256 : Math.min(MAX_PALETTE, pal.length << 1);
                if (nextCap <= nextSlot) {
                    nextCap = nextSlot + 1;
                }
                pal = Arrays.copyOf(pal, nextCap);
            }
            pal[nextSlot] = canonical;
            this.paletteArr = pal;
            targetIdx = nextSlot + 1;
            this.paletteSize = targetIdx;
            this.paletteIndex.put(canonical, Integer.valueOf(targetIdx));
        } else {
            if (oldIdx != 0) {
                ids[id] = 0;
                this.arrayCount = this.arrayCount - 1;
            }
            this.overflow.put(key, canonical);
            return prev;
        }

        if (id >= ids.length) {
            int grown = ids.length == 0
                    ? Math.max(id + 1, 4096)
                    : Math.max(id + 1, ids.length + (ids.length >>> 2));
            ids = Arrays.copyOf(ids, grown);
            ids[id] = (short) targetIdx;
            this.idToPalette = ids;
        } else {
            ids[id] = (short) targetIdx;
        }
        if (oldIdx == 0) {
            this.arrayCount = this.arrayCount + 1;
        }
        return prev;
    }

    @Override
    public synchronized VsiBlockState remove(Object key) {
        if (!(key instanceof BlockState)) {
            return null;
        }
        return put((BlockState) key, null);
    }

    @Override
    public synchronized void clear() {
        this.idToPalette = EMPTY_SHORTS;
        this.paletteArr = EMPTY_OBJS;
        this.paletteSize = 0;
        this.arrayCount = 0;
        this.paletteIndex.clear();
        this.overflow.clear();
    }

    @Override
    public Collection<VsiBlockState> values() {
        return this.valuesView;
    }

    @Override
    public Set<Map.Entry<BlockState, VsiBlockState>> entrySet() {
        return this.entrySetView;
    }

    final class ValuesView extends AbstractCollection<VsiBlockState> {
        @Override
        public Iterator<VsiBlockState> iterator() {
            Object[] pal = OalgoCompactBlockStateMap.this.paletteArr;
            int pLen = Math.min(OalgoCompactBlockStateMap.this.paletteSize, pal.length);
            Iterator<VsiBlockState> overIt = OalgoCompactBlockStateMap.this.overflow.isEmpty()
                    ? null
                    : OalgoCompactBlockStateMap.this.overflow.values().iterator();
            return new ValuesIterator(pal, pLen, overIt);
        }

        @Override
        public int size() {
            return OalgoCompactBlockStateMap.this.paletteSize + OalgoCompactBlockStateMap.this.overflow.size();
        }
    }

    static final class ValuesIterator implements Iterator<VsiBlockState> {
        private final Object[] pal;
        private final int pLen;
        private int idx;
        private final Iterator<VsiBlockState> overIt;

        ValuesIterator(Object[] pal, int pLen, Iterator<VsiBlockState> overIt) {
            this.pal = pal;
            this.pLen = pLen;
            this.overIt = overIt;
        }

        @Override
        public boolean hasNext() {
            if (this.idx < this.pLen) {
                return true;
            }
            return this.overIt != null && this.overIt.hasNext();
        }

        @Override
        public VsiBlockState next() {
            if (this.idx < this.pLen) {
                return (VsiBlockState) this.pal[this.idx++];
            }
            if (this.overIt != null && this.overIt.hasNext()) {
                return this.overIt.next();
            }
            throw new NoSuchElementException();
        }
    }

    final class EntrySetView extends AbstractSet<Map.Entry<BlockState, VsiBlockState>> {
        @Override
        public Iterator<Map.Entry<BlockState, VsiBlockState>> iterator() {
            ArrayList<Map.Entry<BlockState, VsiBlockState>> list = new ArrayList<>(Math.min(size(), 1024));
            Block.BLOCK_STATE_REGISTRY.forEach((BlockState bs) -> {
                VsiBlockState vs = OalgoCompactBlockStateMap.this.get(bs);
                if (vs != null) {
                    list.add(new AbstractMap.SimpleImmutableEntry<>(bs, vs));
                }
            });
            if (!OalgoCompactBlockStateMap.this.overflow.isEmpty()) {
                for (Map.Entry<BlockState, VsiBlockState> e : OalgoCompactBlockStateMap.this.overflow.entrySet()) {
                    if (Block.getId(e.getKey()) < 0) {
                        list.add(e);
                    }
                }
            }
            return list.iterator();
        }

        @Override
        public int size() {
            return OalgoCompactBlockStateMap.this.size();
        }
    }
}
""",
    },
    "tacz": {
        "com/tacz/guns/client/resource/OalgoTaczLazyHelper.java": """
package com.tacz.guns.client.resource;

import com.tacz.guns.config.client.ResourceConfig;
import java.util.concurrent.CompletableFuture;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.common.ModConfigSpec;

public final class OalgoTaczLazyHelper {
    private OalgoTaczLazyHelper() {}

    public static boolean shouldEagerLoad(Identifier id) {
        if (id == null) {
            return false;
        }
        try {
            ModConfigSpec.BooleanValue cfg = ResourceConfig.ENABLE_LAZY_CLIENT_ASSET_LOAD;
            if (cfg != null && Boolean.FALSE.equals(cfg.get())) {
                return "tacz".equals(id.getNamespace());
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    public static CompletableFuture<?> preload(ClientAssetLoadTask<?> task, Identifier id) {
        if (task != null && id != null) {
            try {
                ModConfigSpec.BooleanValue cfg = ResourceConfig.ENABLE_LAZY_CLIENT_ASSET_LOAD;
                if (cfg != null && Boolean.FALSE.equals(cfg.get())) {
                    return task.warmUp();
                }
            } catch (Throwable ignored) {
            }
        }
        return CompletableFuture.completedFuture(null);
    }
}
""",
    },
    "geckolib": {
        "com/geckolib/cache/OalgoGeckoInterner.java": """
package com.geckolib.cache;

import com.geckolib.loading.math.MathValue;
import com.geckolib.loading.math.baked.BakedImmutableMathValue;
import com.geckolib.loading.math.value.Constant;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;

public final class OalgoGeckoInterner {
    private static final int MAX_CACHE = 65536;
    private static final ConcurrentHashMap<Long, BakedImmutableMathValue> IMMUTABLE_CACHE =
            new ConcurrentHashMap<>(512);
    public static final MathValue[] EMPTY_MATH_VALUES = new MathValue[0];

    private OalgoGeckoInterner() {}

    public static BakedImmutableMathValue internImmutable(BakedImmutableMathValue value) {
        if (value == null) {
            return null;
        }
        Constant c = value.constant();
        if (c == null) {
            return value;
        }
        Long key = Long.valueOf(Double.doubleToLongBits(c.value()));
        BakedImmutableMathValue existing = IMMUTABLE_CACHE.get(key);
        if (existing != null) {
            return existing;
        }
        if (IMMUTABLE_CACHE.size() >= MAX_CACHE) {
            return value;
        }
        existing = IMMUTABLE_CACHE.putIfAbsent(key, value);
        return existing != null ? existing : value;
    }

    public static MathValue[] toMathArray(List<MathValue> list) {
        if (list == null || list.isEmpty()) {
            return EMPTY_MATH_VALUES;
        }
        return list.toArray(EMPTY_MATH_VALUES);
    }
}
""",
        "com/geckolib/cache/OalgoLazyGeckoMap.java": """
package com.geckolib.cache;

import com.geckolib.GeckoLibConstants;
import com.geckolib.loading.loader.GeckoLibLoader;
import java.util.AbstractMap;
import java.util.AbstractSet;
import java.util.Collections;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Set;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.Resource;
import org.apache.commons.lang3.function.TriFunction;

public final class OalgoLazyGeckoMap<U, V> extends AbstractMap<Identifier, V> {
    private static final Object NULL_SENTINEL = new Object();

    private final Map<Identifier, SourceEntry> sources;
    private final ConcurrentHashMap<Identifier, Object> cache;
    private final TriFunction<GeckoLibLoader<U>, Identifier, Resource, U> deserializer;
    private final TriFunction<GeckoLibLoader<U>, Identifier, U, V> baker;
    private final Supplier<V> fallback;
    private final Set<Identifier> keySetView;
    private final Set<Map.Entry<Identifier, V>> entrySetView;

    static final class SourceEntry {
        final Identifier rawId;
        final Resource resource;

        SourceEntry(Identifier rawId, Resource resource) {
            this.rawId = rawId;
            this.resource = resource;
        }
    }

    private OalgoLazyGeckoMap(
            Map<Identifier, SourceEntry> sources,
            TriFunction<GeckoLibLoader<U>, Identifier, Resource, U> deserializer,
            TriFunction<GeckoLibLoader<U>, Identifier, U, V> baker,
            Supplier<V> fallback) {
        this.sources = sources;
        this.cache = new ConcurrentHashMap<>(Math.min(Math.max(16, sources.size() >>> 3), 256));
        this.deserializer = deserializer;
        this.baker = baker;
        this.fallback = fallback;
        this.keySetView = Collections.unmodifiableSet(sources.keySet());
        this.entrySetView = new EntrySetView();
    }

    public static <U, V> Map<Identifier, V> create(
            Map<Identifier, Resource> resources,
            String path,
            TriFunction<GeckoLibLoader<U>, Identifier, Resource, U> deserializer,
            TriFunction<GeckoLibLoader<U>, Identifier, U, V> baker,
            Supplier<V> fallback) {
        if (resources == null || resources.isEmpty()) {
            return Collections.emptyMap();
        }
        HashMap<Identifier, SourceEntry> sources = new HashMap<>(resources.size());
        for (Map.Entry<Identifier, Resource> e : resources.entrySet()) {
            Identifier rawId = e.getKey();
            Resource res = e.getValue();
            if (rawId == null || res == null) {
                continue;
            }
            Identifier stripped = GeckoLibResources.stripPrefixAndSuffix(rawId);
            if (sources.containsKey(stripped)) {
                if (GeckoLibConstants.LOGGER != null) {
                    GeckoLibConstants.LOGGER.error("Found duplicate GeckoLib resource in {}: {}", path, stripped);
                }
                continue;
            }
            sources.put(stripped, new SourceEntry(rawId, res));
        }
        return new OalgoLazyGeckoMap<>(sources, deserializer, baker, fallback);
    }

    @Override
    public int size() {
        return this.sources.size();
    }

    @Override
    public boolean isEmpty() {
        return this.sources.isEmpty();
    }

    @Override
    public boolean containsKey(Object key) {
        return key != null && this.sources.containsKey(key);
    }

    @Override
    public Set<Identifier> keySet() {
        return this.keySetView;
    }

    @Override
    @SuppressWarnings("unchecked")
    public V get(Object key) {
        if (!(key instanceof Identifier)) {
            return null;
        }
        Identifier id = (Identifier) key;
        Object cached = this.cache.get(id);
        if (cached != null) {
            return cached == NULL_SENTINEL ? null : (V) cached;
        }
        SourceEntry src = this.sources.get(id);
        if (src == null) {
            return null;
        }
        synchronized (src) {
            cached = this.cache.get(id);
            if (cached != null) {
                return cached == NULL_SENTINEL ? null : (V) cached;
            }
            V baked;
            try {
                GeckoLibLoader<U> loader = (GeckoLibLoader<U>) GeckoLibResources.findLoaderForFile(src.rawId, src.resource);
                U unbaked = this.deserializer.apply(loader, src.rawId, src.resource);
                baked = this.baker.apply(loader, src.rawId, unbaked);
            } catch (Throwable t) {
                Throwable cause = (t instanceof CompletionException && t.getCause() != null) ? t.getCause() : t;
                if (GeckoLibConstants.LOGGER != null) {
                    GeckoLibConstants.LOGGER.error("Error loading resource: {}", src.rawId, cause);
                }
                baked = this.fallback != null ? this.fallback.get() : null;
            }
            this.cache.put(id, baked != null ? baked : NULL_SENTINEL);
            return baked;
        }
    }

    @Override
    public Set<Map.Entry<Identifier, V>> entrySet() {
        return this.entrySetView;
    }

    final class EntrySetView extends AbstractSet<Map.Entry<Identifier, V>> {
        @Override
        public Iterator<Map.Entry<Identifier, V>> iterator() {
            return new EntryIterator(OalgoLazyGeckoMap.this.sources.keySet().iterator());
        }

        @Override
        public int size() {
            return OalgoLazyGeckoMap.this.sources.size();
        }
    }

    final class EntryIterator implements Iterator<Map.Entry<Identifier, V>> {
        private final Iterator<Identifier> keyIt;
        private Map.Entry<Identifier, V> nextEntry;

        EntryIterator(Iterator<Identifier> keyIt) {
            this.keyIt = keyIt;
            advance();
        }

        private void advance() {
            this.nextEntry = null;
            while (this.keyIt.hasNext()) {
                Identifier k = this.keyIt.next();
                V v = OalgoLazyGeckoMap.this.get(k);
                if (v != null) {
                    this.nextEntry = new AbstractMap.SimpleImmutableEntry<>(k, v);
                    return;
                }
            }
        }

        @Override
        public boolean hasNext() {
            return this.nextEntry != null;
        }

        @Override
        public Map.Entry<Identifier, V> next() {
            Map.Entry<Identifier, V> e = this.nextEntry;
            if (e == null) {
                throw new NoSuchElementException();
            }
            advance();
            return e;
        }
    }
}
""",
    },
    "azurelib": {
        "mod/azure/azurelib/cache/OalgoLazyAzMap.java": """
package mod.azure.azurelib.cache;

import java.util.AbstractMap;
import java.util.AbstractSet;
import java.util.Collections;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Locale;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import mod.azure.azurelib.AzureLib;
import net.minecraft.resources.Identifier;

public final class OalgoLazyAzMap<V> extends AbstractMap<Identifier, V> {
    private static final Object NULL_SENTINEL = new Object();

    private final Map<Identifier, Object> locks;
    private final ConcurrentHashMap<Identifier, Object> cache;
    private final Function<Identifier, V> loader;
    private final Set<Identifier> keySetView;
    private final Set<Map.Entry<Identifier, V>> entrySetView;

    private OalgoLazyAzMap(Map<Identifier, Object> locks, Function<Identifier, V> loader) {
        this.locks = locks;
        this.cache = new ConcurrentHashMap<>(Math.min(Math.max(16, locks.size() >>> 3), 256));
        this.loader = loader;
        this.keySetView = Collections.unmodifiableSet(locks.keySet());
        this.entrySetView = new EntrySetView();
    }

    public static <V> Map<Identifier, V> create(Map<Identifier, ?> resources, Function<Identifier, V> loader) {
        if (resources == null || resources.isEmpty()) {
            return Collections.emptyMap();
        }
        Set<String> excluded = AzResourceCache.EXCLUDED_NAMESPACES;
        HashMap<Identifier, Object> locks = new HashMap<>(resources.size());
        for (Identifier id : resources.keySet()) {
            if (id == null) {
                continue;
            }
            String ns = id.getNamespace();
            if (excluded != null && ns != null && excluded.contains(ns.toLowerCase(Locale.ROOT))) {
                continue;
            }
            locks.put(id, new Object());
        }
        if (locks.isEmpty()) {
            return Collections.emptyMap();
        }
        return new OalgoLazyAzMap<>(locks, loader);
    }

    @Override
    public int size() {
        return this.locks.size();
    }

    @Override
    public boolean isEmpty() {
        return this.locks.isEmpty();
    }

    @Override
    public boolean containsKey(Object key) {
        return key != null && this.locks.containsKey(key);
    }

    @Override
    public Set<Identifier> keySet() {
        return this.keySetView;
    }

    @Override
    @SuppressWarnings("unchecked")
    public V get(Object key) {
        if (!(key instanceof Identifier)) {
            return null;
        }
        Identifier id = (Identifier) key;
        Object cached = this.cache.get(id);
        if (cached != null) {
            return cached == NULL_SENTINEL ? null : (V) cached;
        }
        Object lock = this.locks.get(id);
        if (lock == null) {
            return null;
        }
        synchronized (lock) {
            cached = this.cache.get(id);
            if (cached != null) {
                return cached == NULL_SENTINEL ? null : (V) cached;
            }
            V value;
            try {
                value = this.loader.apply(id);
            } catch (Throwable t) {
                if (AzureLib.LOGGER != null) {
                    AzureLib.LOGGER.error("Failed to load {}: skipping", id, t);
                }
                value = null;
            }
            this.cache.put(id, value != null ? value : NULL_SENTINEL);
            return value;
        }
    }

    @Override
    public Set<Map.Entry<Identifier, V>> entrySet() {
        return this.entrySetView;
    }

    final class EntrySetView extends AbstractSet<Map.Entry<Identifier, V>> {
        @Override
        public Iterator<Map.Entry<Identifier, V>> iterator() {
            return new EntryIterator(OalgoLazyAzMap.this.locks.keySet().iterator());
        }

        @Override
        public int size() {
            return OalgoLazyAzMap.this.locks.size();
        }
    }

    final class EntryIterator implements Iterator<Map.Entry<Identifier, V>> {
        private final Iterator<Identifier> keyIt;
        private Map.Entry<Identifier, V> nextEntry;

        EntryIterator(Iterator<Identifier> keyIt) {
            this.keyIt = keyIt;
            advance();
        }

        private void advance() {
            this.nextEntry = null;
            while (this.keyIt.hasNext()) {
                Identifier k = this.keyIt.next();
                V v = OalgoLazyAzMap.this.get(k);
                if (v != null) {
                    this.nextEntry = new AbstractMap.SimpleImmutableEntry<>(k, v);
                    return;
                }
            }
        }

        @Override
        public boolean hasNext() {
            return this.nextEntry != null;
        }

        @Override
        public Map.Entry<Identifier, V> next() {
            Map.Entry<Identifier, V> e = this.nextEntry;
            if (e == null) {
                throw new NoSuchElementException();
            }
            advance();
            return e;
        }
    }
}
""",
    },
}

# ---------------------------------------------------------------------------
# OW2 ASM 9.x class transformer (ClassReader.accept(cn, 0) + COMPUTE_MAXS)
# ---------------------------------------------------------------------------
JAVA_ASM_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class EntitiesAnimRamPatcher implements Opcodes {
    // VS2
    private static final String VS_MDR = "org/valkyrienskies/mod/common/config/MassDatapackResolver";
    private static final String VS_BS = "org/valkyrienskies/core/internal/physics/blockstates/VsiBlockState";
    private static final String VS_BS_INIT_DESC =
            "(Lorg/valkyrienskies/core/api/physics/blockstates/SolidState;"
            + "Lorg/valkyrienskies/core/api/physics/blockstates/LiquidState;)V";
    private static final String VS_INTERNER =
            "org/valkyrienskies/core/impl/api_impl/physics/blockstates/OalgoVsInterner";
    private static final String VS_INTERN_BS_DESC = "(L" + VS_BS + ";)L" + VS_BS + ";";
    private static final String VS_COMPACT_MAP =
            "org/valkyrienskies/mod/common/config/OalgoCompactBlockStateMap";

    // TaCZ
    private static final String TACZ_CAM = "com/tacz/guns/client/resource/ClientAssetsManager";
    private static final String TACZ_DISP = "com/tacz/guns/client/resource/ClientAssetLoadDispatcher";
    private static final String TACZ_HELPER = "com/tacz/guns/client/resource/OalgoTaczLazyHelper";
    private static final String TACZ_EAGER_DESC = "(Lnet/minecraft/resources/Identifier;)Z";
    private static final String TACZ_PRELOAD_DESC =
            "(Lcom/tacz/guns/client/resource/ClientAssetLoadTask;Lnet/minecraft/resources/Identifier;)"
            + "Ljava/util/concurrent/CompletableFuture;";

    // GeckoLib
    private static final String GK_RES = "com/geckolib/cache/GeckoLibResources";
    private static final String GK_LAZY_MAP = "com/geckolib/cache/OalgoLazyGeckoMap";
    private static final String GK_INTERNER = "com/geckolib/cache/OalgoGeckoInterner";
    private static final String GK_BAKE_L1_DESC =
            "(Ljava/util/concurrent/Executor;"
            + "Lorg/apache/commons/lang3/function/TriFunction;"
            + "Lorg/apache/commons/lang3/function/TriFunction;"
            + "Ljava/util/function/Supplier;"
            + "Ljava/lang/String;"
            + "Ljava/util/Map;)Ljava/util/concurrent/CompletionStage;";
    private static final String GK_LAZY_CREATE_DESC =
            "(Ljava/util/Map;Ljava/lang/String;"
            + "Lorg/apache/commons/lang3/function/TriFunction;"
            + "Lorg/apache/commons/lang3/function/TriFunction;"
            + "Ljava/util/function/Supplier;)Ljava/util/Map;";
    private static final String GK_FIND_LOADER_DESC =
            "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/server/packs/resources/Resource;)"
            + "Lcom/geckolib/loading/loader/GeckoLibLoader;";
    private static final String GK_BAKED_MATH = "com/geckolib/loading/math/baked/BakedMathValue";
    private static final String GK_BAKED_IMM = "com/geckolib/loading/math/baked/BakedImmutableMathValue";
    private static final String GK_KEYFRAME = "com/geckolib/cache/animation/Keyframe";
    private static final String GK_KF_LIST_INIT =
            "(DDLcom/geckolib/loading/math/MathValue;Lcom/geckolib/loading/math/MathValue;"
            + "Lcom/geckolib/animation/object/EasingType;Ljava/util/List;)V";

    // AzureLib
    private static final String AZ_CACHE = "mod/azure/azurelib/cache/AzResourceCache";
    private static final String AZ_LAZY_MAP = "mod/azure/azurelib/cache/OalgoLazyAzMap";
    private static final String AZ_L2_DESC =
            "(Ljava/util/function/Function;Ljava/util/concurrent/Executor;Ljava/util/Map;)"
            + "Ljava/util/concurrent/CompletionStage;";
    private static final String AZ_CREATE_DESC =
            "(Ljava/util/Map;Ljava/util/function/Function;)Ljava/util/Map;";
    private static final String AZ_KEYFRAME =
            "mod/azure/azurelib/animation/controller/keyframe/AzKeyframe";
    private static final String AZ_KF4_DESC =
            "(DLmod/azure/azurelib/core/math/IValue;Lmod/azure/azurelib/core/math/IValue;"
            + "Lmod/azure/azurelib/animation/easing/AzEasingType;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: EntitiesAnimRamPatcher <vs2|tacz|geckolib|azurelib> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        boolean pending;
        switch (target) {
            case "vs2":
                pending = patchVs2(dir, apply);
                break;
            case "tacz":
                pending = patchTacz(dir, apply);
                break;
            case "geckolib":
                pending = patchGeckoLib(dir, apply);
                break;
            case "azurelib":
                pending = patchAzureLib(dir, apply);
                break;
            default:
                System.err.println("Unknown target: " + target);
                System.exit(2);
                return;
        }
        if (!apply) {
            System.exit(pending ? 1 : 0);
        }
    }

    private static ClassNode readClass(Path p) throws IOException {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path p, ClassNode cn) throws IOException {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(p.getParent());
        Files.write(p, cw.toByteArray());
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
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

    private static void clearMethodBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
    }

    // =========================================================================
    // Target 1: VS2-Suite-26.4.jar
    // =========================================================================
    private static boolean patchVs2(Path dir, boolean apply) throws IOException {
        Path pMdr = dir.resolve(VS_MDR + ".class");
        Path pCompact = dir.resolve(VS_COMPACT_MAP + ".class");
        ClassNode cn = readClass(pMdr);
        MethodNode mReg = requireMethod(cn, "registerAllBlockStates", "(Ljava/lang/Iterable;)V");
        MethodNode mClinit = requireMethod(cn, "<clinit>", "()V");

        List<MethodInsnNode> bsInits = new ArrayList<>();
        for (AbstractInsnNode n = mReg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && VS_BS.equals(mi.owner)
                    && "<init>".equals(mi.name)
                    && VS_BS_INIT_DESC.equals(mi.desc)) {
                bsInits.add(mi);
            }
        }
        if (bsInits.size() != 2) {
            throw new IllegalStateException("Expected 2 VsiBlockState.<init> in registerAllBlockStates, got " + bsInits.size());
        }

        boolean regDone = true;
        for (MethodInsnNode mi : bsInits) {
            AbstractInsnNode nxt = nextReal(mi);
            if (!(nxt instanceof MethodInsnNode call
                    && call.getOpcode() == INVOKESTATIC
                    && VS_INTERNER.equals(call.owner)
                    && "internBlockState".equals(call.name)
                    && VS_INTERN_BS_DESC.equals(call.desc))) {
                regDone = false;
                break;
            }
        }

        // Locate PUTSTATIC MassDatapackResolver.mcBlockStateToVs in <clinit>
        FieldInsnNode putMap = null;
        for (AbstractInsnNode n = mClinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == PUTSTATIC
                    && VS_MDR.equals(fi.owner)
                    && "mcBlockStateToVs".equals(fi.name)
                    && "Ljava/util/Map;".equals(fi.desc)) {
                putMap = fi;
                break;
            }
        }
        if (putMap == null) {
            throw new IllegalStateException("Missing PUTSTATIC mcBlockStateToVs in MassDatapackResolver.<clinit>");
        }
        AbstractInsnNode p1 = prevReal(putMap);
        if (p1 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && "java/util/Map".equals(ti.desc)) {
            p1 = prevReal(p1);
        }
        if (!(p1 instanceof MethodInsnNode mapInit && mapInit.getOpcode() == INVOKESPECIAL && "<init>".equals(mapInit.name) && "()V".equals(mapInit.desc))) {
            throw new IllegalStateException("Unexpected instruction before mcBlockStateToVs PUTSTATIC: " + p1);
        }
        AbstractInsnNode p2 = prevReal(mapInit);
        AbstractInsnNode p3 = prevReal(p2);
        if (!(p2 != null && p2.getOpcode() == DUP && p3 instanceof TypeInsnNode mapNew && mapNew.getOpcode() == NEW)) {
            throw new IllegalStateException("Expected NEW/DUP/<init> before mcBlockStateToVs PUTSTATIC");
        }

        boolean mapDone;
        if (VS_COMPACT_MAP.equals(mapNew.desc) && VS_COMPACT_MAP.equals(mapInit.owner)) {
            mapDone = true;
        } else if ("java/util/HashMap".equals(mapNew.desc) && "java/util/HashMap".equals(mapInit.owner)) {
            mapDone = false;
        } else {
            throw new IllegalStateException("Unexpected mcBlockStateToVs map type: " + mapNew.desc);
        }

        boolean helperExists = Files.isRegularFile(pCompact);
        if (regDone && mapDone && helperExists) {
            return false;
        }
        if (!apply) {
            return true;
        }

        boolean changed = false;
        if (!regDone) {
            for (MethodInsnNode mi : bsInits) {
                AbstractInsnNode nxt = nextReal(mi);
                if (!(nxt instanceof MethodInsnNode call
                        && call.getOpcode() == INVOKESTATIC
                        && VS_INTERNER.equals(call.owner)
                        && "internBlockState".equals(call.name)
                        && VS_INTERN_BS_DESC.equals(call.desc))) {
                    mReg.instructions.insert(
                            mi,
                            new MethodInsnNode(INVOKESTATIC, VS_INTERNER, "internBlockState", VS_INTERN_BS_DESC, false));
                }
            }
            changed = true;
        }
        if (!mapDone) {
            mapNew.desc = VS_COMPACT_MAP;
            mapInit.owner = VS_COMPACT_MAP;
            changed = true;
        }
        if (changed) {
            writeClass(pMdr, cn);
        }
        return true;
    }

    // =========================================================================
    // Target 2: tacz-neoforge-26.4-1.2.0-hotfix2.jar
    // =========================================================================
    private static boolean patchTacz(Path dir, boolean apply) throws IOException {
        Path pCam = dir.resolve(TACZ_CAM + ".class");
        Path pDisp = dir.resolve(TACZ_DISP + ".class");
        Path pHelper = dir.resolve(TACZ_HELPER + ".class");

        ClassNode cnCam = readClass(pCam);
        ClassNode cnDisp = readClass(pDisp);

        MethodNode mL0 = requireMethod(cnCam, "lambda$reloadAndRegister$0", TACZ_EAGER_DESC);
        MethodNode mL1 = requireMethod(cnCam, "lambda$reloadAndRegister$1", TACZ_EAGER_DESC);
        MethodNode mPre = requireMethod(cnDisp, "preload", TACZ_PRELOAD_DESC);

        boolean l0Done = hasCall(mL0, INVOKESTATIC, TACZ_HELPER, "shouldEagerLoad", TACZ_EAGER_DESC);
        boolean l1Done = hasCall(mL1, INVOKESTATIC, TACZ_HELPER, "shouldEagerLoad", TACZ_EAGER_DESC);
        boolean preDone = hasCall(mPre, INVOKESTATIC, TACZ_HELPER, "preload", TACZ_PRELOAD_DESC);
        boolean helperExists = Files.isRegularFile(pHelper);

        if (l0Done && l1Done && preDone && helperExists) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!l0Done || !l1Done) {
            for (MethodNode mn : new MethodNode[]{mL0, mL1}) {
                clearMethodBody(mn);
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(ALOAD, 0));
                il.add(new MethodInsnNode(INVOKESTATIC, TACZ_HELPER, "shouldEagerLoad", TACZ_EAGER_DESC, false));
                il.add(new InsnNode(IRETURN));
            }
            writeClass(pCam, cnCam);
        }
        if (!preDone) {
            clearMethodBody(mPre);
            InsnList il = mPre.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, TACZ_HELPER, "preload", TACZ_PRELOAD_DESC, false));
            il.add(new InsnNode(ARETURN));
            writeClass(pDisp, cnDisp);
        }
        return true;
    }

    // =========================================================================
    // Target 3: geckolib-neoforge-26.4-5.6-alpha-1.jar
    // =========================================================================
    private static boolean patchGeckoLib(Path dir, boolean apply) throws IOException {
        Path pRes = dir.resolve(GK_RES + ".class");
        Path pMath = dir.resolve(GK_BAKED_MATH + ".class");
        Path pKf = dir.resolve(GK_KEYFRAME + ".class");
        Path pLazy = dir.resolve(GK_LAZY_MAP + ".class");
        Path pIntern = dir.resolve(GK_INTERNER + ".class");

        ClassNode cnRes = readClass(pRes);
        ClassNode cnMath = readClass(pMath);
        ClassNode cnKf = readClass(pKf);

        MethodNode mFindLoader = requireMethod(cnRes, "findLoaderForFile", GK_FIND_LOADER_DESC);
        MethodNode mBakeL1 = requireMethod(cnRes, "lambda$bakeAllResources$1", GK_BAKE_L1_DESC);
        MethodNode mMathCreate = requireMethod(
                cnMath,
                "create",
                "(Lcom/geckolib/loading/math/MathValue;)L" + GK_BAKED_MATH + ";");
        MethodNode mKfInit = requireMethod(cnKf, "<init>", GK_KF_LIST_INIT);

        boolean findLoaderPublic = (mFindLoader.access & ACC_PUBLIC) != 0;
        boolean lazyDone = hasCall(mBakeL1, INVOKESTATIC, GK_LAZY_MAP, "create", GK_LAZY_CREATE_DESC);

        String internImmDesc = "(L" + GK_BAKED_IMM + ";)L" + GK_BAKED_IMM + ";";
        List<MethodInsnNode> immInits = new ArrayList<>();
        for (AbstractInsnNode n = mMathCreate.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && GK_BAKED_IMM.equals(mi.owner)
                    && "<init>".equals(mi.name)
                    && "(Lcom/geckolib/loading/math/value/Constant;)V".equals(mi.desc)) {
                immInits.add(mi);
            }
        }
        if (immInits.size() != 2) {
            throw new IllegalStateException("Expected 2 BakedImmutableMathValue.<init> in BakedMathValue.create, got " + immInits.size());
        }
        boolean mathDone = true;
        for (MethodInsnNode mi : immInits) {
            AbstractInsnNode nxt = nextReal(mi);
            if (!(nxt instanceof MethodInsnNode call
                    && call.getOpcode() == INVOKESTATIC
                    && GK_INTERNER.equals(call.owner)
                    && "internImmutable".equals(call.name)
                    && internImmDesc.equals(call.desc))) {
                mathDone = false;
                break;
            }
        }

        String toArrDesc = "(Ljava/util/List;)[Lcom/geckolib/loading/math/MathValue;";
        boolean kfDone = hasCall(mKfInit, INVOKESTATIC, GK_INTERNER, "toMathArray", toArrDesc);
        boolean helpersExist = Files.isRegularFile(pLazy) && Files.isRegularFile(pIntern);

        if (findLoaderPublic && lazyDone && mathDone && kfDone && helpersExist) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!findLoaderPublic || !lazyDone) {
            mFindLoader.access = (mFindLoader.access & ~(ACC_PRIVATE | ACC_PROTECTED)) | ACC_PUBLIC;
            clearMethodBody(mBakeL1);
            // args: 0=Executor, 1=deserializer, 2=baker, 3=fallback, 4=path, 5=Map<Identifier, Resource>
            InsnList il = mBakeL1.instructions;
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, GK_LAZY_MAP, "create", GK_LAZY_CREATE_DESC, false));
            il.add(new MethodInsnNode(
                    INVOKESTATIC,
                    "java/util/concurrent/CompletableFuture",
                    "completedFuture",
                    "(Ljava/lang/Object;)Ljava/util/concurrent/CompletableFuture;",
                    false));
            il.add(new InsnNode(ARETURN));
            writeClass(pRes, cnRes);
        }

        if (!mathDone) {
            for (MethodInsnNode mi : immInits) {
                AbstractInsnNode nxt = nextReal(mi);
                if (!(nxt instanceof MethodInsnNode call
                        && call.getOpcode() == INVOKESTATIC
                        && GK_INTERNER.equals(call.owner)
                        && "internImmutable".equals(call.name)
                        && internImmDesc.equals(call.desc))) {
                    mMathCreate.instructions.insert(
                            mi,
                            new MethodInsnNode(INVOKESTATIC, GK_INTERNER, "internImmutable", internImmDesc, false));
                }
            }
            writeClass(pMath, cnMath);
        }

        if (!kfDone) {
            // Replace ICONST_0; ANEWARRAY MathValue; INVOKEINTERFACE List.toArray; CHECKCAST [MathValue;
            MethodInsnNode toArrCall = null;
            for (AbstractInsnNode n = mKfInit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEINTERFACE
                        && "java/util/List".equals(mi.owner)
                        && "toArray".equals(mi.name)
                        && "([Ljava/lang/Object;)[Ljava/lang/Object;".equals(mi.desc)) {
                    toArrCall = mi;
                    break;
                }
            }
            if (toArrCall == null) {
                throw new IllegalStateException("Missing List.toArray in Keyframe.<init>");
            }
            AbstractInsnNode pNewArr = prevReal(toArrCall);
            AbstractInsnNode pZero = prevReal(pNewArr);
            AbstractInsnNode pCast = nextReal(toArrCall);
            if (!(pZero != null && pZero.getOpcode() == ICONST_0
                    && pNewArr instanceof TypeInsnNode ta && ta.getOpcode() == ANEWARRAY
                    && "com/geckolib/loading/math/MathValue".equals(ta.desc)
                    && pCast instanceof TypeInsnNode tc && tc.getOpcode() == CHECKCAST
                    && "[Lcom/geckolib/loading/math/MathValue;".equals(tc.desc))) {
                throw new IllegalStateException("Unexpected toArray sequence in Keyframe.<init>");
            }
            mKfInit.instructions.insertBefore(
                    pZero,
                    new MethodInsnNode(INVOKESTATIC, GK_INTERNER, "toMathArray", toArrDesc, false));
            mKfInit.instructions.remove(pZero);
            mKfInit.instructions.remove(pNewArr);
            mKfInit.instructions.remove(toArrCall);
            mKfInit.instructions.remove(pCast);
            writeClass(pKf, cnKf);
        }
        return true;
    }

    // =========================================================================
    // Target 4: IronsSpellbooks-Suite-26.4.jar (AzureLib)
    // =========================================================================
    private static boolean patchAzureLib(Path dir, boolean apply) throws IOException {
        Path pCache = dir.resolve(AZ_CACHE + ".class");
        Path pKf = dir.resolve(AZ_KEYFRAME + ".class");
        Path pLazy = dir.resolve(AZ_LAZY_MAP + ".class");

        ClassNode cnCache = readClass(pCache);
        ClassNode cnKf = readClass(pKf);

        MethodNode mL2 = requireMethod(cnCache, "lambda$loadResources$2", AZ_L2_DESC);
        MethodNode mKf4 = requireMethod(cnKf, "<init>", AZ_KF4_DESC);

        boolean lazyDone = hasCall(mL2, INVOKESTATIC, AZ_LAZY_MAP, "create", AZ_CREATE_DESC);
        boolean kfDone = hasCall(mKf4, INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;");
        boolean helperExists = Files.isRegularFile(pLazy);

        if (lazyDone && kfDone && helperExists) {
            return false;
        }
        if (!apply) {
            return true;
        }

        if (!lazyDone) {
            clearMethodBody(mL2);
            // args: 0=Function<Identifier, T> loader, 1=Executor, 2=Map<Identifier, Resource>
            InsnList il = mL2.instructions;
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESTATIC, AZ_LAZY_MAP, "create", AZ_CREATE_DESC, false));
            il.add(new MethodInsnNode(
                    INVOKESTATIC,
                    "java/util/concurrent/CompletableFuture",
                    "completedFuture",
                    "(Ljava/lang/Object;)Ljava/util/concurrent/CompletableFuture;",
                    false));
            il.add(new InsnNode(ARETURN));
            writeClass(pCache, cnCache);
        }

        if (!kfDone) {
            // Replace NEW ObjectArrayList; DUP; ICONST_0; INVOKESPECIAL ObjectArrayList.<init>(I)V
            MethodInsnNode oaInit = null;
            for (AbstractInsnNode n = mKf4.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKESPECIAL
                        && "it/unimi/dsi/fastutil/objects/ObjectArrayList".equals(mi.owner)
                        && "<init>".equals(mi.name)
                        && "(I)V".equals(mi.desc)) {
                    oaInit = mi;
                    break;
                }
            }
            if (oaInit == null) {
                throw new IllegalStateException("Missing ObjectArrayList.<init>(I)V in AzKeyframe 4-arg <init>");
            }
            AbstractInsnNode pZero = prevReal(oaInit);
            AbstractInsnNode pDup = prevReal(pZero);
            AbstractInsnNode pNew = prevReal(pDup);
            if (!(pZero != null && pZero.getOpcode() == ICONST_0
                    && pDup != null && pDup.getOpcode() == DUP
                    && pNew instanceof TypeInsnNode tn && tn.getOpcode() == NEW
                    && "it/unimi/dsi/fastutil/objects/ObjectArrayList".equals(tn.desc))) {
                throw new IllegalStateException("Unexpected ObjectArrayList construction sequence in AzKeyframe");
            }
            mKf4.instructions.insertBefore(
                    pNew,
                    new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            mKf4.instructions.remove(pNew);
            mKf4.instructions.remove(pDup);
            mKf4.instructions.remove(pZero);
            mKf4.instructions.remove(oaInit);
            writeClass(pKf, cnKf);
        }
        return true;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        repo_root.parent / "_build",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        for candidate in sorted(root.rglob("asm-*.jar"), reverse=True):
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif name.startswith("asm-") and not any(
                name.startswith(p) for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
            ) and asm_core is None:
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    bundled = repo_root.parent / "_build" / "jdk25" / "bin"
    javac_b = bundled / ("javac.exe" if os.name == "nt" else "javac")
    java_b = bundled / ("java.exe" if os.name == "nt" else "java")
    if javac_b.is_file() and java_b.is_file():
        return str(javac_b), str(java_b)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def compile_helpers(target: str, work_dir: pathlib.Path, javac: str) -> dict[str, bytes]:
    stub_src = work_dir / "_stubs_src"
    stub_cls = work_dir / "_stubs_cls"
    helper_src = work_dir / "_helper_src"
    helper_cls = work_dir / "_helper_cls"
    for d in (stub_src, stub_cls, helper_src, helper_cls):
        d.mkdir(parents=True, exist_ok=True)

    stub_files: list[str] = []
    for rel, code in sorted(HELPER_STUBS[target].items()):
        p = stub_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip("\n"), encoding="utf-8", newline="\n")
        stub_files.append(str(p))

    res_stub = subprocess.run(
        [javac, "--release", "21", "-g:none", "-d", str(stub_cls), *stub_files],
        capture_output=True,
        text=True,
    )
    if res_stub.returncode != 0:
        sys.stderr.write("Stub javac failed:\n" + res_stub.stdout + res_stub.stderr)
        raise RuntimeError(f"Stub javac failed with rc={res_stub.returncode}")

    helper_files: list[str] = []
    for rel, code in sorted(HELPER_SOURCES[target].items()):
        p = helper_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip("\n"), encoding="utf-8", newline="\n")
        helper_files.append(str(p))

    res_hlp = subprocess.run(
        [javac, "--release", "21", "-g:none", "-cp", str(stub_cls), "-d", str(helper_cls), *helper_files],
        capture_output=True,
        text=True,
    )
    if res_hlp.returncode != 0:
        sys.stderr.write("Helper javac failed:\n" + res_hlp.stdout + res_hlp.stderr)
        raise RuntimeError(f"Helper javac failed with rc={res_hlp.returncode}")

    compiled: dict[str, bytes] = {}
    for cls_path in sorted(helper_cls.rglob("*.class")):
        rel = cls_path.relative_to(helper_cls).as_posix()
        compiled[rel] = cls_path.read_bytes()

    expected = set(TARGET_SPECS[target]["added"])
    if set(compiled.keys()) != expected:
        raise RuntimeError(f"Compiled helpers mismatch for {target}: got={sorted(compiled)} expected={sorted(expected)}")
    return compiled


def run_asm(target: str, mode: str, work_dir: pathlib.Path, asm_jars: list[pathlib.Path], javac: str, java: str) -> int:
    tool_dir = work_dir / "_asm_tool"
    tool_dir.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = tool_dir / "EntitiesAnimRamPatcher.java"
    src.write_text(JAVA_ASM_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, "-d", str(tool_dir), str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(tool_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "EntitiesAnimRamPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(
    jar_path: pathlib.Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".ea_ram_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                written.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = additions.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
            for name in sorted(additions):
                if name in written:
                    continue
                new_info = zipfile.ZipInfo(name, date_time=DETERMINISTIC_DT)
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, additions[name])
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def handle_target(target: str, jar_path: pathlib.Path, apply: bool) -> int:
    spec = TARGET_SPECS[target]
    required = spec["required"]
    modified = spec["modified"]
    added = spec["added"]

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in required:
                if entry not in names:
                    print(f"ERROR: {jar_path.name} missing required entry {entry}", file=sys.stderr)
                    return 2
            extracted = {entry: zf.read(entry) for entry in modified}
            for entry in added:
                if entry in names:
                    extracted[entry] = zf.read(entry)
    except zipfile.BadZipFile as exc:
        print(f"ERROR: invalid JAR {jar_path}: {exc}", file=sys.stderr)
        return 2

    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()

    with tempfile.TemporaryDirectory(prefix=f"oalgo_{target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(target, "check", work_dir, asm_jars, javac, java)
        if not apply:
            if rc_check == 0:
                # Also verify all expected helper classes are present in the JAR
                missing_helpers = [e for e in added if not (work_dir / e).is_file()]
                if missing_helpers:
                    print(f"{jar_path.name} [{target}]: pending (missing helpers: {missing_helpers})")
                    return 1
                print(f"{jar_path.name} [{target}]: up-to-date")
            elif rc_check == 1:
                print(f"{jar_path.name} [{target}]: pending")
            return rc_check

        missing_helpers = [e for e in added if not (work_dir / e).is_file()]
        if rc_check == 0 and not missing_helpers:
            print(f"{jar_path.name} [{target}]: already up-to-date")
            return 0
        if rc_check not in (0, 1):
            return 2

        if rc_check == 1:
            rc_apply = run_asm(target, "apply", work_dir, asm_jars, javac, java)
            if rc_apply != 0:
                return 2

        additions = compile_helpers(target, work_dir, javac)
        replacements = {entry: (work_dir / entry).read_bytes() for entry in modified}
        rewrite_jar_deterministic(jar_path, replacements, additions)
        print(f"{jar_path.name} [{target}]: patched")
        return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Patch VS2 VsiBlockState/map, TaCZ lazy assets, GeckoLib lazy cache, and AzureLib lazy cache"
    )
    parser.add_argument("--target", required=True, choices=tuple(TARGET_SPECS.keys()))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Target JAR path")
    args = parser.parse_args(argv)

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    return handle_target(args.target, args.jar, args.apply)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
