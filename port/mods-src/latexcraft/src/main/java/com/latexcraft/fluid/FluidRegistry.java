package com.latexcraft.fluid;

import com.latexcraft.ModIds;
import com.latexcraft.ModRegistries;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.BucketItem;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.capabilities.RegisterCapabilitiesEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.transfer.fluid.FluidResource;

/**
 * Registry definitions and capability hooks for LatexCraft's standalone liquid latex extraction
 * and storage module ({@code com.latexcraft.fluid}).
 *
 * <p>Hook summary for {@code ModRegistries.java} / {@code LatexCraft.java}:
 * <ul>
 *   <li>Common registry init: {@code FluidRegistry.init();}</li>
 *   <li>Mod-bus capabilities event: {@code modEventBus.addListener(FluidRegistry::registerCapabilities);}</li>
 *   <li>Client-only fluid models &amp; fog ({@code Dist.CLIENT}):
 *       {@code com.latexcraft.fluid.client.LiquidLatexFluidClient.registerClientEvents(modEventBus);}</li>
 * </ul>
 */
public final class FluidRegistry {
    /** Common cross-mod fluid tag ({@code #c:latex}) shared with Industrial Foregoing. */
    public static final TagKey<Fluid> FLUID_TAG_LATEX =
            TagKey.create(Registries.FLUID, Identifier.fromNamespaceAndPath("c", "latex"));

    /** Cached item identifier for {@code latexcraft:raw_latex_bottle} (registered by machine module). */
    public static final Identifier RAW_LATEX_BOTTLE_ID = ModIds.id(ModIds.RAW_LATEX_BOTTLE);

    /** Cached fluid identifier for optional Industrial Foregoing latex (tag-independent fallback). */
    private static final Identifier IF_LATEX_FLUID_ID =
            Identifier.fromNamespaceAndPath(ModIds.MOD_INDUSTRIAL_FOREGOING, "latex");

    // Fluids
    public static final DeferredHolder<Fluid, LiquidLatexFluid.Source> LIQUID_LATEX =
            ModRegistries.FLUIDS.register(
                    ModIds.LIQUID_LATEX,
                    () -> new LiquidLatexFluid.Source(
                            LiquidLatexFluidType.createFluidProperties(),
                            () -> FluidRegistry.LIQUID_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredHolder<Fluid, LiquidLatexFluid.Flowing> LIQUID_LATEX_FLOWING =
            ModRegistries.FLUIDS.register(
                    ModIds.LIQUID_LATEX_FLOWING,
                    () -> new LiquidLatexFluid.Flowing(
                            LiquidLatexFluidType.createFluidProperties(),
                            () -> FluidRegistry.LIQUID_LATEX_BLOCK.get()
                    )
            );

    // Fluid block
    public static final DeferredBlock<LiquidLatexBlock> LIQUID_LATEX_BLOCK =
            ModRegistries.BLOCKS.registerBlock(
                    ModIds.LIQUID_LATEX_BLOCK,
                    props -> new LiquidLatexBlock(LIQUID_LATEX.get(), props),
                    props -> props
                            .mapColor(MapColor.SNOW)
                            .replaceable()
                            .noCollision()
                            .strength(100.0f)
                            .pushReaction(PushReaction.POPPED)
                            .noLootTable()
                            .liquid()
            );

    // Bucket item
    public static final DeferredItem<BucketItem> LIQUID_LATEX_BUCKET =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LIQUID_LATEX_BUCKET,
                    props -> new BucketItem(LIQUID_LATEX.get(), props),
                    props -> props
                            .craftRemainder(Items.BUCKET)
                            .stacksTo(1)
            );

    // Tap & Vat blocks
    public static final DeferredBlock<LatexTapBlock> LATEX_TAP =
            ModRegistries.BLOCKS.registerBlock(
                    ModIds.LATEX_TAP,
                    LatexTapBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .strength(1.5f, 3.0f)
                            .sound(BlockSoundSets.METAL)
                            .noOcclusion()
            );

    public static final DeferredItem<BlockItem> LATEX_TAP_ITEM =
            ModRegistries.ITEMS.registerSimpleBlockItem(LATEX_TAP);

    public static final DeferredBlock<LatexVatBlock> LATEX_VAT =
            ModRegistries.BLOCKS.registerBlock(
                    ModIds.LATEX_VAT,
                    LatexVatBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .strength(2.5f, 4.5f)
                            .sound(BlockSoundSets.METAL)
                            .noOcclusion()
            );

    public static final DeferredItem<BlockItem> LATEX_VAT_ITEM =
            ModRegistries.ITEMS.registerSimpleBlockItem(LATEX_VAT);

    // Block Entity Types
    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<LatexTapBlockEntity>> LATEX_TAP_BE =
            ModRegistries.BLOCK_ENTITIES.register(
                    ModIds.LATEX_TAP,
                    () -> new BlockEntityType<>(LatexTapBlockEntity::new, LATEX_TAP.get())
            );

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<LatexVatBlockEntity>> LATEX_VAT_BE =
            ModRegistries.BLOCK_ENTITIES.register(
                    ModIds.LATEX_VAT,
                    () -> new BlockEntityType<>(LatexVatBlockEntity::new, LATEX_VAT.get())
            );

    private static volatile FluidResource cachedLiquidLatexResource;

    private FluidRegistry() {}

    /** Forces static initialization of all fluid, block, item, and block entity registrations. */
    public static void init() {}

    /** Lazily caches and returns the canonical {@link FluidResource} for {@link #LIQUID_LATEX}. */
    public static FluidResource getLiquidLatexResource() {
        FluidResource cached = cachedLiquidLatexResource;
        if (cached == null) {
            cached = FluidResource.of(LIQUID_LATEX.get());
            cachedLiquidLatexResource = cached;
        }
        return cached;
    }

    /**
     * Registers NeoForge 26.4 {@link Capabilities.Fluid#BLOCK} capability providers for fluid
     * storage blocks in this module.
     */
    public static void registerCapabilities(RegisterCapabilitiesEvent event) {
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                LATEX_VAT_BE.get(),
                (vat, side) -> vat.getFluidHandler()
        );
    }

    /**
     * Returns {@code true} if {@code fluid} is LatexCraft liquid latex or belongs to the common
     * {@code #c:latex} fluid tag (including {@code industrialforegoing:latex}).
     */
    public static boolean isLatexFluid(Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        if (LIQUID_LATEX.isBound() && fluid == LIQUID_LATEX.get()) {
            return true;
        }
        if (LIQUID_LATEX_FLOWING.isBound() && fluid == LIQUID_LATEX_FLOWING.get()) {
            return true;
        }
        if (IF_LATEX_FLUID_ID.equals(BuiltInRegistries.FLUID.getKey(fluid))) {
            return true;
        }
        return fluid.defaultFluidState().is(FLUID_TAG_LATEX);
    }

    /** Returns {@code true} if {@code resource} holds a valid liquid latex fluid. */
    public static boolean isLatexFluid(FluidResource resource) {
        if (resource == null || resource.isEmpty()) {
            return false;
        }
        Fluid fluid = resource.getFluid();
        if (LIQUID_LATEX.isBound() && fluid == LIQUID_LATEX.get()) {
            return true;
        }
        if (LIQUID_LATEX_FLOWING.isBound() && fluid == LIQUID_LATEX_FLOWING.get()) {
            return true;
        }
        if (IF_LATEX_FLUID_ID.equals(BuiltInRegistries.FLUID.getKey(fluid))) {
            return true;
        }
        return resource.typeHolder().is(FLUID_TAG_LATEX);
    }

    // Pure-Java delegating calculation helpers (unit-testable via FluidMath or FluidRegistry)

    public static int clampVatAmount(int amountMb, int capacityMb) {
        return FluidMath.clampVatAmount(amountMb, capacityMb);
    }

    public static int computeVatFill(int currentMb, int deltaMb, int capacityMb) {
        return FluidMath.computeVatFill(currentMb, deltaMb, capacityMb);
    }

    public static int computeTapProductionMb(int elapsedTicks, int intervalTicks, int dripAmountMb) {
        return FluidMath.computeTapProductionMb(elapsedTicks, intervalTicks, dripAmountMb);
    }

    public static int computeTapFillStage(int bufferMb, int maxBufferMb) {
        return FluidMath.computeTapFillStage(bufferMb, maxBufferMb);
    }

    public static int computeVatFillStage(int amountMb, int capacityMb) {
        return FluidMath.computeVatFillStage(amountMb, capacityMb);
    }

    public static int computeComparatorSignal(int amountMb, int capacityMb) {
        return FluidMath.computeComparatorSignal(amountMb, capacityMb);
    }
}
