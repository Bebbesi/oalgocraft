package com.oalgocraft.mind.guard.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.mind.guard.CrashShieldState;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Guards {@link BlockEntityRenderDispatcher} extract and submit calls using chainable
 * MixinExtras {@link WrapOperation} hooks so it composes cleanly alongside {@code techoptimizer}
 * and {@code oalgocraft-playtest}.
 *
 * <p>MC 26.4 bytecode targets verified via {@code javap -c}:
 * <ul>
 *   <li>{@code tryExtractRenderState(BlockEntity, float, CrumblingOverlay, boolean, Frustum)BlockEntityRenderState}
 *       -&gt; {@code BlockEntityRenderer#extractRenderState(...)}</li>
 *   <li>{@code submit(BlockEntityRenderState, PoseStack, SubmitNodeCollector, CameraRenderState)V}
 *       -&gt; {@code BlockEntityRenderer#submit(...)}</li>
 * </ul>
 */
@Mixin(BlockEntityRenderDispatcher.class)
public abstract class BlockEntityRendererGuardMixin {
    private static final String TARGET_TRY_EXTRACT =
            "tryExtractRenderState(Lnet/minecraft/world/level/block/entity/BlockEntity;"
                    + "FLnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;"
                    + "ZLnet/minecraft/client/renderer/culling/Frustum;)"
                    + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;";

    private static final String TARGET_SUBMIT =
            "submit(Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
                    + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                    + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                    + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";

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
    private <E extends BlockEntity, S extends BlockEntityRenderState> void oalgomind$guardBerExtract(
            BlockEntityRenderer<E, S> renderer,
            E blockEntity,
            S renderState,
            float partialTick,
            Vec3 cameraPos,
            ModelFeatureRenderer.CrumblingOverlay breakProgress,
            Operation<Void> original
    ) {
        try {
            original.call(renderer, blockEntity, renderState, partialTick, cameraPos, breakProgress);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            if (renderState != null && blockEntity != null) {
                if (renderState.blockPos == null) {
                    renderState.blockPos = blockEntity.getBlockPos();
                }
                if (renderState.blockEntityType == null) {
                    renderState.blockEntityType = blockEntity.getType();
                }
            }
            BlockEntityType<?> type = blockEntity != null ? blockEntity.getType() : (renderState != null ? renderState.blockEntityType : null);
            BlockPos pos = blockEntity != null ? blockEntity.getBlockPos() : (renderState != null ? renderState.blockPos : null);
            oalgomind$record("ber.extractRenderState", renderer, type, pos, 0, t);
        }
    }

    @WrapOperation(
            method = TARGET_SUBMIT,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/blockentity/BlockEntityRenderer;submit("
                            + "Lnet/minecraft/client/renderer/blockentity/state/BlockEntityRenderState;"
                            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V"
            )
    )
    private <S extends BlockEntityRenderState> void oalgomind$guardBerSubmit(
            BlockEntityRenderer<?, S> renderer,
            S renderState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraState,
            Operation<Void> original
    ) {
        int savedDepth = oalgomind$poseDepth(poseStack);
        try {
            original.call(renderer, renderState, poseStack, collector, cameraState);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int poppedPoses = oalgomind$unwindPoseStack(poseStack, savedDepth);
            BlockEntityType<?> type = renderState != null ? renderState.blockEntityType : null;
            BlockPos pos = renderState != null ? renderState.blockPos : null;
            oalgomind$record("ber.submit", renderer, type, pos, poppedPoses, t);
        }
    }

    @Unique
    private static int oalgomind$poseDepth(PoseStack poseStack) {
        if (poseStack instanceof PoseStackAccessor accessor) {
            return accessor.oalgomind$getLastIndex();
        }
        return -1;
    }

    @Unique
    private static int oalgomind$unwindPoseStack(PoseStack poseStack, int savedDepth) {
        if (savedDepth < 0 || !(poseStack instanceof PoseStackAccessor accessor)) {
            return 0;
        }
        return CrashShieldState.unwindDepth(savedDepth, accessor::oalgomind$getLastIndex, poseStack::popPose);
    }

    @Unique
    private static void oalgomind$record(
            String stage,
            BlockEntityRenderer<?, ?> renderer,
            BlockEntityType<?> type,
            BlockPos pos,
            int poppedPoses,
            Throwable t
    ) {
        String sourceClass = renderer != null ? renderer.getClass().getName() : BlockEntityRenderDispatcher.class.getName();
        String typeKey = null;
        String modHint = null;
        if (type != null) {
            try {
                Identifier key = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(type);
                if (key != null) {
                    typeKey = key.toString();
                    modHint = key.getNamespace();
                }
            } catch (Throwable ignored) {
                CrashShieldState.rethrowIfFatal(ignored);
            }
        }
        StringBuilder detail = new StringBuilder();
        if (typeKey != null) {
            detail.append("be=").append(typeKey);
        }
        if (pos != null) {
            if (!detail.isEmpty()) {
                detail.append(' ');
            }
            detail.append("pos=").append(pos.getX()).append(',').append(pos.getY()).append(',').append(pos.getZ());
        }
        if (poppedPoses > 0) {
            if (!detail.isEmpty()) {
                detail.append(' ');
            }
            detail.append("posePopped=").append(poppedPoses);
        }
        CrashShieldState.get().record(sourceClass, stage, modHint, detail.toString(), t);
    }
}
