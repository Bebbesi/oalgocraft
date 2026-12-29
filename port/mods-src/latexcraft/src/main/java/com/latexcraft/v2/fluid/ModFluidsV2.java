package com.latexcraft.v2.fluid;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry definitions for all 3 LatexCraft v2.0 placeable animated fluids, their liquid blocks,
 * and their bucket items ({@code black_liquid_latex}, {@code white_liquid_latex},
 * {@code liquid_goo}).
 *
 * <p>Hook summary for {@code w5-int-registries}:
 * <ul>
 *   <li>Common init (inside {@code ModRegistries.registerAll(modEventBus)} before registering
 *       {@code ALL_REGISTERS}): {@code com.latexcraft.v2.fluid.ModFluidsV2.init();}</li>
 *   <li>Client-only fluid models &amp; fog ({@code Dist.CLIENT}):
 *       {@code com.latexcraft.v2.fluid.client.ModFluidsV2Client.registerClientEvents(modEventBus);}</li>
 * </ul>
 */
public final class ModFluidsV2 {

    public static final DeferredRegister<Fluid> FLUIDS =
            DeferredRegister.create(Registries.FLUID, ModIdsV2.MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // 1. Black Liquid Latex (source + flowing + block + bucket)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<Fluid, BlackLiquidLatexFluid.Source> BLACK_LIQUID_LATEX =
            FLUIDS.register(
                    ModIdsV2.BLACK_LIQUID_LATEX,
                    () -> new BlackLiquidLatexFluid.Source(
                            BlackLiquidLatexFluid.createFluidProperties(),
                            () -> ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredHolder<Fluid, BlackLiquidLatexFluid.Flowing> BLACK_LIQUID_LATEX_FLOWING =
            FLUIDS.register(
                    ModIdsV2.BLACK_LIQUID_LATEX_FLOWING,
                    () -> new BlackLiquidLatexFluid.Flowing(
                            BlackLiquidLatexFluid.createFluidProperties(),
                            () -> ModFluidsV2.BLACK_LIQUID_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredBlock<V2LiquidBlock> BLACK_LIQUID_LATEX_BLOCK =
            BLOCKS.registerBlock(
                    ModIdsV2.BLACK_LIQUID_LATEX_BLOCK,
                    props -> new V2LiquidBlock(
                            BLACK_LIQUID_LATEX.get(),
                            V2LiquidBlock.FluidKind.BLACK_LATEX,
                            props
                    ),
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .replaceable()
                            .noCollision()
                            .strength(100.0f)
                            .pushReaction(PushReaction.POPPED)
                            .noLootTable()
                            .liquid()
            );

    public static final DeferredItem<BucketItem> BLACK_LIQUID_LATEX_BUCKET =
            ITEMS.registerItem(
                    ModIdsV2.BLACK_LIQUID_LATEX_BUCKET,
                    props -> new BucketItem(BLACK_LIQUID_LATEX.get(), props),
                    props -> props
                            .craftRemainder(Items.BUCKET)
                            .stacksTo(1)
            );

    // -------------------------------------------------------------------------
    // 2. White Liquid Latex (source + flowing + block + bucket)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<Fluid, WhiteLiquidLatexFluid.Source> WHITE_LIQUID_LATEX =
            FLUIDS.register(
                    ModIdsV2.WHITE_LIQUID_LATEX,
                    () -> new WhiteLiquidLatexFluid.Source(
                            WhiteLiquidLatexFluid.createFluidProperties(),
                            () -> ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredHolder<Fluid, WhiteLiquidLatexFluid.Flowing> WHITE_LIQUID_LATEX_FLOWING =
            FLUIDS.register(
                    ModIdsV2.WHITE_LIQUID_LATEX_FLOWING,
                    () -> new WhiteLiquidLatexFluid.Flowing(
                            WhiteLiquidLatexFluid.createFluidProperties(),
                            () -> ModFluidsV2.WHITE_LIQUID_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredBlock<V2LiquidBlock> WHITE_LIQUID_LATEX_BLOCK =
            BLOCKS.registerBlock(
                    ModIdsV2.WHITE_LIQUID_LATEX_BLOCK,
                    props -> new V2LiquidBlock(
                            WHITE_LIQUID_LATEX.get(),
                            V2LiquidBlock.FluidKind.WHITE_LATEX,
                            props
                    ),
                    props -> props
                            .mapColor(MapColor.SNOW)
                            .replaceable()
                            .noCollision()
                            .strength(100.0f)
                            .pushReaction(PushReaction.POPPED)
                            .noLootTable()
                            .liquid()
            );

    public static final DeferredItem<BucketItem> WHITE_LIQUID_LATEX_BUCKET =
            ITEMS.registerItem(
                    ModIdsV2.WHITE_LIQUID_LATEX_BUCKET,
                    props -> new BucketItem(WHITE_LIQUID_LATEX.get(), props),
                    props -> props
                            .craftRemainder(Items.BUCKET)
                            .stacksTo(1)
            );

    // -------------------------------------------------------------------------
    // 3. Liquid Goo (source + flowing + block + bucket)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<Fluid, LiquidGooFluid.Source> LIQUID_GOO =
            FLUIDS.register(
                    ModIdsV2.LIQUID_GOO,
                    () -> new LiquidGooFluid.Source(
                            LiquidGooFluid.createFluidProperties(),
                            () -> ModFluidsV2.LIQUID_GOO_BLOCK.get()
                    )
            );

    public static final DeferredHolder<Fluid, LiquidGooFluid.Flowing> LIQUID_GOO_FLOWING =
            FLUIDS.register(
                    ModIdsV2.LIQUID_GOO_FLOWING,
                    () -> new LiquidGooFluid.Flowing(
                            LiquidGooFluid.createFluidProperties(),
                            () -> ModFluidsV2.LIQUID_GOO_BLOCK.get()
                    )
            );

    public static final DeferredBlock<V2LiquidBlock> LIQUID_GOO_BLOCK =
            BLOCKS.registerBlock(
                    ModIdsV2.LIQUID_GOO_BLOCK,
                    props -> new V2LiquidBlock(
                            LIQUID_GOO.get(),
                            V2LiquidBlock.FluidKind.LIQUID_GOO,
                            props
                    ),
                    props -> props
                            .mapColor(MapColor.COLOR_PURPLE)
                            .replaceable()
                            .noCollision()
                            .strength(100.0f)
                            .pushReaction(PushReaction.POPPED)
                            .noLootTable()
                            .lightLevel(state -> 2)
                            .liquid()
            );

    public static final DeferredItem<BucketItem> LIQUID_GOO_BUCKET =
            ITEMS.registerItem(
                    ModIdsV2.LIQUID_GOO_BUCKET,
                    props -> new BucketItem(LIQUID_GOO.get(), props),
                    props -> props
                            .craftRemainder(Items.BUCKET)
                            .stacksTo(1)
            );

    private ModFluidsV2() {}

    /** Forces static initialization of all v2 fluid, liquid block, and bucket registrations. */
    public static void init() {}

    /** Registers all v2 fluid, liquid block, and bucket DeferredRegisters on the mod event bus. */
    public static void register(IEventBus modEventBus) {
        FLUIDS.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    public static boolean isBlackLatexFluid(Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        return (BLACK_LIQUID_LATEX.isBound() && fluid == BLACK_LIQUID_LATEX.get())
                || (BLACK_LIQUID_LATEX_FLOWING.isBound() && fluid == BLACK_LIQUID_LATEX_FLOWING.get());
    }

    public static boolean isWhiteLatexFluid(Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        return (WHITE_LIQUID_LATEX.isBound() && fluid == WHITE_LIQUID_LATEX.get())
                || (WHITE_LIQUID_LATEX_FLOWING.isBound() && fluid == WHITE_LIQUID_LATEX_FLOWING.get());
    }

    public static boolean isLiquidGooFluid(Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        return (LIQUID_GOO.isBound() && fluid == LIQUID_GOO.get())
                || (LIQUID_GOO_FLOWING.isBound() && fluid == LIQUID_GOO_FLOWING.get());
    }

    public static boolean isAnyV2Fluid(Fluid fluid) {
        return isBlackLatexFluid(fluid) || isWhiteLatexFluid(fluid) || isLiquidGooFluid(fluid);
    }

    /** Maps a v2 fluid instance to its canonical {@link LatexV2Contracts.TankLiquidType}. */
    public static LatexV2Contracts.TankLiquidType toTankLiquidType(Fluid fluid) {
        if (isBlackLatexFluid(fluid)) {
            return LatexV2Contracts.TankLiquidType.BLACK_LATEX;
        }
        if (isWhiteLatexFluid(fluid)) {
            return LatexV2Contracts.TankLiquidType.WHITE_LATEX;
        }
        if (isLiquidGooFluid(fluid)) {
            return LatexV2Contracts.TankLiquidType.GOO;
        }
        return LatexV2Contracts.TankLiquidType.EMPTY;
    }

    /** Returns the primary source fluid for a {@link LatexV2Contracts.TankLiquidType}. */
    public static Fluid getFluidForTankType(LatexV2Contracts.TankLiquidType type) {
        if (type == null) {
            return Fluids.EMPTY;
        }
        return switch (type) {
            case BLACK_LATEX -> BLACK_LIQUID_LATEX.isBound() ? BLACK_LIQUID_LATEX.get() : Fluids.EMPTY;
            case WHITE_LATEX -> WHITE_LIQUID_LATEX.isBound() ? WHITE_LIQUID_LATEX.get() : Fluids.EMPTY;
            case GOO -> LIQUID_GOO.isBound() ? LIQUID_GOO.get() : Fluids.EMPTY;
            case EMPTY -> Fluids.EMPTY;
        };
    }

    /** Returns the filled bucket item for a {@link LatexV2Contracts.TankLiquidType}. */
    public static Item getBucketForTankType(LatexV2Contracts.TankLiquidType type) {
        if (type == null) {
            return Items.BUCKET;
        }
        return switch (type) {
            case BLACK_LATEX -> BLACK_LIQUID_LATEX_BUCKET.isBound() ? BLACK_LIQUID_LATEX_BUCKET.get() : Items.BUCKET;
            case WHITE_LATEX -> WHITE_LIQUID_LATEX_BUCKET.isBound() ? WHITE_LIQUID_LATEX_BUCKET.get() : Items.BUCKET;
            case GOO -> LIQUID_GOO_BUCKET.isBound() ? LIQUID_GOO_BUCKET.get() : Items.BUCKET;
            case EMPTY -> Items.BUCKET;
        };
    }
}
