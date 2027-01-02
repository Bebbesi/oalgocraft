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
 * <p>Healthy steady-state path pays a single volatile boolean branch ({@code < 5 ns}, {@code 0 B}).
 * Repeatedly failing block entities enter timed quarantine keyed by {@code (BlockEntityType, BlockPos.asLong())}
 * without hiding healthy instances of the same type elsewhere in the world.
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

    @Unique
    private static final String OALGOMIND$STAGE_EXTRACT = "ber.extractRenderState";

    @Unique
    private static final String OALGOMIND$STAGE_SUBMIT = "ber.submit";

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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && oalgomind$isExtractQuarantined(renderer, blockEntity, renderState)) {
            oalgomind$fillMinimalState(renderState, blockEntity);
            return;
        }
        try {
            original.call(renderer, blockEntity, renderState, partialTick, cameraPos, breakProgress);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            oalgomind$fillMinimalState(renderState, blockEntity);
            BlockEntityType<?> type = blockEntity != null
                    ? blockEntity.getType()
                    : (renderState != null ? renderState.blockEntityType : null);
            BlockPos pos = blockEntity != null
                    ? blockEntity.getBlockPos()
                    : (renderState != null ? renderState.blockPos : null);
            oalgomind$record(OALGOMIND$STAGE_EXTRACT, renderer, type, pos, 0, t);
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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && oalgomind$isSubmitQuarantined(renderer, renderState)) {
            return;
        }
        int savedDepth = oalgomind$poseDepth(poseStack);
        try {
            original.call(renderer, renderState, poseStack, collector, cameraState);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int poppedPoses = oalgomind$unwindPoseStack(poseStack, savedDepth);
            BlockEntityType<?> type = renderState != null ? renderState.blockEntityType : null;
            BlockPos pos = renderState != null ? renderState.blockPos : null;
            oalgomind$record(OALGOMIND$STAGE_SUBMIT, renderer, type, pos, poppedPoses, t);
        }
    }

    @Unique
    private static boolean oalgomind$isExtractQuarantined(
            BlockEntityRenderer<?, ?> renderer,
            BlockEntity blockEntity,
            BlockEntityRenderState renderState
    ) {
        BlockEntityType<?> type = blockEntity != null
                ? blockEntity.getType()
                : (renderState != null ? renderState.blockEntityType : null);
        BlockPos pos = blockEntity != null
                ? blockEntity.getBlockPos()
                : (renderState != null ? renderState.blockPos : null);
        return oalgomind$isTargetQuarantined(renderer, type, pos);
    }

    @Unique
    private static boolean oalgomind$isSubmitQuarantined(
            BlockEntityRenderer<?, ?> renderer,
            BlockEntityRenderState renderState
    ) {
        BlockEntityType<?> type = renderState != null ? renderState.blockEntityType : null;
        BlockPos pos = renderState != null ? renderState.blockPos : null;
        return oalgomind$isTargetQuarantined(renderer, type, pos);
    }

    @Unique
    private static boolean oalgomind$isTargetQuarantined(
            BlockEntityRenderer<?, ?> renderer,
            BlockEntityType<?> type,
            BlockPos pos
    ) {
        CrashShieldState shield = CrashShieldState.get();
        if (type != null && pos != null) {
            return shield.isQuarantined(type, pos.asLong());
        }
        return renderer != null && shield.isQuarantined(renderer, 0L);
    }

    @Unique
    private static void oalgomind$fillMinimalState(BlockEntityRenderState renderState, BlockEntity blockEntity) {
        if (renderState != null && blockEntity != null) {
            if (renderState.blockPos == null) {
                renderState.blockPos = blockEntity.getBlockPos();
            }
            if (renderState.blockEntityType == null) {
                renderState.blockEntityType = blockEntity.getType();
            }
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
        int initial = accessor.oalgomind$getLastIndex();
        if (initial <= savedDepth) {
            return 0;
        }
        int maxPops = initial - savedDepth;
        int popped = 0;
        while (popped < maxPops && accessor.oalgomind$getLastIndex() > savedDepth) {
            poseStack.popPose();
            popped++;
        }
        return popped;
    }

    @Unique
    private static CrashShieldState.CachedKeyMeta oalgomind$resolveTypeMeta(BlockEntityType<?> type) {
        if (type == null) {
            return CrashShieldState.CachedKeyMeta.EMPTY;
        }
        CrashShieldState.CachedKeyMeta cached = CrashShieldState.BER_TYPE_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        String detailPrefix = "";
        String modHint = null;
        try {
            Identifier key = BuiltInRegistries.BLOCK_ENTITY_TYPE.getKey(type);
            if (key != null) {
                detailPrefix = "be=" + key;
                modHint = key.getNamespace();
            }
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
        }
        CrashShieldState.CachedKeyMeta meta = (detailPrefix.isEmpty() && modHint == null)
                ? CrashShieldState.CachedKeyMeta.EMPTY
                : new CrashShieldState.CachedKeyMeta(detailPrefix, modHint);
        return CrashShieldState.BER_TYPE_CACHE.putIfAbsent(type, meta);
    }

    @Unique
    private static String oalgomind$formatDetail(String beDetail, BlockPos pos, int poppedPoses) {
        if (pos == null && poppedPoses <= 0) {
            return beDetail;
        }
        if (beDetail.isEmpty() && pos == null) {
            return CrashShieldState.posePoppedDetail(poppedPoses);
        }
        StringBuilder detail = new StringBuilder(beDetail.length() + 40);
        if (!beDetail.isEmpty()) {
            detail.append(beDetail);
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
            detail.append(CrashShieldState.posePoppedDetail(poppedPoses));
        }
        return detail.toString();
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
        String sourceClass = renderer != null
                ? renderer.getClass().getName()
                : BlockEntityRenderDispatcher.class.getName();
        CrashShieldState.CachedKeyMeta meta = oalgomind$resolveTypeMeta(type);
        String detail = oalgomind$formatDetail(meta.detailPrefix(), pos, poppedPoses);
        CrashShieldState shield = CrashShieldState.get();
        shield.record(sourceClass, stage, meta.modHint(), detail, t);
        if (type != null && pos != null) {
            shield.recordTargetFailure(type, pos.asLong());
        } else if (renderer != null) {
            shield.recordTargetFailure(renderer, 0L);
        }
    }
}
