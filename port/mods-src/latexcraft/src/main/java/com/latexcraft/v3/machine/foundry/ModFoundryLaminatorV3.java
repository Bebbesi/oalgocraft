package com.latexcraft.v3.machine.foundry;

import java.util.Optional;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.Fluids;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.capabilities.RegisterCapabilitiesEvent;
import net.neoforged.neoforge.fluids.FluidStack;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import net.neoforged.neoforge.transfer.fluid.FluidResource;

/**
 * Self-contained Wave-1 v3 registry module for the heavy steel &amp; molten-latex industrial machines:
 * <ol>
 *   <li>{@code latexcraft:molten_latex_foundry} ({@code latexcraft:molten_alloying})</li>
 *   <li>{@code latexcraft:steel_rubber_laminator} ({@code latexcraft:laminating})</li>
 * </ol>
 * plus their 12 forged/laminated high-tier structural, alloy, ballistic, and armor-lining outputs.
 *
 * <p>Dedicated-server safe: zero client imports and zero JEI imports. Client screens are registered
 * strictly via {@code com.latexcraft.v3.machine.foundry.client.FoundryLaminatorClientSetup#initClient(IEventBus)}.
 */
public final class ModFoundryLaminatorV3 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(FoundryLaminatorIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(FoundryLaminatorIds.MOD_ID);
    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, FoundryLaminatorIds.MOD_ID);
    public static final DeferredRegister<MenuType<?>> MENUS =
            DeferredRegister.create(Registries.MENU, FoundryLaminatorIds.MOD_ID);
    public static final DeferredRegister<RecipeType<?>> RECIPE_TYPES =
            DeferredRegister.create(Registries.RECIPE_TYPE, FoundryLaminatorIds.MOD_ID);
    public static final DeferredRegister<RecipeSerializer<?>> RECIPE_SERIALIZERS =
            DeferredRegister.create(Registries.RECIPE_SERIALIZER, FoundryLaminatorIds.MOD_ID);

    // --- Machine Blocks & Fire-Resistant BlockItems ---
    public static final DeferredBlock<MoltenFoundryBlock> MOLTEN_LATEX_FOUNDRY_BLOCK = BLOCKS.registerBlock(
            FoundryLaminatorIds.MOLTEN_LATEX_FOUNDRY,
            MoltenFoundryBlock::new,
            props -> props
                    .mapColor(MapColor.COLOR_BLACK)
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
                    .strength(5.0F, 24.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .lightLevel(state -> state.getValue(MoltenFoundryBlock.LIT) ? 14 : 0)
    );

    public static final DeferredItem<BlockItem> MOLTEN_LATEX_FOUNDRY_ITEM = ITEMS.registerSimpleBlockItem(
            MOLTEN_LATEX_FOUNDRY_BLOCK,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    public static final DeferredBlock<SteelLaminatorBlock> STEEL_RUBBER_LAMINATOR_BLOCK = BLOCKS.registerBlock(
            FoundryLaminatorIds.STEEL_RUBBER_LAMINATOR,
            SteelLaminatorBlock::new,
            props -> props
                    .mapColor(MapColor.METAL)
                    .sound(BlockSoundSets.METAL)
                    .strength(4.5F, 18.0F)
                    .requiresCorrectToolForDrops()
                    .noOcclusion()
                    .lightLevel(state -> state.getValue(SteelLaminatorBlock.LIT) ? 9 : 0)
    );

    public static final DeferredItem<BlockItem> STEEL_RUBBER_LAMINATOR_ITEM = ITEMS.registerSimpleBlockItem(
            STEEL_RUBBER_LAMINATOR_BLOCK,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    // --- Molten Foundry High-Tier Output Items (6) ---
    public static final DeferredItem<Item> MOLTEN_FOUNDRY_STEEL_INGOT = ITEMS.registerItem(
            FoundryLaminatorIds.MOLTEN_FOUNDRY_STEEL_INGOT,
            Item::new,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    public static final DeferredItem<Item> MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT = ITEMS.registerItem(
            FoundryLaminatorIds.MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT,
            Item::new,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    public static final DeferredItem<Item> MOLTEN_FOUNDRY_STRUCTURAL_BEAM = ITEMS.registerItem(
            FoundryLaminatorIds.MOLTEN_FOUNDRY_STRUCTURAL_BEAM,
            Item::new,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    public static final DeferredItem<Item> MOLTEN_FOUNDRY_ALLOY_ROD = ITEMS.registerItem(
            FoundryLaminatorIds.MOLTEN_FOUNDRY_ALLOY_ROD,
            Item::new,
            props -> props.fireResistant()
    );

    public static final DeferredItem<Item> MOLTEN_FOUNDRY_SLAG_CATALYST = ITEMS.registerItem(
            FoundryLaminatorIds.MOLTEN_FOUNDRY_SLAG_CATALYST,
            Item::new,
            props -> props.fireResistant()
    );

    public static final DeferredItem<Item> MOLTEN_FOUNDRY_TEMPERED_PLATE = ITEMS.registerItem(
            FoundryLaminatorIds.MOLTEN_FOUNDRY_TEMPERED_PLATE,
            Item::new,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    // --- Steel-Rubber Laminator Output Items (6) ---
    public static final DeferredItem<Item> STEEL_LAMINATOR_ARMORED_PLATE = ITEMS.registerItem(
            FoundryLaminatorIds.STEEL_LAMINATOR_ARMORED_PLATE,
            Item::new,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    public static final DeferredItem<Item> STEEL_LAMINATOR_BALLISTIC_MESH = ITEMS.registerItem(
            FoundryLaminatorIds.STEEL_LAMINATOR_BALLISTIC_MESH,
            Item::new,
            props -> props.rarity(Rarity.UNCOMMON).fireResistant()
    );

    public static final DeferredItem<Item> STEEL_LAMINATOR_CONTAINMENT_BULKHEAD = ITEMS.registerItem(
            FoundryLaminatorIds.STEEL_LAMINATOR_CONTAINMENT_BULKHEAD,
            Item::new,
            props -> props.rarity(Rarity.RARE).fireResistant()
    );

    public static final DeferredItem<Item> STEEL_LAMINATOR_BOSS_ARMOR_LINING = ITEMS.registerItem(
            FoundryLaminatorIds.STEEL_LAMINATOR_BOSS_ARMOR_LINING,
            Item::new,
            props -> props.rarity(Rarity.RARE).fireResistant()
    );

    public static final DeferredItem<Item> STEEL_LAMINATOR_COMPOSITE_SHEET = ITEMS.registerItem(
            FoundryLaminatorIds.STEEL_LAMINATOR_COMPOSITE_SHEET,
            Item::new,
            props -> props.fireResistant()
    );

    public static final DeferredItem<Item> STEEL_LAMINATOR_HYDRAULIC_SEAL = ITEMS.registerItem(
            FoundryLaminatorIds.STEEL_LAMINATOR_HYDRAULIC_SEAL,
            Item::new,
            props -> props.fireResistant()
    );

    // --- BlockEntityTypes ---
    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<MoltenFoundryBlockEntity>> MOLTEN_LATEX_FOUNDRY_BE =
            BLOCK_ENTITIES.register(
                    FoundryLaminatorIds.MOLTEN_LATEX_FOUNDRY,
                    () -> new BlockEntityType<>(MoltenFoundryBlockEntity::new, MOLTEN_LATEX_FOUNDRY_BLOCK.get())
            );

    public static final DeferredHolder<BlockEntityType<?>, BlockEntityType<SteelLaminatorBlockEntity>> STEEL_RUBBER_LAMINATOR_BE =
            BLOCK_ENTITIES.register(
                    FoundryLaminatorIds.STEEL_RUBBER_LAMINATOR,
                    () -> new BlockEntityType<>(SteelLaminatorBlockEntity::new, STEEL_RUBBER_LAMINATOR_BLOCK.get())
            );

    // --- MenuTypes ---
    public static final DeferredHolder<MenuType<?>, MenuType<MoltenFoundryMenu>> MOLTEN_LATEX_FOUNDRY_MENU =
            MENUS.register(
                    FoundryLaminatorIds.MOLTEN_LATEX_FOUNDRY,
                    () -> new MenuType<>(MoltenFoundryMenu::new, FeatureFlags.VANILLA_SET)
            );

    public static final DeferredHolder<MenuType<?>, MenuType<SteelLaminatorMenu>> STEEL_RUBBER_LAMINATOR_MENU =
            MENUS.register(
                    FoundryLaminatorIds.STEEL_RUBBER_LAMINATOR,
                    () -> new MenuType<>(SteelLaminatorMenu::new, FeatureFlags.VANILLA_SET)
            );

    // --- RecipeTypes & RecipeSerializers ---
    public static final DeferredHolder<RecipeType<?>, RecipeType<MoltenAlloyingRecipe>> MOLTEN_ALLOYING_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    FoundryLaminatorIds.MOLTEN_ALLOYING_RECIPE,
                    () -> RecipeType.simple(FoundryLaminatorIds.id(FoundryLaminatorIds.MOLTEN_ALLOYING_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<MoltenAlloyingRecipe>> MOLTEN_ALLOYING_RECIPE_SERIALIZER =
            RECIPE_SERIALIZERS.register(
                    FoundryLaminatorIds.MOLTEN_ALLOYING_RECIPE,
                    MoltenAlloyingRecipe::createSerializer
            );

    public static final DeferredHolder<RecipeType<?>, RecipeType<LaminatingRecipe>> LAMINATING_RECIPE_TYPE =
            RECIPE_TYPES.register(
                    FoundryLaminatorIds.LAMINATING_RECIPE,
                    () -> RecipeType.simple(FoundryLaminatorIds.id(FoundryLaminatorIds.LAMINATING_RECIPE))
            );

    public static final DeferredHolder<RecipeSerializer<?>, RecipeSerializer<LaminatingRecipe>> LAMINATING_RECIPE_SERIALIZER =
            RECIPE_SERIALIZERS.register(
                    FoundryLaminatorIds.LAMINATING_RECIPE,
                    LaminatingRecipe::createSerializer
            );

    /** Lazy holder isolating MC Identifier/TagKey construction from pure-Java unit tests. */
    private static final class MoltenRuntimeIds {
        static final TagKey<Fluid> MOLTEN_LATEX_TAG = TagKey.create(
                Registries.FLUID,
                FoundryLaminatorIds.id(FoundryLaminatorIds.MOLTEN_LATEX_TAG_PATH)
        );
        static final TagKey<Fluid> COMMON_MOLTEN_LATEX_TAG = TagKey.create(
                Registries.FLUID,
                Identifier.fromNamespaceAndPath("c", FoundryLaminatorIds.MOLTEN_LATEX_TAG_PATH)
        );
        static final Identifier MOLTEN_PRIMARY_ID = Identifier.parse(FoundryLaminatorIds.MOLTEN_LATEX_FLUID_PRIMARY);
        static final Identifier MOLTEN_FLOWING_ID = Identifier.parse(FoundryLaminatorIds.MOLTEN_LATEX_FLUID_FLOWING);
        static final Identifier MOLTEN_ALT_ID = Identifier.parse(FoundryLaminatorIds.MOLTEN_LATEX_FLUID_ALT);
        static final Identifier MOLTEN_ALT_FLOWING_ID = Identifier.parse(FoundryLaminatorIds.MOLTEN_LATEX_FLUID_ALT_FLOWING);
        static final Identifier MOLTEN_BUCKET_ID = Identifier.parse(FoundryLaminatorIds.MOLTEN_LATEX_BUCKET_PRIMARY);
    }

    private ModFoundryLaminatorV3() {}

    /**
     * Idempotent bootstrap entrypoint called by {@code ModV3Bootstrap}. Attaches all DeferredRegisters
     * and NeoForge 26.4 Transfer capability listeners to the mod event bus.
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
        modEventBus.addListener(ModFoundryLaminatorV3::registerCapabilities);
    }

    /**
     * Registers NeoForge 26.4 Fluid, Energy, and Sided Item capabilities for both machines.
     */
    public static void registerCapabilities(RegisterCapabilitiesEvent event) {
        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                MOLTEN_LATEX_FOUNDRY_BE.get(),
                (be, side) -> be.getMoltenTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                MOLTEN_LATEX_FOUNDRY_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                MOLTEN_LATEX_FOUNDRY_BE.get(),
                MoltenFoundryBlockEntity::getItemHandler
        );

        event.registerBlockEntity(
                Capabilities.Fluid.BLOCK,
                STEEL_RUBBER_LAMINATOR_BE.get(),
                (be, side) -> be.getFluidTank()
        );
        event.registerBlockEntity(
                Capabilities.Energy.BLOCK,
                STEEL_RUBBER_LAMINATOR_BE.get(),
                (be, side) -> be.getEnergyStorage()
        );
        event.registerBlockEntity(
                Capabilities.Item.BLOCK,
                STEEL_RUBBER_LAMINATOR_BE.get(),
                SteelLaminatorBlockEntity::getItemHandler
        );
    }

    /**
     * Returns {@code true} if {@code fluid} is Molten Black Latex Lava (canonical ID or
     * {@code #latexcraft:molten_latex} fluid tag).
     */
    public static boolean isMoltenLatexFluid(Fluid fluid) {
        if (fluid == null || fluid == Fluids.EMPTY) {
            return false;
        }
        Identifier key = BuiltInRegistries.FLUID.getKey(fluid);
        if (MoltenRuntimeIds.MOLTEN_PRIMARY_ID.equals(key)
                || MoltenRuntimeIds.MOLTEN_FLOWING_ID.equals(key)
                || MoltenRuntimeIds.MOLTEN_ALT_ID.equals(key)
                || MoltenRuntimeIds.MOLTEN_ALT_FLOWING_ID.equals(key)) {
            return true;
        }
        var holder = BuiltInRegistries.FLUID.wrapAsHolder(fluid);
        return holder.is(MoltenRuntimeIds.MOLTEN_LATEX_TAG)
                || holder.is(MoltenRuntimeIds.COMMON_MOLTEN_LATEX_TAG);
    }

    public static boolean isMoltenLatexFluid(FluidStack stack) {
        return stack != null && !stack.isEmpty() && isMoltenLatexFluid(stack.getFluid());
    }

    public static boolean isMoltenLatexFluid(FluidResource resource) {
        return resource != null && !resource.isEmpty() && isMoltenLatexFluid(resource.getFluid());
    }

    /**
     * Resolves the registered Molten Black Latex Lava source fluid if present in the fluid registry.
     */
    public static Optional<Fluid> getPreferredMoltenLatexFluid() {
        Optional<Fluid> primary = BuiltInRegistries.FLUID.getOptional(MoltenRuntimeIds.MOLTEN_PRIMARY_ID)
                .filter(f -> f != Fluids.EMPTY);
        if (primary.isPresent()) {
            return primary;
        }
        return BuiltInRegistries.FLUID.getOptional(MoltenRuntimeIds.MOLTEN_ALT_ID)
                .filter(f -> f != Fluids.EMPTY);
    }

    /**
     * Resolves the registered Molten Black Latex Lava bucket item if present in the item registry.
     */
    public static Optional<Item> getMoltenLatexBucketItem() {
        return BuiltInRegistries.ITEM.getOptional(MoltenRuntimeIds.MOLTEN_BUCKET_ID);
    }

    public static TagKey<Fluid> moltenLatexFluidTag() {
        return MoltenRuntimeIds.MOLTEN_LATEX_TAG;
    }
}
