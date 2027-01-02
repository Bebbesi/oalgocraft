package ca.spottedleaf.starlight.mixin.common.lightengine;

import ca.spottedleaf.starlight.common.light.StarLightLightingProvider;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.level.lighting.LightEngine;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LevelLightEngine.class)
public abstract class LevelLightEngineMixin {

    @Mutable
    @Final
    @Shadow
    private @Nullable LightEngine<?, ?> blockEngine;

    @Mutable
    @Final
    @Shadow
    private @Nullable LightEngine<?, ?> skyEngine;

    /**
     *
     * TODO since this is a constructor inject, check on update for new constructors
     */
    @Inject(
            method = "<init>*", at = @At("TAIL")
    )
    private void scalablelux$construct(final CallbackInfo ci) {
        if (this instanceof StarLightLightingProvider) {
            // intentionally destroy mods hooking into old light engine state
            this.blockEngine = null;
            this.skyEngine = null;
        }
    }

}
