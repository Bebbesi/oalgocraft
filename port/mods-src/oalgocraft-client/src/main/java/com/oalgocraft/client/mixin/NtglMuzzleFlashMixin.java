package com.oalgocraft.client.mixin;

import com.geckolib.renderer.base.RenderPassInfo;
import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import com.llamalad7.mixinextras.sugar.Local;
import com.nukateam.ntgl.client.render.NtglDataTickets;
import com.nukateam.ntgl.client.util.handler.ClientShootingHandler;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.item.ItemDisplayContext;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Hides the muzzle flash of NTGL's guns in third person while nobody shoots.
 *
 * <p>The flash is a part of the gun that only the animations shrink to nothing. Almost no gun has animations for third
 * person, so everyone saw a large flash at the end of the barrel all the time.
 */
@Pseudo
@Mixin(targets = "com.nukateam.ntgl.client.render.renderers.weapon.DynamicWeaponRenderer")
public abstract class NtglMuzzleFlashMixin {
    @ModifyExpressionValue(method = "adjustBonesForPass", remap = false, at = @At(value = "INVOKE", target =
            "Lcom/nukateam/ntgl/client/util/helpers/TransformUtils;isHandTransform(Lnet/minecraft/world/item/ItemDisplayContext;)Z"))
    private boolean oalgocraft$flashOnlyWhenShooting(boolean inHand, @Local(argsOnly = true) RenderPassInfo<?> pass,
            @Local ItemDisplayContext context) {
        boolean right = context == ItemDisplayContext.THIRD_PERSON_RIGHT_HAND;
        if (!inHand || !right && context != ItemDisplayContext.THIRD_PERSON_LEFT_HAND) return inHand;
        LivingEntity shooter = pass.renderState().getGeckolibData(NtglDataTickets.RENDER_ENTITY);
        return shooter != null && ClientShootingHandler.get().isShooting(shooter, right ? InteractionHand.MAIN_HAND : InteractionHand.OFF_HAND);
    }
}
