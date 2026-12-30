package com.oalgocraft.client.mixin;

import com.oalgocraft.client.nametag.NameTagTweakConfig;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.world.entity.LivingEntity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(LivingEntityRenderer.class)
public abstract class LivingEntityRendererSelfNameMixin {
    @Inject(method = "shouldShowName(Lnet/minecraft/world/entity/LivingEntity;D)Z", at = @At("HEAD"), cancellable = true, require = 0)
    private void oalgo$showSelfNameInF5(LivingEntity entity, double distanceSq, CallbackInfoReturnable<Boolean> cir) {
        if (!NameTagTweakConfig.snapshot().showSelfNameTag()) return;
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && entity == mc.player && !entity.isInvisible() && !mc.gui.hud.isHidden()) {
            cir.setReturnValue(true);
        }
    }
}
