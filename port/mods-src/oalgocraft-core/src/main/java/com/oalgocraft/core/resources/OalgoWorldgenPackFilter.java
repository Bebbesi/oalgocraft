package com.oalgocraft.core.resources;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.core.OalgoCraft;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackLocationInfo;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.metadata.MetadataSectionType;
import net.minecraft.server.packs.repository.KnownPack;
import net.minecraft.server.packs.resources.IoSupplier;
import net.neoforged.fml.ModList;

import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;

/**
 * Protects MC 26.4 server data loading from legacy 1.21.1 files inside KubeJS's
 * {@code kubejs/data/} folder ({@code KubeFileResourcePack [data]}):
 *
 * <ol>
 *   <li>Filters {@code oalgocraft:{dimension,dimension_type,worldgen}/*} when {@code oalgocraft-core}
 *       provides authoritative 26.4 worldgen (leaving {@code oalgocraft:recipe/*} untouched).</li>
 *   <li>Filters legacy KubeJS {@code loot_table/*} and {@code recipe/*} overrides for unloaded
 *       1.21.1 mods ({@code spelunkery}, {@code hexerei}, {@code chemica}, {@code tfmg}).</li>
 *   <li>Filters stale KubeJS {@code create:{loot_table,recipe}/*} overrides referencing unloaded
 *       dependencies (restoring Create 26.4's built-in recipes/loot tables) and legacy 1.21.1
 *       {@code createdeco:recipe/*} object-ingredient overrides (restoring CreateDeco 26.4's valid
 *       {@code createdeco:placard} recipe).</li>
 * </ol>
 */
public final class OalgoWorldgenPackFilter {
    private static final String KUBE_FILE_PACK_CLASS = "dev.latvian.mods.kubejs.script.data.KubeFileResourcePack";
    private static final Identifier CORE_WORLDGEN_MARKER =
            Identifier.fromNamespaceAndPath(OalgoCraft.MOD_ID, "dimension_type/age07.json");
    private static final String LEGENDARY_MONSTERS_MOD_ID = "legendary_monsters";
    private static final String SOUNDS_JSON_PATH = "sounds.json";
    private static final Set<String> LEGACY_OPTIONAL_MOD_DEPS = Set.of("spelunkery", "hexerei", "chemica", "tfmg");

    private OalgoWorldgenPackFilter() {
    }

    public static List<PackResources> filterKubeJsPacks(PackType type, List<PackResources> packs) {
        return filterKubeJsPacks(type, packs, OalgoWorldgenPackFilter::isModLoadedSafe);
    }

    static List<PackResources> filterKubeJsPacks(
            PackType type,
            List<PackResources> packs,
            Predicate<String> isModLoaded
    ) {
        if (packs == null || packs.isEmpty()) {
            return packs;
        }
        if (type == PackType.CLIENT_RESOURCES) {
            if (isModLoaded.test(LEGENDARY_MONSTERS_MOD_ID)) {
                return packs;
            }
            boolean hasKubePack = false;
            for (PackResources pack : packs) {
                if (isKubeFilePack(pack)) {
                    hasKubePack = true;
                    break;
                }
            }
            if (!hasKubePack) {
                return packs;
            }
            List<PackResources> wrapped = new ArrayList<>(packs.size());
            for (PackResources pack : packs) {
                wrapped.add(isKubeFilePack(pack)
                        ? new FilteringPackResources(pack, false, true, isModLoaded)
                        : pack);
            }
            return wrapped;
        }
        if (type != PackType.SERVER_DATA) {
            return packs;
        }
        boolean hasKubePack = false;
        boolean hasAuthoritativeCoreWorldgen = false;
        for (PackResources pack : packs) {
            if (isKubeFilePack(pack)) {
                hasKubePack = true;
            } else if (pack.getNamespaces(PackType.SERVER_DATA).contains(OalgoCraft.MOD_ID)
                    && pack.getResource(PackType.SERVER_DATA, CORE_WORLDGEN_MARKER) != null) {
                hasAuthoritativeCoreWorldgen = true;
            }
        }
        if (!hasKubePack) {
            return packs;
        }

        List<PackResources> wrapped = new ArrayList<>(packs.size());
        for (PackResources pack : packs) {
            wrapped.add(isKubeFilePack(pack)
                    ? new FilteringPackResources(pack, hasAuthoritativeCoreWorldgen, isModLoaded)
                    : pack);
        }
        return wrapped;
    }

    private static boolean isModLoadedSafe(String modId) {
        try {
            ModList list = ModList.get();
            return list != null && list.isLoaded(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static boolean isKubeFilePack(PackResources pack) {
        if (pack == null || pack instanceof FilteringPackResources) {
            return false;
        }
        return isKubePackIdentity(pack.getClass().getName(), pack.packId());
    }

    static boolean isKubePackIdentity(String className, String packId) {
        return KUBE_FILE_PACK_CLASS.equals(className)
                || (packId != null && packId.startsWith("KubeJS File Resource Pack"));
    }

    public static boolean isShadowedWorldgenPath(Identifier id) {
        return id != null && isShadowedWorldgenPath(id.getNamespace(), id.getPath());
    }

    static boolean isShadowedWorldgenPath(String namespace, String path) {
        if (!OalgoCraft.MOD_ID.equals(namespace) || path == null) {
            return false;
        }
        return path.startsWith("dimension/")
                || path.startsWith("dimension_type/")
                || path.startsWith("worldgen/");
    }

    static boolean isUnloadedModOverridePath(String namespace, String path, Predicate<String> isModLoaded) {
        if (namespace == null || path == null || !LEGACY_OPTIONAL_MOD_DEPS.contains(namespace)) {
            return false;
        }
        return !isModLoaded.test(namespace)
                && (path.startsWith("loot_table/") || path.startsWith("recipe/"));
    }

    static boolean mayNeedContentCheck(String namespace, String path) {
        if (path == null) {
            return false;
        }
        if ("create".equals(namespace)) {
            return path.startsWith("loot_table/") || path.startsWith("recipe/");
        }
        if ("createdeco".equals(namespace)) {
            return path.startsWith("recipe/");
        }
        return false;
    }

    static boolean mayContainFilteredPath(String namespace, String searchPath, Predicate<String> isModLoaded) {
        if (namespace == null || searchPath == null) {
            return false;
        }
        if (OalgoCraft.MOD_ID.equals(namespace)) {
            return searchPath.isEmpty()
                    || searchPath.startsWith("dimension")
                    || searchPath.startsWith("worldgen");
        }
        if (LEGACY_OPTIONAL_MOD_DEPS.contains(namespace) && !isModLoaded.test(namespace)) {
            return searchPath.isEmpty()
                    || searchPath.startsWith("loot_table")
                    || searchPath.startsWith("recipe");
        }
        if ("create".equals(namespace)) {
            return searchPath.isEmpty()
                    || searchPath.startsWith("loot_table")
                    || searchPath.startsWith("recipe");
        }
        if ("createdeco".equals(namespace)) {
            return searchPath.isEmpty() || searchPath.startsWith("recipe");
        }
        return false;
    }

    static boolean mayContainShadowedPath(String namespace, String searchPath) {
        if (!OalgoCraft.MOD_ID.equals(namespace) || searchPath == null) {
            return false;
        }
        return searchPath.isEmpty()
                || searchPath.startsWith("dimension")
                || searchPath.startsWith("worldgen");
    }

    static boolean isLegacyOverrideJson(String namespace, String path, String jsonText, Predicate<String> isModLoaded) {
        if (jsonText == null || jsonText.isBlank()) {
            return false;
        }
        try {
            JsonElement rootEl = JsonParser.parseString(jsonText);
            if (!rootEl.isJsonObject()) {
                return false;
            }
            JsonObject root = rootEl.getAsJsonObject();
            if ("create".equals(namespace) && (path.startsWith("loot_table/") || path.startsWith("recipe/"))) {
                return referencesUnloadedOptionalMod(root, isModLoaded);
            }
            if ("createdeco".equals(namespace) && path.startsWith("recipe/")) {
                return hasLegacyObjectIngredient(root);
            }
            return false;
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    private static boolean referencesUnloadedOptionalMod(JsonElement element, Predicate<String> isModLoaded) {
        if (element == null || element.isJsonNull()) {
            return false;
        }
        if (element.isJsonPrimitive() && element.getAsJsonPrimitive().isString()) {
            String s = element.getAsString();
            int colon = s.indexOf(':');
            if (colon > 0) {
                String dep = s.substring(0, colon);
                return LEGACY_OPTIONAL_MOD_DEPS.contains(dep) && !isModLoaded.test(dep);
            }
            return false;
        }
        if (element.isJsonArray()) {
            for (JsonElement child : element.getAsJsonArray()) {
                if (referencesUnloadedOptionalMod(child, isModLoaded)) {
                    return true;
                }
            }
            return false;
        }
        if (element.isJsonObject()) {
            for (Map.Entry<String, JsonElement> entry : element.getAsJsonObject().entrySet()) {
                if ("neoforge:conditions".equals(entry.getKey())) {
                    continue;
                }
                if (referencesUnloadedOptionalMod(entry.getValue(), isModLoaded)) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean hasLegacyObjectIngredient(JsonObject root) {
        JsonElement ingredientsEl = root.get("ingredients");
        if (ingredientsEl == null || !ingredientsEl.isJsonArray()) {
            return false;
        }
        JsonArray arr = ingredientsEl.getAsJsonArray();
        for (JsonElement item : arr) {
            if (item.isJsonObject()) {
                return true;
            }
        }
        return false;
    }

    public static PackResources hideLegacyDataMaps(PackResources pack) {
        if (pack == null || pack instanceof FilteringPackResources) {
            if (pack instanceof FilteringPackResources existing && existing.filterLegacyDataMaps) {
                return existing;
            }
            if (pack instanceof FilteringPackResources existing) {
                return new FilteringPackResources(
                        existing.delegate,
                        existing.filterOalgoWorldgen,
                        existing.applyKubeFilters,
                        existing.filterMissingLegendaryMonstersSounds,
                        true,
                        existing.isModLoaded
                );
            }
            return null;
        }
        return new FilteringPackResources(pack, false, false, false, true, OalgoWorldgenPackFilter::isModLoadedSafe);
    }

    public static final class FilteringPackResources implements PackResources {
        final PackResources delegate;
        final boolean filterOalgoWorldgen;
        final boolean applyKubeFilters;
        final boolean filterMissingLegendaryMonstersSounds;
        final boolean filterLegacyDataMaps;
        final Predicate<String> isModLoaded;
        private final ConcurrentHashMap<Identifier, Boolean> contentFilterCache = new ConcurrentHashMap<>();

        public FilteringPackResources(PackResources delegate) {
            this(delegate, true, true, false, false, OalgoWorldgenPackFilter::isModLoadedSafe);
        }

        FilteringPackResources(
                PackResources delegate,
                boolean filterOalgoWorldgen,
                Predicate<String> isModLoaded
        ) {
            this(delegate, filterOalgoWorldgen, true, false, false, isModLoaded);
        }

        FilteringPackResources(
                PackResources delegate,
                boolean filterOalgoWorldgen,
                boolean filterMissingLegendaryMonstersSounds,
                Predicate<String> isModLoaded
        ) {
            this(delegate, filterOalgoWorldgen, false, filterMissingLegendaryMonstersSounds, false, isModLoaded);
        }

        FilteringPackResources(
                PackResources delegate,
                boolean filterOalgoWorldgen,
                boolean applyKubeFilters,
                boolean filterMissingLegendaryMonstersSounds,
                boolean filterLegacyDataMaps,
                Predicate<String> isModLoaded
        ) {
            this.delegate = delegate;
            this.filterOalgoWorldgen = filterOalgoWorldgen;
            this.applyKubeFilters = applyKubeFilters;
            this.filterMissingLegendaryMonstersSounds = filterMissingLegendaryMonstersSounds;
            this.filterLegacyDataMaps = filterLegacyDataMaps;
            this.isModLoaded = isModLoaded;
        }

        private boolean shouldFilterResource(PackType type, Identifier location) {
            if (location == null) {
                return false;
            }
            if (type == PackType.CLIENT_RESOURCES) {
                return filterMissingLegendaryMonstersSounds
                        && LEGENDARY_MONSTERS_MOD_ID.equals(location.getNamespace())
                        && SOUNDS_JSON_PATH.equals(location.getPath());
            }
            if (type != PackType.SERVER_DATA) {
                return false;
            }
            String ns = location.getNamespace();
            String path = location.getPath();
            if (filterLegacyDataMaps && LegacyDataMapBridge.isLegacyDataMapPath(ns, path)) {
                return true;
            }
            if (!applyKubeFilters) {
                return false;
            }
            if (filterOalgoWorldgen && isShadowedWorldgenPath(ns, path)) {
                return true;
            }
            if (isUnloadedModOverridePath(ns, path, isModLoaded)) {
                return true;
            }
            if (mayNeedContentCheck(ns, path)) {
                return contentFilterCache.computeIfAbsent(location, this::inspectDelegateJson);
            }
            return false;
        }

        private boolean inspectDelegateJson(Identifier location) {
            IoSupplier<InputStream> supplier = delegate.getResource(PackType.SERVER_DATA, location);
            if (supplier == null) {
                return false;
            }
            try (InputStream in = supplier.get();
                 InputStreamReader reader = new InputStreamReader(in, StandardCharsets.UTF_8)) {
                StringBuilder sb = new StringBuilder(512);
                char[] buf = new char[1024];
                int n;
                while ((n = reader.read(buf)) >= 0) {
                    sb.append(buf, 0, n);
                }
                return isLegacyOverrideJson(location.getNamespace(), location.getPath(), sb.toString(), isModLoaded);
            } catch (IOException ignored) {
                return false;
            }
        }

        @Override
        public IoSupplier<InputStream> getResource(PackType type, Identifier location) {
            if (shouldFilterResource(type, location)) {
                return null;
            }
            return delegate.getResource(type, location);
        }

        @Override
        public void listResources(PackType type, String namespace, String path, ResourceOutput resourceOutput) {
            boolean filterClient = type == PackType.CLIENT_RESOURCES
                    && filterMissingLegendaryMonstersSounds
                    && LEGENDARY_MONSTERS_MOD_ID.equals(namespace)
                    && (path == null || path.isEmpty() || SOUNDS_JSON_PATH.equals(path));
            boolean filterLegacy = type == PackType.SERVER_DATA
                    && filterLegacyDataMaps
                    && LegacyDataMapBridge.mayContainLegacyDataMapPath(namespace, path);
            if (filterClient || filterLegacy || (applyKubeFilters && type == PackType.SERVER_DATA && mayContainFilteredPath(namespace, path, isModLoaded))) {
                delegate.listResources(type, namespace, path, (id, supplier) -> {
                    if (!shouldFilterResource(type, id)) {
                        resourceOutput.accept(id, supplier);
                    }
                });
                return;
            }
            delegate.listResources(type, namespace, path, resourceOutput);
        }

        @Override
        public Set<String> getNamespaces(PackType type) {
            return delegate.getNamespaces(type);
        }

        @Override
        public String packId() {
            return delegate.packId();
        }

        @Override
        public Optional<KnownPack> knownPackInfo() {
            return delegate.knownPackInfo();
        }

        @Override
        public PackLocationInfo location() {
            return delegate.location();
        }

        @Override
        public IoSupplier<InputStream> getRootResource(String... elements) {
            return delegate.getRootResource(elements);
        }

        @Override
        public <T> T getMetadataSection(MetadataSectionType<T> deserializer) throws IOException {
            return delegate.getMetadataSection(deserializer);
        }

        public PackResources delegate() {
            return delegate;
        }

        public int filterFlags() {
            return (filterOalgoWorldgen ? 1 : 0)
                    | (applyKubeFilters ? 2 : 0)
                    | (filterMissingLegendaryMonstersSounds ? 4 : 0)
                    | (filterLegacyDataMaps ? 8 : 0);
        }

        @Override
        public void close() {
            delegate.close();
        }
    }
}
