package com.latexcraft.v3.machine.vulcanizer;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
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
 * Self-contained V3 registry module for the Industrial Vulcanizer, High-Pressure Polymer Extruder,
 * their 8 industrial component items, BlockEntities, Menus, RecipeTypes, RecipeSerializers, and
 * subtle non-spammy machine sounds.
 *
 * <p>100% dedicated-server safe: zero {@code net.minecraft.client.*} and zero {@code mezz.jei.*}
 * imports. Call {@link #register(IEventBus)} from {@code ModV3Bootstrap}.
 */
public final class ModVulcanizerExtruderV3 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(VulcanizerExtruderIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(VulcanizerExtruderIds.MOD_ID);
    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, VulcanizerExtruderIds.MOD_ID);
    public static final DeferredRegister<MenuType<?>> MENUS =
            DeferredRegister.create(Registries.MENU, VulcanizerExtruderIds.MOD_ID);
    public static final DeferredRegister<RecipeType<?>> RECIPE_TYPES =
            DeferredRegister.create(Registries.RECIPE_TYPE, VulcanizerExtruderIds.MOD_ID);
    public static final DeferredRegister<RecipeSerializer<?>> RECIPE_SERIALIZERS =
            DeferredRegister.create(Registries.RECIPE_SERIALIZER, VulcanizerExtruderIds.MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, VulcanizerExtruderIds.MOD_ID);

    // --- Flagship Blocks & BlockItems ---
    public static final DeferredBlock<IndustrialVulcanizerBlock> INDUSTRIAL_VULCANIZER_BLOCK =
            BLOCKS.registerBlock(
                    VulcanizerExtruderIds.INDUSTRIAL_VULCANIZER,
                    IndustrialVulcanizerBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .sound(BlockSoundSets.METAL)
                            .strength(4.5F, 10.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(IndustrialVulcanizerBlock.LIT) ? 14 : 0)
            );

    public static final DeferredItem<BlockItem> INDUSTRIAL_VULCANIZER_ITEM =
            ITEMS.registerSimpleBlockItem(
                    INDUSTRIAL_VULCANIZER_BLOCK,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    public static final DeferredBlock<PolymerExtruderBlock> POLYMER_EXTRUDER_BLOCK =
            BLOCKS.registerBlock(
                    VulcanizerExtruderIds.POLYMER_EXTRUDER,
                    PolymerExtruderBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .sound(BlockSoundSets.METAL)
                            .strength(4.5F, 10.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(PolymerExtruderBlock.LIT) ? 12 : 0)
            );

    public static final DeferredItem<BlockItem> POLYMER_EXTRUDER_ITEM =
            ITEMS.registerSimpleBlockItem(
                    POLYMER_EXTRUDER_BLOCK,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    // --- 8 Industrial Machine-Crafted Components ---
    public static final DeferredItem<Item> VULCANIZER_RUBBER_SHEET =
            ITEMS.registerSimpleItem(VulcanizerExtruderIds.VULCANIZER_RUBBER_SHEET);

    public static final DeferredItem<Item> VULCANIZER_HARDENED_CORE =
            ITEMS.registerItem(
                    VulcanizerExtruderIds.VULCANIZER_HARDENED_CORE,
                    Item::new,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    public static final DeferredItem<Item> VULCANIZER_ELASTOMER_PLATE =
            ITEMS.registerItem(
                    VulcanizerExtruderIds.VULCANIZER_ELASTOMER_PLATE,
                    Item::new,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    public static final DeferredItem<Item> POLYMER_EXTRUDER_CABLE =
            ITEMS.registerSimpleItem(VulcanizerExtruderIds.POLYMER_EXTRUDER_CABLE);

    public static final DeferredItem<Item> POLYMER_EXTRUDER_TUBING =
            ITEMS.registerSimpleItem(VulcanizerExtruderIds.POLYMER_EXTRUDER_TUBING);

    public static final DeferredItem<Item> POLYMER_EXTRUDER_ELASTIC_BAND =
            ITEMS.registerSimpleItem(VulcanizerExtruderIds.POLYMER_EXTRUDER_ELASTIC_BAND);

    public static final DeferredItem<Item> POLYMER_EXTRUDER_WEAPON_CHASSIS =
            ITEMS.registerItem(
                    VulcanizerExtruderIds.POLYMER_EXTRUDER_WEAPON_CHASSIS,
                    Item::new,
                    props -> props.rarity(Rarity.RARE)
            );

    public static final DeferredItem<Item> POLYMER_EXTRUDER_ARMOR_PLATE =
            ITEMS.registerItem(
                    VulcanizerExtruderIds.POLYMER_EXTRUDER_ARMOR_PLATE,
                    Item::new,
                    props -> props.rarity(Rarity.RARE)
            );

    // --- BlockEntityTypes ---
    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<IndustrialVulcanizerBlockEntity>> INDUSTRIAL_VULCANIZER_BE =
            BLOCK_ENTITIES.register(
                    VulcanizerExtruderIds.INDUSTRIAL_VULCANIZER,
                    () -> new BlockEntityType<>(IndustrialVulcanizerBlockEntity::new, INDUSTRIAL_VULCANIZER_BLOCK.get())
            );

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<PolymerExtruderBlockEntity>> POLYMER_EXTRUDER_BE =
            BLOCK_ENTITIES.register(
                    VulcanizerExtruderIds.POLYMER_EXTRUDER,
                    () -> new BlockEntityType<>(PolymerExtruderBlockEntity::new, POLYMER_EXTRUDER_BLOCK.get())
            );

    // --- MenuTypes ---
    public static final DeferredHolder<MenuType<?>, MenuType<IndustrialVulcanizerMenu>> INDUSTRIAL_VULCANIZER_MENU =
            MENUS.register(
                    VulcanizerExtruderIds.INDUSTRIAL_VULCANIZER,
                    () -> new MenuType<>(IndustrialVulcanizerMenu::new, FeatureFlags.VANILLA_SET)
            );

    public static final DeferredHolder<MenuType<?>, MenuType<PolymerExtruderMenu>> POLYMER_EXTRUDER_MENU =
            MENUS.register(
                    VulcanizerExtruderIds.POLYMER_EXTRUDER,
                    () -> new MenuType<>(PolymerExtruderMenu::new, FeatureFlags.VANILLA_SET)
            );

    // --- RecipeTypes & RecipeSerializers ---
    public static final DeferredHolder<RecipeType<?>, RecipeType<IndustrialVulcanizerRecipe>> INDUSTRIAL_VULCANIZING_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    VulcanizerExtruderIds.INDUSTRIAL_VULCANIZING_RECIPE,
                    () -> RecipeType.simple(VulcanizerExtruderIds.id(VulcanizerExtruderIds.INDUSTRIAL_VULCANIZING_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<IndustrialVulcanizerRecipe>> INDUSTRIAL_VULCANIZING_SERIALIZER =
            RECIPE_SERIALIZERS.register(
                    VulcanizerExtruderIds.INDUSTRIAL_VULCANIZING_RECIPE,
                    IndustrialVulcanizerRecipe::createSerializer
            );

    public static final DeferredHolder<RecipeType<?>, RecipeType<PolymerExtruderRecipe>> EXTRUDING_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    VulcanizerExtruderIds.EXTRUDING_RECIPE,
                    () -> RecipeType.simple(VulcanizerExtruderIds.id(VulcanizerExtruderIds.EXTRUDING_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<PolymerExtruderRecipe>> EXTRUDING_SERIALIZER =
            RECIPE_SERIALIZERS.register(
                    VulcanizerExtruderIds.EXTRUDING_RECIPE,
                    PolymerExtruderRecipe::createSerializer
            );

    // --- Subtle Machine Sounds ---
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_INDUSTRIAL_VULCANIZER_HUM =
            SOUNDS.register(
                    VulcanizerExtruderIds.SOUND_INDUSTRIAL_VULCANIZER_HUM,
                    () -> SoundEvent.createVariableRangeEvent(
                            VulcanizerExtruderIds.id(VulcanizerExtruderIds.SOUND_INDUSTRIAL_VULCANIZER_HUM))
            );

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_POLYMER_EXTRUDER_PRESS =
            SOUNDS.register(
                    VulcanizerExtruderIds.SOUND_POLYMER_EXTRUDER_PRESS,
                    () -> SoundEvent.createVariableRangeEvent(
                            VulcanizerExtruderIds.id(VulcanizerExtruderIds.SOUND_POLYMER_EXTRUDER_PRESS))
            );

    private ModVulcanizerExtruderV3() {}

    /**
     * Idempotently attaches all DeferredRegisters and NeoForge 26.4 Transfer capabilities to the
     * mod event bus.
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
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModVulcanizerExtruderV3::registerCapabilities);
    }

    /**
     * Registers NeoForge 26.4 Transfer capabilities (Fluid, Energy, Sided Items) for both flagship
     * machines.
     */
    public static void registerCapabilities(RegisterCapabilitiesEvent event) {
        // Industrial Vulcanizer: Fluid (liquid/molten latex) + Energy (FE) + Sided Items
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                INDUSTRIAL_VULCANIZER_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                INDUSTRIAL_VULCANIZER_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                INDUSTRIAL_VULCANIZER_BE.get(),
                IndustrialVulcanizerBlockEntity::getItemHandler
        );

        // High-Pressure Polymer Extruder: Energy (FE) + Sided Items
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                POLYMER_EXTRUDER_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                POLYMER_EXTRUDER_BE.get(),
                PolymerExtruderBlockEntity::getItemHandler
        );
    }
}
