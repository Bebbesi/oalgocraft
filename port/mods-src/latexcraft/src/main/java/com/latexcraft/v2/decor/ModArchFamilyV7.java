package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.arch.ModArchExpansionV2;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockSetType;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Wave {@code v1.0.65} registry for **12 Matching Architectural Family Pieces** and
 * matching {@link BlockItem}s:
 *
 * <ol>
 *   <li>{@code latexcraft:gilded_obsidian_stairs} — Gilded carved obsidian ashlar stairs</li>
 *   <li>{@code latexcraft:gilded_obsidian_slab} — Gilded carved obsidian ashlar slab</li>
 *   <li>{@code latexcraft:gilded_obsidian_wall} — Gilded carved obsidian palace wall</li>
 *   <li>{@code latexcraft:gilded_obsidian_door} — Ornate gilded obsidian &amp; rose-crystal palace door</li>
 *   <li>{@code latexcraft:gilded_obsidian_trapdoor} — Filigree gilded obsidian vault trapdoor</li>
 *   <li>{@code latexcraft:velvet_obsidian_stairs} — Plum-velvet inlaid obsidian stairs</li>
 *   <li>{@code latexcraft:velvet_obsidian_slab} — Plum-velvet inlaid obsidian slab</li>
 *   <li>{@code latexcraft:amethyst_crystal_stairs} — Faceted amethyst crystal masonry stairs</li>
 *   <li>{@code latexcraft:amethyst_crystal_slab} — Faceted amethyst crystal masonry slab</li>
 *   <li>{@code latexcraft:amethyst_crystal_wall} — Faceted amethyst crystal balustrade wall</li>
 *   <li>{@code latexcraft:chrome_airlock_door} — Pressurized brushed-chrome containment airlock door</li>
 *   <li>{@code latexcraft:bioluminescent_hanging_lantern} — Sculpted 3D hanging/standing bioluminescent lantern (light 15)</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero client imports): call
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap without
 * editing shared registry files.
 */
public final class ModArchFamilyV7 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String GILDED_OBSIDIAN_STAIRS_ID = "gilded_obsidian_stairs";
    public static final String GILDED_OBSIDIAN_SLAB_ID = "gilded_obsidian_slab";
    public static final String GILDED_OBSIDIAN_WALL_ID = "gilded_obsidian_wall";
    public static final String GILDED_OBSIDIAN_DOOR_ID = "gilded_obsidian_door";
    public static final String GILDED_OBSIDIAN_TRAPDOOR_ID = "gilded_obsidian_trapdoor";
    public static final String VELVET_OBSIDIAN_STAIRS_ID = "velvet_obsidian_stairs";
    public static final String VELVET_OBSIDIAN_SLAB_ID = "velvet_obsidian_slab";
    public static final String AMETHYST_CRYSTAL_STAIRS_ID = "amethyst_crystal_stairs";
    public static final String AMETHYST_CRYSTAL_SLAB_ID = "amethyst_crystal_slab";
    public static final String AMETHYST_CRYSTAL_WALL_ID = "amethyst_crystal_wall";
    public static final String CHROME_AIRLOCK_DOOR_ID = "chrome_airlock_door";
    public static final String BIOLUMINESCENT_HANGING_LANTERN_ID = "bioluminescent_hanging_lantern";

    /** Canonical ordered list of all 12 Wave v1.0.65 Architectural Family block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            GILDED_OBSIDIAN_STAIRS_ID,
            GILDED_OBSIDIAN_SLAB_ID,
            GILDED_OBSIDIAN_WALL_ID,
            GILDED_OBSIDIAN_DOOR_ID,
            GILDED_OBSIDIAN_TRAPDOOR_ID,
            VELVET_OBSIDIAN_STAIRS_ID,
            VELVET_OBSIDIAN_SLAB_ID,
            AMETHYST_CRYSTAL_STAIRS_ID,
            AMETHYST_CRYSTAL_SLAB_ID,
            AMETHYST_CRYSTAL_WALL_ID,
            CHROME_AIRLOCK_DOOR_ID,
            BIOLUMINESCENT_HANGING_LANTERN_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    public static final List<String> STAIRS_IDS = List.of(
            GILDED_OBSIDIAN_STAIRS_ID,
            VELVET_OBSIDIAN_STAIRS_ID,
            AMETHYST_CRYSTAL_STAIRS_ID
    );

    public static final List<String> SLAB_IDS = List.of(
            GILDED_OBSIDIAN_SLAB_ID,
            VELVET_OBSIDIAN_SLAB_ID,
            AMETHYST_CRYSTAL_SLAB_ID
    );

    public static final List<String> WALL_IDS = List.of(
            GILDED_OBSIDIAN_WALL_ID,
            AMETHYST_CRYSTAL_WALL_ID
    );

    public static final List<String> DOOR_IDS = List.of(
            GILDED_OBSIDIAN_DOOR_ID,
            CHROME_AIRLOCK_DOOR_ID
    );

    public static final List<String> TRAPDOOR_IDS = List.of(
            GILDED_OBSIDIAN_TRAPDOOR_ID
    );

    public static final int BIOLUMINESCENT_LANTERN_LIGHT = BioluminescentHangingLanternBlock.LIGHT_LEVEL;

    public static final Map<String, Integer> LIGHT_LEVELS = Map.ofEntries(
            Map.entry(GILDED_OBSIDIAN_STAIRS_ID, 0),
            Map.entry(GILDED_OBSIDIAN_SLAB_ID, 0),
            Map.entry(GILDED_OBSIDIAN_WALL_ID, 0),
            Map.entry(GILDED_OBSIDIAN_DOOR_ID, 0),
            Map.entry(GILDED_OBSIDIAN_TRAPDOOR_ID, 0),
            Map.entry(VELVET_OBSIDIAN_STAIRS_ID, 0),
            Map.entry(VELVET_OBSIDIAN_SLAB_ID, 0),
            Map.entry(AMETHYST_CRYSTAL_STAIRS_ID, 0),
            Map.entry(AMETHYST_CRYSTAL_SLAB_ID, 0),
            Map.entry(AMETHYST_CRYSTAL_WALL_ID, 0),
            Map.entry(CHROME_AIRLOCK_DOOR_ID, 0),
            Map.entry(BIOLUMINESCENT_HANGING_LANTERN_ID, BIOLUMINESCENT_LANTERN_LIGHT)
    );

    /** Ornate gilded obsidian palace door/trapdoor set (hand + redstone operable, blast-resistant). */
    public static final BlockSetType GILDED_OBSIDIAN_BLOCK_SET = new BlockSetType(
            true,
            false,
            false,
            BlockSetType.PressurePlateSensitivity.MOBS,
            BlockSoundSets.NETHERITE_BLOCK,
            SoundEvents.COPPER_DOOR_CLOSE,
            SoundEvents.COPPER_DOOR_OPEN,
            SoundEvents.COPPER_TRAPDOOR_CLOSE,
            SoundEvents.COPPER_TRAPDOOR_OPEN,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_OFF,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_ON,
            SoundEvents.STONE_BUTTON_CLICK_OFF,
            SoundEvents.STONE_BUTTON_CLICK_ON
    );

    /** Pressurized brushed-chrome airlock door set (hand + redstone operable, heavy metallic seal). */
    public static final BlockSetType CHROME_AIRLOCK_BLOCK_SET = new BlockSetType(
            true,
            false,
            false,
            BlockSetType.PressurePlateSensitivity.MOBS,
            BlockSoundSets.IRON,
            SoundEvents.IRON_DOOR_CLOSE,
            SoundEvents.IRON_DOOR_OPEN,
            SoundEvents.IRON_TRAPDOOR_CLOSE,
            SoundEvents.IRON_TRAPDOOR_OPEN,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_OFF,
            SoundEvents.METAL_PRESSURE_PLATE_CLICK_ON,
            SoundEvents.STONE_BUTTON_CLICK_OFF,
            SoundEvents.STONE_BUTTON_CLICK_ON
    );

    private static volatile RegisteredArchFamilyV7 registered;

    private ModArchFamilyV7() {}

    /**
     * Registers all 12 Wave v1.0.65 Architectural Family blocks and matching {@link BlockItem}s
     * into caller-supplied DeferredRegisters and caches the resulting holder bundle.
     */
    public static RegisteredArchFamilyV7 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<StairBlock> gildedObsidianStairs = blocks.registerBlock(
                GILDED_OBSIDIAN_STAIRS_ID,
                props -> new StairBlock(gildedObsidianBaseState(), props),
                ModArchFamilyV7::gildedObsidianProps
        );
        DeferredBlock<SlabBlock> gildedObsidianSlab = blocks.registerBlock(
                GILDED_OBSIDIAN_SLAB_ID,
                SlabBlock::new,
                ModArchFamilyV7::gildedObsidianProps
        );
        DeferredBlock<WallBlock> gildedObsidianWall = blocks.registerBlock(
                GILDED_OBSIDIAN_WALL_ID,
                WallBlock::new,
                ModArchFamilyV7::gildedObsidianProps
        );
        DeferredBlock<DoorBlock> gildedObsidianDoor = blocks.registerBlock(
                GILDED_OBSIDIAN_DOOR_ID,
                props -> nonOccludingDoor(GILDED_OBSIDIAN_BLOCK_SET, props),
                () -> gildedObsidianProps().noOcclusion().pushReaction(PushReaction.POPPED)
        );
        DeferredBlock<TrapDoorBlock> gildedObsidianTrapdoor = blocks.registerBlock(
                GILDED_OBSIDIAN_TRAPDOOR_ID,
                props -> nonOccludingTrapDoor(GILDED_OBSIDIAN_BLOCK_SET, props),
                () -> gildedObsidianProps().noOcclusion().isValidSpawn((s, l, p, t) -> false)
        );

        DeferredBlock<StairBlock> velvetObsidianStairs = blocks.registerBlock(
                VELVET_OBSIDIAN_STAIRS_ID,
                props -> new StairBlock(velvetObsidianBaseState(), props),
                ModArchFamilyV7::velvetObsidianProps
        );
        DeferredBlock<SlabBlock> velvetObsidianSlab = blocks.registerBlock(
                VELVET_OBSIDIAN_SLAB_ID,
                SlabBlock::new,
                ModArchFamilyV7::velvetObsidianProps
        );

        DeferredBlock<StairBlock> amethystCrystalStairs = blocks.registerBlock(
                AMETHYST_CRYSTAL_STAIRS_ID,
                props -> new StairBlock(amethystCrystalBaseState(), props),
                ModArchFamilyV7::amethystCrystalProps
        );
        DeferredBlock<SlabBlock> amethystCrystalSlab = blocks.registerBlock(
                AMETHYST_CRYSTAL_SLAB_ID,
                SlabBlock::new,
                ModArchFamilyV7::amethystCrystalProps
        );
        DeferredBlock<WallBlock> amethystCrystalWall = blocks.registerBlock(
                AMETHYST_CRYSTAL_WALL_ID,
                WallBlock::new,
                ModArchFamilyV7::amethystCrystalProps
        );

        DeferredBlock<DoorBlock> chromeAirlockDoor = blocks.registerBlock(
                CHROME_AIRLOCK_DOOR_ID,
                props -> nonOccludingDoor(CHROME_AIRLOCK_BLOCK_SET, props),
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.METAL)
                        .strength(5.5F, 32.0F)
                        .requiresCorrectToolForDrops()
                        .sound(BlockSoundSets.IRON)
                        .noOcclusion()
                        .pushReaction(PushReaction.POPPED)
        );

        DeferredBlock<BioluminescentHangingLanternBlock> bioluminescentHangingLantern = blocks.registerBlock(
                BIOLUMINESCENT_HANGING_LANTERN_ID,
                BioluminescentHangingLanternBlock::new,
                () -> BlockBehaviour.Properties.of()
                        .mapColor(MapColor.COLOR_CYAN)
                        .strength(2.8F, 12.0F)
                        .sound(BlockSoundSets.LANTERN)
                        .noOcclusion()
                        .lightLevel(state -> BIOLUMINESCENT_LANTERN_LIGHT)
                        .pushReaction(PushReaction.POPPED)
        );

        DeferredItem<BlockItem> gildedObsidianStairsItem = items.registerSimpleBlockItem(gildedObsidianStairs);
        DeferredItem<BlockItem> gildedObsidianSlabItem = items.registerSimpleBlockItem(gildedObsidianSlab);
        DeferredItem<BlockItem> gildedObsidianWallItem = items.registerSimpleBlockItem(gildedObsidianWall);
        DeferredItem<BlockItem> gildedObsidianDoorItem = items.registerSimpleBlockItem(gildedObsidianDoor);
        DeferredItem<BlockItem> gildedObsidianTrapdoorItem = items.registerSimpleBlockItem(gildedObsidianTrapdoor);
        DeferredItem<BlockItem> velvetObsidianStairsItem = items.registerSimpleBlockItem(velvetObsidianStairs);
        DeferredItem<BlockItem> velvetObsidianSlabItem = items.registerSimpleBlockItem(velvetObsidianSlab);
        DeferredItem<BlockItem> amethystCrystalStairsItem = items.registerSimpleBlockItem(amethystCrystalStairs);
        DeferredItem<BlockItem> amethystCrystalSlabItem = items.registerSimpleBlockItem(amethystCrystalSlab);
        DeferredItem<BlockItem> amethystCrystalWallItem = items.registerSimpleBlockItem(amethystCrystalWall);
        DeferredItem<BlockItem> chromeAirlockDoorItem = items.registerSimpleBlockItem(chromeAirlockDoor);
        DeferredItem<BlockItem> bioluminescentHangingLanternItem = items.registerSimpleBlockItem(bioluminescentHangingLantern);

        RegisteredArchFamilyV7 bundle = new RegisteredArchFamilyV7(
                gildedObsidianStairs,
                gildedObsidianSlab,
                gildedObsidianWall,
                gildedObsidianDoor,
                gildedObsidianTrapdoor,
                velvetObsidianStairs,
                velvetObsidianSlab,
                amethystCrystalStairs,
                amethystCrystalSlab,
                amethystCrystalWall,
                chromeAirlockDoor,
                bioluminescentHangingLantern,
                gildedObsidianStairsItem,
                gildedObsidianSlabItem,
                gildedObsidianWallItem,
                gildedObsidianDoorItem,
                gildedObsidianTrapdoorItem,
                velvetObsidianStairsItem,
                velvetObsidianSlabItem,
                amethystCrystalStairsItem,
                amethystCrystalSlabItem,
                amethystCrystalWallItem,
                chromeAirlockDoorItem,
                bioluminescentHangingLanternItem
        );
        registered = bundle;
        return bundle;
    }

    public static @Nullable RegisteredArchFamilyV7 getRegistered() {
        return registered;
    }

    private static BlockState gildedObsidianBaseState() {
        ModGrandArchV5.RegisteredGrandArchV5 v5 = ModGrandArchV5.getRegistered();
        if (v5 != null && v5.gildedObsidianBricks().isBound()) {
            return v5.gildedObsidianBricks().get().defaultBlockState();
        }
        return Blocks.OBSIDIAN.defaultBlockState();
    }

    private static BlockState velvetObsidianBaseState() {
        if (ModArchExpansionV2.QUILTED_OBSIDIAN_LATEX.isBound()) {
            return ModArchExpansionV2.QUILTED_OBSIDIAN_LATEX.get().defaultBlockState();
        }
        return Blocks.OBSIDIAN.defaultBlockState();
    }

    private static BlockState amethystCrystalBaseState() {
        if (ModArchExpansionV2.AMETHYST_LATEX_PANEL.isBound()) {
            return ModArchExpansionV2.AMETHYST_LATEX_PANEL.get().defaultBlockState();
        }
        return Blocks.AMETHYST_BLOCK.defaultBlockState();
    }

    private static BlockBehaviour.Properties gildedObsidianProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_BLACK)
                .strength(6.0F, 48.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.NETHERITE_BLOCK);
    }

    private static BlockBehaviour.Properties velvetObsidianProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_PURPLE)
                .strength(4.0F, 24.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.DEEPSLATE_BRICKS);
    }

    private static BlockBehaviour.Properties amethystCrystalProps() {
        return BlockBehaviour.Properties.of()
                .mapColor(MapColor.COLOR_PURPLE)
                .strength(3.8F, 18.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.AMETHYST_BLOCK);
    }

    private static DoorBlock nonOccludingDoor(BlockSetType blockSet, BlockBehaviour.Properties properties) {
        return new DoorBlock(blockSet, properties) {
            @Override
            protected VoxelShape getOcclusionShape(BlockState state) {
                return Shapes.empty();
            }

            @Override
            protected boolean useShapeForLightOcclusion(BlockState state) {
                return false;
            }
        };
    }

    private static TrapDoorBlock nonOccludingTrapDoor(BlockSetType blockSet, BlockBehaviour.Properties properties) {
        return new TrapDoorBlock(blockSet, properties) {
            @Override
            protected VoxelShape getOcclusionShape(BlockState state) {
                return Shapes.empty();
            }

            @Override
            protected boolean useShapeForLightOcclusion(BlockState state) {
                return false;
            }
        };
    }

    /** Holder bundle for all 12 Wave v1.0.65 Architectural Family blocks and BlockItems. */
    public record RegisteredArchFamilyV7(
            DeferredBlock<StairBlock> gildedObsidianStairs,
            DeferredBlock<SlabBlock> gildedObsidianSlab,
            DeferredBlock<WallBlock> gildedObsidianWall,
            DeferredBlock<DoorBlock> gildedObsidianDoor,
            DeferredBlock<TrapDoorBlock> gildedObsidianTrapdoor,
            DeferredBlock<StairBlock> velvetObsidianStairs,
            DeferredBlock<SlabBlock> velvetObsidianSlab,
            DeferredBlock<StairBlock> amethystCrystalStairs,
            DeferredBlock<SlabBlock> amethystCrystalSlab,
            DeferredBlock<WallBlock> amethystCrystalWall,
            DeferredBlock<DoorBlock> chromeAirlockDoor,
            DeferredBlock<BioluminescentHangingLanternBlock> bioluminescentHangingLantern,
            DeferredItem<BlockItem> gildedObsidianStairsItem,
            DeferredItem<BlockItem> gildedObsidianSlabItem,
            DeferredItem<BlockItem> gildedObsidianWallItem,
            DeferredItem<BlockItem> gildedObsidianDoorItem,
            DeferredItem<BlockItem> gildedObsidianTrapdoorItem,
            DeferredItem<BlockItem> velvetObsidianStairsItem,
            DeferredItem<BlockItem> velvetObsidianSlabItem,
            DeferredItem<BlockItem> amethystCrystalStairsItem,
            DeferredItem<BlockItem> amethystCrystalSlabItem,
            DeferredItem<BlockItem> amethystCrystalWallItem,
            DeferredItem<BlockItem> chromeAirlockDoorItem,
            DeferredItem<BlockItem> bioluminescentHangingLanternItem
    ) {
        public List<DeferredBlock<? extends Block>> allBlocks() {
            return List.of(
                    gildedObsidianStairs,
                    gildedObsidianSlab,
                    gildedObsidianWall,
                    gildedObsidianDoor,
                    gildedObsidianTrapdoor,
                    velvetObsidianStairs,
                    velvetObsidianSlab,
                    amethystCrystalStairs,
                    amethystCrystalSlab,
                    amethystCrystalWall,
                    chromeAirlockDoor,
                    bioluminescentHangingLantern
            );
        }

        public List<DeferredItem<BlockItem>> allItems() {
            return List.of(
                    gildedObsidianStairsItem,
                    gildedObsidianSlabItem,
                    gildedObsidianWallItem,
                    gildedObsidianDoorItem,
                    gildedObsidianTrapdoorItem,
                    velvetObsidianStairsItem,
                    velvetObsidianSlabItem,
                    amethystCrystalStairsItem,
                    amethystCrystalSlabItem,
                    amethystCrystalWallItem,
                    chromeAirlockDoorItem,
                    bioluminescentHangingLanternItem
            );
        }
    }
}
