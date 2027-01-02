package com.latexcraft.v3.ore.vanilla;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Pure-data catalog of all 26 Latex Dimension underground ore blocks:
 * <ul>
 *   <li>16 Vanilla-mineral dimension ores (8 minerals x 2 dimension rock strata: Vulcanized-Rock &amp;
 *       Abyssal-Rubberstone): coal, iron, copper, gold, redstone, lapis, diamond, emerald.</li>
 *   <li>10 Age &lt;= 9 Tech dimension ores replacing PR #1364's grey-deepslate modded ores
 *       (5 minerals x 2 rock strata): zinc, aluminum, nickel, silver, platinum.</li>
 * </ul>
 *
 * <p>Strictly common/server-safe: zero Minecraft client imports.
 */
public final class VanillaDimOreSpec {

    public enum RockStratum {
        VULCANIZED("vulcanized", "Vulcanized", "vulcanizzato", 3.2F, 4.0F),
        ABYSSAL("abyssal", "Abyssal", "abissale", 4.5F, 5.0F);

        private final String prefix;
        private final String englishAdjective;
        private final String italianAdjective;
        private final float baseHardness;
        private final float baseResistance;

        RockStratum(
                String prefix,
                String englishAdjective,
                String italianAdjective,
                float baseHardness,
                float baseResistance
        ) {
            this.prefix = prefix;
            this.englishAdjective = englishAdjective;
            this.italianAdjective = italianAdjective;
            this.baseHardness = baseHardness;
            this.baseResistance = baseResistance;
        }

        public String prefix() {
            return prefix;
        }

        public String englishAdjective() {
            return englishAdjective;
        }

        public String italianAdjective() {
            return italianAdjective;
        }

        public float baseHardness() {
            return baseHardness;
        }

        public float baseResistance() {
            return baseResistance;
        }
    }

    public enum ToolTier {
        WOOD(null),
        STONE("minecraft:block/needs_stone_tool"),
        IRON("minecraft:block/needs_iron_tool"),
        DIAMOND("minecraft:block/needs_diamond_tool");

        private final String needsTagKey;

        ToolTier(String needsTagKey) {
            this.needsTagKey = needsTagKey;
        }

        public String needsTagKey() {
            return needsTagKey;
        }
    }

    public record OreDefinition(
            String id,
            String mineralKey,
            RockStratum stratum,
            boolean techOre,
            boolean redstoneBehavior,
            int xpMin,
            int xpMax,
            float hardness,
            float resistance,
            ToolTier toolTier,
            String rawDropItemId,
            String smeltResultItemId,
            float smeltXp,
            String requiredCompatModId,
            String englishName,
            String italianName
    ) {
        public String fullId() {
            return "latexcraft:" + id;
        }
    }

    public static final List<String> VANILLA_MINERAL_KEYS = List.of(
            "coal", "iron", "copper", "gold", "redstone", "lapis", "diamond", "emerald"
    );

    public static final List<String> TECH_MINERAL_KEYS = List.of(
            "zinc", "aluminum", "nickel", "silver", "platinum"
    );

    public static final List<OreDefinition> ALL_ORES;
    public static final List<OreDefinition> VANILLA_ORES;
    public static final List<OreDefinition> TECH_ORES;
    public static final List<String> ALL_ORE_IDS;
    public static final Map<String, OreDefinition> BY_ID;

    static {
        List<OreDefinition> all = new ArrayList<>(26);
        List<OreDefinition> vanilla = new ArrayList<>(16);
        List<OreDefinition> tech = new ArrayList<>(10);
        Map<String, OreDefinition> byId = new LinkedHashMap<>(26);

        // 8 Vanilla ores x 2 rock strata = 16 blocks
        addPair(all, vanilla, byId, "coal", false, false, 0, 2, 0.0F, ToolTier.WOOD,
                "minecraft:coal", "minecraft:coal", 0.1F, null,
                "Coal Ore", "Minerale di carbone");
        addPair(all, vanilla, byId, "iron", false, false, 0, 0, 0.0F, ToolTier.STONE,
                "minecraft:raw_iron", "minecraft:iron_ingot", 0.7F, null,
                "Iron Ore", "Minerale di ferro");
        addPair(all, vanilla, byId, "copper", false, false, 0, 0, 0.0F, ToolTier.STONE,
                "minecraft:raw_copper", "minecraft:copper_ingot", 0.7F, null,
                "Copper Ore", "Minerale di rame");
        addPair(all, vanilla, byId, "gold", false, false, 0, 0, 0.0F, ToolTier.IRON,
                "minecraft:raw_gold", "minecraft:gold_ingot", 1.0F, null,
                "Gold Ore", "Minerale d'oro");
        addPair(all, vanilla, byId, "redstone", false, true, 1, 5, 0.0F, ToolTier.IRON,
                "minecraft:redstone", "minecraft:redstone", 0.7F, null,
                "Redstone Ore", "Minerale di redstone");
        addPair(all, vanilla, byId, "lapis", false, false, 2, 5, 0.0F, ToolTier.STONE,
                "minecraft:lapis_lazuli", "minecraft:lapis_lazuli", 0.2F, null,
                "Lapis Lazuli Ore", "Minerale di lapislazzuli");
        addPair(all, vanilla, byId, "diamond", false, false, 3, 7, 0.3F, ToolTier.IRON,
                "minecraft:diamond", "minecraft:diamond", 1.0F, null,
                "Diamond Ore", "Minerale di diamante");
        addPair(all, vanilla, byId, "emerald", false, false, 3, 7, 0.3F, ToolTier.IRON,
                "minecraft:emerald", "minecraft:emerald", 1.0F, null,
                "Emerald Ore", "Minerale di smeraldo");

        // 5 Age <= 9 Tech ores from PR #1364 x 2 rock strata = 10 blocks
        addPair(all, tech, byId, "zinc", true, false, 0, 0, 0.0F, ToolTier.IRON,
                "create:raw_zinc", "create:zinc_ingot", 0.7F, "create",
                "Zinc Ore", "Minerale di zinco");
        addPair(all, tech, byId, "aluminum", true, false, 0, 0, 0.0F, ToolTier.STONE,
                "immersiveengineering:raw_aluminum", "immersiveengineering:ingot_aluminum", 0.7F, "immersiveengineering",
                "Aluminum Ore", "Minerale di alluminio");
        addPair(all, tech, byId, "nickel", true, false, 0, 0, 0.0F, ToolTier.IRON,
                "immersiveengineering:raw_nickel", "immersiveengineering:ingot_nickel", 0.7F, "immersiveengineering",
                "Nickel Ore", "Minerale di nichel");
        addPair(all, tech, byId, "silver", true, false, 0, 0, 0.0F, ToolTier.IRON,
                "immersiveengineering:raw_silver", "immersiveengineering:ingot_silver", 0.7F, "immersiveengineering",
                "Silver Ore", "Minerale d'argento");
        addPair(all, tech, byId, "platinum", true, false, 0, 0, 0.3F, ToolTier.IRON,
                "oritech:raw_platinum", "oritech:platinum_ingot", 1.0F, "oritech",
                "Platinum Ore", "Minerale di platino");

        ALL_ORES = List.copyOf(all);
        VANILLA_ORES = List.copyOf(vanilla);
        TECH_ORES = List.copyOf(tech);
        ALL_ORE_IDS = all.stream().map(OreDefinition::id).toList();
        BY_ID = Collections.unmodifiableMap(byId);
    }

    private static void addPair(
            List<OreDefinition> all,
            List<OreDefinition> bucket,
            Map<String, OreDefinition> byId,
            String mineralKey,
            boolean techOre,
            boolean redstoneBehavior,
            int xpMin,
            int xpMax,
            float extraHardness,
            ToolTier toolTier,
            String rawDropItemId,
            String smeltResultItemId,
            float smeltXp,
            String requiredCompatModId,
            String enBase,
            String itBase
    ) {
        for (RockStratum stratum : RockStratum.values()) {
            String id = stratum.prefix() + "_" + mineralKey + "_ore";
            String enName = stratum.englishAdjective() + " " + enBase;
            String itName = itBase + " " + stratum.italianAdjective();
            OreDefinition def = new OreDefinition(
                    id,
                    mineralKey,
                    stratum,
                    techOre,
                    redstoneBehavior,
                    xpMin,
                    xpMax,
                    stratum.baseHardness() + extraHardness,
                    stratum.baseResistance() + extraHardness,
                    toolTier,
                    rawDropItemId,
                    smeltResultItemId,
                    smeltXp,
                    requiredCompatModId,
                    enName,
                    itName
            );
            all.add(def);
            bucket.add(def);
            byId.put(id, def);
        }
    }

    private VanillaDimOreSpec() {}
}
