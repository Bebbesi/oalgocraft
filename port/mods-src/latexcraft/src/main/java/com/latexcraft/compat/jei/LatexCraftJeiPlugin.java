package com.latexcraft.compat.jei;

import com.latexcraft.ModIds;
import com.latexcraft.compat.jei.client.LatexJeiClientBridge;
import com.latexcraft.compat.jei.client.LatexJeiClientRecipeCache;
import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.machine.MachineRegistry;
import java.util.ArrayList;
import java.util.List;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.JeiPlugin;
import mezz.jei.api.constants.VanillaTypes;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.registration.IGuiHandlerRegistration;
import mezz.jei.api.registration.IRecipeCatalystRegistration;
import mezz.jei.api.registration.IRecipeCategoryRegistration;
import mezz.jei.api.registration.IRecipeRegistration;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;

/**
 * 100% soft-optional JEI 26.4 plugin for LatexCraft.
 *
 * <p>Discovered solely via {@link JeiPlugin} annotation scanning when JEI is installed; zero core
 * LatexCraft classes reference this plugin or any {@code mezz.jei.*} type.
 */
@JeiPlugin
public final class LatexCraftJeiPlugin implements IModPlugin {
    public static final Identifier PLUGIN_UID = ModIds.id("jei_plugin");

    private static final List<String> WEARABLE_INFO_IDS = List.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.RUBBER_STEEL_HELMET,
            ModIds.RUBBER_STEEL_CHESTPLATE,
            ModIds.RUBBER_STEEL_LEGGINGS,
            ModIds.RUBBER_STEEL_BOOTS
    );

    private static final List<String> GAS_MASK_INFO_IDS = List.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.FILTER_CARTRIDGE
    );

    private static final List<String> TRAP_AND_BOUNCE_INFO_IDS = List.of(
            ModIds.LATEX_GOO_TRAP,
            ModIds.PRESSURE_GOO_MINE,
            ModIds.SOLID_GOO_BLOCK,
            ModIds.RUBBER_BLOCK,
            ModIds.PADDED_LATEX_BLOCK,
            ModIds.GOO_SPRAYER,
            ModIds.LATEX_GOO_BALL
    );

    private static final List<String> COLLAR_AND_LEASH_INFO_IDS = List.of(
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR,
            ModIds.LATEX_LEASH,
            ModIds.TETHER_POST
    );

    private static final List<String> EXTRACTION_AND_IF_INFO_IDS = List.of(
            ModIds.LATEX_TAP,
            ModIds.LATEX_VAT,
            ModIds.VULCANIZER,
            ModIds.LIQUID_LATEX_BUCKET,
            ModIds.RAW_LATEX_BOTTLE
    );

    @Override
    public Identifier getPluginUid() {
        return PLUGIN_UID;
    }

    @Override
    public void registerCategories(IRecipeCategoryRegistration registration) {
        IGuiHelper guiHelper = registration.getJeiHelpers().getGuiHelper();
        registration.addRecipeCategories(
                new VulcanizerRecipeCategory(guiHelper),
                new LatexTapRecipeCategory(guiHelper)
        );
    }

    @Override
    public void registerRecipes(IRecipeRegistration registration) {
        registration.addRecipes(
                VulcanizerRecipeCategory.RECIPE_TYPE,
                LatexJeiClientRecipeCache.getVulcanizerRecipes()
        );

        registration.addRecipes(
                LatexTapRecipeCategory.RECIPE_TYPE,
                LatexTapJeiRecipe.buildDefaultRecipes(LatexJeiClientRecipeCache.getAllLogStacks())
        );

        registerIngredientInfo(
                registration,
                WEARABLE_INFO_IDS,
                Component.translatable("jei.latexcraft.info.wearables.dye_polish"),
                Component.translatable("jei.latexcraft.info.wearables.curios_fbx")
        );

        registerIngredientInfo(
                registration,
                GAS_MASK_INFO_IDS,
                Component.translatable("jei.latexcraft.info.gas_mask")
        );

        registerIngredientInfo(
                registration,
                TRAP_AND_BOUNCE_INFO_IDS,
                Component.translatable("jei.latexcraft.info.traps_bounce")
        );

        registerIngredientInfo(
                registration,
                COLLAR_AND_LEASH_INFO_IDS,
                Component.translatable("jei.latexcraft.info.collar_leash")
        );

        registerIngredientInfo(
                registration,
                EXTRACTION_AND_IF_INFO_IDS,
                Component.translatable("jei.latexcraft.info.extraction_if")
        );
    }

    @Override
    public void registerRecipeCatalysts(IRecipeCatalystRegistration registration) {
        if (MachineRegistry.VULCANIZER_BLOCK.isBound()) {
            registration.addCraftingStation(
                    VulcanizerRecipeCategory.RECIPE_TYPE,
                    MachineRegistry.VULCANIZER_BLOCK.get()
            );
        }

        if (FluidRegistry.LATEX_TAP.isBound()) {
            registration.addCraftingStation(
                    LatexTapRecipeCategory.RECIPE_TYPE,
                    FluidRegistry.LATEX_TAP.get()
            );
        }

        if (FluidRegistry.LATEX_VAT.isBound()) {
            registration.addCraftingStation(
                    LatexTapRecipeCategory.RECIPE_TYPE,
                    FluidRegistry.LATEX_VAT.get()
            );
        }
    }

    @Override
    public void registerGuiHandlers(IGuiHandlerRegistration registration) {
        LatexJeiClientBridge.registerGuiHandlers(registration);
    }

    private static void registerIngredientInfo(
            IRecipeRegistration registration,
            List<String> itemPaths,
            Component... infoPages
    ) {
        List<ItemStack> stacks = resolveStacks(itemPaths);
        if (!stacks.isEmpty()) {
            registration.addIngredientInfo(stacks, VanillaTypes.ITEM_STACK, infoPages);
        }
    }

    private static List<ItemStack> resolveStacks(List<String> itemPaths) {
        List<ItemStack> stacks = new ArrayList<>(itemPaths.size());
        for (String path : itemPaths) {
            BuiltInRegistries.ITEM.getOptional(ModIds.id(path))
                    .filter(item -> item != Items.AIR)
                    .map(ItemStack::new)
                    .ifPresent(stacks::add);
        }
        return stacks;
    }
}
