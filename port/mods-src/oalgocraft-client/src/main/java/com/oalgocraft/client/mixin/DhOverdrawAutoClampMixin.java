package com.oalgocraft.client.mixin;

import com.oalgocraft.client.dh.DhHorizonPolicy;
import com.seibel.distanthorizons.core.config.Config;
import com.seibel.distanthorizons.core.util.RenderUtil;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Clamps Distant Horizons' AUTO overdrawPrevention factor to at most 0.30f so non-shader
 * sessions do not clip near LODs at 0.90f and expose a void gap behind vanilla chunks.
 * Preserves manual positive overdrawPrevention, Iris shader mode (0.20f), and fast-movement
 * dynamic reduction (&lt; 0.30f).
 */
@Mixin(value = RenderUtil.class, remap = false)
public abstract class DhOverdrawAutoClampMixin {
    @ModifyVariable(
            method = "getNearClipPlaneDistanceInBlocks(F)F",
            at = @At("HEAD"),
            argsOnly = true,
            remap = false,
            require = 0
    )
    private static float oalgocraft$clampAutoOverdraw(float overdrawFactor) {
        Float configured = Config.Client.Advanced.Graphics.Culling.overdrawPrevention.get();
        if (configured == null) {
            return overdrawFactor;
        }
        return DhHorizonPolicy.clampAutoOverdrawFactor(overdrawFactor, configured.floatValue());
    }
}
