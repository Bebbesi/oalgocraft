package com.latexcraft.v3.machine.foundry.client.jei;

import com.latexcraft.v3.machine.foundry.FoundryLaminatorIds;
import com.latexcraft.v3.machine.foundry.ModFoundryLaminatorV3;
import com.latexcraft.v3.machine.foundry.client.FoundryLaminatorClientRecipeCache;
import com.latexcraft.v3.machine.foundry.client.MoltenFoundryScreen;
import com.latexcraft.v3.machine.foundry.client.SteelLaminatorScreen;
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
 * 100% soft-optional JEI 26.4 plugin for the Molten Latex Foundry and Steel-Rubber Laminator.
 *
 * <p>Isolated inside {@code .client.jei} so dedicated servers never touch client screens and
 * core classes never load {@code mezz.jei.*} types when JEI is absent.
 */
@JeiPlugin
public final class FoundryLaminatorJeiPlugin implements IModPlugin {
    public static final Identifier PLUGIN_UID = FoundryLaminatorIds.id("foundry_laminator_jei");

    @Override
    public Identifier getPluginUid() {
        return PLUGIN_UID;
    }

    @Override
    public void registerCategories(IRecipeCategoryRegistration registration) {
        IGuiHelper guiHelper = registration.getJeiHelpers().getGuiHelper();
        registration.addRecipeCategories(
                new MoltenAlloyingRecipeCategory(guiHelper),
                new LaminatingRecipeCategory(guiHelper)
        );
    }

    @Override
    public void registerRecipes(IRecipeRegistration registration) {
        registration.addRecipes(
                MoltenAlloyingRecipeCategory.RECIPE_TYPE,
                FoundryLaminatorClientRecipeCache.getMoltenAlloyingRecipes()
        );
        registration.addRecipes(
                LaminatingRecipeCategory.RECIPE_TYPE,
                FoundryLaminatorClientRecipeCache.getLaminatingRecipes()
        );

        registerInfo(
                registration,
                List.of(
                        FoundryLaminatorIds.MOLTEN_LATEX_FOUNDRY,
                        FoundryLaminatorIds.MOLTEN_FOUNDRY_STEEL_INGOT,
                        FoundryLaminatorIds.MOLTEN_FOUNDRY_OBSIDIAN_RUBBER_INGOT,
                        FoundryLaminatorIds.MOLTEN_FOUNDRY_STRUCTURAL_BEAM
                ),
                Component.translatable("jei.latexcraft.info.molten_foundry")
        );

        registerInfo(
                registration,
                List.of(
                        FoundryLaminatorIds.STEEL_RUBBER_LAMINATOR,
                        FoundryLaminatorIds.STEEL_LAMINATOR_ARMORED_PLATE,
                        FoundryLaminatorIds.STEEL_LAMINATOR_BALLISTIC_MESH,
                        FoundryLaminatorIds.STEEL_LAMINATOR_CONTAINMENT_BULKHEAD,
                        FoundryLaminatorIds.STEEL_LAMINATOR_BOSS_ARMOR_LINING
                ),
                Component.translatable("jei.latexcraft.info.steel_laminator")
        );
    }

    @Override
    public void registerRecipeCatalysts(IRecipeCatalystRegistration registration) {
        if (ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_BLOCK.isBound()) {
            registration.addCraftingStation(
                    MoltenAlloyingRecipeCategory.RECIPE_TYPE,
                    ModFoundryLaminatorV3.MOLTEN_LATEX_FOUNDRY_BLOCK.get()
            );
        }
        if (ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_BLOCK.isBound()) {
            registration.addCraftingStation(
                    LaminatingRecipeCategory.RECIPE_TYPE,
                    ModFoundryLaminatorV3.STEEL_RUBBER_LAMINATOR_BLOCK.get()
            );
        }
    }

    @Override
    public void registerGuiHandlers(IGuiHandlerRegistration registration) {
        registration.addRecipeClickArea(
                MoltenFoundryScreen.class,
                MoltenFoundryScreen.ARROW_X,
                MoltenFoundryScreen.ARROW_Y,
                MoltenFoundryScreen.ARROW_W,
                MoltenFoundryScreen.ARROW_H,
                MoltenAlloyingRecipeCategory.RECIPE_TYPE
        );
        registration.addRecipeClickArea(
                SteelLaminatorScreen.class,
                SteelLaminatorScreen.ARROW_X,
                SteelLaminatorScreen.ARROW_Y,
                SteelLaminatorScreen.ARROW_W,
                SteelLaminatorScreen.ARROW_H,
                LaminatingRecipeCategory.RECIPE_TYPE
        );
    }

    private static void registerInfo(IRecipeRegistration registration, List<String> paths, Component... pages) {
        List<ItemStack> stacks = new ArrayList<>(paths.size());
        for (String path : paths) {
            BuiltInRegistries.ITEM.getOptional(FoundryLaminatorIds.id(path))
                    .filter(item -> item != Items.AIR)
                    .map(ItemStack::new)
                    .ifPresent(stacks::add);
        }
        if (!stacks.isEmpty()) {
            registration.addIngredientInfo(stacks, VanillaTypes.ITEM_STACK, pages);
        }
    }
}
