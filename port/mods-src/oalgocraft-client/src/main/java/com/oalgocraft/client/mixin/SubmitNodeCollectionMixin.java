package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.render.OitRenderTypeGuard;
import net.minecraft.client.renderer.SubmitNodeCollection;
import net.minecraft.client.renderer.feature.ShapeOutlineFeatureRenderer;
import net.minecraft.client.renderer.feature.phase.SimpleFeatureRenderPhase;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Routes {@link RenderType}s that force the solid model phase (e.g. vanilla {@code banner_pattern} submitted via
 * {@code submitCustomGeometry} by Supplementaries flags/notice boards) or lack OIT pipelines while Vulkan OIT is
 * active into {@link SubmitNodeCollection#solid} (which draws in the main color+depth pass with the non-OIT pipeline)
 * instead of {@link SubmitNodeCollection#oitTranslucent}.
 */
@Mixin(SubmitNodeCollection.class)
public abstract class SubmitNodeCollectionMixin {
    @Shadow
    @Final
    public SimpleFeatureRenderPhase solid;

    @Shadow
    @Final
    public SimpleFeatureRenderPhase oitTranslucent;

    @Shadow
    @Final
    public SimpleFeatureRenderPhase translucentCustomGeometry;

    @Unique
    private boolean oalgocraft$isOitActive() {
        return this.translucentCustomGeometry == this.oitTranslucent;
    }

    @Redirect(
            method = "submitModel",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/rendertype/RenderType;forceSolidModelPhase()Z"))
    private boolean oalgocraft$routeNonOitModelToSolid(RenderType renderType) {
        return OitRenderTypeGuard.shouldRouteToSolid(renderType, this.oalgocraft$isOitActive());
    }

    @Redirect(
            method = "submitBlockModel",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/rendertype/RenderType;hasBlending()Z"))
    private boolean oalgocraft$routeNonOitBlockModelToSolid(RenderType renderType) {
        return renderType.hasBlending()
                && !OitRenderTypeGuard.shouldRouteToSolid(renderType, this.oalgocraft$isOitActive());
    }

    @Redirect(
            method = "submitCustomGeometry",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/rendertype/RenderType;hasBlending()Z"))
    private boolean oalgocraft$routeNonOitCustomGeometryToSolid(RenderType renderType) {
        return renderType.hasBlending()
                && !OitRenderTypeGuard.shouldRouteToSolid(renderType, this.oalgocraft$isOitActive());
    }

    @Inject(method = "submitShapeOutline", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$routeNonOitShapeOutlineToSolid(
            PoseStack poseStack,
            VoxelShape shape,
            RenderType renderType,
            int color,
            float lineWidth,
            boolean afterTerrain,
            CallbackInfo ci) {
        if (OitRenderTypeGuard.shouldRouteToSolid(renderType, this.oalgocraft$isOitActive())) {
            this.solid.submit(new ShapeOutlineFeatureRenderer.Submit(
                    poseStack.last().copy(), shape, renderType, color, lineWidth));
            ci.cancel();
        }
    }
}
