package com.oalgocraft.client.mixin;

import com.mojang.blaze3d.platform.Lighting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Fixes the light of Ponder scenes and the shadow around their base plate. */
@Pseudo
@Mixin(targets = "net.createmod.ponder.impl.client.gui.PonderSceneRenderer", remap = false)
public abstract class PonderSceneRendererMixin {
    /** The scenes did not choose a light, so they kept the one of whatever was drawn before them. */
    @Inject(
            method = "renderToTexture(Lnet/createmod/ponder/impl/client/gui/PonderSceneRenderState;"
                    + "Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;)V",
            at = @At("HEAD"),
            remap = false
    )
    private void oalgo$useMenuLight(CallbackInfo ci) {
        Minecraft.getInstance().gameRenderer.lighting().setupFor(Lighting.Entry.ENTITY_IN_UI);
    }

    /** In 26.4 the menu render type no longer checks the depth, so the shadow showed through the base plate. */
    @Redirect(
            method = "fillGradient",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/createmod/catnip/api/client/render/PonderRenderTypes;gui()"
                            + "Lnet/minecraft/client/renderer/rendertype/RenderType;"
            ),
            remap = false
    )
    private RenderType oalgo$hideShadowBehindBlocks() {
        return RenderTypes.debugQuads();
    }
}
