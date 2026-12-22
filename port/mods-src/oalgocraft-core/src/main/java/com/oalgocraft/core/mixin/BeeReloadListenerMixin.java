package com.oalgocraft.core.mixin;

import com.google.gson.JsonObject;
import com.oalgocraft.core.compat.ProductiveBeesConditions;
import java.util.Map;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/** Lets {@link ProductiveBeesConditions} replace the bees that {@code productivebees:bee_exists} checks. */
@Pseudo
@Mixin(targets = "cy.jdkdigital.productivebees.setup.BeeReloadListener")
public abstract class BeeReloadListenerMixin implements ProductiveBeesConditions.BeeDefinitionHolder {
    @Shadow(remap = false)
    private Map<String, JsonObject> BEE_CONDITIONS;

    @Override
    public void oalgocraft$setBeeDefinitions(Map<String, JsonObject> definitions) {
        BEE_CONDITIONS = definitions;
    }
}
