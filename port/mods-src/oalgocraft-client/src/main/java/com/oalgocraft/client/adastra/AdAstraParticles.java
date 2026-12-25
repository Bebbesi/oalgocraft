package com.oalgocraft.client.adastra;

import com.oalgocraft.client.OalgoCraftClient;
import earth.terrarium.adastra.client.AdAstraClient;
import java.util.IdentityHashMap;
import java.util.Map;
import net.minecraft.client.core.registries.ClientRegistries;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.particle.Particle;
import net.minecraft.client.particle.ParticleProvider;
import net.minecraft.client.particle.ParticleResources;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.core.particles.ParticleType;
import net.minecraft.core.particles.SimpleParticleType;
import net.minecraft.util.RandomSource;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.registries.RegisterEvent;
import org.jspecify.annotations.Nullable;

/**
 * Particles of Ad Astra: rocket flames, rocket smoke, oxygen bubbles and acid rain. The 26.4 port of the mod still has
 * their classes, but registers a provider that never makes a particle.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class AdAstraParticles {
    private static final Map<ParticleType<?>, ParticleProvider<SimpleParticleType>> PROVIDERS = new IdentityHashMap<>();

    private AdAstraParticles() {}

    @SubscribeEvent
    public static void register(RegisterEvent event) {
        if (event.getRegistryKey() != ClientRegistries.PARTICLE_PROVIDER || !ModList.get().isLoaded("ad_astra")) return;
        AdAstraClient.onRegisterParticles((type, registration) -> PROVIDERS.put(type,
                ParticleResources.instantiateSpriteParticleRegistration(type, registration::create)));
    }

    /** {@return a new particle, or null if the particle is not one of Ad Astra} */
    public static @Nullable Particle create(ParticleOptions options, ClientLevel level, double x, double y, double z,
                                            double xSpeed, double ySpeed, double zSpeed, RandomSource random) {
        ParticleProvider<SimpleParticleType> provider = PROVIDERS.get(options.getType());
        if (provider == null || !(options instanceof SimpleParticleType simple)) return null;
        return provider.createParticle(simple, level, x, y, z, xSpeed, ySpeed, zSpeed, random);
    }
}
