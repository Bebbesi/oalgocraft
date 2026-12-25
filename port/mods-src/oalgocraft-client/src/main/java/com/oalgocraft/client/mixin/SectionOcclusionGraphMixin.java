package com.oalgocraft.client.mixin;

import it.unimi.dsi.fastutil.longs.LongSet;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.renderer.SectionOcclusionGraph;
import net.minecraft.client.renderer.ViewArea;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Prevents {@code SectionOcclusionGraph.runPartialUpdate} NPEs when called before
 * {@code currentGraph} or {@code viewArea} is initialized or during world teardown (#3850).
 */
@Mixin(SectionOcclusionGraph.class)
public abstract class SectionOcclusionGraphMixin {
    @Shadow
    @Final
    private AtomicReference<?> currentGraph;

    @Shadow
    private ViewArea viewArea;

    @Inject(method = "runPartialUpdate", at = @At("HEAD"), cancellable = true)
    private void oalgo$guardNullGraphState(CameraRenderState camera, LongSet chunks, CallbackInfo ci) {
        if (this.currentGraph.get() == null || this.viewArea == null) {
            ci.cancel();
        }
    }
}
