package com.latexcraft.v2.tank;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registers all four v2 cylindrical glass latex tank blocks, their block items, and the shared
 * {@link LatexTankBlockEntity} {@link BlockEntityType}.
 *
 * <p>Dedicated-server safe: contains zero client imports. {@code w5-int-registries} invokes
 * {@link #init()} (or {@link #register(IEventBus)}) during mod initialization and binds
 * {@code LatexTankBlockEntityRenderer} on {@code Dist.CLIENT}.
 */
public final class ModTanksV2 {
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);
    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, ModIdsV2.MOD_ID);

    public static final DeferredBlock<LatexTankBlock> LATEX_TANK_SMALL = registerTankBlock(
            ModIdsV2.LATEX_TANK_SMALL, LatexTankTier.SMALL
    );

    public static final DeferredBlock<LatexTankBlock> LATEX_TANK_MEDIUM = registerTankBlock(
            ModIdsV2.LATEX_TANK_MEDIUM, LatexTankTier.MEDIUM
    );

    public static final DeferredBlock<LatexTankBlock> LATEX_TANK_LARGE = registerTankBlock(
            ModIdsV2.LATEX_TANK_LARGE, LatexTankTier.LARGE
    );

    public static final DeferredBlock<LatexTankBlock> LATEX_TANK_GIANT = registerTankBlock(
            ModIdsV2.LATEX_TANK_GIANT, LatexTankTier.GIANT
    );

    public static final DeferredItem<BlockItem> LATEX_TANK_SMALL_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TANK_SMALL);

    public static final DeferredItem<BlockItem> LATEX_TANK_MEDIUM_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TANK_MEDIUM);

    public static final DeferredItem<BlockItem> LATEX_TANK_LARGE_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TANK_LARGE);

    public static final DeferredItem<BlockItem> LATEX_TANK_GIANT_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_TANK_GIANT);

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<LatexTankBlockEntity>> LATEX_TANK_BE =
            BLOCK_ENTITIES.register(
                    ModIdsV2.BE_LATEX_TANK,
                    () -> new BlockEntityType<>(
                            LatexTankBlockEntity::new,
                            LATEX_TANK_SMALL.get(),
                            LATEX_TANK_MEDIUM.get(),
                            LATEX_TANK_LARGE.get(),
                            LATEX_TANK_GIANT.get()
                    )
            );

    private ModTanksV2() {}

    private static DeferredBlock<LatexTankBlock> registerTankBlock(String id, LatexTankTier tier) {
        return BLOCKS.registerBlock(
                id,
                props -> new LatexTankBlock(tier, props),
                props -> tankProperties(props)
        );
    }

    private static BlockBehaviour.Properties tankProperties(BlockBehaviour.Properties props) {
        return props
                .mapColor(MapColor.METAL)
                .sound(BlockSoundSets.GLASS)
                .strength(3.0F, 6.0F)
                .noOcclusion()
                .lightLevel(state -> state.getValue(LatexTankBlock.LIQUID) == LatexTankBlock.TankLiquidProperty.GOO ? 5 : 0);
    }

    /** Triggers static field registration into {@link ModRegistries}. */
    public static void init() {
        // Static fields register into ModRegistries.BLOCKS / ITEMS / BLOCK_ENTITIES on class load.
    }

    /** Registers all v2 tank DeferredRegisters on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        BLOCK_ENTITIES.register(modEventBus);
    }
}
