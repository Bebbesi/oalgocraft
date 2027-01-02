package com.latexcraft.v3.machine.vulcanizer.client.jei;

import com.latexcraft.compat.jei.VulcanizerRecipeCategory;
import com.latexcraft.v3.machine.vulcanizer.ModVulcanizerExtruderV3;
import com.latexcraft.v3.machine.vulcanizer.VulcanizerExtruderIds;
import com.latexcraft.v3.machine.vulcanizer.client.IndustrialVulcanizerScreen;
import com.latexcraft.v3.machine.vulcanizer.client.PolymerExtruderScreen;
import com.latexcraft.v3.machine.vulcanizer.client.VulcanizerExtruderClientRecipeCache;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.JeiPlugin;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.registration.IGuiHandlerRegistration;
import mezz.jei.api.registration.IRecipeCatalystRegistration;
import mezz.jei.api.registration.IRecipeCategoryRegistration;
import mezz.jei.api.registration.IRecipeRegistration;
import net.minecraft.resources.Identifier;

/**
 * 100% soft-optional, client-isolated JEI 26.4 plugin for the V3 Industrial Vulcanizer and
 * High-Pressure Polymer Extruder.
 *
 * <p>Lives strictly under {@code .client.jei} so dedicated servers never classload JEI or client
 * screens, and zero core classes reference any {@code mezz.jei.*} type.
 */
@JeiPlugin
public final class VulcanizerExtruderJeiPlugin implements IModPlugin {
    public static final Identifier PLUGIN_UID = VulcanizerExtruderIds.id("v3_vulcanizer_extruder_jei");

    @Override
    public Identifier getPluginUid() {
        return PLUGIN_UID;
    }

    @Override
    public void registerCategories(IRecipeCategoryRegistration registration) {
        IGuiHelper guiHelper = registration.getJeiHelpers().getGuiHelper();
        registration.addRecipeCategories(
                new IndustrialVulcanizerRecipeCategory(guiHelper),
                new PolymerExtruderRecipeCategory(guiHelper)
        );
    }

    @Override
    public void registerRecipes(IRecipeRegistration registration) {
        registration.addRecipes(
                IndustrialVulcanizerRecipeCategory.RECIPE_TYPE,
                VulcanizerExtruderClientRecipeCache.getIndustrialVulcanizerRecipes()
        );
        registration.addRecipes(
                PolymerExtruderRecipeCategory.RECIPE_TYPE,
                VulcanizerExtruderClientRecipeCache.getPolymerExtruderRecipes()
        );
    }

    @Override
    public void registerRecipeCatalysts(IRecipeCatalystRegistration registration) {
        if (ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_BLOCK.isBound()) {
            registration.addCraftingStation(
                    IndustrialVulcanizerRecipeCategory.RECIPE_TYPE,
                    ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_BLOCK.get()
            );
            registration.addCraftingStation(
                    VulcanizerRecipeCategory.RECIPE_TYPE,
                    ModVulcanizerExtruderV3.INDUSTRIAL_VULCANIZER_BLOCK.get()
            );
        }

        if (ModVulcanizerExtruderV3.POLYMER_EXTRUDER_BLOCK.isBound()) {
            registration.addCraftingStation(
                    PolymerExtruderRecipeCategory.RECIPE_TYPE,
                    ModVulcanizerExtruderV3.POLYMER_EXTRUDER_BLOCK.get()
            );
        }
    }

    @Override
    public void registerGuiHandlers(IGuiHandlerRegistration registration) {
        registration.addRecipeClickArea(
                IndustrialVulcanizerScreen.class,
                IndustrialVulcanizerScreen.ARROW_X,
                IndustrialVulcanizerScreen.ARROW_Y,
                IndustrialVulcanizerScreen.ARROW_W,
                IndustrialVulcanizerScreen.ARROW_H,
                IndustrialVulcanizerRecipeCategory.RECIPE_TYPE,
                VulcanizerRecipeCategory.RECIPE_TYPE
        );

        registration.addRecipeClickArea(
                PolymerExtruderScreen.class,
                PolymerExtruderScreen.ARROW_X,
                PolymerExtruderScreen.ARROW_Y,
                PolymerExtruderScreen.ARROW_W,
                PolymerExtruderScreen.ARROW_H,
                PolymerExtruderRecipeCategory.RECIPE_TYPE
        );
    }
}
