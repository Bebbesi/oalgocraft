package com.latexcraft.v3.ore.minerals;

import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.level.material.MapColor;
import org.jetbrains.annotations.Nullable;

/**
 * Canonical specification for all 12 LatexCraft-exclusive V3 ores and minerals.
 *
 * <p>Each entry defines its vulcanized and abyssal ore block IDs, storage blocks, standalone item
 * forms, mining tier, light emission, XP drop curve, depth-stratified worldgen envelope (designed
 * for the Latex Dimension's {@code -64..320} vertical range), and polymer/catalyst gameplay
 * characteristics used by LatexCraft machines, alloys, armor, weapons, and structures.
 */
public enum MineralSpec {

    VULCANITE(
            "vulcanite",
            1,
            ToolTier.STONE,
            Rarity.COMMON,
            "vulcanized_vulcanite_ore",
            "abyssal_vulcanite_ore",
            "vulcanite_block",
            "raw_vulcanite_block",
            "raw_vulcanite",
            "vulcanite_ingot",
            1, 2,
            1, 3,
            0.7f,
            3.2f, 9.0f,
            5.0f, 12.0f,
            3, 5,
            MapColor.COLOR_ORANGE,
            -48, 144, 48, 9, 10,
            1.6f, 1.0f,
            false,
            "Primary sulfur-elastomer curing catalyst for vulcanization & rubber hardening",
            List.of(
                    new ItemEntry("raw_vulcanite", MineralForm.RAW),
                    new ItemEntry("vulcanite_crystal", MineralForm.CRYSTAL),
                    new ItemEntry("vulcanite_ingot", MineralForm.INGOT),
                    new ItemEntry("vulcanite_dust", MineralForm.DUST)
            )
    ),

    CARBON_SHALE(
            "carbon_shale",
            1,
            ToolTier.STONE,
            Rarity.COMMON,
            "vulcanized_carbon_shale_ore",
            "abyssal_carbon_shale_ore",
            "carbon_black_block",
            null,
            "carbon_shale_chunk",
            "carbon_black_dust",
            2, 4,
            0, 2,
            0.35f,
            2.8f, 7.5f,
            4.2f, 9.0f,
            0, 0,
            MapColor.COLOR_BLACK,
            8, 168, 76, 12, 12,
            1.2f, 0.8f,
            false,
            "High-surface-area carbon-black shale for tire-grade rubber & tensile reinforcement",
            List.of(
                    new ItemEntry("carbon_shale_chunk", MineralForm.CHUNK),
                    new ItemEntry("carbon_black_dust", MineralForm.DUST)
            )
    ),

    ELASTIUM(
            "elastium",
            2,
            ToolTier.IRON,
            Rarity.COMMON,
            "vulcanized_elastium_ore",
            "abyssal_elastium_ore",
            "elastium_block",
            "raw_elastium_block",
            "raw_elastium",
            "elastium_ingot",
            1, 1,
            1, 3,
            0.8f,
            3.6f, 10.5f,
            5.5f, 14.0f,
            0, 2,
            MapColor.COLOR_LIGHT_BLUE,
            -32, 96, 32, 8, 8,
            0.9f, 1.8f,
            false,
            "Flexible metallic-rubber alloy for cables, straps, elastic conduits & articulated wearables",
            List.of(
                    new ItemEntry("raw_elastium", MineralForm.RAW),
                    new ItemEntry("elastium_ingot", MineralForm.INGOT),
                    new ItemEntry("elastium_nugget", MineralForm.NUGGET),
                    new ItemEntry("elastium_sheet", MineralForm.SHEET),
                    new ItemEntry("elastium_dust", MineralForm.DUST)
            )
    ),

    CHROME_FERRITE(
            "chrome_ferrite",
            2,
            ToolTier.IRON,
            Rarity.COMMON,
            "vulcanized_chrome_ferrite_ore",
            "abyssal_chrome_ferrite_ore",
            "chrome_ferrite_block",
            "raw_chrome_ferrite_block",
            "raw_chrome_ferrite",
            "chrome_ferrite_ingot",
            1, 1,
            1, 3,
            0.85f,
            4.0f, 12.0f,
            6.5f, 16.0f,
            0, 0,
            MapColor.METAL,
            -40, 88, 24, 8, 8,
            0.7f, 2.0f,
            false,
            "Corrosion-proof stainless chrome-ferrite core for latex-steel machinery & citadel bulkheads",
            List.of(
                    new ItemEntry("raw_chrome_ferrite", MineralForm.RAW),
                    new ItemEntry("chrome_ferrite_ingot", MineralForm.INGOT),
                    new ItemEntry("chrome_ferrite_plate", MineralForm.PLATE),
                    new ItemEntry("chrome_ferrite_dust", MineralForm.DUST)
            )
    ),

    CINNABAR_RESIN(
            "cinnabar_resin",
            2,
            ToolTier.IRON,
            Rarity.UNCOMMON,
            "vulcanized_cinnabar_resin_ore",
            "abyssal_cinnabar_resin_ore",
            "cinnabar_resin_block",
            null,
            "cinnabar_crystal",
            "cinnabar_crystal",
            2, 3,
            2, 5,
            0.9f,
            3.6f, 10.0f,
            5.0f, 12.0f,
            4, 6,
            MapColor.CRIMSON_NYLIUM,
            -48, 72, 12, 7, 7,
            2.4f, 1.1f,
            false,
            "Crimson sulfide-resin vulcanization accelerant for high-yield curing & thermal synthesis",
            List.of(
                    new ItemEntry("cinnabar_crystal", MineralForm.CRYSTAL),
                    new ItemEntry("cinnabar_dust", MineralForm.DUST)
            )
    ),

    PHOSPHOR_LATEXITE(
            "phosphor_latexite",
            2,
            ToolTier.IRON,
            Rarity.UNCOMMON,
            "vulcanized_phosphor_latexite_ore",
            "abyssal_phosphor_latexite_ore",
            "phosphor_latexite_block",
            null,
            "phosphor_crystal",
            "phosphor_crystal",
            2, 3,
            2, 5,
            0.85f,
            3.4f, 9.5f,
            4.8f, 11.0f,
            10, 12,
            MapColor.COLOR_CYAN,
            -36, 80, 22, 7, 7,
            1.4f, 2.2f,
            false,
            "Bioluminescent phosphorite for aquatic lighting, glowing resin synthesizers & emissive circuits",
            List.of(
                    new ItemEntry("phosphor_crystal", MineralForm.CRYSTAL),
                    new ItemEntry("phosphor_dust", MineralForm.DUST)
            )
    ),

    ABYSSAL_LATEXITE(
            "abyssal_latexite",
            3,
            ToolTier.DIAMOND,
            Rarity.RARE,
            "vulcanized_abyssal_latexite_ore",
            "abyssal_latexite_ore",
            "abyssal_latexite_block",
            "raw_abyssal_latexite_block",
            "raw_abyssal_latexite",
            "abyssal_latexite_ingot",
            1, 1,
            3, 6,
            1.2f,
            4.8f, 16.0f,
            8.0f, 24.0f,
            5, 7,
            MapColor.COLOR_BLUE,
            -60, 28, -24, 6, 5,
            1.8f, 2.4f,
            true,
            "High-pressure deep-cavern metallic elastomer forged in abyssal aquifers & volcanic rifts",
            List.of(
                    new ItemEntry("raw_abyssal_latexite", MineralForm.RAW),
                    new ItemEntry("abyssal_latexite_ingot", MineralForm.INGOT),
                    new ItemEntry("abyssal_latexite_dust", MineralForm.DUST)
            )
    ),

    OBSIDIAN_QUARTZ(
            "obsidian_quartz",
            2,
            ToolTier.IRON,
            Rarity.UNCOMMON,
            "vulcanized_obsidian_quartz_ore",
            "abyssal_obsidian_quartz_ore",
            "obsidian_quartz_block",
            null,
            "obsidian_quartz_shard",
            "polished_obsidian_quartz",
            2, 3,
            2, 5,
            0.95f,
            4.5f, 18.0f,
            7.0f, 22.0f,
            3, 6,
            MapColor.COLOR_PURPLE,
            -24, 136, 56, 7, 7,
            1.5f, 1.9f,
            true,
            "Volcanic obsidian-rubber quartz serving as molten-foundry focus & spire resonance crystal",
            List.of(
                    new ItemEntry("obsidian_quartz_shard", MineralForm.SHARD),
                    new ItemEntry("polished_obsidian_quartz", MineralForm.REFINED),
                    new ItemEntry("obsidian_quartz_dust", MineralForm.DUST)
            )
    ),

    SILICONE_BERYL(
            "silicone_beryl",
            2,
            ToolTier.IRON,
            Rarity.UNCOMMON,
            "vulcanized_silicone_beryl_ore",
            "abyssal_silicone_beryl_ore",
            "silicone_beryl_block",
            null,
            "silicone_beryl_crystal",
            "refined_silicone",
            2, 3,
            2, 4,
            0.85f,
            3.5f, 10.0f,
            5.2f, 13.0f,
            2, 4,
            MapColor.QUARTZ,
            -20, 112, 44, 7, 7,
            1.3f, 2.1f,
            false,
            "Translucent silicone-crystal beryl for pressurized optical viewports, visors & gas-mask seals",
            List.of(
                    new ItemEntry("silicone_beryl_crystal", MineralForm.CRYSTAL),
                    new ItemEntry("refined_silicone", MineralForm.REFINED),
                    new ItemEntry("silicone_beryl_dust", MineralForm.DUST)
            )
    ),

    FERRO_POLYMER(
            "ferro_polymer",
            3,
            ToolTier.DIAMOND,
            Rarity.RARE,
            "vulcanized_ferro_polymer_ore",
            "abyssal_ferro_polymer_ore",
            "ferro_polymer_block",
            "raw_ferro_polymer_block",
            "raw_ferro_polymer",
            "ferro_polymer_ingot",
            1, 1,
            2, 5,
            1.15f,
            5.0f, 18.0f,
            9.0f, 28.0f,
            0, 0,
            MapColor.DEEPSLATE,
            -56, 44, -12, 6, 6,
            1.0f, 2.3f,
            true,
            "Dense composite ferro-polymer for ballistic rubber-steel plating, heavy armor & containment frames",
            List.of(
                    new ItemEntry("raw_ferro_polymer", MineralForm.RAW),
                    new ItemEntry("ferro_polymer_ingot", MineralForm.INGOT),
                    new ItemEntry("ferro_polymer_plate", MineralForm.PLATE),
                    new ItemEntry("ferro_polymer_dust", MineralForm.DUST)
            )
    ),

    PRISMATIC_AMBER(
            "prismatic_amber",
            3,
            ToolTier.DIAMOND,
            Rarity.RARE,
            "vulcanized_prismatic_amber_ore",
            "abyssal_prismatic_amber_ore",
            "prismatic_amber_block",
            null,
            "prismatic_amber_gem",
            "prismatic_amber_gem",
            1, 2,
            4, 7,
            1.35f,
            4.2f, 14.0f,
            6.5f, 18.0f,
            7, 10,
            MapColor.GOLD,
            -44, 84, 16, 5, 5,
            2.2f, 2.6f,
            false,
            "Iridescent fossilized resin amber empowering fanatic temple conduits & seraph relics",
            List.of(
                    new ItemEntry("prismatic_amber_gem", MineralForm.GEM),
                    new ItemEntry("prismatic_amber_dust", MineralForm.DUST)
            )
    ),

    AETHER_ELASTOMER(
            "aether_elastomer",
            4,
            ToolTier.DIAMOND,
            Rarity.EPIC,
            "vulcanized_aether_elastomer_ore",
            "abyssal_aether_elastomer_ore",
            "aether_elastomer_block",
            null,
            "aether_elastomer_shard",
            "aether_elastomer_ingot",
            1, 2,
            5, 9,
            2.0f,
            6.0f, 24.0f,
            12.0f, 40.0f,
            9, 12,
            MapColor.COLOR_MAGENTA,
            -62, 12, -36, 4, 3,
            3.0f, 3.0f,
            true,
            "Endgame boss-tier quantum-elastic core alloy found in the deepest caverns of the Latex Dimension",
            List.of(
                    new ItemEntry("aether_elastomer_shard", MineralForm.SHARD),
                    new ItemEntry("aether_elastomer_ingot", MineralForm.INGOT),
                    new ItemEntry("aether_elastomer_dust", MineralForm.DUST)
            )
    );

    private static final Map<String, MineralSpec> BY_ID = List.of(values()).stream()
            .collect(Collectors.toUnmodifiableMap(MineralSpec::id, Function.identity()));

    private final String id;
    private final int tier;
    private final ToolTier toolTier;
    private final Rarity rarity;
    private final String vulcanizedOreId;
    private final String abyssalOreId;
    private final String storageBlockId;
    private final @Nullable String rawStorageBlockId;
    private final String primaryDropId;
    private final String primaryProcessedId;
    private final int oreDropMin;
    private final int oreDropMax;
    private final int xpMin;
    private final int xpMax;
    private final float smeltXp;
    private final float oreHardness;
    private final float oreResistance;
    private final float blockHardness;
    private final float blockResistance;
    private final int oreLight;
    private final int blockLight;
    private final MapColor mapColor;
    private final int minY;
    private final int maxY;
    private final int peakY;
    private final int veinSize;
    private final int veinsPerChunk;
    private final float catalystPotency;
    private final float elastomerConductivity;
    private final boolean fireResistant;
    private final String gameplayRole;
    private final List<ItemEntry> standaloneItems;

    MineralSpec(
            String id,
            int tier,
            ToolTier toolTier,
            Rarity rarity,
            String vulcanizedOreId,
            String abyssalOreId,
            String storageBlockId,
            @Nullable String rawStorageBlockId,
            String primaryDropId,
            String primaryProcessedId,
            int oreDropMin,
            int oreDropMax,
            int xpMin,
            int xpMax,
            float smeltXp,
            float oreHardness,
            float oreResistance,
            float blockHardness,
            float blockResistance,
            int oreLight,
            int blockLight,
            MapColor mapColor,
            int minY,
            int maxY,
            int peakY,
            int veinSize,
            int veinsPerChunk,
            float catalystPotency,
            float elastomerConductivity,
            boolean fireResistant,
            String gameplayRole,
            List<ItemEntry> standaloneItems
    ) {
        this.id = id;
        this.tier = tier;
        this.toolTier = toolTier;
        this.rarity = rarity;
        this.vulcanizedOreId = vulcanizedOreId;
        this.abyssalOreId = abyssalOreId;
        this.storageBlockId = storageBlockId;
        this.rawStorageBlockId = rawStorageBlockId;
        this.primaryDropId = primaryDropId;
        this.primaryProcessedId = primaryProcessedId;
        this.oreDropMin = oreDropMin;
        this.oreDropMax = oreDropMax;
        this.xpMin = xpMin;
        this.xpMax = xpMax;
        this.smeltXp = smeltXp;
        this.oreHardness = oreHardness;
        this.oreResistance = oreResistance;
        this.blockHardness = blockHardness;
        this.blockResistance = blockResistance;
        this.oreLight = oreLight;
        this.blockLight = blockLight;
        this.mapColor = mapColor;
        this.minY = minY;
        this.maxY = maxY;
        this.peakY = peakY;
        this.veinSize = veinSize;
        this.veinsPerChunk = veinsPerChunk;
        this.catalystPotency = catalystPotency;
        this.elastomerConductivity = elastomerConductivity;
        this.fireResistant = fireResistant;
        this.gameplayRole = gameplayRole;
        this.standaloneItems = List.copyOf(standaloneItems);
    }

    public String id() { return id; }
    public int tier() { return tier; }
    public ToolTier toolTier() { return toolTier; }
    public Rarity rarity() { return rarity; }
    public String vulcanizedOreId() { return vulcanizedOreId; }
    public String abyssalOreId() { return abyssalOreId; }
    public String storageBlockId() { return storageBlockId; }
    public @Nullable String rawStorageBlockId() { return rawStorageBlockId; }
    public String primaryDropId() { return primaryDropId; }
    public String primaryProcessedId() { return primaryProcessedId; }
    public int oreDropMin() { return oreDropMin; }
    public int oreDropMax() { return oreDropMax; }
    public int xpMin() { return xpMin; }
    public int xpMax() { return xpMax; }
    public float smeltXp() { return smeltXp; }
    public float oreHardness() { return oreHardness; }
    public float oreResistance() { return oreResistance; }
    public float blockHardness() { return blockHardness; }
    public float blockResistance() { return blockResistance; }
    public int oreLight() { return oreLight; }
    public int blockLight() { return blockLight; }
    public MapColor mapColor() { return mapColor; }
    public int minY() { return minY; }
    public int maxY() { return maxY; }
    public int peakY() { return peakY; }
    public int veinSize() { return veinSize; }
    public int veinsPerChunk() { return veinsPerChunk; }
    public float catalystPotency() { return catalystPotency; }
    public float elastomerConductivity() { return elastomerConductivity; }
    public boolean fireResistant() { return fireResistant; }
    public String gameplayRole() { return gameplayRole; }
    public List<ItemEntry> standaloneItems() { return standaloneItems; }

    public boolean hasRawStorageBlock() {
        return rawStorageBlockId != null;
    }

    public List<String> allBlockIds() {
        if (rawStorageBlockId != null) {
            return List.of(vulcanizedOreId, abyssalOreId, storageBlockId, rawStorageBlockId);
        }
        return List.of(vulcanizedOreId, abyssalOreId, storageBlockId);
    }

    public List<String> standaloneItemIds() {
        return standaloneItems.stream().map(ItemEntry::id).toList();
    }

    public static @Nullable MineralSpec byId(String id) {
        return BY_ID.get(id);
    }

    /** Host dimension rock variant for ore blocks. */
    public enum HostRock {
        VULCANIZED("vulcanized", 0.0f, 0.0f),
        ABYSSAL("abyssal", 0.8f, 3.0f);

        private final String slug;
        private final float hardnessBonus;
        private final float resistanceBonus;

        HostRock(String slug, float hardnessBonus, float resistanceBonus) {
            this.slug = slug;
            this.hardnessBonus = hardnessBonus;
            this.resistanceBonus = resistanceBonus;
        }

        public String slug() { return slug; }
        public float hardnessBonus() { return hardnessBonus; }
        public float resistanceBonus() { return resistanceBonus; }
    }

    /** Mining tool tier mapped to vanilla block tags. */
    public enum ToolTier {
        STONE("minecraft:needs_stone_tool", 1),
        IRON("minecraft:needs_iron_tool", 2),
        DIAMOND("minecraft:needs_diamond_tool", 3);

        private final String blockTag;
        private final int level;

        ToolTier(String blockTag, int level) {
            this.blockTag = blockTag;
            this.level = level;
        }

        public String blockTag() { return blockTag; }
        public int level() { return level; }
    }

    /** Physical processing form of a standalone mineral item. */
    public enum MineralForm {
        RAW("raw_materials"),
        CHUNK("raw_materials"),
        CRYSTAL("gems"),
        SHARD("gems"),
        GEM("gems"),
        INGOT("ingots"),
        DUST("dusts"),
        NUGGET("nuggets"),
        SHEET("plates"),
        PLATE("plates"),
        REFINED("gems");

        private final String commonTagGroup;

        MineralForm(String commonTagGroup) {
            this.commonTagGroup = commonTagGroup;
        }

        public String commonTagGroup() { return commonTagGroup; }
    }

    /** Immutable descriptor pairing a mineral item registry path with its physical form. */
    public record ItemEntry(String id, MineralForm form) {
    }
}
