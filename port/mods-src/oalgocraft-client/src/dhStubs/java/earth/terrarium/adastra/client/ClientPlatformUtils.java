package earth.terrarium.adastra.client;

import net.minecraft.client.particle.ParticleProvider;
import net.minecraft.client.particle.SpriteSet;
import net.minecraft.core.particles.ParticleOptions;

/** Compile-only stub of a class in Ad Astra. */
public final class ClientPlatformUtils {
    private ClientPlatformUtils() {}

    public interface SpriteParticleRegistration<T extends ParticleOptions> {
        ParticleProvider<T> create(SpriteSet sprites);
    }
}
