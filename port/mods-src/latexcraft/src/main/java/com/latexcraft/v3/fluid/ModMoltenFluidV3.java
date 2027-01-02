package com.latexcraft.v3.fluid;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.dimension.ModDimensionV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.dispenser.DispenseBehaviorIds;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.FluidTags;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.minecraft.world.level.storage.loot.providers.number.floats.ResolvableFloat;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.event.lifecycle.FMLCommonSetupEvent;
import net.neoforged.neoforge.fluids.FluidInteractionRegistry;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import net.neoforged.neoforge.transfer.fluid.FluidResource;
import org.jspecify.annotations.Nullable;

/**
 * V3 Registry &amp; fluid-interaction bootstrap for Molten Black Latex Lava
 * ({@code latexcraft:molten_latex}, {@code molten_latex_flowing}, {@code molten_latex_block},
 * {@code molten_latex_bucket}).
 *
 * <p>Wired automatically by {@code ModV3Bootstrap} via {@code tools/v3_fragments/lc1_molten_fluid.json}:
 * <ul>
 *   <li>Mod-bus: {@link #register(IEventBus)}</li>
 *   <li>Game-bus: {@link #registerGameEvents(IEventBus)}</li>
 *   <li>Client-only visuals: registered via {@code ModV3ClientBootstrap} on {@code Dist.CLIENT}</li>
 * </ul>
 */
public final class ModMoltenFluidV3 {
    public static final DeferredRegister<Fluid> FLUIDS =
            DeferredRegister.create(Registries.FLUID, MoltenLatexIds.MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(MoltenLatexIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MoltenLatexIds.MOD_ID);

    /** Dedicated mod fluid tag ({@code #latexcraft:molten_latex}). */
    public static final TagKey<Fluid> FLUID_TAG_MOLTEN_LATEX =
            TagKey.create(Registries.FLUID, MoltenLatexIds.id(MoltenLatexIds.FLUID_TAG_MOLTEN_LATEX));

    /** Common cross-mod fluid tag ({@code #c:molten_latex}). */
    public static final TagKey<Fluid> FLUID_TAG_COMMON_MOLTEN_LATEX =
            TagKey.create(Registries.FLUID, Identifier.fromNamespaceAndPath("c", MoltenLatexIds.FLUID_TAG_MOLTEN_LATEX));

    public static final DeferredHolder<Fluid, MoltenLatexFluid.Source> MOLTEN_LATEX =
            FLUIDS.register(
                    MoltenLatexIds.MOLTEN_LATEX,
                    () -> new MoltenLatexFluid.Source(
                            MoltenLatexFluidType.createFluidProperties(),
                            () -> ModMoltenFluidV3.MOLTEN_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredHolder<Fluid, MoltenLatexFluid.Flowing> MOLTEN_LATEX_FLOWING =
            FLUIDS.register(
                    MoltenLatexIds.MOLTEN_LATEX_FLOWING,
                    () -> new MoltenLatexFluid.Flowing(
                            MoltenLatexFluidType.createFluidProperties(),
                            () -> ModMoltenFluidV3.MOLTEN_LATEX_BLOCK.get()
                    )
            );

    public static final DeferredBlock<MoltenLatexBlock> MOLTEN_LATEX_BLOCK =
            BLOCKS.registerBlock(
                    MoltenLatexIds.MOLTEN_LATEX_BLOCK,
                    props -> new MoltenLatexBlock(MOLTEN_LATEX.get(), props),
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .replaceable()
                            .noCollision()
                            .strength(100.0f)
                            .pushReaction(PushReaction.POPPED)
                            .noLootTable()
                            .lightLevel(state -> MoltenLatexFluidType.LIGHT_EMISSION)
                            .liquid()
            );

    public static final DeferredItem<MoltenLatexBucketItem> MOLTEN_LATEX_BUCKET =
            ITEMS.registerItem(
                    MoltenLatexIds.MOLTEN_LATEX_BUCKET,
                    props -> new MoltenLatexBucketItem(MOLTEN_LATEX.get(), props),
                    props -> props
                            .craftRemainder(Items.BUCKET)
                            .stacksTo(1)
                            .fireResistant()
                            .rarity(Rarity.UNCOMMON)
                            .dispensed(DispenseBehaviorIds.FILLED_BUCKET)
                            .component(
                                    DataComponents.COOKING_FUEL,
                                    new CookingFuel(
                                            new ResolvableInt.Constant(MoltenLatexFluidType.BUCKET_BURN_TIME_TICKS),
                                            new ResolvableFloat.Constant(MoltenLatexFluidType.BUCKET_COOK_SPEED_MULTIPLIER)
                                    )
                            )
            );

    private static final AtomicBoolean INTERACTIONS_REGISTERED = new AtomicBoolean(false);
    private static volatile @Nullable FluidResource cachedMoltenLatexResource;

    private ModMoltenFluidV3() {}

    /** Registers all Molten Black Latex DeferredRegisters and common setup hooks on the mod bus. */
    public static void register(IEventBus modEventBus) {
        FLUIDS.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMoltenFluidV3::onCommonSetup);
    }

    /** Registers server/gameplay cleanup listeners on {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        MoltenLatexBlock.registerEvents(gameEventBus);
    }

    private static void onCommonSetup(FMLCommonSetupEvent event) {
        event.enqueueWork(ModMoltenFluidV3::registerFluidInteractions);
    }

    /**
     * Registers NeoForge 26.4 {@link FluidInteractionRegistry} solidification rules so molten
     * black latex forms obsidian-rubber / vulcanized stone whenever it meets water, liquid latex,
     * or liquid goo (zero vanilla grey stone/cobblestone created).
     */
    public static void registerFluidInteractions() {
        if (!INTERACTIONS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        if (MOLTEN_LATEX.isBound()) {
            registerInteractionsForFluid(MOLTEN_LATEX.get());
        }
        if (MOLTEN_LATEX_FLOWING.isBound()) {
            registerInteractionsForFluid(MOLTEN_LATEX_FLOWING.get());
        }
    }

    private static void registerInteractionsForFluid(Fluid moltenFluid) {
        // 1. Contact with Water -> Source: Vulcanized Basalt (obsidian-rubber), Flowing: Vulcanized Cobble
        FluidInteractionRegistry.addInteraction(
                moltenFluid,
                new FluidInteractionRegistry.InteractionInformation(
                        (level, currentPos, relativePos, currentState) ->
                                level.getFluidState(relativePos).is(FluidTags.WATER),
                        currentState -> resolveOrFallback(MoltenLatexMath.resolveFluidReaction(
                                currentState.isSource(), MoltenLatexMath.FluidContactKind.WATER))
                )
        );

        // 2. Contact with Liquid Goo -> Source: Crimson Resin Stone, Flowing: Vulcanized Cobble
        FluidInteractionRegistry.addInteraction(
                moltenFluid,
                new FluidInteractionRegistry.InteractionInformation(
                        (level, currentPos, relativePos, currentState) ->
                                ModFluidsV2.isLiquidGooFluid(level.getFluidState(relativePos).getType()),
                        currentState -> resolveOrFallback(MoltenLatexMath.resolveFluidReaction(
                                currentState.isSource(), MoltenLatexMath.FluidContactKind.LIQUID_GOO))
                )
        );

        // 3. Contact with Liquid Latex (v1 creamy, v2 black/white, #c:latex) -> Vulcanized Basalt / Cobble
        FluidInteractionRegistry.addInteraction(
                moltenFluid,
                new FluidInteractionRegistry.InteractionInformation(
                        (level, currentPos, relativePos, currentState) -> {
                            Fluid neighbor = level.getFluidState(relativePos).getType();
                            return classifyContactFluid(neighbor) == MoltenLatexMath.FluidContactKind.LIQUID_LATEX;
                        },
                        currentState -> resolveOrFallback(MoltenLatexMath.resolveFluidReaction(
                                currentState.isSource(), MoltenLatexMath.FluidContactKind.LIQUID_LATEX))
                )
        );
    }

    /** Classifies an adjacent fluid for molten-latex cooling reaction resolution. */
    public static MoltenLatexMath.FluidContactKind classifyContactFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY || isMoltenLatexFluid(fluid)) {
            return MoltenLatexMath.FluidContactKind.OTHER;
        }
        FluidState defaultState = fluid.defaultFluidState();
        if (defaultState.is(FluidTags.WATER)) {
            return MoltenLatexMath.FluidContactKind.WATER;
        }
        if (ModFluidsV2.isLiquidGooFluid(fluid)) {
            return MoltenLatexMath.FluidContactKind.LIQUID_GOO;
        }
        if (ModFluidsV2.isBlackLatexFluid(fluid)
                || ModFluidsV2.isWhiteLatexFluid(fluid)
                || FluidRegistry.isLatexFluid(fluid)) {
            return MoltenLatexMath.FluidContactKind.LIQUID_LATEX;
        }
        return MoltenLatexMath.FluidContactKind.OTHER;
    }

    /** Resolves a {@link MoltenLatexMath.ReactionOutcome} to its registered LatexCraft block state. */
    public static @Nullable BlockState resolveReactionBlockState(MoltenLatexMath.ReactionOutcome outcome) {
        if (outcome == null || outcome == MoltenLatexMath.ReactionOutcome.NONE) {
            return null;
        }
        return switch (outcome) {
            case VULCANIZED_BASALT -> ModDimensionV2.VULCANIZED_BASALT.isBound()
                    ? ModDimensionV2.VULCANIZED_BASALT.get().defaultBlockState()
                    : Blocks.OBSIDIAN.defaultBlockState();
            case VULCANIZED_COBBLE -> ModDimensionV2.VULCANIZED_COBBLE.isBound()
                    ? ModDimensionV2.VULCANIZED_COBBLE.get().defaultBlockState()
                    : Blocks.BASALT.defaultBlockState();
            case CRIMSON_RESIN_STONE -> ModDimensionV2.CRIMSON_RESIN_STONE.isBound()
                    ? ModDimensionV2.CRIMSON_RESIN_STONE.get().defaultBlockState()
                    : Blocks.OBSIDIAN.defaultBlockState();
            case NONE -> null;
        };
    }

    private static BlockState resolveOrFallback(MoltenLatexMath.ReactionOutcome outcome) {
        BlockState resolved = resolveReactionBlockState(outcome);
        return resolved != null ? resolved : Blocks.OBSIDIAN.defaultBlockState();
    }

    /** Returns {@code true} if {@code fluid} is Molten Black Latex Lava (source, flowing, or tagged). */
    public static boolean isMoltenLatexFluid(@Nullable Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        if (MOLTEN_LATEX.isBound() && fluid == MOLTEN_LATEX.get()) {
            return true;
        }
        if (MOLTEN_LATEX_FLOWING.isBound() && fluid == MOLTEN_LATEX_FLOWING.get()) {
            return true;
        }
        FluidState state = fluid.defaultFluidState();
        return state.is(FLUID_TAG_MOLTEN_LATEX) || state.is(FLUID_TAG_COMMON_MOLTEN_LATEX);
    }

    /** Returns {@code true} if {@code resource} holds Molten Black Latex Lava. */
    public static boolean isMoltenLatexFluid(@Nullable FluidResource resource) {
        if (resource == null || resource.isEmpty()) {
            return false;
        }
        return isMoltenLatexFluid(resource.getFluid())
                || resource.typeHolder().is(FLUID_TAG_MOLTEN_LATEX)
                || resource.typeHolder().is(FLUID_TAG_COMMON_MOLTEN_LATEX);
    }

    /** Lazily caches and returns the canonical {@link FluidResource} for {@link #MOLTEN_LATEX}. */
    public static FluidResource getMoltenLatexResource() {
        FluidResource cached = cachedMoltenLatexResource;
        if (cached == null) {
            cached = FluidResource.of(MOLTEN_LATEX.get());
            cachedMoltenLatexResource = cached;
        }
        return cached;
    }
}
