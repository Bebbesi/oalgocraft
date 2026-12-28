package com.oalgocraft.core.loot;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.core.OalgoCraft;
import net.neoforged.fml.loading.FMLPaths;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Configuration for engine-level Age-gated &amp; balanced chest loot ({@code config/oalgocraft/loot_balance.json}).
 * Ships with safe baked-in defaults so a missing or unreadable file never leaks over-age items.
 */
public final class LootBalanceConfig {
    public record FallbackEntry(String itemId, int minCount, int maxCount) {
        public FallbackEntry {
            if (itemId == null || itemId.isBlank()) throw new IllegalArgumentException("itemId blank");
            minCount = Math.max(1, minCount);
            maxCount = Math.max(minCount, maxCount);
        }
    }

    private static volatile LootBalanceConfig active = defaults();

    private final boolean enabled;
    private final boolean strictAgeGate;
    private final int maxStacks27Slot;
    private final int minStacksIfNonEmpty;
    private final int maxStacksPerModNamespace;
    private final double maxModdedStackRatio;
    private final double stackCountScale;
    private final int maxStackCount;
    private final List<String> bannedExact;
    private final List<String> bannedPrefixes;
    private final List<String> exemptTables;
    private final Map<Integer, List<FallbackEntry>> fallbackPools;

    public LootBalanceConfig(
            boolean enabled,
            boolean strictAgeGate,
            int maxStacks27Slot,
            int minStacksIfNonEmpty,
            int maxStacksPerModNamespace,
            double maxModdedStackRatio,
            double stackCountScale,
            int maxStackCount,
            List<String> bannedPatterns,
            List<String> exemptTables,
            Map<Integer, List<FallbackEntry>> fallbackPools
    ) {
        this.enabled = enabled;
        this.strictAgeGate = strictAgeGate;
        this.maxStacks27Slot = Math.max(1, maxStacks27Slot);
        this.minStacksIfNonEmpty = Math.max(0, minStacksIfNonEmpty);
        this.maxStacksPerModNamespace = Math.max(1, maxStacksPerModNamespace);
        this.maxModdedStackRatio = Math.max(0.0, Math.min(1.0, maxModdedStackRatio));
        this.stackCountScale = Math.max(0.1, Math.min(2.0, stackCountScale));
        this.maxStackCount = Math.max(1, maxStackCount);

        List<String> exact = new ArrayList<>();
        List<String> prefixes = new ArrayList<>();
        if (bannedPatterns != null) {
            for (String p : bannedPatterns) {
                if (p == null || p.isBlank()) continue;
                String s = p.trim();
                if (s.endsWith("*")) {
                    prefixes.add(s.substring(0, s.length() - 1));
                } else {
                    exact.add(s);
                }
            }
        }
        this.bannedExact = List.copyOf(exact);
        this.bannedPrefixes = List.copyOf(prefixes);
        this.exemptTables = exemptTables == null ? List.of() : List.copyOf(exemptTables);

        Map<Integer, List<FallbackEntry>> copyPools = new HashMap<>();
        if (fallbackPools != null) {
            for (Map.Entry<Integer, List<FallbackEntry>> e : fallbackPools.entrySet()) {
                copyPools.put(e.getKey(), List.copyOf(e.getValue()));
            }
        }
        this.fallbackPools = Collections.unmodifiableMap(copyPools);
    }

    public static LootBalanceConfig current() {
        return active;
    }

    public static void setActive(LootBalanceConfig config) {
        if (config != null) active = config;
    }

    public static Path configFile() {
        String override = System.getProperty("oalgocraft.lootBalanceFile");
        if (override != null && !override.isBlank()) return Path.of(override);
        return FMLPaths.CONFIGDIR.get().resolve("oalgocraft").resolve("loot_balance.json");
    }

    public static LootBalanceConfig loadServer() {
        Path p = configFile();
        try {
            if (Files.isRegularFile(p)) {
                LootBalanceConfig parsed = parse(Files.readString(p, StandardCharsets.UTF_8));
                active = parsed;
                OalgoCraft.LOG.info("[oalgocraft] loaded {}: enabled={} strictAge={} max27={} maxPerMod={}",
                        p, parsed.enabled, parsed.strictAgeGate, parsed.maxStacks27Slot, parsed.maxStacksPerModNamespace);
                return parsed;
            }
        } catch (IOException | RuntimeException e) {
            OalgoCraft.LOG.warn("[oalgocraft] failed to load {} (using defaults): {}", p, e.getMessage());
        }
        active = defaults();
        return active;
    }

    public static LootBalanceConfig parse(String json) {
        JsonObject root = JsonParser.parseString(json).getAsJsonObject();
        LootBalanceConfig def = defaults();

        boolean enabled = root.has("enabled") ? root.get("enabled").getAsBoolean() : def.enabled;
        boolean strictAgeGate = root.has("strict_age_gate") ? root.get("strict_age_gate").getAsBoolean() : def.strictAgeGate;
        int max27 = root.has("max_stacks_27_slot") ? root.get("max_stacks_27_slot").getAsInt() : def.maxStacks27Slot;
        int minNonEmpty = root.has("min_stacks_if_nonempty") ? root.get("min_stacks_if_nonempty").getAsInt() : def.minStacksIfNonEmpty;
        int maxPerMod = root.has("max_stacks_per_mod_namespace") ? root.get("max_stacks_per_mod_namespace").getAsInt() : def.maxStacksPerModNamespace;
        double maxModRatio = root.has("max_modded_stack_ratio") ? root.get("max_modded_stack_ratio").getAsDouble() : def.maxModdedStackRatio;
        double countScale = root.has("stack_count_scale") ? root.get("stack_count_scale").getAsDouble() : def.stackCountScale;
        int maxCount = root.has("max_stack_count") ? root.get("max_stack_count").getAsInt() : def.maxStackCount;

        List<String> banned = new ArrayList<>();
        if (root.has("banned_items") && root.get("banned_items").isJsonArray()) {
            for (JsonElement el : root.getAsJsonArray("banned_items")) {
                if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
                    banned.add(el.getAsString());
                }
            }
        } else {
            banned.addAll(DEFAULT_BANNED);
        }

        List<String> exempt = new ArrayList<>();
        if (root.has("exempt_tables") && root.get("exempt_tables").isJsonArray()) {
            for (JsonElement el : root.getAsJsonArray("exempt_tables")) {
                if (el != null && el.isJsonPrimitive() && el.getAsJsonPrimitive().isString()) {
                    exempt.add(el.getAsString());
                }
            }
        } else {
            exempt.addAll(def.exemptTables);
        }

        Map<Integer, List<FallbackEntry>> pools = new HashMap<>(def.fallbackPools);
        if (root.has("fallback_pools") && root.get("fallback_pools").isJsonObject()) {
            JsonObject fp = root.getAsJsonObject("fallback_pools");
            for (Map.Entry<String, JsonElement> entry : fp.entrySet()) {
                String key = entry.getKey();
                if (!key.startsWith("age_") || !entry.getValue().isJsonArray()) continue;
                int ageNum;
                try {
                    ageNum = Integer.parseInt(key.substring(4));
                } catch (NumberFormatException ignored) {
                    continue;
                }
                List<FallbackEntry> list = new ArrayList<>();
                JsonArray arr = entry.getValue().getAsJsonArray();
                for (JsonElement itemEl : arr) {
                    if (itemEl == null || !itemEl.isJsonObject()) continue;
                    JsonObject obj = itemEl.getAsJsonObject();
                    JsonElement idEl = obj.get("item");
                    if (idEl == null || !idEl.isJsonPrimitive() || !idEl.getAsJsonPrimitive().isString()) continue;
                    String id = idEl.getAsString();
                    if (id.isBlank()) continue;
                    int mn = readIntOrDefault(obj.get("min"), 1);
                    int mx = readIntOrDefault(obj.get("max"), mn);
                    list.add(new FallbackEntry(id, mn, mx));
                }
                if (!list.isEmpty()) {
                    pools.put(ageNum, list);
                }
            }
        }

        return new LootBalanceConfig(
                enabled, strictAgeGate, max27, minNonEmpty, maxPerMod,
                maxModRatio, countScale, maxCount, banned, exempt, pools
        );
    }

    private static int readIntOrDefault(JsonElement el, int fallback) {
        if (el == null || !el.isJsonPrimitive() || !el.getAsJsonPrimitive().isNumber()) {
            return fallback;
        }
        try {
            return el.getAsInt();
        } catch (RuntimeException ignored) {
            return fallback;
        }
    }

    public boolean enabled() {
        return enabled;
    }

    public boolean strictAgeGate() {
        return strictAgeGate;
    }

    public int maxStacks27Slot() {
        return maxStacks27Slot;
    }

    public int minStacksIfNonEmpty() {
        return minStacksIfNonEmpty;
    }

    public int maxStacksPerModNamespace() {
        return maxStacksPerModNamespace;
    }

    public double maxModdedStackRatio() {
        return maxModdedStackRatio;
    }

    public double stackCountScale() {
        return stackCountScale;
    }

    public int maxStackCount() {
        return maxStackCount;
    }

    public boolean isBanned(String itemId) {
        if (itemId == null || itemId.isEmpty()) return false;
        for (int i = 0, n = bannedExact.size(); i < n; i++) {
            if (itemId.equals(bannedExact.get(i))) return true;
        }
        for (int i = 0, n = bannedPrefixes.size(); i < n; i++) {
            if (itemId.startsWith(bannedPrefixes.get(i))) return true;
        }
        return false;
    }

    public boolean isExemptTable(String tableId) {
        if (tableId == null || tableId.isEmpty()) return false;
        for (int i = 0, n = exemptTables.size(); i < n; i++) {
            String ex = exemptTables.get(i);
            if (tableId.equals(ex) || tableId.startsWith(ex)) return true;
        }
        return false;
    }

    /**
     * Scales the target stack count range proportionally for container size:
     * 27-slot -> {@code [4, maxStacks27Slot]} (default 4..7),
     * 9-slot -> {@code [2, 3]}, 54-slot -> {@code [6, 11]}.
     */
    public int[] targetRangeForContainer(int containerSize) {
        int slots = Math.max(1, containerSize);
        int maxTarget;
        int minTarget;
        if (slots <= 9) {
            maxTarget = Math.max(1, (int) Math.round(maxStacks27Slot * (slots / 27.0) + 0.5));
            maxTarget = Math.min(maxTarget, slots);
            minTarget = Math.min(maxTarget, Math.max(1, minStacksIfNonEmpty));
        } else if (slots >= 54) {
            maxTarget = Math.max(maxStacks27Slot, (int) Math.round(maxStacks27Slot * 1.55));
            maxTarget = Math.min(maxTarget, slots);
            minTarget = Math.min(maxTarget, Math.max(minStacksIfNonEmpty, 6));
        } else {
            double ratio = slots / 27.0;
            maxTarget = Math.max(1, Math.min(slots, (int) Math.round(maxStacks27Slot * ratio)));
            minTarget = Math.min(maxTarget, Math.max(minStacksIfNonEmpty, (int) Math.round(4.0 * ratio)));
        }
        return new int[]{minTarget, maxTarget};
    }

    public List<FallbackEntry> fallbackPoolForAge(int age) {
        int clamped = Math.max(1, Math.min(16, age));
        for (int a = clamped; a >= 1; a--) {
            List<FallbackEntry> pool = fallbackPools.get(a);
            if (pool != null && !pool.isEmpty()) return pool;
        }
        return List.of();
    }

    private static final List<String> DEFAULT_BANNED = List.of(
            "oalgocraft:relic_*",
            "oalgocraft:attunement_*",
            "oalgocraft:singularity_catalyst",
            "minecraft:command_block",
            "minecraft:chain_command_block",
            "minecraft:repeating_command_block",
            "minecraft:structure_block",
            "minecraft:jigsaw",
            "minecraft:barrier",
            "minecraft:light",
            "minecraft:debug_stick",
            "minecraft:bedrock",
            "patchouli:guide_book",
            "modonomicon:modonomicon",
            "ftbquests:book"
    );

    public static LootBalanceConfig defaults() {
        Map<Integer, List<FallbackEntry>> pools = new HashMap<>();
        pools.put(1, List.of(
                new FallbackEntry("minecraft:torch", 2, 6),
                new FallbackEntry("minecraft:bread", 2, 4),
                new FallbackEntry("minecraft:coal", 2, 5),
                new FallbackEntry("minecraft:leather", 1, 3),
                new FallbackEntry("minecraft:string", 2, 5),
                new FallbackEntry("minecraft:bone", 2, 4),
                new FallbackEntry("minecraft:apple", 1, 3),
                new FallbackEntry("minecraft:flint", 2, 5)
        ));
        pools.put(2, List.of(
                new FallbackEntry("minecraft:cooked_beef", 2, 4),
                new FallbackEntry("minecraft:coal", 3, 6),
                new FallbackEntry("minecraft:gold_nugget", 3, 8),
                new FallbackEntry("minecraft:arrow", 4, 10),
                new FallbackEntry("minecraft:leather", 2, 4),
                new FallbackEntry("minecraft:lapis_lazuli", 2, 5),
                new FallbackEntry("minecraft:book", 1, 2)
        ));
        pools.put(3, List.of(
                new FallbackEntry("minecraft:copper_ingot", 2, 6),
                new FallbackEntry("minecraft:raw_copper", 2, 6),
                new FallbackEntry("minecraft:gold_ingot", 1, 3),
                new FallbackEntry("minecraft:redstone", 2, 6),
                new FallbackEntry("minecraft:cooked_porkchop", 2, 4),
                new FallbackEntry("minecraft:gunpowder", 2, 5)
        ));
        pools.put(4, List.of(
                new FallbackEntry("minecraft:ender_pearl", 1, 2),
                new FallbackEntry("minecraft:golden_apple", 1, 2),
                new FallbackEntry("minecraft:emerald", 1, 3),
                new FallbackEntry("minecraft:experience_bottle", 2, 4),
                new FallbackEntry("minecraft:copper_ingot", 3, 6),
                new FallbackEntry("minecraft:slime_ball", 2, 4)
        ));
        pools.put(5, List.of(
                new FallbackEntry("minecraft:iron_ingot", 2, 5),
                new FallbackEntry("minecraft:diamond", 1, 2),
                new FallbackEntry("minecraft:glowstone_dust", 2, 6),
                new FallbackEntry("minecraft:obsidian", 1, 3),
                new FallbackEntry("minecraft:emerald", 2, 4),
                new FallbackEntry("minecraft:golden_apple", 1, 2)
        ));
        pools.put(6, List.of(
                new FallbackEntry("minecraft:blaze_powder", 1, 3),
                new FallbackEntry("minecraft:quartz", 3, 8),
                new FallbackEntry("minecraft:netherite_scrap", 1, 1),
                new FallbackEntry("minecraft:iron_ingot", 3, 6),
                new FallbackEntry("minecraft:ender_pearl", 1, 3),
                new FallbackEntry("minecraft:magma_cream", 1, 3)
        ));
        pools.put(7, List.of(
                new FallbackEntry("minecraft:amethyst_shard", 2, 6),
                new FallbackEntry("ars_nouveau:source_gem", 1, 3),
                new FallbackEntry("minecraft:lapis_lazuli", 4, 8),
                new FallbackEntry("minecraft:diamond", 1, 3),
                new FallbackEntry("minecraft:experience_bottle", 3, 6)
        ));
        pools.put(8, List.of(
                new FallbackEntry("create:andesite_alloy", 3, 8),
                new FallbackEntry("create:zinc_ingot", 2, 5),
                new FallbackEntry("create:brass_ingot", 2, 4),
                new FallbackEntry("minecraft:iron_ingot", 3, 6),
                new FallbackEntry("minecraft:copper_ingot", 4, 8)
        ));
        pools.put(9, List.of(
                new FallbackEntry("create:brass_ingot", 2, 6),
                new FallbackEntry("minecraft:prismarine_shard", 3, 8),
                new FallbackEntry("minecraft:prismarine_crystals", 2, 6),
                new FallbackEntry("minecraft:phantom_membrane", 1, 3),
                new FallbackEntry("minecraft:diamond", 1, 3)
        ));
        pools.put(10, List.of(
                new FallbackEntry("mekanism:ingot_osmium", 2, 6),
                new FallbackEntry("mekanism:alloy_infused", 1, 3),
                new FallbackEntry("minecraft:ender_eye", 1, 2),
                new FallbackEntry("minecraft:redstone", 4, 10),
                new FallbackEntry("minecraft:diamond", 2, 4)
        ));
        pools.put(11, List.of(
                new FallbackEntry("ae2:certus_quartz_crystal", 2, 6),
                new FallbackEntry("ae2:fluix_crystal", 2, 4),
                new FallbackEntry("mekanism:alloy_reinforced", 1, 2),
                new FallbackEntry("mekanism:ingot_osmium", 3, 6),
                new FallbackEntry("minecraft:quartz", 4, 10)
        ));
        pools.put(12, List.of(
                new FallbackEntry("mekanism:alloy_atomic", 1, 2),
                new FallbackEntry("ae2:fluix_crystal", 2, 6),
                new FallbackEntry("minecraft:netherite_ingot", 1, 1),
                new FallbackEntry("minecraft:diamond", 2, 5),
                new FallbackEntry("minecraft:experience_bottle", 4, 8)
        ));
        pools.put(13, List.of(
                new FallbackEntry("minecraft:nether_star", 1, 1),
                new FallbackEntry("minecraft:totem_of_undying", 1, 1),
                new FallbackEntry("minecraft:enchanted_golden_apple", 1, 1),
                new FallbackEntry("mekanism:alloy_atomic", 1, 3),
                new FallbackEntry("minecraft:netherite_ingot", 1, 2)
        ));
        pools.put(14, List.of(
                new FallbackEntry("minecraft:nether_star", 1, 1),
                new FallbackEntry("minecraft:netherite_ingot", 1, 2),
                new FallbackEntry("mekanism:alloy_atomic", 2, 4),
                new FallbackEntry("ae2:fluix_crystal", 3, 6),
                new FallbackEntry("minecraft:enchanted_golden_apple", 1, 2)
        ));
        pools.put(15, List.of(
                new FallbackEntry("minecraft:nether_star", 1, 2),
                new FallbackEntry("minecraft:netherite_ingot", 1, 2),
                new FallbackEntry("mekanism:alloy_atomic", 2, 4),
                new FallbackEntry("minecraft:dragon_breath", 2, 4),
                new FallbackEntry("minecraft:enchanted_golden_apple", 1, 2)
        ));
        pools.put(16, List.of(
                new FallbackEntry("minecraft:nether_star", 1, 2),
                new FallbackEntry("minecraft:netherite_ingot", 2, 3),
                new FallbackEntry("mekanism:alloy_atomic", 2, 6),
                new FallbackEntry("minecraft:enchanted_golden_apple", 1, 2),
                new FallbackEntry("minecraft:shulker_shell", 1, 2)
        ));
        return new LootBalanceConfig(
                true, true, 7, 2, 2, 0.55, 0.65, 16,
                DEFAULT_BANNED, List.of("oalgocraft:"), pools
        );
    }
}
