package com.latexcraft.v2.utility;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Phase v1.0.62 (Track L) registry and integration contract for Latex Dimension
 * Exploration Tools:
 *
 * <ol>
 *   <li>{@code latexcraft:abyssal_structure_compass} — Mega-Dungeon Locator Compass cycling all
 *       6 Latex Dimension Mega-Dungeons with 10s locate cooldown, direction/distance actionbar,
 *       and purple-cyan guiding particle beam.</li>
 *   <li>{@code latexcraft:obsidian_resonance_obelisk} — Sculpted 3D waterlogged glowing anchor
 *       block ({@code lightLevel = 12}, Studio LabPBR 1.3) binding a player's return point.</li>
 *   <li>{@code latexcraft:resonance_return_shard} — Return warp shard teleporting back to the
 *       bound obelisk in {@code latexcraft:latex_dimension} with crystal-chime VFX &amp; 30s
 *       cooldown.</li>
 * </ol>
 *
 * <p>100% dedicated-server side-safe (zero client references): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod initialization.
 */
public final class ModExplorationToolsV4 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String ABYSSAL_STRUCTURE_COMPASS_ID = "abyssal_structure_compass";
    public static final String OBSIDIAN_RESONANCE_OBELISK_ID = "obsidian_resonance_obelisk";
    public static final String RESONANCE_RETURN_SHARD_ID = "resonance_return_shard";

    /** Canonical block IDs owned by this module (1 sculpted anchor block). */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            OBSIDIAN_RESONANCE_OBELISK_ID
    );

    /** Canonical item IDs owned by this module (2 exploration tools + 1 obelisk BlockItem). */
    public static final List<String> REGISTERED_ITEM_IDS = List.of(
            ABYSSAL_STRUCTURE_COMPASS_ID,
            OBSIDIAN_RESONANCE_OBELISK_ID,
            RESONANCE_RETURN_SHARD_ID
    );

    /** Canonical ordered list of all 15 Latex Dimension Mega-Dungeons &amp; Grand Monuments tracked by the compass. */
    public static final List<String> MEGA_DUNGEON_IDS = List.of(
            ModIdsV2.MEGA_SUNKEN_SOVEREIGN_BASILICA,
            ModIdsV2.MEGA_ABYSSAL_BROOD_HIVE,
            ModIdsV2.MEGA_PRIME_CONTAINMENT_NEXUS,
            ModIdsV2.MEGA_CRIMSON_SERAPH_SANCTUARY,
            ModIdsV2.MEGA_GRAND_LATEX_REFINERY_COMPLEX,
            ModIdsV2.MEGA_ABYSSAL_LABYRINTH_VAULT,
            ModIdsV2.MEGA_OBSIDIAN_EMPRESS_PALACE,
            ModIdsV2.MEGA_VULCANIZED_TITAN_FOUNDRY,
            ModIdsV2.MEGA_ABYSSAL_TRENCH_CATHEDRAL,
            ModIdsV2.MEGA_PRISMATIC_GEODE_NEXUS,
            ModIdsV2.MEGA_VELVET_IMPERIAL_PALACE,
            ModIdsV2.MEGA_OBSIDIAN_ECLIPSE_CITADEL,
            ModIdsV2.MEGA_VELVET_ABYSS_SANCTUM,
            ModIdsV2.MEGA_BIOLUMINESCENT_GEODE_BASILICA,
            ModIdsV2.MEGA_OBSIDIAN_SOVEREIGN_COLOSSEUM
    );

    /** Enumeration of all 15 Latex Dimension Mega-Structures locatable via {@link AbyssalStructureCompassItem}. */
    public enum MegaDungeonTarget {
        SUNKEN_SOVEREIGN_BASILICA(
                ModIdsV2.MEGA_SUNKEN_SOVEREIGN_BASILICA,
                "Sunken Sovereign Basilica",
                ChatFormatting.DARK_PURPLE
        ),
        ABYSSAL_BROOD_HIVE(
                ModIdsV2.MEGA_ABYSSAL_BROOD_HIVE,
                "Abyssal Brood Hive",
                ChatFormatting.LIGHT_PURPLE
        ),
        PRIME_CONTAINMENT_NEXUS(
                ModIdsV2.MEGA_PRIME_CONTAINMENT_NEXUS,
                "Prime Containment Nexus",
                ChatFormatting.AQUA
        ),
        CRIMSON_SERAPH_SANCTUARY(
                ModIdsV2.MEGA_CRIMSON_SERAPH_SANCTUARY,
                "Crimson Seraph Sanctuary",
                ChatFormatting.RED
        ),
        GRAND_LATEX_REFINERY_COMPLEX(
                ModIdsV2.MEGA_GRAND_LATEX_REFINERY_COMPLEX,
                "Grand Latex Refinery Complex",
                ChatFormatting.GOLD
        ),
        ABYSSAL_LABYRINTH_VAULT(
                ModIdsV2.MEGA_ABYSSAL_LABYRINTH_VAULT,
                "Abyssal Labyrinth Vault",
                ChatFormatting.BLUE
        ),
        OBSIDIAN_EMPRESS_PALACE(
                ModIdsV2.MEGA_OBSIDIAN_EMPRESS_PALACE,
                "Obsidian Empress Palace",
                ChatFormatting.DARK_PURPLE
        ),
        VULCANIZED_TITAN_FOUNDRY(
                ModIdsV2.MEGA_VULCANIZED_TITAN_FOUNDRY,
                "Vulcanized Titan Foundry",
                ChatFormatting.DARK_RED
        ),
        ABYSSAL_TRENCH_CATHEDRAL(
                ModIdsV2.MEGA_ABYSSAL_TRENCH_CATHEDRAL,
                "Abyssal Trench Cathedral",
                ChatFormatting.DARK_AQUA
        ),
        PRISMATIC_GEODE_NEXUS(
                ModIdsV2.MEGA_PRISMATIC_GEODE_NEXUS,
                "Prismatic Geode Nexus",
                ChatFormatting.LIGHT_PURPLE
        ),
        VELVET_IMPERIAL_PALACE(
                ModIdsV2.MEGA_VELVET_IMPERIAL_PALACE,
                "Velvet Imperial Palace",
                ChatFormatting.LIGHT_PURPLE
        ),
        OBSIDIAN_ECLIPSE_CITADEL(
                ModIdsV2.MEGA_OBSIDIAN_ECLIPSE_CITADEL,
                "Obsidian Eclipse Citadel",
                ChatFormatting.GOLD
        ),
        VELVET_ABYSS_SANCTUM(
                ModIdsV2.MEGA_VELVET_ABYSS_SANCTUM,
                "Velvet Abyss Sanctum",
                ChatFormatting.DARK_PURPLE
        ),
        BIOLUMINESCENT_GEODE_BASILICA(
                ModIdsV2.MEGA_BIOLUMINESCENT_GEODE_BASILICA,
                "Bioluminescent Geode Basilica",
                ChatFormatting.LIGHT_PURPLE
        ),
        OBSIDIAN_SOVEREIGN_COLOSSEUM(
                ModIdsV2.MEGA_OBSIDIAN_SOVEREIGN_COLOSSEUM,
                "Obsidian Sovereign Colosseum",
                ChatFormatting.GOLD
        );

        private final String structureId;
        private final ResourceKey<Structure> structureKey;
        private final String fallbackEn;
        private final ChatFormatting accentColor;

        MegaDungeonTarget(String structureId, String fallbackEn, ChatFormatting accentColor) {
            this.structureId = structureId;
            this.structureKey = ResourceKey.create(Registries.STRUCTURE, ModIdsV2.id(structureId));
            this.fallbackEn = fallbackEn;
            this.accentColor = accentColor;
        }

        public String structureId() {
            return structureId;
        }

        public ResourceKey<Structure> structureKey() {
            return structureKey;
        }

        public String nameKey() {
            return "structure.latexcraft." + structureId;
        }

        public String fallbackEn() {
            return fallbackEn;
        }

        public ChatFormatting accentColor() {
            return accentColor;
        }

        public static MegaDungeonTarget byIndex(int index) {
            MegaDungeonTarget[] all = values();
            return all[ExplorationToolsMath.normalizeTargetIndex(index, all.length)];
        }
    }

    private static volatile RegisteredExplorationTools registered;

    private ModExplorationToolsV4() {}

    /**
     * Registers {@code obsidian_resonance_obelisk} (plus its {@link BlockItem}),
     * {@code abyssal_structure_compass}, and {@code resonance_return_shard} into the supplied
     * NeoForge {@link DeferredRegister}s.
     */
    public static RegisteredExplorationTools register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<ObsidianResonanceObeliskBlock> obelisk = blocks.registerBlock(
                OBSIDIAN_RESONANCE_OBELISK_ID,
                ObsidianResonanceObeliskBlock::new,
                ModExplorationToolsV4::obeliskProps
        );
        DeferredItem<BlockItem> obeliskItem = items.registerSimpleBlockItem(obelisk);
        DeferredItem<AbyssalStructureCompassItem> compass = items.registerItem(
                ABYSSAL_STRUCTURE_COMPASS_ID,
                AbyssalStructureCompassItem::new,
                AbyssalStructureCompassItem::applyProperties
        );
        DeferredItem<ResonanceReturnShardItem> returnShard = items.registerItem(
                RESONANCE_RETURN_SHARD_ID,
                ResonanceReturnShardItem::new,
                ResonanceReturnShardItem::applyProperties
        );

        RegisteredExplorationTools result = new RegisteredExplorationTools(
                obelisk,
                obeliskItem,
                compass,
                returnShard
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered holders, or {@code null} if not yet wired. */
    public static RegisteredExplorationTools getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredExplorationTools(
            DeferredBlock<ObsidianResonanceObeliskBlock> obsidianResonanceObelisk,
            DeferredItem<BlockItem> obsidianResonanceObeliskItem,
            DeferredItem<AbyssalStructureCompassItem> abyssalStructureCompass,
            DeferredItem<ResonanceReturnShardItem> resonanceReturnShard
    ) {
        public List<DeferredBlock<?>> blocksAsList() {
            return List.of(obsidianResonanceObelisk);
        }

        public List<DeferredItem<?>> itemsAsList() {
            return List.of(abyssalStructureCompass, obsidianResonanceObeliskItem, resonanceReturnShard);
        }
    }

    private static BlockBehaviour.Properties obeliskProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_PURPLE)
                .strength(6.0F, 36.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> ObsidianResonanceObeliskBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.AMETHYST_CLUSTER)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }
}
