package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.render.OitRenderTypeGuard;
import java.util.List;
import net.minecraft.client.model.Model;
import net.minecraft.client.renderer.SubmitNodeCollection;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.feature.ShapeOutlineFeatureRenderer;
import net.minecraft.client.renderer.feature.phase.SimpleFeatureRenderPhase;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.texture.UvMapping;
import net.minecraft.world.phys.shapes.VoxelShape;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Guards MC 26.4 {@link SubmitNodeCollection} against {@code null} {@link RenderType} submissions
 * and routes {@link RenderType}s that force the solid model phase (e.g. vanilla {@code banner_pattern}
 * submitted via {@code submitCustomGeometry} by Supplementaries flags/notice boards) or lack OIT
 * pipelines while Vulkan OIT is active into {@link SubmitNodeCollection#solid} instead of
 * {@link SubmitNodeCollection#oitTranslucent}.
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

    @Inject(method = "submitModel", at = @At("HEAD"), cancellable = true)
    private <S> void oalgocraft$guardNullModelRenderType(
            Model<? super S> model,
            S state,
            PoseStack poseStack,
            RenderType renderType,
            int packedLight,
            int packedOverlay,
            int tintColor,
            UvMapping uvMapping,
            int outlineColor,
            CallbackInfo ci) {
        if (renderType == null) {
            OitRenderTypeGuard.warnNullRenderType("submitModel");
            ci.cancel();
        }
    }

    @Inject(method = "submitBlockModel", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardNullBlockModelRenderType(
            PoseStack poseStack,
            RenderType renderType,
            List<BlockStateModelPart> parts,
            int[] tintLayers,
            int packedLight,
            int packedOverlay,
            int outlineColor,
            CallbackInfo ci) {
        if (renderType == null) {
            OitRenderTypeGuard.warnNullRenderType("submitBlockModel");
            ci.cancel();
        }
    }

    @Inject(method = "submitCustomGeometry", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardNullCustomGeometryRenderType(
            PoseStack poseStack,
            RenderType renderType,
            SubmitNodeCollector.CustomGeometryRenderer renderer,
            CallbackInfo ci) {
        if (renderType == null) {
            OitRenderTypeGuard.warnNullRenderType("submitCustomGeometry");
            ci.cancel();
        }
    }

    @Inject(method = "submitCrumblingOverlay", at = @At("HEAD"), cancellable = true)
    private <S> void oalgocraft$guardNullCrumblingRenderType(
            Model<? super S> model,
            S state,
            PoseStack poseStack,
            RenderType renderType,
            int packedLight,
            int packedOverlay,
            int tintColor,
            ModelFeatureRenderer.CrumblingOverlay crumblingOverlay,
            CallbackInfo ci) {
        if (renderType == null) {
            OitRenderTypeGuard.warnNullRenderType("submitCrumblingOverlay");
            ci.cancel();
        }
    }

    @WrapOperation(
            method = "submitModel",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/rendertype/RenderType;forceSolidModelPhase()Z"))
    private boolean oalgocraft$routeNonOitModelToSolid(RenderType renderType, Operation<Boolean> original) {
        if (original.call(renderType)) {
            return true;
        }
        return this.oalgocraft$isOitActive()
                && OitRenderTypeGuard.shouldRouteNonOitToSolid(renderType);
    }

    @WrapOperation(
            method = "submitBlockModel",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/rendertype/RenderType;hasBlending()Z"))
    private boolean oalgocraft$routeNonOitBlockModelToSolid(RenderType renderType, Operation<Boolean> original) {
        return original.call(renderType)
                && !OitRenderTypeGuard.shouldRouteToSolid(renderType, this.oalgocraft$isOitActive());
    }

    @WrapOperation(
            method = "submitCustomGeometry",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/rendertype/RenderType;hasBlending()Z"))
    private boolean oalgocraft$routeNonOitCustomGeometryToSolid(RenderType renderType, Operation<Boolean> original) {
        return original.call(renderType)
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
        if (renderType == null) {
            OitRenderTypeGuard.warnNullRenderType("submitShapeOutline");
            ci.cancel();
            return;
        }
        if (OitRenderTypeGuard.shouldRouteToSolid(renderType, this.oalgocraft$isOitActive())) {
            this.solid.submit(new ShapeOutlineFeatureRenderer.Submit(
                    poseStack.last().copy(), shape, renderType, color, lineWidth));
            ci.cancel();
        }
    }
}
