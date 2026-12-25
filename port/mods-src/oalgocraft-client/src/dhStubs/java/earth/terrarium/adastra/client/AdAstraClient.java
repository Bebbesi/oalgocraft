package earth.terrarium.adastra.client;

import java.util.function.BiConsumer;
import net.minecraft.core.particles.ParticleType;
import net.minecraft.core.particles.SimpleParticleType;

/** Compile-only stub of a class in Ad Astra. */
public final class AdAstraClient {
    private AdAstraClient() {}

    public static void onRegisterParticles(
            BiConsumer<ParticleType<SimpleParticleType>,
                    ClientPlatformUtils.SpriteParticleRegistration<SimpleParticleType>> consumer) {
        throw new UnsupportedOperationException();
    }
}
