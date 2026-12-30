package com.latexcraft.v2.utility;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry definitions for LatexCraft v2.0 utility fixtures: {@code latex_shower} and
 * {@code pet_bowl}, their {@link BlockItem}s, and their {@link BlockEntityType}s.
 *
 * <p>Hook summary for {@code w5-int-registries}:
 * <ul>
 *   <li>Common init (inside {@code ModRegistries.registerAll(modEventBus)} before registering
 *       {@code ALL_REGISTERS}): {@code com.latexcraft.v2.utility.ModUtilityV2.init();}</li>
 * </ul>
 */
public final class ModUtilityV2 {

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);
    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, ModIdsV2.MOD_ID);

    public static final DeferredBlock<LatexShowerBlock> LATEX_SHOWER =
            BLOCKS.registerBlock(
                    ModIdsV2.LATEX_SHOWER,
                    LatexShowerBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .strength(2.5f, 6.0f)
                            .sound(BlockSoundSets.METAL)
                            .noOcclusion()
                            .pushReaction(PushReaction.IMMOVEABLE)
                            .isSuffocating((state, level, pos) -> false)
                            .isViewBlocking((state, level, pos, aabb) -> false)
            );

    public static final DeferredItem<BlockItem> LATEX_SHOWER_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_SHOWER);

    public static final DeferredBlock<PetBowlBlock> PET_BOWL =
            BLOCKS.registerBlock(
                    ModIdsV2.PET_BOWL,
                    PetBowlBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(1.2f, 3.0f)
                            .sound(BlockSoundSets.METAL)
                            .noOcclusion()
                            .pushReaction(PushReaction.IMMOVEABLE)
                            .isSuffocating((state, level, pos) -> false)
                            .isViewBlocking((state, level, pos, aabb) -> false)
            );

    public static final DeferredItem<BlockItem> PET_BOWL_ITEM =
            ITEMS.registerSimpleBlockItem(PET_BOWL);

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<LatexShowerBlockEntity>> LATEX_SHOWER_BE =
            BLOCK_ENTITIES.register(
                    ModIdsV2.BE_LATEX_SHOWER,
                    () -> new BlockEntityType<>(LatexShowerBlockEntity::new, LATEX_SHOWER.get())
            );

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<PetBowlBlockEntity>> PET_BOWL_BE =
            BLOCK_ENTITIES.register(
                    ModIdsV2.BE_PET_BOWL,
                    () -> new BlockEntityType<>(PetBowlBlockEntity::new, PET_BOWL.get())
            );

    private ModUtilityV2() {}

    /** Forces static initialization of all v2 utility blocks, items, and block entities. */
    public static void init() {}

    /** Registers all v2 utility DeferredRegisters on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        BLOCK_ENTITIES.register(modEventBus);
    }
}
