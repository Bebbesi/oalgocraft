package com.latexcraft.v2.dimension;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.nature.ExoticLatexPlantBlock;
import com.latexcraft.v2.nature.GooReedBlock;
import com.latexcraft.v2.prison.VulcanizedPortalFrameBlock;
import com.mojang.brigadier.CommandDispatcher;
import com.mojang.brigadier.context.CommandContext;
import com.mojang.brigadier.exceptions.CommandSyntaxException;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.permissions.PermissionCheck;
import net.minecraft.server.permissions.Permissions;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.level.portal.TeleportTransition;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.RegisterCommandsEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Latex Dimension keys, portal block registration, ignition hook wiring, and optional operator
 * {@code /latexdim} helper command for LatexCraft v2.0.
 *
 * <p>Hooked into mod initialization by {@code w5-int-registries}:
 * <ul>
 *   <li>Call {@link #init()} during {@code ModRegistries.registerAll(modEventBus)}.</li>
 *   <li>Call {@link #registerGameEvents(IEventBus)} on {@link NeoForge#EVENT_BUS} (idempotent).</li>
 * </ul>
 */
public final class ModDimensionV2 {

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    /** Canonical {@link Level} key for {@code latexcraft:latex_dimension}. */
    public static final ResourceKey<Level> LATEX_DIMENSION_KEY =
            ResourceKey.create(Registries.DIMENSION, ModIdsV2.id(ModIdsV2.LATEX_DIMENSION));

    /** Canonical {@link DimensionType} key for {@code latexcraft:latex_dimension}. */
    public static final ResourceKey<DimensionType> LATEX_DIMENSION_TYPE_KEY =
            ResourceKey.create(Registries.DIMENSION_TYPE, ModIdsV2.id(ModIdsV2.LATEX_DIMENSION));

    // -------------------------------------------------------------------------
    // Canonical Biome IDs & ResourceKeys (6 Surreal Multi-Biomes)
    // -------------------------------------------------------------------------

    public static final String VELVET_RUBBER_FOREST_ID = "velvet_rubber_forest";
    public static final String CRIMSON_RESIN_GROTTOS_ID = "crimson_resin_grottos";
    public static final String METALLIC_CANOPY_GLADES_ID = "metallic_canopy_glades";

    public static final List<String> ALL_BIOME_IDS = List.of(
            VELVET_RUBBER_FOREST_ID,
            ModIdsV2.LATEX_BASIN,
            ModIdsV2.RUBBER_WASTES,
            CRIMSON_RESIN_GROTTOS_ID,
            METALLIC_CANOPY_GLADES_ID,
            ModIdsV2.CONTAINMENT_CITADEL_GROUNDS
    );

    public static final ResourceKey<Biome> VELVET_RUBBER_FOREST_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id(VELVET_RUBBER_FOREST_ID));
    public static final ResourceKey<Biome> LATEX_BASIN_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id(ModIdsV2.LATEX_BASIN));
    public static final ResourceKey<Biome> RUBBER_WASTES_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id(ModIdsV2.RUBBER_WASTES));
    public static final ResourceKey<Biome> CRIMSON_RESIN_GROTTOS_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id(CRIMSON_RESIN_GROTTOS_ID));
    public static final ResourceKey<Biome> METALLIC_CANOPY_GLADES_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id(METALLIC_CANOPY_GLADES_ID));
    public static final ResourceKey<Biome> CONTAINMENT_CITADEL_GROUNDS_KEY =
            ResourceKey.create(Registries.BIOME, ModIdsV2.id(ModIdsV2.CONTAINMENT_CITADEL_GROUNDS));

    // -------------------------------------------------------------------------
    // Wave 1 Surreal Terrain Block IDs (4 New Seamless Strata/Turf Blocks)
    // -------------------------------------------------------------------------

    public static final String GLOSSY_OBSIDIAN_TURF_ID = "glossy_obsidian_turf";
    public static final String CRIMSON_RESIN_STONE_ID = "crimson_resin_stone";
    public static final String VULCANIZED_BASALT_ID = "vulcanized_basalt";
    public static final String METALLIC_RUBBER_SHALE_ID = "metallic_rubber_shale";

    public static final List<String> NEW_TERRAIN_BLOCK_IDS = List.of(
            GLOSSY_OBSIDIAN_TURF_ID,
            CRIMSON_RESIN_STONE_ID,
            VULCANIZED_BASALT_ID,
            METALLIC_RUBBER_SHALE_ID
    );

    /** Canonical ignition item IDs accepted on {@code vulcanized_portal_frame}. */
    public static final List<String> IGNITION_ITEM_IDS = List.of(
            "minecraft:flint_and_steel",
            "minecraft:fire_charge",
            ModIdsV2.full(ModIdsV2.BLACK_LIQUID_LATEX_BUCKET),
            ModIdsV2.full(ModIdsV2.PROCESSED_LATEX_ORB)
    );

    /** Swirling obsidian-cyan portal membrane block ({@code latexcraft:latex_portal}). */
    public static final DeferredBlock<LatexPortalBlock> LATEX_PORTAL =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_PORTAL,
                    LatexPortalBlock::new,
                    () -> BlockBehaviour.Properties.of()
                            .noCollision()
                            .randomTicks()
                            .strength(-1.0F)
                            .sound(BlockSoundSets.GLASS)
                            .lightLevel(state -> 12)
                            .pushReaction(PushReaction.IMMOVEABLE)
                            .noLootTable()
            );

    // -------------------------------------------------------------------------
    // Latex Dimension Terrain Cubes (5)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> DIM_RUBBER_GRASS =
            BLOCKS.registerBlock(
                    ModIdsV2.DIM_RUBBER_GRASS,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(0.9F, 2.0F)
                            .sound(BlockSoundSets.GRASS)
            );

    public static final DeferredBlock<Block> LATEX_BASIN_MUD =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_BASIN_MUD,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(0.8F, 1.5F)
                            .speedFactor(0.85F)
                            .sound(BlockSoundSets.MUD)
            );

    public static final DeferredBlock<Block> VULCANIZED_COBBLE =
            BLOCKS.registerBlock(
                    ModIdsV2.VULCANIZED_COBBLE,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(3.0F, 9.0F)
                            .requiresCorrectToolForDrops()
                            .sound(BlockSoundSets.DEEPSLATE)
            );

    public static final DeferredBlock<Block> RUBBER_WASTE_ROCK =
            BLOCKS.registerBlock(
                    ModIdsV2.RUBBER_WASTE_ROCK,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.DEEPSLATE)
                            .strength(2.5F, 7.0F)
                            .requiresCorrectToolForDrops()
                            .sound(BlockSoundSets.DEEPSLATE)
            );

    public static final DeferredBlock<Block> CITADEL_SLATE_BLOCK =
            BLOCKS.registerBlock(
                    ModIdsV2.CITADEL_SLATE_BLOCK,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.DEEPSLATE)
                            .strength(4.5F, 14.0F)
                            .requiresCorrectToolForDrops()
                            .sound(BlockSoundSets.DEEPSLATE_BRICKS)
            );

    // -------------------------------------------------------------------------
    // Surreal Multi-Biome Terrain Strata & Turf Cubes (4 New)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> GLOSSY_OBSIDIAN_TURF =
            BLOCKS.registerBlock(
                    GLOSSY_OBSIDIAN_TURF_ID,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_PURPLE)
                            .strength(0.95F, 2.2F)
                            .sound(BlockSoundSets.GRASS)
            );

    public static final DeferredBlock<Block> CRIMSON_RESIN_STONE =
            BLOCKS.registerBlock(
                    CRIMSON_RESIN_STONE_ID,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.CRIMSON_NYLIUM)
                            .strength(2.8F, 8.0F)
                            .requiresCorrectToolForDrops()
                            .lightLevel(state -> 3)
                            .sound(BlockSoundSets.DEEPSLATE)
            );

    public static final DeferredBlock<Block> VULCANIZED_BASALT =
            BLOCKS.registerBlock(
                    VULCANIZED_BASALT_ID,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(3.4F, 10.5F)
                            .requiresCorrectToolForDrops()
                            .sound(BlockSoundSets.BASALT)
            );

    public static final DeferredBlock<Block> METALLIC_RUBBER_SHALE =
            BLOCKS.registerBlock(
                    METALLIC_RUBBER_SHALE_ID,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.METAL)
                            .strength(3.2F, 9.5F)
                            .requiresCorrectToolForDrops()
                            .sound(BlockSoundSets.DEEPSLATE)
            );

    private static final VoxelShape LATEX_BULB_SHAPE = Block.box(2.5, 0.0, 2.5, 13.5, 14.2, 13.5);
    private static final VoxelShape RUBBER_FERN_SHAPE = Block.box(1.0, 0.0, 1.0, 15.0, 11.0, 15.0);
    private static final VoxelShape BLACK_MUSHROOM_SHAPE = Block.box(2.0, 0.0, 2.0, 14.0, 15.4, 14.0);

    // -------------------------------------------------------------------------
    // Latex Dimension Flora & 3D Props (6)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<Block> GOO_REED =
            BLOCKS.registerBlock(
                    ModIdsV2.GOO_REED,
                    GooReedBlock::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_CYAN)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .pushReaction(PushReaction.POPPED)
                            .sound(BlockSoundSets.GRASS)
            );

    public static final DeferredBlock<Block> LATEX_BULB_PLANT =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_BULB_PLANT,
                    props -> new ExoticLatexPlantBlock(LATEX_BULB_SHAPE, 0, props),
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_CYAN)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .lightLevel(state -> 8)
                            .pushReaction(PushReaction.POPPED)
                            .sound(BlockSoundSets.GRASS)
            );

    public static final DeferredBlock<Block> RUBBER_FERN =
            BLOCKS.registerBlock(
                    ModIdsV2.RUBBER_FERN,
                    props -> new ExoticLatexPlantBlock(RUBBER_FERN_SHAPE, 0, true, props),
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_BLACK)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .pushReaction(PushReaction.POPPED)
                            .sound(BlockSoundSets.GRASS)
            );

    public static final DeferredBlock<Block> BLACK_LATEX_MUSHROOM =
            BLOCKS.registerBlock(
                    ModIdsV2.BLACK_LATEX_MUSHROOM,
                    props -> new ExoticLatexPlantBlock(BLACK_MUSHROOM_SHAPE, 0, true, props),
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_PURPLE)
                            .noCollision()
                            .noOcclusion()
                            .instabreak()
                            .lightLevel(state -> 3)
                            .pushReaction(PushReaction.POPPED)
                            .sound(BlockSoundSets.FUNGUS)
            );

    public static final DeferredBlock<Block> OBSIDIAN_LATEX_CRYSTAL =
            BLOCKS.registerBlock(
                    ModIdsV2.OBSIDIAN_LATEX_CRYSTAL,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_PURPLE)
                            .strength(3.5F, 10.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> 9)
                            .sound(BlockSoundSets.AMETHYST_CLUSTER)
            );

    public static final DeferredBlock<Block> CONTAINMENT_SPIRE_CAP =
            BLOCKS.registerBlock(
                    ModIdsV2.CONTAINMENT_SPIRE_CAP,
                    Block::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.METAL)
                            .strength(6.0F, 20.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> 5)
                            .sound(BlockSoundSets.NETHERITE_BLOCK)
            );

    // -------------------------------------------------------------------------
    // Matching BlockItems for all 11 Placeable Dimension Blocks
    // -------------------------------------------------------------------------

    public static final DeferredItem<BlockItem> DIM_RUBBER_GRASS_ITEM =
            ITEMS.registerSimpleBlockItem(DIM_RUBBER_GRASS);
    public static final DeferredItem<BlockItem> LATEX_BASIN_MUD_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_BASIN_MUD);
    public static final DeferredItem<BlockItem> VULCANIZED_COBBLE_ITEM =
            ITEMS.registerSimpleBlockItem(VULCANIZED_COBBLE);
    public static final DeferredItem<BlockItem> RUBBER_WASTE_ROCK_ITEM =
            ITEMS.registerSimpleBlockItem(RUBBER_WASTE_ROCK);
    public static final DeferredItem<BlockItem> CITADEL_SLATE_BLOCK_ITEM =
            ITEMS.registerSimpleBlockItem(CITADEL_SLATE_BLOCK);
    public static final DeferredItem<BlockItem> GLOSSY_OBSIDIAN_TURF_ITEM =
            ITEMS.registerSimpleBlockItem(GLOSSY_OBSIDIAN_TURF);
    public static final DeferredItem<BlockItem> CRIMSON_RESIN_STONE_ITEM =
            ITEMS.registerSimpleBlockItem(CRIMSON_RESIN_STONE);
    public static final DeferredItem<BlockItem> VULCANIZED_BASALT_ITEM =
            ITEMS.registerSimpleBlockItem(VULCANIZED_BASALT);
    public static final DeferredItem<BlockItem> METALLIC_RUBBER_SHALE_ITEM =
            ITEMS.registerSimpleBlockItem(METALLIC_RUBBER_SHALE);
    public static final DeferredItem<BlockItem> GOO_REED_ITEM =
            ITEMS.registerSimpleBlockItem(GOO_REED);
    public static final DeferredItem<BlockItem> LATEX_BULB_PLANT_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_BULB_PLANT);
    public static final DeferredItem<BlockItem> RUBBER_FERN_ITEM =
            ITEMS.registerSimpleBlockItem(RUBBER_FERN);
    public static final DeferredItem<BlockItem> BLACK_LATEX_MUSHROOM_ITEM =
            ITEMS.registerSimpleBlockItem(BLACK_LATEX_MUSHROOM);
    public static final DeferredItem<BlockItem> OBSIDIAN_LATEX_CRYSTAL_ITEM =
            ITEMS.registerSimpleBlockItem(OBSIDIAN_LATEX_CRYSTAL);
    public static final DeferredItem<BlockItem> CONTAINMENT_SPIRE_CAP_ITEM =
            ITEMS.registerSimpleBlockItem(CONTAINMENT_SPIRE_CAP);

    private static final AtomicBoolean GAME_EVENTS_REGISTERED = new AtomicBoolean(false);

    private ModDimensionV2() {}

    /**
     * Ensures static registration of {@link #LATEX_PORTAL} and binds {@link LatexPortalBlock}'s
     * rectangular frame detector onto {@link VulcanizedPortalFrameBlock}.
     */
    public static void init() {
        VulcanizedPortalFrameBlock.setPortalIgnitionHandler(LatexPortalBlock::tryIgnitePortal);
    }

    /** Registers all v2 dimension block/item DeferredRegisters and binds portal ignition. */
    public static void register(IEventBus modEventBus) {
        init();
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    /**
     * Registers optional operator {@code /latexdim} helper command on {@link NeoForge#EVENT_BUS}.
     * Idempotent and dedicated-server safe.
     */
    public static void registerGameEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !GAME_EVENTS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        gameEventBus.addListener(ModDimensionV2::onRegisterCommands);
    }

    private static void onRegisterCommands(RegisterCommandsEvent event) {
        registerCommands(event.getDispatcher());
    }

    /**
     * Registers {@code /latexdim} onto {@code dispatcher} using MC 26.4's
     * {@link Commands#hasPermission(PermissionCheck)} ({@code PermissionProviderCheck}) so
     * {@code CommandBox.convertNodePermissionCheck} accepts the command tree cleanly.
     */
    public static void registerCommands(CommandDispatcher<CommandSourceStack> dispatcher) {
        dispatcher.register(
                Commands.literal("latexdim")
                        .requires(Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER)))
                        .executes(ModDimensionV2::executeLatexDimTeleport)
        );
    }

    private static int executeLatexDimTeleport(CommandContext<CommandSourceStack> ctx) throws CommandSyntaxException {
        ServerPlayer player = ctx.getSource().getPlayerOrException();
        ServerLevel sourceLevel = player.level();
        TeleportTransition transition = LatexPortalBlock.createSafeTransition(
                sourceLevel,
                player,
                player.blockPosition(),
                Direction.Axis.X
        );
        if (transition == null) {
            ctx.getSource().sendFailure(Component.literal(
                    "Target dimension is not loaded (" + LATEX_DIMENSION_KEY.identifier() + ")."
            ));
            return 0;
        }

        player.teleport(transition);
        String destName = transition.newLevel().dimension().equals(LATEX_DIMENSION_KEY)
                ? "Latex Dimension"
                : "Overworld";
        ctx.getSource().sendSuccess(
                () -> Component.literal("Teleported safely to " + destName + ".")
                        .withStyle(ChatFormatting.AQUA),
                true
        );
        return 1;
    }
}
