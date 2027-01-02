package com.latexcraft.v3.trees;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.level.block.sounds.BlockSoundSet;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.properties.BlockSetType;
import net.minecraft.world.level.levelgen.feature.Feature;
import net.minecraft.world.level.material.MapColor;

/**
 * Canonical specification of all 10 LatexCraft V3 Tree Species and their 40 distinct morphological
 * worldgen variations (4 variations per species: young/sapling, tall canopy, gnarled/leaning/stilt,
 * and weeping/twin/glowing-sap/sanctuary hero variants).
 *
 * <p>100% dedicated-server safe (zero client imports).
 */
public enum TreeSpeciesV3 {
    BANYAN_RUBBER(
            "banyan_rubber",
            "Banyan Rubber",
            "Gomma Baniano",
            MapColor.COLOR_BROWN,
            MapColor.COLOR_GREEN,
            BlockSoundSets.WOOD,
            BlockSoundSets.AZALEA_LEAVES,
            BlockSetType.DEFAULT_WOOD,
            2.6F, 4.0F, 0, 0,
            0x4B8B56,
            List.of("young", "tall", "gnarled", "weeping_arch"),
            false
    ),
    WEEPING_WHITE_LATEX(
            "weeping_white_latex",
            "Weeping White Latex",
            "Latex Bianco Piangente",
            MapColor.QUARTZ,
            MapColor.SNOW,
            BlockSoundSets.WOOD,
            BlockSoundSets.CHERRY_LEAVES,
            BlockSetType.CHERRY,
            2.3F, 3.5F, 2, 4,
            0xEAE6F2,
            List.of("young", "tall", "leaning", "twin_curtain"),
            false
    ),
    OBSIDIAN_SPIREWOOD(
            "obsidian_spirewood",
            "Obsidian Spirewood",
            "Guglia d'Ossidiana",
            MapColor.COLOR_BLACK,
            MapColor.COLOR_ORANGE,
            BlockSoundSets.NETHER_WOOD,
            BlockSoundSets.NETHER_WOOD,
            BlockSetType.CRIMSON,
            3.6F, 12.0F, 5, 4,
            0xE06A2B,
            List.of("young", "tall", "gnarled", "glowing_sap"),
            true
    ),
    BIOLUM_CORALWOOD(
            "biolum_coralwood",
            "Bioluminescent Coralwood",
            "Legno Corallo Bioluminescente",
            MapColor.COLOR_CYAN,
            MapColor.DIAMOND,
            BlockSoundSets.NETHER_WOOD,
            BlockSoundSets.AZALEA_LEAVES,
            BlockSetType.WARPED,
            2.4F, 4.5F, 7, 10,
            0x36E2D8,
            List.of("young", "tall", "stilt_reef", "twin_glow"),
            false
    ),
    CHROME_IRONWOOD(
            "chrome_ironwood",
            "Chrome Ironwood",
            "Legnoferro Cromato",
            MapColor.METAL,
            MapColor.COLOR_LIGHT_GRAY,
            BlockSoundSets.NETHER_WOOD,
            BlockSoundSets.AZALEA_LEAVES,
            new BlockSetType(
                    true,
                    true,
                    false,
                    BlockSetType.PressurePlateSensitivity.MOBS,
                    BlockSoundSets.NETHER_WOOD,
                    SoundEvents.COPPER_DOOR_CLOSE,
                    SoundEvents.COPPER_DOOR_OPEN,
                    SoundEvents.COPPER_TRAPDOOR_CLOSE,
                    SoundEvents.COPPER_TRAPDOOR_OPEN,
                    SoundEvents.METAL_PRESSURE_PLATE_CLICK_OFF,
                    SoundEvents.METAL_PRESSURE_PLATE_CLICK_ON,
                    SoundEvents.WOODEN_BUTTON_CLICK_OFF,
                    SoundEvents.WOODEN_BUTTON_CLICK_ON
            ),
            3.8F, 14.0F, 0, 2,
            0xB8C7D6,
            List.of("young", "tall", "gnarled", "twin_monolith"),
            true
    ),
    CINNABAR_CANOPY(
            "cinnabar_canopy",
            "Cinnabar Canopy",
            "Chioma di Cinabro",
            MapColor.CRIMSON_STEM,
            MapColor.COLOR_RED,
            BlockSoundSets.NETHER_WOOD,
            BlockSoundSets.FLOWERING_AZALEA,
            BlockSetType.CRIMSON,
            2.7F, 5.0F, 4, 8,
            0xDF4248,
            List.of("young", "tall", "gnarled", "weeping_sap"),
            true
    ),
    HOLLOW_ROOT_GIANT(
            "hollow_root_giant",
            "Hollow-Root Giant",
            "Gigante Radice Cava",
            MapColor.PODZOL,
            MapColor.TERRACOTTA_GREEN,
            BlockSoundSets.WOOD,
            BlockSoundSets.AZALEA_LEAVES,
            BlockSetType.DEFAULT_WOOD,
            3.2F, 6.5F, 0, 2,
            0x7BA66A,
            List.of("young", "tall", "gnarled", "mossy_sanctum"),
            false
    ),
    TENDRIL_MANGROVE(
            "tendril_mangrove",
            "Tendril Mangrove",
            "Mangrovia a Viticci",
            MapColor.TERRACOTTA_BROWN,
            MapColor.COLOR_CYAN,
            BlockSoundSets.WOOD,
            BlockSoundSets.AZALEA_LEAVES,
            BlockSetType.DEFAULT_WOOD,
            2.4F, 4.0F, 0, 3,
            0x45B08C,
            List.of("young", "tall", "leaning", "tangled_twin"),
            false
    ),
    CRYSTAL_BLOSSOM(
            "crystal_blossom",
            "Crystal Blossom",
            "Fiore di Cristallo",
            MapColor.COLOR_PURPLE,
            MapColor.COLOR_PINK,
            BlockSoundSets.CHERRY_WOOD,
            BlockSoundSets.AMETHYST_CLUSTER,
            BlockSetType.CHERRY,
            2.8F, 6.0F, 4, 7,
            0xD682F2,
            List.of("young", "tall", "leaning", "twin_bloom"),
            false
    ),
    ASH_RUBBER_PINE(
            "ash_rubber_pine",
            "Ash Rubber Pine",
            "Pino di Gomma Cenere",
            MapColor.DEEPSLATE,
            MapColor.COLOR_GRAY,
            BlockSoundSets.WOOD,
            BlockSoundSets.AZALEA_LEAVES,
            BlockSetType.DEFAULT_WOOD,
            2.9F, 5.5F, 0, 0,
            0x7B868C,
            List.of("young", "tall", "gnarled", "twin_spire"),
            true
    );

    private final String slug;
    private final String englishName;
    private final String italianName;
    private final MapColor barkColor;
    private final MapColor foliageColor;
    private final ResourceKey<BlockSoundSet> woodSound;
    private final ResourceKey<BlockSoundSet> leafSound;
    private final BlockSetType blockSetType;
    private final float hardness;
    private final float blastResistance;
    private final int logLightLevel;
    private final int leafLightLevel;
    private final int canopyParticleRgb;
    private final List<String> variantSuffixes;
    private final boolean volcanicFireResistant;

    TreeSpeciesV3(
            String slug,
            String englishName,
            String italianName,
            MapColor barkColor,
            MapColor foliageColor,
            ResourceKey<BlockSoundSet> woodSound,
            ResourceKey<BlockSoundSet> leafSound,
            BlockSetType blockSetType,
            float hardness,
            float blastResistance,
            int logLightLevel,
            int leafLightLevel,
            int canopyParticleRgb,
            List<String> variantSuffixes,
            boolean volcanicFireResistant
    ) {
        this.slug = slug;
        this.englishName = englishName;
        this.italianName = italianName;
        this.barkColor = barkColor;
        this.foliageColor = foliageColor;
        this.woodSound = woodSound;
        this.leafSound = leafSound;
        this.blockSetType = blockSetType;
        this.hardness = hardness;
        this.blastResistance = blastResistance;
        this.logLightLevel = logLightLevel;
        this.leafLightLevel = leafLightLevel;
        this.canopyParticleRgb = canopyParticleRgb;
        this.variantSuffixes = List.copyOf(variantSuffixes);
        this.volcanicFireResistant = volcanicFireResistant;
    }

    public String slug() { return slug; }
    public String englishName() { return englishName; }
    public String italianName() { return italianName; }
    public MapColor barkColor() { return barkColor; }
    public MapColor foliageColor() { return foliageColor; }
    public ResourceKey<BlockSoundSet> woodSound() { return woodSound; }
    public ResourceKey<BlockSoundSet> leafSound() { return leafSound; }
    public BlockSetType blockSetType() { return blockSetType; }
    public float hardness() { return hardness; }
    public float blastResistance() { return blastResistance; }
    public int logLightLevel() { return logLightLevel; }
    public int leafLightLevel() { return leafLightLevel; }
    public int canopyParticleRgb() { return canopyParticleRgb; }
    public List<String> variantSuffixes() { return variantSuffixes; }
    public boolean isVolcanicFireResistant() { return volcanicFireResistant; }

    public String logId() { return slug + "_log"; }
    public String strippedLogId() { return "stripped_" + slug + "_log"; }
    public String woodId() { return slug + "_wood"; }
    public String strippedWoodId() { return "stripped_" + slug + "_wood"; }
    public String planksId() { return slug + "_planks"; }
    public String stairsId() { return slug + "_stairs"; }
    public String slabId() { return slug + "_slab"; }
    public String fenceId() { return slug + "_fence"; }
    public String fenceGateId() { return slug + "_fence_gate"; }
    public String doorId() { return slug + "_door"; }
    public String trapdoorId() { return slug + "_trapdoor"; }
    public String leavesId() { return slug + "_leaves"; }
    public String saplingId() { return slug + "_sapling"; }

    /** All 13 canonical block/item IDs belonging to this tree species' full wood &amp; foliage set. */
    public List<String> allBlockIds() {
        return List.of(
                logId(),
                strippedLogId(),
                woodId(),
                strippedWoodId(),
                planksId(),
                stairsId(),
                slabId(),
                fenceId(),
                fenceGateId(),
                doorId(),
                trapdoorId(),
                leavesId(),
                saplingId()
        );
    }

    /** Solid motion-blocking blocks for PR #1319 {@code #minecraft:blocks_motion_no_leaves}. */
    public List<String> motionBlockingBlockIds() {
        return List.of(
                logId(),
                strippedLogId(),
                woodId(),
                strippedWoodId(),
                planksId(),
                stairsId(),
                slabId(),
                fenceId(),
                fenceGateId(),
                doorId(),
                trapdoorId()
        );
    }

    /** All 4 worldgen feature IDs ({@code v3_tree_<slug>_<variant>}) for this species. */
    public List<String> featureIds() {
        return variantSuffixes.stream()
                .map(suffix -> "v3_tree_" + slug + "_" + suffix)
                .toList();
    }

    public ResourceKey<Feature> featureKey(int variantIndex) {
        return ResourceKey.create(Registries.FEATURE, ModIds.id(featureIds().get(variantIndex)));
    }
}
