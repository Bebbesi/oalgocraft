package com.oalgocraft.client.mixin;

import com.oalgocraft.client.sable.SableSubLevelOutlineHelper;
import dev.ryanhcode.sable.neoforge.mixinhelper.compatibility.create.renderers.AABBOutlineRenderingOptions;
import net.minecraft.world.phys.AABB;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Initializes Sable's {@code AABBOutlineMixin} opt-out transform flag to {@code true} on newly
 * constructed Catnip {@code AABBOutline} instances.
 *
 * <p>Sable's {@code AABBOutlineMixin} leaves {@code sable$renderWithTransform} uninitialized
 * ({@code false}) even though callers such as {@code DeployToolMixin} opt out with
 * {@code sable$shouldTransform(false)}. As a result, {@code AABBOutlineMixin.sable$pushPose} skips
 * {@code posePlotToProjected(...)} while {@code sable$moveBB} still offsets the bounding box by
 * {@code -translation(center)}, pushing Create/Aeronautics AABB outlines off-screen on subgrids.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.outliner.AABBOutline")
public abstract class SableCreateAABBOutlineMixin {
    @Inject(method = "<init>(Lnet/minecraft/world/phys/AABB;)V", at = @At("TAIL"), remap = false)
    private void oalgo$enableSableTransformByDefault(AABB bb, CallbackInfo ci) {
        if (((Object) this) instanceof AABBOutlineRenderingOptions options
                && SableSubLevelOutlineHelper.shouldDefaultAABBTransform()) {
            options.sable$shouldTransform(true);
        }
    }
}
