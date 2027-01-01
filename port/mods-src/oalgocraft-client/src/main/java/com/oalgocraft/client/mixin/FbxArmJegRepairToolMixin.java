package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.fbx.FbxArms;
import com.oalgocraft.client.fbx.GunArmPlacement;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderType;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import ttv.migami.jeg.client.render.item.RepairToolItemRenderer;

/** The arm that holds the repair tool of Just Enough Guns. */
@Pseudo
@Mixin(targets = "ttv.migami.jeg.client.render.item.RepairToolItemRenderer$RepairToolArmLayer$ArmRenderTask")
public abstract class FbxArmJegRepairToolMixin {
    @Shadow @Final private RepairToolItemRenderer.RepairToolArmLayer.ArmSide side;

    @WrapOperation(method = "submitRenderTask", remap = false, at = @At(value = "INVOKE", target =
            "Lnet/minecraft/client/renderer/SubmitNodeCollector;submitCustomGeometry(Lcom/mojang/blaze3d/vertex/PoseStack;"
                    + "Lnet/minecraft/client/renderer/rendertype/RenderType;Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;)V"))
    private void oalgocraft$avatarArm(SubmitNodeCollector collector, PoseStack poseStack, RenderType type,
            SubmitNodeCollector.CustomGeometryRenderer arm, Operation<Void> original, @Local(name = "light") int light) {
        boolean right = this.side == RepairToolItemRenderer.RepairToolArmLayer.ArmSide.RIGHT;
        if (!FbxArms.draw(poseStack, collector, light, right, GunArmPlacement.justEnoughGuns(right, GunArmPlacement.JegArm.REPAIR_TOOL))) {
            original.call(collector, poseStack, type, arm);
        }
    }
}
