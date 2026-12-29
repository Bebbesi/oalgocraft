package com.latexcraft.machine;

import com.latexcraft.ModIds;
import com.latexcraft.ModRegistries;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.capabilities.RegisterCapabilitiesEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;

/**
 * Registers the standalone Vulcanizer workstation (block, item, block entity, menu, recipe type,
 * recipe serializer) and all 9 canonical LatexCraft core ingredient items.
 *
 * <p>Dedicated-server safe: contains zero client imports. Client screen binding is isolated in
 * {@code com.latexcraft.machine.client.MachineClientSetup#init(net.neoforged.bus.api.IEventBus)}.
 */
public final class MachineRegistry {
    // --- 9 Core Ingredients (ModIds.INGREDIENT_IDS) ---
    public static final DeferredItem<Item> RAW_LATEX_BOTTLE = ModRegistries.ITEMS.registerItem(
            ModIds.RAW_LATEX_BOTTLE,
            Item::new,
            props -> props.stacksTo(16).craftRemainder(Items.GLASS_BOTTLE)
    );

    public static final DeferredItem<Item> LATEX_SHEET = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.LATEX_SHEET
    );

    public static final DeferredItem<Item> VULCANIZED_RUBBER = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.VULCANIZED_RUBBER
    );

    public static final DeferredItem<Item> RUBBER_STEEL_INGOT = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.RUBBER_STEEL_INGOT
    );

    public static final DeferredItem<Item> RUBBER_STEEL_NUGGET = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.RUBBER_STEEL_NUGGET
    );

    public static final DeferredItem<Item> LATEX_GOO_BALL = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.LATEX_GOO_BALL
    );

    public static final DeferredItem<Item> FILTER_CARTRIDGE = ModRegistries.ITEMS.registerItem(
            ModIds.FILTER_CARTRIDGE,
            Item::new,
            props -> props.stacksTo(16)
    );

    public static final DeferredItem<Item> STEEL_RING = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.STEEL_RING
    );

    public static final DeferredItem<Item> LATEX_STRAP = ModRegistries.ITEMS.registerSimpleItem(
            ModIds.LATEX_STRAP
    );

    // --- Vulcanizer Block & BlockItem ---
    public static final DeferredBlock<VulcanizerBlock> VULCANIZER_BLOCK = ModRegistries.BLOCKS.registerBlock(
            ModIds.VULCANIZER,
            VulcanizerBlock::new,
            props -> props
                    .mapColor(MapColor.METAL)
                    .sound(BlockSoundSets.METAL)
                    .strength(3.5F, 6.0F)
                    .requiresCorrectToolForDrops()
                    .lightLevel(state -> state.getValue(VulcanizerBlock.LIT) ? 13 : 0)
    );

    public static final DeferredItem<BlockItem> VULCANIZER_ITEM = ModRegistries.ITEMS.registerSimpleBlockItem(
            VULCANIZER_BLOCK
    );

    // --- BlockEntityType ---
    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<VulcanizerBlockEntity>> VULCANIZER_BE =
            ModRegistries.BLOCK_ENTITIES.register(
                    ModIds.VULCANIZER,
                    () -> new BlockEntityType<>(VulcanizerBlockEntity::new, VULCANIZER_BLOCK.get())
            );

    // --- MenuType ---
    public static final DeferredHolder<MenuType<?>, MenuType<VulcanizerMenu>> VULCANIZER_MENU =
            ModRegistries.MENUS.register(
                    ModIds.VULCANIZER_MENU,
                    () -> new MenuType<>(VulcanizerMenu::new, FeatureFlags.VANILLA_SET)
            );

    // --- RecipeType & RecipeSerializer ---
    public static final DeferredHolder<RecipeType<?>, RecipeType<VulcanizerRecipe>> VULCANIZER_RECIPE_TYPE =
            ModRegistries.RECIPE_TYPES.register(
                    ModIds.VULCANIZER_RECIPE,
                    () -> RecipeType.simple(ModIds.id(ModIds.VULCANIZER_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<VulcanizerRecipe>> VULCANIZER_RECIPE_SERIALIZER =
            ModRegistries.RECIPE_SERIALIZERS.register(
                    ModIds.VULCANIZER_RECIPE,
                    VulcanizerRecipe::createSerializer
            );

    private MachineRegistry() {}

    /**
     * Triggers static initialization of all machine & ingredient registry entries.
     */
    public static void init() {
        // Static fields register into ModRegistries when this class is loaded.
    }

    /**
     * Registers NeoForge 26.4 Transfer capabilities (Fluid, Energy, Sided Items) for the Vulcanizer.
     * Wire onto {@code modEventBus.addListener(MachineRegistry::registerCapabilities)}.
     */
    public static void registerCapabilities(RegisterCapabilitiesEvent event) {
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                VULCANIZER_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                VULCANIZER_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                VULCANIZER_BE.get(),
                VulcanizerBlockEntity::getItemHandler
        );
    }
}
