package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.v3.machine.synthesis.ModSynthesisMachinesV3;
import com.latexcraft.v3.machine.synthesis.SynthesisIdsV3;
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
 * 100% soft-optional, client-scoped JEI 26.4 plugin for the Wave 1 V3 Synthesis Machines:
 * <ul>
 *   <li>Bioluminescent Resin Synthesizer ({@code latexcraft:bio_synthesis})</li>
 *   <li>Latex-Steel Infusion Chamber ({@code latexcraft:latex_infusion})</li>
 *   <li>Vacuum Latex Condenser ({@code latexcraft:vacuum_condensing})</li>
 * </ul>
 *
 * <p>Lives strictly under {@code .client.jei} so dedicated servers never classload JEI or client
 * screens, and zero common classes reference this package.
 */
@JeiPlugin
public final class SynthesisMachinesJeiPlugin implements IModPlugin {
    public static final Identifier PLUGIN_UID = SynthesisIdsV3.id("synthesis_jei_plugin");

    @Override
    public Identifier getPluginUid() {
        return PLUGIN_UID;
    }

    @Override
    public void registerCategories(IRecipeCategoryRegistration registration) {
        IGuiHelper guiHelper = registration.getJeiHelpers().getGuiHelper();
        registration.addRecipeCategories(
                new BioSynthesisRecipeCategory(guiHelper),
                new LatexInfusionRecipeCategory(guiHelper),
                new VacuumCondenserRecipeCategory(guiHelper)
        );
    }

    @Override
    public void registerRecipes(IRecipeRegistration registration) {
        registration.addRecipes(
                BioSynthesisRecipeCategory.RECIPE_TYPE,
                SynthesisJeiClientCache.getBioSynthesisRecipes()
        );
        registration.addRecipes(
                LatexInfusionRecipeCategory.RECIPE_TYPE,
                SynthesisJeiClientCache.getLatexInfusionRecipes()
        );
        registration.addRecipes(
                VacuumCondenserRecipeCategory.RECIPE_TYPE,
                VacuumCondenserJeiRecipe.buildDefaultRecipes()
        );

        registerInfo(
                registration,
                List.of(
                        SynthesisIdsV3.BIO_RESIN_SYNTHESIZER,
                        SynthesisIdsV3.BIO_SYNTHESIZER_GEL,
                        SynthesisIdsV3.BIO_SYNTHESIZER_NEON_CORE,
                        SynthesisIdsV3.BIO_SYNTHESIZER_LIGHT_MODULE
                ),
                Component.translatable("jei.latexcraft.info.bio_synthesizer")
        );
        registerInfo(
                registration,
                List.of(
                        SynthesisIdsV3.LATEX_STEEL_INFUSER,
                        SynthesisIdsV3.INFUSION_CHAMBER_WEAPON_BLANK,
                        SynthesisIdsV3.INFUSION_CHAMBER_RELIC_MATRIX,
                        SynthesisIdsV3.INFUSION_CHAMBER_AETHER_CORE
                ),
                Component.translatable("jei.latexcraft.info.infusion_chamber")
        );
        registerInfo(
                registration,
                List.of(
                        SynthesisIdsV3.VACUUM_LATEX_CONDENSER,
                        SynthesisIdsV3.VACUUM_CONDENSER_RUBBER_PEARL,
                        SynthesisIdsV3.VACUUM_CONDENSER_MIST_CANISTER
                ),
                Component.translatable("jei.latexcraft.info.vacuum_condenser")
        );
    }

    @Override
    public void registerRecipeCatalysts(IRecipeCatalystRegistration registration) {
        if (ModSynthesisMachinesV3.BIO_RESIN_SYNTHESIZER_BLOCK.isBound()) {
            registration.addCraftingStation(
                    BioSynthesisRecipeCategory.RECIPE_TYPE,
                    ModSynthesisMachinesV3.BIO_RESIN_SYNTHESIZER_BLOCK.get()
            );
        }
        if (ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_BLOCK.isBound()) {
            registration.addCraftingStation(
                    LatexInfusionRecipeCategory.RECIPE_TYPE,
                    ModSynthesisMachinesV3.LATEX_STEEL_INFUSER_BLOCK.get()
            );
        }
        if (ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_BLOCK.isBound()) {
            registration.addCraftingStation(
                    VacuumCondenserRecipeCategory.RECIPE_TYPE,
                    ModSynthesisMachinesV3.VACUUM_LATEX_CONDENSER_BLOCK.get()
            );
        }
    }

    @Override
    public void registerGuiHandlers(IGuiHandlerRegistration registration) {
        SynthesisJeiClientBridge.registerGuiHandlers(registration);
    }

    private static void registerInfo(
            IRecipeRegistration registration, List<String> paths, Component... infoPages
    ) {
        List<ItemStack> stacks = new ArrayList<>(paths.size());
        for (String path : paths) {
            BuiltInRegistries.ITEM.getOptional(SynthesisIdsV3.id(path))
                    .filter(item -> item != Items.AIR)
                    .map(ItemStack::new)
                    .ifPresent(stacks::add);
        }
        if (!stacks.isEmpty()) {
            registration.addIngredientInfo(stacks, VanillaTypes.ITEM_STACK, infoPages);
        }
    }
}
