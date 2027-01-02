#!/usr/bin/env python3
"""Wave 5 deterministic, idempotent OW2 ASM 9.x + JDK 25 patcher for JEI-Suite-26.4.jar (MC 26.4).

Implements:
1. Strict fingerprinted world/session invalidation (`OalgoJeiWorldFingerprint`):
   - SHA-256 fingerprint over sorted mod IDs+versions, active language & resource packs
     (plus `resourcepacks/` metadata), server-synced vs fallback RecipeMap topology
     (count + 256-bit order-independent multiset digest of id/class/serializer/group/placement),
     synced RegistryAccess tag topology (ITEM, BLOCK, FLUID, POTION, ENCHANTMENT tag keys &
     member digests), JEI search/filter/sort configs + JEI config file metadata, and
     OalgoCraft AgeLock state (`ClientState.age()`, `player.isCreative()`, `RulesManager.client()`
     resolved per-item age table + summary + `ages.json` metadata via public-API reflection —
     zero hard compile dep on oalgocraft-core!).
   - Session fingerprint additionally includes in-memory reload generation and server/world
     identity (`ServerData.ip`/`name`, `IntegratedServer.getWorldData().getLevelName()`,
     `ClientConnectionHelper.getServerBrand()`, `IConnectionToServer.isJeiOnServer()`) so
     wrong-server data or stale recipes can NEVER leak across worlds/servers.
2. Warm JEI session reuse across same-server reconnects (`OalgoJeiSessionCache`, target <= 3 s):
   - Snapshots clean post-prepare baseline ingredients per registered `IIngredientType` in
     `JeiStarter.oalgo$commitOnMain` BEFORE `Sending Runtime` runs (before AE2, KubeJS,
     EnderIO, Tinkers, and `AgeJeiPlugin` remove stacks at runtime).
   - Captures `JeiEventHandlers` in `NeoForgeGuiPlugin.registerRuntime` (`oalgo$lastHandlers`).
   - On normal disconnect (`JeiStarter.stop`), parks the live runtime/Lucene indexes/callbacks
     (subject to a free-heap guard and non-reload flag) instead of destroying them.
   - Evicts immediately on resource reload (`StartEventObserver.onResourceManagerReload`,
     `ResourceReloadHandler.onResourceManagerReload`), JEI restart (`StartEventObserver.restart`),
     memory pressure, or any fingerprint mismatch — running full `Internal.onRuntimeStopped()`,
     `OalgoSearchLifecycle.onJeiStopped()`, and all `IStopCallback.onRuntimeStopped()`.
   - On same-server reconnect HIT in `JeiStarter.start()`, restores any runtime-removed (and
     removes any runtime-added) ingredients in bulk, restores `JeiEventHandlers`, re-dispatches
     `Sending Runtime` to plugins (so AgeJeiPlugin/AE2/KubeJS cleanly re-apply for the new
     session), commits pending GUI events, and activates JEI with automatic fallback to cold
     async start on any error.
3. Persistent fingerprinted disk cache (`OalgoJeiSearchDiskCache`, target <= 15 s warm boot):
   - Stored atomically under `<gameDir>/.cache/oalgocraft/jei/` with CRC32 integrity verification,
     magic/version/fingerprint checks, auto-pruning (retains 2 most recent fingerprints), and
     async background persistence on a dedicated daemon thread.
   - Tier A (String Cache): caches per-ingredient display names, tooltips, tags, colors, and
     creative tab strings keyed by `(typeUid, id, deterministicUid)` and isolated by
     `ageMaskBucket` (`creative` vs `ageN` + age-rules digest) so `"???"` masked Age 1 names
     can NEVER poison Age 2+ or Creative buckets; plus in-memory memoization of
     `ListElementInfo.getModNames` (~300 mods instead of 82k regex+HashSet allocations).
   - Tier B (Persisted Lucene 10.5.0 ByteBuffersDirectory Segments): serializes `LuceneSearchStorage`
     directory files + exact `valueToElemPos` table verified by 256-bit `elementsOrderSha256`.
     On warm boot HIT, restores `ByteBuffersDirectory` + `DirectoryReader` + `IndexSearcher`
     directly in `ElementSearch.oalgo$rebuildIndexesParallel`, skipping `PrefixInfo.getStrings`
     and Lucene `IndexWriter` indexing completely.
   - Cooperative `OalgoJeiAsyncStart.isAborted()` checks (read-only; `OalgoJeiAsyncStart.class`
     is NOT modified!) in `IngredientListElementFactory` and `OalgoJeiSearchDiskCache`.
4. JAR cleanup:
   - Strips leaked root `module-info.class` (`org.apache.lucene.core@10.5.0` exporting
     unrelocated `org/apache/lucene/*` packages) from `JEI-Suite-26.4.jar`.

Hard invariants:
- Strictly disjoint classes from `w05-jei-core-fix` (`patch_jei_lag_and_cache_26_4.py`) and
  Wave 2 (`RecipeTransferButtonController$PinnedTransferState`).
- Preserves all prior `--check` anchors (`oalgo$s70Ram3Patched`, `OalgoSearchLifecycle`,
  `oalgo$INSTANCE`, `oalgo$pendingHandlers`, `oalgo$generation`, `oalgo$isStaleGen`, etc.).
- ClassReader.accept(cn, 0) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never
  EXPAND_FRAMES or COMPUTE_FRAMES), explicit F_FULL/F_SAME FrameNodes, CheckClassAdapter +
  Analyzer(BasicVerifier) + duplicate-member check + major <= 69 guard on ALL modified and
  synthesized classes, deterministic ZIP with ZIP_STORED preserved on nested JiJ JARs.

Usage:
  python -B port/tools/patch_jei_session_disk_cache_26_4.py --check <jar-or-mods-dir>
  python -B port/tools/patch_jei_session_disk_cache_26_4.py --apply <jar-or-mods-dir>
  python -B port/tools/patch_jei_session_disk_cache_26_4.py --self-test <jar-or-mods-dir>
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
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
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "JEI-Suite-26.4.jar"
MARKER_NAME = "oalgo$w5JeiCache26"
MARKER_BYTES = MARKER_NAME.encode("ascii")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

MODIFIED_CLASSES: tuple[str, ...] = (
    "mezz/jei/library/startup/JeiStarter.class",
    "mezz/jei/neoforge/startup/StartEventObserver.class",
    "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin.class",
    "mezz/jei/gui/startup/JeiGuiStarter.class",
    "mezz/jei/gui/startup/ResourceReloadHandler.class",
    "mezz/jei/common/search/OalgoSearchLifecycle.class",
    "mezz/jei/gui/ingredients/IngredientListElementFactory.class",
    "mezz/jei/gui/ingredients/ListElementInfo.class",
    "mezz/jei/gui/search/ElementSearch.class",
    "mezz/jei/common/search/LuceneSearchStorage.class",
    "mezz/jei/common/search/LuceneSearchStorageBuilder.class",
)

NEW_CLASSES: tuple[str, ...] = (
    "mezz/jei/library/startup/OalgoJeiWorldFingerprint.class",
    "mezz/jei/library/startup/OalgoJeiSessionCache.class",
    "mezz/jei/gui/search/OalgoJeiSearchDiskCache.class",
)

STRIPPED_ENTRIES: tuple[str, ...] = (
    "module-info.class",
)

# ---------------------------------------------------------------------------
# Compile-only minimal MC 26.4 / NeoForge / Log4j stubs (NEVER packaged!)
# Every descriptor matches MC 26.4 / NeoForge 26.4.0.32-beta verified by javap.
# ---------------------------------------------------------------------------
COMPILE_STUBS: dict[str, str] = {
    "org/apache/logging/log4j/Logger.java": r"""
package org.apache.logging.log4j;
public interface Logger {
    void info(String message);
    void info(String message, Object p0);
    void info(String message, Object p0, Object p1);
    void info(String message, Object p0, Object p1, Object p2);
    void info(String message, Object p0, Object p1, Object p2, Object p3);
    void info(String message, Object p0, Object p1, Object p2, Object p3, Object p4);
    void info(String message, Object p0, Object p1, Object p2, Object p3, Object p4, Object p5);
    void info(String message, Object... params);
    void warn(String message);
    void warn(String message, Object p0);
    void warn(String message, Throwable t);
    void warn(String message, Object p0, Object p1);
    void debug(String message);
    void debug(String message, Object p0);
    void debug(String message, Object p0, Object p1);
}
""",
    "org/apache/logging/log4j/LogManager.java": r"""
package org.apache.logging.log4j;
public final class LogManager {
    public static Logger getLogger() { return null; }
    public static Logger getLogger(Class<?> clazz) { return null; }
}
""",
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public final class Identifier {
    public String getNamespace() { return ""; }
    public String getPath() { return ""; }
    @Override public String toString() { return ""; }
}
""",
    "net/minecraft/resources/ResourceKey.java": r"""
package net.minecraft.resources;
public class ResourceKey<T> {
    public Identifier identifier() { return null; }
}
""",
    "net/minecraft/tags/TagKey.java": r"""
package net.minecraft.tags;
import net.minecraft.resources.Identifier;
public final class TagKey<T> {
    public Identifier location() { return null; }
}
""",
    "net/minecraft/core/Holder.java": r"""
package net.minecraft.core;
import java.util.Optional;
import net.minecraft.resources.ResourceKey;
public interface Holder<T> {
    T value();
    Optional<ResourceKey<T>> unwrapKey();
}
""",
    "net/minecraft/core/HolderSet.java": r"""
package net.minecraft.core;
import java.util.Iterator;
import java.util.List;
import net.minecraft.tags.TagKey;
public interface HolderSet<T> extends Iterable<Holder<T>> {
    int size();
    abstract class ListBacked<T> implements HolderSet<T> {
        @Override public int size() { return 0; }
        @Override public Iterator<Holder<T>> iterator() { return null; }
    }
    class Named<T> extends ListBacked<T> {
        public TagKey<T> key() { return null; }
        public List<Holder<T>> contents() { return null; }
    }
}
""",
    "net/minecraft/core/IdMap.java": r"""
package net.minecraft.core;
public interface IdMap<T> extends Iterable<T> {
    int size();
}
""",
    "net/minecraft/core/Registry.java": r"""
package net.minecraft.core;
import java.util.stream.Stream;
import net.minecraft.resources.Identifier;
public interface Registry<T> extends IdMap<T> {
    Identifier getKey(T value);
    Stream<HolderSet.Named<T>> getTags();
}
""",
    "net/minecraft/core/RegistryAccess.java": r"""
package net.minecraft.core;
import java.util.Optional;
import net.minecraft.resources.ResourceKey;
public interface RegistryAccess {
    <E> Optional<Registry<E>> lookup(ResourceKey<? extends Registry<? extends E>> key);
}
""",
    "net/minecraft/world/item/Item.java": r"""
package net.minecraft.world.item;
public class Item {}
""",
    "net/minecraft/world/item/ItemStack.java": r"""
package net.minecraft.world.item;
public final class ItemStack {}
""",
    "net/minecraft/world/level/block/Block.java": r"""
package net.minecraft.world.level.block;
public class Block {}
""",
    "net/minecraft/world/level/material/Fluid.java": r"""
package net.minecraft.world.level.material;
public class Fluid {}
""",
    "net/minecraft/world/item/alchemy/Potion.java": r"""
package net.minecraft.world.item.alchemy;
public class Potion {}
""",
    "net/minecraft/world/item/enchantment/Enchantment.java": r"""
package net.minecraft.world.item.enchantment;
public class Enchantment {}
""",
    "net/minecraft/core/registries/Registries.java": r"""
package net.minecraft.core.registries;
import net.minecraft.core.Registry;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.alchemy.Potion;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.material.Fluid;
public final class Registries {
    public static final ResourceKey<Registry<Item>> ITEM = null;
    public static final ResourceKey<Registry<Block>> BLOCK = null;
    public static final ResourceKey<Registry<Fluid>> FLUID = null;
    public static final ResourceKey<Registry<Potion>> POTION = null;
    public static final ResourceKey<Registry<Enchantment>> ENCHANTMENT = null;
}
""",
    "net/minecraft/world/item/crafting/Ingredient.java": r"""
package net.minecraft.world.item.crafting;
public final class Ingredient {}
""",
    "net/minecraft/world/item/crafting/PlacementInfo.java": r"""
package net.minecraft.world.item.crafting;
import java.util.List;
public class PlacementInfo {
    public List<Ingredient> ingredients() { return null; }
}
""",
    "net/minecraft/world/item/crafting/RecipeType.java": r"""
package net.minecraft.world.item.crafting;
public interface RecipeType<T extends Recipe<?>> {}
""",
    "net/minecraft/world/item/crafting/RecipeSerializer.java": r"""
package net.minecraft.world.item.crafting;
public interface RecipeSerializer<T extends Recipe<?>> {}
""",
    "net/minecraft/world/item/crafting/Recipe.java": r"""
package net.minecraft.world.item.crafting;
public interface Recipe<T> {
    String group();
    RecipeSerializer<? extends Recipe<T>> getSerializer();
    RecipeType<? extends Recipe<T>> getType();
    PlacementInfo placementInfo();
}
""",
    "net/minecraft/world/item/crafting/RecipeHolder.java": r"""
package net.minecraft.world.item.crafting;
import net.minecraft.resources.ResourceKey;
public final class RecipeHolder<T extends Recipe<?>> {
    public ResourceKey<Recipe<?>> id() { return null; }
    public T value() { return null; }
}
""",
    "net/minecraft/world/item/crafting/RecipeMap.java": r"""
package net.minecraft.world.item.crafting;
import java.util.Collection;
public class RecipeMap {
    public static final RecipeMap EMPTY = null;
    public Collection<RecipeHolder<?>> values() { return null; }
}
""",
    "net/minecraft/client/multiplayer/ClientLevel.java": r"""
package net.minecraft.client.multiplayer;
import net.minecraft.core.RegistryAccess;
public class ClientLevel {
    public RegistryAccess registryAccess() { return null; }
}
""",
    "net/minecraft/client/multiplayer/ServerData.java": r"""
package net.minecraft.client.multiplayer;
public class ServerData {
    public String name;
    public String ip;
}
""",
    "net/minecraft/world/entity/player/Player.java": r"""
package net.minecraft.world.entity.player;
public class Player {
    public boolean isCreative() { return false; }
}
""",
    "net/minecraft/client/player/AbstractClientPlayer.java": r"""
package net.minecraft.client.player;
import net.minecraft.world.entity.player.Player;
public abstract class AbstractClientPlayer extends Player {}
""",
    "net/minecraft/client/player/LocalPlayer.java": r"""
package net.minecraft.client.player;
public class LocalPlayer extends AbstractClientPlayer {}
""",
    "net/minecraft/world/level/storage/WorldData.java": r"""
package net.minecraft.world.level.storage;
public interface WorldData {
    String getLevelName();
}
""",
    "net/minecraft/server/MinecraftServer.java": r"""
package net.minecraft.server;
import net.minecraft.world.level.storage.WorldData;
public abstract class MinecraftServer {
    public WorldData getWorldData() { return null; }
}
""",
    "net/minecraft/client/server/IntegratedServer.java": r"""
package net.minecraft.client.server;
import net.minecraft.server.MinecraftServer;
public class IntegratedServer extends MinecraftServer {}
""",
    "net/minecraft/client/resources/language/LanguageManager.java": r"""
package net.minecraft.client.resources.language;
public class LanguageManager {
    public String getSelected() { return "en_us"; }
}
""",
    "net/minecraft/server/packs/repository/PackRepository.java": r"""
package net.minecraft.server.packs.repository;
import java.util.Collection;
public class PackRepository {
    public Collection<String> getSelectedIds() { return null; }
}
""",
    "net/minecraft/server/packs/resources/ResourceManager.java": r"""
package net.minecraft.server.packs.resources;
public interface ResourceManager {}
""",
    "net/minecraft/client/Minecraft.java": r"""
package net.minecraft.client;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.resources.language.LanguageManager;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.server.packs.repository.PackRepository;
public class Minecraft {
    public ClientLevel level;
    public LocalPlayer player;
    public static Minecraft getInstance() { return null; }
    public LanguageManager getLanguageManager() { return null; }
    public PackRepository getResourcePackRepository() { return null; }
    public ServerData getCurrentServer() { return null; }
    public IntegratedServer getSingleplayerServer() { return null; }
}
""",
    "org/apache/maven/artifact/versioning/ArtifactVersion.java": r"""
package org.apache.maven.artifact.versioning;
public interface ArtifactVersion extends Comparable<ArtifactVersion> {}
""",
    "net/neoforged/neoforgespi/language/IModInfo.java": r"""
package net.neoforged.neoforgespi.language;
import org.apache.maven.artifact.versioning.ArtifactVersion;
public interface IModInfo {
    String getModId();
    ArtifactVersion getVersion();
}
""",
    "net/neoforged/fml/ModList.java": r"""
package net.neoforged.fml;
import java.util.List;
import net.neoforged.neoforgespi.language.IModInfo;
public class ModList {
    public static ModList get() { return null; }
    public List<IModInfo> getMods() { return null; }
}
""",
    "net/neoforged/fml/loading/FMLPaths.java": r"""
package net.neoforged.fml.loading;
import java.nio.file.Path;
public enum FMLPaths {
    GAMEDIR, CONFIGDIR;
    public Path get() { return null; }
}
""",
}

# ---------------------------------------------------------------------------
# New Helper Class 1: mezz.jei.library.startup.OalgoJeiWorldFingerprint
# ---------------------------------------------------------------------------
WORLD_FINGERPRINT_JAVA = r"""
package mezz.jei.library.startup;

import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicLong;
import java.util.stream.Stream;
import mezz.jei.common.Internal;
import mezz.jei.common.config.IClientConfig;
import mezz.jei.common.config.IClientConfigs;
import mezz.jei.common.config.IIngredientFilterConfig;
import mezz.jei.common.network.ClientConnectionHelper;
import mezz.jei.common.network.IConnectionToServer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.resources.language.LanguageManager;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Registry;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.packs.repository.PackRepository;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.crafting.PlacementInfo;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeHolder;
import net.minecraft.world.item.crafting.RecipeMap;
import net.minecraft.world.level.storage.WorldData;
import net.neoforged.fml.ModList;
import net.neoforged.fml.loading.FMLPaths;
import net.neoforged.neoforgespi.language.IModInfo;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

/**
 * Deterministic SHA-256 world & disk-cache fingerprinting for JEI warm session reuse
 * and persistent search disk caching. Guarantees strict invalidation on any mod,
 * recipe, tag, language, resourcepack, JEI config, server/world, or AgeLock change.
 */
public final class OalgoJeiWorldFingerprint {
    private static final Logger LOGGER = LogManager.getLogger();
    private static final AtomicLong RELOAD_GENERATION = new AtomicLong(0L);
    private static volatile byte[] cachedModListDigest;

    // Reflection handles for optional OalgoCraft AgeLock integration (zero hard dependency).
    private static volatile boolean ageReflectionProbed;
    private static volatile Method mClientStateAge;
    private static volatile Method mRulesManagerClient;
    private static volatile Method mItemAgesRules;
    private static volatile Method mItemAgesAgeItem;
    private static volatile Method mAgeRulesSummary;
    private static volatile Method mAgeRulesFallbackAge;
    private static volatile Method mAgeRulesMaxAge;
    private static volatile Method mAgeRulesExemptCreative;
    private static volatile Method mAgeRulesRawJson;

    private OalgoJeiWorldFingerprint() {}

    public static long getReloadGeneration() {
        return RELOAD_GENERATION.get();
    }

    public static long bumpReloadGeneration() {
        return RELOAD_GENERATION.incrementAndGet();
    }

    public static boolean isAgeMaskedHoverNameRisk(Minecraft mc) {
        try {
            probeAgeReflection();
            if (mClientStateAge == null) {
                return false;
            }
            if (mc != null && mc.player != null && mc.player.isCreative()) {
                return false;
            }
            int age = ((Integer) mClientStateAge.invoke(null)).intValue();
            int maxAge = 16;
            if (mRulesManagerClient != null && mItemAgesRules != null && mAgeRulesMaxAge != null) {
                Object itemAges = mRulesManagerClient.invoke(null);
                if (itemAges != null) {
                    Object rules = mItemAgesRules.invoke(itemAges);
                    if (rules != null) {
                        maxAge = ((Integer) mAgeRulesMaxAge.invoke(rules)).intValue();
                    }
                }
            }
            return age < maxAge;
        } catch (Throwable ignored) {
            return true;
        }
    }

    /**
     * Persistent disk-cache fingerprint (stable across JVM restarts for identical
     * mods, recipes, tags, language, resourcepacks, JEI filter/sort configs, and AgeLock state).
     */
    public static String computeDiskFingerprint(
            Minecraft mc,
            ClientLevel level,
            RegistryAccess registryAccess,
            IIngredientFilterConfig filterConfig) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            updateUtf(md, "OALGO_JEI_DISK_V1");
            updateModList(md);
            updateLanguageAndResourcePacks(md, mc);
            updateRecipeTopology(md);
            updateTagTopology(md, registryAccess);
            updateJeiConfigs(md, filterConfig);
            updateAgeLockState(md, mc, registryAccess);
            return toHexPrefix(md.digest(), 16);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-jei-cache] Failed to compute disk fingerprint: {}", t.toString());
            return null;
        }
    }

    /**
     * In-memory warm-session fingerprint (strictly scoped to current reload generation,
     * server/world identity, and full disk fingerprint so wrong-server data can NEVER leak).
     */
    public static String computeSessionFingerprint(
            Minecraft mc,
            ClientLevel level,
            RegistryAccess registryAccess,
            IConnectionToServer serverConnection) {
        try {
            IIngredientFilterConfig filterConfig = null;
            try {
                IClientConfigs configs = Internal.getClientConfigs();
                if (configs != null) {
                    filterConfig = configs.getIngredientFilterConfig();
                }
            } catch (Throwable ignored) {
            }
            String diskFp = computeDiskFingerprint(mc, level, registryAccess, filterConfig);
            if (diskFp == null) {
                return null;
            }
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            updateUtf(md, "OALGO_JEI_SESSION_V1");
            updateLong(md, RELOAD_GENERATION.get());
            updateUtf(md, diskFp);
            updateServerIdentity(md, mc, serverConnection);
            return toHexPrefix(md.digest(), 16);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-jei-cache] Failed to compute session fingerprint: {}", t.toString());
            return null;
        }
    }

    private static void updateModList(MessageDigest md) {
        byte[] cached = cachedModListDigest;
        if (cached == null) {
            try {
                MessageDigest modMd = MessageDigest.getInstance("SHA-256");
                ModList list = ModList.get();
                if (list != null) {
                    List<IModInfo> mods = list.getMods();
                    if (mods != null) {
                        ArrayList<String> entries = new ArrayList<>(mods.size());
                        for (int i = 0, n = mods.size(); i < n; i++) {
                            IModInfo info = mods.get(i);
                            if (info != null) {
                                String id = info.getModId();
                                Object ver = info.getVersion();
                                entries.add((id == null ? "" : id) + "@" + (ver == null ? "" : ver.toString()));
                            }
                        }
                        Collections.sort(entries);
                        updateInt(modMd, entries.size());
                        for (int i = 0, n = entries.size(); i < n; i++) {
                            updateUtf(modMd, entries.get(i));
                        }
                    }
                }
                cached = modMd.digest();
                cachedModListDigest = cached;
            } catch (Throwable ignored) {
                cached = new byte[0];
            }
        }
        md.update(cached);
    }

    private static void updateLanguageAndResourcePacks(MessageDigest md, Minecraft mc) {
        updateUtf(md, "LANG_RP");
        if (mc != null) {
            try {
                LanguageManager lm = mc.getLanguageManager();
                updateUtf(md, lm != null ? lm.getSelected() : "");
            } catch (Throwable ignored) {
                updateUtf(md, "lang_err");
            }
            try {
                PackRepository repo = mc.getResourcePackRepository();
                if (repo != null) {
                    Collection<String> selected = repo.getSelectedIds();
                    if (selected != null) {
                        updateInt(md, selected.size());
                        for (String id : selected) {
                            updateUtf(md, id);
                        }
                    }
                }
            } catch (Throwable ignored) {
                updateUtf(md, "rp_err");
            }
        }
        try {
            Path gameDir = FMLPaths.GAMEDIR.get();
            if (gameDir != null) {
                Path rpDir = gameDir.resolve("resourcepacks");
                if (Files.isDirectory(rpDir)) {
                    ArrayList<String> rpMeta = new ArrayList<>();
                    try (DirectoryStream<Path> ds = Files.newDirectoryStream(rpDir)) {
                        for (Path p : ds) {
                            try {
                                BasicFileAttributes attr = Files.readAttributes(p, BasicFileAttributes.class);
                                rpMeta.add(p.getFileName().toString()
                                        + "|" + (attr.isDirectory() ? "D" : "F")
                                        + "|" + attr.size()
                                        + "|" + attr.lastModifiedTime().toMillis());
                            } catch (Throwable ignored) {
                            }
                        }
                    }
                    Collections.sort(rpMeta);
                    updateInt(md, rpMeta.size());
                    for (int i = 0, n = rpMeta.size(); i < n; i++) {
                        updateUtf(md, rpMeta.get(i));
                    }
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static void updateRecipeTopology(MessageDigest md) {
        updateUtf(md, "RECIPES");
        try {
            boolean hasSynced = Internal.hasClientSyncedRecipes();
            boolean hasFallback = Internal.hasClientFallbackRecipes();
            md.update((byte) (hasSynced ? 1 : 0));
            md.update((byte) (hasFallback ? 1 : 0));
            RecipeMap map = Internal.getClientSyncedRecipes();
            if (map == null) {
                updateInt(md, -1);
                return;
            }
            Collection<RecipeHolder<?>> values = map.values();
            if (values == null) {
                updateInt(md, 0);
                return;
            }
            int count = values.size();
            updateInt(md, count);
            long xor1 = 0L;
            long sum1 = 0L;
            long xor2 = 0L;
            long sum2 = 0L;
            for (RecipeHolder<?> holder : values) {
                if (holder == null) {
                    continue;
                }
                long h = 0x9E3779B97F4A7C15L;
                ResourceKey<Recipe<?>> key = holder.id();
                if (key != null && key.identifier() != null) {
                    h = mixStr(h, key.identifier().toString());
                }
                Recipe<?> recipe = holder.value();
                if (recipe != null) {
                    h = mixStr(h, recipe.getClass().getName());
                    Object ser = recipe.getSerializer();
                    if (ser != null) {
                        h = mixStr(h, ser.getClass().getName());
                    }
                    String grp = recipe.group();
                    if (grp != null && !grp.isEmpty()) {
                        h = mixStr(h, grp);
                    }
                    try {
                        PlacementInfo pi = recipe.placementInfo();
                        if (pi != null && pi.ingredients() != null) {
                            h = mix64(h ^ pi.ingredients().size());
                        }
                    } catch (Throwable ignored) {
                    }
                }
                long h2 = mix64(h ^ 0xBF58476D1CE4E5B9L);
                xor1 ^= h;
                sum1 += h;
                xor2 ^= h2;
                sum2 += h2;
            }
            updateLong(md, xor1);
            updateLong(md, sum1);
            updateLong(md, xor2);
            updateLong(md, sum2);
        } catch (Throwable t) {
            updateUtf(md, "recipe_err:" + t.getClass().getName());
        }
    }

    private static void updateTagTopology(MessageDigest md, RegistryAccess registryAccess) {
        updateUtf(md, "TAGS");
        if (registryAccess == null) {
            updateInt(md, -1);
            return;
        }
        hashRegistryTags(md, "item", registryAccess, Registries.ITEM);
        hashRegistryTags(md, "block", registryAccess, Registries.BLOCK);
        hashRegistryTags(md, "fluid", registryAccess, Registries.FLUID);
        hashRegistryTags(md, "potion", registryAccess, Registries.POTION);
        hashRegistryTags(md, "enchantment", registryAccess, Registries.ENCHANTMENT);
    }

    private static <T> void hashRegistryTags(
            MessageDigest md,
            String label,
            RegistryAccess access,
            ResourceKey<Registry<T>> key) {
        updateUtf(md, label);
        if (key == null) {
            updateInt(md, -1);
            return;
        }
        try {
            Optional<Registry<T>> opt = access.lookup(key);
            if (opt.isEmpty()) {
                updateInt(md, -2);
                return;
            }
            Registry<T> reg = opt.get();
            updateInt(md, reg.size());
            final long[] acc = new long[5]; // [count, xor1, sum1, xor2, sum2]
            try (Stream<HolderSet.Named<T>> tags = reg.getTags()) {
                tags.forEach(named -> {
                    if (named == null) {
                        return;
                    }
                    long h = 0x517CC1B727220A95L;
                    if (named.key() != null && named.key().location() != null) {
                        h = mixStr(h, named.key().location().toString());
                    }
                    List<Holder<T>> contents = named.contents();
                    int sz = contents == null ? 0 : contents.size();
                    h = mix64(h ^ sz);
                    long elemXor = 0L;
                    long elemSum = 0L;
                    if (contents != null) {
                        for (int i = 0; i < sz; i++) {
                            Holder<T> holder = contents.get(i);
                            if (holder == null) {
                                continue;
                            }
                            long eh = 0xD1B54A32D192ED03L;
                            Optional<ResourceKey<T>> rk = holder.unwrapKey();
                            if (rk != null && rk.isPresent() && rk.get().identifier() != null) {
                                eh = mixStr(eh, rk.get().identifier().toString());
                            } else {
                                T val = holder.value();
                                if (val != null) {
                                    Identifier id = reg.getKey(val);
                                    if (id != null) {
                                        eh = mixStr(eh, id.toString());
                                    }
                                }
                            }
                            elemXor ^= eh;
                            elemSum += eh;
                        }
                    }
                    h = mix64(h ^ elemXor ^ Long.rotateLeft(elemSum, 17));
                    long h2 = mix64(h ^ 0x94D049BB133111EBL);
                    acc[0]++;
                    acc[1] ^= h;
                    acc[2] += h;
                    acc[3] ^= h2;
                    acc[4] += h2;
                });
            }
            updateLong(md, acc[0]);
            updateLong(md, acc[1]);
            updateLong(md, acc[2]);
            updateLong(md, acc[3]);
            updateLong(md, acc[4]);
        } catch (Throwable t) {
            updateUtf(md, "tag_err:" + t.getClass().getName());
        }
    }

    private static void updateJeiConfigs(MessageDigest md, IIngredientFilterConfig filterConfig) {
        updateUtf(md, "JEI_CFG");
        try {
            IIngredientFilterConfig fc = filterConfig;
            IClientConfig cc = null;
            IClientConfigs configs = Internal.getClientConfigs();
            if (configs != null) {
                if (fc == null) {
                    fc = configs.getIngredientFilterConfig();
                }
                cc = configs.getClientConfig();
            }
            if (fc != null) {
                updateUtf(md, String.valueOf(fc.modNameSearchMode().get()));
                updateUtf(md, String.valueOf(fc.tooltipSearchMode().get()));
                updateUtf(md, String.valueOf(fc.tagSearchMode().get()));
                updateUtf(md, String.valueOf(fc.colorSearchMode().get()));
                updateUtf(md, String.valueOf(fc.identifierSearchMode().get()));
                updateUtf(md, String.valueOf(fc.creativeTabSearchMode().get()));
                updateUtf(md, String.valueOf(fc.searchAdvancedTooltips().get()));
                updateUtf(md, String.valueOf(fc.searchModIds().get()));
                updateUtf(md, String.valueOf(fc.searchModAliases().get()));
                updateUtf(md, String.valueOf(fc.searchIngredientAliases().get()));
                updateUtf(md, String.valueOf(fc.searchShortModNames().get()));
            }
            if (cc != null) {
                updateUtf(md, String.valueOf(cc.showTagRecipesEnabled().get()));
                updateUtf(md, String.valueOf(cc.showHiddenIngredients().get()));
                updateUtf(md, String.valueOf(cc.ingredientSorterStages().get()));
            }
        } catch (Throwable ignored) {
        }
        try {
            Path cfgDir = FMLPaths.CONFIGDIR.get();
            if (cfgDir != null) {
                Path jeiDir = cfgDir.resolve("jei");
                hashFileMeta(md, jeiDir.resolve("blacklist.json"));
                hashFileMeta(md, jeiDir.resolve("jei-client.ini"));
                hashFileMeta(md, jeiDir.resolve("client").resolve("ingredient-list-mod-sort-order.ini"));
                hashFileMeta(md, jeiDir.resolve("client").resolve("ingredient-list-type-sort-order.ini"));
                hashFileMeta(md, jeiDir.resolve("client").resolve("recipe-category-sort-order.ini"));
            }
        } catch (Throwable ignored) {
        }
    }

    private static void updateAgeLockState(MessageDigest md, Minecraft mc, RegistryAccess registryAccess) {
        updateUtf(md, "AGELOCK");
        boolean isCreative = false;
        try {
            if (mc != null && mc.player != null) {
                isCreative = mc.player.isCreative();
            }
        } catch (Throwable ignored) {
        }
        md.update((byte) (isCreative ? 1 : 0));

        probeAgeReflection();
        if (mClientStateAge == null) {
            updateUtf(md, "no_oalgocraft");
            return;
        }
        try {
            int age = ((Integer) mClientStateAge.invoke(null)).intValue();
            updateUtf(md, isCreative ? "creative" : ("age" + age));
        } catch (Throwable t) {
            updateUtf(md, "age_err:" + t.getClass().getName());
        }

        try {
            if (mRulesManagerClient != null) {
                Object itemAges = mRulesManagerClient.invoke(null);
                if (itemAges != null) {
                    Object rules = mItemAgesRules != null ? mItemAgesRules.invoke(itemAges) : null;
                    if (rules != null) {
                        if (mAgeRulesSummary != null) {
                            updateUtf(md, String.valueOf(mAgeRulesSummary.invoke(rules)));
                        }
                        if (mAgeRulesFallbackAge != null) {
                            updateInt(md, ((Integer) mAgeRulesFallbackAge.invoke(rules)).intValue());
                        }
                        if (mAgeRulesMaxAge != null) {
                            updateInt(md, ((Integer) mAgeRulesMaxAge.invoke(rules)).intValue());
                        }
                        if (mAgeRulesExemptCreative != null) {
                            md.update((byte) (Boolean.TRUE.equals(mAgeRulesExemptCreative.invoke(rules)) ? 1 : 0));
                        }
                        Object rawJson = mAgeRulesRawJson != null ? mAgeRulesRawJson.invoke(rules) : null;
                        if (rawJson instanceof String s && !s.isEmpty()) {
                            updateUtf(md, s);
                        } else if (mItemAgesAgeItem != null && registryAccess != null) {
                            // Server-synced client rules omit rawJson: hash exact resolved age for every Item!
                            Optional<Registry<Item>> itemRegOpt = registryAccess.lookup(Registries.ITEM);
                            if (itemRegOpt.isPresent()) {
                                Registry<Item> itemReg = itemRegOpt.get();
                                long xor1 = 0L;
                                long sum1 = 0L;
                                int cnt = 0;
                                for (Item item : itemReg) {
                                    if (item == null) {
                                        continue;
                                    }
                                    int itemAge = ((Integer) mItemAgesAgeItem.invoke(itemAges, item)).intValue();
                                    Identifier key = itemReg.getKey(item);
                                    long h = mixStr(0xA0761D6478BD642FL, key == null ? "" : key.toString());
                                    h = mix64(h ^ (itemAge * 0x9E3779B97F4A7C15L));
                                    xor1 ^= h;
                                    sum1 += h;
                                    cnt++;
                                }
                                updateInt(md, cnt);
                                updateLong(md, xor1);
                                updateLong(md, sum1);
                            }
                        }
                    }
                }
            }
        } catch (Throwable t) {
            updateUtf(md, "rules_err:" + t.getClass().getName());
        }

        try {
            Path cfgDir = FMLPaths.CONFIGDIR.get();
            if (cfgDir != null) {
                hashFileMeta(md, cfgDir.resolve("oalgocraft").resolve("ages.json"));
            }
        } catch (Throwable ignored) {
        }
    }

    private static void updateServerIdentity(MessageDigest md, Minecraft mc, IConnectionToServer serverConnection) {
        updateUtf(md, "SERVER");
        try {
            updateUtf(md, ClientConnectionHelper.getServerBrand());
        } catch (Throwable ignored) {
        }
        if (serverConnection != null) {
            try {
                md.update((byte) (serverConnection.isJeiOnServer() ? 1 : 0));
                md.update((byte) (serverConnection.isSameModLoader() ? 1 : 0));
            } catch (Throwable ignored) {
            }
        }
        if (mc != null) {
            try {
                IntegratedServer sp = mc.getSingleplayerServer();
                if (sp != null) {
                    updateUtf(md, "SP");
                    WorldData wd = sp.getWorldData();
                    updateUtf(md, wd != null ? wd.getLevelName() : "");
                } else {
                    updateUtf(md, "MP");
                    ServerData sd = mc.getCurrentServer();
                    if (sd != null) {
                        updateUtf(md, sd.ip);
                        updateUtf(md, sd.name);
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static void probeAgeReflection() {
        if (ageReflectionProbed) {
            return;
        }
        synchronized (OalgoJeiWorldFingerprint.class) {
            if (ageReflectionProbed) {
                return;
            }
            try {
                Class<?> cs = Class.forName("com.oalgocraft.core.sync.ClientState");
                mClientStateAge = cs.getMethod("age");
            } catch (Throwable ignored) {
            }
            try {
                Class<?> rm = Class.forName("com.oalgocraft.core.rules.RulesManager");
                mRulesManagerClient = rm.getMethod("client");
                Class<?> ia = Class.forName("com.oalgocraft.core.rules.ItemAges");
                mItemAgesRules = ia.getMethod("rules");
                mItemAgesAgeItem = ia.getMethod("age", Item.class);
                Class<?> ar = Class.forName("com.oalgocraft.core.rules.AgeRules");
                mAgeRulesSummary = ar.getMethod("summary");
                mAgeRulesFallbackAge = ar.getMethod("fallbackAge");
                mAgeRulesMaxAge = ar.getMethod("maxAge");
                mAgeRulesExemptCreative = ar.getMethod("exemptCreative");
                mAgeRulesRawJson = ar.getMethod("rawJson");
            } catch (Throwable ignored) {
            }
            ageReflectionProbed = true;
        }
    }

    private static void hashFileMeta(MessageDigest md, Path p) {
        if (p == null) {
            return;
        }
        try {
            if (Files.isRegularFile(p)) {
                BasicFileAttributes attr = Files.readAttributes(p, BasicFileAttributes.class);
                updateUtf(md, p.getFileName().toString());
                updateLong(md, attr.size());
                updateLong(md, attr.lastModifiedTime().toMillis());
            } else {
                updateUtf(md, "ABSENT:" + p.getFileName().toString());
            }
        } catch (Throwable ignored) {
        }
    }

    private static void updateUtf(MessageDigest md, String s) {
        if (s == null) {
            updateInt(md, -1);
            return;
        }
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        updateInt(md, b.length);
        md.update(b);
    }

    private static void updateInt(MessageDigest md, int v) {
        md.update((byte) (v >>> 24));
        md.update((byte) (v >>> 16));
        md.update((byte) (v >>> 8));
        md.update((byte) v);
    }

    private static void updateLong(MessageDigest md, long v) {
        updateInt(md, (int) (v >>> 32));
        updateInt(md, (int) v);
    }

    private static long mix64(long z) {
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }

    private static long mixStr(long seed, String s) {
        if (s == null) {
            return mix64(seed);
        }
        long h = seed ^ (s.length() * 0x9E3779B97F4A7C15L);
        for (int i = 0, n = s.length(); i < n; i++) {
            h = mix64(h ^ s.charAt(i));
        }
        return h;
    }

    private static String toHexPrefix(byte[] bytes, int numBytes) {
        int len = Math.min(bytes.length, numBytes);
        char[] hex = new char[len * 2];
        final char[] digits = "0123456789abcdef".toCharArray();
        for (int i = 0; i < len; i++) {
            int b = bytes[i] & 0xFF;
            hex[i * 2] = digits[b >>> 4];
            hex[i * 2 + 1] = digits[b & 0x0F];
        }
        return new String(hex);
    }
}
"""

# ---------------------------------------------------------------------------
# New Helper Class 2: mezz.jei.library.startup.OalgoJeiSessionCache
# ---------------------------------------------------------------------------
SESSION_CACHE_JAVA = r"""
package mezz.jei.library.startup;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.ingredients.IIngredientHelper;
import mezz.jei.api.ingredients.IIngredientType;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.ingredients.subtypes.UidContext;
import mezz.jei.api.runtime.IIngredientManager;
import mezz.jei.api.runtime.IJeiRuntime;
import mezz.jei.common.Internal;
import mezz.jei.common.network.IConnectionToServer;
import mezz.jei.common.search.OalgoSearchLifecycle;
import mezz.jei.gui.search.OalgoJeiSearchDiskCache;
import mezz.jei.gui.startup.JeiEventHandlers;
import mezz.jei.library.load.PluginCaller;
import mezz.jei.library.plugins.vanilla.VanillaPlugin;
import mezz.jei.library.runtime.JeiRuntime;
import mezz.jei.neoforge.plugins.neoforge.NeoForgeGuiPlugin;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.RegistryAccess;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

/**
 * Single-slot warm JEI session cache enabling <= 3s same-server reconnects.
 * Snapshots clean post-prepare baseline ingredients BEFORE Sending Runtime runs,
 * parks the live JeiRuntime/Lucene indexes on normal disconnect, and strictly
 * evicts on resource/config reload, memory pressure, or any fingerprint mismatch.
 */
public final class OalgoJeiSessionCache {
    private static final Logger LOGGER = LogManager.getLogger();
    private static final boolean ENABLED = Boolean.parseBoolean(
            System.getProperty("oalgo.jei.sessionCache", "true"));
    private static final long MIN_FREE_HEAP_BYTES = 256L << 20;

    private static final class Entry {
        final String sessionFingerprint;
        final JeiRuntime runtime;
        final List<IStopCallback> stopCallbacks;
        final JeiEventHandlers eventHandlers;
        final Map<IIngredientType<?>, List<ITypedIngredient<?>>> baselineByType;

        Entry(
                String sessionFingerprint,
                JeiRuntime runtime,
                List<IStopCallback> stopCallbacks,
                JeiEventHandlers eventHandlers,
                Map<IIngredientType<?>, List<ITypedIngredient<?>>> baselineByType) {
            this.sessionFingerprint = sessionFingerprint;
            this.runtime = runtime;
            this.stopCallbacks = stopCallbacks;
            this.eventHandlers = eventHandlers;
            this.baselineByType = baselineByType;
        }
    }

    private static Entry activeEntry;
    private static Entry parkedEntry;
    private static boolean evictNextStop;
    private static long pendingGen = -1L;
    private static String pendingSessionFp;

    private OalgoJeiSessionCache() {}

    public static synchronized void onReloadOrRestart() {
        OalgoJeiWorldFingerprint.bumpReloadGeneration();
        OalgoJeiSearchDiskCache.clearInMemoryMemo();
        evictNextStop = true;
        evictParkedLocked("reload/restart");
    }

    public static synchronized void prepareColdStart(
            long gen,
            Minecraft mc,
            ClientLevel level,
            RegistryAccess registryAccess,
            IConnectionToServer serverConnection) {
        evictParkedLocked("cold-start");
        activeEntry = null;
        evictNextStop = false;
        pendingGen = gen;
        pendingSessionFp = ENABLED
                ? OalgoJeiWorldFingerprint.computeSessionFingerprint(mc, level, registryAccess, serverConnection)
                : null;
    }

    /**
     * Called in JeiStarter.oalgo$commitOnMain strictly BEFORE "Sending Runtime" so that
     * baselineByType captures the exact pre-plugin-mutation set of ingredients.
     */
    public static synchronized void recordActiveFromPrepare(
            long gen,
            JeiRuntime runtime,
            List<IStopCallback> stopCallbacks) {
        if (!ENABLED || runtime == null || gen != pendingGen || pendingSessionFp == null) {
            activeEntry = null;
            return;
        }
        JeiEventHandlers handlers = NeoForgeGuiPlugin.oalgo$getLastHandlers();
        if (handlers == null) {
            activeEntry = null;
            return;
        }
        try {
            Map<IIngredientType<?>, List<ITypedIngredient<?>>> baseline =
                    snapshotBaseline(runtime.getIngredientManager());
            List<IStopCallback> cbCopy = stopCallbacks == null
                    ? new ArrayList<>()
                    : new ArrayList<>(stopCallbacks);
            activeEntry = new Entry(pendingSessionFp, runtime, cbCopy, handlers, baseline);
            evictNextStop = false;
            pendingGen = -1L;
            pendingSessionFp = null;
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-jei-cache] Failed to snapshot warm session baseline: {}", t.toString());
            activeEntry = null;
        }
    }

    /**
     * Called in JeiStarter.stop() right before Internal.onRuntimeStopped().
     * Returns true iff the live session was parked (caller skips teardown and clears RegistryUtil).
     */
    public static synchronized boolean tryPark(List<IStopCallback> currentStopCallbacks) {
        if (!ENABLED || evictNextStop || activeEntry == null) {
            evictNextStop = false;
            activeEntry = null;
            evictParkedLocked("stop-no-park");
            return false;
        }
        Entry candidate = activeEntry;
        activeEntry = null;
        IJeiRuntime live = Internal.getOptionalJeiRuntime().orElse(null);
        if (live != candidate.runtime) {
            evictParkedLocked("runtime-mismatch");
            return false;
        }
        Runtime rt = Runtime.getRuntime();
        long maxMem = rt.maxMemory();
        long usedMem = rt.totalMemory() - rt.freeMemory();
        long availMem = maxMem - usedMem;
        long threshold = Math.max(MIN_FREE_HEAP_BYTES, maxMem / 8L);
        if (availMem < threshold) {
            LOGGER.info("[oalgocraft-jei-cache] Skipping warm session park due to low free heap ({} MB < {} MB)",
                    availMem >> 20, threshold >> 20);
            evictParkedLocked("low-memory");
            return false;
        }
        evictParkedLocked("replace-parked");
        try {
            IConnectionToServer conn = Internal.getServerConnection();
            if (conn != null) {
                conn.onRuntimeStopped();
            }
        } catch (Throwable ignored) {
        }
        try {
            Internal.setRuntime(null);
        } catch (Throwable ignored) {
        }
        List<IStopCallback> savedCallbacks = currentStopCallbacks == null
                ? candidate.stopCallbacks
                : new ArrayList<>(currentStopCallbacks);
        parkedEntry = new Entry(
                candidate.sessionFingerprint,
                candidate.runtime,
                savedCallbacks,
                candidate.eventHandlers,
                candidate.baselineByType);
        LOGGER.info("[oalgocraft-jei-cache] Parked warm JEI session (fp={}, availHeapMB={})",
                parkedEntry.sessionFingerprint, availMem >> 20);
        return true;
    }

    /**
     * Called in JeiStarter.start() on the main thread after RegistryUtil.setRegistryAccess
     * and client recipes are ready. Returns true iff a matching parked session was
     * cleanly restored and activated; returns false to fall back to normal async cold start.
     */
    public static boolean tryWarmStart(
            Minecraft mc,
            ClientLevel level,
            RegistryAccess registryAccess,
            IConnectionToServer serverConnection,
            List<IModPlugin> plugins,
            List<IStopCallback> starterStopCallbacks) {
        if (!ENABLED) {
            evictParkedNow("disabled");
            return false;
        }
        long startNanos = System.nanoTime();
        String currentFp = OalgoJeiWorldFingerprint.computeSessionFingerprint(
                mc, level, registryAccess, serverConnection);
        Entry hit;
        synchronized (OalgoJeiSessionCache.class) {
            if (currentFp == null || parkedEntry == null) {
                if (parkedEntry != null) {
                    evictParkedLocked("null-fingerprint");
                }
                return false;
            }
            if (!currentFp.equals(parkedEntry.sessionFingerprint)) {
                LOGGER.info("[oalgocraft-jei-cache] Warm session MISS (fp changed {} -> {}); rebuilding",
                        parkedEntry.sessionFingerprint, currentFp);
                evictParkedLocked("fingerprint-mismatch");
                return false;
            }
            hit = parkedEntry;
            parkedEntry = null;
            activeEntry = hit;
            evictNextStop = false;
        }
        try {
            int restoredCount = restoreBaselineIngredients(hit.runtime.getIngredientManager(), hit.baselineByType);
            try {
                VanillaPlugin.clearPlayerDependentCaches();
            } catch (Throwable ignored) {
            }
            starterStopCallbacks.clear();
            starterStopCallbacks.addAll(hit.stopCallbacks);
            NeoForgeGuiPlugin.oalgo$restoreHandlers(hit.eventHandlers);
            PluginCaller.callOnPlugins(
                    "Sending Runtime",
                    plugins,
                    plugin -> plugin.onRuntimeAvailable(hit.runtime));
            Internal.setRuntime(hit.runtime);
            NeoForgeGuiPlugin.oalgo$commitPendingEvents();
            long elapsedMs = (System.nanoTime() - startNanos) / 1_000_000L;
            LOGGER.info("[oalgocraft-jei-cache] Warm session reuse HIT (fp={}, restored={}) in {} ms",
                    hit.sessionFingerprint, restoredCount, elapsedMs);
            return true;
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-jei-cache] Warm session reuse failed, falling back to cold JEI start", t);
            synchronized (OalgoJeiSessionCache.class) {
                if (activeEntry == hit) {
                    activeEntry = null;
                }
            }
            teardownEntry(hit);
            starterStopCallbacks.clear();
            return false;
        }
    }

    public static synchronized void evictParkedNow(String reason) {
        evictParkedLocked(reason);
    }

    private static void evictParkedLocked(String reason) {
        Entry old = parkedEntry;
        if (old == null) {
            return;
        }
        parkedEntry = null;
        LOGGER.debug("[oalgocraft-jei-cache] Evicting parked JEI session (reason={}, fp={})",
                reason, old.sessionFingerprint);
        teardownEntry(old);
    }

    private static void teardownEntry(Entry entry) {
        try {
            NeoForgeGuiPlugin.oalgo$discardPendingEvents();
        } catch (Throwable ignored) {
        }
        try {
            Internal.onRuntimeStopped();
        } catch (Throwable ignored) {
        }
        try {
            OalgoSearchLifecycle.onJeiStopped();
        } catch (Throwable ignored) {
        }
        if (entry != null && entry.stopCallbacks != null) {
            for (int i = 0, n = entry.stopCallbacks.size(); i < n; i++) {
                try {
                    entry.stopCallbacks.get(i).onRuntimeStopped();
                } catch (Throwable ignored) {
                }
            }
        }
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    private static Map<IIngredientType<?>, List<ITypedIngredient<?>>> snapshotBaseline(
            IIngredientManager manager) {
        Map<IIngredientType<?>, List<ITypedIngredient<?>>> out = new LinkedHashMap<>();
        if (manager == null) {
            return out;
        }
        for (IIngredientType type : manager.getRegisteredIngredientTypes()) {
            if (type == null) {
                continue;
            }
            Collection<ITypedIngredient<?>> all = manager.getAllTypedIngredients(type);
            out.put(type, all == null ? new ArrayList<>() : new ArrayList<>(all));
        }
        return out;
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    private static int restoreBaselineIngredients(
            IIngredientManager manager,
            Map<IIngredientType<?>, List<ITypedIngredient<?>>> baselineByType) {
        int restoredTotal = 0;
        if (manager == null || baselineByType == null) {
            return 0;
        }
        for (Map.Entry<IIngredientType<?>, List<ITypedIngredient<?>>> e : baselineByType.entrySet()) {
            IIngredientType type = e.getKey();
            List<ITypedIngredient<?>> baseline = e.getValue();
            if (type == null || baseline == null) {
                continue;
            }
            IIngredientHelper helper = manager.getIngredientHelper(type);
            Collection<ITypedIngredient<?>> current = manager.getAllTypedIngredients(type);
            HashSet<Object> currentUids = new HashSet<>(Math.max(16, current.size() * 2));
            for (ITypedIngredient cur : current) {
                try {
                    currentUids.add(helper.getUid(cur, UidContext.Ingredient));
                } catch (Throwable ignored) {
                }
            }
            HashSet<Object> baselineUids = new HashSet<>(Math.max(16, baseline.size() * 2));
            ArrayList missing = new ArrayList();
            for (int i = 0, n = baseline.size(); i < n; i++) {
                ITypedIngredient base = baseline.get(i);
                try {
                    Object uid = helper.getUid(base, UidContext.Ingredient);
                    baselineUids.add(uid);
                    if (!currentUids.contains(uid)) {
                        missing.add(base.getIngredient());
                    }
                } catch (Throwable ignored) {
                }
            }
            ArrayList extra = new ArrayList();
            for (ITypedIngredient cur : current) {
                try {
                    Object uid = helper.getUid(cur, UidContext.Ingredient);
                    if (!baselineUids.contains(uid)) {
                        extra.add(cur.getIngredient());
                    }
                } catch (Throwable ignored) {
                }
            }
            if (!extra.isEmpty()) {
                manager.removeIngredientsAtRuntime(type, extra);
            }
            if (!missing.isEmpty()) {
                manager.addIngredientsAtRuntime(type, missing);
                restoredTotal += missing.size();
            }
        }
        return restoredTotal;
    }
}
"""

# ---------------------------------------------------------------------------
# New Helper Class 3: mezz.jei.gui.search.OalgoJeiSearchDiskCache
# ---------------------------------------------------------------------------
SEARCH_DISK_CACHE_JAVA = r"""
package mezz.jei.gui.search;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.zip.CRC32;
import java.util.zip.CheckedInputStream;
import java.util.zip.CheckedOutputStream;
import java.util.zip.Deflater;
import java.util.zip.DeflaterOutputStream;
import java.util.zip.InflaterInputStream;
import mezz.jei.api.helpers.IModIdHelper;
import mezz.jei.api.ingredients.IIngredientHelper;
import mezz.jei.api.ingredients.ITypedIngredient;
import mezz.jei.api.ingredients.subtypes.UidContext;
import mezz.jei.api.runtime.IIngredientManager;
import mezz.jei.api.search.ISearchStorage;
import mezz.jei.api.search.ISearchStorageBuilder;
import mezz.jei.common.config.IIngredientFilterConfig;
import mezz.jei.common.config.SearchMode;
import mezz.jei.common.search.LimitedStringStorageBuilder;
import mezz.jei.common.search.LuceneSearchStorage;
import mezz.jei.common.search.LuceneSearchStorageBuilder;
import mezz.jei.common.search.OalgoSearchLifecycle;
import mezz.jei.common.search.PrefixInfo;
import mezz.jei.common.search.PrefixedSearchable;
import mezz.jei.gui.ingredients.IListElement;
import mezz.jei.gui.ingredients.IListElementInfo;
import mezz.jei.library.startup.OalgoJeiAsyncStart;
import mezz.jei.library.startup.OalgoJeiWorldFingerprint;
import mezz.jei.modshade.org.apache.lucene.store.Directory;
import mezz.jei.modshade.org.apache.lucene.store.IOContext;
import mezz.jei.modshade.org.apache.lucene.store.IndexInput;
import mezz.jei.modshade.org.apache.lucene.store.IndexOutput;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.RegistryAccess;
import net.minecraft.resources.Identifier;
import net.neoforged.fml.loading.FMLPaths;
import org.apache.logging.log4j.LogManager;
import org.apache.logging.log4j.Logger;

/**
 * Persistent fingerprinted disk cache for JEI search strings (Tier A) and
 * shaded Lucene 10.5.0 ByteBuffersDirectory index segments (Tier B), plus
 * in-memory mod-name memoization. Zero retained heap after JeiGuiStarter ends.
 */
public final class OalgoJeiSearchDiskCache {
    private static final Logger LOGGER = LogManager.getLogger();
    private static final boolean ENABLED = Boolean.parseBoolean(
            System.getProperty("oalgo.jei.diskCache", "true"));

    private static final int MAGIC_STRINGS = 0x4F4A5331; // "OJS1"
    private static final int MAGIC_LUCENE = 0x4F4A4C31;  // "OJL1"
    private static final int FORMAT_VERSION = 1;
    private static final int MAX_KEPT_FINGERPRINTS = 2;
    private static final int MAX_MOD_MEMO = 4096;

    private static final int FLAG_NAMES = 1;
    private static final int FLAG_TOOLTIPS = 2;
    private static final int FLAG_TAGS = 4;
    private static final int FLAG_COLORS = 8;
    private static final int FLAG_CREATIVE_TABS = 16;

    private static final ThreadLocal<Session> CURRENT = new ThreadLocal<>();
    private static final ConcurrentHashMap<String, Collection<String>> MOD_NAMES_MEMO =
            new ConcurrentHashMap<>(512);

    private static final ClassValue<Boolean> HAS_CUSTOM_TO_STRING = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            try {
                return type.getMethod("toString").getDeclaringClass() != Object.class;
            } catch (Throwable ignored) {
                return Boolean.FALSE;
            }
        }
    };

    private static final ExecutorService WRITER = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "OalgoJeiDiskCacheWriter");
        t.setDaemon(true);
        t.setPriority(Thread.MIN_PRIORITY);
        return t;
    });

    private static final class CachedEntry {
        List<String> names;
        Set<String> tooltips;
        List<String> tags;
        List<String> colors;
        List<String> creativeTabs;
    }

    private static final class LuceneSnapshot {
        final String indexName;
        final int elementsCount;
        final byte[] elementsOrderSha256;
        final int[] valueToElemPos;
        final String[] fileNames;
        final byte[][] fileBytes;

        LuceneSnapshot(
                String indexName,
                int elementsCount,
                byte[] elementsOrderSha256,
                int[] valueToElemPos,
                String[] fileNames,
                byte[][] fileBytes) {
            this.indexName = indexName;
            this.elementsCount = elementsCount;
            this.elementsOrderSha256 = elementsOrderSha256;
            this.valueToElemPos = valueToElemPos;
            this.fileNames = fileNames;
            this.fileBytes = fileBytes;
        }
    }

    private static final class Session {
        final String fingerprint;
        final Path cacheDir;
        final boolean ageMaskedRisk;
        final HashMap<String, CachedEntry> byKey;
        final IdentityHashMap<Object, CachedEntry> byInfo = new IdentityHashMap<>(65536);
        final IdentityHashMap<Object, String> keyByInfo = new IdentityHashMap<>(65536);
        final ArrayList<LuceneSnapshot> pendingLuceneWrites = new ArrayList<>(4);
        boolean stringsDirty;
        int tierAHits;
        int tierAMisses;
        int tierBHits;
        int tierBMisses;
        final long startNanos = System.nanoTime();

        Session(String fingerprint, Path cacheDir, boolean ageMaskedRisk, HashMap<String, CachedEntry> loaded) {
            this.fingerprint = fingerprint;
            this.cacheDir = cacheDir;
            this.ageMaskedRisk = ageMaskedRisk;
            this.byKey = loaded != null ? loaded : new HashMap<>(65536);
        }
    }

    private OalgoJeiSearchDiskCache() {}

    public static void clearInMemoryMemo() {
        MOD_NAMES_MEMO.clear();
    }

    public static void beginGuiStart(
            Minecraft mc,
            ClientLevel level,
            RegistryAccess registryAccess,
            IIngredientFilterConfig filterConfig,
            IIngredientManager ingredientManager) {
        if (!ENABLED) {
            CURRENT.remove();
            return;
        }
        try {
            String fp = OalgoJeiWorldFingerprint.computeDiskFingerprint(
                    mc, level, registryAccess, filterConfig);
            if (fp == null) {
                CURRENT.remove();
                return;
            }
            Path cacheDir = resolveCacheDir();
            boolean ageMaskRisk = OalgoJeiWorldFingerprint.isAgeMaskedHoverNameRisk(mc);
            HashMap<String, CachedEntry> loaded = loadStringsFile(cacheDir, fp);
            Session session = new Session(fp, cacheDir, ageMaskRisk, loaded);
            CURRENT.set(session);
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-jei-cache] Failed to initialize disk cache session: {}", t.toString());
            CURRENT.remove();
        }
    }

    public static void endGuiStart() {
        Session s = CURRENT.get();
        CURRENT.remove();
        if (s == null) {
            return;
        }
        try {
            s.byInfo.clear();
            s.keyByInfo.clear();
            long elapsedMs = (System.nanoTime() - s.startNanos) / 1_000_000L;
            LOGGER.info("[oalgocraft-jei-cache] GUI search cache summary (fp={}): TierA hits={} misses={}, TierB lucene hits={} misses={} in {} ms",
                    s.fingerprint,
                    Integer.valueOf(s.tierAHits),
                    Integer.valueOf(s.tierAMisses),
                    Integer.valueOf(s.tierBHits),
                    Integer.valueOf(s.tierBMisses),
                    Long.valueOf(elapsedMs));
            if (OalgoJeiAsyncStart.isAborted()) {
                return;
            }
            final boolean writeStrings = s.stringsDirty && !s.byKey.isEmpty();
            final HashMap<String, CachedEntry> stringsCopy = writeStrings ? s.byKey : null;
            final ArrayList<LuceneSnapshot> luceneCopies = s.pendingLuceneWrites.isEmpty()
                    ? null
                    : new ArrayList<>(s.pendingLuceneWrites);
            if (writeStrings || luceneCopies != null) {
                final String fp = s.fingerprint;
                final Path dir = s.cacheDir;
                WRITER.execute(() -> {
                    try {
                        Files.createDirectories(dir);
                        if (stringsCopy != null) {
                            saveStringsFile(dir, fp, stringsCopy);
                        }
                        if (luceneCopies != null) {
                            for (int i = 0, n = luceneCopies.size(); i < n; i++) {
                                saveLuceneFile(dir, fp, luceneCopies.get(i));
                            }
                        }
                        pruneOldFingerprints(dir, fp);
                    } catch (Throwable t) {
                        LOGGER.warn("[oalgocraft-jei-cache] Async disk cache save failed: {}", t.toString());
                    }
                });
            }
        } catch (Throwable ignored) {
        }
    }

    // -----------------------------------------------------------------------
    // Tier A hooks called from ListElementInfo
    // -----------------------------------------------------------------------

    @SuppressWarnings({"rawtypes", "unchecked"})
    public static List<String> bindAndGetNames(
            Object listElementInfo,
            ITypedIngredient typed,
            IIngredientHelper helper,
            Identifier id) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null || typed == null || helper == null) {
            return null;
        }
        try {
            String key = makeDeterministicKey(typed, helper, id);
            if (key == null) {
                return null;
            }
            s.keyByInfo.put(listElementInfo, key);
            CachedEntry entry = s.byKey.get(key);
            if (entry == null) {
                entry = new CachedEntry();
                s.byKey.put(key, entry);
            }
            s.byInfo.put(listElementInfo, entry);
            if (entry.names != null && !entry.names.isEmpty()) {
                s.tierAHits++;
                return entry.names;
            }
            s.tierAMisses++;
            return null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    public static void putNames(Object listElementInfo, List<String> names) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null || names == null || names.isEmpty()) {
            return;
        }
        // Extra defense: never cache "???" hover-name mask inside a non-masked bucket.
        if (!s.ageMaskedRisk && names.size() == 1 && "???".equals(names.get(0))) {
            return;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null) {
            entry.names = List.copyOf(names);
            s.stringsDirty = true;
        }
    }

    public static Set<String> getTooltips(Object listElementInfo) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null) {
            return null;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null && entry.tooltips != null) {
            s.tierAHits++;
            return entry.tooltips;
        }
        if (entry != null) {
            s.tierAMisses++;
        }
        return null;
    }

    public static void putTooltips(Object listElementInfo, Set<String> tooltips) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null || tooltips == null) {
            return;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null) {
            entry.tooltips = tooltips.isEmpty()
                    ? Collections.emptySet()
                    : Collections.unmodifiableSet(new LinkedHashSet<>(tooltips));
            s.stringsDirty = true;
        }
    }

    public static Collection<String> getTags(Object listElementInfo) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null) {
            return null;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null && entry.tags != null) {
            s.tierAHits++;
            return entry.tags;
        }
        return null;
    }

    public static void putTags(Object listElementInfo, Collection<String> tags) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null || tags == null) {
            return;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null) {
            entry.tags = tags.isEmpty() ? Collections.emptyList() : List.copyOf(tags);
            s.stringsDirty = true;
        }
    }

    public static Collection<String> getColors(Object listElementInfo) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null) {
            return null;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null && entry.colors != null) {
            s.tierAHits++;
            return entry.colors;
        }
        return null;
    }

    public static void putColors(Object listElementInfo, Collection<String> colors) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null || colors == null) {
            return;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null) {
            entry.colors = colors.isEmpty() ? Collections.emptyList() : List.copyOf(colors);
            s.stringsDirty = true;
        }
    }

    public static Collection<String> getCreativeTabs(Object listElementInfo) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null) {
            return null;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null && entry.creativeTabs != null) {
            s.tierAHits++;
            return entry.creativeTabs;
        }
        return null;
    }

    public static void putCreativeTabs(Object listElementInfo, Collection<String> tabs) {
        Session s = CURRENT.get();
        if (s == null || listElementInfo == null || tabs == null) {
            return;
        }
        CachedEntry entry = s.byInfo.get(listElementInfo);
        if (entry != null) {
            entry.creativeTabs = tabs.isEmpty() ? Collections.emptyList() : List.copyOf(tabs);
            s.stringsDirty = true;
        }
    }

    // In-memory memoization for ListElementInfo.getModNames (~300 distinct mods vs 82k items).
    public static Collection<String> getModNames(
            List<String> modIds,
            List<String> modNames,
            IModIdHelper modIdHelper,
            IIngredientFilterConfig config) {
        if (modIds == null || modNames == null || config == null) {
            return null;
        }
        String key = buildModMemoKey(modIds, modNames, modIdHelper, config);
        return MOD_NAMES_MEMO.get(key);
    }

    public static void putModNames(
            List<String> modIds,
            List<String> modNames,
            IModIdHelper modIdHelper,
            IIngredientFilterConfig config,
            Collection<String> computed) {
        if (modIds == null || modNames == null || config == null || computed == null) {
            return;
        }
        if (MOD_NAMES_MEMO.size() >= MAX_MOD_MEMO) {
            MOD_NAMES_MEMO.clear();
        }
        String key = buildModMemoKey(modIds, modNames, modIdHelper, config);
        MOD_NAMES_MEMO.putIfAbsent(key, computed.isEmpty() ? Collections.emptyList() : List.copyOf(computed));
    }

    private static String buildModMemoKey(
            List<String> modIds,
            List<String> modNames,
            IModIdHelper modIdHelper,
            IIngredientFilterConfig config) {
        int flags = 0;
        if (Boolean.TRUE.equals(config.searchModIds().get())) flags |= 1;
        if (Boolean.TRUE.equals(config.searchModAliases().get())) flags |= 2;
        if (Boolean.TRUE.equals(config.searchShortModNames().get())) flags |= 4;
        StringBuilder sb = new StringBuilder(64);
        sb.append(flags).append('|').append(System.identityHashCode(modIdHelper)).append('|');
        for (int i = 0, n = modIds.size(); i < n; i++) {
            if (i > 0) sb.append(',');
            sb.append(modIds.get(i));
        }
        sb.append('|');
        for (int i = 0, n = modNames.size(); i < n; i++) {
            if (i > 0) sb.append(',');
            sb.append(modNames.get(i));
        }
        return sb.toString();
    }

    // -----------------------------------------------------------------------
    // Tier B: Persisted Lucene ByteBuffersDirectory segments in ElementSearch
    // -----------------------------------------------------------------------

    @SuppressWarnings({"rawtypes", "unchecked"})
    public static boolean rebuildIndexesCached(
            ElementPrefixParser parser,
            Map<PrefixInfo<IListElementInfo<?>, IListElement<?>>, PrefixedSearchable<IListElementInfo<?>, IListElement<?>>> prefixedSearchables,
            Collection<ElementSearchIndex> indexes,
            Collection<IListElementInfo<?>> elements) {
        Session s = CURRENT.get();
        if (s == null || parser == null || prefixedSearchables == null || indexes == null || elements == null) {
            return false;
        }
        if (indexes.isEmpty()) {
            return true;
        }
        try {
            ArrayList<IListElementInfo<?>> elemList = elements instanceof ArrayList
                    ? (ArrayList<IListElementInfo<?>>) elements
                    : new ArrayList<>(elements);
            int elemCount = elemList.size();
            IdentityHashMap<Object, Integer> elemToPos = new IdentityHashMap<>(Math.max(16, elemCount * 2));
            byte[] orderSha = computeElementsOrderSha256(s, elemList, elemToPos);

            ArrayList<ElementSearchIndex> builtIdx = new ArrayList<>(indexes.size());
            ArrayList<PrefixInfo<IListElementInfo<?>, IListElement<?>>> builtPrefixes = new ArrayList<>(indexes.size());
            ArrayList<CompletableFuture<ISearchStorage<IListElement<?>>>> futures = new ArrayList<>(indexes.size());
            ArrayList<Boolean> fromTierB = new ArrayList<>(indexes.size());

            for (ElementSearchIndex idx : indexes) {
                if (OalgoJeiAsyncStart.isAborted()) {
                    return true;
                }
                PrefixInfo<IListElementInfo<?>, IListElement<?>> prefix = parser.getPrefixInfo(idx);
                if (prefix == null) {
                    continue;
                }
                ISearchStorageBuilder<IListElement<?>> builder = OalgoSearchLifecycle.createStorageBuilderOrEmpty(prefix);
                if (prefix.getMode() == SearchMode.DISABLED) {
                    builtIdx.add(idx);
                    builtPrefixes.add(prefix);
                    futures.add(CompletableFuture.completedFuture(builder.build()));
                    fromTierB.add(Boolean.TRUE);
                    continue;
                }

                // Attempt Tier B direct Lucene ByteBuffersDirectory restore!
                if (orderSha != null && builder instanceof LuceneSearchStorageBuilder<?> lsb) {
                    LuceneSearchStorage storage = lsb.oalgo$getStorage();
                    if (tryLoadLuceneFile(s.cacheDir, s.fingerprint, idx.name(), elemList, orderSha, storage)) {
                        s.tierBHits++;
                        builtIdx.add(idx);
                        builtPrefixes.add(prefix);
                        futures.add(CompletableFuture.completedFuture(builder.build()));
                        fromTierB.add(Boolean.TRUE);
                        continue;
                    }
                    s.tierBMisses++;
                }

                boolean safeParallel = (builder instanceof LuceneSearchStorageBuilder)
                        || (builder instanceof LimitedStringStorageBuilder<?> lssb && lssb.oalgo$isLuceneBacked());
                ArrayList<String> keys = safeParallel ? new ArrayList<>(elemCount) : null;
                ArrayList<IListElement<?>> vals = safeParallel ? new ArrayList<>(elemCount) : null;

                for (int i = 0; i < elemCount; i++) {
                    if ((i & 255) == 0 && OalgoJeiAsyncStart.isAborted()) {
                        return true;
                    }
                    IListElementInfo<?> info = elemList.get(i);
                    IListElement<?> elem = info.getElement();
                    Collection<String> strings = prefix.getStrings(info);
                    if (strings != null) {
                        for (String str : strings) {
                            if (str == null) {
                                continue;
                            }
                            if (keys != null) {
                                keys.add(str);
                                vals.add(elem);
                            } else {
                                ElementSearch.putIfNotBlank(builder, str, elem);
                            }
                        }
                    }
                }

                builtIdx.add(idx);
                builtPrefixes.add(prefix);
                fromTierB.add(Boolean.FALSE);
                if (safeParallel) {
                    final ISearchStorageBuilder<IListElement<?>> fb = builder;
                    final ArrayList<String> fk = keys;
                    final ArrayList<IListElement<?>> fv = vals;
                    futures.add(CompletableFuture.supplyAsync(() -> {
                        for (int k = 0, kn = fk.size(); k < kn; k++) {
                            if ((k & 511) == 0 && OalgoJeiAsyncStart.isAborted()) {
                                break;
                            }
                            ElementSearch.putIfNotBlank(fb, fk.get(k), fv.get(k));
                        }
                        return fb.build();
                    }));
                } else {
                    futures.add(CompletableFuture.completedFuture(builder.build()));
                }
            }

            for (int i = 0, n = builtPrefixes.size(); i < n; i++) {
                PrefixInfo<IListElementInfo<?>, IListElement<?>> prefix = builtPrefixes.get(i);
                ISearchStorage<IListElement<?>> storage = futures.get(i).join();
                if (OalgoJeiAsyncStart.isAborted()) {
                    OalgoSearchLifecycle.closeStorage(storage);
                    continue;
                }
                Object prev = prefixedSearchables.put(prefix, new PrefixedSearchable<>(storage, prefix));
                OalgoSearchLifecycle.closePrefixed(prev);

                if (orderSha != null
                        && !fromTierB.get(i).booleanValue()
                        && storage instanceof LuceneSearchStorage<?> lss) {
                    LuceneSnapshot snap = exportLuceneSnapshot(
                            builtIdx.get(i).name(), elemCount, orderSha, elemToPos, lss);
                    if (snap != null) {
                        s.pendingLuceneWrites.add(snap);
                    }
                }
            }
            return true;
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft-jei-cache] Tier B rebuild failed, falling back to vanilla ElementSearch: {}",
                    t.toString());
            return false;
        }
    }

    private static byte[] computeElementsOrderSha256(
            Session s,
            ArrayList<IListElementInfo<?>> elemList,
            IdentityHashMap<Object, Integer> elemToPos) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            int n = elemList.size();
            md.update((byte) (n >>> 24));
            md.update((byte) (n >>> 16));
            md.update((byte) (n >>> 8));
            md.update((byte) n);
            for (int i = 0; i < n; i++) {
                IListElementInfo<?> info = elemList.get(i);
                elemToPos.put(info.getElement(), Integer.valueOf(i));
                String key = s.keyByInfo.get(info);
                if (key == null) {
                    Identifier id = info.getIdentifier();
                    key = "id:" + (id == null ? "" : id.toString());
                }
                byte[] kb = key.getBytes(StandardCharsets.UTF_8);
                md.update((byte) (kb.length >>> 8));
                md.update((byte) kb.length);
                md.update(kb);
                List<String> names = info.getNames();
                if (names != null && !names.isEmpty()) {
                    byte[] nb = names.get(0).getBytes(StandardCharsets.UTF_8);
                    md.update((byte) (nb.length >>> 8));
                    md.update((byte) nb.length);
                    md.update(nb);
                }
            }
            return md.digest();
        } catch (Throwable ignored) {
            return null;
        }
    }

    @SuppressWarnings("rawtypes")
    private static LuceneSnapshot exportLuceneSnapshot(
            String indexName,
            int elemCount,
            byte[] orderSha,
            IdentityHashMap<Object, Integer> elemToPos,
            LuceneSearchStorage storage) {
        try {
            synchronized (storage) {
                if (!storage.oalgo$isSnapshotReady()) {
                    return null;
                }
                List values = storage.oalgo$getValues();
                int vCount = values.size();
                int[] valueToElemPos = new int[vCount];
                for (int i = 0; i < vCount; i++) {
                    Integer pos = elemToPos.get(values.get(i));
                    if (pos == null) {
                        return null;
                    }
                    valueToElemPos[i] = pos.intValue();
                }
                Directory dir = storage.oalgo$getDirectory();
                String[] allFiles = dir.listAll();
                Arrays.sort(allFiles);
                ArrayList<String> keptNames = new ArrayList<>(allFiles.length);
                ArrayList<byte[]> keptBytes = new ArrayList<>(allFiles.length);
                for (int i = 0; i < allFiles.length; i++) {
                    String fn = allFiles[i];
                    if (fn == null || "write.lock".equals(fn)) {
                        continue;
                    }
                    long lenLong = dir.fileLength(fn);
                    if (lenLong < 0L || lenLong > (64L << 20)) {
                        return null;
                    }
                    int len = (int) lenLong;
                    byte[] data = new byte[len];
                    try (IndexInput in = dir.openInput(fn, IOContext.READONCE)) {
                        in.readBytes(data, 0, len);
                    }
                    keptNames.add(fn);
                    keptBytes.add(data);
                }
                if (keptNames.isEmpty()) {
                    return null;
                }
                return new LuceneSnapshot(
                        indexName,
                        elemCount,
                        orderSha,
                        valueToElemPos,
                        keptNames.toArray(new String[0]),
                        keptBytes.toArray(new byte[0][]));
            }
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-jei-cache] Skipping Lucene snapshot for {}: {}", indexName, t.toString());
            return null;
        }
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    private static boolean tryLoadLuceneFile(
            Path dir,
            String expectedFp,
            String indexName,
            ArrayList<IListElementInfo<?>> elemList,
            byte[] expectedOrderSha,
            LuceneSearchStorage storage) {
        Path file = dir.resolve("jei_lucene_" + expectedFp + "_" + indexName + ".bin");
        if (!Files.isRegularFile(file)) {
            return false;
        }
        boolean corrupt = false;
        try (InputStream fis = Files.newInputStream(file);
             BufferedInputStream bis = new BufferedInputStream(fis, 65536)) {
            CheckedInputStream cis = new CheckedInputStream(bis, new CRC32());
            DataInputStream dis = new DataInputStream(cis);
            if (dis.readInt() != MAGIC_LUCENE || dis.readInt() != FORMAT_VERSION) {
                corrupt = true;
                return false;
            }
            String fp = readString(dis);
            String idx = readString(dis);
            if (!expectedFp.equals(fp) || !indexName.equals(idx)) {
                corrupt = true;
                return false;
            }
            int savedElemCount = dis.readInt();
            if (savedElemCount != elemList.size()) {
                return false;
            }
            byte[] savedOrderSha = new byte[32];
            dis.readFully(savedOrderSha);
            if (!Arrays.equals(savedOrderSha, expectedOrderSha)) {
                return false;
            }
            int vCount = dis.readInt();
            if (vCount <= 0 || vCount > savedElemCount) {
                corrupt = true;
                return false;
            }
            int[] valueToElemPos = new int[vCount];
            for (int i = 0; i < vCount; i++) {
                int pos = dis.readInt();
                if (pos < 0 || pos >= savedElemCount) {
                    corrupt = true;
                    return false;
                }
                valueToElemPos[i] = pos;
            }
            int fileCount = dis.readInt();
            if (fileCount <= 0 || fileCount > 512) {
                corrupt = true;
                return false;
            }
            String[] names = new String[fileCount];
            byte[][] bytes = new byte[fileCount][];
            for (int i = 0; i < fileCount; i++) {
                names[i] = readString(dis);
                int len = dis.readInt();
                if (len < 0 || len > (64 << 20)) {
                    corrupt = true;
                    return false;
                }
                byte[] buf = new byte[len];
                dis.readFully(buf);
                bytes[i] = buf;
            }
            long computedCrc = cis.getChecksum().getValue();
            long storedCrc = dis.readLong();
            if (computedCrc != storedCrc || bis.read() != -1) {
                corrupt = true;
                return false;
            }

            synchronized (storage) {
                storage.oalgo$resetForSnapshotLoad();
                List values = storage.oalgo$getValues();
                Map valueIds = storage.oalgo$getValueIds();
                for (int i = 0; i < vCount; i++) {
                    Object el = elemList.get(valueToElemPos[i]).getElement();
                    values.add(el);
                    valueIds.put(el, Integer.valueOf(i));
                }
                Directory lucDir = storage.oalgo$getDirectory();
                for (int i = 0; i < fileCount; i++) {
                    try (IndexOutput out = lucDir.createOutput(names[i], IOContext.DEFAULT)) {
                        out.writeBytes(bytes[i], 0, bytes[i].length);
                    }
                }
                if (!storage.oalgo$finishSnapshotLoad()) {
                    storage.oalgo$close();
                    corrupt = true;
                    return false;
                }
            }
            return true;
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-jei-cache] Lucene cache miss/corrupt for {}: {}", indexName, t.toString());
            corrupt = true;
            return false;
        } finally {
            if (corrupt) {
                deleteQuietly(file);
            }
        }
    }

    private static void saveLuceneFile(Path dir, String fp, LuceneSnapshot snap) throws IOException {
        Path dst = dir.resolve("jei_lucene_" + fp + "_" + snap.indexName + ".bin");
        Path tmp = dir.resolve("jei_lucene_" + fp + "_" + snap.indexName + ".bin.tmp");
        try (OutputStream fos = Files.newOutputStream(tmp);
             BufferedOutputStream bos = new BufferedOutputStream(fos, 65536)) {
            CheckedOutputStream cos = new CheckedOutputStream(bos, new CRC32());
            DataOutputStream dos = new DataOutputStream(cos);
            dos.writeInt(MAGIC_LUCENE);
            dos.writeInt(FORMAT_VERSION);
            writeString(dos, fp);
            writeString(dos, snap.indexName);
            dos.writeInt(snap.elementsCount);
            dos.write(snap.elementsOrderSha256, 0, 32);
            dos.writeInt(snap.valueToElemPos.length);
            for (int i = 0; i < snap.valueToElemPos.length; i++) {
                dos.writeInt(snap.valueToElemPos[i]);
            }
            dos.writeInt(snap.fileNames.length);
            for (int i = 0; i < snap.fileNames.length; i++) {
                writeString(dos, snap.fileNames[i]);
                dos.writeInt(snap.fileBytes[i].length);
                dos.write(snap.fileBytes[i]);
            }
            dos.flush();
            long crc = cos.getChecksum().getValue();
            DataOutputStream tail = new DataOutputStream(bos);
            tail.writeLong(crc);
            tail.flush();
        }
        moveAtomic(tmp, dst);
    }

    // -----------------------------------------------------------------------
    // Tier A Binary Codec (Deflate level 1 + CRC32 + atomic move)
    // -----------------------------------------------------------------------

    private static HashMap<String, CachedEntry> loadStringsFile(Path dir, String expectedFp) {
        Path file = dir.resolve("jei_strings_" + expectedFp + ".bin");
        if (!Files.isRegularFile(file)) {
            return null;
        }
        boolean corrupt = false;
        try (InputStream fis = Files.newInputStream(file);
             BufferedInputStream bis = new BufferedInputStream(fis, 65536);
             InflaterInputStream iis = new InflaterInputStream(bis)) {
            CheckedInputStream cis = new CheckedInputStream(iis, new CRC32());
            DataInputStream dis = new DataInputStream(cis);
            if (dis.readInt() != MAGIC_STRINGS || dis.readInt() != FORMAT_VERSION) {
                corrupt = true;
                return null;
            }
            String fp = readString(dis);
            if (!expectedFp.equals(fp)) {
                corrupt = true;
                return null;
            }
            int count = dis.readInt();
            if (count < 0 || count > 2_000_000) {
                corrupt = true;
                return null;
            }
            HashMap<String, CachedEntry> map = new HashMap<>(Math.max(16, (int) (count / 0.75f) + 1));
            for (int i = 0; i < count; i++) {
                String key = readString(dis);
                int flags = dis.readUnsignedByte();
                CachedEntry entry = new CachedEntry();
                if ((flags & FLAG_NAMES) != 0) {
                    entry.names = readStringList(dis);
                }
                if ((flags & FLAG_TOOLTIPS) != 0) {
                    List<String> list = readStringList(dis);
                    entry.tooltips = list.isEmpty()
                            ? Collections.emptySet()
                            : Collections.unmodifiableSet(new LinkedHashSet<>(list));
                }
                if ((flags & FLAG_TAGS) != 0) {
                    entry.tags = readStringList(dis);
                }
                if ((flags & FLAG_COLORS) != 0) {
                    entry.colors = readStringList(dis);
                }
                if ((flags & FLAG_CREATIVE_TABS) != 0) {
                    entry.creativeTabs = readStringList(dis);
                }
                map.put(key, entry);
            }
            long computedCrc = cis.getChecksum().getValue();
            long storedCrc = dis.readLong();
            if (computedCrc != storedCrc || iis.read() != -1) {
                corrupt = true;
                return null;
            }
            return map;
        } catch (Throwable t) {
            LOGGER.debug("[oalgocraft-jei-cache] Tier A string cache miss/corrupt: {}", t.toString());
            corrupt = true;
            return null;
        } finally {
            if (corrupt) {
                deleteQuietly(file);
            }
        }
    }

    private static void saveStringsFile(Path dir, String fp, HashMap<String, CachedEntry> map) throws IOException {
        Path dst = dir.resolve("jei_strings_" + fp + ".bin");
        Path tmp = dir.resolve("jei_strings_" + fp + ".bin.tmp");
        Deflater deflater = new Deflater(Deflater.BEST_SPEED);
        try (OutputStream fos = Files.newOutputStream(tmp);
             BufferedOutputStream bos = new BufferedOutputStream(fos, 65536);
             DeflaterOutputStream defOut = new DeflaterOutputStream(bos, deflater, 65536)) {
            CheckedOutputStream cos = new CheckedOutputStream(defOut, new CRC32());
            DataOutputStream dos = new DataOutputStream(cos);
            dos.writeInt(MAGIC_STRINGS);
            dos.writeInt(FORMAT_VERSION);
            writeString(dos, fp);
            dos.writeInt(map.size());
            for (Map.Entry<String, CachedEntry> e : map.entrySet()) {
                writeString(dos, e.getKey());
                CachedEntry ce = e.getValue();
                int flags = 0;
                if (ce.names != null) flags |= FLAG_NAMES;
                if (ce.tooltips != null) flags |= FLAG_TOOLTIPS;
                if (ce.tags != null) flags |= FLAG_TAGS;
                if (ce.colors != null) flags |= FLAG_COLORS;
                if (ce.creativeTabs != null) flags |= FLAG_CREATIVE_TABS;
                dos.writeByte(flags);
                if (ce.names != null) writeStringCollection(dos, ce.names);
                if (ce.tooltips != null) writeStringCollection(dos, ce.tooltips);
                if (ce.tags != null) writeStringCollection(dos, ce.tags);
                if (ce.colors != null) writeStringCollection(dos, ce.colors);
                if (ce.creativeTabs != null) writeStringCollection(dos, ce.creativeTabs);
            }
            dos.flush();
            long crc = cos.getChecksum().getValue();
            DataOutputStream tail = new DataOutputStream(defOut);
            tail.writeLong(crc);
            tail.flush();
        } finally {
            deflater.end();
        }
        moveAtomic(tmp, dst);
    }

    // -----------------------------------------------------------------------
    // Deterministic Ingredient Key & File Utilities
    // -----------------------------------------------------------------------

    @SuppressWarnings({"rawtypes", "unchecked"})
    private static String makeDeterministicKey(ITypedIngredient typed, IIngredientHelper helper, Identifier id) {
        Object uid = helper.getUid(typed, UidContext.Ingredient);
        StringBuilder sb = new StringBuilder(96);
        String typeUid = typed.getType().getUid();
        sb.append(typeUid == null ? "" : typeUid).append('|');
        sb.append(id == null ? "" : id.toString()).append('|');
        if (!appendStableUid(uid, sb, 0)) {
            return null;
        }
        return sb.toString();
    }

    private static boolean appendStableUid(Object obj, StringBuilder sb, int depth) {
        if (depth > 8) {
            return false;
        }
        if (obj == null) {
            sb.append("null");
            return true;
        }
        if (obj instanceof String s) {
            sb.append(s);
            return true;
        }
        if (obj instanceof Number || obj instanceof Boolean || obj instanceof Character || obj instanceof CharSequence) {
            sb.append(obj);
            return true;
        }
        if (obj instanceof Enum<?> en) {
            sb.append(en.getDeclaringClass().getName()).append('.').append(en.name());
            return true;
        }
        if (obj instanceof List<?> list) {
            sb.append('[');
            for (int i = 0, n = list.size(); i < n; i++) {
                if (i > 0) sb.append(',');
                if (!appendStableUid(list.get(i), sb, depth + 1)) return false;
            }
            sb.append(']');
            return true;
        }
        if (obj instanceof Collection<?> col) {
            ArrayList<String> parts = new ArrayList<>(col.size());
            for (Object elem : col) {
                StringBuilder sub = new StringBuilder();
                if (!appendStableUid(elem, sub, depth + 1)) return false;
                parts.add(sub.toString());
            }
            Collections.sort(parts);
            sb.append('{');
            for (int i = 0, n = parts.size(); i < n; i++) {
                if (i > 0) sb.append(',');
                sb.append(parts.get(i));
            }
            sb.append('}');
            return true;
        }
        if (obj instanceof Map<?, ?> map) {
            ArrayList<String> parts = new ArrayList<>(map.size());
            for (Map.Entry<?, ?> e : map.entrySet()) {
                StringBuilder sub = new StringBuilder();
                if (!appendStableUid(e.getKey(), sub, depth + 1)) return false;
                sub.append('=');
                if (!appendStableUid(e.getValue(), sub, depth + 1)) return false;
                parts.add(sub.toString());
            }
            Collections.sort(parts);
            sb.append('{');
            for (int i = 0, n = parts.size(); i < n; i++) {
                if (i > 0) sb.append(',');
                sb.append(parts.get(i));
            }
            sb.append('}');
            return true;
        }
        if (!HAS_CUSTOM_TO_STRING.get(obj.getClass()).booleanValue()) {
            return false;
        }
        sb.append(obj.toString());
        return true;
    }

    private static Path resolveCacheDir() {
        try {
            Path gameDir = FMLPaths.GAMEDIR.get();
            if (gameDir != null) {
                return gameDir.resolve(".cache").resolve("oalgocraft").resolve("jei");
            }
        } catch (Throwable ignored) {
        }
        return Path.of(".cache", "oalgocraft", "jei");
    }

    private static void pruneOldFingerprints(Path dir, String keepFp) {
        try {
            Map<String, Long> fpMtime = new HashMap<>();
            try (DirectoryStream<Path> ds = Files.newDirectoryStream(dir)) {
                for (Path p : ds) {
                    String name = p.getFileName().toString();
                    String fp = extractFingerprint(name);
                    if (fp == null) {
                        continue;
                    }
                    long mt = Files.getLastModifiedTime(p).toMillis();
                    Long prev = fpMtime.get(fp);
                    if (prev == null || mt > prev.longValue()) {
                        fpMtime.put(fp, Long.valueOf(mt));
                    }
                }
            }
            if (fpMtime.size() <= MAX_KEPT_FINGERPRINTS) {
                return;
            }
            ArrayList<Map.Entry<String, Long>> sorted = new ArrayList<>(fpMtime.entrySet());
            sorted.sort(Comparator.comparingLong((Map.Entry<String, Long> e) -> e.getValue().longValue()).reversed());
            HashMap<String, Boolean> keep = new HashMap<>();
            keep.put(keepFp, Boolean.TRUE);
            for (int i = 0; i < sorted.size() && keep.size() < MAX_KEPT_FINGERPRINTS; i++) {
                keep.put(sorted.get(i).getKey(), Boolean.TRUE);
            }
            try (DirectoryStream<Path> ds = Files.newDirectoryStream(dir)) {
                for (Path p : ds) {
                    String fp = extractFingerprint(p.getFileName().toString());
                    if (fp != null && !keep.containsKey(fp)) {
                        deleteQuietly(p);
                    }
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static String extractFingerprint(String fileName) {
        if (fileName.startsWith("jei_strings_") && fileName.endsWith(".bin")) {
            return fileName.substring("jei_strings_".length(), fileName.length() - 4);
        }
        if (fileName.startsWith("jei_lucene_") && fileName.endsWith(".bin")) {
            int restStart = "jei_lucene_".length();
            int us = fileName.indexOf('_', restStart);
            if (us > restStart) {
                return fileName.substring(restStart, us);
            }
        }
        return null;
    }

    private static void writeString(DataOutputStream dos, String s) throws IOException {
        if (s == null) {
            dos.writeInt(-1);
            return;
        }
        byte[] b = s.getBytes(StandardCharsets.UTF_8);
        dos.writeInt(b.length);
        dos.write(b);
    }

    private static String readString(DataInputStream dis) throws IOException {
        int len = dis.readInt();
        if (len < 0) {
            return null;
        }
        if (len == 0) {
            return "";
        }
        if (len > (16 << 20)) {
            throw new IOException("Oversized cached string: " + len);
        }
        byte[] b = new byte[len];
        dis.readFully(b);
        return new String(b, StandardCharsets.UTF_8);
    }

    private static void writeStringCollection(DataOutputStream dos, Collection<String> col) throws IOException {
        dos.writeInt(col.size());
        for (String s : col) {
            writeString(dos, s);
        }
    }

    private static List<String> readStringList(DataInputStream dis) throws IOException {
        int n = dis.readInt();
        if (n < 0 || n > 100_000) {
            throw new EOFException("Invalid cached list length: " + n);
        }
        if (n == 0) {
            return Collections.emptyList();
        }
        String[] arr = new String[n];
        for (int i = 0; i < n; i++) {
            String s = readString(dis);
            arr[i] = s == null ? "" : s;
        }
        return List.of(arr);
    }

    private static void moveAtomic(Path tmp, Path dst) throws IOException {
        try {
            Files.move(tmp, dst, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException atomicUnsupported) {
            Files.move(tmp, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    private static void deleteQuietly(Path p) {
        try {
            Files.deleteIfExists(p);
        } catch (Throwable ignored) {
        }
    }
}
"""

# ---------------------------------------------------------------------------
# OW2 ASM 9.x Class Patcher & Verifier (COMPUTE_MAXS + explicit frames ONLY)
# ---------------------------------------------------------------------------
ASM_PATCHER_JAVA = r"""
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
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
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

public final class JeiSessionDiskCacheAsmPatcher implements Opcodes {
    static final String MARKER = "oalgo$w5JeiCache26";

    static final String JEI_STARTER = "mezz/jei/library/startup/JeiStarter";
    static final String START_OBS = "mezz/jei/neoforge/startup/StartEventObserver";
    static final String NF_GUI_PLUGIN = "mezz/jei/neoforge/plugins/neoforge/NeoForgeGuiPlugin";
    static final String GUI_STARTER = "mezz/jei/gui/startup/JeiGuiStarter";
    static final String RES_RELOAD = "mezz/jei/gui/startup/ResourceReloadHandler";
    static final String SEARCH_LIFE = "mezz/jei/common/search/OalgoSearchLifecycle";
    static final String LIST_FACTORY = "mezz/jei/gui/ingredients/IngredientListElementFactory";
    static final String LIST_INFO = "mezz/jei/gui/ingredients/ListElementInfo";
    static final String ELEM_SEARCH = "mezz/jei/gui/search/ElementSearch";
    static final String LUCENE_STORAGE = "mezz/jei/common/search/LuceneSearchStorage";
    static final String LUCENE_BUILDER = "mezz/jei/common/search/LuceneSearchStorageBuilder";

    static final String SESSION_CACHE = "mezz/jei/library/startup/OalgoJeiSessionCache";
    static final String DISK_CACHE = "mezz/jei/gui/search/OalgoJeiSearchDiskCache";
    static final String ASYNC_START = "mezz/jei/library/startup/OalgoJeiAsyncStart";

    static final String MC = "net/minecraft/client/Minecraft";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    static final String CTX_MAP = "net/minecraft/util/context/ContextMap";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";
    static final String CONN_SRV = "mezz/jei/common/network/IConnectionToServer";
    static final String START_DATA = "mezz/jei/library/startup/StartData";
    static final String JEI_RUNTIME = "mezz/jei/library/runtime/JeiRuntime";
    static final String EVENT_HANDLERS = "mezz/jei/gui/startup/JeiEventHandlers";
    static final String INTERNAL = "mezz/jei/common/Internal";
    static final String REG_UTIL = "mezz/jei/common/util/RegistryUtil";
    static final String II_MGR = "mezz/jei/api/runtime/IIngredientManager";
    static final String II_HELPER = "mezz/jei/api/ingredients/IIngredientHelper";
    static final String II_TYPED = "mezz/jei/api/ingredients/ITypedIngredient";
    static final String II_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    static final String I_MOD_ID_HELPER = "mezz/jei/api/helpers/IModIdHelper";
    static final String I_COLOR_HELPER = "mezz/jei/api/helpers/IColorHelper";
    static final String FILTER_CFG = "mezz/jei/common/config/IIngredientFilterConfig";
    static final String DISPLAY_UTIL = "mezz/jei/gui/ingredients/DisplayNameUtil";
    static final String I_LIST_ELEM = "mezz/jei/gui/ingredients/IListElement";
    static final String PREFIX_PARSER = "mezz/jei/gui/search/ElementPrefixParser";
    static final String LUCENE_DIR = "mezz/jei/modshade/org/apache/lucene/store/Directory";
    static final String LUCENE_READER = "mezz/jei/modshade/org/apache/lucene/index/DirectoryReader";
    static final String LUCENE_SEARCHER = "mezz/jei/modshade/org/apache/lucene/search/IndexSearcher";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: JeiSessionDiskCacheAsmPatcher <patch|verify> ...");
            System.exit(2);
        }
        if ("verify".equals(args[0])) {
            for (int i = 1; i < args.length; i++) {
                byte[] raw = Files.readAllBytes(Path.of(args[i]));
                verifyClassBytes(raw, args[i]);
            }
            return;
        }
        if (!"patch".equals(args[0]) || args.length != 3) {
            System.err.println("Usage: JeiSessionDiskCacheAsmPatcher patch <inDir> <outDir>");
            System.exit(2);
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String[] classes = {
            JEI_STARTER,
            START_OBS,
            NF_GUI_PLUGIN,
            GUI_STARTER,
            RES_RELOAD,
            SEARCH_LIFE,
            LIST_FACTORY,
            LIST_INFO,
            ELEM_SEARCH,
            LUCENE_STORAGE,
            LUCENE_BUILDER,
        };
        for (String name : classes) {
            Path src = inDir.resolve(name + ".class");
            byte[] raw = Files.readAllBytes(src);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            if (!hasField(cn, MARKER)) {
                switch (name) {
                    case JEI_STARTER -> patchJeiStarter(cn);
                    case START_OBS -> patchStartEventObserver(cn);
                    case NF_GUI_PLUGIN -> patchNeoForgeGuiPlugin(cn);
                    case GUI_STARTER -> patchJeiGuiStarter(cn);
                    case RES_RELOAD -> patchResourceReloadHandler(cn);
                    case SEARCH_LIFE -> patchOalgoSearchLifecycle(cn);
                    case LIST_FACTORY -> patchIngredientListElementFactory(cn);
                    case LIST_INFO -> patchListElementInfo(cn);
                    case ELEM_SEARCH -> patchElementSearch(cn);
                    case LUCENE_STORAGE -> patchLuceneSearchStorage(cn);
                    case LUCENE_BUILDER -> patchLuceneSearchStorageBuilder(cn);
                    default -> throw new IllegalStateException("Unexpected class: " + name);
                }
                addMarker(cn);
            }
            writeAndVerify(cr, cn, outDir.resolve(name + ".class"));
        }
    }

    // -----------------------------------------------------------------------
    // 1. JeiStarter
    // -----------------------------------------------------------------------
    static void patchJeiStarter(ClassNode cn) {
        // 1a. start(): warm session reuse before oalgo$generation.incrementAndGet(),
        //     and prepareColdStart right before OalgoJeiAsyncStart.launch(...)
        MethodNode start = reqMethod(cn, "start", "()V");
        AbstractInsnNode genLoad = null;
        for (AbstractInsnNode n = start.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                    && JEI_STARTER.equals(fi.owner) && "oalgo$generation".equals(fi.name)) {
                if (fi.getPrevious() instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                    genLoad = vi;
                    break;
                }
            }
        }
        if (genLoad == null) {
            throw new IllegalStateException("JeiStarter.start() missing oalgo$generation anchor");
        }
        LabelNode lColdStart = new LabelNode();
        InsnList warm = new InsnList();
        warm.add(new VarInsnNode(ALOAD, 1)); // mc
        warm.add(new VarInsnNode(ALOAD, 2)); // level
        warm.add(new VarInsnNode(ALOAD, 3)); // registryAccess
        warm.add(new VarInsnNode(ALOAD, 0));
        warm.add(new FieldInsnNode(GETFIELD, JEI_STARTER, "data", "L" + START_DATA + ";"));
        warm.add(new MethodInsnNode(INVOKEVIRTUAL, START_DATA, "serverConnection", "()L" + CONN_SRV + ";", false));
        warm.add(new VarInsnNode(ALOAD, 0));
        warm.add(new FieldInsnNode(GETFIELD, JEI_STARTER, "plugins", "Ljava/util/List;"));
        warm.add(new VarInsnNode(ALOAD, 0));
        warm.add(new FieldInsnNode(GETFIELD, JEI_STARTER, "stopCallbacks", "Ljava/util/List;"));
        warm.add(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "tryWarmStart",
                "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONN_SRV
                + ";Ljava/util/List;Ljava/util/List;)Z", false));
        warm.add(new JumpInsnNode(IFEQ, lColdStart));
        warm.add(new VarInsnNode(ALOAD, 0));
        warm.add(new InsnNode(ICONST_1));
        warm.add(new FieldInsnNode(PUTFIELD, JEI_STARTER, "running", "Z"));
        warm.add(new VarInsnNode(ALOAD, 0));
        warm.add(new VarInsnNode(ALOAD, 1));
        warm.add(new MethodInsnNode(INVOKESPECIAL, JEI_STARTER, "verifyClientRecipes", "(L" + MC + ";)V", false));
        warm.add(new InsnNode(RETURN));
        warm.add(lColdStart);
        warm.add(new FrameNode(F_FULL, 5, new Object[]{JEI_STARTER, MC, CLIENT_LEVEL, REG_ACCESS, CTX_MAP}, 0, new Object[0]));
        start.instructions.insertBefore(genLoad, warm);

        // Insert prepareColdStart right after putfield oalgo$asyncActive = true (local 5..6 holds gen)
        AbstractInsnNode asyncActivePut = null;
        for (AbstractInsnNode n = start.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD
                    && JEI_STARTER.equals(fi.owner) && "oalgo$asyncActive".equals(fi.name)) {
                asyncActivePut = fi;
                break;
            }
        }
        if (asyncActivePut == null) {
            throw new IllegalStateException("JeiStarter.start() missing oalgo$asyncActive anchor");
        }
        InsnList prep = new InsnList();
        prep.add(new VarInsnNode(LLOAD, 5));
        prep.add(new VarInsnNode(ALOAD, 1));
        prep.add(new VarInsnNode(ALOAD, 2));
        prep.add(new VarInsnNode(ALOAD, 3));
        prep.add(new VarInsnNode(ALOAD, 0));
        prep.add(new FieldInsnNode(GETFIELD, JEI_STARTER, "data", "L" + START_DATA + ";"));
        prep.add(new MethodInsnNode(INVOKEVIRTUAL, START_DATA, "serverConnection", "()L" + CONN_SRV + ";", false));
        prep.add(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "prepareColdStart",
                "(JL" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + CONN_SRV + ";)V", false));
        start.instructions.insert(asyncActivePut, prep);

        // 1b. oalgo$commitOnMain(long, Minecraft, Object[]): snapshot baseline BEFORE "Sending Runtime"
        MethodNode commit = reqMethod(cn, "oalgo$commitOnMain", "(JL" + MC + ";[Ljava/lang/Object;)V");
        AbstractInsnNode sendingLdc = null;
        for (AbstractInsnNode n = commit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "Sending Runtime".equals(ldc.cst)) {
                sendingLdc = ldc;
                break;
            }
        }
        if (sendingLdc == null) {
            throw new IllegalStateException("JeiStarter.oalgo$commitOnMain missing Sending Runtime ldc");
        }
        InsnList snap = new InsnList();
        snap.add(new VarInsnNode(LLOAD, 1));
        snap.add(new VarInsnNode(ALOAD, 5));
        snap.add(new VarInsnNode(ALOAD, 6));
        snap.add(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "recordActiveFromPrepare",
                "(JL" + JEI_RUNTIME + ";Ljava/util/List;)V", false));
        commit.instructions.insertBefore(sendingLdc, snap);

        // 1c. stop(): park live session before Internal.onRuntimeStopped() (preserving original teardown!)
        MethodNode stop = reqMethod(cn, "stop", "()V");
        AbstractInsnNode onStopCall = null;
        for (AbstractInsnNode n = stop.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && INTERNAL.equals(mi.owner) && "onRuntimeStopped".equals(mi.name) && "()V".equals(mi.desc)) {
                onStopCall = mi;
                break;
            }
        }
        if (onStopCall == null) {
            throw new IllegalStateException("JeiStarter.stop() missing Internal.onRuntimeStopped anchor");
        }
        LabelNode lFullStop = new LabelNode();
        InsnList park = new InsnList();
        park.add(new VarInsnNode(ALOAD, 0));
        park.add(new FieldInsnNode(GETFIELD, JEI_STARTER, "stopCallbacks", "Ljava/util/List;"));
        park.add(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "tryPark", "(Ljava/util/List;)Z", false));
        park.add(new JumpInsnNode(IFEQ, lFullStop));
        park.add(new VarInsnNode(ALOAD, 0));
        park.add(new FieldInsnNode(GETFIELD, JEI_STARTER, "stopCallbacks", "Ljava/util/List;"));
        park.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
        park.add(new InsnNode(ACONST_NULL));
        park.add(new MethodInsnNode(INVOKESTATIC, REG_UTIL, "setRegistryAccess", "(L" + REG_ACCESS + ";)V", false));
        park.add(new InsnNode(RETURN));
        park.add(lFullStop);
        park.add(new FrameNode(F_FULL, 2, new Object[]{JEI_STARTER, "java/util/List"}, 0, new Object[0]));
        stop.instructions.insertBefore(onStopCall, park);
        // The stopCallbacks loop header immediately following onStopCall is originally an F_APPEND
        // [List, Iterator] delta frame relative to the 1-local [JeiStarter] frame. Because our
        // 2-local F_FULL [JeiStarter, List] now precedes it, promote that loop-header frame to an
        // explicit 3-local F_FULL [JeiStarter, List, Iterator] so subsequent F_CHOP stays exact.
        boolean fixedLoopFrame = false;
        for (AbstractInsnNode n = onStopCall.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type == F_APPEND) {
                    fn.type = F_FULL;
                    fn.local = new ArrayList<>(List.of(JEI_STARTER, "java/util/List", "java/util/Iterator"));
                    fn.stack = new ArrayList<>();
                }
                fixedLoopFrame = true;
                break;
            }
        }
        if (!fixedLoopFrame) {
            throw new IllegalStateException("JeiStarter.stop() missing loop-header FrameNode after Internal.onRuntimeStopped");
        }
    }

    // -----------------------------------------------------------------------
    // 2. StartEventObserver
    // -----------------------------------------------------------------------
    static void patchStartEventObserver(ClassNode cn) {
        MethodNode reload = reqMethod(cn, "onResourceManagerReload", "(L" + RES_MGR + ";)V");
        reload.instructions.insert(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "onReloadOrRestart", "()V", false));

        MethodNode restart = reqMethod(cn, "restart", "()V");
        restart.instructions.insert(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "onReloadOrRestart", "()V", false));
    }

    // -----------------------------------------------------------------------
    // 3. NeoForgeGuiPlugin
    // -----------------------------------------------------------------------
    static void patchNeoForgeGuiPlugin(ClassNode cn) {
        if (!hasField(cn, "oalgo$lastHandlers")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_VOLATILE, "oalgo$lastHandlers",
                    "L" + EVENT_HANDLERS + ";", null, null));
        }
        MethodNode reg = reqMethod(cn, "registerRuntime", "(Lmezz/jei/api/registration/IRuntimeRegistration;)V");
        AbstractInsnNode storeHandlers = null;
        for (AbstractInsnNode n = reg.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && GUI_STARTER.equals(mi.owner) && "start".equals(mi.name)) {
                AbstractInsnNode next = mi.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 2) {
                    storeHandlers = vi;
                    break;
                }
            }
        }
        if (storeHandlers == null) {
            throw new IllegalStateException("NeoForgeGuiPlugin.registerRuntime missing JeiGuiStarter.start astore_2");
        }
        InsnList save = new InsnList();
        save.add(new VarInsnNode(ALOAD, 0));
        save.add(new VarInsnNode(ALOAD, 2));
        save.add(new FieldInsnNode(PUTFIELD, NF_GUI_PLUGIN, "oalgo$lastHandlers", "L" + EVENT_HANDLERS + ";"));
        reg.instructions.insert(storeHandlers, save);

        if (!hasMethod(cn, "oalgo$getLastHandlers", "()L" + EVENT_HANDLERS + ";")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$getLastHandlers",
                    "()L" + EVENT_HANDLERS + ";", null, null);
            LabelNode lNull = new LabelNode();
            m.instructions.add(new FieldInsnNode(GETSTATIC, NF_GUI_PLUGIN, "oalgo$INSTANCE", "L" + NF_GUI_PLUGIN + ";"));
            m.instructions.add(new VarInsnNode(ASTORE, 0));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new JumpInsnNode(IFNULL, lNull));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, NF_GUI_PLUGIN, "oalgo$lastHandlers", "L" + EVENT_HANDLERS + ";"));
            m.instructions.add(new InsnNode(ARETURN));
            m.instructions.add(lNull);
            m.instructions.add(new FrameNode(F_FULL, 1, new Object[]{NF_GUI_PLUGIN}, 0, new Object[0]));
            m.instructions.add(new InsnNode(ACONST_NULL));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$restoreHandlers", "(L" + EVENT_HANDLERS + ";)V")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "oalgo$restoreHandlers",
                    "(L" + EVENT_HANDLERS + ";)V", null, null);
            LabelNode lDone = new LabelNode();
            m.instructions.add(new FieldInsnNode(GETSTATIC, NF_GUI_PLUGIN, "oalgo$INSTANCE", "L" + NF_GUI_PLUGIN + ";"));
            m.instructions.add(new VarInsnNode(ASTORE, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new JumpInsnNode(IFNULL, lDone));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(PUTFIELD, NF_GUI_PLUGIN, "oalgo$lastHandlers", "L" + EVENT_HANDLERS + ";"));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(PUTFIELD, NF_GUI_PLUGIN, "oalgo$pendingHandlers", "L" + EVENT_HANDLERS + ";"));
            m.instructions.add(lDone);
            m.instructions.add(new FrameNode(F_FULL, 2, new Object[]{EVENT_HANDLERS, NF_GUI_PLUGIN}, 0, new Object[0]));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }
    }

    // -----------------------------------------------------------------------
    // 4. JeiGuiStarter
    // -----------------------------------------------------------------------
    static void patchJeiGuiStarter(ClassNode cn) {
        MethodNode start = reqMethod(cn, "start",
                "(Lmezz/jei/api/registration/IRuntimeRegistration;Lmezz/jei/gui/config/JeiGuiSortingConfigData;)L"
                + EVENT_HANDLERS + ";");
        AbstractInsnNode buildListAnchor = null;
        AbstractInsnNode afterFilterStore = null;
        for (AbstractInsnNode n = start.instructions.getFirst(); n != null; n = n.getNext()) {
            if (buildListAnchor == null && n instanceof LdcInsnNode ldc
                    && "Building ingredient list".equals(ldc.cst)
                    && n.getPrevious() instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 2) {
                buildListAnchor = vi;
            }
            if (afterFilterStore == null && n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                    && "mezz/jei/gui/ingredients/IngredientFilter".equals(mi.owner) && "<init>".equals(mi.name)) {
                AbstractInsnNode next = mi.getNext();
                if (next instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 37) {
                    afterFilterStore = vi;
                }
            }
        }
        if (buildListAnchor == null || afterFilterStore == null) {
            throw new IllegalStateException("JeiGuiStarter.start() missing createBaseList / IngredientFilter anchors");
        }
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterEnd = new LabelNode();

        InsnList begin = new InsnList();
        begin.add(new VarInsnNode(ALOAD, 21)); // mc
        begin.add(new VarInsnNode(ALOAD, 22)); // level
        begin.add(new VarInsnNode(ALOAD, 23)); // registryAccess
        begin.add(new VarInsnNode(ALOAD, 28)); // ingredientFilterConfig
        begin.add(new VarInsnNode(ALOAD, 10)); // ingredientManager
        begin.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "beginGuiStart",
                "(L" + MC + ";L" + CLIENT_LEVEL + ";L" + REG_ACCESS + ";L" + FILTER_CFG + ";L" + II_MGR + ";)V", false));
        begin.add(lTryStart);
        start.instructions.insertBefore(buildListAnchor, begin);

        // Exact local table before lTryStart (0..28) for lCatch, and at afterFilterStore (0..37) for lAfterEnd
        Object[] locals29 = new Object[]{
            "mezz/jei/api/registration/IRuntimeRegistration",
            "mezz/jei/gui/config/JeiGuiSortingConfigData",
            "mezz/jei/common/util/LoggedTimer",
            CONN_SRV,
            "mezz/jei/common/gui/textures/Textures",
            "mezz/jei/common/input/IInternalKeyMappings",
            "mezz/jei/api/runtime/IScreenHelper",
            "mezz/jei/api/recipe/transfer/IRecipeTransferManager",
            "mezz/jei/common/transfer/RecipeTransferService",
            "mezz/jei/api/recipe/IRecipeManager",
            II_MGR,
            "mezz/jei/api/runtime/IEditModeConfig",
            "mezz/jei/api/search/ISearchStorageBuilderFactory",
            "mezz/jei/api/helpers/IJeiHelpers",
            "mezz/jei/api/runtime/IIngredientVisibility",
            I_COLOR_HELPER,
            I_MOD_ID_HELPER,
            "mezz/jei/api/recipe/IFocusFactory",
            "mezz/jei/api/helpers/IGuiHelper",
            "mezz/jei/api/helpers/ICodecHelper",
            "mezz/jei/gui/filter/FilterTextSource",
            MC,
            CLIENT_LEVEL,
            REG_ACCESS,
            "mezz/jei/common/config/IClientConfigs",
            "mezz/jei/common/config/IClientConfig",
            "mezz/jei/common/config/IIngredientGridConfig",
            "mezz/jei/common/config/IIngredientGridConfig",
            FILTER_CFG,
        };
        Object[] locals38 = new Object[38];
        System.arraycopy(locals29, 0, locals38, 0, 29);
        locals38[29] = "java/util/List";
        locals38[30] = "mezz/jei/gui/startup/GuiConfigData";
        locals38[31] = "mezz/jei/gui/config/ModNameSortingConfig";
        locals38[32] = "mezz/jei/gui/config/IngredientTypeSortingConfig";
        locals38[33] = "mezz/jei/common/config/IClientToggleState";
        locals38[34] = "mezz/jei/gui/config/IBookmarkConfig";
        locals38[35] = "mezz/jei/gui/config/ILookupHistoryConfig";
        locals38[36] = "java/util/function/Function";
        locals38[37] = "mezz/jei/gui/ingredients/IngredientFilter";

        InsnList end = new InsnList();
        end.add(lTryEnd);
        end.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "endGuiStart", "()V", false));
        end.add(new JumpInsnNode(GOTO, lAfterEnd));
        end.add(lCatch);
        end.add(new FrameNode(F_FULL, locals29.length, locals29, 1, new Object[]{"java/lang/Throwable"}));
        end.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "endGuiStart", "()V", false));
        end.add(new InsnNode(ATHROW));
        end.add(lAfterEnd);
        end.add(new FrameNode(F_FULL, locals38.length, locals38, 0, new Object[0]));
        start.instructions.insert(afterFilterStore, end);
        start.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));
    }

    // -----------------------------------------------------------------------
    // 5. ResourceReloadHandler
    // -----------------------------------------------------------------------
    static void patchResourceReloadHandler(ClassNode cn) {
        MethodNode m = reqMethod(cn, "onResourceManagerReload", "(L" + RES_MGR + ";)V");
        m.instructions.insert(new MethodInsnNode(INVOKESTATIC, SESSION_CACHE, "onReloadOrRestart", "()V", false));
    }

    // -----------------------------------------------------------------------
    // 6. OalgoSearchLifecycle
    // -----------------------------------------------------------------------
    static void patchOalgoSearchLifecycle(ClassNode cn) {
        MethodNode m = reqMethod(cn, "onJeiStopped", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = m.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                ret = n;
                break;
            }
        }
        if (ret == null) {
            throw new IllegalStateException("OalgoSearchLifecycle.onJeiStopped missing RETURN");
        }
        LabelNode lTry = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfter = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(lTry);
        ins.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "clearInMemoryMemo", "()V", false));
        ins.add(lEnd);
        ins.add(new JumpInsnNode(GOTO, lAfter));
        ins.add(lCatch);
        ins.add(new FrameNode(F_FULL, 0, new Object[0], 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new InsnNode(POP));
        ins.add(lAfter);
        ins.add(new FrameNode(F_FULL, 0, new Object[0], 0, new Object[0]));
        m.instructions.insertBefore(ret, ins);
        m.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lEnd, lCatch, "java/lang/Throwable"));
    }

    // -----------------------------------------------------------------------
    // 7. IngredientListElementFactory
    // -----------------------------------------------------------------------
    static void patchIngredientListElementFactory(ClassNode cn) {
        // 7a. createBaseList: pre-size ArrayList(65536) + abort check per ingredient type
        MethodNode createBase = reqMethod(cn, "createBaseList",
                "(L" + II_MGR + ";L" + FILTER_CFG + ";L" + I_MOD_ID_HELPER + ";)Ljava/util/List;");
        for (AbstractInsnNode n = createBase.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESPECIAL
                    && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                createBase.instructions.insertBefore(mi, new LdcInsnNode(Integer.valueOf(65536)));
                mi.desc = "(I)V";
                break;
            }
        }
        AbstractInsnNode addCall = null;
        for (AbstractInsnNode n = createBase.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && LIST_FACTORY.equals(mi.owner) && "addToBaseList".equals(mi.name)) {
                // Walk back to aload_3 before addToBaseList
                AbstractInsnNode cur = mi.getPrevious();
                while (cur != null && !(cur instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 3)) {
                    cur = cur.getPrevious();
                }
                addCall = cur;
                break;
            }
        }
        if (addCall == null) {
            throw new IllegalStateException("IngredientListElementFactory.createBaseList missing addToBaseList anchor");
        }
        LabelNode lContinue = new LabelNode();
        InsnList abortType = new InsnList();
        abortType.add(new MethodInsnNode(INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
        abortType.add(new JumpInsnNode(IFEQ, lContinue));
        abortType.add(new VarInsnNode(ALOAD, 3));
        abortType.add(new InsnNode(ARETURN));
        abortType.add(lContinue);
        abortType.add(new FrameNode(F_FULL, 6, new Object[]{
            II_MGR, FILTER_CFG, I_MOD_ID_HELPER, "java/util/List", "java/util/Iterator", II_TYPE
        }, 0, new Object[0]));
        createBase.instructions.insertBefore(addCall, abortType);
        // The loop-exit frame after addToBaseList is originally F_CHOP 1 relative to the 5-local
        // loop header (yielding 4 locals [II_MGR, FILTER_CFG, I_MOD_ID_HELPER, List]). Because our
        // 6-local F_FULL now precedes it, promote it to an explicit 4-local F_FULL.
        boolean fixedCreateBaseExit = false;
        for (AbstractInsnNode n = addCall.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type == F_CHOP) {
                    fn.type = F_FULL;
                    fn.local = new ArrayList<>(List.of(II_MGR, FILTER_CFG, I_MOD_ID_HELPER, "java/util/List"));
                    fn.stack = new ArrayList<>();
                }
                fixedCreateBaseExit = true;
                break;
            }
        }
        if (!fixedCreateBaseExit) {
            throw new IllegalStateException("IngredientListElementFactory.createBaseList missing loop-exit FrameNode");
        }

        // 7b. addToBaseList: cooperative abort check every 256 elements (calls OalgoJeiAsyncStart.isAborted read-only)
        MethodNode addBase = reqMethod(cn, "addToBaseList",
                "(Ljava/util/List;L" + II_MGR + ";L" + II_TYPE + ";L" + FILTER_CFG + ";L" + I_MOD_ID_HELPER + ";)V");
        AbstractInsnNode iterStore = null;
        AbstractInsnNode typedStore = null;
        for (AbstractInsnNode n = addBase.instructions.getFirst(); n != null; n = n.getNext()) {
            if (iterStore == null && n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 6) {
                iterStore = vi;
            }
            if (typedStore == null && n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == 7) {
                typedStore = vi;
            }
        }
        if (iterStore == null || typedStore == null) {
            throw new IllegalStateException("IngredientListElementFactory.addToBaseList missing iterator/typed anchors");
        }
        int counterVar = 9;
        InsnList initCounter = new InsnList();
        initCounter.add(new InsnNode(ICONST_0));
        initCounter.add(new VarInsnNode(ISTORE, counterVar));
        addBase.instructions.insert(iterStore, initCounter);

        // Promote existing compressed frames after iterStore to explicit F_FULL frames carrying
        // counterVar (local 9 = INTEGER) inside the loop and exact 6 locals at loop exit.
        int loopFramesUpdated = 0;
        int exitFramesUpdated = 0;
        List<Object> loopLocals = List.of(
                "java/util/List", II_MGR, II_TYPE, FILTER_CFG, I_MOD_ID_HELPER,
                "java/util/Collection", "java/util/Iterator", TOP, TOP, INTEGER);
        List<Object> exitLocals = List.of(
                "java/util/List", II_MGR, II_TYPE, FILTER_CFG, I_MOD_ID_HELPER,
                "java/util/Collection");
        for (AbstractInsnNode n = iterStore.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                if (fn.type == F_APPEND || fn.type == F_SAME) {
                    fn.type = F_FULL;
                    fn.local = new ArrayList<>(loopLocals);
                    fn.stack = new ArrayList<>();
                    loopFramesUpdated++;
                } else if (fn.type == F_CHOP) {
                    fn.type = F_FULL;
                    fn.local = new ArrayList<>(exitLocals);
                    fn.stack = new ArrayList<>();
                    exitFramesUpdated++;
                } else if (fn.type == F_FULL && fn.local != null && fn.local.size() >= 7) {
                    List<Object> locs = new ArrayList<>(fn.local);
                    while (locs.size() < counterVar) {
                        locs.add(TOP);
                    }
                    if (locs.size() == counterVar) {
                        locs.add(INTEGER);
                    } else {
                        locs.set(counterVar, INTEGER);
                    }
                    fn.local = locs;
                    loopFramesUpdated++;
                }
            }
        }
        if (loopFramesUpdated < 2 || exitFramesUpdated < 1) {
            throw new IllegalStateException("IngredientListElementFactory.addToBaseList unexpected frame layout: loop="
                    + loopFramesUpdated + " exit=" + exitFramesUpdated);
        }

        LabelNode lKeepGoing = new LabelNode();
        InsnList checkAbort = new InsnList();
        checkAbort.add(new IincInsnNode(counterVar, 1));
        checkAbort.add(new VarInsnNode(ILOAD, counterVar));
        checkAbort.add(new IntInsnNode(SIPUSH, 255));
        checkAbort.add(new InsnNode(IAND));
        checkAbort.add(new JumpInsnNode(IFNE, lKeepGoing));
        checkAbort.add(new MethodInsnNode(INVOKESTATIC, ASYNC_START, "isAborted", "()Z", false));
        checkAbort.add(new JumpInsnNode(IFEQ, lKeepGoing));
        checkAbort.add(new InsnNode(RETURN));
        checkAbort.add(lKeepGoing);
        checkAbort.add(new FrameNode(F_FULL, 10, new Object[]{
            "java/util/List", II_MGR, II_TYPE, FILTER_CFG, I_MOD_ID_HELPER,
            "java/util/Collection", "java/util/Iterator", II_TYPED, TOP, INTEGER
        }, 0, new Object[0]));
        addBase.instructions.insert(typedStore, checkAbort);
    }

    // -----------------------------------------------------------------------
    // 8. ListElementInfo (Tier A string cache + modNames memoization)
    // -----------------------------------------------------------------------
    static void patchListElementInfo(ClassNode cn) {
        // 8a. <init>: check bindAndGetNames before DisplayNameUtil, putNames before return
        MethodNode init = reqMethod(cn, "<init>",
                "(L" + I_LIST_ELEM + ";L" + II_MGR + ";L" + FILTER_CFG + ";L" + I_MOD_ID_HELPER + ";)V");
        AbstractInsnNode dispCall = null;
        AbstractInsnNode initRet = null;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (dispCall == null && n instanceof MethodInsnNode mi && mi.getOpcode() == INVOKESTATIC
                    && DISPLAY_UTIL.equals(mi.owner) && "getLowercaseDisplayNameForSearch".equals(mi.name)) {
                AbstractInsnNode p1 = mi.getPrevious();
                AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                if (p2 instanceof VarInsnNode v6 && v6.getOpcode() == ALOAD && v6.var == 6
                        && p1 instanceof VarInsnNode v7 && v7.getOpcode() == ALOAD && v7.var == 7) {
                    dispCall = p2;
                }
            }
            if (n.getOpcode() == RETURN) {
                initRet = n;
            }
        }
        if (dispCall == null || initRet == null) {
            throw new IllegalStateException("ListElementInfo.<init> missing DisplayNameUtil / RETURN anchors");
        }
        LabelNode lNameMiss = new LabelNode();
        InsnList nameCheck = new InsnList();
        nameCheck.add(new VarInsnNode(ALOAD, 0)); // this
        nameCheck.add(new VarInsnNode(ALOAD, 5)); // typed
        nameCheck.add(new VarInsnNode(ALOAD, 7)); // helper
        nameCheck.add(new VarInsnNode(ALOAD, 0));
        nameCheck.add(new FieldInsnNode(GETFIELD, LIST_INFO, "id", "L" + IDENT + ";"));
        nameCheck.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "bindAndGetNames",
                "(Ljava/lang/Object;L" + II_TYPED + ";L" + II_HELPER + ";L" + IDENT + ";)Ljava/util/List;", false));
        nameCheck.add(new InsnNode(DUP));
        nameCheck.add(new JumpInsnNode(IFNULL, lNameMiss));
        nameCheck.add(new VarInsnNode(ALOAD, 0));
        nameCheck.add(new InsnNode(SWAP));
        nameCheck.add(new FieldInsnNode(PUTFIELD, LIST_INFO, "names", "Ljava/util/List;"));
        nameCheck.add(new InsnNode(RETURN));
        nameCheck.add(lNameMiss);
        nameCheck.add(new FrameNode(F_FULL, 10, new Object[]{
            LIST_INFO, I_LIST_ELEM, II_MGR, FILTER_CFG, I_MOD_ID_HELPER,
            II_TYPED, "java/lang/Object", II_HELPER, "java/lang/String", "java/lang/String"
        }, 1, new Object[]{"java/util/List"}));
        nameCheck.add(new InsnNode(POP));
        init.instructions.insertBefore(dispCall, nameCheck);

        InsnList namePut = new InsnList();
        namePut.add(new VarInsnNode(ALOAD, 0));
        namePut.add(new VarInsnNode(ALOAD, 0));
        namePut.add(new FieldInsnNode(GETFIELD, LIST_INFO, "names", "Ljava/util/List;"));
        namePut.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "putNames",
                "(Ljava/lang/Object;Ljava/util/List;)V", false));
        init.instructions.insertBefore(initRet, namePut);

        // 8b. getModNames(IIngredientFilterConfig): memoize per (modIds, modNames, modIdHelper, flags)
        MethodNode getMod = reqMethod(cn, "getModNames", "(L" + FILTER_CFG + ";)Ljava/util/Collection;");
        List<AbstractInsnNode> modReturns = collectOpcodes(getMod, ARETURN);
        LabelNode lModMiss = new LabelNode();
        InsnList modHead = new InsnList();
        modHead.add(new VarInsnNode(ALOAD, 0));
        modHead.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modIds", "Ljava/util/List;"));
        modHead.add(new VarInsnNode(ALOAD, 0));
        modHead.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modNames", "Ljava/util/List;"));
        modHead.add(new VarInsnNode(ALOAD, 0));
        modHead.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modIdHelper", "L" + I_MOD_ID_HELPER + ";"));
        modHead.add(new VarInsnNode(ALOAD, 1));
        modHead.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "getModNames",
                "(Ljava/util/List;Ljava/util/List;L" + I_MOD_ID_HELPER + ";L" + FILTER_CFG + ";)Ljava/util/Collection;",
                false));
        modHead.add(new InsnNode(DUP));
        modHead.add(new JumpInsnNode(IFNULL, lModMiss));
        modHead.add(new InsnNode(ARETURN));
        modHead.add(lModMiss);
        modHead.add(new FrameNode(F_FULL, 2, new Object[]{LIST_INFO, FILTER_CFG}, 1, new Object[]{"java/util/Collection"}));
        modHead.add(new InsnNode(POP));
        getMod.instructions.insert(modHead);
        for (AbstractInsnNode r : modReturns) {
            InsnList store = new InsnList();
            store.add(new InsnNode(DUP));
            store.add(new VarInsnNode(ALOAD, 0));
            store.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modIds", "Ljava/util/List;"));
            store.add(new InsnNode(SWAP));
            // Use local 6 as temp? Easier: putModNames(Collection, List, List, IModIdHelper, IIngredientFilterConfig) — no, just store in local or reorder args via stack!
            // Cleaner: store result in a new local slot, call putModNames, reload!
            // Let's check max locals of getModNames: locals 0..5 used; local 6 is free!
            store.clear();
            store.add(new VarInsnNode(ASTORE, 6));
            store.add(new VarInsnNode(ALOAD, 0));
            store.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modIds", "Ljava/util/List;"));
            store.add(new VarInsnNode(ALOAD, 0));
            store.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modNames", "Ljava/util/List;"));
            store.add(new VarInsnNode(ALOAD, 0));
            store.add(new FieldInsnNode(GETFIELD, LIST_INFO, "modIdHelper", "L" + I_MOD_ID_HELPER + ";"));
            store.add(new VarInsnNode(ALOAD, 1));
            store.add(new VarInsnNode(ALOAD, 6));
            store.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "putModNames",
                    "(Ljava/util/List;Ljava/util/List;L" + I_MOD_ID_HELPER + ";L" + FILTER_CFG
                    + ";Ljava/util/Collection;)V", false));
            store.add(new VarInsnNode(ALOAD, 6));
            getMod.instructions.insertBefore(r, store);
        }

        // 8c. getTooltipStrings / getTagStrings / getColorNames / getCreativeTabsStrings
        wrapSimpleCacheGetter(cn, "getTooltipStrings",
                "(L" + FILTER_CFG + ";L" + II_MGR + ";)Ljava/util/Set;",
                new Object[]{LIST_INFO, FILTER_CFG, II_MGR},
                "getTooltips", "putTooltips", "java/util/Set");
        wrapSimpleCacheGetter(cn, "getTagStrings",
                "(L" + II_MGR + ";)Ljava/util/Collection;",
                new Object[]{LIST_INFO, II_MGR},
                "getTags", "putTags", "java/util/Collection");
        wrapSimpleCacheGetter(cn, "getColorNames",
                "(L" + II_MGR + ";L" + I_COLOR_HELPER + ";)Ljava/util/Collection;",
                new Object[]{LIST_INFO, II_MGR, I_COLOR_HELPER},
                "getColors", "putColors", "java/util/Collection");
        wrapSimpleCacheGetter(cn, "getCreativeTabsStrings",
                "(L" + II_MGR + ";)Ljava/util/Collection;",
                new Object[]{LIST_INFO, II_MGR},
                "getCreativeTabs", "putCreativeTabs", "java/util/Collection");
    }

    static void wrapSimpleCacheGetter(
            ClassNode cn,
            String methodName,
            String methodDesc,
            Object[] headLocals,
            String cacheGet,
            String cachePut,
            String retInternal) {
        MethodNode mn = reqMethod(cn, methodName, methodDesc);
        List<AbstractInsnNode> returns = collectOpcodes(mn, ARETURN);
        LabelNode lMiss = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(ALOAD, 0));
        head.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, cacheGet,
                "(Ljava/lang/Object;)L" + retInternal + ";", false));
        head.add(new InsnNode(DUP));
        head.add(new JumpInsnNode(IFNULL, lMiss));
        head.add(new InsnNode(ARETURN));
        head.add(lMiss);
        head.add(new FrameNode(F_FULL, headLocals.length, headLocals, 1, new Object[]{retInternal}));
        head.add(new InsnNode(POP));
        mn.instructions.insert(head);

        for (AbstractInsnNode r : returns) {
            InsnList put = new InsnList();
            put.add(new InsnNode(DUP));
            put.add(new VarInsnNode(ALOAD, 0));
            put.add(new InsnNode(SWAP));
            put.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, cachePut,
                    "(Ljava/lang/Object;L" + retInternal + ";)V", false));
            mn.instructions.insertBefore(r, put);
        }
    }

    // -----------------------------------------------------------------------
    // 9. ElementSearch
    // -----------------------------------------------------------------------
    static void patchElementSearch(ClassNode cn) {
        MethodNode rebuild = reqMethod(cn, "oalgo$rebuildIndexesParallel",
                "(Ljava/util/Collection;Ljava/util/Collection;)V");
        LabelNode lFallback = new LabelNode();
        InsnList hook = new InsnList();
        hook.add(new VarInsnNode(ALOAD, 0));
        hook.add(new FieldInsnNode(GETFIELD, ELEM_SEARCH, "elementPrefixParser", "L" + PREFIX_PARSER + ";"));
        hook.add(new VarInsnNode(ALOAD, 0));
        hook.add(new FieldInsnNode(GETFIELD, ELEM_SEARCH, "prefixedSearchables", "Ljava/util/Map;"));
        hook.add(new VarInsnNode(ALOAD, 1));
        hook.add(new VarInsnNode(ALOAD, 2));
        hook.add(new MethodInsnNode(INVOKESTATIC, DISK_CACHE, "rebuildIndexesCached",
                "(L" + PREFIX_PARSER + ";Ljava/util/Map;Ljava/util/Collection;Ljava/util/Collection;)Z", false));
        hook.add(new JumpInsnNode(IFEQ, lFallback));
        hook.add(new InsnNode(RETURN));
        hook.add(lFallback);
        hook.add(new FrameNode(F_FULL, 3, new Object[]{
            ELEM_SEARCH, "java/util/Collection", "java/util/Collection"
        }, 0, new Object[0]));
        rebuild.instructions.insert(hook);
    }

    // -----------------------------------------------------------------------
    // 10. LuceneSearchStorage (minimal synchronized snapshot accessors)
    // -----------------------------------------------------------------------
    static void patchLuceneSearchStorage(ClassNode cn) {
        if (!hasMethod(cn, "oalgo$getDirectory", "()L" + LUCENE_DIR + ";")) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$getDirectory", "()L" + LUCENE_DIR + ";", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "directory", "L" + LUCENE_DIR + ";"));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$getValues", "()Ljava/util/List;")) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$getValues", "()Ljava/util/List;", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "values", "Ljava/util/List;"));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$getValueIds", "()Ljava/util/Map;")) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$getValueIds", "()Ljava/util/Map;", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "valueIds", "Ljava/util/Map;"));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$isSnapshotReady", "()Z")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNCHRONIZED, "oalgo$isSnapshotReady", "()Z", null, null);
            LabelNode lFalse = new LabelNode();
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "reader", "L" + LUCENE_READER + ";"));
            m.instructions.add(new JumpInsnNode(IFNULL, lFalse));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "pending", "Ljava/util/ArrayList;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFEQ, lFalse));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "freeValueIds", "Ljava/util/ArrayDeque;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayDeque", "isEmpty", "()Z", false));
            m.instructions.add(new JumpInsnNode(IFEQ, lFalse));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "values", "Ljava/util/List;"));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            m.instructions.add(new JumpInsnNode(IFNE, lFalse));
            m.instructions.add(new InsnNode(ICONST_1));
            m.instructions.add(new InsnNode(IRETURN));
            m.instructions.add(lFalse);
            m.instructions.add(new FrameNode(F_FULL, 1, new Object[]{LUCENE_STORAGE}, 0, new Object[0]));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$resetForSnapshotLoad", "()V")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNCHRONIZED, "oalgo$resetForSnapshotLoad", "()V", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "values", "Ljava/util/List;"));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "valueIds", "Ljava/util/Map;"));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "pending", "Ljava/util/ArrayList;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "freeValueIds", "Ljava/util/ArrayDeque;"));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayDeque", "clear", "()V", false));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new FieldInsnNode(PUTFIELD, LUCENE_STORAGE, "readerDirty", "Z"));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
        }
        if (!hasMethod(cn, "oalgo$finishSnapshotLoad", "()Z")) {
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_SYNCHRONIZED, "oalgo$finishSnapshotLoad", "()Z", null, null);
            LabelNode lFalse = new LabelNode();
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new InsnNode(ICONST_1));
            m.instructions.add(new FieldInsnNode(PUTFIELD, LUCENE_STORAGE, "readerDirty", "Z"));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, LUCENE_STORAGE, "refresh", "()V", false));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_STORAGE, "searcher", "L" + LUCENE_SEARCHER + ";"));
            m.instructions.add(new JumpInsnNode(IFNULL, lFalse));
            m.instructions.add(new InsnNode(ICONST_1));
            m.instructions.add(new InsnNode(IRETURN));
            m.instructions.add(lFalse);
            m.instructions.add(new FrameNode(F_FULL, 1, new Object[]{LUCENE_STORAGE}, 0, new Object[0]));
            m.instructions.add(new InsnNode(ICONST_0));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
        }
    }

    // -----------------------------------------------------------------------
    // 11. LuceneSearchStorageBuilder
    // -----------------------------------------------------------------------
    static void patchLuceneSearchStorageBuilder(ClassNode cn) {
        if (!hasMethod(cn, "oalgo$getStorage", "()L" + LUCENE_STORAGE + ";")) {
            MethodNode m = new MethodNode(ACC_PUBLIC, "oalgo$getStorage", "()L" + LUCENE_STORAGE + ";", null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new FieldInsnNode(GETFIELD, LUCENE_BUILDER, "storage", "L" + LUCENE_STORAGE + ";"));
            m.instructions.add(new InsnNode(ARETURN));
            cn.methods.add(m);
        }
    }

    // -----------------------------------------------------------------------
    // Helpers & Verification
    // -----------------------------------------------------------------------
    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    static List<AbstractInsnNode> collectOpcodes(MethodNode mn, int opcode) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == opcode) {
                out.add(n);
            }
        }
        return out;
    }

    static void writeAndVerify(ClassReader cr, ClassNode cn, Path outFile) throws Exception {
        Files.createDirectories(outFile.getParent());
        int preMajor = cn.version & 0xFFFF;
        if (preMajor > 69) {
            throw new IllegalStateException("Class major version > 69 in " + cn.name + ": " + preMajor);
        }
        for (MethodNode m : cn.methods) {
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.type == F_NEW) {
                    throw new IllegalStateException("Forbidden F_NEW frame in " + cn.name + "." + m.name + m.desc);
                }
            }
        }
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClassBytes(bytes, cn.name);
        Files.write(outFile, bytes);
    }

    static void verifyClassBytes(byte[] bytes, String label) throws Exception {
        if (bytes.length < 8) {
            throw new IllegalStateException("Truncated class bytes in " + label);
        }
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69 (Java 25) in " + label + ": " + major);
        }
        ClassNode checked = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(checked, true), 0);
        int parsedMajor = checked.version & 0xFFFF;
        if (parsedMajor > 69) {
            throw new IllegalStateException("Parsed class major version > 69 (Java 25) in " + label + ": " + parsedMajor);
        }

        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode f : checked.fields) {
            if (!fieldKeys.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode m : checked.methods) {
            if (!methodKeys.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(checked.name, m);
            } catch (Throwable e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + label + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }
}
"""


def _resolve_jar(target: Path) -> Path:
    if target.is_dir():
        cand = target / TARGET_JAR
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{TARGET_JAR} not found in directory {target}")
    if target.is_file():
        return target
    raise FileNotFoundError(f"Target not found: {target}")


def _check_jar(jar_path: Path) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for stripped in STRIPPED_ENTRIES:
            if stripped in names:
                reasons.append(f"unstripped entry present: {stripped}")
        for cls in NEW_CLASSES:
            if cls not in names:
                reasons.append(f"missing new class: {cls}")
        for cls in MODIFIED_CLASSES:
            if cls not in names:
                reasons.append(f"missing target class: {cls}")
                continue
            if MARKER_BYTES not in zf.read(cls):
                reasons.append(f"missing marker {MARKER_NAME} in {cls}")
    return len(reasons) == 0, reasons


def _run_checked(cmd: list[str], label: str) -> None:
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        out = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")
        raise RuntimeError(f"{label} failed (rc={proc.returncode}):\n{out}")


def _strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    if not sections:
        return manifest_bytes
    kept: list[str] = []
    for idx, section in enumerate(sections):
        lines = [ln for ln in section.split("\n") if ln != ""]
        if not lines:
            continue
        if idx == 0:
            kept.append("\r\n".join(lines))
        else:
            if any(re.match(r"^(SHA-?256|SHA-?1|MD5)-Digest\s*:", ln, re.I) for ln in lines):
                continue
            kept.append("\r\n".join(lines))
    if not kept:
        return manifest_bytes
    return ("\r\n\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def _extract_entries(jar_path: Path, rel_paths: tuple[str, ...], dest: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in rel_paths:
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(rel))


def _extract_jij_jars(jar_path: Path, dest: Path) -> list[Path]:
    jij_paths: list[Path] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                out = dest / Path(info.filename).name
                out.write_bytes(zf.read(info.filename))
                jij_paths.append(out)
    return jij_paths


def _build_replacements(jar_path: Path, asm_cp: str, javac_exe: str, java_exe: str, work: Path) -> dict[str, bytes]:
    in_dir = work / "in_classes"
    out_dir = work / "out_classes"
    stub_src_dir = work / "stub_src"
    stub_cls_dir = work / "stub_cls"
    helper_src_dir = work / "helper_src"
    patcher_cls_dir = work / "patcher_cls"
    jij_dir = work / "jij_jars"
    for d in (in_dir, out_dir, stub_src_dir, stub_cls_dir, helper_src_dir, patcher_cls_dir, jij_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Compile OW2 ASM patcher
    asm_src = work / "JeiSessionDiskCacheAsmPatcher.java"
    asm_src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
    _run_checked(
        [javac_exe, "--release", "25", "-Xlint:none", "-cp", asm_cp, "-d", str(patcher_cls_dir), str(asm_src)],
        "javac JeiSessionDiskCacheAsmPatcher",
    )

    # 2. Extract and ASM-patch all 11 owned existing classes
    _extract_entries(jar_path, MODIFIED_CLASSES, in_dir)
    run_cp = os.pathsep.join([str(patcher_cls_dir), asm_cp])
    _run_checked(
        [java_exe, "-cp", run_cp, "JeiSessionDiskCacheAsmPatcher", "patch", str(in_dir), str(out_dir)],
        "JeiSessionDiskCacheAsmPatcher patch",
    )

    # 3. Compile minimal compile-only MC/NeoForge/Log4j stubs (never packaged into JAR)
    stub_files: list[str] = []
    for rel, src in COMPILE_STUBS.items():
        p = stub_src_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, encoding="utf-8")
        stub_files.append(str(p))
    _run_checked(
        [javac_exe, "--release", "25", "-Xlint:none", "-d", str(stub_cls_dir), *stub_files],
        "javac compile-only stubs",
    )

    # 4. Extract nested JiJ jars (mezz_config) and compile our 3 helper classes cleanly with javac --release 25
    jij_jars = _extract_jij_jars(jar_path, jij_dir)
    helper_map = {
        "mezz/jei/library/startup/OalgoJeiWorldFingerprint.java": WORLD_FINGERPRINT_JAVA,
        "mezz/jei/library/startup/OalgoJeiSessionCache.java": SESSION_CACHE_JAVA,
        "mezz/jei/gui/search/OalgoJeiSearchDiskCache.java": SEARCH_DISK_CACHE_JAVA,
    }
    helper_files: list[str] = []
    for rel, src in helper_map.items():
        p = helper_src_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src, encoding="utf-8")
        helper_files.append(str(p))

    compile_cp_parts = [str(out_dir), str(jar_path), *[str(j) for j in jij_jars], str(stub_cls_dir)]
    compile_cp = os.pathsep.join(compile_cp_parts)
    _run_checked(
        [javac_exe, "--release", "25", "-Xlint:none", "-cp", compile_cp, "-d", str(out_dir), *helper_files],
        "javac OalgoJei helper classes",
    )

    # 5. Verify EVERY newly compiled helper class (including inner classes) with CheckClassAdapter + BasicVerifier
    helper_class_files = [
        str(p)
        for p in sorted(out_dir.rglob("OalgoJei*.class"))
    ]
    if not helper_class_files:
        raise RuntimeError("No OalgoJei*.class files were compiled")
    _run_checked(
        [java_exe, "-cp", run_cp, "JeiSessionDiskCacheAsmPatcher", "verify", *helper_class_files],
        "verify synthesized helper classes",
    )

    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()
    return replacements


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".w5jeicache.tmp")
    written: set[str] = set()
    stripped_set = set(STRIPPED_ENTRIES)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in stripped_set:
                    continue
                if info.filename in written:
                    continue
                written.add(info.filename)
                data = replacements[info.filename] if info.filename in replacements else zin.read(info.filename)
                if info.filename == "META-INF/MANIFEST.MF":
                    data = _strip_manifest_digests(data)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                if info.is_dir() or info.filename.endswith("/") or (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = (
                        info.compress_type
                        if info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        else zipfile.ZIP_DEFLATED
                    )
                zout.writestr(out_info, data)
            for rel, data in sorted(replacements.items()):
                if rel in written:
                    continue
                out_info = zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME)
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> int:
    ok, _ = _check_jar(jar_path)
    if ok:
        print(f"ALREADY_PATCHED: {jar_path.name} (sha256={sha256_file(jar_path)[:16]})")
        return 0
    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars(Path(asm_dir) if asm_dir else None)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)
    with tempfile.TemporaryDirectory(prefix="w5_jei_cache_") as td:
        replacements = _build_replacements(jar_path, asm_cp, javac_exe, java_exe, Path(td))
        _rewrite_jar(jar_path, replacements)
    ok_after, reasons = _check_jar(jar_path)
    if not ok_after:
        raise RuntimeError(f"Post-apply check failed on {jar_path.name}: {'; '.join(reasons)}")
    print(f"PATCHED: {jar_path.name} ({len(replacements)} classes, stripped={list(STRIPPED_ENTRIES)}, sha256={sha256_file(jar_path)[:16]})")
    return 0


def self_test(jar_path: Path, asm_dir: str | None = None) -> int:
    with tempfile.TemporaryDirectory(prefix="w5_jei_cache_selftest_") as td:
        tmp_jar = Path(td) / jar_path.name
        shutil.copy2(jar_path, tmp_jar)
        ok_before, reasons = _check_jar(tmp_jar)
        print(f"SELF-TEST pre-check: patched={ok_before} ({len(reasons)} pending)")
        apply_jar(tmp_jar, asm_dir)
        sha1 = sha256_file(tmp_jar)
        ok_after, reasons_after = _check_jar(tmp_jar)
        if not ok_after:
            print(f"SELF-TEST FAIL post-check: {reasons_after}", file=sys.stderr)
            return 1
        apply_jar(tmp_jar, asm_dir)
        sha2 = sha256_file(tmp_jar)
        if sha1 != sha2:
            print(f"SELF-TEST FAIL idempotency: {sha1} != {sha2}", file=sys.stderr)
            return 1
        print(f"SELF-TEST PASS: idempotent sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave 5 JEI warm session reuse & fingerprinted disk cache patcher for JEI-Suite-26.4.jar"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently in-place")
    mode.add_argument("--self-test", action="store_true", help="Apply on a temp copy and assert check + idempotency")
    parser.add_argument("--asm-dir", metavar="DIR", help="Optional OW2 ASM 9.x directory")
    parser.add_argument("target", type=Path, help="Path to JEI-Suite-26.4.jar or mods directory")
    args = parser.parse_args()

    try:
        jar_path = _resolve_jar(args.target)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        ok, reasons = _check_jar(jar_path)
        if ok:
            print(f"OK (patched): {jar_path.name}")
            return 0
        print(f"NEEDS_PATCH: {jar_path.name} ({'; '.join(reasons[:5])})")
        return 1
    if args.apply:
        return apply_jar(jar_path, args.asm_dir)
    return self_test(jar_path, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
