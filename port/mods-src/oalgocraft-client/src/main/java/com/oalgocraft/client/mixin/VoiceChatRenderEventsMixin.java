package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.client.nametag.NameTagTweakConfig;
import com.oalgocraft.client.nametag.VrcIconHelper;
import com.oalgocraft.client.util.PotatoMode;
import net.minecraft.resources.Identifier;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(targets = "de.maxhenkel.voicechat.voice.client.RenderEvents", remap = false)
public class VoiceChatRenderEventsMixin {
    @Redirect(
        method = "onRenderName(Lnet/minecraft/client/renderer/entity/state/EntityRenderState;Lnet/minecraft/client/renderer/state/level/CameraRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;)V",
        at = @At(value = "INVOKE", target = "Lcom/mojang/blaze3d/vertex/PoseStack;scale(FFF)V"),
        require = 0
    )
    private void oalgo$scaleVoiceIconNameTag(PoseStack poseStack, float x, float y, float z) {
        float s = NameTagTweakConfig.snapshot().scale();
        poseStack.scale(x * s, y * s, z * s);
    }

    @ModifyVariable(
        method = "renderPlayerIcon(Ljava/util/UUID;ZLnet/minecraft/network/chat/Component;Lnet/minecraft/resources/Identifier;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;I)V",
        at = @At("HEAD"), argsOnly = true, index = 4, require = 0
    )
    private Identifier oalgo$replaceWorldVoiceIcon(Identifier original) { return VrcIconHelper.remapVoiceIcon(original); }

    @ModifyVariable(
        method = "renderIcon(Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/resources/Identifier;)V",
        at = @At("HEAD"), argsOnly = true, index = 2, require = 0
    )
    private Identifier oalgo$replaceHudVoiceIcon(Identifier original) { return VrcIconHelper.remapVoiceIcon(original); }

    @Redirect(
        method = "renderPlayerIcon(Ljava/util/UUID;ZLnet/minecraft/network/chat/Component;Lnet/minecraft/resources/Identifier;Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;I)V",
        at = @At(value = "INVOKE", target = "Lcom/mojang/blaze3d/vertex/PoseStack;translate(FFF)V"),
        require = 0
    )
    private void oalgo$offsetVoiceIconForPill(PoseStack poseStack, float x, float y, float z) {
        NameTagTweakConfig.ConfigSnapshot cfg = NameTagTweakConfig.snapshot();
        if (!PotatoMode.isEnabled() && cfg.vrcPillStyle()) {
            poseStack.translate(x + cfg.voiceIconOffsetX(), y + 0.8f + cfg.pillOffsetY(), z);
        } else {
            poseStack.translate(x, y, z);
        }
    }
}
