package com.latexcraft.v3.machine.synthesis.client.jei;

import com.latexcraft.v3.machine.synthesis.client.BioResinSynthesizerScreen;
import com.latexcraft.v3.machine.synthesis.client.LatexSteelInfuserScreen;
import com.latexcraft.v3.machine.synthesis.client.VacuumLatexCondenserScreen;
import mezz.jei.api.registration.IGuiHandlerRegistration;

/**
 * Client-only JEI GUI handler registration isolating screen references from common classes.
 */
public final class SynthesisJeiClientBridge {
    private SynthesisJeiClientBridge() {}

    public static void registerGuiHandlers(IGuiHandlerRegistration registration) {
        registration.addRecipeClickArea(
                BioResinSynthesizerScreen.class,
                BioResinSynthesizerScreen.ARROW_X,
                BioResinSynthesizerScreen.ARROW_Y,
                BioResinSynthesizerScreen.ARROW_W,
                BioResinSynthesizerScreen.ARROW_H,
                BioSynthesisRecipeCategory.RECIPE_TYPE
        );
        registration.addRecipeClickArea(
                LatexSteelInfuserScreen.class,
                LatexSteelInfuserScreen.ARROW_X,
                LatexSteelInfuserScreen.ARROW_Y,
                LatexSteelInfuserScreen.ARROW_W,
                LatexSteelInfuserScreen.ARROW_H,
                LatexInfusionRecipeCategory.RECIPE_TYPE
        );
        registration.addRecipeClickArea(
                VacuumLatexCondenserScreen.class,
                VacuumLatexCondenserScreen.ARROW_X,
                VacuumLatexCondenserScreen.ARROW_Y,
                VacuumLatexCondenserScreen.ARROW_W,
                VacuumLatexCondenserScreen.ARROW_H,
                VacuumCondenserRecipeCategory.RECIPE_TYPE
        );
    }
}
