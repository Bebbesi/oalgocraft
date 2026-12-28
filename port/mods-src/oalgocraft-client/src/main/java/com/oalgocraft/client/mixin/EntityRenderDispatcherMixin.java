package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.sugar.Share;
import com.llamalad7.mixinextras.sugar.ref.LocalIntRef;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.util.PoseStackGuard;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Pack-wide MC 26.4 guards for entity rendering:
 * <ul>
 *   <li>Assigns vanilla's sentinel entity ID ({@code -1}) to client-side display/preview entities
 *       created without {@code setId(...)}.</li>
 *   <li>Isolates each {@code submit(...)} call so a modded entity renderer that leaks a
 *       {@link PoseStack#pushPose()} cannot corrupt subsequent entities or crash
 *       {@code LevelRenderer.checkPoseStack}.</li>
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

    @Inject(method = "submit", at = @At("HEAD"))
    private <S extends EntityRenderState> void oalgo$capturePoseDepth(
            S renderState,
            CameraRenderState camera,
            double x,
            double y,
            double z,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CallbackInfo ci,
            @Share("oalgoPoseDepth") LocalIntRef depthRef) {
        depthRef.set(PoseStackGuard.depth(poseStack));
    }

    @Inject(method = "submit", at = @At("RETURN"))
    private <S extends EntityRenderState> void oalgo$restorePoseDepth(
            S renderState,
            CameraRenderState camera,
            double x,
            double y,
            double z,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CallbackInfo ci,
            @Share("oalgoPoseDepth") LocalIntRef depthRef) {
        if (PoseStackGuard.depth(poseStack) > depthRef.get()) {
            String detail = renderState == null
                    ? "null"
                    : renderState.getClass().getName() + "/" + renderState.entityType;
            PoseStackGuard.unwindTo(poseStack, depthRef.get(), "entity", detail);
        }
    }
}
