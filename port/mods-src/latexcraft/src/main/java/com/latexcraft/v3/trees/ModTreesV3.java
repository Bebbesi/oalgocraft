package com.latexcraft.v3.trees;

import com.latexcraft.ModIds;
import java.util.ArrayList;
import java.util.Collections;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.DoorBlock;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.RotatedPillarBlock;
import net.minecraft.world.level.block.SlabBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.TrapDoorBlock;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockSetType;
import net.minecraft.world.level.levelgen.feature.foliageplacers.FoliagePlacerType;
import net.minecraft.world.level.levelgen.feature.rootplacers.RootPlacerType;
import net.minecraft.world.level.levelgen.feature.treedecorators.TreeDecoratorType;
import net.minecraft.world.level.levelgen.feature.trunkplacers.TrunkPlacerType;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Master V3 Tree &amp; Wood Set Registry ({@code com.latexcraft.v3.trees}) registering:
 * <ul>
 *   <li><b>10 Distinct LatexCraft Tree Species</b> ({@link TreeSpeciesV3}), each with a full
 *       13-block set (log, stripped log, wood, stripped wood, planks, stairs, slab, fence,
 *       fence gate, door, trapdoor, leaves, sapling = 130 blocks + 130 BlockItems).</li>
 *   <li><b>3 Organic Tree Attachment Blocks</b> ({@code banyan_rubber_aerial_root},
 *       {@code weeping_white_latex_vine}, {@code tendril_mangrove_roots} = 3 blocks + 3 BlockItems).</li>
 *   <li><b>4 Custom MC 26.4 Tree Placers</b> ({@code v3_buttress_hollow_trunk},
 *       {@code v3_cascading_canopy_foliage}, {@code v3_stilt_arch_root},
 *       {@code v3_canopy_vine_sap_decorator}) powering <b>40 distinct morphological worldgen
 *       variations</b> ({@code v3_tree_*}, 4 per species).</li>
 * </ul>
 *
 * <p>100% dedicated-server safe (zero client rendering imports).
 * Wired automatically by {@code ModV3Bootstrap} via {@link #register(IEventBus)}.
 */
public final class ModTreesV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String BANYAN_RUBBER_AERIAL_ROOT_ID = "banyan_rubber_aerial_root";
    public static final String WEEPING_WHITE_LATEX_VINE_ID = "weeping_white_latex_vine";
    public static final String TENDRIL_MANGROVE_ROOTS_ID = "tendril_mangrove_roots";

    public static final List<String> EXTRA_ORGANIC_BLOCK_IDS = List.of(
            BANYAN_RUBBER_AERIAL_ROOT_ID,
            WEEPING_WHITE_LATEX_VINE_ID,
            TENDRIL_MANGROVE_ROOTS_ID
    );

    public static final DeferredRegister.Blocks BLOCKS = DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS = DeferredRegister.createItems(MOD_ID);

    public static final DeferredRegister<TrunkPlacerType<?>> TRUNK_PLACERS =
            DeferredRegister.create(Registries.TRUNK_PLACER_TYPE, MOD_ID);
    public static final DeferredRegister<FoliagePlacerType<?>> FOLIAGE_PLACERS =
            DeferredRegister.create(Registries.FOLIAGE_PLACER_TYPE, MOD_ID);
    public static final DeferredRegister<RootPlacerType<?>> ROOT_PLACERS =
            DeferredRegister.create(Registries.ROOT_PLACER_TYPE, MOD_ID);
    public static final DeferredRegister<TreeDecoratorType<?>> TREE_DECORATORS =
            DeferredRegister.create(Registries.TREE_DECORATOR_TYPE, MOD_ID);

    // -------------------------------------------------------------------------
    // Custom MC 26.4 Tree Placer Types (4)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<TrunkPlacerType<?>, TrunkPlacerType<ButtressHollowTrunkPlacer>> BUTTRESS_HOLLOW_TRUNK_PLACER =
            TRUNK_PLACERS.register("v3_buttress_hollow_trunk", () -> new TrunkPlacerType<>(ButtressHollowTrunkPlacer.CODEC));

    public static final DeferredHolder<FoliagePlacerType<?>, FoliagePlacerType<CascadingCanopyFoliagePlacer>> CASCADING_CANOPY_FOLIAGE_PLACER =
            FOLIAGE_PLACERS.register("v3_cascading_canopy_foliage", () -> new FoliagePlacerType<>(CascadingCanopyFoliagePlacer.CODEC));

    public static final DeferredHolder<RootPlacerType<?>, RootPlacerType<StiltArchRootPlacer>> STILT_ARCH_ROOT_PLACER =
            ROOT_PLACERS.register("v3_stilt_arch_root", () -> new RootPlacerType<>(StiltArchRootPlacer.CODEC));

    public static final DeferredHolder<TreeDecoratorType<?>, TreeDecoratorType<V3CanopyVineAndSapDecorator>> CANOPY_VINE_SAP_DECORATOR =
            TREE_DECORATORS.register("v3_canopy_vine_sap_decorator", () -> new TreeDecoratorType<>(V3CanopyVineAndSapDecorator.CODEC));

    // -------------------------------------------------------------------------
    // Organic Tree Vines & Stilt Roots (3)
    // -------------------------------------------------------------------------

    public static final DeferredBlock<V3TreeVineBlock> BANYAN_RUBBER_AERIAL_ROOT =
            BLOCKS.registerBlock(
                    BANYAN_RUBBER_AERIAL_ROOT_ID,
                    props -> new V3TreeVineBlock(0x6D9F5B, 18, props),
                    props -> props
                            .mapColor(MapColor.COLOR_BROWN)
                            .noCollision()
                            .noOcclusion()
                            .strength(0.4F)
                            .pushReaction(PushReaction.POPPED)
                            .sound(BlockSoundSets.HANGING_ROOTS)
            );

    public static final DeferredBlock<V3TreeVineBlock> WEEPING_WHITE_LATEX_VINE =
            BLOCKS.registerBlock(
                    WEEPING_WHITE_LATEX_VINE_ID,
                    props -> new V3TreeVineBlock(0xF0EDF6, 14, props),
                    props -> props
                            .mapColor(MapColor.SNOW)
                            .noCollision()
                            .noOcclusion()
                            .strength(0.35F)
                            .lightLevel(state -> 4)
                            .pushReaction(PushReaction.POPPED)
                            .sound(BlockSoundSets.WEEPING_VINES)
            );

    public static final DeferredBlock<V3MangroveRootBlock> TENDRIL_MANGROVE_ROOTS =
            BLOCKS.registerBlock(
                    TENDRIL_MANGROVE_ROOTS_ID,
                    V3MangroveRootBlock::new,
                    props -> props
                            .mapColor(MapColor.TERRACOTTA_BROWN)
                            .strength(1.1F, 2.5F)
                            .noOcclusion()
                            .sound(BlockSoundSets.MANGROVE_ROOTS)
                            .isRedstoneConductor((s, l, p) -> false)
                            .isSuffocating((s, l, p) -> false)
                            .isViewBlocking((s, l, p, a) -> false)
            );

    public static final DeferredItem<BlockItem> BANYAN_RUBBER_AERIAL_ROOT_ITEM =
            ITEMS.registerSimpleBlockItem(BANYAN_RUBBER_AERIAL_ROOT);
    public static final DeferredItem<BlockItem> WEEPING_WHITE_LATEX_VINE_ITEM =
            ITEMS.registerSimpleBlockItem(WEEPING_WHITE_LATEX_VINE);
    public static final DeferredItem<BlockItem> TENDRIL_MANGROVE_ROOTS_ITEM =
            ITEMS.registerSimpleBlockItem(TENDRIL_MANGROVE_ROOTS);

    // -------------------------------------------------------------------------
    // All 10 Tree Species Wood & Foliage Sets (130 blocks + 130 BlockItems)
    // -------------------------------------------------------------------------

    private static final Map<TreeSpeciesV3, WoodSetV3> WOOD_SETS;
    private static final List<String> ALL_REGISTERED_BLOCK_IDS;
    private static final List<String> ALL_WORLDGEN_FEATURE_IDS;

    static {
        EnumMap<TreeSpeciesV3, WoodSetV3> map = new EnumMap<>(TreeSpeciesV3.class);
        List<String> blockIds = new ArrayList<>();
        List<String> featureIds = new ArrayList<>();

        for (TreeSpeciesV3 species : TreeSpeciesV3.values()) {
            WoodSetV3 set = registerSpeciesSet(species);
            map.put(species, set);
            blockIds.addAll(species.allBlockIds());
            featureIds.addAll(species.featureIds());
        }
        blockIds.addAll(EXTRA_ORGANIC_BLOCK_IDS);

        WOOD_SETS = Collections.unmodifiableMap(map);
        ALL_REGISTERED_BLOCK_IDS = List.copyOf(blockIds);
        ALL_WORLDGEN_FEATURE_IDS = List.copyOf(featureIds);
    }

    private ModTreesV3() {}

    /** Registers all V3 tree blocks, items, and custom MC 26.4 tree placers on {@code modEventBus}. */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        TRUNK_PLACERS.register(modEventBus);
        FOLIAGE_PLACERS.register(modEventBus);
        ROOT_PLACERS.register(modEventBus);
        TREE_DECORATORS.register(modEventBus);
    }

    public static Map<TreeSpeciesV3, WoodSetV3> woodSets() {
        return WOOD_SETS;
    }

    public static WoodSetV3 woodSet(TreeSpeciesV3 species) {
        return Objects.requireNonNull(WOOD_SETS.get(species), "Unknown species: " + species);
    }

    /** Canonical list of all 133 registered V3 tree &amp; wood block/item IDs. */
    public static List<String> allRegisteredBlockIds() {
        return ALL_REGISTERED_BLOCK_IDS;
    }

    /** Canonical list of all 40 V3 tree worldgen feature IDs ({@code v3_tree_*}). */
    public static List<String> allWorldgenFeatureIds() {
        return ALL_WORLDGEN_FEATURE_IDS;
    }

    private static WoodSetV3 registerSpeciesSet(TreeSpeciesV3 sp) {
        DeferredBlock<RotatedPillarBlock> strippedLog = BLOCKS.registerBlock(
                sp.strippedLogId(),
                RotatedPillarBlock::new,
                props -> woodProps(props, sp, sp.logLightLevel())
        );

        DeferredBlock<StrippableTreeLogBlock> log = BLOCKS.registerBlock(
                sp.logId(),
                props -> new StrippableTreeLogBlock(strippedLog, props),
                props -> woodProps(props, sp, sp.logLightLevel())
        );

        DeferredBlock<RotatedPillarBlock> strippedWood = BLOCKS.registerBlock(
                sp.strippedWoodId(),
                RotatedPillarBlock::new,
                props -> woodProps(props, sp, sp.logLightLevel())
        );

        DeferredBlock<StrippableTreeLogBlock> wood = BLOCKS.registerBlock(
                sp.woodId(),
                props -> new StrippableTreeLogBlock(strippedWood, props),
                props -> woodProps(props, sp, sp.logLightLevel())
        );

        DeferredBlock<Block> planks = BLOCKS.registerBlock(
                sp.planksId(),
                Block::new,
                props -> woodProps(props, sp, Math.max(0, sp.logLightLevel() - 1))
        );

        DeferredBlock<StairBlock> stairs = BLOCKS.registerBlock(
                sp.stairsId(),
                props -> new StairBlock(planks.get().defaultBlockState(), props),
                props -> woodProps(props, sp, Math.max(0, sp.logLightLevel() - 1))
        );

        DeferredBlock<SlabBlock> slab = BLOCKS.registerBlock(
                sp.slabId(),
                SlabBlock::new,
                props -> woodProps(props, sp, Math.max(0, sp.logLightLevel() - 1))
        );

        DeferredBlock<FenceBlock> fence = BLOCKS.registerBlock(
                sp.fenceId(),
                props -> new FenceBlock(props) {
                    @Override
                    protected VoxelShape getOcclusionShape(BlockState state) {
                        return Shapes.empty();
                    }

                    @Override
                    protected boolean useShapeForLightOcclusion(BlockState state) {
                        return false;
                    }
                },
                props -> woodProps(props, sp, Math.max(0, sp.logLightLevel() - 1)).noOcclusion()
        );

        DeferredBlock<FenceGateBlock> fenceGate = BLOCKS.registerBlock(
                sp.fenceGateId(),
                props -> new FenceGateBlock(props, sp.blockSetType().doorOpen(), sp.blockSetType().doorClose()) {
                    @Override
                    protected VoxelShape getOcclusionShape(BlockState state) {
                        return Shapes.empty();
                    }

                    @Override
                    protected boolean useShapeForLightOcclusion(BlockState state) {
                        return false;
                    }
                },
                props -> woodProps(props, sp, Math.max(0, sp.logLightLevel() - 1)).noOcclusion()
        );

        DeferredBlock<DoorBlock> door = BLOCKS.registerBlock(
                sp.doorId(),
                props -> nonOccludingDoor(sp.blockSetType(), props),
                props -> woodProps(props, sp, 0).noOcclusion().pushReaction(PushReaction.POPPED)
        );

        DeferredBlock<TrapDoorBlock> trapdoor = BLOCKS.registerBlock(
                sp.trapdoorId(),
                props -> nonOccludingTrapDoor(sp.blockSetType(), props),
                props -> woodProps(props, sp, 0).noOcclusion().isValidSpawn((s, l, p, t) -> false)
        );

        DeferredBlock<V3TreeLeavesBlock> leaves = BLOCKS.registerBlock(
                sp.leavesId(),
                props -> new V3TreeLeavesBlock(sp.canopyParticleRgb(), 0.62F, 18, props),
                props -> {
                    BlockBehaviour.Properties p = props
                            .mapColor(sp.foliageColor())
                            .strength(0.28F)
                            .randomTicks()
                            .sound(sp.leafSound())
                            .noOcclusion()
                            .isRedstoneConductor((s, l, pos) -> false)
                            .isSuffocating((s, l, pos) -> false)
                            .isViewBlocking((s, l, pos, a) -> false)
                            .pushReaction(PushReaction.POPPED);
                    if (sp.leafLightLevel() > 0) {
                        int light = sp.leafLightLevel();
                        p = p.lightLevel(s -> light);
                    }
                    return p;
                }
        );

        DeferredBlock<V3TreeSaplingBlock> sapling = BLOCKS.registerBlock(
                sp.saplingId(),
                props -> new V3TreeSaplingBlock(sp, log, leaves, props),
                props -> {
                    BlockBehaviour.Properties p = props
                            .mapColor(sp.foliageColor())
                            .noCollision()
                            .noOcclusion()
                            .randomTicks()
                            .instabreak()
                            .sound(BlockSoundSets.GRASS)
                            .pushReaction(PushReaction.POPPED);
                    if (sp.leafLightLevel() > 0) {
                        int light = Math.min(6, sp.leafLightLevel());
                        p = p.lightLevel(s -> light);
                    }
                    return p;
                }
        );

        return new WoodSetV3(
                sp,
                log, strippedLog, wood, strippedWood, planks, stairs, slab, fence, fenceGate, door, trapdoor, leaves, sapling,
                ITEMS.registerSimpleBlockItem(log),
                ITEMS.registerSimpleBlockItem(strippedLog),
                ITEMS.registerSimpleBlockItem(wood),
                ITEMS.registerSimpleBlockItem(strippedWood),
                ITEMS.registerSimpleBlockItem(planks),
                ITEMS.registerSimpleBlockItem(stairs),
                ITEMS.registerSimpleBlockItem(slab),
                ITEMS.registerSimpleBlockItem(fence),
                ITEMS.registerSimpleBlockItem(fenceGate),
                ITEMS.registerSimpleBlockItem(door),
                ITEMS.registerSimpleBlockItem(trapdoor),
                ITEMS.registerSimpleBlockItem(leaves),
                ITEMS.registerSimpleBlockItem(sapling)
        );
    }

    private static BlockBehaviour.Properties woodProps(
            BlockBehaviour.Properties props,
            TreeSpeciesV3 sp,
            int lightLevel
    ) {
        BlockBehaviour.Properties p = props
                .mapColor(sp.barkColor())
                .strength(sp.hardness(), sp.blastResistance())
                .sound(sp.woodSound());
        if (lightLevel > 0) {
            p = p.lightLevel(s -> lightLevel);
        }
        return p;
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

    /** Complete 13-block / 13-item holder bundle for a single V3 tree species. */
    public record WoodSetV3(
            TreeSpeciesV3 species,
            DeferredBlock<StrippableTreeLogBlock> log,
            DeferredBlock<RotatedPillarBlock> strippedLog,
            DeferredBlock<StrippableTreeLogBlock> wood,
            DeferredBlock<RotatedPillarBlock> strippedWood,
            DeferredBlock<Block> planks,
            DeferredBlock<StairBlock> stairs,
            DeferredBlock<SlabBlock> slab,
            DeferredBlock<FenceBlock> fence,
            DeferredBlock<FenceGateBlock> fenceGate,
            DeferredBlock<DoorBlock> door,
            DeferredBlock<TrapDoorBlock> trapdoor,
            DeferredBlock<V3TreeLeavesBlock> leaves,
            DeferredBlock<V3TreeSaplingBlock> sapling,
            DeferredItem<BlockItem> logItem,
            DeferredItem<BlockItem> strippedLogItem,
            DeferredItem<BlockItem> woodItem,
            DeferredItem<BlockItem> strippedWoodItem,
            DeferredItem<BlockItem> planksItem,
            DeferredItem<BlockItem> stairsItem,
            DeferredItem<BlockItem> slabItem,
            DeferredItem<BlockItem> fenceItem,
            DeferredItem<BlockItem> fenceGateItem,
            DeferredItem<BlockItem> doorItem,
            DeferredItem<BlockItem> trapdoorItem,
            DeferredItem<BlockItem> leavesItem,
            DeferredItem<BlockItem> saplingItem
    ) {
        public List<DeferredBlock<? extends Block>> blocks() {
            return List.of(
                    log, strippedLog, wood, strippedWood, planks, stairs, slab,
                    fence, fenceGate, door, trapdoor, leaves, sapling
            );
        }

        public List<DeferredItem<BlockItem>> items() {
            return List.of(
                    logItem, strippedLogItem, woodItem, strippedWoodItem, planksItem, stairsItem, slabItem,
                    fenceItem, fenceGateItem, doorItem, trapdoorItem, leavesItem, saplingItem
            );
        }
    }
}
