package com.oalgocraft.neuraltex.math;

import java.util.Locale;

/**
 * Classifies any Minecraft or modded block sprite identifier into either a
 * mathematical 4D-toroidal seamless procedural PBR family or the local DLSS5-style
 * Neural Texture Reconstruction network.
 */
public final class MaterialClassifier {
    public enum MaterialKind {
        ROCK_STRATIFIED,    // stone, deepslate, andesite, granite, diorite, basalt, tuff, netherrack, end_stone
        COBBLE_MASONRY,     // cobblestone, stone_bricks, bricks, mud_bricks, polished_*, cut_*, tiles
        WOOD_GRAIN,         // planks, logs, bark, stripped_*, bamboo, crimson/warped stems
        SOIL_ORGANIC,       // dirt, grass, podzol, mycelium, mud, clay, moss, farmland, soul_soil
        SAND_GRAVEL,        // sand, red_sand, gravel, sandstone, soul_sand
        ICE_SNOW_CRYSTAL,   // ice, packed_ice, blue_ice, snow, amethyst, quartz, prismarine, glass
        METAL_ORE,          // iron/gold/copper/diamond/emerald/lapis/redstone/netherite/modded ores & metal blocks
        FOLIAGE_FABRIC,     // leaves, wool, carpet, hay, vines, kelp, coral
        EMISSIVE_CRYSTAL,   // glowstone, sea_lantern, shroomlight, magma, crying_obsidian, redstone_lamp, froglight
        NEURAL_RECONSTRUCT  // all other crafted/machine/decorative/modded blocks -> local AI NTR model!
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

        // Emissive blocks first so glowstone/lantern/magma get full emissive + crystalline LabPBR
        if (containsAny(name, "glowstone", "sea_lantern", "shroomlight", "froglight",
                "magma", "crying_obsidian", "redstone_lamp", "lantern", "beacon", "ochre_froglight",
                "verdant_froglight", "pearlescent_froglight", "respawn_anchor", "sculk_catalyst",
                "sculk_shrieker", "jack_o_lantern", "soul_lantern", "lava")) {
            return MaterialKind.EMISSIVE_CRYSTAL;
        }

        // Ores and metallic blocks (preserve pixel ore/metal masks + metallic LabPBR F0!)
        if (containsAny(name, "_ore", "raw_iron", "raw_gold", "raw_copper", "ancient_debris",
                "iron_block", "gold_block", "copper_block", "diamond_block", "emerald_block",
                "lapis_block", "redstone_block", "netherite_block", "coal_block", "steel_block",
                "tin_block", "silver_block", "lead_block", "bronze_block", "brass_block",
                "zinc_block", "osmium_block", "uranium_block", "platinum_block", "titanium_block",
                "exposed_copper", "weathered_copper", "oxidized_copper", "cut_copper", "copper_grate",
                "copper_bulb", "chiseled_copper", "anvil", "chain", "cauldron", "hopper")) {
            return MaterialKind.METAL_ORE;
        }

        // Cobblestone, bricks, tiles, cut/chiseled/polished masonry
        if (containsAny(name, "cobblestone", "cobbled_", "brick", "bricks", "tile", "tiles",
                "polished_", "chiseled_", "cut_", "smooth_stone", "pillar", "mazestone", "masonry",
                "paving", "flagstone")) {
            return MaterialKind.COBBLE_MASONRY;
        }

        // Ice, snow, crystal, amethyst, glass, prismarine, quartz
        if (containsAny(name, "ice", "snow", "amethyst", "quartz", "prismarine", "calcite",
                "crystal", "glass", "diamond", "emerald")) {
            return MaterialKind.ICE_SNOW_CRYSTAL;
        }

        // Wood, planks, logs, bark, stems
        if (containsAny(name, "planks", "_log", "_wood", "_stem", "_hyphae", "bamboo_block",
                "bamboo_mosaic", "stripped_", "bark", "timber", "lumber", "barrel_", "composter_",
                "beehive_", "oak_", "spruce_", "birch_", "jungle_", "acacia_", "dark_oak_",
                "mangrove_", "cherry_", "crimson_", "warped_")) {
            // Keep crafted functional wood blocks like crafting_table/bookshelf/jukebox/chest on Neural AI!
            if (containsAny(name, "crafting_table", "bookshelf", "jukebox", "note_block",
                    "cartography", "fletching", "smithing", "loom", "lectern", "chest", "door", "trapdoor")) {
                return MaterialKind.NEURAL_RECONSTRUCT;
            }
            return MaterialKind.WOOD_GRAIN;
        }

        // Sand, gravel, sandstone
        if (containsAny(name, "sand", "gravel", "sandstone")) {
            return MaterialKind.SAND_GRAVEL;
        }

        // Soil, dirt, grass, mud, clay, moss, podzol, mycelium
        if (containsAny(name, "dirt", "grass_block", "podzol", "mycelium", "mud", "clay",
                "moss_block", "moss_carpet", "farmland", "soul_soil", "path", "humus", "peat", "loam")) {
            return MaterialKind.SOIL_ORGANIC;
        }

        // Leaves, wool, hay, foliage
        if (containsAny(name, "leaves", "wool", "carpet", "hay_block", "vine", "lichen",
                "azalea", "foliage", "hedge", "thatch", "sponge")) {
            return MaterialKind.FOLIAGE_FABRIC;
        }

        // Natural rock & geology (vanilla + modded stones!)
        if (containsAny(name, "stone", "deepslate", "andesite", "granite", "diorite", "tuff",
                "basalt", "blackstone", "obsidian", "netherrack", "bedrock", "dripstone",
                "terracotta", "concrete", "limestone", "marble", "slate", "shale", "jasper",
                "gabbro", "rhyolite", "scoria", "veridium", "crimsite", "asurine", "ochrum",
                "travertine", "siltstone", "dolomite", "gneiss", "schist", "pumice", "sculk",
                "purpur", "nylium", "sponge", "bone_block")) {
            // Exclude glazed terracotta & ornate machines -> let Neural AI reconstruct their intricate motifs!
            if (name.contains("glazed_terracotta")) {
                return MaterialKind.NEURAL_RECONSTRUCT;
            }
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
