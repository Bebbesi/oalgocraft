package com.oalgocraft.client.mixin;

import com.oalgocraft.client.adastra.AdAstraParticles;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.particle.Particle;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.util.RandomSource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Pseudo
@Mixin(targets = "earth.terrarium.adastra.client.compat264.Pass38ClientCompat$SafeParticleProvider", remap = false)
abstract class AdAstraParticlesMixin {
    @Inject(method = "createParticle", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$makeParticle(ParticleOptions options, ClientLevel level, double x, double y, double z,
                                         double xSpeed, double ySpeed, double zSpeed, RandomSource random,
                                         CallbackInfoReturnable<Particle> result) {
        if (PotatoMode.isEnabled()) {
            result.setReturnValue(null);
            return;
        }
        result.setReturnValue(AdAstraParticles.create(options, level, x, y, z, xSpeed, ySpeed, zSpeed, random));
    }
}
