package com.latexcraft.v3.machine.refinery;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.capabilities.RegisterCapabilitiesEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained common registry &amp; capability bootstrap for the LatexCraft V3 Refinery machines:
 * <ul>
 *   <li>{@code latexcraft:polymer_centrifuge} (Polymer Centrifuge &amp; Ore Refinery, recipe type
 *       {@code latexcraft:centrifuging})</li>
 *   <li>{@code latexcraft:curing_autoclave} (Pressurized Curing Autoclave, recipe type
 *       {@code latexcraft:autoclaving})</li>
 * </ul>
 *
 * <p>Dedicated-server safe: contains ZERO {@code net.minecraft.client.*} or {@code mezz.jei.*}
 * imports. Client screen &amp; BER registration lives exclusively in
 * {@code com.latexcraft.v3.machine.refinery.client.RefineryMachinesClientV3}.
 */
public final class RefineryMachinesV3 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(RefineryIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(RefineryIds.MOD_ID);

    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, RefineryIds.MOD_ID);

    public static final DeferredRegister<MenuType<?>> MENUS =
            DeferredRegister.create(Registries.MENU, RefineryIds.MOD_ID);

    public static final DeferredRegister<RecipeType<?>> RECIPE_TYPES =
            DeferredRegister.create(Registries.RECIPE_TYPE, RefineryIds.MOD_ID);

    public static final DeferredRegister<RecipeSerializer<?>> RECIPE_SERIALIZERS =
            DeferredRegister.create(Registries.RECIPE_SERIALIZER, RefineryIds.MOD_ID);

    // -------------------------------------------------------------------------
    // 1. Polymer Centrifuge & Ore Refinery
    // -------------------------------------------------------------------------

    public static final DeferredBlock<PolymerCentrifugeBlock> POLYMER_CENTRIFUGE_BLOCK =
            BLOCKS.registerBlock(
                    RefineryIds.POLYMER_CENTRIFUGE,
                    PolymerCentrifugeBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .sound(BlockSoundSets.METAL)
                            .strength(4.0F, 7.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(PolymerCentrifugeBlock.ACTIVE) ? 9 : 0)
            );

    public static final DeferredItem<BlockItem> POLYMER_CENTRIFUGE_ITEM =
            ITEMS.registerSimpleBlockItem(POLYMER_CENTRIFUGE_BLOCK);

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<PolymerCentrifugeBlockEntity>> POLYMER_CENTRIFUGE_BE =
            BLOCK_ENTITIES.register(
                    RefineryIds.POLYMER_CENTRIFUGE,
                    () -> new BlockEntityType<>(PolymerCentrifugeBlockEntity::new, POLYMER_CENTRIFUGE_BLOCK.get())
            );

    public static final DeferredHolder<MenuType<?>, MenuType<PolymerCentrifugeMenu>> POLYMER_CENTRIFUGE_MENU =
            MENUS.register(
                    RefineryIds.POLYMER_CENTRIFUGE_MENU,
                    () -> new MenuType<>(PolymerCentrifugeMenu::new, FeatureFlags.VANILLA_SET)
            );

    public static final DeferredHolder<RecipeType<?>, RecipeType<CentrifugeRecipe>> CENTRIFUGING_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    RefineryIds.CENTRIFUGING_RECIPE,
                    () -> RecipeType.simple(RefineryIds.id(RefineryIds.CENTRIFUGING_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<CentrifugeRecipe>> CENTRIFUGING_RECIPE_SERIALIZER =
            RECIPE_SERIALIZERS.register(
                    RefineryIds.CENTRIFUGING_RECIPE,
                    CentrifugeRecipe::createSerializer
            );

    // -------------------------------------------------------------------------
    // 2. Pressurized Curing Autoclave
    // -------------------------------------------------------------------------

    public static final DeferredBlock<CuringAutoclaveBlock> CURING_AUTOCLAVE_BLOCK =
            BLOCKS.registerBlock(
                    RefineryIds.CURING_AUTOCLAVE,
                    CuringAutoclaveBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .sound(BlockSoundSets.METAL)
                            .strength(5.0F, 9.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(CuringAutoclaveBlock.ACTIVE) ? 12 : 0)
            );

    public static final DeferredItem<BlockItem> CURING_AUTOCLAVE_ITEM =
            ITEMS.registerSimpleBlockItem(CURING_AUTOCLAVE_BLOCK);

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<CuringAutoclaveBlockEntity>> CURING_AUTOCLAVE_BE =
            BLOCK_ENTITIES.register(
                    RefineryIds.CURING_AUTOCLAVE,
                    () -> new BlockEntityType<>(CuringAutoclaveBlockEntity::new, CURING_AUTOCLAVE_BLOCK.get())
            );

    public static final DeferredHolder<MenuType<?>, MenuType<CuringAutoclaveMenu>> CURING_AUTOCLAVE_MENU =
            MENUS.register(
                    RefineryIds.CURING_AUTOCLAVE_MENU,
                    () -> new MenuType<>(CuringAutoclaveMenu::new, FeatureFlags.VANILLA_SET)
            );

    public static final DeferredHolder<RecipeType<?>, RecipeType<AutoclaveRecipe>> AUTOCLAVING_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    RefineryIds.AUTOCLAVING_RECIPE,
                    () -> RecipeType.simple(RefineryIds.id(RefineryIds.AUTOCLAVING_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<AutoclaveRecipe>> AUTOCLAVING_RECIPE_SERIALIZER =
            RECIPE_SERIALIZERS.register(
                    RefineryIds.AUTOCLAVING_RECIPE,
                    AutoclaveRecipe::createSerializer
            );

    private RefineryMachinesV3() {}

    /**
     * Idempotent mod-bus registration entrypoint wired by {@code ModV3Bootstrap}.
     */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        BLOCK_ENTITIES.register(modEventBus);
        MENUS.register(modEventBus);
        RECIPE_TYPES.register(modEventBus);
        RECIPE_SERIALIZERS.register(modEventBus);
        modEventBus.addListener(RefineryMachinesV3::registerCapabilities);
    }

    /** Alias matching optional bootstrap conventions. */
    public static void init(IEventBus modEventBus) {
        register(modEventBus);
    }

    /**
     * Exposes NeoForge 26.4 Transfer API Fluid, Energy, and Sided Item capabilities for both machines.
     */
    public static void registerCapabilities(RegisterCapabilitiesEvent event) {
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                POLYMER_CENTRIFUGE_BE.get(),
                (be, side) -> be.getFluidHandler(side)
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                POLYMER_CENTRIFUGE_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                POLYMER_CENTRIFUGE_BE.get(),
                PolymerCentrifugeBlockEntity::getItemHandler
        );

        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                CURING_AUTOCLAVE_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                CURING_AUTOCLAVE_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                CURING_AUTOCLAVE_BE.get(),
                CuringAutoclaveBlockEntity::getItemHandler
        );
    }
}
