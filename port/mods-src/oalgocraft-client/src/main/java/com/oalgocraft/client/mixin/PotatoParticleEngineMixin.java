package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.client.particle.Particle;
import net.minecraft.client.particle.ParticleEngine;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Hard-suppresses particle creation and emitter queueing in Extreme Potato Mode
 * ({@code -Doalgocraft.potato=true}) so mods that bypass Particle Core or spawn particles
 * directly never allocate particle instances, tick particle groups, or draw against the
 * compacted 1x1 Potato particle atlas.
 */
@Mixin(value = ParticleEngine.class, priority = 800)
public abstract class PotatoParticleEngineMixin {
    @Unique
    private static final boolean OALGOCRAFT$DISABLE_PARTICLES =
            Boolean.parseBoolean(System.getProperty("oalgocraft.potato.disableParticles", "true"));

    @Unique
    private static boolean oalgocraft$suppressParticles() {
        return OALGOCRAFT$DISABLE_PARTICLES && PotatoMode.isEnabled();
    }

    @Inject(
            method = "createParticle(Lnet/minecraft/core/particles/ParticleOptions;DDDDDD)Lnet/minecraft/client/particle/Particle;",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$skipCreateParticle(
            ParticleOptions options,
            double x,
            double y,
            double z,
            double xSpeed,
            double ySpeed,
            double zSpeed,
            CallbackInfoReturnable<Particle> cir) {
        if (oalgocraft$suppressParticles()) {
            cir.setReturnValue(null);
        }
    }

    @Inject(
            method = "createTrackingEmitter(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/particles/ParticleOptions;)V",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$skipTrackingEmitter(Entity entity, ParticleOptions options, CallbackInfo ci) {
        if (oalgocraft$suppressParticles()) {
            ci.cancel();
        }
    }

    @Inject(
            method = "createTrackingEmitter(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/core/particles/ParticleOptions;I)V",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$skipTimedTrackingEmitter(
            Entity entity, ParticleOptions options, int lifetime, CallbackInfo ci) {
        if (oalgocraft$suppressParticles()) {
            ci.cancel();
        }
    }

    @Inject(
            method = "add(Lnet/minecraft/client/particle/Particle;)V",
            at = @At("HEAD"),
            cancellable = true)
    private void oalgocraft$skipAddParticle(Particle particle, CallbackInfo ci) {
        if (oalgocraft$suppressParticles()) {
            ci.cancel();
        }
    }
}
