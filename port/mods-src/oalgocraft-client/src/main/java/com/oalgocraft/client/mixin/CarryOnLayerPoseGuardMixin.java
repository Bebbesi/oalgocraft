package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.render.MtsRiderPoseStackGuard;
import com.oalgocraft.client.util.PoseStackGuard;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.world.entity.player.Player;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Guarantees CarryOn's third-person {@code CarryingItemRenderLayer} can never leak a
 * {@link PoseStack#pushPose()} or corrupt {@code MtsRiderRenderState.pushed} onto the carrying
 * player's {@code AvatarRenderState}, even when rendering a carried entity whose renderer throws or
 * leaves an unbalanced pose.
 */
@Pseudo
@Mixin(targets = "tschipp.carryon.client.render.CarryingItemRenderLayer")
public abstract class CarryOnLayerPoseGuardMixin {
    @WrapOperation(
            method = "submit(Lcom/mojang/blaze3d/vertex/PoseStack;"
                    + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                    + "ILnet/minecraft/client/renderer/entity/state/AvatarRenderState;FF)V",
            at = @At(
                    value = "INVOKE",
                    target = "Ltschipp/carryon/client/render/CarriedObjectRender;draw("
                            + "Lnet/minecraft/world/entity/player/Player;"
                            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                            + "IFLnet/minecraft/client/renderer/SubmitNodeCollector;Z)Z"),
            remap = false)
    private boolean oalgo$guardCarriedLayerPoseStack(
            Player player,
            PoseStack poseStack,
            int light,
            float partialTick,
            SubmitNodeCollector collector,
            boolean firstPerson,
            Operation<Boolean> original) {
        int savedPoseDepth = PoseStackGuard.depth(poseStack);
        int savedMtsDepth = MtsRiderPoseStackGuard.currentDepth();
        try {
            return original.call(player, poseStack, light, partialTick, collector, firstPerson);
        } finally {
            MtsRiderPoseStackGuard.unwindTo(savedMtsDepth);
            if (PoseStackGuard.depth(poseStack) > savedPoseDepth) {
                PoseStackGuard.unwindTo(poseStack, savedPoseDepth, "carryon-layer", "CarryingItemRenderLayer");
            }
        }
    }
}
