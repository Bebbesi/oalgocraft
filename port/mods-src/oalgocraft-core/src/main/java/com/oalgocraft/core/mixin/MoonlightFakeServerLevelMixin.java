package com.oalgocraft.core.mixin;

import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.valkyrienskies.mod.mixinducks.world.level.NoVSLevelDuck;

/**
 * Keeps Valkyrien Skies from registering Moonlight's fake levels as dimensions.
 *
 * <p>Supplementaries tests its faucets in a {@code FakeServerLevel}, created on world load and again on
 * {@code /reload}. Valkyrien Skies adds every new {@code ServerLevel} to its physics world, which it only accepts at
 * some points of a tick, so {@code /reload} crashed the server. It skips levels that carry this marker.
 */
@Pseudo
@Mixin(targets = "net.mehvahdjukaar.moonlight.api.misc.fake_level.FakeServerLevel")
public abstract class MoonlightFakeServerLevelMixin implements NoVSLevelDuck {
}
