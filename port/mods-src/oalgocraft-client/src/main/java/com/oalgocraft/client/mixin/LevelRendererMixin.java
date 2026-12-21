package com.oalgocraft.client.mixin;

import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.ViewArea;
import net.minecraft.client.renderer.chunk.SectionRenderDispatcher;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Guards {@link LevelRenderer#repositionCamera(CameraRenderState)} against transient null
 * {@code viewArea} or {@code sectionRenderDispatcher} immediately following an in-game
 * resource reload (F3+T), preventing an NPE in vanilla or mod {@code @Redirect} hooks
 * on the first rendered frame before level render buffers finish rebuilding.
 */
@Mixin(LevelRenderer.class)
public abstract class LevelRendererMixin {
    @Shadow
    @Nullable
    private ViewArea viewArea;

    @Shadow
    @Nullable
    private SectionRenderDispatcher sectionRenderDispatcher;

    @Inject(method = "repositionCamera", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardNullViewArea(CameraRenderState cameraRenderState, CallbackInfo ci) {
        if (this.viewArea == null || this.sectionRenderDispatcher == null) {
            ci.cancel();
        }
    }
}
