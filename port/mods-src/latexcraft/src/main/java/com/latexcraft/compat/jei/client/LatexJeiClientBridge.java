package com.latexcraft.compat.jei.client;

import com.latexcraft.compat.jei.VulcanizerRecipeCategory;
import com.latexcraft.machine.client.VulcanizerScreen;
import mezz.jei.api.registration.IGuiHandlerRegistration;

/**
 * Client-only JEI GUI handler helper isolating {@link VulcanizerScreen} references inside the
 * {@code .client} subpackage. Only classloaded when JEI discovers {@code LatexCraftJeiPlugin}.
 */
public final class LatexJeiClientBridge {
    // Matches VulcanizerScreen ARROW_X=92, ARROW_Y=37, ARROW_W=26, ARROW_H=12
    private static final int VULCANIZER_ARROW_X = 92;
    private static final int VULCANIZER_ARROW_Y = 37;
    private static final int VULCANIZER_ARROW_W = 26;
    private static final int VULCANIZER_ARROW_H = 12;

    private LatexJeiClientBridge() {}

    public static void registerGuiHandlers(IGuiHandlerRegistration registration) {
        registration.addRecipeClickArea(
                VulcanizerScreen.class,
                VULCANIZER_ARROW_X,
                VULCANIZER_ARROW_Y,
                VULCANIZER_ARROW_W,
                VULCANIZER_ARROW_H,
                VulcanizerRecipeCategory.RECIPE_TYPE
        );
    }
}
