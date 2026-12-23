package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.Holder;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.biome.Climate;

/**
 * Canonical value interning for high-duplication immutable value types on MC 26.4:
 *
 * <ul>
 *   <li>{@link Identifier} namespaces (permanently bounded at 4,096 entries; ~250 active mods) and
 *       paths/instances (active during boot & resource reload, cleared afterwards so zero steady
 *       state map memory is retained).
 *   <li>{@link Climate.Parameter} records (collapses ~900K duplicate biome climate bounds from
 *       modded biome slices down to a few thousand canonical records).
 *   <li>{@link AttributeSupplier} maps (deduplicates identical entity default attribute tables
 *       across 859+ entity types).
 * </ul>
 */
public final class ValueInterner {
    private static final int MAX_NAMESPACES = 4_096;
    private static final int MAX_BOOT_PATHS = 262_144;
    private static final int MAX_BOOT_IDENTIFIERS = 262_144;
    private static final int MAX_CLIMATE_PARAMETERS = 32_768;
    private static final int MAX_ATTRIBUTE_SUPPLIERS = 4_096;

    private static final ConcurrentHashMap<String, String> NAMESPACES = new ConcurrentHashMap<>(512);
    private static final ConcurrentHashMap<String, String> BOOT_PATHS = new ConcurrentHashMap<>(32_768);
    private static final ConcurrentHashMap<Identifier, Identifier> BOOT_IDENTIFIERS =
            new ConcurrentHashMap<>(32_768);
    private static final ConcurrentHashMap<Climate.Parameter, Climate.Parameter> CLIMATE_PARAMS =
            new ConcurrentHashMap<>(4_096);
    private static final ConcurrentHashMap<AttributeSupplierKey, AttributeSupplier> ATTRIBUTE_SUPPLIERS =
            new ConcurrentHashMap<>(256);

    private static volatile boolean bootInternActive = true;

    private static final AtomicLong NS_DEDUPED = new AtomicLong();
    private static final AtomicLong PATH_DEDUPED = new AtomicLong();
    private static final AtomicLong ID_DEDUPED = new AtomicLong();
    private static final AtomicLong CLIMATE_SEEN = new AtomicLong();
    private static final AtomicLong CLIMATE_DEDUPED = new AtomicLong();
    private static final AtomicLong ATTR_SEEN = new AtomicLong();
    private static final AtomicLong ATTR_DEDUPED = new AtomicLong();

    private ValueInterner() {}

    public static String internNamespace(String namespace) {
        if (!OalgoPerfFlags.VALUE_INTERNING || namespace == null) {
            return namespace;
        }
        String existing = NAMESPACES.get(namespace);
        if (existing != null) {
            if (existing != namespace) {
                NS_DEDUPED.incrementAndGet();
            }
            return existing;
        }
        if (NAMESPACES.size() >= MAX_NAMESPACES) {
            return namespace;
        }
        String raced = NAMESPACES.putIfAbsent(namespace, namespace);
        if (raced != null) {
            NS_DEDUPED.incrementAndGet();
            return raced;
        }
        return namespace;
    }

    public static String internPath(String path) {
        if (!OalgoPerfFlags.VALUE_INTERNING || !bootInternActive || path == null) {
            return path;
        }
        String existing = BOOT_PATHS.get(path);
        if (existing != null) {
            if (existing != path) {
                PATH_DEDUPED.incrementAndGet();
            }
            return existing;
        }
        if (BOOT_PATHS.size() >= MAX_BOOT_PATHS) {
            return path;
        }
        String raced = BOOT_PATHS.putIfAbsent(path, path);
        if (raced != null) {
            PATH_DEDUPED.incrementAndGet();
            return raced;
        }
        return path;
    }

    public static Identifier internIdentifier(Identifier id) {
        if (!OalgoPerfFlags.VALUE_INTERNING || !bootInternActive || id == null) {
            return id;
        }
        Identifier existing = BOOT_IDENTIFIERS.get(id);
        if (existing != null) {
            if (existing != id) {
                ID_DEDUPED.incrementAndGet();
            }
            return existing;
        }
        if (BOOT_IDENTIFIERS.size() >= MAX_BOOT_IDENTIFIERS) {
            return id;
        }
        Identifier raced = BOOT_IDENTIFIERS.putIfAbsent(id, id);
        if (raced != null) {
            ID_DEDUPED.incrementAndGet();
            return raced;
        }
        return id;
    }

    public static Climate.Parameter internClimateParameter(Climate.Parameter param) {
        if (!OalgoPerfFlags.VALUE_INTERNING || param == null) {
            return param;
        }
        CLIMATE_SEEN.incrementAndGet();
        Climate.Parameter existing = CLIMATE_PARAMS.get(param);
        if (existing != null) {
            CLIMATE_DEDUPED.incrementAndGet();
            return existing;
        }
        if (CLIMATE_PARAMS.size() >= MAX_CLIMATE_PARAMETERS) {
            return param;
        }
        Climate.Parameter raced = CLIMATE_PARAMS.putIfAbsent(param, param);
        if (raced != null) {
            CLIMATE_DEDUPED.incrementAndGet();
            return raced;
        }
        return param;
    }

    public static AttributeSupplier internAttributeSupplier(
            AttributeSupplier supplier, Map<Holder<Attribute>, AttributeInstance> instances) {
        if (!OalgoPerfFlags.VALUE_INTERNING || supplier == null || instances == null) {
            return supplier;
        }
        ATTR_SEEN.incrementAndGet();
        AttributeSupplierKey key = AttributeSupplierKey.of(instances);
        if (key == null) {
            // Skip deduplication if any AttributeInstance carries unexpected modifiers.
            return supplier;
        }
        AttributeSupplier existing = ATTRIBUTE_SUPPLIERS.get(key);
        if (existing != null) {
            ATTR_DEDUPED.incrementAndGet();
            return existing;
        }
        if (ATTRIBUTE_SUPPLIERS.size() >= MAX_ATTRIBUTE_SUPPLIERS) {
            return supplier;
        }
        AttributeSupplier raced = ATTRIBUTE_SUPPLIERS.putIfAbsent(key, supplier);
        if (raced != null) {
            ATTR_DEDUPED.incrementAndGet();
            return raced;
        }
        return supplier;
    }

    /** Re-enables temporary path/identifier interning at the start of a resource reload. */
    public static void beginResourceReloadWindow() {
        bootInternActive = true;
    }

    /** Clears temporary boot/reload path and identifier pools so steady-state overhead is zero. */
    public static void clearBootTables() {
        bootInternActive = false;
        int paths = BOOT_PATHS.size();
        int ids = BOOT_IDENTIFIERS.size();
        BOOT_PATHS.clear();
        BOOT_IDENTIFIERS.clear();
        if (paths > 0 || ids > 0) {
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] ValueInterner cleared boot tables (paths={}, ids={}; "
                            + "deduped ns={}, path={}, id={}, climate={}/{}, attrSuppliers={}/{})",
                    paths,
                    ids,
                    NS_DEDUPED.get(),
                    PATH_DEDUPED.get(),
                    ID_DEDUPED.get(),
                    CLIMATE_DEDUPED.get(),
                    CLIMATE_SEEN.get(),
                    ATTR_DEDUPED.get(),
                    ATTR_SEEN.get());
        }
    }

    public static int bootTableEntries() {
        return BOOT_PATHS.size() + BOOT_IDENTIFIERS.size();
    }

    public static int climateTableEntries() {
        return CLIMATE_PARAMS.size();
    }

    public static int attributeSupplierTableEntries() {
        return ATTRIBUTE_SUPPLIERS.size();
    }

    private static final class AttributeSupplierKey {
        private final Map<Holder<Attribute>, Double> baseValues;
        private final int hash;

        private AttributeSupplierKey(Map<Holder<Attribute>, Double> baseValues) {
            this.baseValues = baseValues;
            this.hash = baseValues.hashCode();
        }

        static AttributeSupplierKey of(Map<Holder<Attribute>, AttributeInstance> instances) {
            java.util.HashMap<Holder<Attribute>, Double> map = new java.util.HashMap<>(instances.size() * 2);
            for (Map.Entry<Holder<Attribute>, AttributeInstance> entry : instances.entrySet()) {
                AttributeInstance inst = entry.getValue();
                if (inst == null) {
                    return null;
                }
                // If an entity default AttributeInstance carries pre-attached modifiers, preserve it uniquely.
                java.util.Collection<AttributeModifier> mods = inst.getModifiers();
                if (mods != null && !mods.isEmpty()) {
                    return null;
                }
                map.put(entry.getKey(), inst.getBaseValue());
            }
            return new AttributeSupplierKey(map);
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof AttributeSupplierKey other)) return false;
            return hash == other.hash && Objects.equals(baseValues, other.baseValues);
        }
    }
}
