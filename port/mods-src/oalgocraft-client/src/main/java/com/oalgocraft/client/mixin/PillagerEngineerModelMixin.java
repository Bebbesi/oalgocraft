package com.oalgocraft.client.mixin;

import com.example.cr_aero_structures.client.model.PillagerEngineerModel;
import com.oalgocraft.client.render.PillagerEngineerGeometry;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Replaces the empty 0-cube {@link LayerDefinition} returned by Create Aeronautics Structures'
 * {@link PillagerEngineerModel#createBodyLayer()} with the reconstructed 14-cube geometry from
 * {@link PillagerEngineerGeometry} so {@code cr_aero_structures:pillager_engineer} renders visibly.
 */
@Pseudo
@Mixin(value = PillagerEngineerModel.class, remap = false)
public abstract class PillagerEngineerModelMixin {
    @Inject(method = "createBodyLayer", at = @At("RETURN"), cancellable = true, remap = false)
    private static void oalgocraft$providePillagerEngineerBodyLayer(CallbackInfoReturnable<LayerDefinition> cir) {
        cir.setReturnValue(PillagerEngineerGeometry.createBodyLayer());
    }
}
