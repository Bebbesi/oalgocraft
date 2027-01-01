package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.render.MtsRiderPoseStackGuard;
import com.oalgocraft.client.util.PoseStackGuard;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Pack-wide MC 26.4 guards for entity rendering:
 * <ul>
 *   <li>Assigns vanilla's sentinel entity ID ({@code -1}) to client-side display/preview entities
 *       created without {@code setId(...)}.</li>
 *   <li>Wraps {@link EntityRenderer#submit} with a zero-allocation stack-local depth guard so a
 *       modded entity renderer that leaks a {@link PoseStack#pushPose()} is unwound immediately
 *       (even on exception) before fire/shadow submission and {@code popPose()}, preventing
 *       corrupted transforms and {@code LevelRenderer.checkPoseStack} crashes.</li>
 * </ul>
 */
@Mixin(EntityRenderDispatcher.class)
public abstract class EntityRenderDispatcherMixin {
    @Inject(method = "extractEntity", at = @At("HEAD"))
    private <E extends Entity> void oalgo$ensureDisplayEntityHasId(
            E entity, float partialTick, CallbackInfoReturnable<EntityRenderState> cir) {
        if (entity != null && ((EntityIdAccessor) entity).oalgo$getRawId() == 0) {
            entity.setId(-1);
        }
    }

    @WrapOperation(
            method = "submit",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/entity/EntityRenderer;submit("
                            + "Lnet/minecraft/client/renderer/entity/state/EntityRenderState;"
                            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                            + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V"))
    private <S extends EntityRenderState> void oalgo$guardEntityPoseStack(
            EntityRenderer<?, S> renderer,
            S renderState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState camera,
            Operation<Void> original) {
        int savedDepth = PoseStackGuard.depth(poseStack);
        int savedMtsDepth = MtsRiderPoseStackGuard.currentDepth();
        try {
            original.call(renderer, renderState, poseStack, collector, camera);
        } finally {
            MtsRiderPoseStackGuard.unwindTo(savedMtsDepth);
            if (PoseStackGuard.depth(poseStack) > savedDepth) {
                String detail = renderState == null
                        ? "null"
                        : renderState.getClass().getName() + "/" + renderState.entityType;
                PoseStackGuard.unwindTo(poseStack, savedDepth, "entity", detail);
            }
        }
    }
}
