package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.fbx.CarryOnFbxCompat;
import net.minecraft.client.renderer.FirstPersonHandsAndItemsRenderer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.state.level.FirstPersonHandsAndItemsRenderState;
import net.minecraft.client.renderer.state.level.PlayerRenderState;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Runs at priority 850 (strictly before FBX Skins' priority-900 {@code FirstPersonHandsMixin} and
 * BetterCamera's priority-900 {@code FirstPersonHandsHideMixin}) so:
 * <ul>
 *   <li>When carrying with CarryOn in first person, no first-person vanilla or FBX hand/item can
 *       render on top of the carried model even if {@code RenderHandEvent} is bypassed.</li>
 *   <li>When a first-person 3D body view (e.g. BetterCamera with an FBX skin) is active, FBX Skins'
 *       Iris solid hand pre-pass never races ahead to draw a duplicate 1P FBX arm on top of the 3D
 *       body's arms, and {@code FirstPerson.drawing} is cleanly reset.</li>
 * </ul>
 */
@Mixin(value = FirstPersonHandsAndItemsRenderer.class, priority = 850)
public abstract class FbxFirstPersonCarryHandsMixin {
    @Inject(method = "submitArmWithItem", at = @At("HEAD"), cancellable = true)
    private void oalgo$suppressDuplicateFirstPersonHand(
            PlayerRenderState playerState,
            FirstPersonHandsAndItemsRenderState state,
            float partialTicks,
            float xRot,
            InteractionHand hand,
            float attack,
            ItemStack itemStack,
            float inverseArmHeight,
            PoseStack poseStack,
            SubmitNodeCollector submitNodeCollector,
            int lightCoords,
            CallbackInfo ci) {
        if (CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(hand, itemStack)) {
            CarryOnFbxCompat.endFbxFirstPerson();
            ci.cancel();
        }
    }
}
