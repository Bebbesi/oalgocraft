package com.oalgocraft.neuraltex.math;

import java.util.Locale;

/**
 * Classifies any Minecraft or modded block sprite identifier into either a
 * mathematical 4D-toroidal seamless procedural PBR family or the local DLSS5-style
 * Neural Texture Reconstruction network.
 *
 * <p>Precedence is strictly ordered so specific compound names (e.g. {@code oak_leaves},
 * {@code crafting_table_front}, {@code diamond_block}, {@code red_stained_glass},
 * {@code create:brass_casing}) never collide with broader wood/stone/metal keywords.
 */
public final class MaterialClassifier {
    public enum MaterialKind {
        ROCK_STRATIFIED,    // stone, deepslate, andesite, granite, diorite, basalt, tuff, netherrack, terracotta, concrete
        COBBLE_MASONRY,     // cobblestone, stone_bricks, bricks, mud_bricks, polished_*, cut_*, tiles
        WOOD_GRAIN,         // planks, logs, bark, stripped_*, bamboo_block, crimson/warped stems
        SOIL_ORGANIC,       // dirt, grass_block, podzol, mycelium, mud, clay, moss, farmland, soul_soil
        SAND_GRAVEL,        // sand, red_sand, gravel, sandstone, soul_sand, concrete_powder
        ICE_SNOW_CRYSTAL,   // ice, packed_ice, blue_ice, snow, amethyst, quartz, prismarine, glass, gem blocks
        METAL_ORE,          // iron/gold/copper/diamond/emerald/lapis/redstone/netherite/modded ores & metal blocks
        FOLIAGE_FABRIC,     // leaves, flowers, plants, vines, wool, carpet, hay, coral, sponge
        EMISSIVE_CRYSTAL,   // glowstone, sea_lantern, shroomlight, magma, crying_obsidian, redstone_lamp, froglight
        NEURAL_RECONSTRUCT  // all crafted/machine/functional/decorative/modded blocks -> Edge-Directed + Local AI NTR!
    }

    public enum PipelineRoute {
        MATHEMATICAL_SEAMLESS,
        NEURAL_RECONSTRUCT
    }

    private MaterialClassifier() {}

    public static MaterialKind classify(String spritePath) {
        if (spritePath == null || spritePath.isEmpty()) {
            return MaterialKind.NEURAL_RECONSTRUCT;
        }
        String p = spritePath.toLowerCase(Locale.ROOT);
        int slash = p.lastIndexOf('/');
        String name = slash >= 0 ? p.substring(slash + 1) : p;

        // 1. Leaves, flowers, saplings, crops, vines & botanical foliage FIRST
        //    (MUST run before wood keywords so "oak_leaves", "cherry_sapling", "birch_leaves" never match WOOD_GRAIN!
        //     Excludes solid turf blocks like "grass_block", "grass_path", "moss_block" which belong to SOIL_ORGANIC.)
        boolean isSoilBlock = name.contains("grass_block") || name.contains("grass_path") || name.contains("moss_block");
        if (!isSoilBlock && containsAny(name, "leaves", "_leaf", "leaf_", "sapling", "foliage", "hedge",
                "flower", "tulip", "poppy", "dandelion", "orchid", "allium", "bluet", "oxeye",
                "cornflower", "lily", "rose", "peony", "lilac", "sunflower", "fern", "vine",
                "lichen", "azalea", "shrub", "bush", "clover", "petal", "blossom", "seagrass",
                "kelp", "mushroom", "fungus", "roots", "sprouts", "sprout", "wheat", "carrots", "potatoes",
                "beetroots", "sugar_cane", "cactus", "coral", "moss_carpet", "tall_grass", "short_grass",
                "_grass", "grass_", "_plant", "plant_", "reed", "cattail", "bramble", "ivy", "frond",
                "herb", "weed", "dead_bush", "sweet_berry", "bamboo_stalk", "bamboo_large", "bamboo_small",
                "dripleaf", "hanging_roots", "spore_blossom", "pitcher", "torchflower", "wither_rose")) {
            return MaterialKind.FOLIAGE_FABRIC;
        }

        // 2. Crafted, functional, redstone, interactive, ornate carved, and tech/magic machine blocks
        //    (MUST run before wood/stone/metal so crafting_table, bookshelf, furnace, chest, doors, Create casings use Neural AI!)
        if (containsAny(name, "crafting_table", "bookshelf", "lectern", "jukebox", "note_block",
                "cartography", "fletching", "smithing", "loom", "furnace", "smoker", "dispenser",
                "dropper", "observer", "piston", "tnt", "chest", "barrel", "composter", "beehive",
                "bee_nest", "door", "trapdoor", "sign", "rail", "ladder", "scaffolding", "enchanting",
                "brewing", "grindstone", "stonecutter", "bell", "campfire", "crafter", "spawner",
                "vault", "command_block", "structure_block", "jigsaw", "target", "cake", "pumpkin",
                "melon", "glazed_terracotta", "bed_", "banner", "candle", "lever", "comparator",
                "repeater", "daylight", "tripwire", "machine", "casing", "gearbox", "cogwheel",
                "shaft", "belt", "funnel", "chute", "deployer", "crusher", "controller", "drive",
                "terminal", "monitor", "cable", "pipe", "conduit", "generator", "reactor", "turbine",
                "battery", "capacitor", "coil", "motor", "pump", "tank", "boiler", "console",
                "keypad", "screen", "anvil", "cauldron", "hopper", "chain", "bars", "torch",
                "redstone_dust", "web", "cobweb", "gilded", "basketweave", "engraved", "runed",
                "inscribed", "ornate", "mosaic")) {
            return MaterialKind.NEURAL_RECONSTRUCT;
        }

        // 3. Emissive crystalline & luminous blocks
        if (containsAny(name, "glowstone", "sea_lantern", "shroomlight", "froglight",
                "magma", "crying_obsidian", "redstone_lamp", "lantern", "beacon",
                "respawn_anchor", "sculk_catalyst", "sculk_shrieker", "jack_o_lantern", "lava")) {
            return MaterialKind.EMISSIVE_CRYSTAL;
        }

        // 4. Glass, ice, snow, and faceted gemstone blocks (BEFORE METAL_ORE so diamond/emerald/lapis blocks look crystalline!)
        if (containsAny(name, "glass", "ice", "snow", "amethyst", "quartz", "prismarine",
                "calcite", "crystal", "diamond_block", "emerald_block", "lapis_block",
                "redstone_block", "glow_lichen")) {
            return MaterialKind.ICE_SNOW_CRYSTAL;
        }

        // 5. Ores and forged/brushed metallic blocks
        if (containsAny(name, "_ore", "raw_iron", "raw_gold", "raw_copper", "ancient_debris",
                "iron_block", "gold_block", "copper_block", "netherite_block", "coal_block",
                "steel_block", "tin_block", "silver_block", "lead_block", "bronze_block",
                "brass_block", "zinc_block", "osmium_block", "uranium_block", "platinum_block",
                "titanium_block", "exposed_copper", "weathered_copper", "oxidized_copper",
                "cut_copper", "copper_grate", "copper_bulb", "chiseled_copper")) {
            return MaterialKind.METAL_ORE;
        }

        // 6. Cobblestone, bricks, tiles, cut/chiseled/polished masonry
        if (containsAny(name, "cobblestone", "cobbled_", "brick", "bricks", "tile", "tiles",
                "polished_", "chiseled_", "cut_", "smooth_stone", "pillar", "mazestone", "masonry",
                "paving", "flagstone")) {
            return MaterialKind.COBBLE_MASONRY;
        }

        // 7. Wood: planks, logs, bark, stems, stripped wood (no bare species prefix catch-alls!)
        if (containsAny(name, "planks", "_log", "_wood", "_stem", "_hyphae", "bamboo_block",
                "bamboo_mosaic", "stripped_", "bark", "timber", "lumber", "log_")) {
            return MaterialKind.WOOD_GRAIN;
        }

        // 8. Sand, gravel, sandstone, concrete_powder
        if (containsAny(name, "concrete_powder", "sand", "gravel", "sandstone")) {
            return MaterialKind.SAND_GRAVEL;
        }

        // 9. Soil, dirt, grass_block, mud, clay, moss, podzol, mycelium
        if (containsAny(name, "dirt", "grass_block", "podzol", "mycelium", "mud", "clay",
                "moss_block", "farmland", "soul_soil", "dirt_path", "grass_path", "humus", "peat", "loam")) {
            return MaterialKind.SOIL_ORGANIC;
        }

        // 10. Wool, carpet, hay, thatch, sponge
        if (containsAny(name, "wool", "carpet", "hay_block", "thatch", "sponge")) {
            return MaterialKind.FOLIAGE_FABRIC;
        }

        // 11. Natural rock, geology, terracotta, concrete
        if (containsAny(name, "stone", "deepslate", "andesite", "granite", "diorite", "tuff",
                "basalt", "blackstone", "obsidian", "netherrack", "bedrock", "dripstone",
                "terracotta", "concrete", "limestone", "marble", "slate", "shale", "jasper",
                "gabbro", "rhyolite", "scoria", "veridium", "crimsite", "asurine", "ochrum",
                "travertine", "siltstone", "dolomite", "gneiss", "schist", "pumice", "sculk",
                "purpur", "nylium", "bone_block")) {
            return MaterialKind.ROCK_STRATIFIED;
        }

        return MaterialKind.NEURAL_RECONSTRUCT;
    }

    public static PipelineRoute routeFor(MaterialKind kind) {
        return kind == MaterialKind.NEURAL_RECONSTRUCT
                ? PipelineRoute.NEURAL_RECONSTRUCT
                : PipelineRoute.MATHEMATICAL_SEAMLESS;
    }

    /**
     * Returns LabPBR 1.3 hardcoded metallic F0 code (230..255) for known metals, or 0 for dielectrics.
     */
    public static int hardcodedMetalF0(String spritePath) {
        if (spritePath == null) return 0;
        String p = spritePath.toLowerCase(Locale.ROOT);
        if (p.contains("iron") || p.contains("steel") || p.contains("anvil") || p.contains("chain") || p.contains("hopper")) return 230;
        if (p.contains("gold") || p.contains("brass")) return 231;
        if (p.contains("aluminum") || p.contains("aluminium") || p.contains("silver") || p.contains("tin") || p.contains("osmium")) return 232;
        if (p.contains("chrome") || p.contains("chromium") || p.contains("platinum") || p.contains("titanium")) return 233;
        if (p.contains("copper") || p.contains("bronze")) return 234;
        if (p.contains("lead") || p.contains("netherite") || p.contains("ancient_debris") || p.contains("zinc")) return 235;
        return 0;
    }

    private static boolean containsAny(String s, String... needles) {
        for (String n : needles) {
            if (s.contains(n)) return true;
        }
        return false;
    }
}
