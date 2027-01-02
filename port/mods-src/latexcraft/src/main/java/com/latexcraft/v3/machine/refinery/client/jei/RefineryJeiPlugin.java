package com.latexcraft.v3.machine.refinery.client.jei;

import com.latexcraft.v3.machine.refinery.RefineryIds;
import com.latexcraft.v3.machine.refinery.RefineryMachinesV3;
import com.latexcraft.v3.machine.refinery.client.CuringAutoclaveScreen;
import com.latexcraft.v3.machine.refinery.client.PolymerCentrifugeScreen;
import mezz.jei.api.IModPlugin;
import mezz.jei.api.JeiPlugin;
import mezz.jei.api.constants.VanillaTypes;
import mezz.jei.api.helpers.IGuiHelper;
import mezz.jei.api.registration.IGuiHandlerRegistration;
import mezz.jei.api.registration.IRecipeCatalystRegistration;
import mezz.jei.api.registration.IRecipeCategoryRegistration;
import mezz.jei.api.registration.IRecipeRegistration;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;

/**
 * 100% soft-optional, client-isolated JEI 26.4 plugin for the LatexCraft V3 Refinery machines
 * ({@code polymer_centrifuge} and {@code curing_autoclave}).
 *
 * <p>Lives exclusively inside {@code .client.jei} so dedicated servers never load any
 * {@code mezz.jei.*} or {@code net.minecraft.client.*} bytecode.
 */
@JeiPlugin
public final class RefineryJeiPlugin implements IModPlugin {
    public static final Identifier PLUGIN_UID = RefineryIds.id("refinery_jei_plugin");

    @Override
    public Identifier getPluginUid() {
        return PLUGIN_UID;
    }

    @Override
    public void registerCategories(IRecipeCategoryRegistration registration) {
        IGuiHelper guiHelper = registration.getJeiHelpers().getGuiHelper();
        registration.addRecipeCategories(
                new PolymerCentrifugeJeiCategory(guiHelper),
                new CuringAutoclaveJeiCategory(guiHelper)
        );
    }

    @Override
    public void registerRecipes(IRecipeRegistration registration) {
        registration.addRecipes(
                PolymerCentrifugeJeiCategory.RECIPE_TYPE,
                RefineryJeiClientCache.getCentrifugeRecipes()
        );
        registration.addRecipes(
                CuringAutoclaveJeiCategory.RECIPE_TYPE,
                RefineryJeiClientCache.getAutoclaveRecipes()
        );

        if (RefineryMachinesV3.POLYMER_CENTRIFUGE_BLOCK.isBound()) {
            registration.addIngredientInfo(
                    new ItemStack(RefineryMachinesV3.POLYMER_CENTRIFUGE_BLOCK.get()),
                    VanillaTypes.ITEM_STACK,
                    Component.translatable("jei.latexcraft.info.polymer_centrifuge")
            );
        }
        if (RefineryMachinesV3.CURING_AUTOCLAVE_BLOCK.isBound()) {
            registration.addIngredientInfo(
                    new ItemStack(RefineryMachinesV3.CURING_AUTOCLAVE_BLOCK.get()),
                    VanillaTypes.ITEM_STACK,
                    Component.translatable("jei.latexcraft.info.curing_autoclave")
            );
        }
    }

    @Override
    public void registerRecipeCatalysts(IRecipeCatalystRegistration registration) {
        if (RefineryMachinesV3.POLYMER_CENTRIFUGE_BLOCK.isBound()) {
            registration.addCraftingStation(
                    PolymerCentrifugeJeiCategory.RECIPE_TYPE,
                    RefineryMachinesV3.POLYMER_CENTRIFUGE_BLOCK.get()
            );
        }
        if (RefineryMachinesV3.CURING_AUTOCLAVE_BLOCK.isBound()) {
            registration.addCraftingStation(
                    CuringAutoclaveJeiCategory.RECIPE_TYPE,
                    RefineryMachinesV3.CURING_AUTOCLAVE_BLOCK.get()
            );
        }
    }

    @Override
    public void registerGuiHandlers(IGuiHandlerRegistration registration) {
        registration.addRecipeClickArea(
                PolymerCentrifugeScreen.class,
                PolymerCentrifugeScreen.JEI_CLICK_X,
                PolymerCentrifugeScreen.JEI_CLICK_Y,
                PolymerCentrifugeScreen.JEI_CLICK_W,
                PolymerCentrifugeScreen.JEI_CLICK_H,
                PolymerCentrifugeJeiCategory.RECIPE_TYPE
        );
        registration.addRecipeClickArea(
                CuringAutoclaveScreen.class,
                CuringAutoclaveScreen.JEI_CLICK_X,
                CuringAutoclaveScreen.JEI_CLICK_Y,
                CuringAutoclaveScreen.JEI_CLICK_W,
                CuringAutoclaveScreen.JEI_CLICK_H,
                CuringAutoclaveJeiCategory.RECIPE_TYPE
        );
    }
}
