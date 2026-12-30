package com.techoptimizer.mixin.client;

import net.minecraft.client.renderer.culling.Frustum;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

/**
 * Zero-allocation access to {@link Frustum#cubeInFrustum(double, double, double, double, double, double)}.
 */
@Mixin(Frustum.class)
public interface FrustumAccessor {
    @Invoker("cubeInFrustum")
    int techoptimizer$cubeInFrustum(
        double minX,
        double minY,
        double minZ,
        double maxX,
        double maxY,
        double maxZ
    );
}
