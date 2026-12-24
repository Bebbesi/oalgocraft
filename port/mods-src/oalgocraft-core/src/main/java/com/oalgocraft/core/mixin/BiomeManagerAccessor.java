package com.oalgocraft.core.mixin;

import net.minecraft.world.level.biome.BiomeManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/**
 * Exposes {@link BiomeManager#biomeZoomSeed} so {@link com.oalgocraft.core.dh.DhSeedCacheGuard}
 * can read the server-shared obfuscated world seed on multiplayer clients (where Distant Horizons
 * 3.4.1's {@code ClientLevelWrapper#getHashedSeed()} returns hardcoded {@code 0L}).
 */
@Mixin(BiomeManager.class)
public interface BiomeManagerAccessor {
    @Accessor("biomeZoomSeed")
    long oalgo$getBiomeZoomSeed();
}
