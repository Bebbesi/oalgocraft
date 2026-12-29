package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.pipeline.RenderPipeline;
import com.mojang.renderpearl.api.commands.RenderPass;
import com.oalgocraft.client.render.OitRenderTypeGuard;
import java.util.function.Function;
import net.minecraft.client.renderer.StagedVertexBuffer;
import net.minecraft.client.renderer.oit.OitStage;
import net.minecraft.client.renderer.rendertype.PreparedRenderType;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Last-resort Vulkan RenderPass integrity guard: if any stray {@link PreparedRenderType} without a
 * matching pipeline reaches {@link PreparedRenderType#drawFromBufferOit} or
 * {@link PreparedRenderType#drawFromBuffer} (e.g. a custom renderer bypassing
 * {@code SubmitNodeCollection}), skip the draw cleanly before throwing
 * {@link IllegalStateException} or leaving the active Vulkan render pass unclosed.
 */
@Mixin(PreparedRenderType.class)
public abstract class PreparedRenderTypeMixin {
    @Shadow
    @Final
    private String name;

    @Shadow
    @Final
    private Function<OitStage, RenderPipeline> pipelineProvider;

    @Inject(method = "drawFromBuffer", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardMissingNonOitPipeline(
            StagedVertexBuffer.ExecuteInfo executeInfo,
            RenderPass renderPass,
            CallbackInfo ci) {
        RenderPipeline pipeline;
        try {
            pipeline = this.pipelineProvider != null ? this.pipelineProvider.apply(null) : null;
        } catch (RuntimeException ex) {
            pipeline = null;
        }
        if (pipeline == null) {
            OitRenderTypeGuard.warnMissingNonOitPipeline(this.name);
            ci.cancel();
        }
    }

    @Inject(method = "drawFromBufferOit", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$guardMissingOitPipeline(
            StagedVertexBuffer.ExecuteInfo executeInfo,
            OitStage oitStage,
            RenderPass renderPass,
            CallbackInfo ci) {
        RenderPipeline pipeline;
        try {
            pipeline = this.pipelineProvider != null ? this.pipelineProvider.apply(oitStage) : null;
        } catch (RuntimeException ex) {
            pipeline = null;
        }
        if (pipeline == null) {
            OitRenderTypeGuard.warnMissingOitPipeline(this.name, oitStage);
            ci.cancel();
        }
    }
}
