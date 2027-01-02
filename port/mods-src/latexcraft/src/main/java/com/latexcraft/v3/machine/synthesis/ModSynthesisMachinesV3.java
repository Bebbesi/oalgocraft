package com.latexcraft.v3.machine.synthesis;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.BlockItem;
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
 * Self-contained Wave 1 V3 bootstrap registry for all 3 specialized synthesis machines, their
 * 10 exclusive reagent/core/pearl items, BlockEntityTypes, MenuTypes, RecipeTypes, RecipeSerializers,
 * and NeoForge 26.4 Transfer capabilities.
 *
 * <p>Dedicated-server safe: contains ZERO {@code net.minecraft.client.*} or {@code mezz.jei.*}
 * imports. Client screen binding is isolated in
 * {@code com.latexcraft.v3.machine.synthesis.client.ModSynthesisMachinesClientV3#registerClient(IEventBus)}.
 */
public final class ModSynthesisMachinesV3 {
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(SynthesisIdsV3.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(SynthesisIdsV3.MOD_ID);
    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, SynthesisIdsV3.MOD_ID);
    public static final DeferredRegister<MenuType<?>> MENUS =
            DeferredRegister.create(Registries.MENU, SynthesisIdsV3.MOD_ID);
    public static final DeferredRegister<RecipeType<?>> RECIPE_TYPES =
            DeferredRegister.create(Registries.RECIPE_TYPE, SynthesisIdsV3.MOD_ID);
    public static final DeferredRegister<RecipeSerializer<?>> RECIPE_SERIALIZERS =
            DeferredRegister.create(Registries.RECIPE_SERIALIZER, SynthesisIdsV3.MOD_ID);

    // -------------------------------------------------------------------------
    // 3 Specialized Latex-Tech Machine Blocks & BlockItems
    // -------------------------------------------------------------------------
    public static final DeferredBlock<BioResinSynthesizerBlock> BIO_RESIN_SYNTHESIZER_BLOCK =
            BLOCKS.registerBlock(
                    SynthesisIdsV3.BIO_RESIN_SYNTHESIZER,
                    BioResinSynthesizerBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_CYAN)
                            .sound(BlockSoundSets.METAL)
                            .strength(4.0F, 8.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(BioResinSynthesizerBlock.LIT) ? 14 : 4)
            );

    public static final DeferredItem<BlockItem> BIO_RESIN_SYNTHESIZER_ITEM =
            ITEMS.registerSimpleBlockItem(BIO_RESIN_SYNTHESIZER_BLOCK, props -> props.rarity(Rarity.UNCOMMON));

    public static final DeferredBlock<LatexSteelInfuserBlock> LATEX_STEEL_INFUSER_BLOCK =
            BLOCKS.registerBlock(
                    SynthesisIdsV3.LATEX_STEEL_INFUSER,
                    LatexSteelInfuserBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_PURPLE)
                            .sound(BlockSoundSets.NETHERITE_BLOCK)
                            .strength(5.5F, 14.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(LatexSteelInfuserBlock.LIT) ? 15 : 3)
            );

    public static final DeferredItem<BlockItem> LATEX_STEEL_INFUSER_ITEM =
            ITEMS.registerSimpleBlockItem(
                    LATEX_STEEL_INFUSER_BLOCK,
                    props -> props.rarity(Rarity.RARE).fireResistant()
            );

    public static final DeferredBlock<VacuumLatexCondenserBlock> VACUUM_LATEX_CONDENSER_BLOCK =
            BLOCKS.registerBlock(
                    SynthesisIdsV3.VACUUM_LATEX_CONDENSER,
                    VacuumLatexCondenserBlock::new,
                    props -> props
                            .mapColor(MapColor.METAL)
                            .sound(BlockSoundSets.METAL)
                            .strength(3.8F, 7.5F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> state.getValue(VacuumLatexCondenserBlock.LIT) ? 11 : 2)
            );

    public static final DeferredItem<BlockItem> VACUUM_LATEX_CONDENSER_ITEM =
            ITEMS.registerSimpleBlockItem(VACUUM_LATEX_CONDENSER_BLOCK, props -> props.rarity(Rarity.UNCOMMON));

    // -------------------------------------------------------------------------
    // 10 Exclusive Specialty Reagents, Conduit Cores, Weapon Blanks & Pearls
    // -------------------------------------------------------------------------
    public static final DeferredItem<SynthesisReagentItem> BIO_SYNTHESIZER_GEL = ITEMS.registerItem(
            SynthesisIdsV3.BIO_SYNTHESIZER_GEL,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.bio_synthesizer_gel",
                    "Synthesized bioluminescent elastomer gel pulsing with abyssal cyan luminescence.",
                    ChatFormatting.AQUA
            )
    );

    public static final DeferredItem<SynthesisReagentItem> BIO_SYNTHESIZER_LUMINOUS_RESIN = ITEMS.registerItem(
            SynthesisIdsV3.BIO_SYNTHESIZER_LUMINOUS_RESIN,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.bio_synthesizer_luminous_resin",
                    "Stabilized amber-phosphor polymer resin cured inside a Bioluminescent Resin Synthesizer.",
                    ChatFormatting.AQUA
            ),
            props -> props.rarity(Rarity.UNCOMMON)
    );

    public static final DeferredItem<SynthesisReagentItem> BIO_SYNTHESIZER_NEON_CORE = ITEMS.registerItem(
            SynthesisIdsV3.BIO_SYNTHESIZER_NEON_CORE,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.bio_synthesizer_neon_core",
                    "High-output bioluminescent conduit core powering neon structures and infusion coils.",
                    ChatFormatting.AQUA
            ),
            props -> props.rarity(Rarity.RARE)
    );

    public static final DeferredItem<SynthesisReagentItem> BIO_SYNTHESIZER_LIGHT_MODULE = ITEMS.registerItem(
            SynthesisIdsV3.BIO_SYNTHESIZER_LIGHT_MODULE,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.bio_synthesizer_light_module",
                    "Waterproof deep-sea illumination module engineered for aquatic latex relics and bases.",
                    ChatFormatting.AQUA
            ),
            props -> props.rarity(Rarity.UNCOMMON)
    );

    public static final DeferredItem<SynthesisReagentItem> INFUSION_CHAMBER_WEAPON_BLANK = ITEMS.registerItem(
            SynthesisIdsV3.INFUSION_CHAMBER_WEAPON_BLANK,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.infusion_chamber_weapon_blank",
                    "Forged rubber-steel armature awaiting pressurized boss-core infusion.",
                    ChatFormatting.LIGHT_PURPLE
            ),
            props -> props.rarity(Rarity.UNCOMMON)
    );

    public static final DeferredItem<SynthesisReagentItem> INFUSION_CHAMBER_COIL_CELL = ITEMS.registerItem(
            SynthesisIdsV3.INFUSION_CHAMBER_COIL_CELL,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.infusion_chamber_coil_cell",
                    "High-voltage elastomer induction coil channeling pressurized latex currents.",
                    ChatFormatting.LIGHT_PURPLE
            ),
            props -> props.rarity(Rarity.UNCOMMON)
    );

    public static final DeferredItem<SynthesisReagentItem> INFUSION_CHAMBER_RELIC_MATRIX = ITEMS.registerItem(
            SynthesisIdsV3.INFUSION_CHAMBER_RELIC_MATRIX,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.infusion_chamber_relic_matrix",
                    "Crystalline containment matrix engineered to bond boss trophies into ultimate relics.",
                    ChatFormatting.LIGHT_PURPLE
            ),
            props -> props.rarity(Rarity.RARE).fireResistant()
    );

    public static final DeferredItem<SynthesisReagentItem> INFUSION_CHAMBER_AETHER_CORE = ITEMS.registerItem(
            SynthesisIdsV3.INFUSION_CHAMBER_AETHER_CORE,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.infusion_chamber_aether_core",
                    "Hyper-pressurized elastomer-aether core forged at peak chamber pressure for sovereign weaponry.",
                    ChatFormatting.DARK_PURPLE
            ),
            props -> props.rarity(Rarity.EPIC).fireResistant()
    );

    public static final DeferredItem<SynthesisReagentItem> VACUUM_CONDENSER_RUBBER_PEARL = ITEMS.registerItem(
            SynthesisIdsV3.VACUUM_CONDENSER_RUBBER_PEARL,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.vacuum_condenser_rubber_pearl",
                    "Dense vulcanized rubber sphere condensed from atmospheric latex mist and tree sap.",
                    ChatFormatting.GREEN
            )
    );

    public static final DeferredItem<SynthesisReagentItem> VACUUM_CONDENSER_MIST_CANISTER = ITEMS.registerItem(
            SynthesisIdsV3.VACUUM_CONDENSER_MIST_CANISTER,
            props -> new SynthesisReagentItem(
                    props,
                    "tooltip.latexcraft.vacuum_condenser_mist_canister",
                    "Pressurized Latex Dimension vapor vial harvested by a Vacuum Latex Condenser.",
                    ChatFormatting.GREEN
            ),
            props -> props.stacksTo(16).rarity(Rarity.UNCOMMON)
    );

    // -------------------------------------------------------------------------
    // BlockEntityTypes (3)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<BioResinSynthesizerBlockEntity>>
            BIO_RESIN_SYNTHESIZER_BE = BLOCK_ENTITIES.register(
                    SynthesisIdsV3.BIO_RESIN_SYNTHESIZER,
                    () -> new BlockEntityType<>(
                            BioResinSynthesizerBlockEntity::new,
                            BIO_RESIN_SYNTHESIZER_BLOCK.get()
                    )
            );

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<LatexSteelInfuserBlockEntity>>
            LATEX_STEEL_INFUSER_BE = BLOCK_ENTITIES.register(
                    SynthesisIdsV3.LATEX_STEEL_INFUSER,
                    () -> new BlockEntityType<>(
                            LatexSteelInfuserBlockEntity::new,
                            LATEX_STEEL_INFUSER_BLOCK.get()
                    )
            );

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<VacuumLatexCondenserBlockEntity>>
            VACUUM_LATEX_CONDENSER_BE = BLOCK_ENTITIES.register(
                    SynthesisIdsV3.VACUUM_LATEX_CONDENSER,
                    () -> new BlockEntityType<>(
                            VacuumLatexCondenserBlockEntity::new,
                            VACUUM_LATEX_CONDENSER_BLOCK.get()
                    )
            );

    // -------------------------------------------------------------------------
    // MenuTypes (3)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<MenuType<?>, MenuType<BioResinSynthesizerMenu>> BIO_RESIN_SYNTHESIZER_MENU =
            MENUS.register(
                    SynthesisIdsV3.BIO_RESIN_SYNTHESIZER,
                    () -> new MenuType<>(BioResinSynthesizerMenu::new, FeatureFlags.VANILLA_SET)
            );

    public static final DeferredHolder<MenuType<?>, MenuType<LatexSteelInfuserMenu>> LATEX_STEEL_INFUSER_MENU =
            MENUS.register(
                    SynthesisIdsV3.LATEX_STEEL_INFUSER,
                    () -> new MenuType<>(LatexSteelInfuserMenu::new, FeatureFlags.VANILLA_SET)
            );

    public static final DeferredHolder<MenuType<?>, MenuType<VacuumLatexCondenserMenu>> VACUUM_LATEX_CONDENSER_MENU =
            MENUS.register(
                    SynthesisIdsV3.VACUUM_LATEX_CONDENSER,
                    () -> new MenuType<>(VacuumLatexCondenserMenu::new, FeatureFlags.VANILLA_SET)
            );

    // -------------------------------------------------------------------------
    // RecipeTypes & RecipeSerializers (2)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<RecipeType<?>, RecipeType<BioSynthesisRecipe>> BIO_SYNTHESIS_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    SynthesisIdsV3.RECIPE_BIO_SYNTHESIS,
                    () -> RecipeType.simple(SynthesisIdsV3.id(SynthesisIdsV3.RECIPE_BIO_SYNTHESIS))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<BioSynthesisRecipe>>
            BIO_SYNTHESIS_RECIPE_SERIALIZER = RECIPE_SERIALIZERS.register(
                    SynthesisIdsV3.RECIPE_BIO_SYNTHESIS,
                    BioSynthesisRecipe::createSerializer
            );

    public static final DeferredHolder<RecipeType<?>, RecipeType<LatexInfusionRecipe>> LATEX_INFUSION_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    SynthesisIdsV3.RECIPE_LATEX_INFUSION,
                    () -> RecipeType.simple(SynthesisIdsV3.id(SynthesisIdsV3.RECIPE_LATEX_INFUSION))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<LatexInfusionRecipe>>
            LATEX_INFUSION_RECIPE_SERIALIZER = RECIPE_SERIALIZERS.register(
                    SynthesisIdsV3.RECIPE_LATEX_INFUSION,
                    LatexInfusionRecipe::createSerializer
            );

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModSynthesisMachinesV3() {}

    /** Triggers static class loading cleanly. */
    public static void init() {}

    /**
     * Registers all synthesis machine DeferredRegisters and NeoForge 26.4 Transfer capabilities
     * onto the mod event bus (idempotent).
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
        modEventBus.addListener(ModSynthesisMachinesV3::registerCapabilities);
    }

    /** Registers Fluid, Energy, and Sided Item Transfer capabilities for all 3 synthesis machines. */
    public static void registerCapabilities(RegisterCapabilitiesEvent event) {
        // 1. Bioluminescent Resin Synthesizer
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                BIO_RESIN_SYNTHESIZER_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                BIO_RESIN_SYNTHESIZER_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                BIO_RESIN_SYNTHESIZER_BE.get(),
                BioResinSynthesizerBlockEntity::getItemHandler
        );

        // 2. Latex-Steel Infusion Chamber
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                LATEX_STEEL_INFUSER_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                LATEX_STEEL_INFUSER_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                LATEX_STEEL_INFUSER_BE.get(),
                LatexSteelInfuserBlockEntity::getItemHandler
        );

        // 3. Vacuum Latex Condenser
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                VACUUM_LATEX_CONDENSER_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                VACUUM_LATEX_CONDENSER_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                VACUUM_LATEX_CONDENSER_BE.get(),
                VacuumLatexCondenserBlockEntity::getItemHandler
        );
    }
}
