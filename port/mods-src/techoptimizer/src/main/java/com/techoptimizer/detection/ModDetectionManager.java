package com.techoptimizer.detection;

import com.techoptimizer.api.TechMachineCategory;
import com.techoptimizer.api.TechModAdapter;
import com.techoptimizer.config.ConfigManager;
import com.techoptimizer.mixin.client.BlockEntityRenderDispatcherAccessor;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import net.minecraft.client.Minecraft;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import org.jspecify.annotations.Nullable;

/**
 * Detects and classifies tech-mod {@link BlockEntity} types using registered {@link TechModAdapter}s
 * and a dynamic fallback detector (registry ID, mod namespace heuristics, class/interface hierarchy,
 * custom BER presence, and config whitelist/blacklist/exclusions).
 * <p>
 * Results are cached per {@link BlockEntityType} so per-frame lookups perform zero reflection.
 */
public final class ModDetectionManager {
    private static final Set<String> TECH_MOD_KEYWORDS = Set.of(
        "tech", "mek", "thermal", "create", "ae2", "refined", "industrial", "greg", "powah",
        "enderio", "pneumatic", "flux", "rftools", "immersive", "applied", "nuclear", "reactor",
        "pipez", "laserio", "xnet", "modular"
    );

    private static final Set<String> TECH_CLASS_KEYWORDS = Set.of(
        "machine", "generator", "dynamo", "reactor", "turbine", "conduit", "pipe", "cable",
        "duct", "wire", "energy", "kinetic", "rotational", "belt", "crusher", "smelter",
        "furnace", "pump", "quarry", "miner", "assembler", "crafter", "multiblock", "controller",
        "capacitor", "battery", "inverter", "transporter", "extractor", "importer", "exporter",
        "fluidhandler", "itemhandler", "energystorage"
    );

    private static final DetectionResult NULL_RESULT = new DetectionResult(
        "unknown:null", "unknown", false, TechMachineCategory.OTHER, false, false, false, false, "none", "null_block_entity"
    );

    private static final TechModAdapter NO_ADAPTER = new TechModAdapter() {
        @Override
        public String getModId() {
            return "";
        }

        @Override
        public boolean isAvailable() {
            return false;
        }

        @Override
        public TechMachineCategory classify(BlockEntity blockEntity) {
            return TechMachineCategory.OTHER;
        }
    };

    private final DetectionPolicy policy;
    private final List<TechModAdapter> adapters = new CopyOnWriteArrayList<>();
    private final ConcurrentHashMap<BlockEntityType<?>, DetectionResult> typeCache = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, TechModAdapter> adapterCache = new ConcurrentHashMap<>();

    public ModDetectionManager(ConfigManager configManager) {
        this(DetectionPolicy.fromConfig(configManager));
    }

    public ModDetectionManager(DetectionPolicy policy) {
        this.policy = policy;
        for (TechModAdapter adapter : BuiltInTechModAdapters.createAll()) {
            registerAdapter(adapter);
        }
    }

    public void registerAdapter(TechModAdapter adapter) {
        if (adapter != null) {
            adapters.add(adapter);
            adapterCache.clear();
            typeCache.clear();
        }
    }

    public List<TechModAdapter> getRegisteredAdapters() {
        return Collections.unmodifiableList(adapters);
    }

    public @Nullable TechModAdapter findAdapterOrNull(@Nullable String modId) {
        if (modId == null || modId.isEmpty()) {
            return null;
        }
        TechModAdapter cached = adapterCache.get(modId);
        if (cached != null) {
            return cached == NO_ADAPTER ? null : cached;
        }
        String normalized = toLowerIfNeeded(modId);
        if (normalized != modId) {
            cached = adapterCache.get(normalized);
            if (cached != null) {
                adapterCache.putIfAbsent(modId, cached);
                return cached == NO_ADAPTER ? null : cached;
            }
        }
        TechModAdapter resolved = NO_ADAPTER;
        for (TechModAdapter adapter : adapters) {
            if (adapter instanceof AbstractTechModAdapter abstractAdapter) {
                if (abstractAdapter.matchesModId(normalized)) {
                    resolved = adapter;
                    break;
                }
            } else if (adapter.getModId().equalsIgnoreCase(normalized)) {
                resolved = adapter;
                break;
            }
        }
        TechModAdapter existing = adapterCache.putIfAbsent(normalized, resolved);
        TechModAdapter effective = existing != null ? existing : resolved;
        if (normalized != modId) {
            adapterCache.putIfAbsent(modId, effective);
        }
        return effective == NO_ADAPTER ? null : effective;
    }

    public Optional<TechModAdapter> findAdapter(String modId) {
        return Optional.ofNullable(findAdapterOrNull(modId));
    }

    private static String toLowerIfNeeded(String value) {
        for (int i = 0, n = value.length(); i < n; i++) {
            char c = value.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c > 127) {
                return value.toLowerCase(Locale.ROOT);
            }
        }
        return value;
    }

    public DetectionResult detect(BlockEntity blockEntity) {
        if (blockEntity == null) {
            return NULL_RESULT;
        }
        BlockEntityType<?> type = blockEntity.getType();
        if (type == null) {
            String classId = "unknown:" + blockEntity.getClass().getSimpleName().toLowerCase(Locale.ROOT);
            return detectByMetadata(classId, "unknown", blockEntity.getClass(), false, blockEntity);
        }
        DetectionResult cached = typeCache.get(type);
        if (cached != null) {
            return cached;
        }
        DetectionResult computed = computeForType(type, blockEntity);
        DetectionResult existing = typeCache.putIfAbsent(type, computed);
        return existing != null ? existing : computed;
    }

    public DetectionResult detect(BlockEntityType<?> type, Class<?> blockEntityClass) {
        if (type == null) {
            String classId = blockEntityClass != null
                ? "unknown:" + blockEntityClass.getSimpleName().toLowerCase(Locale.ROOT)
                : "unknown:null";
            return detectByMetadata(classId, "unknown", blockEntityClass, false, null);
        }
        DetectionResult cached = typeCache.get(type);
        if (cached != null) {
            return cached;
        }
        DetectionResult computed = computeForTypeWithClass(type, blockEntityClass);
        DetectionResult existing = typeCache.putIfAbsent(type, computed);
        return existing != null ? existing : computed;
    }

    public DetectionResult detectByMetadata(
        String blockEntityId,
        String modId,
        Class<?> blockEntityClass,
        boolean hasCustomRenderer
    ) {
        return detectByMetadata(blockEntityId, modId, blockEntityClass, hasCustomRenderer, null);
    }

    private DetectionResult detectByMetadata(
        String blockEntityId,
        String modId,
        Class<?> blockEntityClass,
        boolean hasCustomRenderer,
        BlockEntity sampleEntity
    ) {
        String normalizedId = blockEntityId == null ? "unknown:unknown" : blockEntityId.toLowerCase(Locale.ROOT);
        String normalizedModId = modId == null ? extractModId(normalizedId) : modId.toLowerCase(Locale.ROOT);

        if (policy.isModExcluded(normalizedModId)) {
            return DetectionResult.excluded(normalizedId, normalizedModId);
        }

        boolean whitelisted = policy.isWhitelisted(normalizedId);
        boolean blacklisted = policy.isBlacklisted(normalizedId);

        TechModAdapter adapter = findAdapterOrNull(normalizedModId);
        if (adapter != null) {
            TechMachineCategory category;
            if (sampleEntity != null) {
                category = adapter.classify(sampleEntity);
            } else {
                TechMachineCategory byId = adapter.classifyById(normalizedId, blockEntityClass);
                category = byId != null ? byId : classifyFromStrings(normalizedId, blockEntityClass);
            }
            return new DetectionResult(
                normalizedId,
                normalizedModId,
                true,
                category,
                hasCustomRenderer,
                whitelisted,
                blacklisted,
                false,
                adapter.getModId(),
                "adapter:" + adapter.getModId(),
                adapter
            );
        }

        boolean modHeuristic = isTechModNamespace(normalizedModId);
        boolean hierarchyMatch = hasTechHierarchy(blockEntityClass);
        boolean idKeywordMatch = hasTechKeywords(normalizedId);
        boolean isTech = whitelisted || blacklisted || modHeuristic || hierarchyMatch || (hasCustomRenderer && idKeywordMatch);
        TechMachineCategory category = isTech
            ? classifyFromStrings(normalizedId, blockEntityClass)
            : TechMachineCategory.OTHER;

        String reason = whitelisted ? "whitelisted"
            : blacklisted ? "blacklisted"
            : modHeuristic ? "mod_namespace_heuristic"
            : hierarchyMatch ? "class_hierarchy"
            : (hasCustomRenderer && idKeywordMatch) ? "custom_ber_keyword"
            : "non_tech";

        return new DetectionResult(
            normalizedId,
            normalizedModId,
            isTech,
            category,
            hasCustomRenderer,
            whitelisted,
            blacklisted,
            false,
            "fallback",
            reason
        );
    }

    public void clearCache() {
        typeCache.clear();
        adapterCache.clear();
    }

    public int getCachedTypeCount() {
        return typeCache.size();
    }

    public Collection<DetectionResult> getCachedResults() {
        return Collections.unmodifiableCollection(typeCache.values());
    }

    private DetectionResult computeForType(BlockEntityType<?> type, BlockEntity sampleEntity) {
        String registryId = resolveRegistryId(type, sampleEntity.getClass());
        String modId = extractModId(registryId);
        boolean customBer = policy.hasCustomRenderer(type);
        return detectByMetadata(registryId, modId, sampleEntity.getClass(), customBer, sampleEntity);
    }

    private DetectionResult computeForTypeWithClass(BlockEntityType<?> type, Class<?> blockEntityClass) {
        String registryId = resolveRegistryId(type, blockEntityClass);
        String modId = extractModId(registryId);
        boolean customBer = policy.hasCustomRenderer(type);
        return detectByMetadata(registryId, modId, blockEntityClass, customBer, null);
    }

    private static String resolveRegistryId(BlockEntityType<?> type, Class<?> fallbackClass) {
        try {
            var key = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(type);
            if (key != null) {
                return key.toString().toLowerCase(Locale.ROOT);
            }
        } catch (Throwable ignored) {
            // Registry may not be bootstrapped in unit tests.
        }
        if (fallbackClass != null) {
            return "unknown:" + fallbackClass.getSimpleName().toLowerCase(Locale.ROOT);
        }
        return "unknown:block_entity";
    }

    private static String extractModId(String registryId) {
        int colon = registryId.indexOf(':');
        return colon > 0 ? registryId.substring(0, colon) : "minecraft";
    }

    private static boolean isTechModNamespace(String modId) {
        if ("minecraft".equals(modId)) {
            return false;
        }
        for (String keyword : TECH_MOD_KEYWORDS) {
            if (modId.contains(keyword)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasTechHierarchy(Class<?> clazz) {
        Class<?> current = clazz;
        while (current != null && current != Object.class) {
            if (hasTechKeywords(current.getSimpleName().toLowerCase(Locale.ROOT))) {
                return true;
            }
            for (Class<?> iface : current.getInterfaces()) {
                if (hasTechKeywords(iface.getSimpleName().toLowerCase(Locale.ROOT))) {
                    return true;
                }
            }
            current = current.getSuperclass();
        }
        return false;
    }

    private static boolean hasTechKeywords(String lowerText) {
        for (String keyword : TECH_CLASS_KEYWORDS) {
            if (lowerText.contains(keyword)) {
                return true;
            }
        }
        return false;
    }

    private static TechMachineCategory classifyFromStrings(String registryId, Class<?> blockEntityClass) {
        String combined = blockEntityClass != null
            ? (registryId + " " + blockEntityClass.getSimpleName()).toLowerCase(Locale.ROOT)
            : registryId.toLowerCase(Locale.ROOT);

        if (containsAny(combined, "pipe", "fluid_duct", "fluidduct", "pump", "drain", "spout")) {
            return TechMachineCategory.FLUID_PIPE;
        }
        if (containsAny(combined, "conduit", "item_duct", "itemduct", "belt", "chute", "funnel", "transporter")) {
            return TechMachineCategory.ITEM_CONDUIT;
        }
        if (containsAny(combined, "cable", "wire", "coil", "connector", "relay", "flux", "shaft", "cogwheel", "gearbox")) {
            return TechMachineCategory.ENERGY_CABLE;
        }
        if (containsAny(combined, "multiblock", "controller", "reactor", "turbine", "boiler")) {
            return TechMachineCategory.MULTIBLOCK;
        }
        if (containsAny(combined, "generator", "dynamo", "solar", "wind", "thermo", "engine")) {
            return TechMachineCategory.GENERATOR;
        }
        if (containsAny(combined, "tank", "chest", "barrel", "cell", "battery", "capacitor", "drive", "storage")) {
            return TechMachineCategory.STORAGE;
        }
        if (containsAny(combined, "crusher", "smelter", "furnace", "press", "mixer", "assembler", "crafter", "compressor", "quarry", "miner", "machine")) {
            return TechMachineCategory.PROCESSING_MACHINE;
        }
        return TechMachineCategory.OTHER;
    }

    private static boolean containsAny(String haystack, String... needles) {
        for (String needle : needles) {
            if (haystack.contains(needle)) {
                return true;
            }
        }
        return false;
    }

    static boolean checkClientCustomRenderer(BlockEntityType<?> type) {
        if (type == null) {
            return false;
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                return false;
            }
            var dispatcher = mc.getBlockEntityRenderDispatcher();
            if (dispatcher == null) {
                return false;
            }
            if (dispatcher instanceof BlockEntityRenderDispatcherAccessor accessor) {
                var renderersMap = accessor.techoptimizer$getRenderers();
                return renderersMap != null && renderersMap.containsKey(type);
            }
            return false;
        } catch (Throwable ignored) {
            return false;
        }
    }
}
