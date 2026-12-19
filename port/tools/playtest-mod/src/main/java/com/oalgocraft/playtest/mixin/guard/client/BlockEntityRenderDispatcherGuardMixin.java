package com.oalgocraft.playtest.mixin.guard.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(BlockEntityRenderDispatcher.class)
public abstract class BlockEntityRenderDispatcherGuardMixin {
    private static final String TARGET_TRY_EXTRACT =
            "tryExtractRenderState(Lnet/minecraft/world/level/block/entity/BlockEntity;"
                    + "FLnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;"
                    + "ZLnet/minecraft/client/renderer/culling/Frustum;)"
                    + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;";

    @WrapOperation(
            method = TARGET_TRY_EXTRACT,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/blockentity/BlockEntityRenderer;extractRenderState("
                            + "Lnet/minecraft/world/level/block/entity/BlockEntity;"
                            + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
                            + "FLnet/minecraft/world/phys/Vec3;"
                            + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V"
            )
    )
    private <E extends BlockEntity, S extends BlockEntityRenderState> void oalgo$guardBerExtract(
            BlockEntityRenderer<E, S> renderer,
            E blockEntity,
            S renderState,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.CrumblingOverlay breakProgress,
            Operation<Void> original
    ) {
        if (!PlaytestState.active || blockEntity == null || !PlaytestState.isArenaPos(blockEntity.getBlockPos())) {
            original.call(renderer, blockEntity, renderState, partialTick, cameraPos, breakProgress);
            return;
        }
        try {
            original.call(renderer, blockEntity, renderState, partialTick, cameraPos, breakProgress);
        } catch (Throwable t) {
            if (renderState != null && renderState.blockPos == null) {
                renderState.blockPos = blockEntity.getBlockPos();
            }
            String id = PlaytestState.arenaBlockId(blockEntity.getBlockPos());
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("blocks", id, "ber_extract", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", id, "ber_extract", t);
        }
    }

    @WrapOperation(
            method = "submit",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/blockentity/BlockEntityRenderer;submit("
                            + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
                            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V"
            )
    )
    private <E extends BlockEntity, S extends BlockEntityRenderState> void oalgo$guardBerSubmit(
            BlockEntityRenderer<E, S> renderer,
            S renderState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraState,
            Operation<Void> original
    ) {
        BlockPos pos = renderState != null ? renderState.blockPos : null;
        if (!PlaytestState.active || !PlaytestState.isArenaPos(pos)) {
            original.call(renderer, renderState, poseStack, collector, cameraState);
            return;
        }
        try {
            original.call(renderer, renderState, poseStack, collector, cameraState);
        } catch (Throwable t) {
            String id = PlaytestState.arenaBlockId(pos);
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("blocks", id, "ber_submit", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", id, "ber_submit", t);
        }
    }
}
