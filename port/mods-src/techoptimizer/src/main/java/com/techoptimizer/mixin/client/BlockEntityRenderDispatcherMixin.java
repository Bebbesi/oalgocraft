package com.techoptimizer.mixin.client;

import com.techoptimizer.TechOptimizerCore;
import com.techoptimizer.api.IRenderOptimizer;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Client-only Mixin for {@link BlockEntityRenderDispatcher}.
 * <p>
 * Intercepts purely visual render-state extraction to apply occlusion culling,
 * LOD suspension, adaptive visual update throttling with render-state caching,
 * and smooth animation {@code partialTick} interpolation via {@link IRenderOptimizer}.
 * Never modifies BlockEntity state or logic ticks.
 */
@Mixin(BlockEntityRenderDispatcher.class)
public abstract class BlockEntityRenderDispatcherMixin {
    @Shadow
    private @Nullable Vec3 cameraPos;

    private static final String TARGET_TRY_EXTRACT =
        "tryExtractRenderState(Lnet/minecraft/world/level/block/entity/BlockEntity;"
            + "FLnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;"
            + "ZLnet/minecraft/client/renderer/culling/Frustum;)"
            + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;";

    private static final String TARGET_EXTRACT_RENDER_STATE =
        "Lnet/minecraft/client/renderer/blockentity/BlockEntityRenderer;extractRenderState("
            + "Lnet/minecraft/world/level/block/entity/BlockEntity;"
            + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
            + "FLnet/minecraft/world/phys/Vec3;"
            + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V";

    @SuppressWarnings("unchecked")
    @Inject(method = TARGET_TRY_EXTRACT, at = @At("HEAD"), cancellable = true)
    private <E extends BlockEntity, S extends BlockEntityRenderState> void techoptimizer$onTryExtractRenderState(
        E blockEntity,
        float partialTicks,
        ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress,
        boolean isGloballyRendered,
        @Nullable Frustum frustum,
        CallbackInfoReturnable<@Nullable S> cir
    ) {
        if (blockEntity == null || isGloballyRendered) {
            return;
        }
        IRenderOptimizer optimizer = TechOptimizerCore.getActiveRenderOptimizer();
        if (optimizer == null) {
            return;
        }
        BlockEntityRenderer<E, S> renderer = ((BlockEntityRenderDispatcher) (Object) this).getRenderer(blockEntity);
        if (renderer == null || !blockEntity.hasLevel() || !blockEntity.getType().isValid(blockEntity.getBlockState())) {
            return;
        }
        if (isGloballyRendered != renderer.shouldRenderOffScreen()) {
            return;
        }
        if (this.cameraPos != null && !renderer.shouldRender(blockEntity, this.cameraPos)) {
            return;
        }
        if (optimizer.shouldBypassBeforeBounds(blockEntity)) {
            return;
        }
        AABB renderBounds = renderer.getRenderBoundingBox(blockEntity);
        IRenderOptimizer.ExtractionDecision decision = optimizer.evaluateRenderExtraction(
            blockEntity,
            frustum,
            renderBounds,
            breakProgress != null
        );
        switch (decision.action()) {
            case CULL -> cir.setReturnValue(null);
            case USE_CACHED -> {
                if (decision.cachedState() != null) {
                    cir.setReturnValue((S) decision.cachedState());
                }
            }
            case EXTRACT -> {
            }
        }
    }

    @ModifyVariable(
        method = TARGET_TRY_EXTRACT,
        at = @At(value = "INVOKE", target = TARGET_EXTRACT_RENDER_STATE),
        argsOnly = true,
        ordinal = 0
    )
    private float techoptimizer$adjustPartialTicks(
        float partialTicks,
        BlockEntity blockEntity,
        float originalPartialTicks,
        ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress,
        boolean isGloballyRendered,
        @Nullable Frustum frustum
    ) {
        if (blockEntity == null || isGloballyRendered) {
            return partialTicks;
        }
        IRenderOptimizer optimizer = TechOptimizerCore.getActiveRenderOptimizer();
        if (optimizer == null) {
            return partialTicks;
        }
        return optimizer.adjustAnimationPartialTick(blockEntity, partialTicks);
    }

    @Inject(method = TARGET_TRY_EXTRACT, at = @At("RETURN"))
    private <E extends BlockEntity, S extends BlockEntityRenderState> void techoptimizer$onTryExtractReturn(
        E blockEntity,
        float partialTicks,
        ModelFeatureRenderer.@Nullable CrumblingOverlay breakProgress,
        boolean isGloballyRendered,
        @Nullable Frustum frustum,
        CallbackInfoReturnable<@Nullable S> cir
    ) {
        if (blockEntity == null || isGloballyRendered) {
            return;
        }
        S returnValue = cir.getReturnValue();
        IRenderOptimizer optimizer = TechOptimizerCore.getActiveRenderOptimizer();
        if (optimizer == null) {
            return;
        }
        if (returnValue == null && breakProgress == null) {
            optimizer.onExtractionAborted();
            return;
        }
        optimizer.onRenderStateExtracted(blockEntity, returnValue, breakProgress != null);
    }
}
